"""The lit surface on a device whose stages bind 16 sampled textures, which wgpu's OpenGL backend has.

The lit pipelines read 22 textures in the fragment stage: 13 in the object group (the material's maps, the extension
array and the texture layers), 2 shadow maps and 7 of the environment.  A device that offers fewer than that makes
the pipelines without the texture layers, which are 6 of the 22, and draws a surface whose material has a chain as the
material alone.  A device that cannot read a depth texture texel by texel, or render to a 32-bit float target, draws the
scenes that ask for those with the fallbacks the tests below name.
"""
import re

import numpy as np
import pytest

from OpenGLContext.passes import shadersource, devicepipelines
from OpenGLContext.render import slang
from OpenGLContext.render.device import BindingKind, DeviceUnavailable, ShaderStages, TextureFormat, TextureUsage


def textures_of(groups):
    """The sampled textures a fragment stage reads through ``groups``."""
    return sum(1 for group in groups for each in group
               if each.kind not in (BindingKind.UNIFORM, BindingKind.STORAGE, BindingKind.SAMPLER, BindingKind.COMPARISON_SAMPLER)
               and ShaderStages.FRAGMENT in each.visibility)


LIT_GROUPS = (devicepipelines.OBJECT_GROUP, devicepipelines.SHADOW_GROUP, devicepipelines.ENVIRONMENT_GROUP)


def a_device_on(backend):
    """A device on an adapter of ``backend``, hardware or software; skips where the machine has none.

    ``OPENGLCONTEXT_WEBGPU_ADAPTER`` outranks the adapter asked for, so it is unset while the device is made.
    """
    from OpenGLContext.testing.glcontext import webgpu_unavailable

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    with pytest.MonkeyPatch.context() as environment:
        environment.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)
        for kind in ('software', 'hardware'):
            try:
                return WebGPUDevice.create(prefer='%s:%s' % (kind, backend))
            except DeviceUnavailable:
                continue
    pytest.skip('no %s adapter' % (backend,))


class TestTheGroups:
    def test_the_lit_groups_read_22_textures(self):
        assert textures_of(LIT_GROUPS) == devicepipelines.LIT_TEXTURES == 22

    def test_without_the_layers_they_read_16(self):
        lite = tuple(devicepipelines.lit_groups(group, layers=False) for group in LIT_GROUPS)
        assert textures_of(lite) == devicepipelines.LIT_TEXTURES_WITHOUT_LAYERS == 16

    def test_without_the_layers_no_binding_from_20_to_29_is_declared(self):
        lite = devicepipelines.lit_groups(devicepipelines.OBJECT_GROUP, layers=False)
        assert not {each.index for each in lite} & set(range(20, 30))
        assert {each.index for each in lite} >= {0, 1, 2, 16, 17, 31, 32, 33}

    def test_with_the_layers_the_group_is_the_one_given(self):
        assert devicepipelines.lit_groups(devicepipelines.OBJECT_GROUP, layers=True) is devicepipelines.OBJECT_GROUP

    def test_the_groups_that_have_no_layers_are_as_they_were(self):
        assert devicepipelines.lit_groups(devicepipelines.SHADOW_GROUP, layers=False) == devicepipelines.SHADOW_GROUP


def lit_wgsl(layers=True, blockers=True):
    """The lit surface's WGSL in a variant."""
    return slang.load(devicepipelines.LIT_MODULE, 'wgsl', devicepipelines.lit_defines(layers, blockers)).code


def object_bindings(text):
    """The bindings of the object group the WGSL ``text`` declares."""
    return {int(binding) for binding in re.findall(r'@binding\((\d+)\) @group\(1\)', text)}


