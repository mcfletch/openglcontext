"""A frame makes the statics of the shapes it has not drawn before for as long as the budget allows, and no shape costs it more than the one it was in."""
import pytest

from OpenGLContext.passes.device.shapestatics import DeviceStatics  # noqa: E402 after the skip
from OpenGLContext.passes.device import framedraws, rayrecords
import math
import sys

from OpenGLContext.passes.device.framedraws import STATIC_FREE, STATIC_FREE_SECONDS, STATIC_SECONDS, BuildBudget
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context


def made_in_a_frame(cost, remake=False, free=STATIC_FREE, seconds=STATIC_SECONDS):
    """How many shapes of ``cost`` seconds each a frame's budget lets be made."""
    budget = BuildBudget(seconds, free)
    made = 0
    while made < 10_000 and budget.allows(remake):
        budget.spend(cost, remake)
        made += 1
    return made, budget


def test_shapes_that_are_cheap_to_make_are_made_to_the_free_count_in_a_frame():
    made, budget = made_in_a_frame(0.0002)
    assert made >= STATIC_FREE
    assert budget.spent[0] < STATIC_FREE_SECONDS


def test_a_frame_that_makes_shapes_of_twenty_five_milliseconds_makes_one():
    made, budget = made_in_a_frame(0.025)
    assert made == 1
    assert budget.deferred == 1 and budget.unbuilt == 1


def test_a_frame_stops_at_the_first_shape_that_takes_it_over_the_seconds_the_free_shapes_may_spend():
    cost = 1.5 * STATIC_SECONDS
    made, budget = made_in_a_frame(cost)
    assert 1 < made < STATIC_FREE
    assert budget.spent[0] < STATIC_FREE_SECONDS + cost


def test_shapes_that_are_remade_are_held_to_half_of_the_same():
    made, budget = made_in_a_frame(0.025, remake=True)
    assert made == 1


def test_a_loading_frame_builds_for_a_twentieth_of_a_second_so_that_ten_frames_a_second_are_drawn():
    made, _budget = made_in_a_frame(0.02, free=framedraws.LOADING_FREE, seconds=framedraws.LOADING_SECONDS)
    assert made == 3
    assert rayrecords.LOADING_BUILD_SECONDS == framedraws.LOADING_SECONDS


@pytest.mark.parametrize('cost', [0.0001, 0.001, 0.005, 0.03])
def test_a_shape_is_made_in_every_frame(cost):
    _made, budget = made_in_a_frame(cost)
    assert budget.built[0] >= 1


def test_the_free_shapes_of_a_frame_may_spend_half_of_sixty_hertz():
    made, _budget = made_in_a_frame(0.001)
    assert made == 8


@pytest.mark.parametrize('frame, stored, rays_behind, busy', [
    (framedraws.HOLD_EVERY * 3, 100, False, True),
    (framedraws.HOLD_EVERY * 3 + 1, 100, False, False),
    (framedraws.HOLD_EVERY * 3 + 1, 100, True, True),
    (framedraws.HOLD_EVERY * 3, 0, False, False),
], ids=['takes shapes into the store', 'between those', 'the ray scene has meshes to take in', 'nothing is stored'])
def test_a_frame_with_the_store_or_the_ray_scene_to_fill_makes_one_shape(frame, stored, rays_behind, busy):
    budget = framedraws.budget_of_a_frame(frame, stored, rays_behind)
    made = 0
    while made < 100 and budget.allows():
        budget.spend(0.0002, False)
        made += 1
    assert made == 1 if busy else made >= STATIC_FREE


def test_a_shape_whose_field_was_set_is_made_again_in_a_busy_frame_as_in_any_other():
    """What changed is drawn as it was until it is made again, so the frames that take in what arrived do not hold it back."""
    busy, ordinary = (framedraws.budget_of_a_frame(framedraws.HOLD_EVERY * 3 + offset, 100, False) for offset in (0, 1))
    counts = []
    for budget in (busy, ordinary):
        made = 0
        while made < 100 and budget.allows(remake=True):
            budget.spend(0.0002, True)
            made += 1
        counts.append(made)
    assert counts[0] == counts[1] >= STATIC_FREE // 2


def test_a_second_view_of_a_frame_has_what_the_first_left_of_the_allowance():
    _made, first = made_in_a_frame(0.005)
    second = first.another_view()
    assert not second.allows()
    assert (second.deferred, second.unbuilt) == (1, 1)
    assert (first.deferred, first.unbuilt) == (1, 1), 'each view counts the shapes it left'


