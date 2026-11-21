"""What a rendering API can do, as one object every pass asks.

The model is a pure function of the driver's version string, its GLSL string and
its extension names, so each device below is built from strings with no GL
context.  The live test at the end checks the same object against the context
the suite opens.
"""

import pytest

from OpenGLContext.renderapi import capabilities
from OpenGLContext.renderapi.capabilities import RenderCapabilities


class TestVersionStrings:
    @pytest.mark.parametrize(
        ('text', 'api', 'version'),
        [
            ('4.6.0 NVIDIA 550.54', 'gl', (4, 6)),
            ('4.1 Metal - 88', 'gl', (4, 1)),
            ('3.3 (Core Profile) Mesa 25.2.8', 'gl', (3, 3)),
            ('OpenGL ES 3.2 Mesa 25.2.8-0ubuntu0.24.04.5', 'gles', (3, 2)),
            ('OpenGL ES 3.0 (ANGLE 2.1.0)', 'gles', (3, 0)),
            ('OpenGL ES 3.1', 'gles', (3, 1)),
            (b'4.5.0 Mesa', 'gl', (4, 5)),
        ],
    )
    def test_the_api_and_version_are_read_from_the_driver_string(
        self, text, api, version
    ):
        assert capabilities.parse_version(text) == (api, version)

    @pytest.mark.parametrize('text', ['', 'unknown', 'OpenGL ES', None, b''])
    def test_a_string_with_no_version_is_refused(self, text):
        with pytest.raises(ValueError, match='version'):
            capabilities.parse_version(text)

    @pytest.mark.parametrize(
        ('text', 'number'),
        [
            ('4.60 NVIDIA', 460),
            ('3.30', 330),
            ('1.40', 140),
            ('OpenGL ES GLSL ES 3.20 Mesa 25.2.8', 320),
            ('OpenGL ES GLSL ES 3.00', 300),
            (b'4.10', 410),
        ],
    )
    def test_the_shading_language_version_is_the_number_a_version_line_names(
        self, text, number
    ):
        assert capabilities.parse_glsl_version(text) == number


def device(version, extensions=(), glsl=None, **limits):
    return RenderCapabilities.from_strings(
        version, extensions, glsl=glsl, limits=limits
    )


class TestTheDevice:
    def test_it_carries_the_api_the_version_and_the_shading_language(self):
        caps = device(
            'OpenGL ES 3.2 Mesa', glsl='OpenGL ES GLSL ES 3.20'
        )
        assert (caps.api, caps.version, caps.glsl_version) == ('gles', (3, 2), 320)

    def test_the_shading_language_defaults_to_the_one_a_version_ships_with(self):
        assert device('3.3 Mesa').glsl_version == 330
        assert device('4.6 Mesa').glsl_version == 460
        assert device('OpenGL ES 3.1').glsl_version == 310
        assert device('OpenGL ES 3.0').glsl_version == 300

    def test_a_limit_is_read_by_name_with_a_default(self):
        caps = device('4.6', max_texture_units=32)
        assert caps.limit('max_texture_units') == 32
        assert caps.limit('max_uniform_block_size', 16384) == 16384

    def test_extensions_are_kept_by_their_full_names(self):
        caps = device('4.1', ['GL_ARB_compute_shader', 'GL_KHR_debug'])
        assert 'GL_KHR_debug' in caps.extensions
        assert caps.has_extension('GL_KHR_debug')
        assert not caps.has_extension('GL_NV_mesh_shader')

    def test_two_devices_from_the_same_strings_are_equal(self):
        assert device('4.6', ['GL_KHR_debug']) == device('4.6', ['GL_KHR_debug'])
        assert device('4.6') != device('4.5')


