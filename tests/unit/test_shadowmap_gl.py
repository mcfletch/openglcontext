"""In-process real-GL lifecycle tests for the shadow-map depth FBOs.

:class:`ShadowMapArray` (directional CSM cascades), :class:`ShadowMapCubeArray`
(packed point-light cubes) and :class:`ShadowMapCube` (single-cube fallback) are
pure GL depth-texture holders. These drive their create / bind / resize /
completeness-check / cleanup lifecycle against a hidden GLFW core context, plus
the driver-defensive branches via monkeypatch. The GL-call-shape (mocked)
assertions live in test_shadowmap.py.
"""

import pytest


from OpenGL.GL import (
    GL_DRAW_FRAMEBUFFER_BINDING, GL_FRAMEBUFFER, GL_FRAMEBUFFER_COMPLETE, GL_MAX_TEXTURE_IMAGE_UNITS, GL_VERSION,
    GL_VIEWPORT, GL_DEPTH, glCheckFramebufferStatus, glClearBufferfv, glGetIntegerv, glGetString, glViewport,
)
from OpenGLContext.render.device import DeviceUnavailable

from OpenGLContext.backends.common import resources as common_resources
from OpenGLContext.render import backend as render_backend
from OpenGLContext.passes import shadowmap
from OpenGLContext.passes.shadowmap import (
    ShadowMapArray, ShadowMapCubeArray, ShadowMapCube,
)
from OpenGLContext.render import state as render_state


def _api():
    """The binding the current backend draws through, which a test replaces an entry point of."""
    return render_backend.current_gl().resource_kit.api


@pytest.fixture
def gl_context(gl_window):
    """4.1 rather than 3.3: the shadow pass wants the later GLSL."""
    return gl_window('shadowmap', version=(4, 1))


def _complete():
    return int(glCheckFramebufferStatus(GL_FRAMEBUFFER)) == GL_FRAMEBUFFER_COMPLETE


# --------------------------------------------------------------------------- #
# the pass puts the framebuffer and viewport back
# --------------------------------------------------------------------------- #
@pytest.mark.usefixtures('gl_context')
def test_unbind_puts_the_framebuffer_and_viewport_back():
    glViewport(0, 0, 40, 30)
    render_state.cache().forget_framebuffers()
    arr = ShadowMapArray(size=64, layers=2)
    assert arr.bind_layer(1) is True
    assert int(glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING)) != 0
    assert tuple(int(v) for v in glGetIntegerv(GL_VIEWPORT)) == (0, 0, 64, 64)
    arr.unbind()
    assert int(glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING)) == 0
    assert tuple(int(v) for v in glGetIntegerv(GL_VIEWPORT)) == (0, 0, 40, 30)
    arr.unbind()                      # ending again does nothing
    arr.cleanup()


@pytest.mark.usefixtures('gl_context')
def test_binding_another_layer_ends_the_pass_before():
    arr = ShadowMapArray(size=64, layers=3)
    assert arr.bind_layer(0) is True
    assert arr.bind_layer(2) is True
    arr.unbind()
    assert int(glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING)) == 0
    arr.cleanup()


# --------------------------------------------------------------------------- #
# ShadowMapArray (directional CSM)
# --------------------------------------------------------------------------- #
def _desktop():
    from OpenGL import GL  # noqa: PLC0415 the desktop binding, which an ES context does not use
    return GL


def _depth_of(array):
    """The depth at texel (3, 3) of the layer the array's open pass draws into; a test that reads a layer is skipped on ES, whose depth probe reads 2D textures"""
    if render_backend.current_gl().resource_kit.api is not _desktop():
        pytest.skip('the depth probe of OpenGL ES reads 2D textures, not the layers of an array')
    return float(array.target.read_depth(3, 3).reshape(-1)[0])


