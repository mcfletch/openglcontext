"""Which shadow maps a frame draws where its shadows are traced (``shadowlayers.map_policy``).

A traced frame's maps hold the shapes rays do not meet.  A light takes a map where one of them is within its reach, a map whose frustum
holds none is a cleared depth that is drawn once, and the plan is fitted to those shapes alone.
"""
import numpy as np
import pytest

from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.device import framescene, shadowlayers
from OpenGLContext.scenegraph import basenodes
from tests.helpers import scenes
from OpenGLContext.rendersettings import merged

PROJECTION = np.asarray(shadowmath.perspective_matrix(0.8, 1.0, 0.1, 100.0), dtype='d')


def box(centre, half=0.5):
    """The eight corners of a box about ``centre``."""
    offsets = np.array([[x, y, z] for x in (-half, half) for y in (-half, half) for z in (-half, half)])
    return np.asarray(centre, dtype=np.float64) + offsets


def view_back_by(distance=8.0):
    view = np.identity(4)
    view[3, 2] = -distance
    return view


def plan_of(lights, boxes, needed=True, **settings):
    """The plan for ``lights`` (nodes at the origin of the world) over casters at ``boxes``, from a camera 8 units back."""
    walked = framescene.walk(list(lights))
    view = view_back_by()
    lamps = [(node, path, np.dot(np.asarray(path.transformMatrix()), view)) for node, path in walked.lights]
    arrays = shadowlayers.box_arrays([np.asarray(boxes)])
    return shadowlayers.plan_shadows(lamps, (), view, PROJECTION, arrays=arrays, needed=arrays[1] if needed else None, **settings)


def lamp(x, y=3.0, z=0.0, **settings):
    return basenodes.PointLight(location=(x, y, z), attenuation=(1, 0, 1), **settings)


class TestThePolicy:
    def test_a_frame_whose_shadows_are_traced_draws_the_maps_of_what_is_within_reach(self):
        assert shadowlayers.map_policy(traced=True, node_casters=False).reach_only

    def test_a_frame_whose_shadows_are_maps_draws_every_light_from_every_caster(self):
        assert not shadowlayers.map_policy(traced=False, node_casters=False).reach_only

    def test_layer_nodes_that_cast_have_no_boxes_to_test_and_keep_every_map(self):
        assert not shadowlayers.map_policy(traced=True, node_casters=True).reach_only

    def test_a_frame_with_shadows_off_has_none(self):
        assert not shadowlayers.map_policy(traced=True, node_casters=False, shadows=False).reach_only


class TestWhatALightReaches:
    def test_a_light_with_a_range_reaches_the_boxes_its_sphere_touches(self):
        light = lamp(0.0)
        radius = light.effectiveRange()
        assert radius is not None
        near = box((0.0, 0.0, radius - 2.0))
        far = box((0.0, 0.0, radius + 20.0))
        assert shadowlayers.light_reaches_casters(light, (0, 0, 0), near.reshape(1, 8, 3))
        assert not shadowlayers.light_reaches_casters(light, (0, 0, 0), far.reshape(1, 8, 3))

    def test_one_box_in_reach_among_many_out_of_it_is_reached(self):
        light = lamp(0.0)
        radius = light.effectiveRange()
        boxes = np.stack([box((0.0, 0.0, radius + 50.0)), box((1.0, 0.0, 0.0)), box((radius + 99.0, 0.0, 0.0))])
        assert shadowlayers.light_reaches_casters(light, (0, 0, 0), boxes)

    def test_the_distance_is_to_the_nearest_face_of_a_box_and_not_to_its_middle(self):
        light = lamp(0.0)
        radius = light.effectiveRange()
        wide = box((radius + 2.0, 0.0, 0.0), half=5.0)
        assert shadowlayers.light_reaches_casters(light, (0, 0, 0), wide.reshape(1, 8, 3))

    def test_the_boxes_in_reach_are_those_the_sphere_touches(self):
        light = lamp(0.0)
        radius = light.effectiveRange()
        boxes = np.stack([box((0.0, 0.0, radius + 50.0)), box((1.0, 0.0, 0.0)), box((radius + 99.0, 0.0, 0.0)), box((0.0, 2.0, 0.0))])
        found = shadowlayers.boxes_in_reach(light, (0, 0, 0), boxes)
        assert np.array_equal(found, boxes[[1, 3]])

    def test_a_light_with_no_range_reaches_everything(self):
        light = basenodes.PointLight(location=(0, 3, 0))
        assert shadowlayers.light_reaches_casters(light, (0, 0, 0), box((900.0, 0.0, 0.0)).reshape(1, 8, 3))

    def test_a_directional_light_reaches_everything(self):
        sun = basenodes.DirectionalLight(direction=(-1, -1, -1))
        assert shadowlayers.light_reaches_casters(sun, (0, 0, 0), box((900.0, 0.0, 0.0)).reshape(1, 8, 3))

    def test_no_casters_are_reached_by_none_of_them_and_a_light_that_cannot_tell_keeps_its_map(self):
        class Unsure:
            def effectiveRange(self):
                return None

        assert shadowlayers.light_reaches_casters(Unsure(), (0, 0, 0), box((900.0, 0.0, 0.0)).reshape(1, 8, 3))


