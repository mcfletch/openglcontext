"""Slang shader modules: translated to WGSL and SPIR-V, and drawing the same on WebGPU and Vulkan.

The WGSL and SPIR-V of the engine's modules are built into ``shaders/compiled``,
which ``tests/conftest.py`` does where there is a ``slangc``.  The tests that
compile, and those of the built modules, skip where there is none.
"""
import json
import re
import sys

import numpy as np
import pytest

from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BufferBinding, BufferUsage, DeviceUnavailable, PipelineDescription,
    ShaderStages, TextureFormat, TextureUsage,
)
from OpenGLContext.testing.glcontext import software_unavailable

# A full-screen triangle; each pixel's column picks what is written: a matrix
# from a uniform block times a vector, one from a storage buffer, an override
# constant, and the instance and vertex numbers with their bases.
PROBE = """
struct Block { float4x4 transform; float3 first; float second; float4 list[2]; };
[[vk::binding(0, 0)]] ConstantBuffer<Block> block;
struct Item { float3 position; uint which; float4x4 transform; };
[[vk::binding(1, 0)]] StructuredBuffer<Item> items;
[[vk::constant_id(0)]] const uint SCALE = 3u;
struct Varying { float4 position : SV_Position; nointerpolation uint who : TEXCOORD0; };
[shader("vertex")] Varying place(uint vertex : SV_VulkanVertexID, uint instance : SV_VulkanInstanceID) {
    uint corner = vertex - 3u;
    float2 at = float2(float((corner << 1u) & 2u), float(corner & 2u));
    Varying made;
    made.position = float4(at * 2.0 - 1.0, 0.0, 1.0);
    made.who = instance;
    return made;
}
[shader("fragment")] float4 paint(Varying found) : SV_Target {
    uint column = uint(found.position.x);
    if (column == 0u) return mul(block.transform, float4(1.0, 2.0, 3.0, 1.0));
    if (column == 1u) return mul(items[1].transform, float4(items[1].position, 1.0));
    if (column == 2u) return float4(block.first, block.second) + block.list[1];
    return float4(float(SCALE), float(found.who), float(items[1].which), 0.0);
}
"""

MATRIX = np.array([[1, 0, 0, 0], [0, 2, 0, 0], [0, 0, 3, 0], [10, 20, 30, 1]], np.float32)   # row-vector: a translation


def uniform_bytes():
    """The Block: the matrix as the engine uploads it (its rows are WGSL's columns), a vec3 and a float, two vec4s."""
    return np.concatenate([
        MATRIX.ravel(), np.array([1, 2, 3, 4], np.float32), np.array([0, 0, 0, 0, 100, 200, 300, 400], np.float32),
    ]).astype(np.float32).tobytes()


def item_bytes():
    record = np.zeros(2, dtype=[('position', '<f4', 3), ('which', '<u4'), ('transform', '<f4', 16)])
    record[1] = ((1, 1, 1), 42, MATRIX.ravel())
    return record.tobytes()


def device_of(api):
    if api == 'webgpu':
        reason = software_unavailable('webgpu')
        if reason:
            pytest.skip(reason)
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

        return WebGPUDevice.create('software')
    pytest.importorskip('OpenGL.vk')
    reason = software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.backends.vulkan.device import VulkanDevice

    return VulkanDevice.create('software', validation=True)


@pytest.fixture(params=['webgpu', 'vulkan'])
def device(request, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'software')
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
    made = device_of(request.param)
    yield made
    messages = list(getattr(made, 'messages', []))
    made.close()
    assert not messages


@pytest.fixture
def probe(tmp_path):
    if not slang.compiler_found():
        pytest.skip('no slangc')
    (tmp_path / 'probe.slang').write_text(PROBE, encoding='utf-8')
    return tmp_path


@pytest.fixture
def compiled():
    """The directory of the engine's built modules."""
    if not slang.current():
        pytest.skip('the Slang modules are not built: python -m OpenGLContext.render.slang')
    return slang.COMPILED_DIR


