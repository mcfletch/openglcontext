"""Skinned figures held by the static store (``webgpustore.Entry.posed``): drawn in runs of the store, posed from the palette, as they are drawn one by one."""
import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.character.animationlod import AnimationLOD, PoseSchedule, ViewCone
from OpenGLContext.character.population import Population
from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.testing.glcontext import vulkan_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.rigged_figure import IDLE
from tests.unit.test_population_render import EYE, SIZE, _two_figures

# The pictures of two drawings are compared frame for frame, so each scene is whole from its first frame however loaded the machine is.
pytestmark = pytest.mark.usefixtures('built_at_once')


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    # Each drawing sets OPENGLCONTEXT_STORED_FIGURES, which is put back afterwards.
    monkeypatch.setenv('OPENGLCONTEXT_STORED_FIGURES', '1')


def _drawn(stored, steps=(0.0,) * 6, **definition):
    """The pictures of two posed figures drawn with the store holding figures or not, one after each of ``steps`` seconds, and the pass."""
    renderoptions.set_env('OPENGLCONTEXT_STORED_FIGURES', '1' if stored else '0')
    children, nodes, models = _two_figures()
    population = Population(lod=AnimationLOD(bands=((40.0, 0.0),), margin=0.0), schedule=PoseSchedule(seed=1))
    for model, node in zip(models, nodes, strict=True):
        population.add_idle(model, node, IDLE)
    view = ViewCone.from_camera(EYE, (0.0, 0.0, -1.0), (0.0, 1.0, 0.0), 0.9, SIZE[0] / SIZE[1])
    pictures = []
    definition = {'temporalAA': 'off', **definition}
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        for step in steps:
            population.update(step, EYE, view, mode=context)
            pictures.append(drawn_image(context).astype(int))
        passed = webgpu_pass(context)
        planned = passed.prepare(context)
        assert not context.windowsystem.device.messages
        return pictures, planned, passed


def test_posed_figures_are_held_by_the_store_and_drawn_in_its_runs():
    _pictures, planned, passed = _drawn(True)
    posed = passed._store.posed_entries()
    assert len(posed) >= 2 and all(entry.static.skin is not None for entry in posed)
    runs = [each for each in planned.draws if each.run_key is not None and each.skin is not None]
    assert runs and sum(len(each.parts) for each in runs) == len(posed)
    assert not passed._crowd_rows.groups
    cast = [each for each in planned.map_casters if each.skin is not None]
    assert len(cast) == len(posed) and all(each.stored_caster for each in cast), 'each figure casts in its pose'


@pytest.mark.parametrize('definition', [{}, {'rayTracedShadows': True, 'rayTracedFigures': False}], ids=['maps', 'traced'])
def test_figures_from_the_store_are_drawn_as_figures_drawn_one_by_one(definition):
    steps = (0.0, 0.0, 0.0, 0.1, 0.1, 0.1)
    stored, _planned, _passed = _drawn(True, steps=steps, **definition)
    alone, _planned, passed = _drawn(False, steps=steps, **definition)
    assert not passed._store.posed_entries()
    for held, single in zip(stored[3:], alone[3:], strict=True):
        assert np.abs(held - single).max() <= 2
    assert np.abs(stored[3] - stored[5]).max() > 30, 'the figures move'


def test_figures_from_the_store_in_the_ray_scene_cast_the_shadows_figures_drawn_one_by_one_cast_into_maps():
    steps = (0.0, 0.0, 0.0, 0.1, 0.1, 0.1)
    stored, planned, _passed = _drawn(True, steps=steps, rayTracedShadows=True)
    alone, _planned, _passed = _drawn(False, steps=steps, rayTracedShadows=True)
    assert not [each for each in planned.map_casters if each.skin is not None]
    for held, single in zip(stored[3:], alone[3:], strict=True):
        assert (np.abs(held - single).max(axis=2) > 40).mean() < 0.003


def test_the_motion_of_stored_figures_is_drawn_as_that_of_figures_drawn_one_by_one():
    steps = (0.0, 0.0, 0.0, 0.1, 0.1, 0.1, 0.1)
    stored, planned, passed = _drawn(True, steps=steps, temporalAA='taa')
    alone, _planned, _passed = _drawn(False, steps=steps, temporalAA='taa')
    assert any(each.run_key is not None and each.skin is not None for each in planned.motion_draws)
    for held, single in zip(stored[3:], alone[3:], strict=True):
        assert np.abs(held - single).max() <= 2