class TestBoxArrays:
    def test_the_points_are_the_corners_and_the_boxes_are_the_boxes(self):
        boxes = np.stack([box((0, 0, 0)), box((4, 0, 0))])
        points, held = shadowlayers.box_arrays([boxes])
        assert held.shape == (2, 8, 3) and points.shape == (16, 3)
        assert np.array_equal(points, boxes.reshape(-1, 3))

    def test_sets_are_joined_and_empty_ones_are_left_out(self):
        points, held = shadowlayers.box_arrays([np.zeros((0, 8, 3)), np.stack([box((0, 0, 0))]), np.stack([box((4, 0, 0)), box((8, 0, 0))])])
        assert held.shape == (3, 8, 3) and points.shape == (24, 3)

    def test_no_boxes_is_none(self):
        assert shadowlayers.box_arrays([]) is None
        assert shadowlayers.box_arrays([np.zeros((0, 8, 3))]) is None


class TestTheMapsOfALight:
    def test_a_point_light_has_a_face_for_the_casters_it_sees_and_empty_faces_for_the_rest(self):
        plan = plan_of([lamp(0.0, 5.0)], [box((0.0, 0.0, 0.0))])
        assert len(plan.faces) == 6
        assert sum(not face.empty for face in plan.faces) == 1, 'the caster is below the light'
        assert [face.empty for face in plan.faces].count(True) == 5

    def test_the_faces_of_a_plan_not_given_the_casters_are_all_drawn(self):
        plan = plan_of([lamp(0.0, 5.0)], [box((0.0, 0.0, 0.0))], needed=False)
        assert not any(face.empty for face in plan.faces)

    def test_a_light_that_reaches_no_caster_takes_no_slot_and_its_slot_goes_to_the_next(self):
        walked_lights = [lamp(0.0, 3.0, 400.0), lamp(1.0), lamp(-1.0)]
        plan = plan_of(walked_lights, [box((0.0, 0.0, 0.0))])
        assert [slot.light_index for slot in plan.slots] == [1, 2]

    def test_without_the_casters_the_first_lights_have_the_slots(self):
        slots = shadowlayers.MAX_SHADOW_LIGHTS
        lights = [lamp(0.0, 3.0, 400.0), *(lamp(0.25 * at - 1.0) for at in range(slots))]
        assert [slot.light_index for slot in plan_of(lights, [box((0, 0, 0))], needed=False).slots] == list(range(slots))
        assert [slot.light_index for slot in plan_of(lights, [box((0, 0, 0))]).slots] == list(range(1, slots + 1))

    def test_a_spot_light_whose_cone_holds_no_caster_takes_no_slot(self):
        up = basenodes.SpotLight(location=(0, 5, 0), direction=(0, 1, 0), cutOffAngle=0.5, beamWidth=0.3, intensity=1.0)
        down = basenodes.SpotLight(location=(0, 5, 0), direction=(0, -1, 0), cutOffAngle=0.5, beamWidth=0.3, intensity=1.0)
        plan = plan_of([up, down], [box((0.0, 0.0, 0.0))])
        assert [(slot.light_index, slot.kind) for slot in plan.slots] == [(1, shadowlayers.KIND_SPOT)]
        assert [layer.empty for layer in plan.layers] == [False]

    def test_a_directional_light_has_empty_cascades_where_no_caster_is(self):
        sun = basenodes.DirectionalLight(direction=(0, -1, 0), intensity=1.0)
        near = box((0.0, 0.0, 6.0))
        plan = plan_of([sun], [near], cascades=2)
        assert len(plan.layers) == 2 and plan.slots[0].cascades == 2
        assert any(not layer.empty for layer in plan.layers)

    def test_the_maps_of_a_plan_made_for_the_casters_look_where_those_of_every_caster_look(self):
        plain = plan_of([lamp(0.0, 5.0)], [box((0.0, 0.0, 0.0))], needed=False)
        needed = plan_of([lamp(0.0, 5.0)], [box((0.0, 0.0, 0.0))])
        for kept, drawn in zip(plain.faces, needed.faces, strict=True):
            assert np.array_equal(kept.view, drawn.view)

    def test_the_cube_is_fitted_to_the_casters_it_holds_and_not_to_the_scene(self):
        near = box((0.0, 0.0, 0.0))
        far = box((300.0, 0.0, 0.0))
        everything = shadowlayers.box_arrays([np.stack([near, far])])
        only = shadowlayers.box_arrays([np.stack([near])])
        walked = framescene.walk([lamp(0.0, 5.0)])
        view = view_back_by()
        lamps = [(node, path, np.dot(np.asarray(path.transformMatrix()), view)) for node, path in walked.lights]
        wide = shadowlayers.plan_shadows(lamps, (), view, PROJECTION, arrays=everything).slots[0]
        tight = shadowlayers.plan_shadows(lamps, (), view, PROJECTION, arrays=only, needed=only[1]).slots[0]
        assert tight.far < wide.far / 10.0

    def test_casters_beyond_a_lights_range_neither_fit_its_planes_nor_fill_its_maps(self):
        light = lamp(0.0, 5.0)
        radius = light.effectiveRange()
        near, far = box((0.0, 0.0, 0.0)), box((radius + 100.0, 5.0, 0.0))
        plan = plan_of([light], np.stack([near, far]))
        assert plan.slots[0].far < radius, 'fitted to the caster in range'
        assert sum(not face.empty for face in plan.faces) == 1, 'the face toward the far caster holds nothing'

    def test_the_slots_a_dropped_light_leaves_do_not_move_the_cube_numbers_of_the_rest(self):
        plan = plan_of([lamp(0.0, 3.0, 400.0), lamp(1.0), lamp(-1.0)], [box((0.0, 0.0, 0.0))])
        assert [slot.first_layer for slot in plan.slots] == [0, 1]
        assert plan.cubes == 2 and len(plan.faces) == 12
        assert [face.slot for face in plan.faces] == [0] * 6 + [1] * 6