class TestFeatures:
    def test_a_name_that_is_not_a_feature_is_an_error(self):
        with pytest.raises(KeyError, match='compute_shaders'):
            device('4.6').has('compute_shaders')

    def test_every_feature_is_listed_once(self):
        assert len(capabilities.FEATURES) == len(set(capabilities.FEATURES))
        assert 'compute' in capabilities.FEATURES

    @pytest.mark.parametrize(
        ('version', 'extensions', 'feature', 'present'),
        [
            # desktop: by version
            ('3.3', (), 'compute', False),
            ('4.3', (), 'compute', True),
            ('4.1', (), 'storage_buffers', False),
            ('4.3', (), 'storage_buffers', True),
            ('3.3', (), 'geometry_stage', True),
            ('3.3', (), 'tessellation', False),
            ('4.0', (), 'cube_map_array', True),
            ('3.3', (), 'immutable_storage', False),
            ('4.2', (), 'immutable_storage', True),
            ('3.3', (), 'polygon_mode', True),
            ('3.3', (), 'get_tex_image', True),
            ('3.2', (), 'depth_clamp', True),
            ('3.3', (), 'timer_query', True),
            ('3.3', (), 'base_vertex', True),
            ('3.3', (), 'npot_textures', True),
            ('OpenGL ES 3.0', (), 'npot_textures', True),
            # desktop: by extension
            ('3.3', ['GL_ARB_compute_shader'], 'compute', True),
            ('4.1', ['GL_ARB_texture_cube_map_array'], 'cube_map_array', True),
            ('4.1', ['GL_ARB_texture_storage'], 'immutable_storage', True),
            ('3.3', ['GL_EXT_texture_cube_map_array'], 'cube_map_array', False),
            # ES: by version
            ('OpenGL ES 3.0', (), 'compute', False),
            ('OpenGL ES 3.1', (), 'compute', True),
            ('OpenGL ES 3.1', (), 'storage_buffers', True),
            ('OpenGL ES 3.1', (), 'indirect_draw', True),
            ('OpenGL ES 3.0', (), 'immutable_storage', True),
            ('OpenGL ES 3.1', (), 'geometry_stage', False),
            ('OpenGL ES 3.2', (), 'geometry_stage', True),
            ('OpenGL ES 3.2', (), 'cube_map_array', True),
            ('OpenGL ES 3.2', (), 'texture_buffer', True),
            ('OpenGL ES 3.2', (), 'base_vertex', True),
            ('OpenGL ES 3.2', (), 'float_render_target', True),
            ('OpenGL ES 3.0', (), 'float_render_target', False),
            ('OpenGL ES 3.2', (), 'border_clamp', True),
            # ES: no desktop-only calls at any version
            ('OpenGL ES 3.2', (), 'polygon_mode', False),
            ('OpenGL ES 3.2', (), 'get_tex_image', False),
            ('OpenGL ES 3.2', (), 'get_buffer_sub_data', False),
            ('OpenGL ES 3.2', (), 'draw_buffer', False),
            ('OpenGL ES 3.2', (), 'point_size_state', False),
            ('OpenGL ES 3.2', (), 'program_point_size', False),
            # ES: by extension
            ('OpenGL ES 3.0', ['GL_EXT_color_buffer_float'], 'float_render_target', True),
            ('OpenGL ES 3.1', ['GL_EXT_geometry_shader'], 'geometry_stage', True),
            ('OpenGL ES 3.1', ['GL_OES_geometry_shader'], 'geometry_stage', True),
            ('OpenGL ES 3.1', ['GL_EXT_texture_cube_map_array'], 'cube_map_array', True),
            ('OpenGL ES 3.1', ['GL_EXT_depth_clamp'], 'depth_clamp', True),
            ('OpenGL ES 3.1', ['GL_EXT_clip_cull_distance'], 'clip_distance', True),
            ('OpenGL ES 3.1', ['GL_EXT_disjoint_timer_query'], 'timer_query', True),
            ('OpenGL ES 3.1', [], 'timer_query', False),
            ('OpenGL ES 3.1', ['GL_EXT_draw_elements_base_vertex'], 'base_vertex', True),
            ('OpenGL ES 3.1', ['GL_EXT_texture_border_clamp'], 'border_clamp', True),
            # an extension named for the other API does not count
            ('OpenGL ES 3.1', ['GL_ARB_texture_cube_map_array'], 'cube_map_array', False),
        ],
    )
    def test_a_feature_follows_the_version_or_an_extension(
        self, version, extensions, feature, present
    ):
        assert device(version, extensions).has(feature) is present

    def test_features_lists_what_the_device_has(self):
        caps = device('OpenGL ES 3.1')
        assert 'compute' in caps.features
        assert 'geometry_stage' not in caps.features
        assert caps.features == frozenset(
            f for f in capabilities.FEATURES if caps.has(f)
        )


class TestTheShadowView:
    """The shadow subsystem's own capabilities are a view of the device."""

    def test_an_es_31_device_has_gather_but_no_cube_array(self):
        from OpenGLContext.passes.shadowcaps import ShadowCapabilities

        caps = ShadowCapabilities.from_render_capabilities(
            device('OpenGL ES 3.1', max_texture_units=16)
        )
        assert caps.has_texture_gather
        assert not caps.has_cube_array
        assert caps.gl_version == (3, 1)

    def test_an_es_32_device_has_a_cube_array(self):
        from OpenGLContext.passes.shadowcaps import ShadowCapabilities

        caps = ShadowCapabilities.from_render_capabilities(device('OpenGL ES 3.2'))
        assert caps.has_cube_array

    def test_the_unit_limit_is_the_devices(self):
        from OpenGLContext.passes.shadowcaps import ShadowCapabilities

        caps = ShadowCapabilities.from_render_capabilities(
            device('OpenGL ES 3.1', max_texture_units=8)
        )
        assert caps.max_texture_units == 8
        # 8 units, 4 kept for material maps, 2 for the array samplers: one
        # cube sampler per light is all that is left, twice.
        assert caps.max_shadow_lights() == 2


def test_detection_on_the_suites_context_matches_its_version_string(gl_context):
    from OpenGL.GL import GL_VERSION, glGetString

    capabilities.reset_detected()
    caps = RenderCapabilities.detect()
    assert caps.detected
    assert (caps.api, caps.version) == capabilities.parse_version(glGetString(GL_VERSION))
    assert caps.limit('max_texture_units') >= 16
    assert RenderCapabilities.detect() is caps


def test_detection_with_no_context_is_not_remembered(monkeypatch):
    monkeypatch.setattr(capabilities, '_current_gl_context', lambda: None)
    monkeypatch.setattr(capabilities, '_query_driver', lambda: RenderCapabilities.from_strings('3.3'))
    capabilities.reset_detected()
    first = RenderCapabilities.detect()
    assert not first.detected
    assert (first.api, first.version) == ('gl', (3, 3))
