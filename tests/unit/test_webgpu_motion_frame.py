"""The motion of a shape that moves on its own on a WebGPU device: the cases of ``test_motion_frame.py`` (GL).

A white ball on a transform the test moves is drawn under ``temporalAA``. The motion pass (:mod:`OpenGLContext.passes.webgpumotion`) draws
only the draws that moved, and the resolve follows what it wrote.
"""
import numpy as np
import pytest

from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 96


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def ball():
    """A bright white sphere on a transform the test moves, in front of a dark scene."""
    white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.6, emissiveColor=(1.0, 1.0, 1.0)))
    shape = basenodes.Shape(geometry=basenodes.Sphere(radius=1.0), appearance=white)
    mover = basenodes.Transform(translation=(0.0, 0.0, -8.0), children=[shape])
    return mover, [mover]


def motion_image(context):
    """The motion texture of the last frame, top row first, or None where the frame drew no motion pass."""
    held = webgpu_pass(context)._motion
    if held is None:
        return None
    return context.windowsystem.liveDevice().read_texture(held.texture).astype('d')


def test_a_shape_that_stands_still_draws_no_motion_and_one_that_moves_right_has_motion_to_the_right():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', temporalAA='taa') as context:
        drawn_image(context)
        drawn_image(context)
        assert motion_image(context) is None
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        moving = motion_image(context)
    centre = moving[SIZE // 2, SIZE // 2]
    assert centre[0] > 0.01
    assert abs(centre[1]) < 0.003
    assert centre[3] == 1.0
    assert np.abs(moving[2, 2]).max() == 0.0


def test_the_motion_is_the_projected_shift_of_the_shape():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', temporalAA='taa') as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        moved = motion_image(context)[SIZE // 2, SIZE // 2, 0]
        projection = webgpu_pass(context)._projection
    # the camera is 10 m in front of the origin and the sphere's near surface 7 m behind it
    assert moved == pytest.approx(0.4 * projection[0][0] / 17.0, rel=0.1)


def test_a_moving_camera_with_a_still_shape_draws_no_motion_pass():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', temporalAA='taa') as context:
        drawn_image(context)
        context.getViewPlatform().setPosition((0.5, 0.0, 10.0))
        drawn_image(context)
        assert motion_image(context) is None


def picture(frames, **definition):
    """The image after the ball has moved half a metre a frame for ``frames`` frames."""
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', **definition) as context:
        for number in range(frames):
            mover.translation = (-3.0 + number * 0.5, 0.0, -8.0)
            image = drawn_image(context).astype('d').mean(axis=2)
    return image


def test_a_moving_shape_is_resolved_closer_to_the_frame_it_is_when_the_resolve_follows_its_motion(monkeypatch):
    from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: PLC0415 kept with its use
    plain = picture(12)
    with_motion = picture(12, temporalAA='taa')
    monkeypatch.setattr(WebGPUPass, 'encode_motion', lambda self, *arguments: None)
    camera_only = picture(12, temporalAA='taa')
    assert np.abs(with_motion - plain).mean() < np.abs(camera_only - plain).mean()


def test_a_camera_and_a_shape_that_both_move_give_the_motion_of_the_two_together():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', temporalAA='taa') as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        context.getViewPlatform().setPosition((-0.3, 0.0, 10.0))
        drawn_image(context)
        both = motion_image(context)[SIZE // 2, SIZE // 2, 0]
        projection = webgpu_pass(context)._projection
    # the shape moved 0.4 m to the right and the camera 0.3 m to the left, so the point is 0.7 m to the right of where it was in the view
    assert both == pytest.approx(0.7 * projection[0][0] / 17.0, rel=0.1)


def test_a_skinned_figure_on_a_transform_that_moves_has_motion_by_its_model_view():
    from OpenGLContext.loaders import gltf  # noqa: PLC0415 kept with its use
    from tests.unit._character_assets import skinned_bar_glb  # noqa: PLC0415 kept with its use
    model = gltf.load_gltf(skinned_bar_glb(degrees=30.0))
    mover = basenodes.Transform(translation=(0.0, 0.0, 0.0), children=[model.group])
    look = basenodes.Viewpoint(position=(0, 1, 3.5))
    with scene_context([look, mover], size=(SIZE, SIZE), api='webgpu', temporalAA='taa') as context:
        drawn_image(context)
        mover.translation = (0.2, 0.0, 0.0)
        drawn_image(context)
        moving = motion_image(context)
    covered = moving[..., 3] > 0.5
    assert covered.sum() > 100
    assert moving[covered][:, 0].min() > 0.005


def spheres(**definition):
    """Twelve alike spheres moved 0.2 m after a frame, and the motion texture of the second frame."""
    from tests.unit import webgpu_layer_scenes as layer_scenes  # noqa: PLC0415 kept with its use
    movers = []
    children = [layer_scenes.seen_from(position=(0, 3.0, 14.0)), layer_scenes.sun()]
    for number in range(12):
        shape = basenodes.Shape(geometry=basenodes.Sphere(radius=0.5),
                                appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.7, 0.7))))
        mover = basenodes.Transform(translation=(number - 6.0, 0.0, 0.0), children=[shape])
        movers.append(mover)
        children.append(mover)
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', temporalAA='taa', **definition) as context:
        drawn_image(context)
        for mover in movers:
            mover.translation = (mover.translation[0] + 0.2, 0.0, 0.0)
        drawn_image(context)
        return motion_image(context)


def test_shapes_instanced_into_one_draw_are_moved_by_the_camera_alone():
    assert spheres() is None


def test_the_same_shapes_drawn_one_by_one_have_motion_of_their_own():
    found = spheres(instancing=False)
    assert (found[..., 3] > 0.5).sum() > 100


def test_motion_is_drawn_under_temporal_upscaling_at_the_scenes_size():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', temporalAA='taau', renderScale=0.5) as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        moving = motion_image(context)
    assert moving.shape[:2] == (SIZE // 2, SIZE // 2)
    assert moving[SIZE // 4, SIZE // 4, 0] > 0.01


def test_the_option_stopping_gives_the_motion_texture_back():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', temporalAA='taa') as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        assert webgpu_pass(context)._motion is not None
        context.contextDefinition.temporalAA = 'off'
        mover.translation = (0.8, 0.0, -8.0)
        drawn_image(context)
        assert webgpu_pass(context)._motion is None