class TestShadowMapArray:
    @pytest.mark.usefixtures('gl_context')
    def test_bind_layer_creates_complete_fbo(self):
        arr = ShadowMapArray(size=256, layers=4)
        assert arr.bind_layer(0) is True
        assert arr.target is not None and arr.depth_texture is not None
        assert arr.texture == arr.depth_texture.id
        assert _complete()
        # second layer reuses the same allocation (validated-once path)
        assert arr.bind_layer(2) is True
        arr.unbind()
        arr.cleanup()
        assert arr.target is None and arr.depth_texture is None

    @pytest.mark.usefixtures('gl_context')
    def test_clear_all_clears_every_layer_in_one_call_and_layers_keep_it(self):
        arr = ShadowMapArray(size=64, layers=3)
        for layer in range(3):
            assert arr.bind_layer(layer) is True
            glClearBufferfv(GL_DEPTH, 0, [0.25])
        arr.unbind()
        assert arr.clear_all() is True
        assert arr.unbind() is None
        for layer in range(3):
            assert arr.keep_layer(layer) is True
            assert _depth_of(arr) == 1.0
        arr.unbind()
        arr.cleanup()

    @pytest.mark.usefixtures('gl_context')
    def test_a_layer_bound_without_clearing_keeps_what_it_held(self):
        arr = ShadowMapArray(size=64, layers=2)
        assert arr.bind_layer(1) is True
        glClearBufferfv(GL_DEPTH, 0, [0.25])
        arr.unbind()
        assert arr.keep_layer(1) is True
        assert abs(_depth_of(arr) - 0.25) < 1e-4
        arr.unbind()
        assert arr.bind_layer(1) is True
        assert _depth_of(arr) == 1.0
        arr.unbind()
        arr.cleanup()

    @pytest.mark.usefixtures('gl_context')
    def test_clear_all_is_refused_where_the_api_cannot_attach_every_layer(self, monkeypatch):
        monkeypatch.setattr(_api(), 'glFramebufferTexture', None, raising=False)
        arr = ShadowMapArray(size=64, layers=2)
        with pytest.raises(DeviceUnavailable):
            arr.clear_all()
        arr.cleanup()

    @pytest.mark.usefixtures('gl_context')
    def test_resize_recreates_storage(self):
        arr = ShadowMapArray(size=128, layers=2)
        assert arr.bind_layer(0) is True
        assert arr.bind_layer(0, size=256, layers=4) is True   # different -> recreate
        assert (arr.size, arr.layers) == (256, 4)
        arr.cleanup()

    @pytest.mark.usefixtures('gl_context')
    def test_incomplete_fbo_reports_failure(self, monkeypatch):
        monkeypatch.setattr(_api(), 'glCheckFramebufferStatus', lambda _t: 0)
        arr = ShadowMapArray(size=128, layers=2)
        assert arr.bind_layer(0) is False

    @pytest.mark.usefixtures('gl_context')
    def test_storage_error_is_caught(self, monkeypatch):
        def boom(*_a, **_k):
            raise RuntimeError("no immutable array storage")
        monkeypatch.setattr(shadowmap.resources, 'create_texture', boom)
        arr = ShadowMapArray(size=128, layers=2)
        assert arr.bind_layer(0) is False
        assert arr._initialized is False  # noqa: SLF001 ShadowMapArray has no public readiness query

    @pytest.mark.tolerates_failures
    @pytest.mark.usefixtures('gl_context')
    def test_cleanup_swallows_delete_errors(self, monkeypatch):
        arr = ShadowMapArray(size=128, layers=2)
        assert arr.bind_layer(0) is True

        def boom(*_a, **_k):
            raise RuntimeError("delete failed")
        monkeypatch.setattr(_api(), 'glDeleteFramebuffers', boom)
        monkeypatch.setattr(common_resources.Texture, 'delete', boom)
        arr.cleanup()
        assert arr.target is None and arr.depth_texture is None
        assert arr._initialized is False  # noqa: SLF001 ShadowMapArray has no public readiness query


# --------------------------------------------------------------------------- #
# ShadowMapCubeArray (packed point cubes) -- needs GL 4.0 cube-map-array
# --------------------------------------------------------------------------- #
def _has_cube_array():
    ver = glGetString(GL_VERSION)
    try:
        major = int(bytes(ver).split(b'.')[0])
    except (TypeError, ValueError):  # pragma: no cover - no version string, or not a number
        return False
    return major >= 4


