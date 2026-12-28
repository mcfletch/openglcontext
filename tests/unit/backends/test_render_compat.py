"""The fixed-function verbs of ``render.compat``, on the desktop backend and refused by the others.

The desktop cases run in a compatibility-profile context and read back what a verb set through
the driver's own queries, or draw into the window and read the picture.  The queries call
``OpenGL.GL`` directly: this module's subject is the compatibility profile.
"""
import numpy as np
import pytest
from OpenGL import GL
from OpenGL.error import GLError

from OpenGLContext.backends import for_api
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render.compat import (
    ArrayKind, Face, Feature, Light, MaterialComponent, MatrixStack, Primitive, StateGroup,
    TextureGeneration, TextureCombine, TextureFunction, TextureSource,
)
from OpenGLContext.render.device import DeviceUnavailable

SIZE = 16


@pytest.fixture
def compat(gl_context_compat):
    return render_compat.of(for_api('gl'))


@pytest.fixture
def canvas(compat):
    """The window, cleared to black with an identity camera, to draw into and read back"""
    GL.glViewport(0, 0, SIZE, SIZE)
    GL.glDisable(GL.GL_LIGHTING)
    GL.glDisable(GL.GL_CULL_FACE)
    GL.glDisable(GL.GL_DEPTH_TEST)
    for mode in (GL.GL_PROJECTION, GL.GL_MODELVIEW, GL.GL_TEXTURE):
        GL.glMatrixMode(mode)
        GL.glLoadIdentity()
    GL.glMatrixMode(GL.GL_MODELVIEW)
    GL.glClearColor(0.0, 0.0, 0.0, 1.0)
    GL.glClear(GL.GL_COLOR_BUFFER_BIT)
    return compat


