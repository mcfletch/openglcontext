"""The motion the lit pass writes to the G-buffer, and a resolve that follows it (GL)."""
import numpy as np
import pytest
from OpenGL import GL

from OpenGLContext.loaders import gltf
from OpenGLContext.passes import gbuffer, renderpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_gbuffer import _read
from tests.unit._character_assets import skinned_bar_glb
from OpenGLContext.rendersettings import merged

SIZE = 96


def ball():
    """A bright white sphere on a transform the test moves, in front of a dark scene."""
    white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.6,
                                                           emissiveColor=(1.0, 1.0, 1.0)))
    shape = basenodes.Shape(geometry=basenodes.Sphere(radius=1.0), appearance=white)
    mover = basenodes.Transform(translation=(0.0, 0.0, -8.0), children=[shape])
    return mover, [mover]


def motion_image(texture):
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture.id)
    raw = GL.glGetTexImage(GL.GL_TEXTURE_2D, 0, GL.GL_RG, GL.GL_FLOAT)
    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
    return np.frombuffer(raw, dtype='f4').reshape(SIZE, SIZE, 2).astype('d')[::-1]


def test_a_shape_that_stands_still_has_no_motion_and_one_that_moves_right_has_motion_to_the_right():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        drawn_image(context)
        buffers = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        still = motion_image(buffers.motion)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        moving = motion_image(buffers.motion)
    covered = np.abs(still).sum(axis=2) >= 0
    assert np.abs(still[SIZE // 2 - 4:SIZE // 2 + 4, SIZE // 2 - 4:SIZE // 2 + 4]).max() < 1e-3
    centre = moving[SIZE // 2, SIZE // 2]
    assert centre[0] > 0.01
    assert abs(centre[1]) < 0.003
    # the background no PBR draw covered has no motion of its own
    assert covered.any()
    assert np.abs(moving[2, 2]).max() == 0.0


def test_the_motion_is_the_projected_shift_of_the_shape():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        drawn_image(context)
        mover.translation = (0.4, 0.0, -8.0)
        drawn_image(context)
        pass_ = renderpass.current_pass()
        moved = motion_image(pass_._bloom_pass.gbuffer_textures.motion)[SIZE // 2, SIZE // 2, 0]  # noqa: SLF001 the pass's own target
        # the camera is 10 m in front of the origin and the sphere's near surface 7 m behind it
        scale = pass_.projection[0][0] / 17.0
    assert moved == pytest.approx(0.4 * scale, rel=0.1)


def picture(frames, **definition):
    """The image after the ball has moved half a metre a frame for ``frames`` frames."""
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), **definition) as context:
        for number in range(frames):
            mover.translation = (-3.0 + number * 0.5, 0.0, -8.0)
            image = drawn_image(context).astype('d').mean(axis=2)
    return image


def test_a_moving_shape_is_resolved_closer_to_the_frame_it_is_when_the_resolve_follows_its_motion(monkeypatch):
    from OpenGLContext.passes.temporaldriver import TemporalDriver  # noqa: PLC0415 kept with its use
    plain = picture(12)
    with_motion = picture(12, occlusion={'method': 'screen'}, quality={'temporalAA': 'taa'})
    real = TemporalDriver.resolve
    monkeypatch.setattr(TemporalDriver, 'resolve',
                        lambda self, scene, depth, motion=None, surface=None: real(self, scene, depth))
    camera_only = picture(12, occlusion={'method': 'screen'}, quality={'temporalAA': 'taa'})
    assert np.abs(with_motion - plain).mean() < np.abs(camera_only - plain).mean()


def test_a_skinned_bar_has_motion_where_it_bends_and_none_where_it_is_held():
    model = gltf.load_gltf(skinned_bar_glb(degrees=90.0))
    player = model.player(0, loop=False)
    look = basenodes.Viewpoint(position=(0, 1, 3.5))
    with scene_context([look, model.group], size=(SIZE, SIZE), occlusion={'method': 'screen'}) as context:
        found = []
        for step in range(4):
            player.evaluate(step * 0.15)
            drawn_image(context)
            found.append(motion_image(renderpass.current_pass()._bloom_pass.gbuffer_textures.motion))  # noqa: SLF001 the pass's own target
    first, later = found[0], found[1:]
    assert np.abs(first).max() == 0.0
    for motion in later:
        moved = np.abs(motion).sum(axis=2)
        assert moved.max() > 0.02
        rows = np.where(moved.max(axis=1) > 1e-4)[0]
        # the bar is drawn from row 14 to row 80; its foot, held at the root, stays where it was
        assert rows.min() < SIZE // 2
        assert (moved[72:] <= 1e-4).all()


def test_a_resolved_frame_writes_the_motion_of_a_shape_without_occlusion_or_reflections():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), quality={'temporalAA': 'taa'}) as context:
        for step in range(5):
            mover.translation = (0.1 * step, 0.0, -8.0)
            drawn_image(context)
        pass_ = renderpass.current_pass()
        buffers = pass_._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        assert buffers is not None
        assert motion_image(buffers.motion)[SIZE // 2, SIZE // 2, 0] > 0.01


def test_a_resolved_frame_of_a_world_where_nothing_moves_leaves_the_g_buffer_unwritten():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), quality={'temporalAA': 'taa'}) as context:
        for _ in range(4):
            drawn_image(context)
        buffers = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        assert buffers is not None
        _roughness, _metallic, classes = gbuffer.decode_surface(_read(buffers.surface, 4, SIZE, SIZE))
        assert (classes == 0).all()


