"""The pass's temporal anti-aliasing for one frame: whether it runs, the jitter and the resolve (no GL)."""
import types

import numpy as np
import pytest

from OpenGLContext import contextdefinition, renderoptions
from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.temporaldriver import TemporalDriver

SIZE = (640, 360)


def view(part=None):
    projection = shadowmath.perspective_matrix(1.0, 640 / 360, 0.1, 100.0)
    camera = types.SimpleNamespace(frustum=(57.0, 640 / 360, 0.1, 100.0))
    return types.SimpleNamespace(camera=camera, modelproj=np.identity(4) @ projection, projection=projection, part=part)


class Resolver:
    def __init__(self):
        self.calls = []
        self.released = False

    def resolve(self, scene, depth, frame, view_projection, history_length):
        self.calls.append((scene, depth, frame, view_projection, history_length))
        return 'image'

    def release(self):
        self.released = True


@pytest.fixture
def definition():
    renderoptions.reset_env_cache()
    return contextdefinition.ContextDefinition()


def driver_for(definition, **changes):
    for name, value in changes.items():
        setattr(definition, name, value)
    driver = TemporalDriver(make_resolve=Resolver)
    driver.configure(definition)
    return driver


def test_the_option_is_off_unless_the_definition_asks(definition):
    driver = driver_for(definition)
    assert not driver.wanted
    assert driver.begin_draw([view()], SIZE, object()) is False
    projection = view().projection
    assert driver.jitter(projection) is projection


def test_a_frame_of_one_view_is_jittered_while_it_is_drawn_and_not_after(definition):
    driver = driver_for(definition, temporalAA='taa')
    scene = object()
    frame_view = view()
    assert driver.begin_draw([frame_view], SIZE, scene)
    moved = driver.jitter(frame_view.projection)
    assert not np.array_equal(moved, frame_view.projection)
    driver.end_draw()
    assert driver.jitter(frame_view.projection) is frame_view.projection
    assert driver.active


def test_the_jitter_changes_from_frame_to_frame_and_repeats_after_a_cycle(definition):
    driver = driver_for(definition, temporalAA='taa')
    scene = object()
    projection = view().projection
    seen = []
    for _ in range(9):
        driver.begin_draw([view()], SIZE, scene)
        seen.append(driver.jitter(projection).tobytes())
        driver.end_draw()
        driver.resolve('scene', 'depth')
    assert len(set(seen[:8])) == 8
    assert seen[8] == seen[0]


def test_several_views_are_drawn_without_it_and_the_reason_is_logged_once(definition, caplog):
    driver = driver_for(definition, temporalAA='taa')
    with caplog.at_level('INFO'):
        assert driver.begin_draw([view(), view()], SIZE, object()) is False
        assert driver.begin_draw([view(), view()], SIZE, object()) is False
    assert caplog.text.count('one view') == 1
    assert not driver.active


def test_a_layer_is_drawn_without_it(definition):
    driver = driver_for(definition, temporalAA='taa')
    assert driver.begin_draw([view(part=object())], SIZE, object()) is False


def test_taau_draws_at_the_windows_size_and_says_so_once(definition, caplog):
    with caplog.at_level('INFO'):
        driver = driver_for(definition, temporalAA='taau')
        driver.configure(definition)
    assert caplog.text.count("'taau'") == 1
    assert driver.wanted
    driver.begin_draw([view()], SIZE, object())
    assert driver.plan.mode == 'taa'


def test_the_resolve_is_given_the_frame_and_the_unjittered_matrix(definition):
    driver = driver_for(definition, temporalAA='taa')
    frame_view = view()
    driver.begin_draw([frame_view], SIZE, object())
    assert driver.resolve('scene', 'depth') == 'image'
    scene, depth, frame, view_projection, history = driver._resolver.calls[0]  # noqa: SLF001 the fake records them
    assert (scene, depth) == ('scene', 'depth')
    assert not frame.history_valid
    assert np.array_equal(view_projection, frame_view.modelproj)
    assert history == driver.plan.history_length
    assert not driver.active


def test_a_frame_not_drawn_jittered_is_not_resolved(definition):
    driver = driver_for(definition, temporalAA='taa')
    assert driver.resolve('scene', 'depth') is None


def test_a_failed_resolve_switches_the_option_off_and_drops_the_history(definition, caplog):
    class Broken(Resolver):
        def resolve(self, *args):
            raise RuntimeError('driver says no')
    driver = TemporalDriver(make_resolve=Broken)
    driver.configure(definition)
    definition.temporalAA = 'taa'
    driver.configure(definition)
    driver.begin_draw([view()], SIZE, object())
    with caplog.at_level('ERROR'):
        assert driver.resolve('scene', 'depth') is None
    assert not driver.wanted
    assert driver.begin_draw([view()], SIZE, object()) is False


def test_a_new_scene_resets_the_history(definition):
    driver = driver_for(definition, temporalAA='taa')
    first, second = types.SimpleNamespace(), types.SimpleNamespace()
    driver.begin_draw([view()], SIZE, first)
    driver.resolve('s', 'd')
    driver.begin_draw([view()], SIZE, first)
    assert driver._frame.history_valid  # noqa: SLF001 what the next resolve is given
    driver.resolve('s', 'd')
    driver.begin_draw([view()], SIZE, second)
    assert driver._frame.reset_reason == 'scene change'  # noqa: SLF001 the frame the next resolve is given


def test_texture_sharpening_is_the_definitions(definition):
    driver = driver_for(definition, temporalAA='taa', textureLodBias=-0.5)
    assert driver.mip_bias == -0.5


def test_releasing_gives_the_history_back(definition):
    driver = driver_for(definition, temporalAA='taa')
    driver.begin_draw([view()], SIZE, object())
    driver.resolve('s', 'd')
    resolver = driver._resolver  # noqa: SLF001 the fake whose release is checked
    driver.release()
    assert resolver.released
    driver.release()
