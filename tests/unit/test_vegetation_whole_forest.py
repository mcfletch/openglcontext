"""A forest whose cards the GPU culls: the table is staged once, and a camera that moves restages none of it."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.shape import Shape
from OpenGLContext.scenegraph.vegetation.billboards import InstancedBillboards
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_layer_scenes as scenes
from tests.unit.test_vegetation_field import _field, _forest

HERE, THERE = (0.0, 2.0, 0.0), (300.0, 2.0, -200.0)


def _culled(**named):
    """A forest that has been drawn where the GPU culls its cards."""
    field = _field(kinds=2, **named)
    field.update(HERE)
    for node in field.impostors:
        node.culledOnGPU = True
    return field


def _staged(field):
    return [(node.pos, node.yaws, node.scales, node.shades) for node in field.impostors]


class TestTheTableIsStagedOnce:
    def test_every_tree_is_staged_whatever_is_in_reach(self) -> None:
        field = _culled(far_radius=200.0)
        assert sum(len(node.pos) for node in field.impostors) < field.tree_count
        field.update(HERE, facing=(0.0, 0.0, -1.0))
        assert sum(len(node.pos) for node in field.impostors) == field.tree_count

    def test_a_camera_that_moves_restages_nothing_and_moves_the_disc(self) -> None:
        field = _culled(far_radius=200.0)
        field.update(HERE)
        before = _staged(field)
        field.update(THERE)
        assert all(a is b for old, new in zip(before, _staged(field), strict=True) for a, b in zip(old, new, strict=True))
        assert [node.disc for node in field.impostors] == [(300.0, -200.0, 200.0)] * 2

    def test_the_disc_follows_a_camera_too_still_for_a_new_choice(self) -> None:
        field = _culled()
        field.update(HERE)
        chosen = field.selections
        field.update((1.0, 2.0, 0.0))
        assert field.selections == chosen
        assert field.impostors[0].disc[0] == 1.0

    def test_the_near_trees_are_still_chosen(self) -> None:
        field = _culled(spread=100.0)
        field.update(THERE)
        far = sum(map(len, field.near._pending.values()))  # noqa: SLF001 what the next draw is given
        field.update(HERE)
        assert sum(map(len, field.near._pending.values())) > far == 0  # noqa: SLF001 what the next draw is given

    def test_a_set_chosen_on_the_worker_does_not_replace_the_table(self) -> None:
        field = _field(background=True, far_radius=200.0)
        field.update(HERE)
        field.update(THERE)
        field.impostors[0].culledOnGPU = True
        field.wait()
        field.update(THERE)
        field.update(HERE)
        field.wait()
        field.update(HERE)
        assert len(field.impostors[0].pos) == field.tree_count


class TestWhatChangesTheTable:
    def test_other_trees_are_staged_whole(self) -> None:
        field = _culled(far_radius=100.0)
        field.update(HERE)
        positions, yaws, heights, _kind = _forest(count=50, seed=9)
        field.replant(positions, yaws, heights, np.zeros(50, int))
        field.update(HERE)
        assert [len(node.pos) for node in field.impostors] == [50, 0]

    def test_a_shade_given_later_is_staged_whole(self) -> None:
        field = _culled(far_radius=100.0)
        field.update(HERE)
        field.lit_by(lambda x, z: np.full(len(x), 0.25))
        field.update(HERE)
        assert sum(len(node.shades) for node in field.impostors) == field.tree_count
        assert float(field.impostors[0].shades.max()) == 0.25

    def test_cards_whose_cull_is_switched_off_are_chosen_again(self) -> None:
        field = _culled(far_radius=100.0)
        field.update(HERE)
        field.impostors[0].cull = False
        field.update(HERE)
        assert sum(len(node.pos) for node in field.impostors) < field.tree_count
        assert field.impostors[0].disc is None

    def test_a_reach_that_is_changed_is_the_reach_drawn(self) -> None:
        field = _culled(far_radius=200.0)
        field.update(HERE)
        field.far_radius = 90.0
        field.update(HERE)
        assert field.impostors[0].disc[2] == 90.0


class TestWhoCullsIsKnownOnceDrawn:
    def test_a_card_layer_that_has_not_been_drawn_is_not_culled_on_the_gpu(self) -> None:
        assert not _field().impostors[0].culledOnGPU

    @pytest.mark.parametrize('api', ['webgpu', 'gl'])
    def test_a_drawn_layer_says_who_culls_it(self, api: str) -> None:
        reason = api_unavailable(api)
        if reason:
            pytest.skip(reason)
        shape = scenes.cards(count=50)
        with scene_context([scenes.seen_from(), scenes.sun(), shape], size=(64, 64), api=api, ibl='off') as context:
            drawn_image(context)
            culls = api == 'webgpu' or type(shape.geometry._visible).__name__ == 'GPUCulledRows'  # noqa: SLF001 which culler the driver was given
        assert shape.geometry.culledOnGPU is culls


@pytest.mark.parametrize('api', ['webgpu', 'gl'])
@pytest.mark.parametrize('yaw', [0.0, 0.8])
def test_the_whole_forest_draws_the_picture_the_chosen_cards_draw(api: str, yaw: float) -> None:
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    made = scenes.cards(count=1).geometry
    field = _field(count=3000, spread=400.0, far_radius=250.0)
    eye = (0.0, 6.0, 0.0)

    def picture():
        source = field.impostors[0]
        node = InstancedBillboards(source.pos, source.yaws, source.scales, made.texture, near_fade=True)
        node.disc = source.disc
        shape = Shape(geometry=node)
        with scene_context([basenodes.Viewpoint(position=eye, orientation=(0, 1, 0, yaw), fieldOfView=0.9), scenes.sun(), shape], size=(96, 96), api=api, ibl='off') as context:
            return drawn_image(context)

    field.update(eye)
    chosen = picture()
    field.impostors[0].culledOnGPU = True
    field.update(eye)
    assert len(field.impostors[0].pos) == 3000
    whole = picture()
    assert chosen.std() > 5
    # A tree across the edge of the disc is kept by its box where the chosen set keeps it by its base.
    assert (np.abs(whole.astype(int) - chosen).max(-1) > 5).mean() < 0.005
