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

    def test_the_cascades_never_pass_the_maximum(self):
        plan, _ = planned(floor_and_sphere(SUN()), cascades=9)
        assert len(plan.layers) == webgpushadow.MAX_CASCADES

    def test_a_light_that_says_it_casts_no_shadow_has_no_map(self):
        plan, _ = planned(floor_and_sphere(SUN(shadows=False)))
        assert plan.slots == [] and plan.layers == []

    def test_a_point_light_is_not_mapped_and_is_said_to_be_skipped(self):
        plan, _ = planned(floor_and_sphere(basenodes.PointLight(location=(0, 4, 0), shadows=True)))
        assert plan.slots == []
        assert plan.skipped == ['a point light']

    def test_a_spot_wider_than_one_perspective_map_is_skipped(self):
        wide = basenodes.SpotLight(location=(0, 5, 0), direction=(0, -1, 0), cutOffAngle=1.5)
        plan, _ = planned(floor_and_sphere(wide))
        assert plan.slots == []
        assert plan.skipped == ['a spot light wider than one perspective map']

    def test_the_lights_keep_their_own_index_among_the_scenes_lights(self):
        plan, _ = planned(floor_and_sphere(
            basenodes.PointLight(location=(1, 1, 1)), SUN(), SPOT()))
        assert [(s.light_index, s.kind) for s in plan.slots] == [
            (1, webgpushadow.KIND_DIRECTIONAL), (2, webgpushadow.KIND_SPOT)]

    def test_no_more_lights_cast_than_there_are_slots(self):
        lights = [SPOT() for _ in range(6)]
        plan, _ = planned(floor_and_sphere(*lights))
        assert len(plan.slots) == webgpushadow.MAX_SHADOW_LIGHTS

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
        plan, view = planned(floor_and_sphere(basenodes.PointLight(location=(1, 1, 1)), SUN(), SPOT()),
                             cascades=2)
        rows = np.frombuffer(webgpushadow.pack_shadows(plan, view), np.float32, 32, offset=16).reshape(8, 4)
        assert rows[0].tolist() == [1.0, webgpushadow.KIND_DIRECTIONAL, 1.0, 2.0]
        assert rows[1].tolist() == [2.0, webgpushadow.KIND_SPOT, 1.0, 1.0]

    def test_a_layers_matrix_takes_an_eye_position_to_the_lights_clip_space(self):
        plan, view = planned(floor_and_sphere(SPOT()))
        block = webgpushadow.pack_shadows(plan, view)
        offset = 16 + 16 * 4 * 3
        wgsl = np.frombuffer(block, np.float32, 16, offset=offset).reshape(4, 4).T   # WGSL reads memory by columns
        layer = plan.layers[0]
        world = np.array([0.5, 0.0, 0.25, 1.0])
        eye = world @ view
        expected = world @ layer.view.astype('d') @ layer.projection.astype('d')
        assert (wgsl.astype('d') @ eye == pytest.approx(expected, rel=1e-4, abs=1e-5))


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
        assert pass_._maps is None

    def test_the_depth_array_has_a_layer_for_each_cascade(self):
        _image, pass_ = self.picture(scenes.sun_shadow(), shadowCascades=3)
        assert pass_._maps.layers == 3

    def test_the_depth_array_is_kept_from_frame_to_frame(self):
        from OpenGLContext.testing.scenes import drawn_image, scene_context

        with scene_context(scenes.sun_shadow(), size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            first = context._webgpuPass._maps
            drawn_image(context)
            assert context._webgpuPass._maps is first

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

    def test_a_point_light_is_said_to_cast_no_shadow_once(self, caplog):
        import logging

        from OpenGLContext.testing.scenes import drawn_image, scene_context

        children = [scenes.overlooking(), basenodes.PointLight(location=(0, 4, 2)),
                    scenes.floor(), scenes.ball()]
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            with scene_context(children, size=(48, 48), api='webgpu', ibl='off') as context:
                drawn_image(context)
                drawn_image(context)
        said = [r for r in caplog.records if 'casts no shadow on WebGPU' in r.getMessage()]
        assert len(said) == 1
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]

    def test_text_casts_no_shadow(self):
        children = [scenes.overlooking(), basenodes.DirectionalLight(direction=(-1, -1, -0.6)),
                    scenes.floor(), basenodes.Transform(translation=(0, 1, 0), children=[scenes.lettering(size=2.0)])]
        shadowed, _ = self.picture(children)
        plain, _ = self.picture([*children[:1], basenodes.DirectionalLight(direction=(-1, -1, -0.6), shadows=False),
                                 *children[2:]])
        assert np.abs(shadowed - plain).max() <= 1