class TestTheShader:
    def test_the_full_module_declares_the_layer_textures(self):
        text = lit_wgsl(layers=True)
        assert set(devicepipelines.LAYER_BINDINGS) <= object_bindings(text)
        assert re.search(r'var layer_texture0\w* : texture_2d<f32>', text) and re.search(r'var layer_volume\w* : texture_3d<f32>', text)
        assert re.search(r'textureSampleGrad\(\(?layer_texture0', text)

    def test_the_module_without_layers_declares_and_reads_none(self):
        text = lit_wgsl(layers=False)
        assert not set(devicepipelines.LAYER_BINDINGS) & object_bindings(text)
        assert not re.search(r'\blayer_(cube|volume|sampler|texture\d)', text)

    @pytest.mark.parametrize('layers', [True, False])
    @pytest.mark.parametrize('blockers', [True, False])
    def test_each_variant_compiles(self, layers, blockers):
        from OpenGLContext.testing.glcontext import webgpu_unavailable

        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

        device = WebGPUDevice.create(prefer='software')
        try:
            module = device.wgpu.create_shader_module(code=lit_wgsl(layers, blockers))
            assert module is not None
        finally:
            device.close()

    def test_only_a_device_that_reads_depth_texels_searches_for_blockers(self):
        assert 'blocker_depth' in lit_wgsl(blockers=True)
        assert 'blocker_depth' not in lit_wgsl(blockers=False)

    def test_the_conditions_are_the_ones_a_volume_module_uses(self):
        from OpenGLContext.passes import volumewgsl

        assert volumewgsl.conditioned is shadersource.conditioned


class TestTheDevicesLimit:
    @pytest.mark.parametrize('limit, fits', [(16, False), (21, False), (22, True), (24, True)])
    def test_the_layers_need_22_textures(self, limit, fits):
        assert devicepipelines.layers_fit(limit) is fits

    def test_a_device_with_fewer_than_16_cannot_make_the_lit_pipelines(self):
        with pytest.raises(DeviceUnavailable, match=r'16 sampled textures.*allows 15.*max-sampled-textures-per-shader-stage'):
            devicepipelines.layers_fit(15)

    def test_the_device_reports_the_limit(self):
        from OpenGLContext.testing.glcontext import webgpu_unavailable

        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

        device = WebGPUDevice.create(prefer='software')
        try:
            assert device.texture_stage_limit >= 16
            assert device.texture_stage_limit == int(device.wgpu.limits['max-sampled-textures-per-shader-stage'])
        finally:
            device.close()


class TestTheLayersOfAnOpenGLTexture:
    """wgpu's OpenGL backend takes a texture's view dimension from its layer count: 1 layer is a 2D texture, 6 a cube, a multiple of 6 above that cube array."""

    @pytest.mark.parametrize('layers, cube, allocated', [
        (0, False, 0), (1, False, 2), (2, False, 2), (5, False, 5), (6, False, 7), (7, False, 7), (12, False, 13), (13, False, 13),
        (6, True, 12), (12, True, 12), (18, True, 18),
    ])
    def test_an_array_is_given_a_layer_count_that_names_its_dimension(self, layers, cube, allocated):
        from OpenGLContext.renderapi.webgpu.device import gl_layers

        assert gl_layers(layers, cube) == allocated

    def test_an_opengl_device_makes_the_arrays_it_reads_as_arrays(self):
        device = a_device_on('opengl')
        try:
            made = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, layers=1)
            assert made.layers == 1 and made.wgpu.size[2] == 2
            cubes = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, layers=6, cube=True)
            assert cubes.layers == 6 and cubes.wgpu.size[2] == 12
            plain = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
            assert plain.wgpu.size[2] == 1
        finally:
            device.close()

    def test_a_vulkan_device_makes_the_layers_it_was_asked_for(self):
        device = a_device_on('vulkan')
        try:
            made = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, layers=1)
            assert made.wgpu.size[2] == 1
        finally:
            device.close()


