"""Skinned figures held by the static store (``staticstore.Entry.posed``): drawn in runs of the store, posed from the palette, as they are drawn one by one."""
import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.passes.renderpass import device_pass
from OpenGLContext.testing.glcontext import vulkan_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers import vulkan_stored_figures
from tests.helpers.population_render import SIZE, two_figures
from tests.helpers.vulkan_stored_figures import drawn

# The pictures of two drawings are compared frame for frame, so each scene is whole from its first frame however loaded the machine is.
pytestmark = pytest.mark.usefixtures('built_at_once')


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    # Each drawing sets OPENGLCONTEXT_STORED_FIGURES, which is put back afterwards.
    monkeypatch.setenv('OPENGLCONTEXT_STORED_FIGURES', '1')


def test_posed_figures_are_held_by_the_store_and_drawn_in_its_runs():
    _pictures, planned, passed = drawn(True)
    posed = passed._store.posed_entries()
    assert len(posed) >= 2 and all(entry.static.skin is not None for entry in posed)
    runs = [each for each in planned.draws if each.run_key is not None and each.skin is not None]
    assert runs and sum(len(each.parts) for each in runs) == len(posed)
    assert not passed.crowds.rows.groups
    cast = [each for each in planned.map_casters if each.skin is not None]
    assert len(cast) == len(posed) and all(each.stored_caster for each in cast), 'each figure casts in its pose'


@pytest.mark.parametrize('definition', [{}, {'shadowing': {'method': 'rays', 'figures': False}}], ids=['maps', 'traced'])
def test_figures_from_the_store_are_drawn_as_figures_drawn_one_by_one(definition):
    steps = (0.0, 0.0, 0.0, 0.1, 0.1, 0.1)
    stored, _planned, _passed = drawn(True, steps=steps, **definition)
    alone, _planned, passed = drawn(False, steps=steps, **definition)
    assert not passed._store.posed_entries()
    for held, single in zip(stored[3:], alone[3:], strict=True):
        assert np.abs(held - single).max() <= 2
    assert np.abs(stored[3] - stored[5]).max() > 30, 'the figures move'


def test_figures_from_the_store_in_the_ray_scene_cast_the_shadows_figures_drawn_one_by_one_cast_into_maps():
    steps = (0.0, 0.0, 0.0, 0.1, 0.1, 0.1)
    stored, planned, _passed = drawn(True, steps=steps, shadowing={'method': 'rays'})
    alone, _planned, _passed = drawn(False, steps=steps, shadowing={'method': 'rays'})
    assert not [each for each in planned.map_casters if each.skin is not None]
    for held, single in zip(stored[3:], alone[3:], strict=True):
        assert (np.abs(held - single).max(axis=2) > 40).mean() < 0.003


def test_the_motion_of_stored_figures_is_drawn_as_that_of_figures_drawn_one_by_one():
    steps = (0.0, 0.0, 0.0, 0.1, 0.1, 0.1, 0.1)
    stored, planned, passed = drawn(True, steps=steps, quality={'temporalAA': 'taa'})
    alone, _planned, _passed = drawn(False, steps=steps, quality={'temporalAA': 'taa'})
    assert any(each.run_key is not None and each.skin is not None for each in planned.motion_draws)
    for held, single in zip(stored[3:], alone[3:], strict=True):
        assert np.abs(held - single).max() <= 2


def test_the_casters_of_stored_figures_are_one_set_of_columns_kept_while_the_figures_are_and_placed_each_frame():
    _pictures, planned, passed = drawn(True)
    split = passed.shadows.cast_figures(planned.stored_casters)
    figures = split.figures
    columns = passed.shadows.figure_casters(split)
    assert len(columns) == len(figures) and len(columns.templates) == len({each.mesh for each in figures})
    assert np.allclose(columns.worlds[0], figures[0].world)
    before = columns.boxes.copy()
    entry = next(each for each in passed._store.posed_entries() if each.slot == figures[0].slot)
    moved = np.array(entry.world) + np.array([[0, 0, 0, 0]] * 3 + [[5.0, 0.0, 0.0, 0.0]])
    passed._store.move([entry], [moved])
    assert passed.shadows.figure_casters(split) is columns
    assert np.allclose(columns.boxes[0] - before[0], (5.0, 0.0, 0.0))
    assert np.array_equal(columns.boxes[1:], before[1:])


