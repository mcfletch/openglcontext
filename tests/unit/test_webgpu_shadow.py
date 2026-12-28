"""The shadow plan of a WebGPU frame: which lights get maps, from where, and the block the shader reads."""

import numpy as np
import pytest

from OpenGLContext.passes import shadowmath, webgpuscene, webgpushadow
from OpenGLContext.scenegraph import basenodes
from tests.unit import webgpu_scenes as scenes


class Mode:
    """What a bounding volume asks of the render pass."""

    context = None
    shader_mode = True


def planned(children, camera=None, **settings):
    """``(plan, camera view)`` of a scene's frame, from a camera 8 units back looking at the origin."""
    walked = webgpuscene.walk(children)
    view = np.identity(4) if camera is None else camera
    view = view.copy()
    view[3, 2] = -8.0
    projection = np.asarray(
        shadowmath.perspective_matrix(0.8, 1.0, 0.1, 100.0), dtype='d')
    lamps = [(node, path, np.dot(np.asarray(path.transformMatrix()), view)) for node, path in walked.lights]
    casters = webgpushadow.caster_records(walked.shapes, Mode())
    return webgpushadow.plan_shadows(lamps, casters, view, projection, **settings), view


def floor_and_sphere(*lights):
    return [*lights, scenes.lit(basenodes.Sphere(radius=1.0)),
            basenodes.Transform(translation=(0, -1.5, 0), children=[
                scenes.lit(basenodes.Box(size=(8, 0.2, 8)))])]


SUN = lambda **kw: basenodes.DirectionalLight(direction=(-1, -1, -1), intensity=1.0, **kw)  # noqa: E731 a scene builder
SPOT = lambda **kw: basenodes.SpotLight(  # noqa: E731 a scene builder
    location=(0, 5, 0), direction=(0, -1, 0), cutOffAngle=0.5, beamWidth=0.3, intensity=1.0, **kw)


