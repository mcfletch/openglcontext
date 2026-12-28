"""The full-screen draw of the GL screen-space passes."""
import numpy as np
import pytest

from OpenGLContext.passes.glscreenpass import ScreenPass
from OpenGLContext.render import blocks, programs, targets, uniforms
from OpenGLContext.render.device import TextureTarget
from tests.unit.test_screen_space_reflections import make_texture
from tests.unit.test_ambient_occlusion import read

SIZE = 8


@pytest.fixture
def copying(gl_context):
    """A pass that copies a texture, a source and a target."""
    block = uniforms.BlockState(blocks.HIZ)
    made = ScreenPass('copy.frag', ('source',), block, 'copy')
    picture = np.random.default_rng(1).random((SIZE, SIZE, 3))
    source, output = make_texture(picture), make_texture(np.zeros((SIZE, SIZE, 3)))
    target = targets.create_target([TextureTarget(output)], None, 'copied')
    yield made, target, output, source, picture
    made.release()
    block.release()
    for each in (target, source, output):
        each.delete()


def test_a_run_draws_every_texel_of_the_target_from_its_inputs(copying):
    made, target, output, source, picture = copying
    made.run(target, {}, (source,))
    assert np.abs(read(output, 4, SIZE)[..., :3] - picture).max() < 1e-3


@pytest.mark.tolerates_failures
def test_a_release_deletes_the_program_once_and_logs_a_delete_that_fails(copying, monkeypatch, caplog):
    made = copying[0]

    class Refusing:
        def delete(self):
            raise RuntimeError('refused')

    def refused(program):
        raise RuntimeError('refused')

    monkeypatch.setattr(programs, 'delete_program', refused)
    monkeypatch.setattr(made, '_vao', Refusing())
    with caplog.at_level('DEBUG', 'OpenGLContext.strictfailures'):
        made.release()
        made.release()
    assert [record.message for record in caplog.records] == [
        'releasing a screen pass program failed', 'releasing a screen pass vertex array failed']