class TestShadowMapCubeArray:
    @pytest.mark.usefixtures('gl_context')
    def test_bind_face_creates_complete_fbo(self):
        if not _has_cube_array():
            pytest.skip("no GL 4.0 cube-map-array")
        ca = ShadowMapCubeArray(size=128, num_cubes=2)
        assert ca.bind_face(0, 0) is True
        assert ca.texture == ca.depth_texture.id
        assert _complete()
        assert ca.bind_face(1, 3) is True       # different cube+face, reuse storage
        ca.unbind()
        ca.cleanup()
        assert ca.depth_texture is None

    @pytest.mark.usefixtures('gl_context')
    def test_resize_recreates(self):
        if not _has_cube_array():
            pytest.skip("no GL 4.0 cube-map-array")
        ca = ShadowMapCubeArray(size=64, num_cubes=1)
        assert ca.bind_face(0, 0) is True
        assert ca.bind_face(0, 0, size=128, num_cubes=2) is True
        assert (ca.size, ca.num_cubes) == (128, 2)
        ca.cleanup()

    @pytest.mark.usefixtures('gl_context')
    def test_incomplete_reports_failure(self, monkeypatch):
        if not _has_cube_array():
            pytest.skip("no GL 4.0 cube-map-array")
        monkeypatch.setattr(_api(), 'glCheckFramebufferStatus', lambda _t: 0)
        ca = ShadowMapCubeArray(size=64, num_cubes=1)
        assert ca.bind_face(0, 0) is False

    @pytest.mark.usefixtures('gl_context')
    def test_storage_error_is_caught(self, monkeypatch):
        def boom(*_a, **_k):
            raise RuntimeError("no cube array storage")
        monkeypatch.setattr(shadowmap.resources, 'create_texture', boom)
        ca = ShadowMapCubeArray(size=64, num_cubes=1)
        assert ca.bind_face(0, 0) is False
        assert ca._initialized is False  # noqa: SLF001 ShadowMapArray has no public readiness query

    @pytest.mark.tolerates_failures
    @pytest.mark.usefixtures('gl_context')
    def test_cleanup_swallows_delete_errors(self, monkeypatch):
        if not _has_cube_array():
            pytest.skip("no GL 4.0 cube-map-array")
        ca = ShadowMapCubeArray(size=64, num_cubes=1)
        assert ca.bind_face(0, 0) is True

        def boom(*_a, **_k):
            raise RuntimeError("delete failed")
        monkeypatch.setattr(_api(), 'glDeleteFramebuffers', boom)
        monkeypatch.setattr(common_resources.Texture, 'delete', boom)
        ca.cleanup()
        assert ca.target is None and ca.depth_texture is None


# --------------------------------------------------------------------------- #
# ShadowMapCube (single-cube fallback)
# --------------------------------------------------------------------------- #
class TestShadowMapCube:
    @pytest.mark.usefixtures('gl_context')
    def test_bind_face_creates_complete_fbo(self):
        cube = ShadowMapCube(size=128)
        assert cube.bind_face(0) is True
        assert cube.texture == cube.depth_texture.id
        assert _complete()
        for face in range(1, 6):
            assert cube.bind_face(face) is True    # remaining faces reuse storage
        cube.unbind()
        cube.cleanup()
        assert cube.depth_texture is None

    @pytest.mark.usefixtures('gl_context')
    def test_resize_recreates(self):
        cube = ShadowMapCube(size=64)
        assert cube.bind_face(0) is True
        assert cube.bind_face(0, size=128) is True
        assert cube.size == 128
        cube.cleanup()

    @pytest.mark.usefixtures('gl_context')
    def test_incomplete_reports_failure(self, monkeypatch):
        monkeypatch.setattr(_api(), 'glCheckFramebufferStatus', lambda _t: 0)
        cube = ShadowMapCube(size=64)
        assert cube.bind_face(0) is False

    @pytest.mark.usefixtures('gl_context')
    def test_storage_error_is_caught(self, monkeypatch):
        def boom(*_a, **_k):
            raise RuntimeError("no cube storage")
        monkeypatch.setattr(shadowmap.resources, 'create_texture', boom)
        cube = ShadowMapCube(size=64)
        assert cube.bind_face(0) is False
        assert cube._initialized is False  # noqa: SLF001 ShadowMapArray has no public readiness query

    @pytest.mark.tolerates_failures
    @pytest.mark.usefixtures('gl_context')
    def test_cleanup_swallows_delete_errors(self, monkeypatch):
        cube = ShadowMapCube(size=64)
        assert cube.bind_face(0) is True

        def boom(*_a, **_k):
            raise RuntimeError("delete failed")
        monkeypatch.setattr(_api(), 'glDeleteFramebuffers', boom)
        monkeypatch.setattr(common_resources.Texture, 'delete', boom)
        cube.cleanup()
        assert cube.target is None and cube.depth_texture is None


@pytest.mark.usefixtures('gl_context')
def test_max_texture_units_available():
    # sanity: the shadow path assumes a real unit budget to pack into
    assert int(glGetIntegerv(GL_MAX_TEXTURE_IMAGE_UNITS)) >= 16


if __name__ == '__main__':
    import sys
    sys.exit(pytest.main([__file__, '-v']))
