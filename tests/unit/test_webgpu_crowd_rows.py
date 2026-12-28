"""Shapes that draw alike are drawn from columns kept between frames, which hold what asking each shape would answer.

A crowd of figures is one instanced draw whose records are one row for each figure.  The columns hold each path's matrix (read through the
holder it was made from), the material half of each record and each figure's first joint, so that a frame whose shapes and states are those of
the frame before asks no shape for anything.
"""

import numpy as np
import pytest

from OpenGLContext.passes.devicecrowds import DeviceCrowds  # noqa: E402 after the skip
from OpenGLContext.character.crowd import Crowd
from OpenGLContext.passes import webgpucrowd
from OpenGLContext.passes.webgpupass import WebGPUPass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scaling import python_calls
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers import _crowd_api_perf_harness as harness
from tests.unit import webgpu_scenes as scenes

SIZE = (48, 48)


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def records_of(planned):
    """The records of the instanced draws of a frame's plan, one bytes object for each."""
    return [bytes(each.instance_blocks) for each in planned.draws if each.instanced]


def field_of_spheres(count=12):
    """``count`` spheres of one radius, each in a place and a colour of its own, and a handle to move each."""
    shapes = [scenes.lit(basenodes.Sphere(radius=0.4), scenes.tint(index, count)) for index in range(count)]
    movers = [basenodes.Transform(translation=(index * 1.1 - 6.0, 0.0, 0.0), children=[shape]) for index, shape in enumerate(shapes)]
    return [scenes.sun(), basenodes.Viewpoint(position=(0, 1.0, 12.0)), *movers], movers, shapes


class Figures:
    """Frames of a scene of figures drawn from columns, and drawn without them, to be compared."""

    def __init__(self, context):
        self.context = context
        drawn_image(context)
        self.pass_ = context._webgpuPass

    def plan(self):
        return self.pass_.prepare(self.context)

    def columns(self):
        """The records of the plan the columns make, which must be made from columns."""
        planned = self.plan()
        assert self.pass_.report().crowd_groups, 'the frame is drawn from columns'
        return records_of(planned)

    def fresh(self):
        """The records of a plan made by asking every shape."""
        self.pass_.crowds.rows.forget()
        return records_of(self.plan())