class TestWhichLightsCast:
    def test_a_spot_light_is_one_map_of_the_spot_matrices(self):
        plan, _view = planned(floor_and_sphere(SPOT()))
        assert [(s.kind, s.light_index, s.cascades) for s in plan.slots] == [(webgpushadow.KIND_SPOT, 0, 1)]
        (layer,) = plan.layers
        view, projection = shadowmath.look_at_matrix((0, 5, 0), (0, -1, 0)), layer.projection
        assert np.allclose(layer.view, view)
        assert projection[2, 3] != 0.0, 'a perspective map'
        assert layer.bias == shadowmath.depth_bias_terms(projection, shadowmath.SHADOW_DEPTH_BIAS, 2048)

    def test_a_directional_light_is_a_stack_of_cascades(self):
        plan, _view = planned(floor_and_sphere(SUN()), cascades=3)
        (slot,) = plan.slots
        assert slot.kind == webgpushadow.KIND_DIRECTIONAL and slot.cascades == 3
        assert len(plan.layers) == 3
        assert slot.splits == sorted(slot.splits) and len(set(slot.splits)) == 3
        assert all(layer.projection[2, 3] == 0.0 for layer in plan.layers), 'orthographic maps'

    def test_a_cascade_holds_a_caster_between_the_sun_and_what_the_camera_sees(self):
        up_sun = (15.0, 15.0, 15.0)
        overhead = basenodes.Transform(translation=up_sun, children=[scenes.lit(basenodes.Sphere(radius=1.0))])
        plan, _view = planned([*floor_and_sphere(SUN()), overhead], cascades=3)
        clips = [np.dot((*up_sun, 1.0), np.dot(layer.view, layer.projection)) for layer in plan.layers]
        # A caster casts into the cascades whose footprint it stands over, across the light.
        over = [clip for clip in clips if np.abs(clip[:2]).max() <= 1.0]
        assert over, 'the caster stands over no cascade'
        assert all(clip[2] >= -1.0 for clip in over), 'a cascade clips the caster at its near plane: %r' % [clip[2] for clip in over]

    def test_the_cascades_never_pass_the_maximum(self):
        plan, _ = planned(floor_and_sphere(SUN()), cascades=9)
        assert len(plan.layers) == webgpushadow.MAX_CASCADES

    def test_a_light_that_says_it_casts_no_shadow_has_no_map(self):
        plan, _ = planned(floor_and_sphere(SUN(shadows=False)))
        assert plan.slots == [] and plan.layers == []

    def test_a_point_light_is_a_cube_of_six_faces_from_its_position(self):
        plan, _ = planned(floor_and_sphere(basenodes.PointLight(location=(0, 4, 0))))
        (slot,) = plan.slots
        assert (slot.kind, slot.light_index, slot.first_layer) == (webgpushadow.KIND_POINT, 0, 0)
        assert plan.layers == [] and plan.cubes == 1 and len(plan.faces) == 6
        for face, layer in enumerate(plan.faces):
            assert (layer.slot, layer.cascade) == (0, face)
            assert np.allclose(layer.view, shadowmath.cube_face_view((0, 4, 0), face))
        assert slot.position == (0.0, 4.0, 0.0)

    def test_a_cubes_projection_is_ninety_degrees_over_the_range_of_the_casters(self):
        plan, _ = planned(floor_and_sphere(basenodes.PointLight(location=(0, 4, 0))))
        (slot,) = plan.slots
        projection = plan.faces[0].projection
        assert np.allclose(projection, shadowmath.cube_projection(slot.near, slot.far))
        assert slot.near >= 0.05 and slot.far > slot.near + 0.1
        assert slot.far == pytest.approx(slot.far)

    def test_a_cube_has_half_the_resolution_of_the_other_maps(self):
        plan, _ = planned(floor_and_sphere(basenodes.PointLight(location=(0, 4, 0))), resolution=2048)
        assert plan.cube_resolution == 1024
        plan, _ = planned(floor_and_sphere(basenodes.PointLight(location=(0, 4, 0))), resolution=256)
        assert plan.cube_resolution == shadowmath.SHADOW_MIN_RESOLUTION

    def test_a_cubes_bias_is_in_texels_of_its_own_resolution(self):
        plan, _ = planned(floor_and_sphere(basenodes.PointLight(location=(0, 4, 0))), resolution=2048)
        (slot,) = plan.slots
        assert slot.bias == shadowmath.depth_bias_terms(
            plan.faces[0].projection, shadowmath.SHADOW_DEPTH_BIAS, 1024)

    def test_a_spot_wider_than_one_perspective_map_is_a_cube_at_its_position(self):
        wide = basenodes.SpotLight(location=(0, 5, 0), direction=(0, -1, 0), cutOffAngle=1.5)
        plan, _ = planned(floor_and_sphere(wide))
        (slot,) = plan.slots
        assert slot.kind == webgpushadow.KIND_POINT and slot.position == (0.0, 5.0, 0.0)
        assert len(plan.faces) == 6 and plan.layers == []

    def test_a_spot_that_one_map_holds_stays_a_perspective_map(self):
        plan, _ = planned(floor_and_sphere(SPOT()))
        assert plan.slots[0].kind == webgpushadow.KIND_SPOT and plan.faces == []

    def test_cubes_and_maps_share_the_slots(self):
        plan, _ = planned(floor_and_sphere(SUN(), basenodes.PointLight(location=(1, 4, 1)), SPOT(),
                                           basenodes.PointLight(location=(-1, 4, 1))), cascades=2)
        assert [s.kind for s in plan.slots] == [webgpushadow.KIND_DIRECTIONAL, webgpushadow.KIND_POINT,
                                                webgpushadow.KIND_SPOT, webgpushadow.KIND_POINT]
        assert plan.cubes == 2 and len(plan.faces) == 12 and len(plan.layers) == 3
        assert [s.first_layer for s in plan.slots if s.kind == webgpushadow.KIND_POINT] == [0, 1]
        assert [face.slot for face in plan.faces] == [1] * 6 + [3] * 6

    def test_the_lights_keep_their_own_index_among_the_scenes_lights(self):
        plan, _ = planned(floor_and_sphere(
            basenodes.PointLight(location=(1, 1, 1), shadows=False), SUN(), SPOT()))
        assert [(s.light_index, s.kind) for s in plan.slots] == [
            (1, webgpushadow.KIND_DIRECTIONAL), (2, webgpushadow.KIND_SPOT)]

    def test_no_more_lights_cast_than_there_are_slots(self):
        lights = [SPOT() for _ in range(webgpushadow.MAX_SHADOW_LIGHTS + 2)]
        plan, _ = planned(floor_and_sphere(*lights))
        assert len(plan.slots) == webgpushadow.MAX_SHADOW_LIGHTS

    def test_the_lights_named_as_casting_are_the_only_ones_asked(self, monkeypatch):
        lights = [basenodes.PointLight(location=(1, 1, 1), shadows=False) for _ in range(30)] + [SUN(), SPOT()]
        scene = floor_and_sphere(*lights)
        walked = webgpuscene.walk(scene)
        view = np.identity(4)
        view[3, 2] = -8.0
        projection = np.asarray(shadowmath.perspective_matrix(0.8, 1.0, 0.1, 100.0), dtype='d')
        lamps = [(node, path, np.dot(np.asarray(path.transformMatrix()), view)) for node, path in walked.lights]
        casters = webgpushadow.caster_records(walked.shapes, Mode())
        asked = []
        real = webgpushadow._casts
        monkeypatch.setattr(webgpushadow, '_casts', lambda light: asked.append(light) or real(light))
        every = webgpushadow.plan_shadows(lamps, casters, view, projection)
        assert len(asked) == len(lamps)
        asked.clear()
        named = webgpushadow.plan_shadows(lamps, casters, view, projection, candidates=(30, 31))
        assert asked == []
        assert [(s.light_index, s.kind) for s in named.slots] == [(s.light_index, s.kind) for s in every.slots] == [
            (30, webgpushadow.KIND_DIRECTIONAL), (31, webgpushadow.KIND_SPOT)]

    def test_a_scene_with_nothing_to_cast_has_no_maps(self):
        plan, _ = planned([SUN()])
        assert plan.slots == []

    def test_a_shape_that_does_not_cast_is_not_a_caster(self):
        sphere = scenes.lit(basenodes.Sphere(radius=1.0))
        sphere.castShadow = False
        plan, _ = planned([SUN(), sphere])
        assert plan.slots == []

    def test_the_intensity_is_the_lights_own_held_to_one(self):
        plan, _ = planned(floor_and_sphere(SUN(shadowIntensity=0.4)))
        assert plan.slots[0].intensity == pytest.approx(0.4)

    def test_a_shadow_distance_fades_the_far_cascades(self):
        plan, _ = planned(floor_and_sphere(SUN()), distance=6.0)
        assert plan.slots[0].fade == pytest.approx((4.8, 6.0))


