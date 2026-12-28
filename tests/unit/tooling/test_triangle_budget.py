"""scripts/triangle_budget.py: the triangles a camera sees and how large they project."""
import importlib.util
import json
import os
import struct

import numpy as np
import pytest
from OpenGLContext.testing.paths import tests_root

SCRIPT = os.path.join(str(tests_root(__file__).parent), 'scripts', 'triangle_budget.py')
_spec = importlib.util.spec_from_file_location('triangle_budget', SCRIPT)
assert _spec is not None and _spec.loader is not None
budget = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(budget)

EYE = np.array([0.0, 0.0, 0.0])
TARGET = np.array([0.0, 0.0, -1.0])
FOCAL = 540.0 / np.tan(np.radians(30.0))


def _camera():
    return budget.frustum_normals(EYE, TARGET, 60.0, 16 / 9)


def _triangle(z, half=1.0, facing=True):
    corners = [(-half, -half, z), (half, -half, z), (0.0, half, z)]
    return np.array([corners if facing else corners[::-1]], 'f8')


class TestMeasure:
    def test_a_triangle_ahead_is_inside_and_its_area_follows_distance(self):
        forward, normals = _camera()
        near = budget.measure(_triangle(-10.0), EYE, forward, normals, FOCAL)[0]
        far = budget.measure(_triangle(-20.0), EYE, forward, normals, FOCAL)[0]
        assert near[0] > 0 and far[0] > 0
        assert near[2] == pytest.approx(far[2] * 4, rel=0.05)

    def test_a_triangle_behind_the_camera_is_outside(self):
        forward, normals = _camera()
        assert budget.measure(_triangle(10.0), EYE, forward, normals, FOCAL)[0][0] == 0

    def test_the_winding_says_which_way_it_faces(self):
        forward, normals = _camera()
        front = budget.measure(_triangle(-10.0), EYE, forward, normals, FOCAL)[0]
        back = budget.measure(_triangle(-10.0, facing=False), EYE, forward, normals, FOCAL)[0]
        assert front[1] > 0 and back[1] == 0


class TestBoxes:
    def test_a_box_beside_the_view_is_outside_and_one_across_it_is_not(self):
        forward, normals = _camera()
        assert budget.box_outside(np.array([100.0, -1, -11]), np.array([101.0, 1, -9]), EYE, forward, normals)
        assert not budget.box_outside(np.array([-1.0, -1, -11]), np.array([1.0, 1, -9]), EYE, forward, normals)


def _glb(path, positions, indices):
    blob = positions.astype('<f4').tobytes() + indices.astype('<u2').tobytes()
    blob += b'\0' * (-len(blob) % 4)
    document = {
        'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
        'nodes': [{'mesh': 0, 'translation': [0, 0, -5]}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1}]}],
        'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': len(positions), 'type': 'VEC3'},
                      {'bufferView': 1, 'componentType': 5123, 'count': indices.size, 'type': 'SCALAR'}],
        'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': positions.size * 4},
                        {'buffer': 0, 'byteOffset': positions.size * 4, 'byteLength': indices.size * 2}],
        'buffers': [{'byteLength': len(blob)}],
    }
    text = json.dumps(document).encode()
    text += b' ' * (-len(text) % 4)
    total = 12 + 8 + len(text) + 8 + len(blob)
    with open(path, 'wb') as handle:
        handle.write(struct.pack('<4sII', b'glTF', 2, total) + struct.pack('<I4s', len(text), b'JSON') + text
                     + struct.pack('<I4s', len(blob), b'BIN\0') + blob)


class TestReadAndReport:
    def test_a_glb_is_read_placed_by_its_node_and_reported(self, tmp_path):
        path = str(tmp_path / 'one.glb')
        _glb(path, np.array([[-1, -1, 0], [1, -1, 0], [0, 1, 0]], 'f4'), np.array([0, 1, 2]))
        everything, submitted, rows, levels = budget.budget([path], EYE, TARGET, 60.0, (1920, 1080))
        assert (everything, submitted) == (1, 1)
        assert rows[0][0] > 0 and rows[0][3] == pytest.approx(5.0, abs=0.5)
        assert levels == {}
        lines = budget.report(everything, submitted, rows, levels)
        assert lines[0] == 'triangles in the tiles: 1'
        assert any(line.startswith('  inside the frustum at 0 to 20 m: 1') for line in lines)