def pixel(x, y):
    """The RGB of window pixel (x, y), 0 to 255"""
    GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
    data = GL.glReadPixels(x, y, 1, 1, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
    return tuple(int(value) for value in np.frombuffer(bytes(data), dtype=np.uint8))


def current_matrix(name):
    return np.asarray(GL.glGetDoublev(name)).reshape(4, 4)


class TestBackendsThatHaveNoFixedFunction:
    def test_the_gl_backend_answers_its_verbs(self):
        assert render_compat.of(for_api('gl')) is for_api('gl').compat

    @pytest.mark.parametrize('api', ['gles', 'webgpu'])
    def test_other_backends_refuse_with_the_reason(self, api):
        with pytest.raises(DeviceUnavailable, match='fixed-function'):
            render_compat.of(for_api(api))

    def test_a_backend_with_no_compat_attribute_is_refused_by_name(self):
        class Bare:
            api = 'bare'

        with pytest.raises(DeviceUnavailable, match='bare backend'):
            render_compat.of(Bare())

    def test_a_pass_holds_the_verbs_of_its_contexts_backend(self):
        from types import SimpleNamespace  # noqa: PLC0415 kept with its use

        from OpenGLContext.passes import _flat  # noqa: PLC0415 kept with its use

        fake = _flat.FlatPass.__new__(_flat.FlatPass)
        fake.context = SimpleNamespace(backend=for_api('gl'))
        assert fake.compat is for_api('gl').compat
        assert fake.compat is fake.compat
        assert render_compat.of_mode(fake) is fake.compat

    def test_a_pass_on_a_backend_without_the_pipeline_refuses(self):
        from types import SimpleNamespace  # noqa: PLC0415 kept with its use

        from OpenGLContext.passes import _flat  # noqa: PLC0415 kept with its use

        fake = _flat.FlatPass.__new__(_flat.FlatPass)
        fake.context = SimpleNamespace(backend=for_api('gles'))
        with pytest.raises(DeviceUnavailable, match='fixed-function'):
            fake.compat  # noqa: B018 the property raises
        with pytest.raises(DeviceUnavailable, match='fixed-function'):
            render_compat.of_mode(fake)

    def test_a_call_with_no_pass_asks_the_current_backend(self, compat):
        assert render_compat.of_mode(None) is compat
        assert render_compat.current() is compat

    def test_primitive_reads_numbers_the_polygon_sides_field_uses(self):
        assert render_compat.Primitive.of(8) is Primitive.QUAD_STRIP
        assert render_compat.Primitive.of(Primitive.QUADS) is Primitive.QUADS
        with pytest.raises(ValueError):
            render_compat.Primitive.of(99)


class TestMatrices:
    def test_translate_multiplies_the_current_matrix(self, compat):
        compat.matrix_mode(MatrixStack.MODELVIEW)
        compat.load_identity()
        compat.translate(1.0, 2.0, 3.0)
        assert current_matrix(GL.GL_MODELVIEW_MATRIX)[3, :3].tolist() == [1.0, 2.0, 3.0]

    def test_rotate_and_scale_compose(self, compat):
        compat.load_identity()
        compat.scale(2.0, 2.0, 2.0)
        compat.rotate(90.0, 0.0, 0.0, 1.0)
        got = current_matrix(GL.GL_MODELVIEW_MATRIX)
        assert got[0, :2] == pytest.approx([0.0, 2.0], abs=1e-6)

    def test_load_matrix_takes_either_precision(self, compat):
        matrix = np.eye(4)
        matrix[3, :3] = (4.0, 5.0, 6.0)
        for dtype in (np.float32, np.float64):
            compat.load_identity()
            compat.load_matrix(matrix.astype(dtype))
            assert current_matrix(GL.GL_MODELVIEW_MATRIX)[3, :3].tolist() == [4.0, 5.0, 6.0]

    def test_mult_matrix_takes_either_precision(self, compat):
        matrix = np.eye(4)
        matrix[3, 0] = 2.0
        for dtype in (np.float32, np.float64):
            compat.load_identity()
            compat.mult_matrix(matrix.astype(dtype))
            compat.mult_matrix(matrix.astype(dtype))
            assert current_matrix(GL.GL_MODELVIEW_MATRIX)[3, 0] == 4.0

    @pytest.mark.parametrize('dtype', ['d', 'f'])
    @pytest.mark.parametrize('multiply', [False, True])
    def test_a_matrix_of_either_precision_loads_without_a_copy(self, compat, dtype, multiply):
        """Path matrices are float64 and core's camera-relative ones float32; neither is copied"""
        import OpenGL  # noqa: PLC0415 the copy switch is the module's own
        matrix = np.arange(16, dtype=dtype).reshape(4, 4) + 1
        was, OpenGL.ERROR_ON_COPY = OpenGL.ERROR_ON_COPY, True
        try:
            compat.load_identity()
            (compat.mult_matrix if multiply else compat.load_matrix)(matrix)
        finally:
            OpenGL.ERROR_ON_COPY = was
        assert current_matrix(GL.GL_MODELVIEW_MATRIX) == pytest.approx(matrix.astype('d'))

    def test_stacks_are_separate(self, compat):
        compat.matrix_mode(MatrixStack.TEXTURE)
        compat.load_identity()
        compat.translate(0.5, 0.0, 0.0)
        compat.matrix_mode(MatrixStack.MODELVIEW)
        compat.load_identity()
        assert compat.get_matrix(MatrixStack.TEXTURE)[3, 0] == 0.5
        assert compat.get_matrix(MatrixStack.MODELVIEW)[3, 0] == 0.0
        compat.matrix_mode(MatrixStack.TEXTURE)
        compat.load_identity()
        compat.matrix_mode(MatrixStack.MODELVIEW)

    def test_pop_restores_what_push_saved(self, compat):
        compat.load_identity()
        token = compat.push_matrix()
        compat.translate(9.0, 0.0, 0.0)
        compat.pop_matrix(token)
        assert token is None
        assert compat.get_matrix(MatrixStack.MODELVIEW)[3, 0] == 0.0

    # The driver does not always report an overflow on the call that made it, which a context reports
    # for the first fill of some of its stacks and not for others: each case is a context of its own.
    @pytest.mark.parametrize('stack, depth_query', [
        *[(MatrixStack.MODELVIEW, GL.GL_MAX_MODELVIEW_STACK_DEPTH)] * 30,
        (MatrixStack.PROJECTION, GL.GL_MAX_PROJECTION_STACK_DEPTH),
        (MatrixStack.TEXTURE, GL.GL_MAX_TEXTURE_STACK_DEPTH)])
    def test_a_full_stack_saves_the_matrix_in_the_token(self, compat, stack, depth_query):
        compat.matrix_mode(stack)
        try:
            compat.load_identity()
            depth = int(GL.glGetIntegerv(depth_query))
            tokens = [compat.push_matrix() for _ in range(depth - 1)]
            assert all(token is None for token in tokens)
            compat.translate(7.0, 0.0, 0.0)
            token = compat.push_matrix()
            assert token is not None
            compat.translate(1.0, 0.0, 0.0)
            compat.pop_matrix(token)
            assert compat.get_matrix(stack)[3, 0] == 7.0
            for _ in range(depth - 1):
                compat.pop_matrix()
            assert GL.glGetError() == GL.GL_NO_ERROR
        finally:
            compat.load_identity()
            compat.matrix_mode(MatrixStack.MODELVIEW)

    def test_orthographic_multiplies_a_projection(self, compat):
        compat.matrix_mode(MatrixStack.PROJECTION)
        compat.load_identity()
        compat.orthographic(0, 10, 0, 10, -1, 1)
        got = compat.get_matrix(MatrixStack.PROJECTION)
        compat.load_identity()
        compat.matrix_mode(MatrixStack.MODELVIEW)
        assert got[0, 0] == pytest.approx(0.2)
        assert got[3, 0] == pytest.approx(-1.0)


class TestState:
    @pytest.mark.parametrize('feature, constant', [
        (Feature.LIGHTING, GL.GL_LIGHTING),
        (Feature.COLOR_MATERIAL, GL.GL_COLOR_MATERIAL),
        (Feature.NORMALIZE, GL.GL_NORMALIZE),
        (Feature.POLYGON_STIPPLE, GL.GL_POLYGON_STIPPLE),
        (Feature.LINE_STIPPLE, GL.GL_LINE_STIPPLE),
        (Feature.TEXTURE_GEN_S, GL.GL_TEXTURE_GEN_S),
        (Feature.DEPTH_TEST, GL.GL_DEPTH_TEST),
        (Feature.CULL_FACE, GL.GL_CULL_FACE),
        (Feature.BLEND, GL.GL_BLEND),
    ])
    def test_features_switch_what_they_name(self, compat, feature, constant):
        compat.enable(feature)
        assert GL.glIsEnabled(constant)
        assert compat.is_enabled(feature)
        compat.disable(feature)
        assert not GL.glIsEnabled(constant)
        assert not compat.is_enabled(feature)

    def test_front_face_and_cull_face(self, compat):
        compat.set_front_face(True)
        assert int(GL.glGetIntegerv(GL.GL_FRONT_FACE)) == GL.GL_CW
        compat.set_front_face(False)
        assert int(GL.glGetIntegerv(GL.GL_FRONT_FACE)) == GL.GL_CCW
        compat.set_cull_face(Face.FRONT)
        assert int(GL.glGetIntegerv(GL.GL_CULL_FACE_MODE)) == GL.GL_FRONT
        compat.set_cull_face(Face.BACK)

    def test_depth_function_and_mask(self, compat):
        compat.set_depth_function('lequal')
        assert int(GL.glGetIntegerv(GL.GL_DEPTH_FUNC)) == GL.GL_LEQUAL
        compat.set_depth_function('less')
        compat.set_depth_mask(False)
        assert compat.depth_mask() is False
        compat.set_depth_mask(True)
        assert compat.depth_mask() is True

    def test_blend_function(self, compat):
        compat.set_blend_function('src-alpha', 'one-minus-src-alpha')
        assert int(GL.glGetIntegerv(GL.GL_BLEND_SRC_ALPHA)) == GL.GL_SRC_ALPHA
        assert int(GL.glGetIntegerv(GL.GL_BLEND_DST_ALPHA)) == GL.GL_ONE_MINUS_SRC_ALPHA

    def test_polygon_mode_and_shade_model(self, compat):
        compat.set_polygon_mode(True)
        assert GL.glGetIntegerv(GL.GL_POLYGON_MODE).tolist() == [GL.GL_LINE, GL.GL_LINE]
        compat.set_polygon_mode(False)
        compat.set_shade_model(False)
        assert int(GL.glGetIntegerv(GL.GL_SHADE_MODEL)) == GL.GL_FLAT
        compat.set_shade_model(True)
        assert int(GL.glGetIntegerv(GL.GL_SHADE_MODEL)) == GL.GL_SMOOTH

    def test_point_size_and_line_width_and_stipple(self, compat):
        compat.set_point_size(3.0)
        assert float(GL.glGetFloatv(GL.GL_POINT_SIZE)) == 3.0
        compat.set_point_size(1.0)
        compat.set_line_width(2.0)
        assert float(GL.glGetFloatv(GL.GL_LINE_WIDTH)) == 2.0
        compat.set_line_width(1.0)
        compat.set_line_stipple(2, 0x0F0F)
        assert int(GL.glGetIntegerv(GL.GL_LINE_STIPPLE_PATTERN)) == 0x0F0F
        assert int(GL.glGetIntegerv(GL.GL_LINE_STIPPLE_REPEAT)) == 2

    def test_point_attenuation(self, compat):
        compat.set_point_attenuation(2.0, 8.0, (1.0, 0.5, 0.25))
        assert float(GL.glGetFloatv(GL.GL_POINT_SIZE_MIN)) == 2.0
        assert float(GL.glGetFloatv(GL.GL_POINT_SIZE_MAX)) == 8.0
        assert GL.glGetFloatv(GL.GL_POINT_DISTANCE_ATTENUATION).tolist() == [1.0, 0.5, 0.25]
        compat.set_point_attenuation(0.0, 1.0, (1.0, 0.0, 0.0))

    def test_point_sprite_switches_coordinate_replacement(self, compat):
        compat.set_point_sprite(True)
        assert GL.glIsEnabled(GL.GL_POINT_SPRITE)
        assert GL.glGetTexEnviv(GL.GL_POINT_SPRITE, GL.GL_COORD_REPLACE)
        compat.set_point_sprite(False)
        assert not GL.glIsEnabled(GL.GL_POINT_SPRITE)

    def test_attribute_push_restores_what_the_body_changed(self, compat):
        compat.enable(Feature.LIGHTING)
        compat.push_attributes(StateGroup.ENABLE | StateGroup.CURRENT)
        compat.disable(Feature.LIGHTING)
        compat.set_color(0.25, 0.5, 0.75)
        compat.pop_attributes()
        assert compat.is_enabled(Feature.LIGHTING)
        compat.disable(Feature.LIGHTING)

    def test_the_whole_attribute_stack_restores_depth_writes(self, compat):
        compat.push_attributes()
        compat.set_depth_mask(False)
        compat.pop_attributes()
        assert compat.depth_mask() is True

    def test_client_attribute_push_restores_array_enables(self, compat):
        compat.push_client_attributes()
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        compat.pop_client_attributes()
        assert not GL.glIsEnabled(GL.GL_VERTEX_ARRAY)


class TestLighting:
    def test_set_color(self, compat):
        compat.set_color(0.25, 0.5, 0.75)
        assert GL.glGetFloatv(GL.GL_CURRENT_COLOR).tolist() == [0.25, 0.5, 0.75, 1.0]
        compat.set_color(0.25, 0.5, 0.75, 0.5)
        assert GL.glGetFloatv(GL.GL_CURRENT_COLOR)[3] == 0.5

    def test_set_color_bytes(self, compat):
        compat.set_color_bytes(np.array([255, 0, 0, 255], dtype=np.uint8))
        assert GL.glGetFloatv(GL.GL_CURRENT_COLOR).tolist() == [1.0, 0.0, 0.0, 1.0]

    def test_set_normal(self, compat):
        compat.set_normal(0.0, 1.0, 0.0)
        assert GL.glGetFloatv(GL.GL_CURRENT_NORMAL).tolist() == [0.0, 1.0, 0.0]

    def test_set_material_sets_only_what_it_is_given(self, compat):
        compat.set_material(Face.FRONT_AND_BACK, diffuse=(0.1, 0.2, 0.3, 1.0), ambient=(0.0, 0.0, 0.0, 1.0),
                            specular=(0.4, 0.5, 0.6, 1.0), emission=(0.7, 0.8, 0.9, 1.0), shininess=32.0)
        assert GL.glGetMaterialfv(GL.GL_FRONT, GL.GL_DIFFUSE).tolist() == pytest.approx([0.1, 0.2, 0.3, 1.0])
        assert GL.glGetMaterialfv(GL.GL_BACK, GL.GL_EMISSION).tolist() == pytest.approx([0.7, 0.8, 0.9, 1.0])
        assert float(GL.glGetMaterialfv(GL.GL_FRONT, GL.GL_SHININESS)) == 32.0
        compat.set_material(Face.FRONT, diffuse=(1.0, 1.0, 1.0, 1.0))
        assert GL.glGetMaterialfv(GL.GL_FRONT, GL.GL_SPECULAR).tolist() == pytest.approx([0.4, 0.5, 0.6, 1.0])
        assert GL.glGetMaterialfv(GL.GL_BACK, GL.GL_DIFFUSE).tolist() == pytest.approx([0.1, 0.2, 0.3, 1.0])

    def test_color_material_names_the_driven_component(self, compat):
        compat.color_material(MaterialComponent.AMBIENT_AND_DIFFUSE)
        assert int(GL.glGetIntegerv(GL.GL_COLOR_MATERIAL_PARAMETER)) == GL.GL_AMBIENT_AND_DIFFUSE
        compat.color_material(MaterialComponent.DIFFUSE)
        assert int(GL.glGetIntegerv(GL.GL_COLOR_MATERIAL_PARAMETER)) == GL.GL_DIFFUSE

    def test_light_model(self, compat):
        compat.light_model(two_sided=True, local_viewer=True)
        assert GL.glGetBooleanv(GL.GL_LIGHT_MODEL_TWO_SIDE)
        assert GL.glGetBooleanv(GL.GL_LIGHT_MODEL_LOCAL_VIEWER)
        compat.light_model(two_sided=False, local_viewer=False)
        assert not GL.glGetBooleanv(GL.GL_LIGHT_MODEL_TWO_SIDE)

    def test_lights_are_switched_by_index(self, compat):
        compat.set_light_enabled(2, True)
        assert GL.glIsEnabled(GL.GL_LIGHT2)
        compat.set_light_enabled(2, False)
        assert not GL.glIsEnabled(GL.GL_LIGHT2)

    def test_a_desktop_programs_light_constant_names_the_same_light(self, compat):
        compat.set_light_enabled(GL.GL_LIGHT0 + 3, True)
        assert GL.glIsEnabled(GL.GL_LIGHT3)
        compat.set_light_enabled(3, False)
        assert not GL.glIsEnabled(GL.GL_LIGHT3)

    def test_light_colors_position_attenuation_and_spot(self, compat):
        compat.load_identity()
        compat.set_light_color(1, Light.AMBIENT, (0.1, 0.2, 0.3, 1.0))
        compat.set_light_color(1, Light.DIFFUSE, (0.4, 0.5, 0.6, 1.0))
        compat.set_light_color(1, Light.SPECULAR, (0.7, 0.8, 0.9, 1.0))
        compat.set_light_position(1, (1.0, 2.0, 3.0, 1.0))
        compat.set_light_attenuation(1, 1.0, 0.5, 0.25)
        compat.set_light_spot(1, (0.0, 0.0, -1.0), 30.0, 4.0)
        assert GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_AMBIENT).tolist() == pytest.approx([0.1, 0.2, 0.3, 1.0])
        assert GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_DIFFUSE).tolist() == pytest.approx([0.4, 0.5, 0.6, 1.0])
        assert GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_SPECULAR).tolist() == pytest.approx([0.7, 0.8, 0.9, 1.0])
        assert GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_POSITION).tolist() == pytest.approx([1.0, 2.0, 3.0, 1.0])
        assert float(GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_CONSTANT_ATTENUATION)) == 1.0
        assert float(GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_LINEAR_ATTENUATION)) == 0.5
        assert float(GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_QUADRATIC_ATTENUATION)) == 0.25
        assert GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_SPOT_DIRECTION).tolist() == pytest.approx([0.0, 0.0, -1.0])
        assert float(GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_SPOT_CUTOFF)) == 30.0
        assert float(GL.glGetLightfv(GL.GL_LIGHT1, GL.GL_SPOT_EXPONENT)) == 4.0

    def test_a_lit_surface_takes_the_material_and_light(self, canvas):
        canvas.enable(Feature.LIGHTING)
        canvas.set_light_enabled(0, True)
        canvas.set_light_color(0, Light.DIFFUSE, (1.0, 1.0, 1.0, 1.0))
        canvas.set_light_color(0, Light.AMBIENT, (0.0, 0.0, 0.0, 1.0))
        canvas.set_light_position(0, (0.0, 0.0, 1.0, 0.0))
        canvas.set_material(Face.FRONT_AND_BACK, diffuse=(0.0, 1.0, 0.0, 1.0), ambient=(0, 0, 0, 1),
                            specular=(0, 0, 0, 1), emission=(0, 0, 0, 1), shininess=0.0)
        quad = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], dtype=np.float32)
        canvas.draw_immediate(Primitive.QUADS, quad, normals=(0.0, 0.0, 1.0))
        canvas.set_light_enabled(0, False)
        canvas.disable(Feature.LIGHTING)
        assert pixel(8, 8) == (0, 255, 0)

    def test_a_clip_plane_discards_one_side(self, canvas):
        assert canvas.max_clip_planes() >= 6
        canvas.set_clip_plane(0, (1.0, 0.0, 0.0, 0.0))
        canvas.set_color(1.0, 1.0, 1.0)
        quad = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], dtype=np.float32)
        canvas.draw_immediate(Primitive.QUADS, quad)
        canvas.set_clip_plane_enabled(0, False)
        assert pixel(12, 8) == (255, 255, 255)
        assert pixel(3, 8) == (0, 0, 0)


