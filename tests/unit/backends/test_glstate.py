"""The GL state managers put back what they changed, however the block ends.

Each is tried twice against a real context: a block that finishes, and a block
that raises, since a draw that raises part way is what leaves state behind for
the next view, the next pass or the next frame.
"""
import numpy as np
import pytest
from OpenGL import GL
from OpenGLContext.render.shading import compileProgram, compileShader

from OpenGLContext.passes import glstate


class Boom(Exception):
    """What the block raises."""


def run(manager, raising):
    """Enter ``manager``, and raise inside it if ``raising``."""
    if raising:
        with pytest.raises(Boom), manager:
            raise Boom()
    else:
        with manager:
            pass


def enabled(capability):
    return bool(GL.glIsEnabled(capability))


def integer(name):
    return int(np.asarray(GL.glGetIntegerv(name)).ravel()[0])


@pytest.mark.parametrize('raising', [False, True], ids=['finishes', 'raises'])
class TestTheManagersPutStateBack:
    @pytest.mark.usefixtures('gl_context')
    def test_program(self, raising):
        made = int(compileProgram(
            compileShader('#version 330 core\nvoid main(){gl_Position=vec4(0);}',
                          GL.GL_VERTEX_SHADER),
            compileShader('#version 330 core\nout vec4 c;void main(){c=vec4(1);}',
                          GL.GL_FRAGMENT_SHADER),
            validate=False))
        GL.glUseProgram(0)
        try:
            run(glstate.program(made), raising)
            assert integer(GL.GL_CURRENT_PROGRAM) == 0
        finally:
            GL.glDeleteProgram(made)

    @pytest.mark.usefixtures('gl_context')
    def test_scissor(self, raising):
        GL.glDisable(GL.GL_SCISSOR_TEST)
        GL.glScissor(1, 2, 3, 4)
        run(glstate.scissor(5, 6, 7, 8), raising)
        assert not enabled(GL.GL_SCISSOR_TEST)
        assert list(np.asarray(GL.glGetIntegerv(GL.GL_SCISSOR_BOX)).ravel()) == [1, 2, 3, 4]


@pytest.mark.usefixtures('gl_context')
class TestInside:
    def test_the_state_asked_for_holds_inside(self):
        GL.glEnable(GL.GL_SCISSOR_TEST)
        with glstate.scissor(5, 6, 7, 8):
            assert enabled(GL.GL_SCISSOR_TEST)
            assert list(np.asarray(GL.glGetIntegerv(GL.GL_SCISSOR_BOX)).ravel()) == [5, 6, 7, 8]
        assert enabled(GL.GL_SCISSOR_TEST)

    def test_a_program_known_to_be_bound_is_restored_without_asking(self, monkeypatch):
        asked = []
        real = GL.glGetIntegerv
        monkeypatch.setattr(GL, 'glGetIntegerv',
                            lambda name: asked.append(name) or real(name))
        with glstate.program(0, restore=0):
            pass
        assert asked == []
