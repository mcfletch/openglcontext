"""What a frame with a mirror asks again that it asked the frame before (GL, PBR core)."""
import pytest

glfw = pytest.importorskip("glfw")

from OpenGLContext.passes.reflectionpass import ReflectionsMixin
from tests.unit.glrender import base_env, frames_of
from tests.unit.test_planar_mirror_gl import SIZE, _mirror, _room


@pytest.fixture
def env(monkeypatch):
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_INSTANCE_MIN='999')
    return monkeypatch


def _counted(monkeypatch, owner, name):
    """The list a call of ``owner.name`` is counted in; the original is still called."""
    original = getattr(owner, name)
    calls: list = []

    def counting(*args, **named):
        calls.append(name)
        return original(*args, **named)

    monkeypatch.setattr(owner, name, counting)
    return calls


def test_a_scene_with_one_mirror_looks_for_no_mirror_in_its_view(render_scene, env, monkeypatch):
    """A mirror's own surface is left out of its view, so with no other mirror there is nothing to find."""
    seen = _counted(monkeypatch, ReflectionsMixin, 'mirrorsIn')
    frames_of(render_scene, _room(_mirror()), frames=4, size=SIZE)
    assert seen == []


def test_a_scene_with_two_mirrors_looks_for_each_in_the_view_of_the_other(render_scene, env, monkeypatch):
    seen = _counted(monkeypatch, ReflectionsMixin, 'mirrorsIn')
    frames_of(render_scene, _room(_mirror(x=-2.0, size=3.0), _mirror(x=2.0, size=3.0)), frames=4, size=SIZE)
    assert seen


def test_a_still_scene_asks_each_shape_once_whether_a_mirror_view_shares_its_draw(render_scene, env, monkeypatch):
    asked = _counted(monkeypatch, ReflectionsMixin, '_refusedAt')
    frames_of(render_scene, _room(_mirror()), frames=8, size=SIZE)
    assert 0 < len(asked) <= 3


def test_a_still_scene_culls_nothing_in_the_frames_after_it_has_settled(render_scene, env, monkeypatch):
    """The viewer's view and the mirror's are two sets of records, and each is the one the frame before made."""
    from OpenGLContext.passes._flat import FlatPass

    tested = _counted(monkeypatch, FlatPass, '_frustumSurvivors')
    frames_of(render_scene, _room(_mirror()), frames=4, size=SIZE)
    settled = len(tested)
    tested.clear()
    frames_of(render_scene, _room(_mirror()), frames=12, size=SIZE)
    assert len(tested) - settled < 4


def test_a_still_camera_plans_the_view_through_a_mirror_once(render_scene, env, monkeypatch):
    from OpenGLContext.passes import reflection

    planned = _counted(monkeypatch, reflection, 'plan_mirror')
    frames_of(render_scene, _room(_mirror()), frames=3, size=SIZE)
    settled = len(planned)
    planned.clear()
    frames_of(render_scene, _room(_mirror()), frames=12, size=SIZE)
    assert len(planned) - settled < 3


def test_a_mirror_that_has_not_moved_is_placed_in_the_world_once(render_scene, env, monkeypatch):
    from OpenGLContext.passes import reflection

    placed = _counted(monkeypatch, reflection, 'place_plane')
    frames_of(render_scene, _room(_mirror()), frames=12, size=SIZE)
    assert len(placed) <= 2
