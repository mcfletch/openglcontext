"""The motion of a shape that moves on its own on a WebGPU device: the cases of ``test_motion_frame.py`` (GL).

A white ball on a transform the test moves is drawn under ``quality.temporalAA``. The motion pass (:mod:`OpenGLContext.passes.webgpumotion`) draws
only the draws that moved, and the resolve follows what it wrote.
"""
import numpy as np
import pytest

from OpenGLContext.passes.devicemotion import DeviceMotion  # noqa: E402 after the skip
from OpenGLContext.loaders import gltf
from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit._character_assets import skinned_bar_glb
from tests.unit.test_webgpu_temporal_frame import drawn
from OpenGLContext.rendersettings import merged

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
    held = webgpu_pass(context).motion.texture
    if held is None:
        return None
    return context.windowsystem.liveDevice().read_texture(held.texture).astype('d')


def test_a_shape_that_stands_still_draws_no_motion_and_one_that_moves_right_has_motion_to_the_right():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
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
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        moved = motion_image(context)[SIZE // 2, SIZE // 2, 0]
        projection = webgpu_pass(context)._projection
    # the camera is 10 m in front of the origin and the sphere's near surface 7 m behind it
    assert moved == pytest.approx(0.4 * projection[0][0] / 17.0, rel=0.1)


def test_a_moving_camera_with_a_still_shape_draws_no_motion_pass():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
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
    with_motion = picture(12, quality={'temporalAA': 'taa'})
    monkeypatch.setattr(DeviceMotion, 'encode_motion', lambda self, *arguments: None)
    camera_only = picture(12, quality={'temporalAA': 'taa'})
    assert np.abs(with_motion - plain).mean() < np.abs(camera_only - plain).mean()


def test_a_camera_and_a_shape_that_both_move_give_the_motion_of_the_two_together():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        context.getViewPlatform().setPosition((-0.3, 0.0, 10.0))
        drawn_image(context)
        both = motion_image(context)[SIZE // 2, SIZE // 2, 0]
        projection = webgpu_pass(context)._projection
    # the shape moved 0.4 m to the right and the camera 0.3 m to the left, so the point is 0.7 m to the right of where it was in the view
    assert both == pytest.approx(0.7 * projection[0][0] / 17.0, rel=0.1)


def test_a_skinned_figure_on_a_transform_that_moves_has_motion_by_its_model_view():
    model = gltf.load_gltf(skinned_bar_glb(degrees=30.0))
    mover = basenodes.Transform(translation=(0.0, 0.0, 0.0), children=[model.group])
    look = basenodes.Viewpoint(position=(0, 1, 3.5))
    with scene_context([look, mover], size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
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
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', **merged({'quality': {'temporalAA': 'taa'}}, definition)) as context:
        drawn_image(context)
        for mover in movers:
            mover.translation = (mover.translation[0] + 0.2, 0.0, 0.0)
        drawn_image(context)
        return motion_image(context)


def test_shapes_instanced_into_one_draw_have_motion_of_their_own():
    found = spheres()
    assert (found[..., 3] > 0.5).sum() > 100


def test_the_same_shapes_drawn_one_by_one_have_motion_of_their_own():
    found = spheres(instancing=False)
    assert (found[..., 3] > 0.5).sum() > 100


def test_motion_is_drawn_under_temporal_upscaling_at_the_scenes_size():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taau', 'renderScale': 0.5}) as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        moving = motion_image(context)
    assert moving.shape[:2] == (SIZE // 2, SIZE // 2)
    assert moving[SIZE // 4, SIZE // 4, 0] > 0.01


def test_the_option_stopping_gives_the_motion_texture_back():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        assert 'motion' in webgpu_pass(context).report().stages
        context.contextDefinition.quality.temporalAA = 'off'
        mover.translation = (0.8, 0.0, -8.0)
        drawn_image(context)
        assert 'motion' not in webgpu_pass(context).report().stages


def test_a_skinned_bar_has_motion_where_it_bends_and_none_where_it_is_held():
    model = gltf.load_gltf(skinned_bar_glb(degrees=90.0))
    player = model.player(0, loop=False)
    look = basenodes.Viewpoint(position=(0, 1, 3.5))
    with scene_context([look, model.group], size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        found = []
        for step in range(4):
            player.evaluate(step * 0.15)
            drawn_image(context)
            found.append(motion_image(context))
    assert found[0] is None
    for motion in found[1:]:
        assert motion is not None
        moved = np.abs(motion[..., :2]).sum(axis=2)
        assert moved.max() > 0.02
        rows = np.where(moved.max(axis=1) > 1e-4)[0]
        # the bar is drawn from row 14 to row 80; its foot, held at the root, stays where it was
        assert rows.min() < SIZE // 2
        assert (moved[72:] <= 1e-4).all()


def test_a_skinned_figure_whose_pose_changes_on_a_still_transform_is_drawn_in_the_motion_pass_for_that_frame_alone(monkeypatch):
    from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: PLC0415 kept with its use

    planned = []
    plan_motion = DeviceMotion.plan_motion

    def counting(self, plan, *arguments):
        plan_motion(self, plan, *arguments)
        planned.append(len(plan.motion_draws))

    monkeypatch.setattr(DeviceMotion, 'plan_motion', counting)
    model = gltf.load_gltf(skinned_bar_glb(degrees=90.0))
    player = model.player(0, loop=False)
    look = basenodes.Viewpoint(position=(0, 1, 3.5))
    with scene_context([look, model.group], size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        player.evaluate(0.0)
        drawn_image(context)
        player.evaluate(0.15)
        drawn_image(context)
        drawn_image(context)
    assert planned == [0, 1, 0]


ROWS = (-3.0, -2.1, -1.2, -0.3, 0.6, 1.5, 2.4, 3.3)
CROWD_RADIUS = 0.4
CROWD_STEP = 0.12


def crowd():
    """Eight identical spheres in a column, which the pass draws as one instanced group, and the transforms that move them."""
    white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1), roughness=1.0, metallic=0.0))
    movers = [basenodes.Transform(translation=(-2.0, y, 0), children=[
        basenodes.Shape(geometry=basenodes.Sphere(radius=CROWD_RADIUS), appearance=white)]) for y in ROWS]
    return [basenodes.Viewpoint(position=(0, 0, 8))] + movers, movers


def place(movers, step, only=None):
    for number, (mover, y) in enumerate(zip(movers, ROWS, strict=True)):
        if only is None or number == only:
            mover.translation = (-2.0 + CROWD_STEP * step, y, 0)


def shift_at(moved, projection, step, y):
    """The motion at the near point of the sphere in row ``y`` after ``step`` steps, and the shift one step projects to."""
    depth = 8.0 - CROWD_RADIUS
    column = int((-2.0 + step * CROWD_STEP) * projection[0][0] / depth * 0.5 * SIZE + SIZE / 2)
    row = int(SIZE / 2 - y * projection[1][1] / depth * 0.5 * SIZE)
    return moved[row, column], CROWD_STEP * projection[0][0] / depth


def test_a_group_that_stands_still_has_no_motion():
    children, movers = crowd()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        for _frame in range(3):
            drawn_image(context)
        assert webgpu_pass(context).stats.instances >= len(movers)
        assert motion_image(context) is None


def test_a_group_of_moving_spheres_has_the_projected_shift_of_each():
    children, movers = crowd()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        for step in range(3):
            place(movers, step)
            drawn_image(context)
        pass_ = webgpu_pass(context)
        assert pass_.stats.instances >= len(movers)
        moved = motion_image(context)
        projection = pass_._projection
    for y in ROWS:
        found, expected = shift_at(moved, projection, 2, y)
        assert found[0] == pytest.approx(expected, rel=0.1)
        assert abs(found[1]) < 0.003
        assert found[3] == 1.0


def test_a_group_in_which_one_instance_moved_has_motion_at_that_instance_and_none_at_the_others():
    children, movers = crowd()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        for _frame in range(2):
            drawn_image(context)
        place(movers, 1, only=3)
        drawn_image(context)
        pass_ = webgpu_pass(context)
        assert pass_.stats.instances >= len(movers)
        moved = motion_image(context)
        projection = pass_._projection
    for number, y in enumerate(ROWS):
        found, expected = shift_at(moved, projection, 1 if number == 3 else 0, y)
        assert found[0] == pytest.approx(expected if number == 3 else 0.0, rel=0.1, abs=0.003)


def test_a_grouped_moving_crowd_is_resolved_as_well_as_one_drawn_singly():
    def frame(size, **options):
        children, movers = crowd()
        return drawn(children, size, 14, lambda _platform, number: place(movers, number), **options)

    truth = frame(2 * SIZE).reshape(SIZE, 2, SIZE, 2).mean(axis=(1, 3))
    grouped = np.abs(frame(SIZE, quality={'temporalAA': 'taa'}) - truth).mean()
    single = np.abs(frame(SIZE, quality={'temporalAA': 'taa'}, instancing=False) - truth).mean()
    assert grouped < 1.5 * single


def test_the_placements_of_a_node_that_moves_have_the_motion_of_each():
    from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices  # noqa: PLC0415 kept with its use

    white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1), roughness=1.0, metallic=0.0))
    node = InstancedShape(geometry=basenodes.Sphere(radius=CROWD_RADIUS), appearance=white,
                          placements=placement_matrices(translations=[(-2.0, y, 0.0) for y in ROWS]))
    mover = basenodes.Transform(translation=(0.0, 0.0, 0.0), children=[node])
    with scene_context([basenodes.Viewpoint(position=(0, 0, 8)), mover], size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        for _frame in range(2):
            drawn_image(context)
        mover.translation = (CROWD_STEP, 0.0, 0.0)
        drawn_image(context)
        pass_ = webgpu_pass(context)
        assert pass_.stats.instances >= len(ROWS)
        moved = motion_image(context)
        projection = pass_._projection
    for y in ROWS:
        found, expected = shift_at(moved, projection, 1, y)
        assert found[0] == pytest.approx(expected, rel=0.1)


def test_a_crowd_of_skinned_figures_has_motion_at_the_figure_whose_pose_changed_and_none_at_the_others():
    from tests.unit import webgpu_scenes as scenes  # noqa: PLC0415 kept with its use

    children = scenes.skinned_bars_of_their_own(6)
    bars = [node.children[0].geometry for node in children if isinstance(node, basenodes.Transform)]
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        for _frame in range(2):
            drawn_image(context)
        assert webgpu_pass(context).stats.instances >= len(bars)
        bars[2].set_skin_matrices(np.array([np.eye(4), scenes.bend(0.9)]))
        drawn_image(context)
        moved = np.abs(motion_image(context)[..., :2]).sum(axis=2)
    # the third bar stands at x = -0.6 m, about column 40; the others are 1.2 m, about 15 columns, apart
    assert moved.max() > 0.05
    assert moved[:, :24].max() < 1e-4
    assert moved[:, 48:].max() < 1e-4


def test_a_skinned_shape_of_placements_has_the_motion_of_its_pose():
    from tests.unit import webgpu_scenes as scenes  # noqa: PLC0415 kept with its use

    children = scenes.a_skinned_bar_at_three_placements()
    node = children[-1]
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        for _frame in range(2):
            drawn_image(context)
        node.geometry.set_skin_matrices(np.array([np.eye(4), scenes.bend(0.5)]))
        drawn_image(context)
        moved = np.abs(motion_image(context)[..., :2]).sum(axis=2)
    assert (moved > 0.01).sum() > 50


def test_a_group_whose_figures_keep_their_poses_and_places_draws_no_motion():
    from tests.unit import webgpu_scenes as scenes  # noqa: PLC0415 kept with its use

    with scene_context(scenes.skinned_bars_of_their_own(6), size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}) as context:
        for _frame in range(3):
            drawn_image(context)
        assert motion_image(context) is None


def test_a_crowd_a_compute_pass_poses_has_the_motion_of_the_same_crowd_the_processor_poses():
    from tests.unit.test_webgpu_crowd_rows import a_crowd  # noqa: PLC0415 kept with its use

    found = []
    for compute in (True, False):
        crowd, roots = a_crowd(8, compute)
        with scene_context(roots, size=(SIZE, SIZE), api='webgpu', ibl='off', quality={'temporalAA': 'taa'}) as context:
            context.platform.setPosition((0, 2, 14))
            for _frame in range(5):
                crowd.update(1 / 60.0, mode=context)
                drawn_image(context)
            assert webgpu_pass(context).stats.instances >= 8
            found.append(motion_image(context))
    gpu, processor = found
    assert (gpu[..., 3] > 0.5).sum() > 50
    assert np.abs(gpu[..., :2]).max() > 0.01
    assert np.abs(gpu - processor).max() < 2e-3


WIRES = ('wireframe', 'point')


@pytest.mark.parametrize('shading', WIRES)
def test_a_shape_drawn_as_lines_or_points_that_moves_has_the_projected_shift_at_each_of_its_pixels(shading):
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}, shading=shading) as context:
        drawn_image(context)
        drawn_image(context)
        assert motion_image(context) is None
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        moving = motion_image(context)
        projection = webgpu_pass(context)._projection
    covered = moving[..., 3] > 0.5
    assert covered.sum() >= 8
    # the camera is 10 m in front of the origin and the sphere's surface 17 to 19 m from it
    shift = 0.4 * projection[0][0]
    assert moving[covered][:, 0].min() > shift / 19.0 * 0.8
    assert moving[covered][:, 0].max() < shift / 17.0 * 1.2
    assert np.abs(moving[covered][:, 1]).max() < 0.005
    assert np.abs(moving[~covered]).max() == 0.0


