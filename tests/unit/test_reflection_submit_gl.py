"""A frame's mirror views reach the GPU before the viewer's view is recorded (GL, PBR core).

The mirror views fill the atlas that the viewer's view then reads. Commands wait in the driver until
something sends them, so without a flush between the two the GPU starts the frame only when the
last view is done and the frame ends with the GPU's whole share still to run.
"""
import pytest

glfw = pytest.importorskip("glfw")

from OpenGLContext.passes import renderpass
from OpenGLContext.render import resources
from OpenGLContext.scenegraph import basenodes
from tests.unit.glrender import base_env, frames_of
from tests.unit.test_planar_mirror_gl import SIZE, _mirror, _room


@pytest.fixture
def env(monkeypatch):
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_INSTANCE_MIN='999')
    return monkeypatch


def _recording(monkeypatch, owner, name, before, after=None):
    """Replace ``owner.name`` with a call that logs ``before``, runs the original and logs ``after``."""
    original = getattr(owner, name)
    log = _LOG

    def recorded(*args, **named):
        log.append(before)
        try:
            return original(*args, **named)
        finally:
            if after is not None:
                log.append(after)

    monkeypatch.setattr(owner, name, recorded)


_LOG: list = []


def _events(render_scene, monkeypatch, children, frames=4):
    """``frame``, ``flush``, ``mirrors``, ``mirrors done`` and ``viewer`` in the order they happen."""
    from OpenGLContext.passes.reflectionpass import ReflectionsMixin
    from OpenGLContext.passes._flat import FlatPass

    _LOG.clear()
    _recording(monkeypatch, resources, 'flush', 'flush')
    _recording(monkeypatch, ReflectionsMixin, '_drawMirrorViews', 'mirrors', 'mirrors done')
    _recording(monkeypatch, FlatPass, 'renderViewShader', 'viewer')
    _recording(monkeypatch, FlatPass, 'Render', 'frame')
    frames_of(render_scene, children, frames=frames, size=SIZE)
    return list(_LOG)


def test_the_mirror_views_are_sent_to_the_gpu_before_the_viewer_is_drawn(render_scene, env, monkeypatch):
    log = _events(render_scene, monkeypatch, _room())
    drawn = [index for index, name in enumerate(log) if name == 'mirrors done']
    assert drawn, 'the room has a mirror and draws its view'
    for index in drawn:
        assert log[index + 1:index + 3] == ['flush', 'viewer'], log[index:index + 4]


def test_a_frame_with_no_mirror_view_sends_nothing_before_the_viewer_is_drawn(render_scene, env, monkeypatch):
    log = _events(render_scene, monkeypatch, [basenodes.Viewpoint(position=(0.0, 0.0, 6.0))])
    frame_logs = ' '.join(log).split('frame')[1:]
    assert frame_logs and all('viewer' in each for each in frame_logs)
    assert all('flush' not in each.split('viewer')[0] for each in frame_logs)