class TestManyFrustaAtOnce:
    def test_each_row_is_the_answer_for_that_map(self):
        plan = plan_of([lamp(0.0, 5.0)], [box((0.0, 0.0, 0.0))], needed=False)
        boxes = np.stack([box((0.0, 0.0, 0.0)), box((6.0, 5.0, 0.0)), box((0.0, 20.0, 0.0)), box((-9.0, 5.0, 3.0))])
        together = shadowlayers.inside_frusta(boxes, [face.view for face in plan.faces], [face.projection for face in plan.faces])
        assert together.shape == (6, 4)
        for row, face in zip(together, plan.faces, strict=True):
            assert np.array_equal(row, shadowlayers.inside_frustum(boxes, face.view, face.projection))
        assert together.any(axis=1).sum() >= 3

    def test_no_boxes_and_no_maps_are_empty_answers(self):
        assert shadowlayers.inside_frusta(np.zeros((0, 8, 3)), [np.eye(4)], [np.eye(4)]).shape == (1, 0)


class TestThePlanesOfAMap:
    def test_snapped_planes_enclose_the_ones_asked_for(self):
        for near, far in [(0.3, 12.0), (1.0, 2.0), (0.05, 400.0), (7.77, 7.78)]:
            snapped_near, snapped_far = shadowlayers.snap_planes(near, far)
            assert snapped_near <= near and snapped_far >= far
            assert snapped_near > near / 2 ** 0.25 / 1.0001 and snapped_far < far * 2 ** 0.25 * 1.0001

    def test_planes_already_on_a_step_stay(self):
        near, far = shadowlayers.snap_planes(0.37, 51.0)
        assert shadowlayers.snap_planes(near, far) == (near, far)

    def test_a_small_move_of_a_caster_leaves_the_planes_of_a_traced_cube_as_they_were(self):
        light = lamp(0.0, 5.0, intensity=40.0)
        first = plan_of([light], [box((0.0, 0.0, 0.0)), box((6.0, 0.0, 0.0))])
        second = plan_of([light], [box((0.0, 0.0, 0.0)), box((6.2, 0.1, 0.0))])
        assert first.slots[0].near == second.slots[0].near and first.slots[0].far == second.slots[0].far
        assert all(np.array_equal(a.projection, b.projection) for a, b in zip(first.faces, second.faces, strict=True))

    def test_a_plan_made_of_every_caster_keeps_the_planes_it_is_fitted_to(self):
        light = lamp(0.0, 5.0, intensity=40.0)
        first = plan_of([light], [box((0.0, 0.0, 0.0)), box((6.0, 0.0, 0.0))], needed=False)
        second = plan_of([light], [box((0.0, 0.0, 0.0)), box((6.2, 0.1, 0.0))], needed=False)
        assert first.slots[0].far != second.slots[0].far