def test_the_g_buffer_is_written_the_frame_after_a_shape_moves_on_its_own():
    mover, children = ball()
    with scene_context(children, size=(SIZE, SIZE), quality={'temporalAA': 'taa'}) as context:
        for step in range(6):
            mover.translation = (0.1 * step, 0.0, -8.0)
            drawn_image(context)
        buffers = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        _roughness, _metallic, classes = gbuffer.decode_surface(_read(buffers.surface, 4, SIZE, SIZE))
        assert (classes == 1).sum() > 50


def test_a_moving_sphere_is_resolved_closer_to_its_reference_with_its_own_motion():
    from tests.unit.test_taau_quality import drawn  # noqa: PLC0415 kept with its use

    def spheres():
        white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1),
                                                               roughness=1.0, metallic=0.0))
        shape = basenodes.Shape(geometry=basenodes.Sphere(radius=0.8), appearance=white)
        mover = basenodes.Transform(translation=(-2.0, 0, 0), children=[shape])
        return [basenodes.Viewpoint(position=(0, 0, 8)), mover], mover

    def frame(size, **options):
        children, mover = spheres()

        def move(_platform, number):
            mover.translation = (-2.0 + 0.12 * number, 0, 0)
        return drawn(children, size, 14, move, **options)

    truth = frame(2 * SIZE).reshape(SIZE, 2, SIZE, 2).mean(axis=(1, 3))
    resolved = frame(SIZE, quality={'temporalAA': 'taa'})
    native = frame(SIZE)
    assert np.abs(resolved - truth).mean() < 2.5 * np.abs(native - truth).mean()


ROWS = (-3.0, -2.1, -1.2, -0.3, 0.6, 1.5, 2.4, 3.3)
CROWD_RADIUS = 0.4
CROWD_STEP = 0.12


def crowd():
    """Eight identical spheres in a column, which the pass draws as one instanced group, and the transforms that move them."""
    white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1),
                                                           roughness=1.0, metallic=0.0))
    movers = [basenodes.Transform(translation=(-2.0, y, 0), children=[
        basenodes.Shape(geometry=basenodes.Sphere(radius=CROWD_RADIUS), appearance=white)]) for y in ROWS]
    return [basenodes.Viewpoint(position=(0, 0, 8))] + movers, movers


