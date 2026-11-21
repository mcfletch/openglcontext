"""GeneratedCubeMapTexture and RenderedTexture on WebGPU: when they are drawn, from where, and what they leave out."""

import numpy as np
import pytest

from OpenGLContext.passes import webgpugenerated
from OpenGLContext.testing.glcontext import api_unavailable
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
            held = pass_._generated[node]
            node.size = 32
            for _ in range(3):
                drawn_image(context)
            assert pass_._generated[node] is not held and pass_._generated[node].size == 32


class TestAsTheEnvironment:
    def test_the_probe_is_the_cube_as_it_was_last_drawn_and_is_built_again_when_it_is_drawn_again(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        scene = scenes.generated_environment()
        with scene_context(scene, size=SIZE, api='webgpu', ibl='full') as context:
            drawn_image(context)
            pass_ = webgpu_pass(context)
            assert pass_._source is None or pass_._source.kind == 'studio', 'before the cube is first drawn the studio lights the scene'
            for _ in range(3):
                drawn_image(context)
            first = pass_._probe
            assert first is not None and first.source.kind == 'generated'
            for _ in range(2):
                drawn_image(context)
            assert pass_._probe is not first and pass_._probe.source.kind == 'generated', 'a cube drawn again is convolved again'

    def test_a_light_turned_and_scaled_lights_differently_from_one_that_is_not(self):
        plain, turned = (frames_of(scene) for scene in (scenes.generated_environment(), scenes.generated_environment_turned_and_scaled()))
        assert np.abs(plain - turned).max() > 20


def frames_of(scene):
    with scene_context(scene, size=SIZE, api='webgpu', ibl='full') as context:
        for _ in range(5):
            image = drawn_image(context)
    return image.astype(int)
