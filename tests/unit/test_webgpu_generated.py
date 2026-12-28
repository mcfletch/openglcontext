"""GeneratedCubeMapTexture and RenderedTexture on WebGPU: when they are drawn, from where, and what they leave out."""

import contextlib

import numpy as np
import pytest

from OpenGLContext.passes.devicetextures import DeviceTextures  # noqa: E402 after the skip
from OpenGLContext.passes import devicedraw, webgpugenerated, webgpupass, webgpuscene
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

SIZE = (48, 48)


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def centre(image):
    height, width = image.shape[:2]
    return tuple(int(v) for v in image[height // 2, width // 2])


def frames(scene, count=4, edit=None, then=4):
    """The centre pixel after ``count`` frames and, where ``edit`` changes the scene, after ``then`` more."""
    with scene_context(scene, size=SIZE, api='webgpu', ibl='off') as context:
        for _ in range(count):
            image = drawn_image(context)
        first = centre(image)
        if edit is None:
            return first
        edit(scene)
        for _ in range(then):
            image = drawn_image(context)
        return first, centre(image)


def close(found, expected, tolerance=6):
    return all(abs(a - b) <= tolerance for a, b in zip(found, expected))


class TestTheDrawings:
    def test_a_cube_is_six_faces_from_where_the_shape_stands(self):
        from vrml.x3d import nodes as x3d

        class Platform:
            frustum = (45.0, 1.0, 0.1, 100.0)

        class Path(list):
            def transformMatrix(self):
                matrix = np.identity(4)
                matrix[3, :3] = (1.0, 2.0, 3.0)
                return matrix

        found = webgpugenerated.capture_cameras(x3d.GeneratedCubeMapTexture(size=16), [Path([x3d.Shape()])], Platform())
        assert [each.face for each in found] == list(range(6))
        assert all(each.size == (16, 16) for each in found)
        for each in found:
            view = each.camera.view
            eye = -view[3, :3] @ np.linalg.inv(view[:3, :3])
            assert np.allclose(eye, (1.0, 2.0, 3.0))

    def test_the_depth_range_is_the_cameras_held_to_a_near_of_five_hundredths(self):
        class Platform:
            frustum = (45.0, 1.0, 0.01, 10.0)

        assert webgpugenerated.depth_range(Platform()) == (0.05, 10.0)
        assert webgpugenerated.depth_range(object()) == (0.1, 1000.0)

    def test_a_fixed_camera_answers_its_matrices(self):
        camera = webgpugenerated.FixedCamera(np.identity(4) * 2, np.identity(4) * 3)
        assert camera.modelMatrix()[0, 0] == 2.0 and camera.viewMatrix(5.0)[0, 0] == 3.0


class TestWhenTheyAreDrawn:
    def test_a_texture_asked_for_the_first_time_shows_a_frame_after_the_shape_does(self):
        scene = scenes.a_generated_cube_reflects_the_scene()
        with scene_context(scene, size=SIZE, api='webgpu', ibl='off') as context:
            first = centre(drawn_image(context))
            for _ in range(3):
                later = centre(drawn_image(context))
        assert first == (255, 255, 255) or first == (0, 0, 0)
        assert close(later, (0, 255, 0)), later

    def test_a_cube_at_none_keeps_its_first_drawing(self):
        def recolour(scene):
            scene.getDEF('Wall').emissiveColor = (1, 0, 0)

        before, after = frames(scenes.a_generated_cube_that_stays_at_none(), edit=recolour)
        assert close(before, (0, 255, 0)) and close(after, (0, 255, 0)), (before, after)

    def test_a_cube_set_to_next_frame_only_is_drawn_once_more_and_then_left(self):
        def recolour(scene):
            scene.getDEF('Wall').emissiveColor = (1, 0, 0)
            scene.getDEF('Cube').update = 'NEXT_FRAME_ONLY'

        before, after = frames(scenes.a_generated_cube_that_stays_at_none(), edit=recolour)
        assert close(before, (0, 255, 0)) and close(after, (255, 0, 0)), (before, after)

    def test_a_cube_at_always_follows_the_scene(self):
        def recolour(scene):
            scene.getDEF('Wall').emissiveColor = (0, 0, 1)

        before, after = frames(scenes.a_generated_cube_reflects_the_scene(), edit=recolour)
        assert close(before, (0, 255, 0)) and close(after, (0, 0, 255)), (before, after)

    def test_a_picture_shows_the_view_from_its_viewpoint_and_leaves_its_own_sheet_out(self):
        assert close(frames(scenes.a_rendered_texture_from_a_viewpoint()), (0, 0, 255))
        # From the camera's place the sheet itself is left out of the picture, so the green wall shows and no white.
        picture = frames(scenes.a_rendered_texture_of_the_camera_view())
        assert picture[1] > picture[0] and picture != (255, 255, 255)

    def test_a_pictures_own_scene_and_background_stand_in_for_the_worlds(self):
        assert close(frames(scenes.a_rendered_texture_of_its_own_scene()), (255, 255, 0))
        assert close(frames(scenes.a_rendered_texture_with_its_own_background()), (0, 0, 255))

    def test_a_target_is_made_again_when_the_size_changes(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        scene = scenes.a_generated_cube_reflects_the_scene()
        with scene_context(scene, size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(3):
                drawn_image(context)
            pass_ = webgpu_pass(context)
            node = scene.getDEF('Cube')
            held = pass_.textures.generated[node]
            node.size = 32
            for _ in range(3):
                drawn_image(context)
            assert pass_.textures.generated[node] is not held and pass_.textures.generated[node].size == 32


class TestAsTheEnvironment:
    def test_the_probe_is_the_cube_as_it_was_last_drawn_and_is_built_again_when_it_is_drawn_again(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        scene = scenes.generated_environment()
        with scene_context(scene, size=SIZE, api='webgpu', ibl='full') as context:
            drawn_image(context)
            pass_ = webgpu_pass(context)
            assert pass_.environment._source is None or pass_.environment._source.kind == 'studio', 'before the cube is first drawn the studio lights the scene'
            for _ in range(3):
                drawn_image(context)
            first = pass_.environment.probe
            assert first is not None and first.source.kind == 'generated'
            for _ in range(2):
                drawn_image(context)
            assert pass_.environment.probe is not first and pass_.environment.probe.source.kind == 'generated', 'a cube drawn again is convolved again'

    def test_a_light_turned_and_scaled_lights_differently_from_one_that_is_not(self):
        plain, turned = (frames_of(scene) for scene in (scenes.generated_environment(), scenes.generated_environment_turned_and_scaled()))
        assert np.abs(plain - turned).max() > 20


def frames_of(scene, ibl='full'):
    with scene_context(scene, size=SIZE, api='webgpu', ibl=ibl) as context:
        for _ in range(5):
            image = drawn_image(context)
    return image.astype(int)


@contextlib.contextmanager
def drawn(scene, node_name, count=5, ibl='off', **definition):
    """The context, its pass and the target the texture of ``scene`` named ``node_name`` was drawn into, after ``count`` frames."""
    from OpenGLContext.passes.renderpass import webgpu_pass

    with scene_context(scene, size=SIZE, api='webgpu', ibl=ibl, **definition) as context:
        for _ in range(count):
            drawn_image(context)
        pass_ = webgpu_pass(context)
        yield context, pass_, pass_.textures.generated[scene.getDEF(node_name)]


class TestAColourBackground:
    """A SimpleBackground is the colour the frame is cleared to; it has no draws of its own."""

    def test_a_generated_cube_holds_it_where_nothing_else_is_drawn(self):
        scene = scenes.a_generated_cube_reflects_the_scene()
        # In place of the document's black sky.
        scene.children = [each for each in scene.children if type(each).__name__ != 'Background'] + [
            basenodes.SimpleBackground(color=(0.8, 0.1, 0.1))]
        with drawn(scene, 'Cube') as (context, _pass, held):
            faces = [context.windowsystem.device.read_texture(held.color, layer=face) for face in range(6)]
        corners = [tuple(int(v) for v in face[0, 0, :3]) for face in faces]
        assert any(close(corner, (204, 26, 26)) for corner in corners), corners
        assert (0, 0, 0) not in corners, corners


class TestTheMipsOfACube:
    def test_a_cube_has_a_chain_to_one_texel_and_each_level_is_the_average_of_the_one_above(self):
        with drawn(scenes.a_generated_cube_reflects_the_scene(), 'Cube') as (context, _pass, held):
            device = context.windowsystem.device
            assert held.color.mip_levels == 7, 'a face of 64 texels has levels of 64, 32, 16, 8, 4, 2 and 1'
            for face in range(6):
                above = device.read_texture(held.color, layer=face, level=0).astype(float)
                for level in range(1, held.color.mip_levels):
                    texels = device.read_texture(held.color, layer=face, level=level).astype(float)
                    side = texels.shape[0]
                    average = above.reshape(side, 2, side, 2, -1).mean(axis=(1, 3))
                    assert np.abs(texels - average).max() <= 1.0, 'face %d level %d' % (face, level)
                    above = texels

    def test_the_last_level_is_the_colour_of_a_face_that_has_one(self):
        with drawn(scenes.a_generated_cube_reflects_the_scene(), 'Cube') as (context, _pass, held):
            top = context.windowsystem.device.read_texture(held.color, layer=4, level=held.color.mip_levels - 1)
        assert top.shape[:2] == (1, 1) and top[0, 0, 1] > 200 and top[0, 0, 0] < 40, 'the green wall the +z face looks at'

    def test_a_cube_drawn_again_makes_its_levels_again(self):
        def recolour(scene):
            scene.getDEF('Wall').emissiveColor = (0, 0, 1)

        scene = scenes.a_generated_cube_reflects_the_scene()
        with drawn(scene, 'Cube') as (context, _pass, held):
            recolour(scene)
            for _ in range(3):
                drawn_image(context)
            top = context.windowsystem.device.read_texture(held.color, layer=4, level=held.color.mip_levels - 1)
        assert top[0, 0, 2] > 200 and top[0, 0, 1] < 40

    def test_a_sphere_read_from_far_away_averages_the_stripes_of_a_cube(self):
        """Read at its first level the cube's 24 stripes of red and blue would alias over the few pixels of the sphere: from the lower levels they are purple."""
        picture = frames_of(scenes.a_generated_cube_read_from_far_away(), ibl='off')
        sphere = picture[22:27, 23:25].reshape(-1, 3)
        assert sphere.sum(axis=1).min() > 40, 'the sphere is lit all over'
        assert np.abs(sphere[:, 0] - sphere[:, 2]).mean() < 80, 'red and blue averaged: with stripes alone the two channels differ by 200 on average'


class TestTheDepthOfAPicture:
    def test_a_depth_map_is_the_depth_buffer_as_a_grey_picture_without_mip_levels(self):
        scene = scenes.a_rendered_texture_of_its_depth()
        with drawn(scene, 'Depth') as (context, _pass, held):
            depth = np.asarray(context.windowsystem.device.read_texture(held.grey(), layer=0, level=0), dtype=float)
        assert held.depth_map and held.grey().mip_levels == 1
        assert np.allclose(depth[..., 0], depth[..., 1]) and np.allclose(depth[..., 3], 1.0), 'grey with an opaque alpha'
        grey = depth[..., 0]
        assert 0.0 < grey.min() < 0.7 < grey.max() < 1.0, (grey.min(), grey.max())
        assert len(np.unique(grey.round(2))) >= 3, 'the bar, the ball and the wall are three distances apart'

    def test_a_sheet_wears_the_depth_where_the_field_is_true_and_the_colour_where_it_is_false(self):
        scene = scenes.a_rendered_texture_of_its_depth()
        before, after = frames(scene, edit=lambda each: setattr(each.getDEF('Depth'), 'depthMap', False), then=5)
        assert before != after

    @staticmethod
    def still_depth_scene(depth_map):
        """The depth picture of a scene, drawn once (``update`` of ``NONE``), with ``depthMap`` as given."""
        body = scenes.depth_world() + scenes.depth_sheet().replace(b"update='ALWAYS'", b"update='NONE'").replace(
            b"depthMap='true'", b"depthMap='%s'" % (b'true' if depth_map else b'false'))
        return scenes.generated_document(body)

    def test_a_depth_map_set_after_a_picture_was_drawn_for_the_last_time_is_the_depth_it_drew(self):
        """The grey picture is made from the picture's depth buffer when the field is set, with no drawing of the scene."""
        scene = self.still_depth_scene(False)
        with scene_context(scene, size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(6):
                colour = drawn_image(context).astype(int)
            scene.getDEF('Depth').depthMap = True
            for _ in range(4):
                late = drawn_image(context).astype(int)
        with scene_context(self.still_depth_scene(True), size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(10):
                early = drawn_image(context).astype(int)
        assert np.abs(colour - late).max() > 40, 'the sheet changed to the grey picture'
        assert np.abs(late - early).max() <= 2, 'and it is the one a picture with the field set from the start has'

    def test_a_picture_of_its_depth_is_clamped_at_its_edges(self):
        sampler = DeviceTextures.depth_sampler(webgpuscene.sampler_state(None))
        assert (sampler.wrap_s, sampler.wrap_t, sampler.mips) == ('clamp', 'clamp', False)


class TestWhatIsDrawnInOne:
    def test_a_captures_steps_have_no_copy_of_the_opaque_picture_for_glass(self):
        steps = [devicedraw.Step('colour', ['a']), devicedraw.Step('backdrop', []), devicedraw.Step('colour', ['b']),
                 devicedraw.Step('weighted', ['c'])]
        kept = webgpupass.WebGPUPass.capture_steps(steps)
        assert [(step.kind, step.draws) for step in kept] == [('colour', ['a', 'b']), ('weighted', ['c'])]

    def test_a_texture_is_drawn_through_the_weighted_targets_where_the_definition_has_them_on(self):
        scene = scenes.weighted_veils_in_a_rendered_texture()
        from OpenGLContext.passes.renderpass import webgpu_pass

        for on, expected in ((True, 'weighted'), (False, None)):
            with scene_context(scene, size=SIZE, api='webgpu', ibl='off', orderIndependentTransparency=on) as context:
                drawn_image(context)
                drawn_image(context)
                plans = webgpu_pass(context).prepare(context).generated_plans
            kinds = [step.kind for plan in plans for step in plan.steps]
            assert ('weighted' in kinds) == (expected is not None), kinds
            assert 'backdrop' not in kinds

    @pytest.mark.parametrize('mode', ['full', 'blend', 'off'])
    def test_a_glass_ball_in_a_picture_is_an_opaque_surface_in_every_transmission_mode(self, mode):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.lit_shapes_in_a_rendered_texture(), size=SIZE, api='webgpu', ibl='off', transmission=mode) as context:
            drawn_image(context)
            drawn_image(context)
            planned = webgpu_pass(context).prepare(context)
            captured = [draw for plan in planned.generated_plans for draw in plan.draws]
            seen = [draw for draw in planned.draws if draw.glass]
        assert captured and not any(draw.glass for draw in captured)
        assert all(np.frombuffer(draw.mapping[144:148], dtype=np.float32)[0] == 0.0 for draw in captured if draw.mapping), 'no transmission factor'
        assert bool(seen) == (mode != 'off'), 'the frame itself has the glass'

    def test_lit_shapes_in_a_picture_are_headlit_only_where_the_scene_has_a_headlight(self):
        dark = frames_of(scenes.lit_shapes_in_a_rendered_texture(), ibl='off')
        lit = frames_of(scenes.lit_shapes_in_a_rendered_texture_with_a_headlight(), ibl='off')
        assert np.abs(dark - lit).max() > 60


class TestBillboardsInADrawingInALayerSet:
    """A Billboard in a generated texture's drawing faces the camera of the frame that draws it, as it does on GL.

    The picture is the one drawn in the frame the camera moves: a Billboard still turned toward the camera of the frame before
    is skewed in it.
    """

    NAMES = ('a billboard in a picture in a layer set', 'billboards in a generated cube in a layer set')

    @staticmethod
    def moved(api, name):
        """``(the last settled picture, the picture of the frame that moves the camera)`` of the scene on ``api``."""
        scene = scenes.SCENES[name]()
        with scene_context(scene, size=scenes.SIZE, api=api, ibl='off') as context:
            for _ in range(4):
                settled = drawn_image(context)
            context.platform.setPosition(scenes.EYE_MOVED[0])
            context.platform.setOrientation(scenes.EYE_MOVED[1])
            return settled.astype(int), drawn_image(context).astype(int)

    @pytest.mark.parametrize('name', NAMES)
    def test_the_frame_that_moves_the_camera_draws_the_billboards_turned_toward_it(self, name):
        from tests.unit.test_webgpu_parity import assert_the_pictures_match

        reason = api_unavailable('gl')
        if reason:
            pytest.skip(reason)
        _, desktop = self.moved('gl', name)
        before, webgpu = self.moved('webgpu', name)
        assert np.abs(webgpu - before).max() > 40, 'moving the camera changes the picture'
        assert_the_pictures_match(name, desktop, webgpu)

    @pytest.mark.parametrize('name', NAMES)
    def test_desktop_gl_draws_the_moved_frame_as_the_frame_after_it(self, name):
        """GL turns the Billboards for the frame's camera before the generated textures are drawn, so it has no frame of lag to match."""
        reason = api_unavailable('gl')
        if reason:
            pytest.skip(reason)
        scene = scenes.SCENES[name]()
        with scene_context(scene, size=scenes.SIZE, api='gl', ibl='off') as context:
            for _ in range(4):
                drawn_image(context)
            context.platform.setPosition(scenes.EYE_MOVED[0])
            context.platform.setOrientation(scenes.EYE_MOVED[1])
            moving = drawn_image(context).astype(int)
            for _ in range(3):
                settled = drawn_image(context).astype(int)
        assert np.abs(moving - settled).max() <= 2