def place(movers, step):
    for mover, y in zip(movers, ROWS, strict=True):
        mover.translation = (-2.0 + CROWD_STEP * step, y, 0)


def test_a_group_that_stands_still_has_no_motion():
    children, movers = crowd()
    with scene_context(children, size=(SIZE, SIZE), quality={'temporalAA': 'taa'}) as context:
        for _frame in range(3):
            drawn_image(context)
        pass_ = renderpass.current_pass()
        still = motion_image(pass_._bloom_pass.gbuffer_textures.motion)  # noqa: SLF001 the pass's own target
        assert pass_.stats.instances >= len(movers)
    assert np.abs(still).max() == 0.0


def _previous_asked_in_a_frame(monkeypatch, crowds):
    """How many times a frame of ``crowds`` instanced groups asks the motion history where its shapes were"""
    from OpenGLContext.passes.motionhistory import MotionHistory  # noqa: PLC0415 kept with its use
    asked = []
    real = MotionHistory.previous
    monkeypatch.setattr(MotionHistory, 'previous', lambda self, keys, matrices: asked.append(len(keys)) or real(self, keys, matrices))
    children = [basenodes.Viewpoint(position=(0, 0, 8))]
    for column in range(crowds):
        # Each column is spheres of a size of its own, so each is a group of its own.
        white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1)))
        children += [basenodes.Transform(translation=(-2.0 + 0.7 * column, y, 0), children=[
            basenodes.Shape(geometry=basenodes.Sphere(radius=0.2 + 0.03 * column), appearance=white)]) for y in ROWS]
    with scene_context(children, size=(SIZE, SIZE), quality={'temporalAA': 'taa'}) as context:
        for _frame in range(3):
            drawn_image(context)
        asked.clear()
        drawn_image(context)
        assert renderpass.current_pass().stats.instanceGroups >= crowds
    return list(asked)


def test_the_groups_of_a_frame_ask_the_motion_history_for_their_shapes_together(monkeypatch):
    few, many = _previous_asked_in_a_frame(monkeypatch, 2), _previous_asked_in_a_frame(monkeypatch, 5)
    assert len(many) == len(few)
    assert sum(many) > sum(few)


def test_a_group_of_moving_spheres_has_the_projected_shift_of_each():
    children, movers = crowd()
    with scene_context(children, size=(SIZE, SIZE), quality={'temporalAA': 'taa'}) as context:
        for step in range(3):
            place(movers, step)
            drawn_image(context)
        pass_ = renderpass.current_pass()
        assert pass_.stats.instances >= len(movers)
        moved = motion_image(pass_._bloom_pass.gbuffer_textures.motion)  # noqa: SLF001 the pass's own target
        projection = pass_.projection
    depth = 8.0 - CROWD_RADIUS
    column = int((-2.0 + 2 * CROWD_STEP) * projection[0][0] / depth * 0.5 * SIZE + SIZE / 2)
    expected = CROWD_STEP * projection[0][0] / depth
    for y in ROWS:
        row = int(SIZE / 2 - y * projection[1][1] / depth * 0.5 * SIZE)
        assert moved[row, column, 0] == pytest.approx(expected, rel=0.1)
        assert abs(moved[row, column, 1]) < 0.003


def test_a_grouped_moving_crowd_is_resolved_as_well_as_one_drawn_singly():
    from tests.unit.test_taau_quality import drawn  # noqa: PLC0415 kept with its use

    def frame(size, **options):
        children, movers = crowd()
        return drawn(children, size, 14, lambda _platform, number: place(movers, number), **options)

    truth = frame(2 * SIZE).reshape(SIZE, 2, SIZE, 2).mean(axis=(1, 3))
    grouped = np.abs(frame(SIZE, quality={'temporalAA': 'taa'}) - truth).mean()
    single = np.abs(frame(SIZE, quality={'temporalAA': 'taa'}, instancing=False) - truth).mean()
    assert grouped < 1.5 * single


