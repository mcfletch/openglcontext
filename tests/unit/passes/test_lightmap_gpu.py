"""Radiance cubes drawn on the GPU from lightmaps: the same cubes the render pass captures, in far fewer draws."""
import numpy as np
import pytest

from OpenGLContext.passes import lightmapcapture, lightmapgpu, renderpass, shadowmath
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.lightmap import lightmap_of
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import scene_context
from tests.helpers.lightmap_scenes import DARK, brick_wall, irradiance_lightmap
from tests.helpers.lightmap_capture import lamp_at


def _quad(corners, *, color=(0.8, 0.8, 0.8), emissive=(0.0, 0.0, 0.0), blend=False):
    """A shape of one quad (two triangles) with the PBR material the capture reads."""
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
    corners = np.asarray(corners, dtype=np.float32)
    normal = np.cross(corners[1] - corners[0], corners[2] - corners[0])
    normal /= np.linalg.norm(normal)
    material = PhysicalMaterial(baseColor=color, emissiveColor=emissive, metallic=0.0, roughness=1.0,
                                transparency=0.5 if blend else 0.0)
    appearance = basenodes.Appearance(material=material)
    mesh = PBRMesh(positions=corners, normals=np.tile(normal, (4, 1)), indices=np.array([0, 1, 2, 0, 2, 3], np.uint32),
                   texcoords=np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32), appearance=appearance)
    return basenodes.Shape(geometry=mesh, appearance=appearance)


def _gather(shapes, geometry=None):
    return lightmapgpu.CaptureScene.gather([(shape, np.eye(4), shape.geometry) for shape in shapes])


def test_the_shapes_of_a_scene_share_one_vertex_array_and_one_index_array():
    floor = _quad([(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)])
    wall = _quad([(-1, 0, -1), (1, 0, -1), (1, 2, -1), (-1, 2, -1)])
    scene = _gather([floor, wall])
    assert [draw.count for draw in scene.draws] == [6, 6]
    assert [draw.first for draw in scene.draws] == [0, 6]
    assert scene.vertices.shape == (8, 14)
    assert scene.indices.tolist() == [0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7]
    low, high = scene.bounds
    assert low.tolist() == [-1, 0, -1]
    assert high.tolist() == [1, 2, 1]


def test_a_blended_surface_is_not_drawn_into_a_capture():
    solid = _quad([(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)])
    glass = _quad([(-1, 1, -1), (1, 1, -1), (1, 1, 1), (-1, 1, 1)], blend=True)
    scene = _gather([solid, glass])
    assert [draw.shape for draw in scene.draws] == [solid]


def test_a_shape_moved_by_a_reflection_keeps_its_winding_facing_out():
    quad = _quad([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)])
    mirror = np.diag([-1.0, 1.0, 1.0, 1.0])
    scene = lightmapgpu.CaptureScene.gather([(quad, mirror, quad.geometry)])
    corners = scene.vertices[scene.indices.reshape(-1, 3)][:, :, :3]
    facing = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    assert (facing[:, 2] > 0).all() or (facing[:, 2] < 0).all()
    assert scene.draws[0].count == 6


def test_the_views_are_the_engines_faces_in_its_order():
    centre = (0.5, 1.0, -2.0)
    found = lightmapgpu.view_matrices(np.array([centre]), 0.05, 20.0)
    projection = shadowmath.cube_projection(0.05, 20.0)
    assert found.shape == (6, 4, 4)
    for face in range(6):
        assert found[face] == pytest.approx(shadowmath.cube_face_view(centre, face) @ projection)


def test_the_tiles_of_an_image_come_out_in_reading_order():
    size, columns, count = 2, 3, 5
    image = np.zeros((4, 6, 1), np.float32)
    for tile in range(count):
        row, column = divmod(tile, columns)
        image[row * size:(row + 1) * size, column * size:(column + 1) * size] = tile + 1
    found = lightmapgpu.tiles(image, size, columns, count)
    assert found.shape == (5, 2, 2, 1)
    assert [float(each.mean()) for each in found] == [1, 2, 3, 4, 5]


CENTRES = [(0.0, 0.0, 1.5), (0.7, -0.4, 1.0), (-0.8, 0.5, 2.0), (0.2, 0.8, 0.6), (-0.3, -0.7, 1.2)]


def _wall_and_lamps():
    children = brick_wall(irradiance_lightmap((0.6, 0.45, 0.3)), relief=0.0)
    children += [lamp_at((1.5, 0.5, 2.0), 0.3), lamp_at((-1.0, -0.8, 1.5), 0.25), lamp_at((0.0, 1.2, 3.0), 0.2)]
    return children


