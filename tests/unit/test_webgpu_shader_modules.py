"""The shader module a WebGPU device makes once for each source, and the names that point a compile error at its line."""

import pytest

from OpenGLContext.passes import shadersource
from OpenGLContext.renderapi import rhi
from OpenGLContext.render.device import ComputePipelineDescription, PipelineDescription, SourceProgram, TextureFormat
from OpenGLContext.testing.glcontext import webgpu_unavailable

SHADER = """
@vertex fn vs(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    return vec4<f32>(f32(i) * 0.0, 0.0, 0.0, 1.0);
}
@fragment fn red() -> @location(0) vec4<f32> { return vec4<f32>(1.0, 0.0, 0.0, 1.0); }
@fragment fn blue() -> @location(0) vec4<f32> { return vec4<f32>(0.0, 0.0, 1.0, 1.0); }
"""


@pytest.fixture
def device():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


class CountedModules:
    """Counts the modules a device's wgpu device is asked to make."""

    def __init__(self, device):
        self.labels = []
        self._make = device.wgpu.create_shader_module
        device.wgpu.create_shader_module = self.make

    def make(self, **arguments):
        self.labels.append(arguments.get('label'))
        return self._make(**arguments)


def pipeline_of(device, source, fragment='red', constants=None, label=''):
    return device.create_pipeline(PipelineDescription(program=SourceProgram.of(source, 'vs', fragment, label=label), color_formats=(TextureFormat.RGBA8_UNORM,), constants=constants or {}))


class TestOneModuleForEachSource:
    def test_pipelines_of_one_source_share_a_module(self, device):
        made = CountedModules(device)
        pipeline_of(device, SHADER, 'red')
        pipeline_of(device, SHADER, 'blue')
        pipeline_of(device, SHADER, 'red')
        assert len(made.labels) == 1

    def test_an_equal_source_in_another_string_shares_it_too(self, device):
        made = CountedModules(device)
        pipeline_of(device, SHADER)
        pipeline_of(device, ''.join(list(SHADER)))
        assert len(made.labels) == 1

    def test_another_source_makes_another_module(self, device):
        made = CountedModules(device)
        pipeline_of(device, SHADER)
        pipeline_of(device, SHADER + '\n// another module\n')
        assert len(made.labels) == 2

    def test_a_compute_pipeline_shares_with_the_render_pipelines_of_its_source(self, device):
        source = SHADER + '@compute @workgroup_size(1) fn run() {}\n'
        made = CountedModules(device)
        pipeline_of(device, source)
        device.create_compute_pipeline(ComputePipelineDescription(program=SourceProgram.of(source, compute='run')))
        assert len(made.labels) == 1

    def test_a_source_that_does_not_compile_is_refused_every_time_it_is_asked_for(self, device):
        broken = SHADER.replace('vec4<f32>(1.0, 0.0, 0.0, 1.0)', 'vec4<f32>(nothing_here)')
        for _ in range(2):
            with pytest.raises(Exception, match='nothing_here'):
                pipeline_of(device, broken)

    def test_a_closed_device_holds_no_modules(self, device):
        pipeline_of(device, SHADER)
        assert device._modules
        device.close()
        assert not device._modules

    def test_the_label_names_the_module_in_an_error(self, device):
        broken = SHADER.replace('vec4<f32>(1.0, 0.0, 0.0, 1.0)', 'vec4<f32>(nothing_here)')
        with pytest.raises(Exception, match='lit.wgsl') as caught:
            pipeline_of(device, broken, label='lit.wgsl from line 1')
        assert 'nothing_here' in str(caught.value)


class TestLinesOfConditionalSource:
    TEXT = '\n'.join(['a', '// #if X', 'b', '// #if Y == 2', 'c', '// #endif', '// #else', 'd', '// #endif', 'e'])

    @pytest.mark.parametrize('values', [{'X': 1, 'Y': 2}, {'X': 1, 'Y': 3}, {'X': 0, 'Y': 2}])
    def test_a_line_keeps_its_number_whichever_branch_is_taken(self, values):
        found = shadersource.conditioned(self.TEXT, values).split('\n')
        assert len(found) == len(self.TEXT.split('\n'))
        assert found[0] == 'a'
        assert found[-1] == 'e'

    def test_the_lines_that_are_kept_are_those_the_condition_chooses(self):
        kept = [line for line in shadersource.conditioned(self.TEXT, {'X': 1, 'Y': 2}).split('\n') if line]
        assert kept == ['a', 'b', 'c', 'e']
        kept = [line for line in shadersource.conditioned(self.TEXT, {'X': 0, 'Y': 2}).split('\n') if line]
        assert kept == ['a', 'd', 'e']

    def test_the_lit_surface_has_the_lines_of_its_files_in_every_variant(self):
        from OpenGLContext.passes import webgpupass

        joined = shadersource.wgsl_source('pbr_lit.wgsl', 'brdf_terms.wgsl')
        for layers in (True, False):
            for blockers in (True, False):
                assert (webgpupass.shader_source(layers, blockers).count('\n') == joined.count('\n'))


class TestTheLabelOfAJoinedModule:
    def test_it_names_each_file_and_the_line_it_starts_at(self):
        label = shadersource.wgsl_label('pbr_lit.wgsl', 'brdf_terms.wgsl')
        first = shadersource.wgsl_source('pbr_lit.wgsl').count('\n') + 2
        assert label == 'pbr_lit.wgsl line 1, brdf_terms.wgsl line %d' % first

    def test_the_second_file_starts_at_the_line_the_label_says(self):
        label = shadersource.wgsl_label('pbr_lit.wgsl', 'brdf_terms.wgsl')
        start = int(label.rsplit(' ', 1)[1])
        lines = shadersource.wgsl_source('pbr_lit.wgsl', 'brdf_terms.wgsl').split('\n')
        with open(shadersource.os.path.join(shadersource.SHADER_DIR, 'brdf_terms.wgsl'), encoding='utf-8') as handle:
            assert lines[start - 1] == handle.readline().rstrip('\n')

    def test_the_lit_surface_pipelines_carry_it(self):
        from OpenGLContext.passes import webgpupass

        assert webgpupass.SHADER_LABEL == shadersource.wgsl_label('pbr_lit.wgsl', 'brdf_terms.wgsl')
