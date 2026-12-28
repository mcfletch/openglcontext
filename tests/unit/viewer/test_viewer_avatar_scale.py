"""How big a person is in the world the viewer opened
(:mod:`OpenGLContext.viewer.sceneviewer`).

A model arrives in units nobody declared, so the avatar is sized against it --
a bolt and a cathedral both get someone who can walk around them. A geospatial
dataset is not like that: 3D Tiles places its content in metres, so the person
is 1.8 m however many kilometres across the dataset is. Sized off the extent
instead, walking a city spawns a 300-metre giant standing above the rooftops,
which is what "it will not let me drop down and explore" looks like.
"""
import json
import math
import numpy as np
import pytest

from OpenGLContext.viewer import ViewerOptions
from OpenGLContext.viewer.adapters.base import ViewerScene
from OpenGLContext.viewer.sceneviewer import ViewerContext
from OpenGLContext.loaders.tiles3d.boundingvolume import geodetic_to_ecef
from OpenGLContext.loaders.tiles3d.reader import SURROUND_METRES
from OpenGLContext.viewer.adapters.tiles import TilesAdapter


def _viewer(scene=None):
    viewer = ViewerContext.__new__(ViewerContext)
    viewer.options = ViewerOptions(source='x.glb')
    if scene is not None:
        viewer.scene = scene
    return viewer


class TestGLTFAvatarScale:
    """glTF's unit is the metre, so an asset the size of a town has a person of a person's size."""

    @staticmethod
    def _scene(side):
        from OpenGLContext.loaders.gltf.scene import GLTFScene
        from OpenGLContext.scenegraph.basenodes import Transform
        half = side / 2.0
        return GLTFScene(Transform(), (0.0, 0.0, 0.0), half * 1.74, minimum=(-half, 0.0, -half), maximum=(half, side, half))

    def test_a_town_gets_a_person(self):
        scene = self._scene(460.0)
        assert scene.metric
        viewer = _viewer(scene)
        assert viewer.physicsAvatarScale((-230, 0, -230), (230, 10, 230)) == pytest.approx(1.0)

    def test_a_small_object_is_sized_against_itself(self):
        scene = self._scene(0.05)
        assert not scene.metric
        viewer = _viewer(scene)
        assert viewer.physicsAvatarScale((0, 0, 0), (0.05, 0.05, 0.05)) == pytest.approx(0.05 / 40.0)


class TestAvatarScale:
    def test_a_model_sizes_the_avatar_against_itself(self):
        """Unchanged for every scene that does not declare its units."""
        viewer = _viewer(ViewerScene(group=None))
        assert viewer.physicsAvatarScale((0, 0, 0), (40, 40, 40)) == pytest.approx(1.0)
        assert viewer.physicsAvatarScale((0, 0, 0), (400, 40, 40)) == pytest.approx(10.0)

    def test_a_scene_in_metres_gets_a_person(self):
        viewer = _viewer(ViewerScene(group=None, metric=True))
        assert viewer.physicsAvatarScale((-6000, 0, -6000), (6000, 550, 6000)) \
            == pytest.approx(1.0)

    def test_no_scene_at_all_still_answers(self):
        assert _viewer().physicsAvatarScale((0, 0, 0), (80, 80, 80)) == pytest.approx(2.0)


class TestTheTilesAdapterDeclaresIt:
    def test_a_geospatial_tileset_is_metric(self, tmp_path):
        """An Earth-centred tileset is in metres by specification."""

        origin = geodetic_to_ecef(-1.3856, 0.7617, 0.0)
        matrix = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *origin, 1]
        (tmp_path / 'tileset.json').write_text(json.dumps({
            'asset': {'version': '1.1'},
            'geometricError': 100.0,
            'root': {
                'boundingVolume': {'box': [0, 0, 0, 300, 0, 0, 0, 300, 0, 0, 0, 40]},
                'geometricError': 0.0,
                'transform': matrix,
            },
        }))
        adapter = TilesAdapter()
        try:
            scene = adapter.load(str(tmp_path / 'tileset.json'))
            assert scene.metric is True
        finally:
            adapter.shutdown()

    def test_a_local_tileset_that_says_it_is_in_metres_is_metric(self, tmp_path):
        (tmp_path / 'tileset.json').write_text(json.dumps({
            'asset': {'version': '1.1', 'extras': {'unit': 'metre'}},
            'geometricError': 100.0,
            'root': {
                'boundingVolume': {'box': [0, 0, 0, 300, 0, 0, 0, 300, 0, 0, 0, 40]},
                'geometricError': 0.0,
            },
        }))
        adapter = TilesAdapter()
        try:
            assert adapter.load(str(tmp_path / 'tileset.json')).metric is True
        finally:
            adapter.shutdown()

    def test_a_local_tileset_is_left_undeclared(self, tmp_path):
        """A tileset that is not on the globe is in units of its own."""

        (tmp_path / 'tileset.json').write_text(json.dumps({
            'asset': {'version': '1.1'},
            'geometricError': 100.0,
            'root': {
                'boundingVolume': {'box': [0, 0, 0, 300, 0, 0, 0, 300, 0, 0, 0, 40]},
                'geometricError': 0.0,
            },
        }))
        adapter = TilesAdapter()
        try:
            assert adapter.load(str(tmp_path / 'tileset.json')).metric is False
        finally:
            adapter.shutdown()


