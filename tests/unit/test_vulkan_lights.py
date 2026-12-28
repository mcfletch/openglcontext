"""A frame of an ``api='vulkan'`` context with more lights than a frame block holds, and the emissive shapes that become lights.

The lights are records of a storage buffer; a view with more than ``webgpulights.TILED_FROM`` of them reads the list of its pixel's tile.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.devicestored import DeviceStored  # noqa: E402 after the skip
from OpenGLContext.passes import webgpudebug, webgpulights, webgpurayshadows  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import Box, PointLight, Shape, Sphere, Transform, Viewpoint  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_light_scenes as scenes  # noqa: E402 after the skip

SIZE = (96, 96)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def drawn(children, frames=3, size=SIZE, **definition):
    """The frame after ``frames`` frames, as integers."""
    with scene_context(children, size=size, api='vulkan', software=True, ibl='off', **definition) as context:
        for _ in range(frames):
            picture = drawn_image(context)
        assert not context.windowsystem.device.messages
    return picture.astype(int)


def mean_of(children, frames, size=SIZE, **definition):
    """The mean of ``frames`` frames, which averages the noise of sampled shadows."""
    pictures = []
    with scene_context(children, size=size, api='vulkan', software=True, ibl='off', **definition) as context:
        for number in range(frames + 2):
            picture = drawn_image(context).astype(float)
            if number >= 2:
                pictures.append(picture)
        assert not context.windowsystem.device.messages
    return np.mean(pictures, axis=0)


def overhead(children):
    """``children`` seen from 9 metres straight above the origin in place of their own viewpoint."""
    return [Viewpoint(position=(0.0, 9.0, 0.01), orientation=(1.0, 0.0, 0.0, -1.5707)), *children[1:]]


def reaching_under(children, frames=4):
    """The mean share of the sampled lights' light that reaches the middle sixth of the view (``sampled-shadows.filtered``), over ``frames`` frames."""
    shares = []
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}, lights={'emissive': True}) as context:
        for number in range(frames + 2):
            drawn_image(context)
            if number >= 2:
                share = webgpudebug.read(context, 'sampled-shadows.filtered')[..., 0]
                height, width = share.shape
                shares.append(share[height * 5 // 12:height * 7 // 12, width * 5 // 12:width * 7 // 12].mean())
        assert not context.windowsystem.device.messages
    return float(np.mean(shares))


def planned_lights(children, **definition):
    """The first view's lights as the pass planned them."""
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        drawn_image(context)
        return webgpu_pass(context).prepare(context).view_lights


class TestManyLights:
    def test_a_frame_of_eight_lights_has_no_tile_lists(self):
        view = planned_lights(scenes.lit_floor(scenes.lamps(8)))
        assert view.count == 8 and not view.tiled

    def test_a_frame_of_more_lights_has_every_light_and_tile_lists(self):
        view = planned_lights(scenes.lit_floor(scenes.lamps(40)))
        assert view.count == 40 and view.tiled

    def test_a_hundred_and_fifty_lights_are_all_in_the_buffer(self):
        assert planned_lights(scenes.lit_floor(scenes.lamps(150))).count == 150

    @pytest.mark.parametrize('count', [3, 8])
    def test_the_tiles_leave_a_frame_of_eight_or_fewer_lights_as_the_loop_draws_it(self, monkeypatch, count):
        children = scenes.lit_floor(scenes.lamps(count))
        loop = drawn(children)
        monkeypatch.setattr(webgpulights, 'TILED_FROM', 0)
        tiled = drawn(scenes.lit_floor(scenes.lamps(count)))
        assert np.abs(loop - tiled).max() == 0

    def test_tiles_leave_the_picture_of_lights_with_a_radius_as_the_loop_draws_it(self, monkeypatch):
        tiled = drawn(scenes.lit_floor(scenes.lamps(60)), size=(160, 120))
        monkeypatch.setattr(webgpulights, 'TILED_FROM', 10 ** 9)
        loop = drawn(scenes.lit_floor(scenes.lamps(60)), size=(160, 120))
        assert np.abs(tiled - loop).max() == 0

    def test_tiles_drop_only_what_the_cutoff_leaves_of_lights_that_attenuation_alone_ends(self, monkeypatch):
        """A light reaches where it leaves 1/512 of its brightness: under half a level of an 8-bit channel."""
        children = scenes.lit_floor(scenes.lamps(100, radius=100.0, intensity=1.5))
        tiled = drawn(children, size=(160, 120))
        monkeypatch.setattr(webgpulights, 'TILED_FROM', 10 ** 9)
        loop = drawn(scenes.lit_floor(scenes.lamps(100, radius=100.0, intensity=1.5)), size=(160, 120))
        difference = np.abs(tiled - loop)
        assert difference.max() <= 3, difference.max()
        assert difference.mean() < 0.25

    def test_a_light_past_the_eighth_lights_the_scene(self):
        """The sixteenth light, alone over the corner of the floor where no other light reaches, brightens it."""
        others = scenes.lamps(15, side=4.0, radius=1.5)
        corner = PointLight(location=(-4.5, 1.2, -4.5), color=(1.0, 1.0, 1.0), intensity=3.0, attenuation=(0.0, 0.0, 1.0), radius=3.0)
        without = drawn(scenes.lit_floor(others))
        with_it = drawn(scenes.lit_floor([*others, corner]))
        quarter = (slice(0, SIZE[1] // 3), slice(0, SIZE[0] // 3))
        assert with_it[quarter].mean() > without[quarter].mean() + 20

    def test_the_headlight_of_a_frame_with_eight_lights_is_there(self):
        children = scenes.lit_floor(scenes.lamps(8, radius=1.0))
        children[1].headlight = True
        view = planned_lights(children)
        assert view.count == 9

    def test_a_light_scope_reaches_the_lights_it_names_beyond_the_eighth(self):
        scoped = PointLight(location=(0.0, 1.0, 0.0), intensity=8.0, attenuation=(0.0, 0.0, 1.0), radius=6.0, **{'global': False})
        shut = Transform(children=[scoped])
        picture = drawn(scenes.lit_floor([*scenes.lamps(11, side=1.0, radius=0.1), shut]))
        plain = drawn(scenes.lit_floor([*scenes.lamps(11, side=1.0, radius=0.1), scoped]))
        assert np.abs(picture - plain).max() > 20


class TestTracedReflections:
    def test_a_hit_is_lit_by_the_lights_past_the_eighth(self):
        """The mirror reflects a wall that no screen shows, which only the lights after the eighth reach."""
        lit = mean_of(scenes.mirror_hall(4), 6, reflections={'method': 'rays'})
        dark = mean_of(scenes.mirror_hall(0), 6, reflections={'method': 'rays'})
        middle = (slice(SIZE[1] // 3, 2 * SIZE[1] // 3), slice(SIZE[0] // 3, 2 * SIZE[0] // 3))
        assert lit[middle].mean() > dark[middle].mean() + 10

    def test_the_lights_of_a_hit_that_has_eight_or_fewer_are_all_summed(self):
        view = planned_lights(scenes.mirror_hall(0), reflections={'method': 'rays'})
        assert view.count == 8


class TestSampledShadows:
    def occluded(self, count=12):
        """Twelve lights of three metres' reach over boxes that shadow them."""
        return scenes.lit_floor(scenes.lamps(count, side=10.0, radius=3.0, intensity=1.2))

    def test_the_lights_past_the_rays_of_their_own_are_sampled_and_the_picture_converges_to_theirs(self, monkeypatch):
        """With a ray for each light and with one for none, filtered, the mean of the frames agrees but for the softness of the filter."""
        size = (192, 144)
        own = mean_of(self.occluded(), 12, size=size, shadowing={'method': 'rays'})
        monkeypatch.setattr(webgpurayshadows, 'OWN_RAYS', 0)
        sampled = mean_of(self.occluded(), 12, size=size, shadowing={'method': 'rays'})
        assert np.abs(own - sampled).mean() < 3.5, np.abs(own - sampled).mean()

    def test_a_frame_of_sampled_shadows_differs_from_the_next_by_the_choice_made_again(self, monkeypatch):
        monkeypatch.setattr(webgpurayshadows, 'OWN_RAYS', 0)
        with scene_context(self.occluded(), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}) as context:
            for _ in range(2):
                drawn_image(context)
            first = drawn_image(context).astype(int)
            second = drawn_image(context).astype(int)
        assert 0 < np.abs(first - second).mean() < 6

    def test_a_light_that_casts_no_shadow_is_not_sampled(self, monkeypatch):
        monkeypatch.setattr(webgpurayshadows, 'OWN_RAYS', 0)
        children = scenes.lit_floor(scenes.lamps(10, radius=3.0, intensity=1.2))
        for each in children:
            if hasattr(each, 'shadows'):
                each.shadows = False
        first = drawn(children, shadowing={'method': 'rays'})
        second = drawn(children, shadowing={'method': 'rays'})
        assert np.abs(first - second).max() == 0


class TestEmissiveLights:
    def floor_below(self, picture):
        """The brightness of the strip of floor under the neon, in the middle of the picture."""
        height = picture.shape[0]
        return picture[int(height * 0.42):int(height * 0.58), int(picture.shape[1] * 0.35):int(picture.shape[1] * 0.65)].mean()

    def test_a_glowing_shape_lights_its_surroundings_with_the_option_on(self):
        picture = drawn(scenes.neon_street(), size=(128, 96))
        lit = drawn(scenes.neon_street(), size=(128, 96), lights={'emissive': True})
        assert self.floor_below(lit) > 3.0 * self.floor_below(picture) + 3.0

    def test_the_option_off_draws_what_a_scene_with_no_emissive_light_draws(self):
        glowing = drawn(scenes.neon_street(), size=(128, 96))
        dark = scenes.neon_street()
        dark[3].children[0].appearance = scenes.stone((0.05, 0.05, 0.05))
        plain = drawn(dark, size=(128, 96))
        below = (slice(60, 96), slice(0, 128))
        assert np.abs(glowing[below] - plain[below]).max() == 0

    def test_a_shape_below_the_threshold_lights_nothing(self):
        dim = drawn(scenes.neon_street(), size=(128, 96), lights={'emissive': True, 'emissiveThreshold': 20.0})
        off = drawn(scenes.neon_street(), size=(128, 96))
        assert np.abs(dim - off).max() == 0

    def test_the_light_is_the_colour_of_the_emissive_factor(self):
        lit = drawn(scenes.neon_street(), size=(128, 96), lights={'emissive': True})
        below = lit[int(96 * 0.45):int(96 * 0.58), 40:90].reshape(-1, 3).mean(axis=0)
        assert below[0] > 2.0 * below[2] and below[0] > 2.0 * below[1]

    @pytest.mark.parametrize('stored', [True, False], ids=['static store', 'drawn by the pass'])
    def test_the_light_comes_from_the_shape_whether_or_not_the_store_holds_it(self, monkeypatch, stored):
        if not stored:
            monkeypatch.setattr(DeviceStored, 'stores', lambda *given: False)
        view = planned_lights(scenes.neon_street(), lights={'emissive': True}, shadows=False)
        assert view.count == webgpu_emitters_parts()

    def test_a_strip_gets_a_light_for_each_part_of_its_length(self):
        view = planned_lights(scenes.neon_street(), lights={'emissive': True})
        positions = view.rows[:, webgpulights.POSITION]
        assert len(np.unique(positions[:, 0].round(3))) == view.count

    def test_a_box_between_the_neon_and_the_floor_shadows_it_where_shadows_are_traced(self):
        shadowed = mean_of(scenes.neon_street(), 16, size=(128, 96), shadowing={'method': 'rays'}, lights={'emissive': True})
        open_ = mean_of(scenes.neon_street(), 16, size=(128, 96), lights={'emissive': True}, shadows=False)
        behind_box = (slice(int(96 * 0.62), int(96 * 0.72)), slice(int(128 * 0.22), int(128 * 0.34)))
        assert shadowed[behind_box].mean() < 0.8 * open_[behind_box].mean()

    def test_the_light_follows_the_shape_that_moves(self):
        children = scenes.neon_street()
        strip = children[3]
        with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', lights={'emissive': True}) as context:
            drawn_image(context)
            before = webgpu_pass(context).prepare(context).view_lights.rows[:, webgpulights.POSITION].copy()
            strip.translation = (0.0, 1.6, -3.0)
            drawn_image(context)
            after = webgpu_pass(context).prepare(context).view_lights.rows[:, webgpulights.POSITION]
        assert np.allclose(np.linalg.norm(after - before, axis=1), 2.0, atol=1e-4)

    def test_identical_shapes_drawn_as_instances_each_light(self):
        """Five boxes of one material and size are drawn as one instanced draw, and each is a light."""
        look = scenes.neon_appearance((0.1, 1.0, 0.2), 6.0)
        boxes = [Transform(translation=(x, 1.0, 1.0), children=[Shape(geometry=Box(size=(0.5, 0.5, 0.5)), appearance=look)])
                 for x in (-3.0, -1.5, 0.0, 1.5, 3.0)]
        base = planned_lights(scenes.neon_street(), lights={'emissive': True}, shadows=False).count
        assert planned_lights([*scenes.neon_street(), *boxes], lights={'emissive': True}, shadows=False).count == base + 5

    def test_distant_lamps_that_are_close_together_are_one_light_where_the_definition_asks(self):
        look = scenes.neon_appearance((0.1, 1.0, 0.2), 6.0)
        far = [Transform(translation=(x, 1.0, -38.0), children=[Shape(geometry=Box(size=(0.3, 0.3, 0.3)), appearance=look)]) for x in (0.5, 1.5)]
        children = [*scenes.neon_street(), *far]
        every = planned_lights(children, lights={'emissive': True}).count
        assert planned_lights(children, lights={'emissive': True, 'mergeDistance': 20.0}).count == every - 1

    def test_a_one_sided_panel_is_a_light_that_faces_the_way_its_front_does(self):
        view = planned_lights(scenes.glowing_panel(), lights={'emissive': True})
        assert view.count == 1
        assert view.rows[0, webgpulights.FLAGS] == webgpulights.FACES + webgpulights.GLOWS
        assert view.rows[0, webgpulights.INTENSITY] == pytest.approx(4.0, rel=1e-4)

    def test_a_panel_lights_the_floor_it_faces_and_not_the_floor_behind_it(self):
        under = (slice(int(96 * 0.55), int(96 * 0.8)), slice(int(128 * 0.35), int(128 * 0.65)))
        down = drawn(scenes.glowing_panel(facing_down=True), size=(128, 96), lights={'emissive': True})
        up = drawn(scenes.glowing_panel(facing_down=False), size=(128, 96), lights={'emissive': True})
        assert down[under].mean() > 20.0
        assert up[under].mean() < 0.1 * down[under].mean()

    def test_a_panel_does_not_shadow_its_own_light(self):
        """The panel's light is at the middle of the panel, so every ray toward it ends on the panel."""
        assert reaching_under(overhead(scenes.glowing_panel())) > 0.95

    def test_a_box_near_a_panel_shadows_its_light(self):
        """A plate 0.9 under the panel, nearer its light than 1.75 times the light's source radius of a metre, shadows the floor under it."""
        plate = Transform(translation=(0.0, 0.6, 0.0), children=[
            Shape(geometry=Box(size=(3.0, 0.1, 3.0)), appearance=scenes.stone(), shadowOnly=True)])
        assert reaching_under([*overhead(scenes.glowing_panel()), plate]) < 0.3

    def test_a_glowing_sphere_is_one_light(self):
        children = scenes.neon_street()
        children.append(Transform(translation=(3.0, 1.0, 0.0), children=[
            Shape(geometry=Sphere(radius=0.3), appearance=scenes.neon_appearance((0.1, 1.0, 0.2), 6.0))]))
        with_sphere = planned_lights(children, lights={'emissive': True}, shadows=False).count
        assert with_sphere == planned_lights(scenes.neon_street(), lights={'emissive': True}, shadows=False).count + 1


def webgpu_emitters_parts():
    """How many lights the neon street's 5 by 0.08 by 0.08 strip is made into."""
    from OpenGLContext.passes import webgpuemitters
    return webgpuemitters.emitters_of(np.eye(4)[None], np.zeros((1, 3)), np.array([[2.5, 0.04, 0.04]]), np.array([[6.0, 0.9, 0.6]])).__len__()