class TestTheBlock:
    def test_it_is_as_long_as_the_shader_declares(self):
        plan, view = planned(floor_and_sphere(SUN(), SPOT()))
        assert len(webgpushadow.pack_shadows(plan, view)) == webgpushadow.SHADOWS_BYTES

    def test_the_parameters_are_the_slot_count_normal_offset_texel_and_softness(self):
        plan, view = planned(floor_and_sphere(SUN()), resolution=1024, soft=True)
        params = np.frombuffer(webgpushadow.pack_shadows(plan, view), np.float32, 4)
        assert params.tolist() == pytest.approx([1.0, webgpushadow.NORMAL_OFFSET, 1.0 / 1024, 1.0])

    def test_a_slots_row_names_its_light_kind_intensity_and_cascades(self):
        plan, view = planned(floor_and_sphere(basenodes.PointLight(location=(1, 1, 1), shadows=False), SUN(), SPOT()),
                             cascades=2)
        rows = np.frombuffer(webgpushadow.pack_shadows(plan, view), np.float32, 32, offset=16).reshape(8, 4)
        assert rows[0].tolist() == [1.0, webgpushadow.KIND_DIRECTIONAL, 1.0, 2.0]
        assert rows[1].tolist() == [2.0, webgpushadow.KIND_SPOT, 1.0, 1.0]

    def test_a_cubes_rows_are_its_position_near_far_and_bias(self):
        plan, view = planned(floor_and_sphere(basenodes.PointLight(location=(1.0, 4.0, 2.0))))
        (slot,) = plan.slots
        block = webgpushadow.pack_shadows(plan, view)
        most = webgpushadow.MAX_SHADOW_LIGHTS
        cubes = np.frombuffer(block, np.float32, 12 * most, offset=len(block) - 48 * most).reshape(3 * most, 4)
        assert cubes[0].tolist() == pytest.approx([1.0, 4.0, 2.0, slot.near])
        assert cubes[most].tolist() == pytest.approx([slot.far, *slot.bias])
        assert not cubes[1:most].any() and not cubes[most + 1:2 * most].any() and not cubes[2 * most + 1:].any()

    def test_a_slot_that_is_a_cube_names_the_cube_where_a_map_names_its_first_layer(self):
        plan, view = planned(floor_and_sphere(SUN(), basenodes.PointLight(location=(1, 4, 1)), SPOT(),
                                              basenodes.PointLight(location=(-1, 4, 1))), cascades=2)
        offset = 16 + 16 * webgpushadow.MAX_SHADOW_LIGHTS
        fades = np.frombuffer(webgpushadow.pack_shadows(plan, view), np.float32, 16, offset=offset).reshape(4, 4)
        assert fades[:, 2].tolist() == [0.0, 0.0, 2.0, 1.0], 'the sun: layer 0; the cubes 0 and 1; the spot: layer 2'

    def test_a_layers_matrix_takes_an_eye_position_to_the_lights_clip_space(self):
        plan, view = planned(floor_and_sphere(SPOT()))
        block = webgpushadow.pack_shadows(plan, view)
        offset = 16 + 16 * webgpushadow.MAX_SHADOW_LIGHTS * 3
        wgsl = np.frombuffer(block, np.float32, 16, offset=offset).reshape(4, 4).T   # WGSL reads memory by columns
        layer = plan.layers[0]
        world = np.array([0.5, 0.0, 0.25, 1.0])
        eye = world @ view
        expected = world @ layer.view.astype('d') @ layer.projection.astype('d')
        assert (wgsl.astype('d') @ eye == pytest.approx(expected, rel=1e-4, abs=1e-5))