class TestThePlanesAreHeld:
    def test_the_planes_of_the_frame_before_are_kept_while_they_hold_the_casters(self):
        light = lamp(0.0, 5.0, intensity=40.0)
        walked = framescene.walk([light])
        view = view_back_by()
        lamps = [(node, path, np.dot(np.asarray(path.transformMatrix()), view)) for node, path in walked.lights]

        def planned(boxes, previous=None):
            arrays = shadowlayers.box_arrays([np.asarray(boxes)])
            return shadowlayers.plan_shadows(lamps, (), view, PROJECTION, arrays=arrays, needed=arrays[1], previous=previous)

        first = planned([box((0.0, 0.0, 0.0)), box((6.0, 0.0, 0.0))])
        # the near caster moves off and the far one back: both inside the planes the light had
        drifted = [box((0.0, 0.3, 0.0)), box((5.6, 0.0, 0.0))]
        kept = planned(drifted, previous=first)
        assert (kept.slots[0].near, kept.slots[0].far) == (first.slots[0].near, first.slots[0].far)
        # a caster nearer than the held near plane takes the planes to new steps
        nearer = planned([box((0.0, 3.5, 0.0)), box((6.0, 0.0, 0.0))], previous=first)
        assert nearer.slots[0].near < first.slots[0].near

    def test_the_views_of_a_cube_are_kept_while_its_light_stays_where_it_was(self):
        light = lamp(0.0, 5.0, intensity=40.0)
        walked = framescene.walk([light])
        view = view_back_by()
        lamps = [(node, path, np.dot(np.asarray(path.transformMatrix()), view)) for node, path in walked.lights]
        arrays = shadowlayers.box_arrays([np.stack([box((0.0, 0.0, 0.0)), box((6.0, 0.0, 0.0))])])

        def planned(previous=None):
            return shadowlayers.plan_shadows(lamps, (), view, PROJECTION, arrays=arrays, needed=arrays[1], previous=previous)

        first = planned()
        again = planned(first)
        assert all(a.view is b.view for a, b in zip(first.faces, again.faces, strict=True))
        light.location = (0.0, 5.5, 0.0)
        moved = planned(first)
        assert not any(a.view is b.view for a, b in zip(first.faces, moved.faces, strict=True))
        assert np.array_equal(moved.faces[0].view, planned().faces[0].view)

    def test_planes_far_wider_than_the_casters_are_not_held(self):
        held = (0.1, 4000.0)
        assert shadowlayers.snap_planes(3.0, 40.0, held)[1] < 100.0
        assert shadowlayers.snap_planes(3.0, 40.0, (2.9, 41.0)) == (2.9, 41.0)