def _chain_glb(path, distance, coverage=(0.2, 0.0)):
    """A chain of two levels placed ``distance`` metres ahead: the finest of two triangles, the coarser of one."""
    positions = np.array([[-1, -1, 0], [1, -1, 0], [-1, 1, 0], [1, 1, 0], [-1, -1, 0], [1, -1, 0], [0, 1, 0]], 'f4')
    indices = np.array([0, 1, 2, 1, 3, 2, 0, 1, 2])
    blob = positions.astype('<f4').tobytes() + indices.astype('<u2').tobytes()
    blob += b'\0' * (-len(blob) % 4)
    document = {
        'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
        'nodes': [{'mesh': 0, 'translation': [0, 0, -distance], 'extensions': {'MSFT_lod': {'ids': [1]}},
                   'extras': {'MSFT_screencoverage': list(coverage)}},
                  {'mesh': 1}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1}]},
                   {'primitives': [{'attributes': {'POSITION': 2}, 'indices': 3}]}],
        'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 4, 'type': 'VEC3'},
                      {'bufferView': 1, 'componentType': 5123, 'count': 6, 'type': 'SCALAR'},
                      {'bufferView': 2, 'componentType': 5126, 'count': 3, 'type': 'VEC3'},
                      {'bufferView': 3, 'componentType': 5123, 'count': 3, 'type': 'SCALAR'}],
        'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': 48}, {'buffer': 0, 'byteOffset': 84, 'byteLength': 12},
                        {'buffer': 0, 'byteOffset': 48, 'byteLength': 36}, {'buffer': 0, 'byteOffset': 96, 'byteLength': 6}],
        'buffers': [{'byteLength': len(blob)}],
        'extensionsUsed': ['MSFT_lod'],
    }
    text = json.dumps(document).encode()
    text += b' ' * (-len(text) % 4)
    total = 12 + 8 + len(text) + 8 + len(blob)
    with open(path, 'wb') as handle:
        handle.write(struct.pack('<4sII', b'glTF', 2, total) + struct.pack('<I4s', len(text), b'JSON') + text
                     + struct.pack('<I4s', len(blob), b'BIN\0') + blob)


class TestChains:
    """A node with ``MSFT_lod`` is drawn at the level its bounding sphere's coverage of the frame's height falls in."""

    def test_a_chain_near_the_camera_counts_its_finest_level(self, tmp_path):
        path = str(tmp_path / 'near.glb')
        _chain_glb(path, 5.0)
        everything, submitted, rows, levels = budget.budget([path], EYE, TARGET, 60.0, (1920, 1080))
        assert (everything, submitted, levels) == (2, 2, {0: 1})

    def test_a_chain_far_from_the_camera_counts_the_coarser_level_only(self, tmp_path):
        path = str(tmp_path / 'far.glb')
        _chain_glb(path, 50.0)
        everything, submitted, rows, levels = budget.budget([path], EYE, TARGET, 60.0, (1920, 1080))
        assert (everything, submitted, levels) == (2, 1, {1: 1})

    def test_the_figures_are_the_engines_radius_over_distance_and_the_lens_tangent(self, tmp_path):
        radius = float(np.sqrt(8.0)) / 2.0
        # coverage 0.2 at a distance d where radius / (d tan(30 degrees)) = 0.2
        edge = radius / (0.2 * np.tan(np.radians(30.0)))
        for distance, level in ((edge * 0.95, 0), (edge * 1.05, 1)):
            path = str(tmp_path / ('edge%d.glb' % level))
            _chain_glb(path, distance)
            assert budget.budget([path], EYE, TARGET, 60.0, (1920, 1080))[3] == {level: 1}

    def test_the_report_says_how_many_chains_drew_each_level(self, tmp_path):
        path = str(tmp_path / 'far.glb')
        _chain_glb(path, 50.0)
        lines = budget.report(*budget.budget([path], EYE, TARGET, 60.0, (1920, 1080)))
        assert any('level 1: 1' in line for line in lines)


class TestTileset:
    def _town(self, tmp_path):
        box = [0, 0, 0, 5, 0, 0, 0, 5, 0, 0, 0, 5]
        document = {
            'asset': {'version': '1.1', 'gltfUpAxis': 'Y'}, 'geometricError': 100.0,
            'root': {'boundingVolume': {'box': box}, 'geometricError': 100.0, 'refine': 'ADD', 'children': [
                {'boundingVolume': {'box': box}, 'geometricError': 2.0, 'refine': 'REPLACE', 'content': {'uri': 'tiles/a-far.glb'},
                 'children': [{'boundingVolume': {'box': box}, 'geometricError': 0.0, 'content': {'uri': 'tiles/a.glb'}}]},
                {'boundingVolume': {'box': box}, 'geometricError': 0.0, 'content': {'uri': 'tiles/b.glb'}}]},
        }
        (tmp_path / 'tiles').mkdir()
        (tmp_path / 'tileset.json').write_text(json.dumps(document))
        return tmp_path

    def test_a_tileset_names_the_files_the_viewer_draws_from_the_camera(self, tmp_path):
        town = self._town(tmp_path)
        near = budget.selected_tiles(str(town), np.array([0.0, 0.0, 3.0]), 60.0, 1080)
        far = budget.selected_tiles(str(town), np.array([0.0, 0.0, 500.0]), 60.0, 1080)
        assert sorted(os.path.basename(path) for path in near) == ['a.glb', 'b.glb']
        assert sorted(os.path.basename(path) for path in far) == ['a-far.glb', 'b.glb']

    def test_a_folder_without_a_tileset_is_every_file_in_its_tiles(self, tmp_path):
        (tmp_path / 'tiles').mkdir()
        for name in ('x.glb', 'y.glb'):
            (tmp_path / 'tiles' / name).write_bytes(b'')
        found = budget.selected_tiles(str(tmp_path), np.array([0.0, 0.0, 0.0]), 60.0, 1080)
        assert [os.path.basename(path) for path in found] == ['x.glb', 'y.glb']
