"""Whether compute is available is answered for the context asked about, never for the process."""
import pytest

from OpenGLContext.character import gpuskeleton
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.scenegraph.vegetation import gpucull


def _device(version, extensions=(), detected=True):
    return RenderCapabilities.from_strings(version, extensions, detected=detected)


@pytest.fixture
def answers(monkeypatch):
    """A queue of the devices ``RenderCapabilities.detect`` answers with, in order"""
    queue = []
    monkeypatch.setattr(RenderCapabilities, 'detect', classmethod(lambda cls, *a, **k: queue.pop(0)))
    return queue


@pytest.mark.parametrize('available', [gpuskeleton.compute_is_available, gpucull.gpu_cull_is_available])
def test_the_answer_with_no_context_is_not_kept_for_the_one_that_follows(answers, available):
    answers.append(_device('3.3.0', detected=False))
    answers.append(_device('4.6.0'))
    assert available() is False
    assert available() is True


@pytest.mark.parametrize('available', [gpuskeleton.compute_is_available, gpucull.gpu_cull_is_available])
def test_each_context_is_answered_for_its_own_api(answers, available):
    answers.extend([_device('4.6.0'), _device('OpenGL ES 3.0 Mesa'), _device('OpenGL ES 3.1 Mesa')])
    assert available() is True
    assert available() is False
    assert available() is True