class TestTheKeysOfTheMaps:
    """A map is drawn again where its key is not the one it was last drawn from."""

    def plan(self):
        return plan_of([lamp(0.0, 5.0)], [box((0.0, 0.0, 0.0)), box((6.0, 5.0, 0.0)), box((0.0, 0.0, 30.0))])

    def test_every_map_that_holds_nothing_has_the_same_key_whatever_its_view(self):
        plan = self.plan()
        keys = shadowlayers.map_keys(plan, object(), (64, 64))
        empty = [key for key, face in zip(keys, plan.faces, strict=True) if face.empty]
        assert len(empty) == 4 and len(set(empty)) == 1 and empty[0][0] is shadowlayers.EMPTY

    def test_the_maps_that_hold_casters_are_drawn_again_where_the_casters_are_another_set(self):
        plan = self.plan()
        one, other = object(), object()
        first = shadowlayers.map_keys(plan, one, (64, 64))
        second = shadowlayers.map_keys(plan, other, (64, 64))
        assert [a != b for a, b in zip(first, second, strict=True)] == [not face.empty for face in plan.faces]

    def test_a_map_that_sees_none_of_what_moves_is_kept_while_the_steady_casters_are(self):
        plan = self.plan()
        steady = object()
        moving = np.stack([box((0.0, 0.0, 0.0))])
        first = shadowlayers.map_keys(plan, object(), (64, 64), steady, moving)
        second = shadowlayers.map_keys(plan, object(), (64, 64), steady, moving)
        seen = [(a == b) for a, b in zip(first, second, strict=True)]
        assert seen.count(False) == 1, 'the face that sees the moving box is the only one drawn again'

    def test_a_map_that_sees_the_moving_casters_is_drawn_again_and_one_that_does_not_is_kept(self):
        plan = self.plan()
        steady = object()
        moving = np.stack([box((0.0, 0.0, 0.0))])
        first = shadowlayers.map_keys(plan, object(), (64, 64), steady, moving)
        second = shadowlayers.map_keys(plan, object(), (64, 64), steady, np.stack([box((0.0, 0.0, 0.0))]))
        face = [index for index, each in enumerate(plan.faces) if not each.empty]
        assert sorted(first[i] != second[i] for i in face) == [False, True], 'the other face holds the steady casters alone'

    def test_new_steady_casters_draw_every_map_that_holds_any_again(self):
        plan = self.plan()
        casters = object()
        first = shadowlayers.map_keys(plan, casters, (64, 64), object(), np.zeros((0, 8, 3)))
        second = shadowlayers.map_keys(plan, casters, (64, 64), object(), np.zeros((0, 8, 3)))
        assert [a != b for a, b in zip(first, second, strict=True)] == [not face.empty for face in plan.faces]

    def test_the_size_of_the_target_is_part_of_the_key(self):
        plan = self.plan()
        casters = object()
        assert shadowlayers.map_keys(plan, casters, (64, 64)) != shadowlayers.map_keys(plan, casters, (128, 128))


@pytest.mark.parametrize('empty', [False, True])
def test_the_packed_block_has_the_slots_of_the_plan(empty):
    plan = plan_of([lamp(0.0, 3.0, 400.0), lamp(1.0)], [box((0.0, 0.0, 0.0))], needed=empty)
    block = shadowlayers.pack_shadows(plan, view_back_by())
    assert len(block) == shadowlayers.SHADOWS_BYTES
    assert np.frombuffer(block, np.float32, 1)[0] == len(plan.slots)


# --- in the pass: a traced frame on Vulkan ------------------------------------------------------

SIZE = (64, 64)