def test_a_native_loop_that_binds_two_vertex_buffers_leaves_the_runs_of_figures_to_the_device(monkeypatch):
    from OpenGLContext.backends.vulkan import encoders as vulkan_encoders
    from OpenGLContext.backends.vulkan import device as vulkan_device

    real = vulkan_encoders.NATIVE
    if real is None:
        pytest.skip('the native loop is not installed')
    steps = (0.0, 0.0, 0.0, 0.1)
    native, _planned, _passed = _drawn(True, steps=steps)

    class Older:
        def __getattr__(self, name):
            if name == 'RUN_BUFFERS':
                raise AttributeError(name)
            return getattr(real, name)

    monkeypatch.setattr(vulkan_encoders, 'NATIVE', Older())
    older, _planned, _passed = _drawn(True, steps=steps)
    assert np.abs(native[-1] - older[-1]).max() == 0


def test_the_casters_of_stored_figures_are_one_set_of_columns_kept_while_the_figures_are_and_placed_each_frame():
    _pictures, planned, passed = _drawn(True)
    split = passed.cast_figures(planned.stored_casters)
    figures = split.figures
    columns = passed.figure_casters(split)
    assert len(columns) == len(figures) and len(columns.templates) == len({each.mesh for each in figures})
    assert np.allclose(columns.worlds[0], figures[0].world)
    before = columns.boxes.copy()
    entry = next(each for each in passed._store.posed_entries() if each.slot == figures[0].slot)
    moved = np.array(entry.world) + np.array([[0, 0, 0, 0]] * 3 + [[5.0, 0.0, 0.0, 0.0]])
    passed._store.move([entry], [moved])
    assert passed.figure_casters(split) is columns
    assert np.allclose(columns.boxes[0] - before[0], (5.0, 0.0, 0.0))
    assert np.array_equal(columns.boxes[1:], before[1:])


def test_a_pose_the_cpu_holds_is_drawn_by_the_store_when_it_changes(monkeypatch):
    """The skinned bars are posed by matrices set on their meshes, which the store's figures place in the palette when their version moves."""
    from tests.unit import webgpu_scenes as scenes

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
            posed = webgpu_pass(context)._store.posed_entries()
        return made, posed

    held, posed = pictures(True)
    alone, _posed = pictures(False)
    assert len(posed) == 2 and not _posed
    assert np.abs(held[0] - held[1]).max() > 30, 'the bar bent the other way'
    for stored, single in zip(held, alone, strict=True):
        assert np.abs(stored - single).max() <= 2


def test_a_figure_that_arrives_between_the_frames_that_hold_shapes_is_drawn_alone_until_one_holds_it():
    from OpenGLContext.passes import webgpupass
    from OpenGLContext.scenegraph import basenodes
    from tests.unit import webgpu_scenes as scenes

    children = scenes.two_skinned_bars_in_two_poses()
    later = basenodes.Transform(translation=(0.0, 0.0, -1.0), children=[scenes.skinned_bar([np.eye(4), scenes.bend(0.3)])])
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(4):
            drawn_image(context)
        passed = webgpu_pass(context)
        while (passed._frames + 1) % webgpupass.HOLD_EVERY == 0:
            drawn_image(context)
        before = drawn_image(context).astype(int)
        context.getSceneGraph().children.append(later)
        arrived = drawn_image(context).astype(int)
        assert len(passed._store.posed_entries()) == 2, 'not held on a frame that holds no new shapes'
        assert np.abs(arrived - before).max() > 30, 'and drawn all the same'
        for _ in range(webgpupass.HOLD_EVERY):
            drawn_image(context)
        assert len(passed._store.posed_entries()) == 3


def test_a_figure_not_posed_yet_is_drawn_at_rest_alone_and_held_once_it_is_posed():
    from tests.unit import webgpu_scenes as scenes

    children = scenes.a_skinned_bar_before_it_is_posed()
    bar = children[-1].geometry
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            resting = drawn_image(context).astype(int)
        passed = webgpu_pass(context)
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

    original = _two_figures

    def fogged():
        children, nodes, models = original()
        return [LocalFog(visibilityRange=200.0, color=(0.5, 0.5, 0.5)), basenodes.Group(children=children)], nodes, models

    steps = (0.0, 0.0, 0.0, 0.1, 0.1)
    clear, _planned, _passed = _drawn(False, steps=steps)
    monkeypatch.setitem(globals(), '_two_figures', fogged)
    pictures, planned, _passed = _drawn(True, steps=steps)
    assert len([each for each in planned.draws if each.skin is not None]) == 2
    moved, expected = ((np.abs(each[4] - each[2]).max(axis=2) > 8).sum() for each in (pictures, clear))
    assert expected > 100 and moved == pytest.approx(expected, rel=0.25)