class TestTheColumnsAreWhatAskingEachShapeAnswers:
    def test_a_frame_that_changed_nothing_has_the_records_of_one_that_asks_every_shape(self):
        children, _movers, _shapes = field_of_spheres()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            kept = figures.columns()
            assert kept == figures.fresh()

    def test_a_figure_that_moved_has_its_new_place_in_its_record(self):
        children, movers, _shapes = field_of_spheres()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            before = figures.columns()
            movers[3].translation = (2.0, 1.0, 0.5)
            moved = figures.columns()
            assert moved != before
            assert moved == figures.fresh()

    def test_a_group_that_moved_at_a_higher_level_has_every_record_moved(self):
        children, movers, _shapes = field_of_spheres()
        holder = basenodes.Transform(translation=(0, 0, 0), children=movers)
        with scene_context([children[0], children[1], holder], size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            before = figures.columns()
            holder.translation = (0.0, -1.0, 0.0)
            moved = figures.columns()
            assert moved != before
            assert moved == figures.fresh()

    def test_a_camera_that_moved_has_the_records_it_sees(self):
        children, _movers, _shapes = field_of_spheres()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            before = figures.columns()
            context.platform.setPosition((1.0, 2.0, 9.0))
            moved = figures.columns()
            assert moved != before
            assert moved == figures.fresh()

    def test_a_figure_whose_material_changed_has_its_new_material_in_its_record(self):
        children, _movers, shapes = field_of_spheres()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            before = figures.columns()
            shapes[5].appearance.material.diffuseColor = (0.1, 0.9, 0.3)
            changed = figures.columns()
            assert changed != before
            assert changed == figures.fresh()

    def test_a_shape_added_or_removed_changes_the_crowd(self):
        children, movers, _shapes = field_of_spheres()
        scene = basenodes.Transform(children=movers)
        with scene_context([children[0], children[1], scene], size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            before = figures.columns()
            scene.children = movers[:-2]
            fewer = figures.columns()
            assert len(fewer[0]) < len(before[0])
            assert fewer == figures.fresh()
            scene.children = movers
            assert figures.columns() == before

    def test_a_shape_that_stops_casting_is_left_out_of_the_shadow_batch(self):
        children, _movers, shapes = field_of_spheres()
        light = basenodes.DirectionalLight(direction=(-1, -1, -0.5), intensity=1.0)
        with scene_context([light, *children[1:]], size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            planned = figures.plan()
            (batch,) = planned.crowd_casters
            assert len(batch.worlds) == 12
            shapes[2].castShadow = False
            planned = figures.plan()
            (batch,) = planned.crowd_casters
            assert len(batch.worlds) == 11


class TestAFrameThatChangedNothingAsksNoShape:
    def test_it_asks_for_no_static_and_reads_no_matrix_from_a_path(self, monkeypatch):
        from vrml.vrml97 import nodepath

        children, _movers, _shapes = field_of_spheres()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            figures.columns()
            asked = []
            real_static, real_matrix = figures.pass_.statics.static_for, nodepath._NodePath.transformMatrix
            monkeypatch.setattr(figures.pass_.statics, 'static_for', lambda *a, **k: (asked.append('static'), real_static(*a, **k))[1])

            def counted(path, *a, **k):
                asked.append('matrix')
                return real_matrix(path, *a, **k)

            monkeypatch.setattr(nodepath._NodePath, 'transformMatrix', counted)
            figures.columns()
        assert asked.count('static') == 0
        assert asked.count('matrix') <= 2, 'a path or two the pass itself asks (the lights); no figure'

    def test_a_figure_moved_is_the_one_path_asked(self, monkeypatch):
        from vrml.vrml97 import nodepath

        children, movers, _shapes = field_of_spheres()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            figures = Figures(context)
            figures.columns()
            figures.columns()
            movers[4].translation = (1.0, 0.0, 0.0)
            asked = []
            real_matrix = nodepath._NodePath.transformMatrix

            def counted(path, *a, **k):
                asked.append(path)
                return real_matrix(path, *a, **k)

            monkeypatch.setattr(nodepath._NodePath, 'transformMatrix', counted)
            figures.columns()
        figure_paths = [path for path in asked if path[-1] is movers[4].children[0]]
        assert len(figure_paths) == 1
        assert len([path for path in asked if any(node in movers for node in path)]) <= 3


def a_crowd(figures, compute, joints=9, vertices=64):
    models, roots = harness._children(figures, {'skeleton': 'gpu' if compute else 'cpu', 'joints': joints, 'vertices': vertices})
    crowd = Crowd(compute=compute)
    for model in models:
        crowd.add(model)
    return crowd, roots


def two_crowds(count=6):
    """``count`` spheres and ``count`` boxes, each with a place and a colour of its own: two groups of columns."""
    spheres, movers, _shapes = field_of_spheres(count)
    boxes = [basenodes.Transform(translation=(index * 1.1 - 6.0, 2.0, 0.0), children=[scenes.lit(basenodes.Box(size=(0.6, 0.6, 0.6)), scenes.tint(index, count))])
             for index in range(count)]
    return [*spheres, *boxes], movers


class TestTheRecordsOfAllTheGroupsAreMadeTogether:
    def groups(self, context):
        figures = Figures(context)
        figures.columns()
        return list(figures.pass_.crowds.rows.groups)

    def camera(self, x=0.0):
        camera = np.eye(4)
        camera[3, :3] = (x, -0.5, -9.0)
        return camera

    def test_they_are_the_records_each_group_makes_alone(self):
        children, _movers = two_crowds()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            groups = self.groups(context)
            assert len(groups) == 2
            camera = self.camera(0.25)
            together = webgpucrowd.blocks_of(groups, camera, [True, True])
            alone = [group.blocks(camera, True) for group in groups]
            assert together == alone and all(made for made in together)

    def test_a_group_that_stood_still_under_the_camera_it_was_made_for_answers_what_it_made(self):
        children, _movers = two_crowds()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            groups = self.groups(context)
            camera = self.camera()
            first = webgpucrowd.blocks_of(groups, camera, [True, True])
            again = webgpucrowd.blocks_of(groups, self.camera(), [False, False])
            assert all(a is b for a, b in zip(first, again, strict=True))
            moved = webgpucrowd.blocks_of(groups, self.camera(), [True, False])
            assert moved[0] == first[0] and moved[1] is first[1]
            turned = webgpucrowd.blocks_of(groups, self.camera(1.0), [False, False])
            assert turned == [group.blocks(self.camera(1.0), True) for group in groups] and turned[0] != first[0]

    def test_a_group_with_a_figure_wound_the_other_way_answers_none(self):
        children, _movers = two_crowds()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            groups = self.groups(context)
            mirror = self.camera()
            mirror[0, 0] = -1.0
            assert webgpucrowd.blocks_of(groups, mirror, [True, True]) == [None, None]


class TestAPosedCrowd:
    def frames(self, context, crowd, count=3):
        for _ in range(count):
            crowd.update(1 / 60.0, mode=context)
            drawn_image(context)

    def test_figures_the_gpu_poses_are_drawn_from_columns_with_their_own_joints(self):
        crowd, roots = a_crowd(8, True)
        with scene_context(roots, size=SIZE, api='webgpu', ibl='off') as context:
            context.platform.setPosition((0, 2, 14))
            self.frames(context, crowd)
            pass_ = context._webgpuPass
            assert crowd._skeleton is not None
            crowd.update(1 / 60.0, mode=context)
            kept = records_of(pass_.prepare(context))
            assert pass_.report().crowd_groups
            pass_.crowds.rows.forget()
            fresh = records_of(pass_.prepare(context))
            assert kept == fresh
            joints = {np.frombuffer(kept[0], np.float32).reshape(-1, webgpucrowd.OBJECT_BYTES // 4)[row, -1] for row in range(8)}
            assert len(joints) == 8 and 0.0 not in joints, 'each figure is posed from the range of its own'

    def test_the_picture_is_the_one_the_figures_asked_one_by_one_make(self):
        pictures = []
        for columns in (True, False):
            crowd, roots = a_crowd(8, True)
            with scene_context(roots, size=SIZE, api='webgpu', ibl='off') as context:
                context.platform.setPosition((0, 2, 14))
                self.frames(context, crowd, 2)
                for _ in range(2):
                    if not columns:
                        context._webgpuPass.crowds.rows.forget()
                    crowd.update(1 / 60.0, mode=context)
                    image = drawn_image(context).astype(int)
                pictures.append(image)
        assert np.abs(pictures[0] - pictures[1]).max() == 0

    def test_figures_the_processor_poses_have_their_poses_written_as_one_block_and_the_records_of_figures_asked_one_by_one(self):
        crowd, roots = a_crowd(6, False)
        with scene_context(roots, size=SIZE, api='webgpu', ibl='off') as context:
            context.platform.setPosition((0, 2, 14))
            self.frames(context, crowd)
            pass_ = context._webgpuPass
            crowd.update(1 / 60.0, mode=context)
            kept = records_of(pass_.prepare(context))
            assert pass_.report().crowd_groups
            pass_.skin.skin_palette().flush()
            palette = pass_.skin.skin_palette()
            stored = palette._copy[:palette.used].copy()
            pass_.crowds.rows.forget()
            fresh = records_of(pass_.prepare(context))
            pass_.skin.skin_palette().flush()
            assert kept == fresh
            assert np.array_equal(stored, palette._copy[:palette.used])

    def test_the_picture_of_processor_posed_figures_is_the_one_asked_one_by_one(self):
        pictures = []
        for columns in (True, False):
            crowd, roots = a_crowd(6, False)
            with scene_context(roots, size=SIZE, api='webgpu', ibl='off') as context:
                context.platform.setPosition((0, 2, 14))
                self.frames(context, crowd, 2)
                for _ in range(3):
                    if not columns:
                        context._webgpuPass.crowds.rows.forget()
                    crowd.update(1 / 60.0, mode=context)
                    image = drawn_image(context).astype(int)
                pictures.append(image)
        assert np.abs(pictures[0] - pictures[1]).max() == 0

    def test_a_few_posed_figures_are_drawn_from_columns_though_they_are_too_few_to_instance(self):
        figures = 3
        crowd, roots = a_crowd(figures, True)
        with scene_context(roots, size=SIZE, api='webgpu', ibl='off') as context:
            context.platform.setPosition((0, 2, 14))
            self.frames(context, crowd)
            pass_ = context._webgpuPass
            assert figures < pass_.frame_state.instance_minimum()
            crowd.update(1 / 60.0, mode=context)
            kept = records_of(pass_.prepare(context))
            assert pass_.report().crowd_groups and len(kept) == 1
            pass_.crowds.rows.forget()
            assert records_of(pass_.prepare(context)) == kept

    def test_the_picture_of_a_few_posed_figures_is_the_one_each_drawn_on_its_own_makes(self, monkeypatch):
        pictures = []
        for columns in (True, False):
            crowd, roots = a_crowd(3, True)
            with scene_context(roots, size=SIZE, api='webgpu', ibl='off') as context:
                context.platform.setPosition((0, 2, 14))
                if not columns:
                    monkeypatch.setattr(DeviceCrowds, 'crowds_allowed', lambda self, view: False)
                self.frames(context, crowd, 2)
                for _ in range(2):
                    crowd.update(1 / 60.0, mode=context)
                    image = drawn_image(context).astype(int)
                assert bool(context._webgpuPass.report().crowd_groups) == columns
                pictures.append(image)
            monkeypatch.undo()
        assert np.abs(pictures[0] - pictures[1]).max() == 0

    @pytest.mark.parametrize(('figures', 'instanced'), [(1, False), (3, True)])
    def test_a_lone_posed_figure_is_a_single_caster_of_each_map_and_a_few_are_an_instanced_batch(self, figures, instanced):
        crowd, roots = a_crowd(figures, True)
        with scene_context(roots, size=SIZE, api='webgpu', ibl='off', shadowCascades=2) as context:
            context.platform.setPosition((0, 2, 14))
            self.frames(context, crowd)
            scenes.shadows_every_frame(context)
            crowd.update(1 / 60.0, mode=context)
            planned = context._webgpuPass.prepare(context)
            posed = [draw for layer in planned.map_draws() for draw in layer if draw.skin is not None]
        assert posed, 'the figures cast into a map'
        assert {draw.instanced for draw in posed} == {instanced}
        assert all(draw.instances == figures for draw in posed if draw.instanced)

    def test_a_few_shapes_that_are_not_posed_are_not_drawn_from_columns(self):
        children, _movers, _shapes = field_of_spheres(3)
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawn_image(context)
            assert not context._webgpuPass.report().crowd_groups

    def test_the_shadow_boxes_of_figures_posed_on_the_processor_follow_their_poses(self):
        crowd, roots = a_crowd(6, False)
        with scene_context(roots, size=SIZE, api='webgpu', ibl='off') as context:
            context.platform.setPosition((0, 2, 14))
            self.frames(context, crowd, 4)
            pass_ = context._webgpuPass
            for _ in range(3):
                crowd.update(1 / 60.0, mode=context)
                planned = pass_.prepare(context)
                (batch,) = planned.crowd_casters
                kept = np.array(batch.local())
            pass_.crowds.rows.forget()
            planned = pass_.prepare(context)
            (batch,) = planned.crowd_casters
            assert np.abs(kept - np.array(batch.local())).max() < 1e-9


def calls_of_a_frame(context):
    """How many Python and C functions a frame of the context calls."""
    return python_calls(lambda: context.OnDraw(force=1), c_calls=True)


class TestWhatAFigureCostsAFrame:
    """A figure of a crowd is a few calls a frame, however many figures there are (the difference between the calls of two sizes is the figures')."""

    def spheres(self, count):
        children, _movers, _shapes = field_of_spheres(count)
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            # The shapes' statics are made over the frames after they arrive, a few at a time.
            for _ in range(40):
                drawn_image(context)
            return calls_of_a_frame(context)

    def test_an_instanced_sphere_is_at_most_eight_calls_a_frame(self):
        few, many = self.spheres(60), self.spheres(240)
        assert (many - few) / 180.0 <= 8.0

    def test_a_figure_the_gpu_poses_is_at_most_nine_calls_a_frame(self):
        calls = {}
        for count in (40, 160):
            crowd, roots = a_crowd(count, True)
            with scene_context(roots, size=SIZE, api='webgpu', ibl='off') as context:
                context.platform.setPosition((0, 2, 14))
                for _ in range(40):
                    crowd.update(1 / 60.0, mode=context)
                    drawn_image(context)
                crowd.update(1 / 60.0, mode=context)
                calls[count] = calls_of_a_frame(context)
        assert (calls[160] - calls[40]) / 120.0 <= 9.0


class _Static:
    bounded = True


class _Group:
    """What a table reads of a group: its shapes and statics, and whether its pictures are the ones it was made with."""

    def __init__(self, shapes):
        self.shapes = shapes
        self.statics = [_Static() for _ in shapes]
        self.picture = True

    def current(self):
        return self.picture


class TestSeveralViewsOfOneFrame:
    """A frame of parts draws the same shapes one after another in windings of their own: each finds the table made for it."""

    def tables(self):
        shapes = [(object(), object()) for _ in range(5)]
        rows = webgpucrowd.CrowdRows()
        forward, turned = _Group([shape for shape, _path in shapes]), _Group([shape for shape, _path in shapes])
        rows.record(shapes, [forward], 5, ('forward',))
        rows.record(shapes, [turned], 5, ('turned',))
        return rows, shapes, forward, turned

    def test_each_winding_finds_its_own_table_and_leaves_the_other(self):
        rows, shapes, forward, turned = self.tables()
        assert rows.select(shapes, ('forward',)) and rows.groups == [forward]
        assert rows.select(shapes, ('turned',)) and rows.groups == [turned]
        assert rows.select(shapes, ('forward',)) and rows.groups == [forward]

    def test_shapes_that_are_not_the_ones_a_table_was_made_from_find_none(self):
        rows, shapes, _forward, _turned = self.tables()
        assert not rows.select(shapes[:4], ('forward',))
        assert not rows.select([*shapes[:4], (object(), shapes[4][1])], ('forward',))
        assert not rows.select(shapes, ('another',))

    def test_a_table_whose_picture_changed_is_not_found(self):
        rows, shapes, forward, _turned = self.tables()
        forward.picture = False
        assert not rows.select(shapes, ('forward',))
        assert rows.select(shapes, ('turned',))

    def test_the_last_few_tables_are_kept(self):
        shapes = [(object(), object())]
        rows = webgpucrowd.CrowdRows()
        for index in range(webgpucrowd.CrowdRows.KEPT + 2):
            rows.record(shapes, [_Group([shapes[0][0]])], 1, (index,))
        assert not rows.select(shapes, (0,)) and rows.select(shapes, (webgpucrowd.CrowdRows.KEPT + 1,))