class Frames:
    """A traced scene drawn a frame at a time: the depth passes each frame encodes, and the slots of its plan."""

    def __init__(self, children, traced=True, **definition):
        from OpenGLContext.testing.glcontext import vulkan_unavailable
        from OpenGLContext.testing.scenes import scene_context

        reason = vulkan_unavailable(prefer='software')
        if reason:
            pytest.skip(reason)
        self.manager = scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', shadowCascades=2, **merged({'shadowing': {'method': 'rays' if traced else 'maps'}}, definition))
        self.context = self.manager.__enter__()
        if not self.context.windowsystem.device.ray_queries:
            self.manager.__exit__(None, None, None)
            pytest.skip('no ray queries')

    def draw(self):
        from OpenGLContext.testing.scenes import drawn_image

        drawn_image(self.context)
        shadow_pass = self.context._devicePass
        return shadow_pass.shadow_passes_drawn

    def close(self):
        self.manager.__exit__(None, None, None)


@pytest.fixture
def frames_of():
    made = []

    def make(children, **definition):
        made.append(Frames(children, **definition))
        return made[-1]

    yield make
    for each in made:
        each.close()


def traced_scene(light):
    """A floor under a light, and a box that no ray meets (``visibleToRays`` false) so that only the maps shadow it."""
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    look = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))
    mover = basenodes.Transform(translation=(0.0, 1.0, 0.0), children=[
        basenodes.Shape(geometry=basenodes.Box(size=(1.0, 1.0, 1.0)), appearance=look, visibleToRays=False)])
    return [
        basenodes.Viewpoint(position=(0.0, 4.0, 9.0), orientation=(1.0, 0.0, 0.0, -0.3)), basenodes.NavigationInfo(headlight=False), light,
        basenodes.Transform(translation=(0.0, -0.1, 0.0), children=[basenodes.Shape(geometry=basenodes.Box(size=(12.0, 0.2, 12.0)), appearance=look)]),
        mover], mover


class TestInTheTracedPass:
    def test_a_point_light_draws_one_face_and_clears_five(self, frames_of):
        children, _mover = traced_scene(basenodes.PointLight(location=(0.0, 5.0, 0.0), intensity=40.0, attenuation=(1, 0, 1), radius=30.0))
        frames = frames_of(children)
        assert [frames.draw() for _ in range(3)] == [6, 0, 0]

    def test_a_caster_that_moves_inside_one_face_draws_that_face_alone(self, frames_of):
        children, mover = traced_scene(basenodes.PointLight(location=(0.0, 5.0, 0.0), intensity=40.0, attenuation=(1, 0, 1), radius=30.0))
        frames = frames_of(children)
        for _ in range(3):
            frames.draw()
        mover.translation = (0.5, 1.0, 0.0)
        assert frames.draw() == 1
        assert frames.draw() == 0

    def test_a_shape_a_proxy_casts_for_is_in_no_map_of_a_traced_frame_and_in_the_maps_of_any_other(self, frames_of):
        children, mover = traced_scene(basenodes.PointLight(location=(0.0, 5.0, 0.0), intensity=40.0, attenuation=(1, 0, 1), radius=30.0))
        mover.children[0].shadowByProxy = True
        assert [frames_of(children).draw() for _ in range(1)] == [0]
        assert frames_of(children, traced=False).draw() == 6

    def test_a_light_that_reaches_no_caster_has_no_map(self, frames_of):
        children, _mover = traced_scene(basenodes.PointLight(location=(0.0, 3.0, -14.0), intensity=0.4, attenuation=(1, 0, 1)))
        frames = frames_of(children)
        assert [frames.draw() for _ in range(3)] == [0, 0, 0]

    @staticmethod
    def posed_scene():
        """A point light over a figure on one side and a box rays do not meet on the other, and the figure."""
        children, _mover = traced_scene(basenodes.PointLight(location=(0.0, 6.0, 0.0), intensity=40.0, attenuation=(1, 0, 1)))
        figure = scenes.skinned_bar([np.eye(4), np.eye(4)])
        children = [*children[:-1], basenodes.Transform(translation=(6.0, 4.0, 0.0), children=[figure])]
        children.append(basenodes.Transform(translation=(-6.0, 4.0, 0.0), children=[
            basenodes.Shape(geometry=basenodes.Box(size=(1.0, 1.0, 1.0)), appearance=children[-1].children[0].appearance, visibleToRays=False)]))
        return children, figure

    def test_a_pose_that_changes_draws_the_faces_that_see_the_figure_and_not_the_ones_that_see_scenery(self, frames_of):
        children, figure = self.posed_scene()
        frames = frames_of(children, shadowing={'figures': False})
        assert [frames.draw() for _ in range(3)][-1] == 0
        figure.geometry.set_skin_matrices(np.array([np.eye(4), scenes.bend(0.0, slide=(0.0, 0.2, 0.0))], dtype=np.float64))
        assert frames.draw() == 1, 'the face that sees the figure; the one that sees the box holds what it held'

    def test_a_pose_of_a_figure_in_the_ray_scene_draws_no_face(self, frames_of):
        children, figure = self.posed_scene()
        frames = frames_of(children)
        assert [frames.draw() for _ in range(3)][-1] == 0
        figure.geometry.set_skin_matrices(np.array([np.eye(4), scenes.bend(0.0, slide=(0.0, 0.2, 0.0))], dtype=np.float64))
        assert frames.draw() == 0