def differing(first, second):
    """The share of the pixels whose motion differs; the few on a silhouette that the two paths cover differently count."""
    return float((np.abs(first - second).max(axis=2) > 1e-3).mean())


def grouped_and_single_motion(children_of, camera_step):
    """The motion image of the last of five frames drawn with the camera sliding, grouped and then drawn singly.

    Occlusion is on, which has the frame write the motion of every shape whether or not one moved on its own.
    """
    found = []
    for options in ({}, {'instancing': False}):
        children = children_of()
        with scene_context(children, size=(SIZE, SIZE), **merged({'occlusion': {'method': 'screen'}, 'quality': {'temporalAA': 'taa'}}, options)) as context:
            platform = context.getViewPlatform()
            for step in range(5):
                platform.position = (camera_step * step, 0.0, 8.0)
                drawn_image(context)
            pass_ = renderpass.current_pass()
            found.append((pass_.stats.instances, motion_image(pass_._bloom_pass.gbuffer_textures.motion)))  # noqa: SLF001 the pass's own target
    return found


def test_a_group_seen_from_a_moving_camera_has_the_motion_the_shapes_drawn_singly_have():
    (grouped_count, grouped), (single_count, single) = grouped_and_single_motion(lambda: crowd()[0], 0.1)
    assert grouped_count >= len(ROWS) and single_count == 0
    assert np.abs(single).max() > 0.01
    assert differing(grouped, single) < 0.002


def test_the_placements_of_one_node_have_the_motion_of_the_same_shapes_drawn_singly():
    from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices  # noqa: PLC0415 kept with its use

    def placed():
        white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1),
                                                               roughness=1.0, metallic=0.0))
        node = InstancedShape(geometry=basenodes.Sphere(radius=CROWD_RADIUS), appearance=white,
                              placements=placement_matrices(translations=[(-2.0, y, 0.0) for y in ROWS]))
        return [basenodes.Viewpoint(position=(0, 0, 8)), node]

    (set_count, one_node), _ = grouped_and_single_motion(placed, 0.1)
    _, (single_count, singly) = grouped_and_single_motion(lambda: crowd()[0], 0.1)
    assert set_count >= len(ROWS) and single_count == 0
    assert np.abs(one_node).max() > 0.01
    assert differing(one_node, singly) < 0.002


def slid_set():
    """An ``InstancedShape`` of spheres, with no placements yet, and the camera in front of it."""
    from OpenGLContext.scenegraph.instancedshape import InstancedShape  # noqa: PLC0415 kept with its use
    white = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1),
                                                           roughness=1.0, metallic=0.0))
    node = InstancedShape(geometry=basenodes.Sphere(radius=CROWD_RADIUS), appearance=white)
    return [basenodes.Viewpoint(position=(0, 0, 8)), node], node


def slide_set(node, step, rows=ROWS, leaps=()):
    """Put the placements of ``node`` where ``place`` puts the transforms at ``step``; ``leaps`` are rows sent out of view."""
    from OpenGLContext.scenegraph.instancedshape import placement_matrices  # noqa: PLC0415 kept with its use
    node.placements = placement_matrices(translations=[
        (-40.0 if row in leaps else -2.0 + CROWD_STEP * step, y, 0.0) for row, y in enumerate(rows)])


def motion_after(children, move, steps, **options):
    """The motion image of the last of ``steps`` frames, after ``move(step)`` has set each one, and the instances drawn."""
    with scene_context(children, size=(SIZE, SIZE), **merged({'occlusion': {'method': 'screen'}, 'quality': {'temporalAA': 'taa'}}, options)) as context:
        for step in range(steps):
            move(step)
            drawn_image(context)
        pass_ = renderpass.current_pass()
        return pass_.stats.instances, motion_image(pass_._bloom_pass.gbuffer_textures.motion)  # noqa: SLF001 the pass's own target