@pytest.mark.parametrize('shading', WIRES)
def test_a_wire_draw_that_stands_still_draws_no_motion(shading):
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}, shading=shading) as context:
        for _frame in range(3):
            drawn_image(context)
        assert motion_image(context) is None


@pytest.mark.parametrize('shading', WIRES)
def test_a_skinned_bar_drawn_as_lines_or_points_has_motion_where_it_bends_and_none_where_it_is_held(shading):
    model = gltf.load_gltf(skinned_bar_glb(degrees=90.0))
    player = model.player(0, loop=False)
    look = basenodes.Viewpoint(position=(0, 1, 3.5))
    with scene_context([look, model.group], size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}, shading=shading) as context:
        found = []
        for step in range(4):
            player.evaluate(step * 0.15)
            drawn_image(context)
            found.append(motion_image(context))
    assert found[0] is None
    for motion in found[1:]:
        assert motion is not None
        assert (motion[..., 3] > 0.5).sum() >= 8
        moved = np.abs(motion[..., :2]).sum(axis=2)
        assert moved.max() > 0.02
        rows = np.where(moved.max(axis=1) > 1e-4)[0]
        assert rows.min() < SIZE // 2
        assert (moved[72:] <= 1e-4).all()


@pytest.mark.parametrize('shading', WIRES)
def test_a_skinned_figure_drawn_as_lines_or_points_on_a_transform_that_moves_has_motion_by_its_model_view(shading):
    model = gltf.load_gltf(skinned_bar_glb(degrees=30.0))
    mover = basenodes.Transform(translation=(0.0, 0.0, 0.0), children=[model.group])
    look = basenodes.Viewpoint(position=(0, 1, 3.5))
    with scene_context([look, mover], size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}, shading=shading) as context:
        drawn_image(context)
        mover.translation = (0.2, 0.0, 0.0)
        drawn_image(context)
        moving = motion_image(context)
    covered = moving[..., 3] > 0.5
    assert covered.sum() >= 8
    assert moving[covered][:, 0].min() > 0.005