@pytest.mark.parametrize('mirrored', [False, True], ids=['one view', 'with a mirror'])
def test_shapes_that_arrive_after_the_first_frames_and_take_ten_milliseconds_each_are_made_a_few_to_a_frame(monkeypatch, mirrored):
    import time

    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.passes.renderpass import device_pass
    from OpenGLContext.passes.device.devicepass import DevicePass
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.testing.glcontext import vulkan_unavailable
    from OpenGLContext.testing.scenes import drawn_image, scene_context
    from tests.helpers import webgpu_mirror_scenes
    from tests.helpers import scenes
    from tests.helpers.webgpu_mesh_pool import triangle

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    built = []
    real = DeviceStatics.build_static

    def slow(self, device, shape):
        time.sleep(0.01)
        built.append(shape)
        return real(self, device, shape)

    def shapes(row):
        return [basenodes.Shape(geometry=triangle(0.05 * n, row, 0.04), appearance=basenodes.Appearance(
            material=basenodes.PhysicalMaterial(baseColor=(0.8, 0.1 * (n % 9), 0.2)))) for n in range(40)]

    mirrors = [webgpu_mirror_scenes.mirror((0, 0, -1.0))] if mirrored else []
    with scene_context([scenes.sun(), *mirrors, *shapes(0.0)], size=(32, 32), api='vulkan', software=True, ibl='off') as context:
        for _ in range(60):
            drawn_image(context)
            if not device_pass(context).frame_state.loading:
                break
        monkeypatch.setattr(DeviceStatics, 'build_static', slow)
        context.getSceneGraph().children.extend(shapes(1.0))
        per_frame = []
        for _ in range(12):
            built.clear()
            drawn_image(context)
            per_frame.append(len(built))
    assert sum(per_frame) > 5, per_frame
    assert max(per_frame) == 1, per_frame


def test_a_loading_frame_builds_for_as_long_as_the_rest_of_the_frame_takes():
    """A scene whose frames take long to draw, of ten thousand shapes, builds for half of each frame."""
    pace, least = framedraws.LoadingPace(), framedraws.LOADING_SECONDS
    now = 10.0
    assert pace.seconds(now) == least
    for rest, expected in ((0.12, 0.12), (0.01, least), (60.0, framedraws.LOADING_STRETCH * least), (0.2, 0.2)):
        built = 0.03
        pace.built(built)
        now += built + rest
        assert pace.seconds(now) == pytest.approx(expected)


def test_a_loading_slice_of_nothing_stays_nothing(monkeypatch):
    monkeypatch.setattr(framedraws, 'LOADING_SECONDS', 0.0)
    pace = framedraws.LoadingPace()
    pace.seconds(1.0)
    assert pace.seconds(5.0) == 0.0


@pytest.mark.parametrize('api', ['webgpu', 'vulkan'])
def test_a_captured_run_makes_every_shape_in_the_frame_it_is_first_drawn(api, monkeypatch):
    """A bounded run reads back the frame it counted to, so what a frame is asked to draw is in it."""
    reason = api_unavailable(api, software=True)
    if reason:
        pytest.skip(reason)
    for name in ('STATIC_SECONDS', 'STATIC_FREE', 'STATIC_FREE_SECONDS', 'STATIC_BUSY_SECONDS'):
        monkeypatch.setattr(framedraws, name, 0)

    def box(x):
        return basenodes.Transform(translation=(x, 0, 0), children=[basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial()),
            geometry=basenodes.Box(size=(0.1, 0.1 + 0.01 * x, 0.1)))])

    with scene_context([box(0)], api=api, software=True) as context:
        drawn_image(context)
        drawn_image(context)
        context.captureRun.capturing = True
        context.sg.children = list(context.sg.children) + [box(x) for x in range(1, 12)]
        drawn_image(context)
        assert context.shapesPreparing() == 0


def test_a_frame_with_no_limit_waits_however_long_a_shape_takes():
    """A captured run's budget is infinite, and a wait takes None for no limit: an infinite timeout is out of its range."""
    budget = BuildBudget(math.inf, sys.maxsize)
    budget.built = [1, 1]
    assert budget.patience() is None and budget.patience(remake=True) is None



@pytest.mark.parametrize('counts', [(1, 20), (20, 1)], ids=['small layer below', 'small layer above'])
def test_a_frame_of_several_views_is_loading_until_none_of_them_left_a_shape(monkeypatch, counts):
    """The shapes left unbuilt are counted over every view of the frame, and the loading phase ends once for the frame."""
    from OpenGLContext.passes.renderpass import device_pass

    reason = api_unavailable('webgpu', software=True)
    if reason:
        pytest.skip(reason)
    monkeypatch.setattr(framedraws, 'LOADING_SECONDS', 0.0)
    monkeypatch.setattr(framedraws, 'LOADING_STRETCH', 0)
    monkeypatch.setattr(framedraws, 'STATIC_FREE_SECONDS', 0.0)

    def layer(count):
        return basenodes.Layer(children=[basenodes.Transform(translation=(0.02 * n, 0, -5), children=[basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial()),
            geometry=basenodes.Box(size=(0.1, 0.1 + 0.01 * (n + count), 0.1)))]) for n in range(count)])

    stack = basenodes.LayerSet(layers=[layer(count) for count in counts], order=[1, 2], activeLayer=1)
    with scene_context([stack], api='webgpu', software=True) as context:
        drawn_image(context)
        passing = device_pass(context)
        assert passing.frame_state.loading
        assert passing.shapes.unbuilt >= sum(counts) - 4
        assert context.shapesPreparing() == passing.shapes.unbuilt
