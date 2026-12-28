"""Ambient occlusion on a G-buffer made from a floor and a wall (GL).

The buffers are worked out with NumPy for a camera at the origin looking down -z at a floor 1 m below it and
a wall 4 m ahead, so the visibility has the shape of a concave corner and nothing of the lit pass is involved.
"""
import numpy as np
import pytest

from OpenGLContext.passes.ambientocclusion import AmbientOcclusion
from OpenGLContext.testing.glcontext import gl_available, hidden_window
from tests.helpers.ambient_occlusion import COARSE, GRAZING, PROJECTION, ROTATION, SIZE, assert_floor_is_open, floor_rows, read, scene_buffers, upload


@pytest.fixture(scope='module')
def window():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('ambient occlusion', size=(SIZE, SIZE)):
        yield


def run(window, wall=True, roughness=0.5, specular=0.0, frames=8):
    depth, normal, hit, world = scene_buffers(wall)
    scene, depth_tex, buffers = upload(depth, normal, hit, roughness, specular)
    occlusion = AmbientOcclusion()
    try:
        # The slices turn with the frame number; their mean over a few frames is what the resolve shows
        searches = []
        for frame in range(frames):
            half = occlusion.search(depth_tex, buffers, PROJECTION, 0.6, frame)
            searches.append(read(half, 4, SIZE // 2).copy())
        corrected = read(occlusion.apply(scene, depth_tex, buffers, PROJECTION, 0.6, 1.0, 0), 4, SIZE)
        return np.mean(searches, axis=0), corrected, world, hit
    finally:
        occlusion.release()
        buffers.delete()
        depth_tex.delete()
        scene.delete()


def test_a_plain_floor_is_all_visible(window):
    search, corrected, _world, hit = run(window, wall=False)
    visibility = search[..., 3]
    covered = hit[::2, ::2][: SIZE // 2, : SIZE // 2]
    assert visibility[covered].mean() > 0.97
    assert corrected[hit][:, :3].min() > 0.9


def test_a_floor_seen_at_a_grazing_angle_is_all_visible_in_one_frame(window):
    depth, normal, hit, _world = scene_buffers(wall=False, pitch=GRAZING)
    scene, depth_tex, buffers = upload(depth, normal, hit)
    occlusion = AmbientOcclusion()
    try:
        visibility = read(occlusion.search(depth_tex, buffers, PROJECTION, 1.0, 0), 4, SIZE // 2)[..., 3]
    finally:
        occlusion.release()
        buffers.delete()
        depth_tex.delete()
        scene.delete()
    covered = hit[::2, ::2]
    assert np.percentile(visibility[covered], 1) > 0.97


def test_a_floor_the_depth_buffer_shows_in_steps_is_all_visible(window):
    depth, normal, hit, _world = scene_buffers(wall=False, projection=COARSE)
    scene, depth_tex, buffers = upload(depth, normal, hit)
    occlusion = AmbientOcclusion()
    try:
        visibility = read(occlusion.search(depth_tex, buffers, COARSE, 0.6, 0), 4, SIZE // 2)[..., 3]
    finally:
        occlusion.release()
        buffers.delete()
        depth_tex.delete()
        scene.delete()
    assert_floor_is_open(visibility, hit)


def test_occlusion_beside_a_wall_is_even_along_the_wall_in_one_frame(window):
    search, _corrected, world, _hit = run(window, frames=1)
    near = floor_rows(world, 0.15) // 2
    row = search[near, 8:-8, 3]
    assert row.mean() < 0.95
    assert np.abs(np.diff(row)).mean() < 0.015


def test_the_floor_darkens_towards_the_wall_it_meets(window):
    search, _corrected, world, _hit = run(window)
    near, far = floor_rows(world, 0.1), floor_rows(world, 1.2)
    visibility = search[:, SIZE // 4, 3]
    assert visibility[near // 2] < 0.95
    assert visibility[far // 2] > 0.98
    assert visibility[near // 2] < visibility[far // 2] - 0.05


def test_the_bent_normal_of_the_floor_leans_away_from_the_wall(window):
    search, _corrected, world, _hit = run(window)
    near = floor_rows(world, 0.1)
    bent = search[near // 2, SIZE // 4, :3] * 2.0 - 1.0
    floor_normal = ROTATION @ np.array([0.0, 1.0, 0.0])
    away = ROTATION @ np.array([0.0, 0.0, 1.0])
    assert np.linalg.norm(bent) == pytest.approx(1.0, abs=0.03)
    assert bent @ away > floor_normal @ away + 0.05
    assert bent @ floor_normal > 0.8


def test_an_open_floor_keeps_its_own_normal_as_the_bent_normal(window):
    search, _corrected, world, _hit = run(window)
    far = floor_rows(world, 1.4)
    bent = search[far // 2, SIZE // 4, :3] * 2.0 - 1.0
    assert bent @ (ROTATION @ np.array([0.0, 1.0, 0.0])) > 0.97


def test_the_diffuse_light_is_taken_out_where_the_visibility_is_low_and_only_there(window):
    _search, corrected, world, _hit = run(window)
    near, far = floor_rows(world, 0.1), floor_rows(world, 1.2)
    assert corrected[near, SIZE // 2, 0] < corrected[far, SIZE // 2, 0] - 0.03
    assert corrected[far, SIZE // 2, 0] > 0.97


def test_a_pixel_no_surface_wrote_is_left_as_it_was(window):
    _search, corrected, _world, hit = run(window, wall=False)
    assert np.all(corrected[~hit] == 0.0)


def test_specular_light_is_occluded_where_the_lobe_faces_the_wall(window):
    _search, corrected, world, _hit = run(window, roughness=0.8, specular=1.0)
    near, far = floor_rows(world, 0.1), floor_rows(world, 1.2)
    assert corrected[near, SIZE // 2, 0] < corrected[far, SIZE // 2, 0] - 0.1
