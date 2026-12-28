"""Which plants of a large table are near or in view, found a patch of ground at a time.

The answers are held to those of a test of every plant, which is what the patches save.
"""
import numpy as np
import pytest

from OpenGLContext.scenegraph.vegetation import field as fieldmodule
from OpenGLContext.scenegraph.vegetation.nearmesh import InstancedMeshLOD
from OpenGLContext.scenegraph.vegetation.patches import PlantPatches


def _plants(count: int = 20000, extent: float = 2000.0, seed: int = 4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    x, z = rng.uniform(-extent, extent, (2, count))
    return np.stack([x, 40.0 * np.sin(x / 300.0) + rng.uniform(0, 2, count), z], 1).astype('f4')


def _view(eye: np.ndarray, yaw: float, pitch: float) -> np.ndarray:
    """The planes of a camera at ``eye``, 60 degrees high."""
    cy, sy, cp, sp = np.cos(yaw), np.sin(yaw), np.cos(pitch), np.sin(pitch)
    turn = np.array([[cy, 0, -sy, 0], [0, 1, 0, 0], [sy, 0, cy, 0], [0, 0, 0, 1.0]]).T
    tilt = np.array([[1, 0, 0, 0], [0, cp, -sp, 0], [0, sp, cp, 0], [0, 0, 0, 1.0]])
    move = np.eye(4)
    move[3, :3] = -eye
    f, near, far = 1.732, 0.5, 3000.0
    lens = np.array([[f / 1.78, 0, 0, 0], [0, f, 0, 0], [0, 0, (far + near) / (near - far), -1], [0, 0, 2 * far * near / (near - far), 0]])
    found = fieldmodule._planes(move @ turn @ tilt @ lens)  # noqa: SLF001 the planes the field chooses by
    assert found is not None
    return found


def _every_plant_tested(points, at, reach, planes, margin, spread, always):
    dx, dz = points[:, 0] - at[0], points[:, 2] - at[2]
    flat = dx * dx + dz * dz
    inside = np.ones(len(points), bool)
    if planes is not None:
        inside = (np.einsum('ij,kj->ik', points, planes[:, :3]) + planes[:, 3] >= -(margin + spread * np.sqrt(flat))[:, None]).all(1)
    return np.flatnonzero((flat <= reach * reach) & (inside | (flat <= always * always)))


class TestTheSamePlants:
    @pytest.mark.parametrize('yaw', np.linspace(0.0, 6.0, 7))
    @pytest.mark.parametrize('pitch', [-0.6, 0.0, 0.3])
    def test_in_view(self, yaw: float, pitch: float) -> None:
        points = _plants()
        patches = PlantPatches(points)
        for x, z, reach in ((0.0, 0.0, 900.0), (1900.0, -1900.0, 1400.0), (5000.0, 0.0, 1200.0)):
            at = np.array([x, 30.0, z])
            planes = _view(at, yaw, pitch)
            np.testing.assert_array_equal(
                patches.in_view(at, reach, planes, 60.0, 0.25, 140.0),
                _every_plant_tested(points, at, reach, planes, 60.0, 0.25, 140.0))

    @pytest.mark.parametrize('reach', [0.0, 3.0, 42.0, 700.0, 1.0e7])
    def test_within(self, reach: float) -> None:
        points = _plants()
        at = np.array([133.0, 0.0, -871.0])
        np.testing.assert_array_equal(PlantPatches(points).within(at[0], at[2], reach),
                                      _every_plant_tested(points, at, reach, None, 0, 0, 0))

    def test_the_near_set_of_a_forest(self) -> None:
        points = _plants(4000, 200.0)
        kinds = np.arange(4000) % 3
        near = InstancedMeshLOD(points, points[:, 0], points[:, 1], [{}, {}, {}], species_id=kinds)
        near.all_shade = points[:, 2]
        chosen = near.compute_pending(20.0, -30.0, 42.0)
        for kind in range(3):
            wanted = points[(np.hypot(points[:, 0] - 20.0, points[:, 2] + 30.0) < 42.0) & (kinds == kind)]
            np.testing.assert_array_equal(chosen[kind][:, :3], wanted)
            np.testing.assert_array_equal(chosen[kind][:, 5], wanted[:, 2])

    def test_a_table_replaced_is_read_again(self) -> None:
        points = _plants(500, 100.0)
        near = InstancedMeshLOD(points, points[:, 0], points[:, 0], [{}])
        assert len(near.compute_pending(0.0, 0.0, 30.0)[0])
        near.all_pos = points + np.array([5000.0, 0.0, 0.0], 'f4')
        assert not len(near.compute_pending(0.0, 0.0, 30.0)[0])

    @pytest.mark.parametrize('count', [0, 1])
    def test_hardly_any_plants(self, count: int) -> None:
        points = np.zeros((count, 3), 'f4')
        assert len(PlantPatches(points).within(0.0, 0.0, 10.0)) == count
        assert len(PlantPatches(points).in_view(np.zeros(3), 10.0, _view(np.zeros(3), 0.0, 0.0), 60.0, 0.25, 140.0)) == count

    def test_plants_that_are_nowhere_are_refused(self) -> None:
        points = _plants(10)
        points[3, 0] = np.nan
        with pytest.raises(ValueError, match='finite'):
            PlantPatches(points)

    def test_a_table_spread_over_a_huge_extent_has_a_bounded_number_of_patches(self) -> None:
        points = _plants(100, 1.0e7)
        patches = PlantPatches(points)
        assert patches.count <= 100
        assert len(patches.within(0.0, 0.0, 1.0e8)) == 100


class TestHowManyAreLookedAt:
    def test_a_forest_four_times_the_size_costs_no_more_plants_about_the_camera(self) -> None:
        small, large = PlantPatches(_plants(20000, 1000.0)), PlantPatches(_plants(80000, 2000.0))
        for patches in (small, large):
            patches.within(0.0, 0.0, 200.0)
        assert large.tested < 1.3 * small.tested

    def test_plants_behind_the_camera_are_left_out_by_the_patch(self) -> None:
        points = _plants(80000)
        patches = PlantPatches(points)
        at = np.array([0.0, 30.0, 0.0])
        found = patches.in_view(at, 1500.0, _view(at, 0.0, 0.0), 60.0, 0.25, 140.0)
        assert patches.tested < 1.5 * len(found)
        assert patches.tested < 0.6 * len(points)