class TestWhatIsInView:
    def box(self, centre, half=0.5):
        corners = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        return np.asarray(centre) + half * np.asarray(corners, float)

    def looking_down_minus_z(self):
        return np.identity(4), np.asarray(shadowmath.perspective_matrix(1.0, 1.0, 0.1, 100.0), dtype='d')

    def test_a_box_in_front_of_the_view_is_in_it(self):
        view, projection = self.looking_down_minus_z()
        assert webgpushadow.inside_frustum([self.box((0, 0, -5))], view, projection).tolist() == [True]

    def test_boxes_wholly_to_one_side_are_not(self):
        view, projection = self.looking_down_minus_z()
        boxes = [self.box(centre) for centre in ((50, 0, -5), (-50, 0, -5), (0, 50, -5), (0, -50, -5))]
        assert not webgpushadow.inside_frustum(boxes, view, projection).any()

    def test_a_box_behind_the_eye_is_not(self):
        view, projection = self.looking_down_minus_z()
        assert not webgpushadow.inside_frustum([self.box((0, 0, 5))], view, projection).any()

    def test_a_box_that_straddles_an_edge_is_kept(self):
        view, projection = self.looking_down_minus_z()
        assert webgpushadow.inside_frustum([self.box((5.2, 0, -10), half=1.0)], view, projection).all()

    def test_an_orthographic_view_tests_its_sides_alone(self):
        projection = np.asarray(shadowmath.ortho_matrix(-2, 2, -2, 2, 0.1, 10), dtype='d')
        boxes = [self.box((0, 0, -3)), self.box((9, 0, -3)), self.box((0, 0, 40))]
        assert webgpushadow.inside_frustum(boxes, np.identity(4), projection).tolist() == [True, False, True]

    def test_the_answer_is_for_each_box(self):
        view, projection = self.looking_down_minus_z()
        boxes = [self.box((0, 0, -5)), self.box((90, 0, -5)), self.box((0, 0, -9))]
        assert webgpushadow.inside_frustum(boxes, view, projection).tolist() == [True, False, True]