class TestTextureClamp:
    def _wraps(self):
        return tuple(int(GL.glGetTexParameteriv(GL.GL_TEXTURE_2D, name))
                     for name in (GL.GL_TEXTURE_WRAP_S, GL.GL_TEXTURE_WRAP_T))

    def test_the_legacy_clamp_is_set_on_the_axes_asked_and_only_those(self, compat):
        GL.glBindTexture(GL.GL_TEXTURE_2D, GL.glGenTextures(1))
        compat.set_texture_clamp(True, False)
        assert self._wraps() == (GL.GL_CLAMP, GL.GL_REPEAT)
        compat.set_texture_clamp(False, True)
        assert self._wraps() == (GL.GL_CLAMP, GL.GL_CLAMP)
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)


class TestTextureEnvironment:
    def _env(self, name):
        return int(GL.glGetTexEnviv(GL.GL_TEXTURE_ENV, name))

    @pytest.mark.parametrize('function, mode', [
        (TextureFunction.MODULATE, GL.GL_MODULATE), (TextureFunction.REPLACE, GL.GL_REPLACE),
        (TextureFunction.DECAL, GL.GL_DECAL), (TextureFunction.ADD, GL.GL_ADD),
    ])
    def test_direct_functions_set_the_environment_mode(self, compat, function, mode):
        compat.set_texture_function(function)
        assert self._env(GL.GL_TEXTURE_ENV_MODE) == mode
        compat.reset_texture_environment()

    @pytest.mark.parametrize('function, combine', [
        (TextureFunction.ADD_SIGNED, GL.GL_ADD_SIGNED), (TextureFunction.SUBTRACT, GL.GL_SUBTRACT),
    ])
    def test_the_other_functions_go_through_the_combiner(self, compat, function, combine):
        compat.set_texture_function(function)
        assert self._env(GL.GL_TEXTURE_ENV_MODE) == GL.GL_COMBINE
        assert self._env(GL.GL_COMBINE_RGB) == combine
        compat.reset_texture_environment()

    def test_combiners_set_sources_and_reset_restores_the_initial_environment(self, compat):
        compat.set_texture_combiners(
            TextureCombine(TextureFunction.REPLACE, (TextureSource.PRIMARY_COLOR,)),
            TextureCombine(TextureFunction.MODULATE, (TextureSource.PRIMARY_COLOR, TextureSource.TEXTURE)))
        assert self._env(GL.GL_TEXTURE_ENV_MODE) == GL.GL_COMBINE
        assert self._env(GL.GL_COMBINE_RGB) == GL.GL_REPLACE
        assert self._env(GL.GL_SRC0_RGB) == GL.GL_PRIMARY_COLOR
        assert self._env(GL.GL_COMBINE_ALPHA) == GL.GL_MODULATE
        assert self._env(GL.GL_SRC1_ALPHA) == GL.GL_TEXTURE
        compat.reset_texture_environment()
        assert self._env(GL.GL_TEXTURE_ENV_MODE) == GL.GL_MODULATE
        assert self._env(GL.GL_SRC0_RGB) == GL.GL_TEXTURE
        assert self._env(GL.GL_SRC1_ALPHA) == GL.GL_PREVIOUS

    def test_object_linear_generation_sets_the_object_plane(self, compat):
        compat.set_texture_generation('s', TextureGeneration.OBJECT_LINEAR, (0.5, 0.0, 0.0, 0.0))
        assert int(GL.glGetTexGeniv(GL.GL_S, GL.GL_TEXTURE_GEN_MODE)) == GL.GL_OBJECT_LINEAR
        assert GL.glGetTexGenfv(GL.GL_S, GL.GL_OBJECT_PLANE).tolist() == [0.5, 0.0, 0.0, 0.0]

    def test_eye_linear_generation_is_in_the_eye_frame_whatever_the_matrix_is(self, compat):
        compat.load_identity()
        compat.translate(5.0, 0.0, 0.0)
        compat.set_texture_generation('t', TextureGeneration.EYE_LINEAR, (0.0, 1.0, 0.0, 0.25))
        assert int(GL.glGetTexGeniv(GL.GL_T, GL.GL_TEXTURE_GEN_MODE)) == GL.GL_EYE_LINEAR
        assert GL.glGetTexGenfv(GL.GL_T, GL.GL_EYE_PLANE).tolist() == [0.0, 1.0, 0.0, 0.25]
        assert compat.get_matrix(MatrixStack.MODELVIEW)[3, 0] == 5.0
        compat.load_identity()

    def test_reflection_map_generation(self, compat):
        compat.set_texture_generation('r', TextureGeneration.REFLECTION_MAP)
        assert int(GL.glGetTexGeniv(GL.GL_R, GL.GL_TEXTURE_GEN_MODE)) == GL.GL_REFLECTION_MAP

    def test_texture_units(self, compat):
        assert compat.max_texture_units() >= 2


