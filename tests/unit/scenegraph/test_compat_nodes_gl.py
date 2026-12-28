"""What the fixed-function pipeline is given by the nodes and helpers that set its state."""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext import doinchildmatrix, drawcube
from OpenGLContext.scenegraph.physicalmaterial import AMBIENT_SHARE
from OpenGLContext.scenegraph.specularglossiness import SpecularGlossinessMaterial
from OpenGLContext.scenegraph.texturemapping import texture_transform_matrix
from OpenGLContext.scenegraph.texturetransform import TextureTransform


@pytest.mark.parametrize('fields', [
    {}, {'translation': (0.25, -0.5)}, {'scale': (2, 3)}, {'rotation': 0.6}, {'center': (0.5, 0.5), 'rotation': 0.6, 'scale': (2, 3)},
    {'center': (0.5, 0.25), 'rotation': -1.0, 'scale': (0.5, 1), 'translation': (0.1, 0.2)}],
    ids=['none', 'moved', 'scaled', 'turned', 'about a centre', 'all'])
def test_a_texture_transform_is_the_matrix_the_shaders_use(gl_context_compat, fields):
    node = TextureTransform(**fields)
    corner = np.array([0.3, 0.7, 0.0, 1.0])
    token = node.render()
    found = corner @ np.asarray(GL.glGetFloatv(GL.GL_TEXTURE_MATRIX)).reshape(4, 4)
    node.renderPost(token)
    wanted = np.asarray(texture_transform_matrix(node), 'd')
    assert found[:2] == pytest.approx((wanted @ (0.3, 0.7, 1.0))[:2], abs=1e-5)
    assert np.asarray(GL.glGetFloatv(GL.GL_TEXTURE_MATRIX)) == pytest.approx(np.identity(4))
    assert GL.glGetIntegerv(GL.GL_MATRIX_MODE) == GL.GL_MODELVIEW


def test_a_specular_glossiness_material_sets_the_fixed_function_one(gl_context_compat):
    node = SpecularGlossinessMaterial(diffuseColor=(0.6, 0.4, 0.2), specularColor=(0.1, 0.2, 0.3), emissiveColor=(0, 0.5, 0),
                                      glossiness=0.5, transparency=0.25)
    assert node.render() == pytest.approx(0.75)

    def held(name):
        return list(np.atleast_1d(GL.glGetMaterialfv(GL.GL_FRONT, name)))
    assert held(GL.GL_DIFFUSE) == pytest.approx([0.6, 0.4, 0.2, 0.75])
    assert held(GL.GL_AMBIENT) == pytest.approx([0.6 * AMBIENT_SHARE, 0.4 * AMBIENT_SHARE, 0.2 * AMBIENT_SHARE, 0.75])
    assert held(GL.GL_SPECULAR) == pytest.approx([0.1, 0.2, 0.3, 0.75])
    assert held(GL.GL_EMISSION) == pytest.approx([0, 0.5, 0, 0.75])
    assert held(GL.GL_SHININESS)[0] == pytest.approx(32.0)
    node.transparency = 1.0
    assert node.render() == 0.0


def test_a_child_matrix_is_gone_after_the_function_returns_or_raises(gl_context_compat):
    def moved(x, fail=False):
        GL.glTranslatef(x, 0, 0)
        if fail:
            raise ValueError('as asked')
        return GL.glGetFloatv(GL.GL_MODELVIEW_MATRIX)[3][0]
    assert doinchildmatrix.doInChildMatrix(moved, 3.0) == pytest.approx(3.0)
    with pytest.raises(ValueError, match='as asked'):
        doinchildmatrix.doInChildMatrix(moved, 3.0, fail=True)
    assert np.asarray(GL.glGetFloatv(GL.GL_MODELVIEW_MATRIX)) == pytest.approx(np.identity(4))


@pytest.mark.parametrize('buffers', [True, False], ids=['buffer', 'client arrays'])
def test_the_cube_covers_the_middle_and_leaves_the_client_state(gl_context_compat, monkeypatch, buffers):
    monkeypatch.setattr(drawcube, 'VBO', None)
    monkeypatch.setattr(drawcube.resources, 'array_buffers_available', lambda: buffers)
    GL.glClearColor(0, 0, 0, 1)
    GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
    GL.glScalef(0.5, 0.5, 0.5)
    GL.glColor3f(1, 1, 1)
    drawcube.drawCube()
    width, height = GL.glGetIntegerv(GL.GL_VIEWPORT)[2:]
    raw = GL.glReadPixels(0, 0, width, height, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
    lit = np.frombuffer(raw, 'u1').reshape(height, width, 3)[..., 0] > 128
    assert lit[height // 2, width // 2] and not lit[1, 1]
    assert lit.mean() == pytest.approx(0.25, abs=0.05)
    assert not GL.glIsEnabled(GL.GL_VERTEX_ARRAY)