class TestTheTilesAdapterOpensWhereTheDatasetSays:
    def _tileset(self, tmp_path, extras):
        (tmp_path / 'tileset.json').write_text(json.dumps({
            'asset': {'version': '1.1', 'extras': extras},
            'geometricError': 100.0,
            'root': {
                'boundingVolume': {'box': [0, 0, 0, 300, 0, 0, 0, 300, 0, 0, 0, 40]},
                'geometricError': 0.0,
            },
        }))
        return str(tmp_path / 'tileset.json')

    def test_a_declared_camera_is_the_opening_pose(self, tmp_path):
        path = self._tileset(tmp_path, {
            'unit': 'metre', 'camera': {'eye': [10, 2, 30], 'target': [10, 2, 20]}})
        adapter = TilesAdapter()
        try:
            pose = adapter.load(path).pose
            assert tuple(pose.position) == pytest.approx((10, 2, 30))
            forward = pose.quaternion.matrix()[:3, :3].T @ [0.0, 0.0, -1.0]
            assert forward == pytest.approx([0.0, 0.0, -1.0], abs=1e-6)
        finally:
            adapter.shutdown()

    def test_a_dataset_with_no_camera_opens_over_its_content(self, tmp_path):
        adapter = TilesAdapter()
        try:
            pose = adapter.load(self._tileset(tmp_path, {'unit': 'metre'})).pose
            assert pose.position[1] > 0.0
            assert tuple(pose.position) != pytest.approx((10, 2, 30))
        finally:
            adapter.shutdown()

    @pytest.mark.parametrize('camera', [
        'north', {'eye': [1, 2]}, {'eye': [1, 2, 3], 'target': [1, 2, 3]},
        {'eye': [1, 2, 'x'], 'target': [0, 0, 0]},
    ])
    def test_a_camera_that_cannot_be_used_is_ignored(self, tmp_path, camera):
        adapter = TilesAdapter()
        try:
            pose = adapter.load(self._tileset(tmp_path, {'camera': camera})).pose
            assert pose is not None
            assert pose.position[1] > 0.0
        finally:
            adapter.shutdown()


class TestTheNearPlaneStaysInsideTheAvatar:
    def _path(self, tmp_path, extras, radius=3000):
        (tmp_path / 'tileset.json').write_text(json.dumps({
            'asset': {'version': '1.1', 'extras': extras},
            'geometricError': 100.0,
            'root': {
                'boundingVolume': {'box': [0, 0, 0, radius, 0, 0, 0, radius, 0, 0, 0, 40]},
                'geometricError': 0.0,
            },
        }))
        return str(tmp_path / 'tileset.json')

    @pytest.mark.parametrize('camera', [
        None, {'eye': [0, 2, 900], 'target': [0, 2, 0]}])
    def test_a_dataset_in_metres_opens_with_a_near_plane_inside_the_capsule(self, tmp_path, camera):
        extras = {'unit': 'metre'}
        if camera:
            extras['camera'] = camera
        adapter = TilesAdapter()
        try:
            pose = adapter.load(self._path(tmp_path, extras)).pose
            assert pose.near <= 0.1
        finally:
            adapter.shutdown()

    def test_a_dataset_in_unknown_units_keeps_the_near_plane_its_size_gives(self, tmp_path):
        adapter = TilesAdapter()
        try:
            assert adapter.load(self._path(tmp_path, {})).pose.near > 0.1
        finally:
            adapter.shutdown()


class TestTheStreamerLoadsWhatSurroundsAWalker:
    def _adapter(self, tmp_path, extras):
        (tmp_path / 'tileset.json').write_text(json.dumps({
            'asset': {'version': '1.1', 'extras': extras},
            'geometricError': 100.0,
            'root': {
                'boundingVolume': {'box': [0, 0, 0, 3000, 0, 0, 0, 3000, 0, 0, 0, 40]},
                'geometricError': 0.0,
            },
        }))
        adapter = TilesAdapter()
        adapter.load(str(tmp_path / 'tileset.json'))
        return adapter

    def test_a_dataset_in_metres_loads_the_tiles_around_the_camera(self, tmp_path):
        adapter = self._adapter(tmp_path, {'unit': 'metre'})
        try:
            assert adapter.terrain.runtime.surround == SURROUND_METRES
        finally:
            adapter.shutdown()

    def test_a_dataset_in_unknown_units_loads_only_what_is_in_view(self, tmp_path):
        adapter = self._adapter(tmp_path, {})
        try:
            assert adapter.terrain.runtime.surround == 0.0
        finally:
            adapter.shutdown()

    def test_the_culling_frustum_starts_close_enough_not_to_cull_what_is_underfoot(self, tmp_path):
        adapter = self._adapter(tmp_path, {'unit': 'metre'})
        try:
            class Viewer:
                def getViewPort(self):
                    return (1600, 900)
            eye = np.array([0.0, 2.0, 30.0])
            matrix = adapter._viewProjection(Viewer(), None, tuple(eye))
            ahead = adapter.center - eye
            point = eye + 2.0 * ahead / np.linalg.norm(ahead)   # two metres along the way it looks
            clip = np.asarray(matrix) @ np.append(point, 1.0)
            assert -1.0 < clip[2] / clip[3] < 1.0
        finally:
            adapter.shutdown()
