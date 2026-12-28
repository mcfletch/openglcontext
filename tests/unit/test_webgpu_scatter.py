"""KHR_materials_volume_scatter on WebGPU: the buffer the scattering draws fill and what the lit draws read of it."""

import re

import numpy as np
import pytest

from OpenGLContext.passes import webgpuscatter
from OpenGLContext.render import slang
from OpenGLContext.scenegraph import texturemapping
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes
from OpenGLContext.render.device import TextureFormat


class TestTheSamples:
    def test_the_block_holds_the_samples_of_the_gl_pass_and_the_least_radius(self):
        from OpenGLContext.passes.scatter import scatter_samples

        samples, least = scatter_samples()
        block = np.frombuffer(webgpuscatter.samples_block(), np.float32).reshape(56, 4)
        assert len(webgpuscatter.samples_block()) == webgpuscatter.SAMPLES_BYTES
        assert block[:55, :3].tolist() == samples.tolist()
        assert block[55, 0] == pytest.approx(least)

    def test_the_shader_reads_the_extension_maps_by_the_channel_numbers_of_the_mapping(self):
        from OpenGLContext.passes import webgpumaterial
        source = (slang.SLANG_DIR / '_lit_maps.slang').read_text(encoding='utf-8')
        for name in ('RETROREFLECTION', 'MULTISCATTER_COLOR'):
            found = int(re.search(r'static const uint EXT_%s = (\d+)u;' % name, source).group(1))
            channel = {'RETROREFLECTION': 'retroreflection', 'MULTISCATTER_COLOR': 'multiscatterColor'}[name]
            assert webgpumaterial.EXTENSION_CHANNELS[found] == channel
        first = int(re.search(r'static const uint FIRST_EXTENSION_CHANNEL = (\d+)u;', source).group(1))
        assert texturemapping.CHANNELS[first] == webgpumaterial.EXTENSION_CHANNELS[0]


def planned_frame(children, **definition):
    from OpenGLContext.passes.renderpass import webgpu_pass

    with scene_context(children, size=(48, 48), api='webgpu', ibl='off', **definition) as context:
        drawn_image(context)
        pass_ = webgpu_pass(context)
        return context, pass_, pass_.prepare(context)


@pytest.mark.usefixtures('webgpu_is_available')
class TestInAFrame:
    @pytest.mark.needs_api('webgpu')
    def test_a_scattering_shape_is_a_draw_of_the_scatter_buffer(self):
        _context, _pass, planned = planned_frame(scenes.sphere_that_scatters())
        assert [draw.kind for draw in planned.scatter_draws] == ['mesh']
        assert planned.scatter_draws[0] in planned.draws

    @pytest.mark.needs_api('webgpu')
    def test_a_shape_that_does_not_scatter_is_not(self):
        _context, _pass, planned = planned_frame(scenes.sphere_without_scatter())
        assert planned.scatter_draws == []

    @pytest.mark.needs_api('webgpu')
    def test_a_scene_with_no_scattering_shape_draws_no_scatter_pass(self):
        context, pass_, _planned = planned_frame(scenes.box())
        assert 'scatter' not in pass_.report().stages

    @pytest.mark.needs_api('webgpu')
    def test_the_buffer_is_the_target_s_size_and_a_float_target(self):
        context, pass_, _planned = planned_frame(scenes.sphere_that_scatters())
        assert 'scatter' in pass_.report().stages
        assert pass_._scatter.size == (48, 48)
        assert pass_._scatter.color.format == TextureFormat.RGBA32_FLOAT and pass_._scatter.depth.format == TextureFormat.DEPTH32_FLOAT

    @pytest.mark.needs_api('webgpu')
    def test_twelve_scattering_spheres_of_one_radius_are_one_instanced_draw_that_is_a_scatter_draw(self):
        spheres = b''.join(
            b"<Transform translation='%d 0 0'>" % (index * 2) + scenes.shape(
                scenes_material(), b"<Sphere radius='0.8'/>") + b'</Transform>' for index in range(12))
        scene = scenes.document(spheres, b"<DirectionalLight direction='-1 0 -0.3' intensity='2' global='true'/>",
                                head=b"<head><component name='X_ITE' level='1'/></head>")
        _context, _pass, planned = planned_frame(scene)
        assert len(planned.scatter_draws) == 1 and planned.scatter_draws[0].instanced
        assert planned.scatter_draws[0].instances == 12

    @pytest.mark.needs_api('webgpu')
    def test_the_colour_passes_read_the_buffer_and_the_blended_draws_an_empty_one(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.sphere_that_scatters(), size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            pass_ = webgpu_pass(context)
            planned = pass_.prepare(context)
            solid = planned.scatter_draws[0]
            scattered = pass_.scatter_targets(pass_._device, 48, 48).color
            colour, reads = pass_.pass_state(), pass_.pass_reads(None, None, None)._replace(scatter=scattered)
            assert pass_.scatter_texture(pass_._device, solid, colour, reads) is scattered
            assert pass_.scatter_texture(pass_._device, solid, colour, reads._replace(scatter=None)) is pass_._no_scatter
            solid.blended = True
            assert pass_.scatter_texture(pass_._device, solid, colour, reads) is pass_._no_scatter
            solid.blended = False
            assert pass_.scatter_texture(pass_._device, solid, colour._replace(scattering=True), reads) is pass_._no_scatter

    @pytest.mark.needs_api('webgpu')
    def test_the_scatter_changes_the_picture(self):
        images = []
        for scene in (scenes.sphere_without_scatter(), scenes.sphere_that_scatters()):
            with scene_context(scene, size=(48, 48), api='webgpu', ibl='off') as context:
                drawn_image(context)
                images.append(drawn_image(context).astype(int))
        assert np.abs(images[0] - images[1]).max() > 40

    @pytest.mark.needs_api('webgpu')
    def test_a_shared_map_is_read_only_where_the_map_it_shares_a_sampler_with_is_absent(self):
        from OpenGLContext.scenegraph import basenodes

        class Material:
            def __init__(self, **textures):
                self.textures = textures

        pixel = basenodes.PixelTexture(image=[1, 1, 3, 0xFF8040])
        with scene_context(scenes.box(), size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            from OpenGLContext.passes.renderpass import webgpu_pass
            from OpenGLContext.passes.devicedraw import Static

            pass_ = webgpu_pass(context)
            static = Static(pass_._device, 'mesh')
            alone, _array = pass_.extension_maps(pass_._device, Material(retroreflection=pixel, multiscatterColor=pixel), static)
            shared, _array = pass_.extension_maps(
                pass_._device, Material(retroreflection=pixel, multiscatterColor=pixel, iridescence=pixel, clearcoatNormal=pixel),
                static)
        assert sorted(alone) == ['multiscatterColor', 'retroreflection']
        assert sorted(shared) == ['clearcoatNormal', 'iridescence']


def scenes_material():
    return (b"<PhysicalMaterial baseColor='0.9 0.8 0.7' metallic='0' roughness='0.5'>"
            b"<DiffuseTransmissionMaterialExtension diffuseTransmission='0.8'/>"
            b"<VolumeMaterialExtension thickness='1' attenuationDistance='0.3' attenuationColor='0.9 0.3 0.2'/>"
            b"<VolumeScatterMaterialExtension multiscatterColor='0.8 0.4 0.3'/></PhysicalMaterial>")
