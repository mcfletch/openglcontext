"""A camera path: where the eye is and what it faces at each second."""
import json
import math

import numpy as np
import pytest

from OpenGLContext.viewer.camerapath import CameraPath


def test_the_path_starts_and_ends_at_its_points():
    path = CameraPath([(0, 1, 0), (5, 1, 0), (10, 2, 0)], 10.0)
    assert np.allclose(path.eye_at(0.0), (0, 1, 0))
    assert np.allclose(path.eye_at(10.0), (10, 2, 0))
    assert np.allclose(path.eye_at(5.0), (5, 1, 0))
    assert np.allclose(path.eye_at(99.0), (10, 2, 0)), 'held at the end'


def test_without_look_points_the_camera_faces_its_way_of_travel():
    path = CameraPath([(0, 1, 0), (0, 1, -10)], 10.0)
    _, yaw, pitch = path.pose_at(3.0)
    assert yaw == pytest.approx(0.0, abs=1e-6)
    assert pitch == pytest.approx(0.0, abs=1e-6)
    east = CameraPath([(0, 1, 0), (10, 1, 0)], 10.0)
    assert east.pose_at(3.0)[1] == pytest.approx(-math.pi / 2)


def test_look_points_set_the_pitch():
    path = CameraPath([(0, 10, 0), (0, 10, 0.001)], 5.0, look=[(0, 0, -10), (0, 0, -10)])
    _, yaw, pitch = path.pose_at(2.0)
    assert yaw == pytest.approx(0.0, abs=1e-3)
    assert pitch == pytest.approx(-math.pi / 4, abs=1e-3)


def test_times_place_points_unevenly():
    path = CameraPath([(0, 0, 0), (1, 0, 0), (10, 0, 0)], 10.0, times=[0, 1, 10])
    assert np.allclose(path.eye_at(1.0), (1, 0, 0))


def test_a_loop_wraps_the_clock():
    path = CameraPath([(0, 0, 0), (4, 0, 0)], 4.0, loop=True)
    assert np.allclose(path.eye_at(5.0), path.eye_at(1.0))


def test_a_file_round_trips(tmp_path):
    path = CameraPath([(0, 1, 0), (5, 2, -3), (9, 2, -8)], 20.0, look=[(0, 0, -20), (9, 3, -30)], name='hero')
    file = tmp_path / 'hero.json'
    file.write_text(path.to_json())
    again = CameraPath.read(file)
    assert again.name == 'hero' and again.duration == 20.0
    assert np.allclose(again.eye_at(7.0), path.eye_at(7.0), atol=1e-3)
    assert np.allclose(again.target_at(7.0), path.target_at(7.0), atol=1e-3)
    assert json.loads(file.read_text())['duration'] == 20.0


@pytest.mark.parametrize('arguments', [
    dict(points=[(0, 0, 0)], duration=1.0),
    dict(points=[(0, 0, 0), (1, 0, 0)], duration=0.0),
    dict(points=[(0, 0, 0), (1, 0, 0)], duration=1.0, times=[0.0, 0.0]),
    dict(points=[(0, 0, 0), (1, 0, 0)], duration=1.0, look=[(0, 0, 0)]),
])
def test_bad_paths_are_refused(arguments):
    with pytest.raises(ValueError):
        CameraPath(**arguments)


def test_the_platform_quaternion_turns_the_view_toward_the_target():
    path = CameraPath([(0, 10, 0), (0, 10, 0.001)], 5.0, look=[(10, 0, -10), (10, 0, -10)])
    _, yaw, pitch = path.pose_at(1.0)
    # the matrix of a platform quaternion is the view's, a row-vector matrix: the camera's forward is its transpose applied to -z
    view = np.array(path.quaternion_at(1.0).matrix())[:3, :3]
    forward = view @ np.array([0.0, 0.0, -1.0])
    toward = np.array([10.0, -10.0, -10.0]) / np.linalg.norm([10.0, -10.0, -10.0])
    assert np.allclose(forward, toward, atol=1e-3)


def test_a_path_with_uneven_times_is_written_and_read_back(tmp_path):
    path = CameraPath([(0, 0, 0), (1, 0, 0), (5, 0, 0)], 10.0, times=[0.0, 1.0, 10.0])
    saved = tmp_path / 'path.json'
    saved.write_text(path.to_json())
    found = CameraPath.read(saved)
    assert found.times == pytest.approx(path.times)
    assert found.eye_at(4.0) == pytest.approx(path.eye_at(4.0))


def test_a_path_with_even_times_is_written_without_them():
    assert 'times' not in CameraPath([(0, 0, 0), (1, 0, 0), (5, 0, 0)], 10.0).to_json()