class TestInThePass:
    @pytest.fixture(autouse=True)
    def available(self):
        from OpenGLContext.testing.glcontext import api_unavailable

        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)

    def picture(self, children, frames=2, **definition):
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        with scene_context(children, size=(64, 64), api='webgpu', ibl='off', **definition) as context:
            for _ in range(frames):
                image = drawn_image(context)
            return image.astype(int), context._webgpuPass

    def test_a_shadow_darkens_the_floor_under_the_ball(self):
        shadowed, _ = self.picture(scenes.sun_shadow())
        plain, _ = self.picture(scenes.sun_shadow(shadows=False))
        assert (plain - shadowed).max() > 40, 'the floor is darker where the ball shades it'
        assert (shadowed <= plain + 1).all(), 'a shadow never lights anything'

    def test_shadows_switched_off_make_no_depth_array(self):
        _image, pass_ = self.picture(scenes.sun_shadow(), shadows=False)
        assert 'shadow_maps' not in pass_.report().stages

    def test_the_depth_array_has_a_layer_for_each_cascade(self):
        _image, pass_ = self.picture(scenes.sun_shadow(), shadowCascades=3)
        assert pass_.shadows.maps.layers == 3

    def test_the_depth_array_is_kept_from_frame_to_frame(self):
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        with scene_context(scenes.sun_shadow(), size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            first = context._webgpuPass.shadows.maps
            drawn_image(context)
            assert context._webgpuPass.shadows.maps is first

    def test_a_caster_that_moves_moves_its_shadow(self):
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        mover = basenodes.Transform(translation=(0, 0.5, 0), children=[
            scenes.lit(basenodes.Sphere(radius=1.0))])
        children = [scenes.overlooking(), basenodes.DirectionalLight(direction=(-1, -1, -0.6)),
                    scenes.floor(), mover]
        with scene_context(children, size=(64, 64), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            mover.translation = (2.0, 0.5, 0)
            after = drawn_image(context).astype(int)
        assert np.abs(before - after).max() > 40

    def test_a_point_light_shades_the_floor_under_the_ball_and_says_nothing_of_it(self, caplog):
        import logging

        shadowed, _ = self.picture(scenes.point_shadow())
        plain, _ = self.picture(scenes.point_shadow(shadows=False))
        assert (plain - shadowed).max() > 40
        assert (shadowed <= plain + 1).all()
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            self.picture(scenes.point_shadow())
        assert not [r for r in caplog.records if 'casts no shadow' in r.getMessage()]

    def test_the_cube_array_has_six_layers_for_each_point_light_and_is_kept(self):
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        with scene_context(scenes.point_and_sun_shadows(), size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            cubes = context._webgpuPass.shadows.cubes
            assert cubes.cube and cubes.layers == 6
            assert (cubes.width, cubes.height) == (1024, 1024)
            drawn_image(context)
            assert context._webgpuPass.shadows.cubes is cubes

    def test_a_frame_with_no_point_light_makes_no_cube_array(self):
        _image, pass_ = self.picture(scenes.sun_shadow())
        assert 'shadow_cubes' not in pass_.report().stages

    def test_a_caster_behind_the_light_still_shades_the_wall_it_faces(self):
        picture, _ = self.picture(scenes.point_light_in_a_room())
        plain, _ = self.picture(scenes.point_light_in_a_room(), shadows=False)
        assert (plain - picture).max() > 40

    def test_text_casts_no_shadow(self):
        children = [scenes.overlooking(), basenodes.DirectionalLight(direction=(-1, -1, -0.6)),
                    scenes.floor(), basenodes.Transform(translation=(0, 1, 0), children=[scenes.lettering(size=2.0)])]
        shadowed, _ = self.picture(children)
        plain, _ = self.picture([*children[:1], basenodes.DirectionalLight(direction=(-1, -1, -0.6), shadows=False),
                                 *children[2:]])
        assert np.abs(shadowed - plain).max() <= 1


class TestCulling:
    """A map draws the casters in its view and leaves the rest, which would fall outside it."""

    @pytest.fixture(autouse=True)
    def available(self):
        from OpenGLContext.testing.glcontext import api_unavailable

        reason = api_unavailable('webgpu')
        if reason:
            pytest.skip(reason)

    def counts(self, children, **definition):
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        with scene_context(children, size=(48, 48), api='webgpu', ibl='off', **definition) as context:
            drawn_image(context)
            scenes.shadows_every_frame(context)
            drawn_image(context)
            return list(context._webgpuPass.layer_draw_counts)

    def far_box(self, where):
        return basenodes.Transform(translation=where, children=[scenes.lit(basenodes.Box(size=(1, 1, 1)))])

    def test_a_spot_map_leaves_out_a_caster_off_to_the_side_of_its_cone(self):
        spot = basenodes.SpotLight(location=(0, 6, 0), direction=(0, -1, 0), cutOffAngle=0.3, beamWidth=0.2)
        near = self.counts([scenes.overlooking(), spot, scenes.floor(), scenes.ball()])
        far = self.counts([scenes.overlooking(), spot, scenes.floor(), scenes.ball(), self.far_box((40, 0, 0))])
        assert near == far, 'the far box is in no spot map'

    def test_a_cube_draws_a_caster_in_the_faces_that_see_it_only(self):
        light = basenodes.PointLight(location=(0, 0, 0), intensity=2.0)
        assert self.counts([light, self.far_box((4, 0, 0))]) == [1, 0, 0, 0, 0, 0], 'only the +x face sees it'
        assert self.counts([light, self.far_box((0, 0, -4))]) == [0, 0, 0, 0, 0, 1], 'only the -z face sees it'

    def test_a_caster_every_face_sees_is_drawn_in_all_six(self):
        light = basenodes.PointLight(location=(0, 0, 0), intensity=2.0)
        around = [self.far_box(spot) for spot in ((4, 0, 0), (-4, 0, 0), (0, 4, 0), (0, -4, 0), (0, 0, 4), (0, 0, -4))]
        assert self.counts([light, *around]) == [1] * 6

    def test_a_caster_the_camera_does_not_see_still_shades_what_it_does(self):
        light = basenodes.PointLight(location=(0, 3.6, 17), intensity=3.0)
        behind = basenodes.Transform(translation=(0, 2.5, 13), children=[scenes.lit(basenodes.Sphere(radius=1.2))])
        view = basenodes.Viewpoint(position=(0, 5, 10), orientation=(1, 0, 0, -0.5), fieldOfView=0.7)
        wide = basenodes.Transform(translation=(0, -1.5, 0), children=[
            scenes.lit(basenodes.Box(size=(60, 0.2, 60)), (0.7, 0.7, 0.7))])
        with_caster = self.picture([view, light, wide, behind])
        without = self.picture([view, light, wide])
        assert np.abs(with_caster - without).max() > 30, 'the sphere is behind the camera, its shadow is in front of it'

    def picture(self, children):
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        with scene_context(children, size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            return drawn_image(context).astype(int)

    def test_a_shape_made_not_to_cast_after_frames_were_drawn_leaves_the_maps(self):
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        children = scenes.sun_shadow()
        sphere = children[-1].children[0]
        with scene_context(children, size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            scenes.shadows_every_frame(context)
            drawn_image(context)
            before = sum(context._webgpuPass.layer_draw_counts)
            sphere.castShadow = False
            drawn_image(context)
            after = sum(context._webgpuPass.layer_draw_counts)
        assert before > after


class TestWhichLightsReachTheView:
    """A spot or point light whose range does not touch the view's frustum takes no shadow map."""

    @staticmethod
    def planes_of(view):
        from OpenGLContext import frustum

        projection = np.asarray(shadowmath.perspective_matrix(0.8, 1.0, 0.1, 100.0), dtype='d')
        return frustum.Frustum.fromViewingMatrix(np.dot(view, projection).astype('f'), normalize=1).planes

    def view(self):
        view = np.identity(4)
        view[3, 2] = -8.0
        return view

    def test_a_sphere_in_the_frustum_reaches_it_and_one_far_to_the_side_does_not(self):
        planes = self.planes_of(self.view())
        assert shadowmath.sphere_reaches_frustum((0, 0, 0), 0.5, planes)
        assert not shadowmath.sphere_reaches_frustum((60, 0, 0), 5.0, planes)

    def test_a_sphere_whose_radius_reaches_across_the_edge_touches_it(self):
        planes = self.planes_of(self.view())
        assert not shadowmath.sphere_reaches_frustum((40, 0, 0), 1.0, planes)
        assert shadowmath.sphere_reaches_frustum((40, 0, 0), 40.0, planes)

    def test_a_light_with_no_range_reaches_every_view(self):
        far = basenodes.PointLight(location=(500, 0, 0))
        assert webgpushadow.light_reaches_view(far, (500, 0, 0), self.planes_of(self.view()))

    def test_a_directional_light_reaches_every_view(self):
        assert webgpushadow.light_reaches_view(SUN(), (500, 0, 0), self.planes_of(self.view()))

    def test_a_light_is_kept_where_there_is_no_frustum_to_test(self):
        far = basenodes.PointLight(location=(500, 0, 0), attenuation=(1, 0, 1))
        assert webgpushadow.light_reaches_view(far, (500, 0, 0), None)

    def test_a_light_that_attenuates_to_nothing_before_the_view_is_out(self):
        far = basenodes.PointLight(location=(500, 0, 0), attenuation=(1, 0, 1))
        assert not webgpushadow.light_reaches_view(far, (500, 0, 0), self.planes_of(self.view()))

    def test_the_plan_skips_it_and_gives_its_slot_to_the_next_light(self):
        def lamp(x):
            return basenodes.PointLight(location=(x, 3, 0), attenuation=(1, 0, 1))

        view = self.view()
        planes = self.planes_of(view)
        slots = webgpushadow.MAX_SHADOW_LIGHTS
        children = floor_and_sphere(lamp(500), lamp(-500), *(lamp(0.25 * at - 1.0) for at in range(slots)))
        walked = webgpuscene.walk(children)
        lamps = [(node, path, np.dot(np.asarray(path.transformMatrix()), view)) for node, path in walked.lights]
        casters = webgpushadow.caster_records(walked.shapes, Mode())
        projection = np.asarray(shadowmath.perspective_matrix(0.8, 1.0, 0.1, 100.0), dtype='d')
        plan = webgpushadow.plan_shadows(lamps, casters, view, projection, view_planes=planes)
        assert [slot.light_index for slot in plan.slots] == list(range(2, slots + 2))
        unculled = webgpushadow.plan_shadows(lamps, casters, view, projection)
        assert [slot.light_index for slot in unculled.slots] == list(range(slots))


class TestLayerFrames:
    def test_a_shadow_pass_frame_holds_the_maps_side_where_a_points_size_is_read(self):
        block = np.frombuffer(webgpuscene.pack_layer_frame(np.eye(4), 128), np.float32)
        assert len(block) * 4 == webgpuscene.FRAME_BYTES
        extras = block[16 + 12:16 + 16]
        assert extras.tolist() == [0.0, 128.0, 128.0, 0.0]


class TestTheBoundingPointsOfCasters:
    """The points a shape's volume offers are made double precision once for as long as the volume and its points are the same."""

    @staticmethod
    def arrays(box):
        walked = webgpuscene.walk([scenes.lit(box)])
        return webgpushadow.caster_arrays(webgpushadow.caster_records(walked.shapes, Mode()))

    def test_the_arrays_are_those_of_the_points_asked_afresh_each_time(self):
        box = basenodes.Box(size=(2, 2, 2))
        shape = scenes.lit(box)
        walked = webgpuscene.walk([shape])
        for _ in range(3):
            found = webgpushadow.caster_arrays(webgpushadow.caster_records(walked.shapes, Mode()))
            fresh = shadowmath.caster_geometry_batch([(None, None, np.eye(4), shape.boundingVolume(Mode()), None, None)])[0]
            assert np.array_equal(found[0], fresh[0]) and np.array_equal(found[1], fresh[1].reshape(-1, 8, 3))

    def test_a_size_that_changes_is_the_size_of_the_points(self):
        box = basenodes.Box(size=(2, 2, 2))
        shape = scenes.lit(box)
        walked = webgpuscene.walk([shape])
        before = webgpushadow.caster_arrays(webgpushadow.caster_records(walked.shapes, Mode()))[0]
        box.size = (4, 2, 2)
        after = webgpushadow.caster_arrays(webgpushadow.caster_records(walked.shapes, Mode()))[0]
        assert np.ptp(before[:, 0]) == pytest.approx(2.0) and np.ptp(after[:, 0]) == pytest.approx(4.0)

    def test_a_geometry_that_is_replaced_has_the_points_of_the_new_one(self):
        shape = scenes.lit(basenodes.Box(size=(2, 2, 2)))
        walked = webgpuscene.walk([shape])
        webgpushadow.caster_records(walked.shapes, Mode())
        shape.geometry = basenodes.Box(size=(6, 2, 2))
        found = webgpushadow.caster_arrays(webgpushadow.caster_records(walked.shapes, Mode()))[0]
        assert np.ptp(found[:, 0]) == pytest.approx(6.0)

    def test_a_shape_that_moves_has_its_world_and_the_points_it_had(self):
        mover = basenodes.Transform(translation=(0, 0, 0), children=[scenes.lit(basenodes.Box(size=(2, 2, 2)))])
        walked = webgpuscene.walk([mover])
        before = webgpushadow.caster_arrays(webgpushadow.caster_records(walked.shapes, Mode()))[0]
        mover.translation = (5, 0, 0)
        after = webgpushadow.caster_arrays(webgpushadow.caster_records(walked.shapes, Mode()))[0]
        assert np.allclose(after[:, 0] - before[:, 0], 5.0)

    def test_the_points_are_made_again_only_where_the_volume_or_its_points_are_another_object(self, monkeypatch):
        made = []
        original = shadowmath.caster_local_points
        monkeypatch.setattr(shadowmath, 'caster_local_points', lambda volume: made.append(volume) or original(volume))
        box = basenodes.Box(size=(2, 2, 2))
        walked = webgpuscene.walk([scenes.lit(box)])
        for _ in range(4):
            webgpushadow.caster_records(walked.shapes, Mode())
        assert len(made) == 1
        box.size = (3, 2, 2)
        webgpushadow.caster_records(walked.shapes, Mode())
        assert len(made) == 2


class TestTheArraysOfTheStaticStoresEntries:
    """The arrays a lot of entries make are those the records of their volumes make, in the order of the volumes' sizes."""

    @staticmethod
    def entries(count, sizes=None):
        from types import SimpleNamespace

        rng = np.random.default_rng(7)
        found = []
        for number in range(count):
            half = float(rng.uniform(0.2, 2.0))
            points = np.array([(x, y, z, 1.0) for x in (-half, half) for y in (-half, half) for z in (-half, half)])
            if sizes is not None and sizes[number] == 4:
                points = points[:4]
            world = np.eye(4)
            world[3, :3] = rng.uniform(-9, 9, 3)
            volume = SimpleNamespace(getPoints=lambda points=points: points)
            found.append(SimpleNamespace(static=SimpleNamespace(volume=volume, caster_points=None), world=world))
        return found

    @staticmethod
    def sorted_boxes(boxes):
        return boxes[np.lexsort(boxes.reshape(len(boxes), -1).T)]

    def test_the_arrays_are_those_of_the_records_of_the_volumes(self):
        entries = self.entries(40)
        found = webgpushadow.entry_arrays(entries)
        records = [(None, None, entry.world, entry.static.volume, None, None) for entry in entries]
        expected = webgpushadow.caster_arrays(records)
        assert np.array_equal(found[0], expected[0]) and np.array_equal(found[1], expected[1])

    def test_volumes_of_different_sizes_are_grouped_as_the_batch_groups_them(self):
        entries = self.entries(20, sizes=[4 if number % 3 == 0 else 8 for number in range(20)])
        found = webgpushadow.entry_arrays(entries)
        records = [(None, None, entry.world, entry.static.volume, None, None) for entry in entries]
        expected = webgpushadow.caster_arrays(records)
        assert found[0].shape == expected[0].shape and found[1].shape == expected[1].shape
        assert np.allclose(np.sort(found[0], axis=0), np.sort(expected[0], axis=0))
        assert np.allclose(self.sorted_boxes(found[1]), self.sorted_boxes(expected[1]))

    def test_an_entry_that_moves_is_placed_where_it_is_and_with_the_points_it_had(self):
        entries = self.entries(5)
        before = webgpushadow.entry_arrays(entries)
        entries[2].world = entries[2].world.copy()
        entries[2].world[3, 0] += 3.0
        after = webgpushadow.entry_arrays(entries)
        assert np.allclose(after[0] - before[0], np.where(np.arange(len(before[0]))[:, None] // 8 == 2, [3.0, 0, 0], 0.0))

    def test_the_points_of_a_volume_are_asked_once(self):
        entries = self.entries(3)
        asked = []
        for entry in entries:
            volume = entry.static.volume
            entry.static.volume = type('Counted', (), {'getPoints': lambda self, volume=volume: asked.append(1) or volume.getPoints()})()
        for _ in range(4):
            webgpushadow.entry_arrays(entries)
        assert len(asked) == 3

    def test_entries_whose_volumes_have_no_points_have_no_arrays(self):
        from types import SimpleNamespace

        none = SimpleNamespace(static=SimpleNamespace(volume=SimpleNamespace(getPoints=lambda: None), caster_points=None), world=np.eye(4))
        assert webgpushadow.entry_arrays([none]) is None


def test_a_volume_whose_points_are_a_list_or_a_tuple_is_kept_as_its_points_are():
    from types import SimpleNamespace

    for kind in (list, tuple):
        points = kind([(0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0, 1.0)])
        volume = SimpleNamespace(getPoints=lambda points=points: points)
        owner = type('Owner', (), {})()
        held = webgpushadow.points_of(owner, volume)
        assert len(held.getPoints()) == 2
        assert webgpushadow.points_of(owner, volume) is held