def drawn(device, directory, constants=None):
    """The four columns the probe writes, drawn with instance 5 of a draw that starts at vertex 3."""
    program = slang.module_program(
        device, 'probe', vertex='place', fragment='paint', directory=directory, compiled=directory / 'none')
    pipeline = device.create_pipeline(PipelineDescription(
        program=program, bind_groups=((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS),
                                       BindingLayout(1, BindingKind.STORAGE, ShaderStages.GRAPHICS)),),
        color_formats=(TextureFormat.RGBA32_FLOAT,), constants=constants or {}))
    group = device.create_bind_group(pipeline, 0, [
        BufferBinding(0, device.create_buffer(BufferUsage.UNIFORM, data=uniform_bytes())),
        BufferBinding(1, device.create_buffer(BufferUsage.STORAGE, data=item_bytes()))])
    target = device.create_texture(4, 4, TextureFormat.RGBA32_FLOAT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    frame = device.begin_frame()
    with frame.render_pass(target) as pass_:
        pass_.set_pipeline(pipeline)
        pass_.set_bind_group(0, group)
        pass_.draw(3, 1, first_instance=5, first_vertex=3)
    device.submit(frame)
    return device.read_texture(target)[1]


def test_a_module_draws_alike_on_each_api(device, probe):
    uniform, stored, mixed, numbers = drawn(device, probe)
    # The engine's row-vector matrix, uploaded as its rows, transforms a column vector in the shader.
    expected = np.array([1, 2, 3, 1], np.float32) @ MATRIX
    assert np.allclose(uniform, expected)
    assert np.allclose(stored, np.array([1, 1, 1, 1], np.float32) @ MATRIX)
    assert np.allclose(mixed, [101, 202, 303, 404])
    assert np.allclose(numbers, [3, 5, 42, 0])


def test_a_constant_set_by_name(device, probe):
    assert drawn(device, probe, {'SCALE': 9})[3][0] == 9


def test_a_constant_the_module_has_not(device, probe):
    with pytest.raises(ValueError, match='NOSUCH'):
        drawn(device, probe, {'NOSUCH': 1})


PLACED = """
struct Varying { float4 position : SV_Position; };
[shader("vertex")] Varying place(uint vertex : SV_VulkanVertexID) {
    Varying made;
    made.position = float4(float((vertex << 1u) & 2u), float(vertex & 2u), 0.0, 1.0);
    return made;
}
[shader("fragment")] float4 paint(Varying found) : SV_Target { return found.position; }
"""


def invariant_positions(spirv):
    """The ids a SPIR-V module gives the Position built-in, and those it decorates Invariant."""
    words = np.frombuffer(spirv, '<u4')
    positions, invariant, at = set(), set(), 5
    while at < len(words):
        count, opcode = int(words[at]) >> 16, int(words[at]) & 0xffff
        instruction = [int(word) for word in words[at:at + count]]
        if opcode == 71 and instruction[2:4] == [11, 0]:   # OpDecorate BuiltIn Position
            positions.add(instruction[1])
        if opcode == 71 and instruction[2:] == [18]:   # OpDecorate Invariant
            invariant.add(instruction[1])
        at += count
    return positions, invariant


@pytest.mark.parametrize('marked', [True, False])
def test_a_module_that_asks_has_invariant_positions_in_each_language(tmp_path, marked):
    if not slang.compiler_found():
        pytest.skip('no slangc')
    (tmp_path / 'placed.slang').write_text(('// invariant: position\n' if marked else '') + PLACED, encoding='utf-8')
    wgsl = slang.load('placed', 'wgsl', directory=tmp_path, compiled=tmp_path / 'none').code
    assert wgsl.count('@builtin(position)') >= 2, 'the vertex output and the fragment input'
    assert wgsl.count('@invariant @builtin(position)') == (wgsl.count('@builtin(position)') if marked else 0)
    positions, invariant = invariant_positions(slang.load('placed', 'spirv', directory=tmp_path, compiled=tmp_path / 'none').code)
    assert positions
    assert invariant == (positions if marked else set())


def test_a_module_with_invariant_positions_draws(device, tmp_path):
    if not slang.compiler_found():
        pytest.skip('no slangc')
    (tmp_path / 'placed.slang').write_text('// invariant: position\n' + PLACED, encoding='utf-8')
    program = slang.module_program(
        device, 'placed', vertex='place', fragment='paint', directory=tmp_path, compiled=tmp_path / 'none')
    pipeline = device.create_pipeline(PipelineDescription(program=program, color_formats=(TextureFormat.RGBA32_FLOAT,)))
    target = device.create_texture(4, 4, TextureFormat.RGBA32_FLOAT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    frame = device.begin_frame()
    with frame.render_pass(target) as pass_:
        pass_.set_pipeline(pipeline)
        pass_.draw(3)
    device.submit(frame)
    image = device.read_texture(target)
    assert np.allclose(image[0, 3, :2], (3.5, 0.5)), 'the triangle covers the upper right, and a fragment reads its pixel'
    assert not image[3, 0, :3].any(), 'the lower left is the clear colour'


def test_engine_modules_give_each_varying_one_location_in_each_language():
    """slangc takes a varying's location from ``[[vk::location(n)]]`` for SPIR-V and from the semantic's number for WGSL."""
    for path in slang.sources(slang.SLANG_DIR):
        text = re.sub(r'//[^\n]*', '', open(path, encoding='utf-8').read())
        for location, semantic in re.findall(r'\[\[vk::location\((\d+)\)\]\][^;,()]*?:\s*(\w+)', text):
            assert re.search(r'\D(\d+)$', semantic), '%s: %s has no number' % (path.name, semantic)
            assert re.search(r'\D(\d+)$', semantic).group(1) == location, '%s: location %s is %s' % (path.name, location, semantic)


def test_engine_modules_number_vertices_and_instances_as_vulkan_does():
    """``SV_InstanceID`` and ``SV_VertexID`` subtract the base on Vulkan and not on WebGPU."""
    for path in slang.sources(slang.SLANG_DIR):
        text = re.sub(r'//[^\n]*', '', open(path, encoding='utf-8').read())
        assert not re.search(r'\bSV_(InstanceID|VertexID)\b', text), path


# WGSL's operations that take a derivative from the neighbouring pixels.
_IMPLICIT_GRADIENT = re.compile(
    r'\b(textureSample|textureSampleBias|textureSampleCompare|dpd[xy](?:Fine|Coarse)?|fwidth(?:Fine|Coarse)?)\s*\(')


def _braced(text, start):
    """``text`` from the brace at or after ``start`` to the one that closes it."""
    opening = text.index('{', start)
    depth = 0
    for brace in re.finditer(r'[{}]', text[opening:]):
        depth += 1 if brace.group() == '{' else -1
        if not depth:
            return text[opening:opening + brace.end()]
    raise ValueError('unbalanced braces')


def _gradients_in_loops(wgsl):
    """The functions of ``wgsl`` with a loop that takes an implicit derivative, directly or in a function it calls."""
    functions = {found.group(1): _braced(wgsl, found.end())
                 for found in re.finditer(r'^(?:@\w+(?:\([^)]*\))?\s*)*fn\s+(\w+)', wgsl, re.MULTILINE)}

    def takes(code, seen=()):
        if _IMPLICIT_GRADIENT.search(code):
            return True
        return any(name in functions and name not in seen and takes(functions[name], seen + (name,))
                   for name in re.findall(r'\b(\w+)\s*\(', code))

    return sorted(name for name, body in functions.items()
                  if any(takes(_braced(body, loop.start()))
                         for loop in re.finditer(r'\b(?:loop|for|while)\b', body)))


def test_no_built_wgsl_module_takes_an_implicit_derivative_in_a_loop(compiled):
    """D3D12's FXC unrolls a loop that takes one, and refuses the pipeline where it cannot (error X3511).

    A sample in a loop says its gradients (``SampleGrad``), taken before the loop, or its level (``SampleLevel``).
    """
    found = {path.name: names for path in sorted(slang.COMPILED_DIR.glob('*.wgsl'))
             if (names := _gradients_in_loops(path.read_text(encoding='utf-8')))}
    assert not found


def _cubes_read_with_gradients(wgsl):
    """The cube textures of ``wgsl`` that it samples with ``textureSampleGrad``."""
    cubes = re.findall(r'var\s+(\w+)\s*:\s*texture_cube(?:_array)?<', wgsl)
    return sorted(name for name in cubes if re.search(r'textureSampleGrad\(\s*\(?\s*%s\b' % name, wgsl))


def test_no_built_wgsl_module_samples_a_cube_with_gradients(compiled):
    """NVIDIA's Vulkan driver reads noise from a cube sampled with gradients computed per pixel in the lit shader.

    A cube read whose level matters says the level (``SampleLevel``), found from the neighbouring directions by
    ``cube_level`` of ``_cubes.slang``.
    """
    found = {path.name: names for path in sorted(slang.COMPILED_DIR.glob('*.wgsl'))
             if (names := _cubes_read_with_gradients(path.read_text(encoding='utf-8')))}
    assert not found


def test_every_variant_is_built_in_each_of_its_languages(compiled):
    manifest = json.loads((compiled / 'manifest.json').read_text(encoding='utf-8'))
    for module, asked in slang.variants(slang.SLANG_DIR).items():
        for defines in asked:
            name = slang.variant_name(module, defines)
            assert name in manifest['modules']
            for language in slang.languages_of(slang.SLANG_DIR / (module + '.slang'), defines):
                file = '%s.%s' % (name, slang.LANGUAGES[language])
                assert file in manifest['modules'][name]['files']
                assert (compiled / file).is_file()


def test_the_built_modules_were_compiled_by_the_one_compiler(compiled):
    """Every built module is the output of the ``slangc`` release :data:`slang.COMPILER_VERSION` names."""
    manifest = json.loads((slang.COMPILED_DIR / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['compiler'] == slang.COMPILER_VERSION


def test_every_built_wgsl_module_is_one_webgpu_accepts(compiled, monkeypatch):
    """WebGPU validates the WGSL of each module as it makes it: a uniform block passed to a function by pointer is refused."""
    monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'software')
    made = device_of('webgpu')
    refused = {}
    try:
        for path in sorted(slang.COMPILED_DIR.glob('*.wgsl')):
            try:
                made.shader_module(path.read_text(encoding='utf-8'), label=path.stem)
            except Exception as error:  # noqa: BLE001 wgpu raises its validation error from the driver's message
                refused[path.name] = str(error).splitlines()[-1]
    finally:
        made.close()
    assert not refused


class TestTranslationsKept:
    """A module is compiled when its text, or that of a file it includes, is new; else it is read from the user's cache."""

    @pytest.fixture
    def sources(self, probe, monkeypatch):
        """Two modules, one of which includes a file, and the names of what is compiled, in order."""
        (probe / '_shared.slang').write_text('static const float HALF = 0.5;\n', encoding='utf-8')
        entry = '[shader("fragment")] float4 paint() : SV_Target { return %s; }\n'
        (probe / 'first.slang').write_text('#include "_shared.slang"\n' + entry % 'HALF', encoding='utf-8')
        (probe / 'second.slang').write_text(entry % '1.0', encoding='utf-8')
        ran, compile_ = [], slang._compile
        monkeypatch.setattr(slang, '_compile', lambda path, *rest: (ran.append(path.stem), compile_(path, *rest))[1])
        return probe, ran

    def build(self, directory):
        slang.build(directory, directory / 'compiled', {'first': ({},), 'second': ({},)})

    def test_a_build_with_nothing_changed_compiles_nothing(self, sources):
        directory, ran = sources
        self.build(directory)
        assert sorted(ran) == ['first', 'first', 'second', 'second']
        before = {path.name: path.read_bytes() for path in (directory / 'compiled').iterdir()}
        ran.clear()
        self.build(directory)
        assert not ran
        assert {path.name: path.read_bytes() for path in (directory / 'compiled').iterdir()} == before

    def test_a_change_to_an_included_file_compiles_what_includes_it(self, sources):
        directory, ran = sources
        self.build(directory)
        ran.clear()
        (directory / '_shared.slang').write_text('static const float HALF = 0.25;\n', encoding='utf-8')
        self.build(directory)
        assert ran == ['first', 'first']
        assert '0.25' in slang.load('first', 'wgsl', directory=directory, compiled=directory / 'compiled').code

    @pytest.mark.parametrize('language', ['wgsl', 'spirv'])
    def test_a_module_compiled_on_demand_is_compiled_once(self, sources, language):
        directory, ran = sources
        first = slang.load('second', language, directory=directory, compiled=directory / 'none').code
        slang.forget()
        assert slang.load('second', language, directory=directory, compiled=directory / 'none').code == first
        assert ran == ['second']

    def test_a_definition_is_part_of_what_was_compiled(self, sources):
        directory, ran = sources
        for defines in ({'SIDE': 1}, {'SIDE': 2}):
            slang.load('second', 'wgsl', defines, directory=directory, compiled=directory / 'none')
        assert ran == ['second', 'second']


def test_a_built_set_is_current_until_a_source_changes(probe):
    assert not slang.current(probe, probe / 'compiled')
    slang.build(probe, probe / 'compiled', {'probe': ({},)})
    assert slang.current(probe, probe / 'compiled')
    (probe / '_new.slang').write_text('// a file\n', encoding='utf-8')
    slang.forget()
    assert not slang.current(probe, probe / 'compiled')


class TestAnotherCompiler:
    @pytest.fixture
    def other(self, tmp_path, monkeypatch):
        if sys.platform == 'win32':
            pytest.skip('the stand-in compiler is a shell script, which Windows does not run')
        compiler = tmp_path / 'slangc'
        compiler.write_text('#!/bin/sh\necho 2001.1.1\n', encoding='utf-8')
        compiler.chmod(0o755)
        monkeypatch.setenv(slang.COMPILER_VARIABLE, str(compiler))
        (tmp_path / 'probe.slang').write_text(PROBE, encoding='utf-8')
        return tmp_path

    def test_a_compiler_of_another_release_is_not_the_compiler(self, other):
        assert slang.compiler_found() is None

    def test_building_with_it_is_refused_naming_both_releases(self, other):
        with pytest.raises(DeviceUnavailable, match='2001.1.1.*%s' % re.escape(slang.COMPILER_VERSION)):
            slang.build(other, other / 'compiled', {'probe': ({},)})
        assert not (other / 'compiled').exists()

    def test_compiling_a_changed_module_with_it_is_refused(self, other):
        with pytest.raises(DeviceUnavailable, match='2001.1.1'):
            slang.load('probe', 'wgsl', directory=other, compiled=other / 'none')


class TestWithoutACompiler:
    @pytest.fixture
    def built(self, probe, tmp_path, monkeypatch):
        output = tmp_path / 'compiled'
        slang.build(probe, output, {'probe': ({},)})
        monkeypatch.setattr(slang, 'compiler_found', lambda: None)
        slang.forget()
        return probe, output

    def test_the_built_module_is_loaded(self, built):
        directory, output = built
        wgsl = slang.load('probe', 'wgsl', directory=directory, compiled=output)
        spirv = slang.load('probe', 'spirv', directory=directory, compiled=output)
        assert 'fn paint' in wgsl.code
        assert spirv.code[:4] == b'\x03\x02#\x07'
        assert wgsl.constants == spirv.constants == (('SCALE', 0, 'uint'),)

    def test_a_built_module_older_than_its_source_is_refused(self, built):
        directory, output = built
        (directory / 'probe.slang').write_text(PROBE + '\n// changed\n', encoding='utf-8')
        slang.forget()
        with pytest.raises(DeviceUnavailable, match='slangc'):
            slang.load('probe', 'wgsl', directory=directory, compiled=output)

    def test_a_variant_that_was_not_built_is_refused(self, built):
        directory, output = built
        with pytest.raises(DeviceUnavailable, match='probe'):
            slang.load('probe', 'wgsl', {'OTHER': 1}, directory=directory, compiled=output)


def test_a_source_that_does_not_compile(probe):
    (probe / 'broken.slang').write_text('[shader("fragment")] float4 paint() : SV_Target { return nothing; }', 'utf-8')
    with pytest.raises(ValueError, match='nothing'):
        slang.load('broken', 'wgsl', directory=probe, compiled=probe / 'none')


def test_a_module_that_is_not_there(tmp_path):
    with pytest.raises(FileNotFoundError):
        slang.load('absent', 'wgsl', directory=tmp_path, compiled=tmp_path / 'none')


def test_a_language_that_is_neither():
    with pytest.raises(ValueError, match='glsl'):
        slang.load('bloom', 'glsl')


def test_a_module_declares_the_variants_it_is_built_in(tmp_path):
    entry = '[shader("compute")] [numthreads(1,1,1)] void run() {}\n'
    (tmp_path / 'plain.slang').write_text(entry, encoding='utf-8')
    (tmp_path / 'varied.slang').write_text('// variants: LAYERS=0|1 BLOCKERS=0|1\n' + entry, encoding='utf-8')
    (tmp_path / '_shared.slang').write_text(entry, encoding='utf-8')
    (tmp_path / 'declarations.slang').write_text('float twice(float x) { return 2 * x; }\n', encoding='utf-8')
    found = slang.variants(tmp_path)
    assert sorted(found) == ['plain', 'varied']
    assert found['plain'] == [{}]
    assert sorted(slang.variant_name('varied', each) for each in found['varied']) == [
        'varied+BLOCKERS=0+LAYERS=0', 'varied+BLOCKERS=0+LAYERS=1',
        'varied+BLOCKERS=1+LAYERS=0', 'varied+BLOCKERS=1+LAYERS=1']


def test_a_variant_that_wgsl_cannot_say_is_built_for_vulkan_alone(tmp_path):
    (tmp_path / 'traced.slang').write_text(
        '// variants: RAYS=0|1\n// spirv only: RAYS=1\n[shader("compute")] [numthreads(1,1,1)] void run() {}\n',
        encoding='utf-8')
    assert slang.languages_of(tmp_path / 'traced.slang', {'RAYS': 0}) == ['spirv', 'wgsl']
    assert slang.languages_of(tmp_path / 'traced.slang', {'RAYS': 1}) == ['spirv']
    with pytest.raises(ValueError, match='not translated to wgsl'):
        slang.load('traced', 'wgsl', {'RAYS': 1}, directory=tmp_path, compiled=tmp_path / 'none')


def test_a_module_that_wgsl_cannot_say_at_all_is_built_for_vulkan_alone(tmp_path):
    (tmp_path / 'traced.slang').write_text(
        '// spirv only\n[shader("compute")] [numthreads(1,1,1)] void run() {}\n', encoding='utf-8')
    assert slang.languages_of(tmp_path / 'traced.slang', {}) == ['spirv']


def capabilities(code):
    """The numbers of the capabilities a SPIR-V module declares."""
    words = np.frombuffer(code, np.uint32)
    found, at = [], 5
    while at < len(words):
        opcode, count = int(words[at]) & 0xFFFF, int(words[at]) >> 16
        if opcode == 17:
            found.append(int(words[at + 1]))
        at += max(count, 1)
    return found


RAY_QUERY = 4472


def test_a_draw_takes_each_stage_from_its_own_module_so_that_the_vertex_stage_carries_no_ray_queries():
    from types import SimpleNamespace

    from OpenGLContext.render.device import ShaderStage
    device = SimpleNamespace(shader_language='spirv')
    program = slang.stage_modules(device, ('water_vertex', 'water_vertex'), ('water', 'water_fragment'))
    vertex, fragment = program.description.stage(ShaderStage.VERTEX), program.description.stage(ShaderStage.FRAGMENT)
    assert (vertex.entry, fragment.entry) == ('water_vertex', 'water_fragment')
    assert RAY_QUERY not in capabilities(vertex.spirv)
    assert RAY_QUERY in capabilities(fragment.spirv)
