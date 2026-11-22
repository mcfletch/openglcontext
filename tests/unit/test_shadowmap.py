"""Shadow FBO allocation: the depth textures have immutable storage and the sampling shadows need.

The textures are made through the resource interface on a real context, and what the driver
holds is read back: immutable storage keeps the GPU depth fast-clear path, which mutable
per-layer specification misses.
"""
import pytest
from OpenGL import GL

from OpenGLContext.passes import shadowmap
from OpenGLContext.render.device import TextureKind


TARGETS = {
    TextureKind.TEXTURE_2D_ARRAY: GL.GL_TEXTURE_2D_ARRAY,
    TextureKind.CUBE: GL.GL_TEXTURE_CUBE_MAP,
    TextureKind.CUBE_ARRAY: GL.GL_TEXTURE_CUBE_MAP_ARRAY,
}


def parameter(texture, name):
    texture.bind()
    return int(GL.glGetTexParameteriv(TARGETS[texture.kind], name))


@pytest.mark.usefixtures('gl_context')
class TestImmutableStorage:
    def test_the_cube_has_immutable_storage_of_the_depth_comparing_kind(self):
        cube = shadowmap.ShadowMapCube(512)
        assert cube._ensure(512) is not None
        assert cube.depth_texture.kind is TextureKind.CUBE
        assert parameter(cube.depth_texture, GL.GL_TEXTURE_IMMUTABLE_FORMAT) == 1
        assert parameter(cube.depth_texture, GL.GL_TEXTURE_COMPARE_MODE) == GL.GL_COMPARE_REF_TO_TEXTURE

    def test_the_csm_array_has_immutable_storage_and_a_white_border(self):
        array = shadowmap.ShadowMapArray(256, 4)
        assert array._ensure(256, 4) is not None
        assert array.depth_texture.kind is TextureKind.TEXTURE_2D_ARRAY
        assert parameter(array.depth_texture, GL.GL_TEXTURE_IMMUTABLE_FORMAT) == 1
        assert parameter(array.depth_texture, GL.GL_TEXTURE_WRAP_S) == GL.GL_CLAMP_TO_BORDER

    def test_the_cube_array_has_immutable_storage(self):
        cubes = shadowmap.ShadowMapCubeArray(256, 2)
        assert cubes._ensure(256, 2) is not None
        assert cubes.depth_texture.kind is TextureKind.CUBE_ARRAY
        assert parameter(cubes.depth_texture, GL.GL_TEXTURE_IMMUTABLE_FORMAT) == 1


@pytest.mark.usefixtures('gl_context')
class TestWhatEnsureAnswers:
    """The names it made, so a caller past it holds them.

    The attributes are Optional because there is a moment before the objects
    exist.  A caller that got past ``_ensure`` is past that moment, and it can
    say so by using what it was handed rather than reading the attributes back
    and hoping.  ``glBindFramebuffer(GL_FRAMEBUFFER, None)`` is what the other
    shape risks.
    """

    def test_the_array_hands_back_its_framebuffer_and_texture(self):
        array = shadowmap.ShadowMapArray(256, 4)
        assert array._ensure(256, 4) == (array.fbo, array.depth_texture.id) == (array.fbo, array.texture)

    def test_the_cube_hands_back_its_framebuffer_and_texture(self):
        cube = shadowmap.ShadowMapCube(256)
        assert cube._ensure(256) == (cube.fbo, cube.depth_texture.id)

    def test_the_cube_array_hands_back_its_framebuffer_and_texture(self):
        cubes = shadowmap.ShadowMapCubeArray(256, 2)
        assert cubes._ensure(256, 2) == (cubes.fbo, cubes.depth_texture.id)

    def test_a_resize_makes_new_storage_and_deletes_the_old(self):
        cube = shadowmap.ShadowMapCube(256)
        cube._ensure(256)
        first = cube.depth_texture
        cube._ensure(128)
        assert cube.depth_texture is not first and first.id == 0
        assert (cube.depth_texture.width, cube.size) == (128, 128)

    @pytest.mark.parametrize('build,names', [
        (lambda: shadowmap.ShadowMapArray(256, 4), (256, 4)),
        (lambda: shadowmap.ShadowMapCube(256), (256,)),
        (lambda: shadowmap.ShadowMapCubeArray(256, 2), (256, 2)),
    ], ids=['array', 'cube', 'cube-array'])
    def test_a_driver_that_refuses_answers_nothing(self, monkeypatch, build, names):
        def refuse(*_args, **_named):
            raise RuntimeError('out of memory')

        monkeypatch.setattr(shadowmap, 'glGenFramebuffers', refuse)
        assert build()._ensure(*names) is None


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