def test_a_wire_draw_whose_pose_changes_on_a_still_transform_is_drawn_in_the_motion_pass_for_that_frame_alone(monkeypatch):
    from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: PLC0415 kept with its use

    planned = []
    plan_motion = DeviceMotion.plan_motion

    def counting(self, plan, *arguments):
        plan_motion(self, plan, *arguments)
        planned.append([each.wire for each in plan.motion_draws])

    monkeypatch.setattr(DeviceMotion, 'plan_motion', counting)
    model = gltf.load_gltf(skinned_bar_glb(degrees=90.0))
    player = model.player(0, loop=False)
    look = basenodes.Viewpoint(position=(0, 1, 3.5))
    with scene_context([look, model.group], size=(SIZE, SIZE), api='webgpu', quality={'temporalAA': 'taa'}, shading='wireframe') as context:
        player.evaluate(0.0)
        drawn_image(context)
        player.evaluate(0.15)
        drawn_image(context)
        drawn_image(context)
    assert planned == [[], ['line'], []]


def test_a_moving_wireframe_is_resolved_closer_to_the_frame_it_is_when_the_resolve_follows_its_motion(monkeypatch):
    from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: PLC0415 kept with its use
    plain = picture(12, shading='wireframe')
    with_motion = picture(12, quality={'temporalAA': 'taa'}, shading='wireframe')
    monkeypatch.setattr(DeviceMotion, 'encode_motion', lambda self, *arguments: None)
    camera_only = picture(12, quality={'temporalAA': 'taa'}, shading='wireframe')
    assert np.abs(with_motion - plain).mean() < np.abs(camera_only - plain).mean()