class TestADeviceThatLacksWhatTheScenesAskFor:
    """Each scene is drawn, with the stated fallback, on a device that cannot do what it asks: here a lavapipe device made to report the limits of wgpu's OpenGL backend."""

    @pytest.fixture
    def limited(self, monkeypatch):
        """Makes the devices of this test report ``attributes``; ``can_render_to`` answers false for the formats named in ``unrenderable``."""
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice
        from OpenGLContext.testing.glcontext import webgpu_unavailable

        reason = webgpu_unavailable('software:vulkan')
        if reason:
            pytest.skip(reason)
        real = WebGPUDevice.create.__func__

        def make(unrenderable=(), **attributes):
            def create(cls, prefer='', environ=None, canvas=None):
                device = real(cls, prefer, environ, canvas)
                for name, value in attributes.items():
                    setattr(device, name, value)
                device.can_render_to = lambda format: format not in unrenderable
                return device

            monkeypatch.setattr(WebGPUDevice, 'create', classmethod(create))

        return make

    def draw(self, name, caplog):
        from tests.unit import test_webgpu_parity as parity
        from tests.helpers import scenes

        caplog.set_level('WARNING')
        picture, errors = parity.render('webgpu', parity.CASES[name](), size=scenes.SIZES.get(name, scenes.SIZE),
                                        **scenes.DEFINITIONS.get(name, {}), webgpuAdapter='software:vulkan')
        assert not errors
        assert picture.any()
        return picture, [record.getMessage() for record in caplog.records if record.levelname == 'WARNING']

    def test_scattering_without_a_float_target_is_drawn_without_the_scatter(self, limited, caplog):
        limited(unrenderable=(TextureFormat.RGBA32_FLOAT,))
        _picture, warnings = self.draw('two spheres that scatter', caplog)
        assert sum('cannot render to rgba32float' in each for each in warnings) == 1

    def test_a_depth_picture_without_depth_reads_is_all_far(self, limited, caplog):
        limited(depth_texel_reads=False)
        _picture, warnings = self.draw('a rendered texture of its depth', caplog)
        assert any('cannot read a depth texture' in each for each in warnings)

    def test_a_volume_without_depth_reads_is_drawn_over_what_is_in_front_of_it(self, limited, caplog):
        from tests.unit import test_webgpu_parity as parity
        from tests.unit import webgpu_volume_scenes as volumes

        limited(depth_texel_reads=False)
        name = 'volume behind an opaque box'
        picture, errors = parity.render('webgpu', volumes.SCENES[name](), size=volumes.SIZE, **volumes.DEFINITIONS[name],
                                        webgpuAdapter='software:vulkan')
        assert not errors and picture.any()

    def test_a_soft_spot_shadow_without_depth_reads_filters_over_a_fixed_radius(self, limited, caplog):
        picture, _warnings = self.draw('soft spot shadow', caplog)
        limited(depth_texel_reads=False)
        fixed, _warnings = self.draw('soft spot shadow', caplog)
        assert np.abs(fixed - picture).max() > 8

    def test_texture_layers_without_the_textures_to_bind_them_are_drawn_as_the_material(self, limited, caplog):
        picture, _warnings = self.draw('one layer', caplog)
        limited(texture_stage_limit=16)
        plain, warnings = self.draw('one layer', caplog)
        assert any('texture layers is drawn as its material alone' in each for each in warnings)
        assert np.abs(plain - picture).max() > 40

    def test_a_click_on_a_device_that_cannot_make_the_pick_targets_finds_nothing(self, limited, caplog):
        from tests.helpers import scenes
        from tests.unit import webgpu_picks

        limited(unrenderable=(TextureFormat.R32_FLOAT,))
        caplog.set_level('WARNING')
        found = webgpu_picks.picked('webgpu', scenes.PICK_SCENES['a row of shapes'](), points=[(48, 48)], webgpuAdapter='software:vulkan')
        assert found == {(48, 48): (None, 1.0)}
        assert any('a pointer event finds no object' in record.getMessage() for record in caplog.records)