def test_a_pose_the_cpu_holds_is_drawn_by_the_store_when_it_changes(monkeypatch):
    """The skinned bars are posed by matrices set on their meshes, which the store's figures place in the palette when their version moves."""
    from tests.helpers import scenes

    def pictures(stored):
        renderoptions.set_env('OPENGLCONTEXT_STORED_FIGURES', '1' if stored else '0')
        children = scenes.two_skinned_bars_in_two_poses()
        bar = children[2].children[0].geometry
        made = []
        with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
            for _ in range(4):
                drawn_image(context)
            made.append(drawn_image(context).astype(int))
            bar.set_skin_matrices([np.eye(4), scenes.bend(-0.7)])
            made.append(drawn_image(context).astype(int))
            posed = device_pass(context)._store.posed_entries()
        return made, posed

    held, posed = pictures(True)
    alone, _posed = pictures(False)
    assert len(posed) == 2 and not _posed
    assert np.abs(held[0] - held[1]).max() > 30, 'the bar bent the other way'
    for stored, single in zip(held, alone, strict=True):
        assert np.abs(stored - single).max() <= 2


def test_a_figure_that_arrives_between_the_frames_that_hold_shapes_is_drawn_alone_until_one_holds_it():
    from OpenGLContext.passes.device import framedraws
    from OpenGLContext.scenegraph import basenodes
    from tests.helpers import scenes

    children = scenes.two_skinned_bars_in_two_poses()
    later = basenodes.Transform(translation=(0.0, 0.0, -1.0), children=[scenes.skinned_bar([np.eye(4), scenes.bend(0.3)])])
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(4):
            drawn_image(context)
        passed = device_pass(context)
        while (passed.frame_state.frames + 1) % framedraws.HOLD_EVERY == 0:
            drawn_image(context)
        before = drawn_image(context).astype(int)
        context.getSceneGraph().children.append(later)
        arrived = drawn_image(context).astype(int)
        assert len(passed._store.posed_entries()) == 2, 'not held on a frame that holds no new shapes'
        assert np.abs(arrived - before).max() > 30, 'and drawn all the same'
        for _ in range(framedraws.HOLD_EVERY):
            drawn_image(context)
        assert len(passed._store.posed_entries()) == 3


def test_a_figure_not_posed_yet_is_drawn_at_rest_alone_and_held_once_it_is_posed():
    from tests.helpers import scenes

    children = scenes.a_skinned_bar_before_it_is_posed()
    bar = children[-1].geometry
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            resting = drawn_image(context).astype(int)
        passed = device_pass(context)
        assert not passed._store.posed_entries()
        assert resting.max() > 30, 'drawn at rest'
        bar.set_skin_matrices([np.eye(4), scenes.bend(0.9)])
        for _ in range(3):
            bent = drawn_image(context).astype(int)
        assert len(passed._store.posed_entries()) == 1
        assert np.abs(bent - resting).max() > 30


def test_figures_with_a_state_of_their_own_move(monkeypatch):
    """In a LocalFog each figure is drawn by itself: none is made part of a run of pooled meshes, which has no pose."""
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.scenegraph.fog import LocalFog

    original = two_figures

    def fogged():
        children, nodes, models = original()
        return [LocalFog(visibilityRange=200.0, color=(0.5, 0.5, 0.5)), basenodes.Group(children=children)], nodes, models

    steps = (0.0, 0.0, 0.0, 0.1, 0.1)
    clear, _planned, _passed = drawn(False, steps=steps)
    monkeypatch.setattr(vulkan_stored_figures, 'two_figures', fogged)
    pictures, planned, _passed = drawn(True, steps=steps)
    assert len([each for each in planned.draws if each.skin is not None]) == 2
    moved, expected = ((np.abs(each[4] - each[2]).max(axis=2) > 8).sum() for each in (pictures, clear))
    assert expected > 100 and moved == pytest.approx(expected, rel=0.25)