class TestDrawing:
    def test_immediate_vertices_with_a_colour_each(self, canvas):
        quad = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], dtype=np.float32)
        colors = np.array([(1, 0, 0)] * 4, dtype=np.float32)
        canvas.draw_immediate(Primitive.QUADS, quad, colors=colors)
        assert pixel(8, 8) == (255, 0, 0)

    def test_immediate_vertices_with_one_colour_for_all(self, canvas):
        triangle = np.array([(-1, -1), (3, -1), (-1, 3)], dtype=np.float32)
        canvas.draw_immediate(Primitive.TRIANGLES, triangle, colors=(0.0, 0.0, 1.0, 1.0))
        assert pixel(2, 2) == (0, 0, 255)

    def test_immediate_vertices_take_texture_coordinates(self, canvas):
        triangle = np.array([(-1, -1, 0), (3, -1, 0), (-1, 3, 0)], dtype=np.float32)
        canvas.draw_immediate(Primitive.TRIANGLES, triangle, texcoords=np.zeros((3, 2), dtype=np.float32))
        assert GL.glGetFloatv(GL.GL_CURRENT_TEXTURE_COORDS).tolist() == [0.0, 0.0, 0.0, 1.0]

    def test_immediate_names_a_primitive_a_core_context_lacks(self, canvas):
        strip = np.array([(-1, -1, 0), (-1, 1, 0), (1, -1, 0), (1, 1, 0)], dtype=np.float32)
        canvas.set_color(1.0, 1.0, 0.0)
        canvas.draw_immediate(Primitive.QUAD_STRIP, strip)
        assert pixel(8, 8) == (255, 255, 0)

    def test_an_empty_immediate_draw_makes_no_error(self, canvas):
        canvas.draw_immediate(Primitive.TRIANGLES, np.zeros((0, 3), dtype=np.float32))
        canvas.draw_immediate(Primitive.POINTS, [], colors=[], normals=[], texcoords=[])
        assert pixel(8, 8) == (0, 0, 0)

    def test_client_arrays_draw_with_arrays(self, canvas):
        vertices = np.array([(-1, -1, 0), (3, -1, 0), (-1, 3, 0)], dtype=np.float32)
        colors = np.array([(0, 1, 0)] * 3, dtype=np.float32)
        canvas.set_array(ArrayKind.VERTEX, vertices)
        canvas.set_array(ArrayKind.COLOR, colors, components=3)
        try:
            canvas.draw_arrays(Primitive.TRIANGLES, 0, 3)
        finally:
            canvas.disable_arrays(ArrayKind.VERTEX, ArrayKind.COLOR)
        assert pixel(2, 2) == (0, 255, 0)
        assert not GL.glIsEnabled(GL.GL_VERTEX_ARRAY)

    @pytest.mark.parametrize('dtype', [np.uint16, np.uint32])
    def test_client_arrays_draw_with_indices_of_either_size(self, canvas, dtype):
        vertices = np.array([(5, 5, 0), (-1, -1, 0), (3, -1, 0), (-1, 3, 0)], dtype=np.float32)
        canvas.set_color(1.0, 0.0, 1.0)
        canvas.set_array(ArrayKind.VERTEX, vertices)
        try:
            canvas.draw_elements(Primitive.TRIANGLES, np.array([1, 2, 3], dtype=dtype))
        finally:
            canvas.disable_arrays(ArrayKind.VERTEX)
        assert pixel(2, 2) == (255, 0, 255)

    def test_double_precision_arrays(self, canvas):
        vertices = np.array([(-1, -1), (3, -1), (-1, 3)], dtype=np.float64)
        canvas.set_color(0.0, 1.0, 1.0)
        canvas.set_array(ArrayKind.VERTEX, vertices, components=2, double=True)
        try:
            canvas.draw_arrays(Primitive.TRIANGLES, 0, 3)
        finally:
            canvas.disable_arrays(ArrayKind.VERTEX)
        assert pixel(2, 2) == (0, 255, 255)

    def test_normal_texcoord_arrays_and_interleaved_arrays_are_accepted(self, canvas):
        data = np.array([
            (0, 0, 0, 0, 1, -1, -1, 0),
            (1, 0, 0, 0, 1, 3, -1, 0),
            (0, 1, 0, 0, 1, -1, 3, 0),
        ], dtype=np.float32)
        canvas.set_color(1.0, 1.0, 1.0)
        canvas.push_client_attributes()
        try:
            canvas.interleaved_arrays('T2F_N3F_V3F', data)
            canvas.draw_arrays(Primitive.TRIANGLES, 0, 3)
        finally:
            canvas.pop_client_attributes()
        assert pixel(2, 2) == (255, 255, 255)
        normals = np.array([(0, 0, 1)] * 3, dtype=np.float32)
        texcoords = np.zeros((3, 2), dtype=np.float32)
        canvas.set_array(ArrayKind.NORMAL, normals)
        canvas.set_array(ArrayKind.TEXCOORD, texcoords)
        assert GL.glIsEnabled(GL.GL_NORMAL_ARRAY)
        assert GL.glIsEnabled(GL.GL_TEXTURE_COORD_ARRAY)
        canvas.disable_arrays(ArrayKind.NORMAL, ArrayKind.TEXCOORD)

    def test_two_component_positions_draw_in_the_plane(self, canvas):
        canvas.set_color(1.0, 0.5, 0.0)
        canvas.draw_immediate(Primitive.QUADS, ((-1, -1), (1, -1), (1, 1), (-1, 1)))
        assert pixel(8, 8) == pytest.approx((255, 128, 0), abs=1)  # a half is rounded either way

    def test_a_display_list_can_draw_as_it_is_compiled(self, canvas):
        name = canvas.create_list()
        canvas.begin_list(name, execute=True)
        canvas.set_color(1.0, 0.0, 1.0)
        canvas.draw_immediate(Primitive.QUADS, ((-1, -1), (1, -1), (1, 1), (-1, 1)))
        canvas.end_list()
        assert pixel(8, 8) == (255, 0, 255)
        canvas.delete_list(name)

    def test_glut_teapot_availability_is_a_bool(self, compat):
        assert compat.glut_teapot_available() in (True, False)

    def test_a_display_list_replays_what_was_compiled(self, canvas):
        name = canvas.create_list()
        canvas.begin_list(name)
        canvas.set_color(1.0, 0.0, 0.0)
        quad = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], dtype=np.float32)
        canvas.draw_immediate(Primitive.QUADS, quad)
        canvas.end_list()
        assert pixel(8, 8) == (0, 0, 0)
        canvas.call_list(name)
        assert pixel(8, 8) == (255, 0, 0)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        canvas.call_lists(np.array([name], dtype=np.uint32))
        assert pixel(8, 8) == (255, 0, 0)
        canvas.delete_list(name)
        assert not GL.glIsList(name)

    def test_the_raster_position_moves_by_bitmap_advances(self, canvas):
        canvas.set_raster_position(0.0, 0.0, 0.0)
        before = GL.glGetFloatv(GL.GL_CURRENT_RASTER_POSITION)[:2].tolist()
        canvas.move_raster(3.0, 2.0)
        after = GL.glGetFloatv(GL.GL_CURRENT_RASTER_POSITION)[:2].tolist()
        assert after == pytest.approx([before[0] + 3.0, before[1] + 2.0])

    def test_pixels_are_drawn_at_the_raster_position(self, canvas):
        canvas.set_pixel_alignment(1)
        canvas.set_raster_position(-1.0, -1.0, 0.0)
        data = np.zeros((2, 2, 4), dtype=np.uint8)
        data[:] = (255, 0, 0, 255)
        canvas.draw_pixels(2, 2, 4, data)
        assert pixel(0, 0) == (255, 0, 0)
        assert int(GL.glGetIntegerv(GL.GL_UNPACK_ALIGNMENT)) == 1
        with pytest.raises(ValueError, match='2, 3 or 4'):
            canvas.draw_pixels(1, 1, 5, data)

    def test_a_bitmap_sets_pixels_in_the_current_colour(self, canvas):
        canvas.set_color(0.0, 1.0, 0.0)
        canvas.set_pixel_alignment(1)
        canvas.set_raster_position(-1.0, -1.0, 0.0)
        canvas.draw_bitmap(8, 1, (0.0, 0.0), (8.0, 0.0), np.array([0xFF], dtype=np.uint8))
        assert pixel(3, 0) == (0, 255, 0)
        assert pixel(3, 1) == (0, 0, 0)