class TestWhatAMapDoesNotShadow:
    """A map that holds a small caster near its light leaves lit what lies beyond the caster's distance."""

    @staticmethod
    def floor_row(children, **definition):
        from OpenGLContext.testing.glcontext import vulkan_unavailable
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        reason = vulkan_unavailable(prefer='software')
        if reason:
            pytest.skip(reason)
        with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', shadowCascades=2, **merged({'shadowing': {'method': 'rays'}}, definition)) as context:
            for _ in range(3):
                picture = drawn_image(context)
            if not context.windowsystem.device.ray_queries:
                pytest.skip('no ray queries')
        return picture[SIZE[1] * 3 // 4].astype(float).mean(axis=1)

    @pytest.mark.parametrize('light', [
        lambda: basenodes.PointLight(location=(0.0, 5.0, 0.0), intensity=60.0, attenuation=(1, 0, 1)),
        lambda: basenodes.SpotLight(location=(0.0, 5.0, 0.0), direction=(0.0, -1.0, 0.0), cutOffAngle=1.2, beamWidth=1.0, intensity=60.0, attenuation=(1, 0, 1)),
    ], ids=['point', 'wide spot'])
    def test_a_floor_beyond_the_distance_of_every_caster_in_the_map_is_as_lit_as_without_it(self, light):
        children, mover = traced_scene(light())
        mover.translation = (0.0, 3.5, 0.0)
        with_map = self.floor_row(children)
        mover.children[0].castShadow = False
        without = self.floor_row(children)
        # the floor's edge columns are as far from the light as the floor goes
        assert abs(with_map[:6] - without[:6]).max() < 0.1 * without[:6].max() + 2.0, (with_map[:6], without[:6])


def test_the_store_casters_a_traced_frame_maps_are_kept_with_the_list_they_were_chosen_from():
    from types import SimpleNamespace

    from OpenGLContext.passes.device.devicepass import DevicePass

    made = DevicePass(object())
    casters = [SimpleNamespace(rays=True, proxied=False, posed_rays=False), SimpleNamespace(rays=False, proxied=False, posed_rays=False),
               SimpleNamespace(rays=False, proxied=True, posed_rays=False), SimpleNamespace(rays=False, proxied=False, posed_rays=True)]
    first = made.shadows.stored_map_casters(casters, True)
    assert first == [casters[1]]
    assert made.shadows.stored_map_casters(casters, True) is first
    assert made.shadows.stored_map_casters(casters, False) == [casters[1], casters[3]], 'figures in the maps where the ray scene does not hold them'
    again = list(casters)
    again[0] = SimpleNamespace(rays=False, proxied=False, posed_rays=False)
    assert made.shadows.stored_map_casters(again, True) == [again[0], again[1]]
