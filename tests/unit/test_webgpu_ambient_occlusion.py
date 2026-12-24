"""Ambient occlusion on a WebGPU device, on a G-buffer made from a floor and a wall: the cases of ``test_ambient_occlusion.py`` (GL).

The buffers are worked out with NumPy for a camera at the origin looking down -z at a floor 1.5 m below it and a wall 3 m ahead, so the
visibility has the shape of a concave corner and nothing of the lit pass is involved. The thresholds are the GL test's.
"""
import numpy as np
import pytest

from OpenGLContext.passes.webgpuambientocclusion import WebGPUAmbientOcclusion
from tests.unit.test_ambient_occlusion import GRAZING, PROJECTION, ROTATION, SIZE, floor_rows, scene_buffers
from tests.unit.webgpu_screen_space import colour_texture, depth_texture, gbuffer_textures, read


@pytest.fixture(scope='module')
def device(webgpu_device_shared):
    return webgpu_device_shared


def run(device, wall=True, roughness=0.5, specular=0.0, frames=8):
    """The mean of ``frames`` searches, the corrected colour of the first, and the buffers they were made from."""
    depth, normal, hit, world = scene_buffers(wall)
    light = np.where(hit[..., None], 1.0, 0.0) * np.ones((SIZE, SIZE, 4))
    depth_tex = depth_texture(device, depth)
    buffers = gbuffer_textures(device, normal, hit, roughness, diffuse=light, specular=light * specular)
    scene = colour_texture(device, light * (1.0 + specular))
    occlusion = WebGPUAmbientOcclusion(device)
    try:
        # The slices turn with the frame number; their mean over a few frames is what the resolve shows
        searches = []
        for number in range(frames):
            commands = device.begin_frame()
            half = occlusion.search(commands, depth_tex, buffers, PROJECTION, 0.6, number)
            device.submit(commands)
            searches.append(read(device, half).copy())
        commands = device.begin_frame()
        corrected = occlusion.apply(commands, scene, depth_tex, buffers, PROJECTION, 0.6, 1.0, 0)
        device.submit(commands)
        return np.mean(searches, axis=0), read(device, corrected), world, hit
    finally:
        occlusion.release()


def test_a_plain_floor_is_all_visible(device):
    search, corrected, _world, hit = run(device, wall=False)
    visibility = search[..., 3]
    assert search.shape[:2] == (SIZE // 2, SIZE // 2)
    covered = hit[::2, ::2][: SIZE // 2, : SIZE // 2]
    assert visibility[covered].mean() > 0.97
    assert corrected[hit][:, :3].min() > 0.9


def test_a_floor_seen_at_a_grazing_angle_is_all_visible_in_one_frame(device):
    depth, normal, hit, _world = scene_buffers(wall=False, pitch=GRAZING)
    depth_tex = depth_texture(device, depth)
    buffers = gbuffer_textures(device, normal, hit, 0.5)
    occlusion = WebGPUAmbientOcclusion(device)
    try:
        commands = device.begin_frame()
        half = occlusion.search(commands, depth_tex, buffers, PROJECTION, 1.0, 0)
        device.submit(commands)
        visibility = read(device, half)[..., 3]
    finally:
        occlusion.release()
    covered = hit[::2, ::2][: SIZE // 2, : SIZE // 2]
    assert np.percentile(visibility[covered], 1) > 0.97


def test_occlusion_beside_a_wall_is_even_along_the_wall_in_one_frame(device):
    search, _corrected, world, _hit = run(device, frames=1)
    near = floor_rows(world, 0.15) // 2
    row = search[near, 8:-8, 3]
    assert row.mean() < 0.95
    assert np.abs(np.diff(row)).mean() < 0.015


def test_the_floor_darkens_towards_the_wall_it_meets(device):
    search, _corrected, world, _hit = run(device)
    near, far = floor_rows(world, 0.1), floor_rows(world, 1.2)
    visibility = search[:, SIZE // 4, 3]
    assert visibility[near // 2] < 0.95
    assert visibility[far // 2] > 0.98
    assert visibility[near // 2] < visibility[far // 2] - 0.05


def test_the_bent_normal_of_the_floor_leans_away_from_the_wall(device):
    search, _corrected, world, _hit = run(device)
    near = floor_rows(world, 0.1)
    bent = search[near // 2, SIZE // 4, :3] * 2.0 - 1.0
    floor_normal = ROTATION @ np.array([0.0, 1.0, 0.0])
    away = ROTATION @ np.array([0.0, 0.0, 1.0])
    assert np.linalg.norm(bent) == pytest.approx(1.0, abs=0.03)
    assert bent @ away > floor_normal @ away + 0.05
    assert bent @ floor_normal > 0.8


def test_an_open_floor_keeps_its_own_normal_as_the_bent_normal(device):
    search, _corrected, world, _hit = run(device)
    far = floor_rows(world, 1.4)
    bent = search[far // 2, SIZE // 4, :3] * 2.0 - 1.0
    assert bent @ (ROTATION @ np.array([0.0, 1.0, 0.0])) > 0.97


def test_the_diffuse_light_is_taken_out_where_the_visibility_is_low_and_only_there(device):
    _search, corrected, world, _hit = run(device)
    near, far = floor_rows(world, 0.1), floor_rows(world, 1.2)
    assert corrected[near, SIZE // 2, 0] < corrected[far, SIZE // 2, 0] - 0.03
    assert corrected[far, SIZE // 2, 0] > 0.97


def test_a_pixel_no_surface_wrote_is_left_as_it_was(device):
    _search, corrected, _world, hit = run(device, wall=False)
    assert np.all(corrected[~hit] == 0.0)


def test_specular_light_is_occluded_where_the_lobe_faces_the_wall(device):
    _search, corrected, world, _hit = run(device, roughness=0.8, specular=1.0)
    near, far = floor_rows(world, 0.1), floor_rows(world, 1.2)
    assert corrected[near, SIZE // 2, 0] < corrected[far, SIZE // 2, 0] - 0.1

