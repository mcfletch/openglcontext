"""The search for shapes to batch backs off in a scene that has none, and resumes when one appears."""
import pytest

from OpenGLContext.passes import instancing, renderpass
from OpenGLContext.passes.instancing import GroupingBackoff
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import scene_context
from tests.unit.test_depth_prepass import _quad, _shape


def _looks(backoff, frames, grouped=False):
    """The frames, out of ``frames``, on which ``backoff`` looked"""
    looked = []
    for frame in range(frames):
        if backoff.due():
            looked.append(frame)
            backoff.found(grouped)
    return looked


def test_every_frame_looks_until_the_idle_run_is_over():
    looked = _looks(GroupingBackoff(idle=5, interval=4), 5)
    assert looked == [0, 1, 2, 3, 4]


def test_after_the_idle_run_one_frame_in_interval_looks():
    looked = _looks(GroupingBackoff(idle=5, interval=4), 25)
    assert looked == [0, 1, 2, 3, 4, 8, 12, 16, 20, 24]


def test_a_look_that_finds_a_group_puts_every_frame_back():
    backoff = GroupingBackoff(idle=3, interval=10)
    _looks(backoff, 12)
    backoff.found(True)
    assert _looks(backoff, 3, grouped=True) == [0, 1, 2]


# --- in the pass ---------------------------------------------------------------

@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _grouping_calls(monkeypatch, scene, frames):
    calls = []
    real = instancing.build_instance_groups

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(instancing, 'build_instance_groups', counting)
    with scene_context(scene, size=(64, 64),
                       environment={'OPENGLCONTEXT_RENDERER': 'pbr',
                                    'OPENGLCONTEXT_DEPTH_PREPASS': '0'}) as context:
        for _ in range(frames):
            context.OnDraw(force=1)
        return len(calls), renderpass.FLAT.stats.instanceGroups


def test_a_scene_of_unique_shapes_stops_being_searched_every_frame(core, monkeypatch):
    scene = [_shape(_quad(x=0.3 * index, half=0.1), (0.8, 0.2, 0.2)) for index in range(12)]
    calls, groups = _grouping_calls(monkeypatch, scene, 80)
    assert groups == 0
    assert calls < 80 // 2


def test_a_scene_of_repeated_shapes_is_searched_every_frame(core, monkeypatch):
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.scenegraph.appearance import Appearance
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
    look = Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.8, 0.2)))
    scene = [basenodes.Transform(translation=(0.5 * index - 3, 0, -6), children=[
        basenodes.Shape(geometry=basenodes.Box(size=(0.3, 0.3, 0.3)), appearance=look)])
        for index in range(12)]
    calls, groups = _grouping_calls(monkeypatch, scene, 40)
    assert groups >= 1
    assert calls >= 40