def singly_moving(steps, leaps=()):
    """The transforms of eight spheres to draw singly, and the function that moves them as ``slide_set`` moves its placements."""
    children, movers = crowd()

    def move(step):
        for row, (mover, y) in enumerate(zip(movers, ROWS, strict=True)):
            far = row in leaps and step == steps - 1
            mover.translation = (-40.0 if far else -2.0 + CROWD_STEP * step, y, 0)
    return children, move


def test_a_placement_that_slides_in_its_node_has_the_motion_of_the_same_shape_drawn_singly_and_moving():
    children, node = slid_set()
    count, one_node = motion_after(children, lambda step: slide_set(node, step), 5)
    singles, move = singly_moving(5)
    _, singly = motion_after(singles, move, 5, instancing=False)
    assert count >= len(ROWS)
    assert np.abs(one_node).max() > 0.01
    assert differing(one_node, singly) < 0.002


def test_placements_kept_by_the_view_have_the_motion_of_the_shapes_drawn_singly_when_the_kept_ones_change():
    children, node = slid_set()
    last = 4
    count, one_node = motion_after(children, lambda step: slide_set(node, step, leaps=(0,) if step == last else ()), last + 1)
    singles, move = singly_moving(last + 1, leaps=(0,))
    _, singly = motion_after(singles, move, last + 1, instancing=False)
    assert count >= len(ROWS) - 1
    assert np.abs(one_node).max() > 0.01
    assert differing(one_node, singly) < 0.002


def test_a_node_whose_placements_stand_still_has_no_motion():
    children, node = slid_set()
    slide_set(node, 0)
    count, still = motion_after(children, lambda step: None, 4)
    assert count >= len(ROWS)
    assert np.abs(still).max() == 0.0


def test_a_node_whose_placement_count_changes_starts_its_motion_again_from_where_it_is():
    children, node = slid_set()
    counts = (8, 8, 8, 6, 6)
    found = []

    def move(step):
        slide_set(node, step, rows=ROWS[:counts[step]])
    with scene_context(children, size=(SIZE, SIZE), occlusion={'method': 'screen'}, quality={'temporalAA': 'taa'}) as context:
        for step in range(len(counts)):
            move(step)
            drawn_image(context)
            found.append(motion_image(renderpass.current_pass()._bloom_pass.gbuffer_textures.motion))  # noqa: SLF001 the pass's own target
    assert np.abs(found[3]).max() == 0.0
    assert np.abs(found[4]).max() > 0.01
    assert np.isfinite(found[4]).all()


def test_an_octahedral_impostor_moves_with_its_origin():
    import numpy as _np  # noqa: PLC0415 kept with its use
    from PIL import Image  # noqa: PLC0415 kept with its use

    from OpenGLContext.scenegraph.imagedata import ImageDataTexture  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh  # noqa: PLC0415 kept with its use

    atlas = Image.fromarray(_np.full((64, 64, 4), 255, dtype='uint8'), 'RGBA')
    material = PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1), roughness=1.0, metallic=0.0,
                                octahedralViews=4, octahedralHemi=True, emissiveTexture=ImageDataTexture(image=atlas))
    mesh = PBRMesh(positions=_np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], 'f'),
                   normals=_np.tile(_np.array([0, 0, 1], 'f'), (4, 1)),
                   texcoords=_np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f'),
                   indices=_np.array([0, 1, 2, 0, 2, 3], 'uint32'), solid=False)
    mover = basenodes.Transform(translation=(0.0, 0.0, -8.0), children=[
        basenodes.Shape(geometry=mesh, appearance=basenodes.Appearance(material=material))])
    with scene_context([mover], size=(SIZE, SIZE), occlusion={'method': 'screen'}, quality={'temporalAA': 'taa'}) as context:
        for step in range(4):
            mover.translation = (0.1 * step, 0.0, -8.0)
            drawn_image(context)
        buffers = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        assert motion_image(buffers.motion)[SIZE // 2, SIZE // 2, 0] > 0.003