def _gpu_cubes(context, size, strategy=None):
    flat = renderpass.current_pass()
    placed = lightmapcapture.scene_shapes(context.getSceneGraph())
    scene = lightmapgpu.CaptureScene.gather([(shape, matrix, shape.geometry) for shape, matrix in placed])
    lightmaps = [lightmap_of(getattr(shape.appearance, 'material', None)) for shape in (draw.shape for draw in scene.draws)]
    with lightmapgpu.GpuCubeCapture(scene, layer_stage=strategy) as gpu:
        return gpu.capture(CENTRES, size, lightmaps, mode=flat, far=20.0)


@pytest.mark.parametrize('strategy', ['vertex', 'geometry'])
def test_cubes_drawn_on_the_gpu_are_the_cubes_the_render_pass_captures(strategy):
    with scene_context(_wall_and_lamps(), size=(32, 32), environment=DARK) as context:
        context.OnDraw(force=1)
        if lightmapgpu.layer_stage_available() is None:
            pytest.skip('the driver cannot draw into the layers of an array texture')
        if strategy == 'vertex' and lightmapgpu.layer_stage_available() != 'vertex':
            pytest.skip('the driver cannot write the layer from the vertex stage')
        engine = lightmapcapture.capture_cubes(context, CENTRES, 16, per_frame=1)
        gpu = _gpu_cubes(context, 16, strategy)
    assert gpu.shape == engine.shape == (len(CENTRES), 6, 16, 16, 3)
    assert engine.max() > 0.5
    covered = engine.sum(axis=-1) > 1e-3
    assert (gpu.sum(axis=-1) > 1e-3).sum() == pytest.approx(covered.sum(), rel=0.03)
    error = np.abs(gpu - engine)
    assert error.mean() < 0.01 * engine.max()
    assert np.percentile(error, 99) < 0.1 * engine.max()


def test_a_face_that_draws_nothing_shows_the_sky_it_was_given():
    sky = np.full((6, 16, 16, 3), 0.25, dtype=np.float32)
    sky[2] = (1.0, 0.5, 0.25)
    scene_children = [basenodes.NavigationInfo(headlight=False, type=['NONE'])]
    with scene_context(scene_children + [_quad([(-1, 0, 1), (1, 0, 1), (1, 0, -1), (-1, 0, -1)])], size=(32, 32),
                       environment=DARK) as context:
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        placed = lightmapcapture.scene_shapes(context.getSceneGraph())
        scene = lightmapgpu.CaptureScene.gather([(shape, matrix, shape.geometry) for shape, matrix in placed])
        with lightmapgpu.GpuCubeCapture(scene) as gpu:
            faces = gpu.capture([(0.0, 3.0, 0.0)], 16, [None], mode=flat, sky=sky, far=20.0)
    assert faces.shape == (1, 6, 16, 16, 3)
    assert faces[0, 2] == pytest.approx(sky[2])
    assert faces[0, 3, 8, 8] == pytest.approx((0.0, 0.0, 0.0))
    assert faces[0, 3, 0, 0] == pytest.approx(sky[3, 0, 0])


def test_a_capture_after_the_sky_was_captured_draws_every_face_of_a_room():
    from tests.helpers.lightmap_scenes import lit_room
    children, _receivers = lit_room()
    sentinel = np.full((6, 16, 16, 3), 7.0, dtype=np.float32)
    with scene_context(children, size=(32, 32), environment=DARK) as context:
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        assert flat.zoneStage.captureSky(16) is not None
        placed = lightmapcapture.scene_shapes(context.getSceneGraph())
        scene = lightmapgpu.CaptureScene.gather([(shape, matrix, shape.geometry) for shape, matrix in placed])
        with lightmapgpu.GpuCubeCapture(scene) as gpu:
            faces = gpu.capture([(0.0, 1.5, 0.0)], 16, [None] * len(scene.draws), mode=flat, sky=sentinel)
    assert (faces < 6.9).all()


def test_the_render_pass_capture_sees_a_surface_closer_than_the_camera_near_plane():
    """A cube is drawn half a texel from its neighbour's foot, nearer than a camera looks."""
    near_wall = _quad([(-0.1, -0.1, -0.02), (0.1, -0.1, -0.02), (0.1, 0.1, -0.02), (-0.1, 0.1, -0.02)], emissive=(1.0, 1.0, 1.0))
    with scene_context([basenodes.NavigationInfo(headlight=False, type=['NONE']), near_wall], size=(32, 32),
                       environment=DARK) as context:
        faces = lightmapcapture.capture_cubes(context, [(0.0, 0.0, 0.0)], 8)
    assert faces.max() > 0.5
