#! /usr/bin/env python
"""How many triangles of a baked town a camera sees, and how large they are on the screen.

::

    python scripts/triangle_budget.py --town DIR --camera lane
    python scripts/triangle_budget.py --town DIR --camera ring --fov 60 --size 1920x1080 --skip tavern

``--town DIR`` is the folder ``frame_bench.py`` takes: ``tiles/*.glb`` and ``cameras.json``.  Every triangle of every mesh of every
tile is placed by its node's matrices and tested against the camera's frustum, with no far plane.  The table lists the triangles whose
meshes' boxes the frustum touches (what a draw of the mesh submits), those inside the frustum, those of them that face the camera, and
the projected area in pixels of the facing ones, then the triangles inside the frustum by distance.  A level of detail whose triangles
are a few pixels each is what the sizes say a distant mesh needs.  No GL is used.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import struct
import sys
from collections.abc import Iterator
from typing import Any

import numpy as np

#: Projected areas, in square pixels, the facing triangles are counted under.
AREAS = (0.25, 1.0, 4.0, 16.0, 64.0)
#: Distances in metres the triangles inside the frustum are counted between.
DISTANCES = ((0.0, 20.0), (20.0, 40.0), (40.0, 80.0), (80.0, 160.0), (160.0, np.inf))

_COMPONENTS = {5121: 'u1', 5123: '<u2', 5125: '<u4'}


def frustum_normals(eye: np.ndarray, target: np.ndarray, fovy: float, aspect: float) -> tuple[np.ndarray, list[np.ndarray]]:
    """The camera's forward direction and the inward normals of its left, right, bottom and top planes."""
    forward = target - eye
    forward = forward / np.linalg.norm(forward)
    right = np.cross(forward, [0.0, 1.0, 0.0])
    right = right / np.linalg.norm(right)
    up = np.cross(right, forward)
    half_h = np.tan(np.radians(fovy) / 2.0)
    half_w = half_h * aspect
    normals = [right + forward * half_w, -right + forward * half_w, up + forward * half_h, -up + forward * half_h]
    return forward, [each / np.linalg.norm(each) for each in normals]


def box_outside(low: np.ndarray, high: np.ndarray, eye: np.ndarray, forward: np.ndarray, normals: list[np.ndarray], near: float = 0.1) -> bool:
    """Whether the box lies wholly outside one of the planes or behind the near plane."""
    corners = np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]) - eye
    return bool(any((corners @ each < 0).all() for each in normals) or (corners @ forward < near).all())


def measure(corners: np.ndarray, eye: np.ndarray, forward: np.ndarray, normals: list[np.ndarray], focal_px: float) -> np.ndarray:
    """One row ``(inside, facing, projected px², distance)`` for each triangle of ``corners``, an ``(n, 3, 3)`` array of world positions."""
    relative = corners - eye
    inside = np.ones(len(corners), bool)
    for each in [*normals, forward]:
        inside &= ~((relative @ each < 0).all(axis=1))
    cross = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(cross, axis=1)
    centre = relative.mean(axis=1)
    distance = np.linalg.norm(centre, axis=1)
    along = (cross * centre).sum(axis=1)
    facing = along < 0
    cosine = np.abs(along) / np.maximum(length * distance, 1e-12)
    projected = 0.5 * length * cosine * (focal_px / np.maximum(distance, 1e-6)) ** 2
    return np.stack([inside, facing, projected, distance], axis=1)


def node_matrices(document: dict) -> dict[int, np.ndarray]:
    """The world matrix of each node the document's scene reaches."""
    nodes = document['nodes']
    found: dict[int, np.ndarray] = {}

    def local(node: dict) -> np.ndarray:
        if 'matrix' in node:
            return np.array(node['matrix'], 'f8').reshape(4, 4).T
        x, y, z, w = node.get('rotation', [0, 0, 0, 1])
        turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        matrix = np.eye(4)
        matrix[:3, :3] = turn @ np.diag(node.get('scale', [1, 1, 1]))
        matrix[:3, 3] = node.get('translation', [0, 0, 0])
        return matrix

    def walk(index: int, parent: np.ndarray) -> None:
        found[index] = parent @ local(nodes[index])
        for child in nodes[index].get('children', []):
            walk(child, found[index])

    for root in document['scenes'][document.get('scene', 0)]['nodes']:
        walk(root, np.eye(4))
    return found


def read_glb(path: str) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """``(world positions (n, 3), triangle corners (m, 3))`` of each indexed triangle primitive of the GLB at ``path``."""
    with open(path, 'rb') as handle:
        data = handle.read()
    size = struct.unpack('<I', data[12:16])[0]
    document: dict[str, Any] = json.loads(data[20:20 + size])
    start = 20 + size + 8
    accessors, views = document['accessors'], document['bufferViews']

    def read(index: int, dtype: str, width: int) -> np.ndarray:
        accessor = accessors[index]
        view = views[accessor['bufferView']]
        at = start + view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
        item = np.dtype(dtype).itemsize * width
        stride = view.get('byteStride') or item
        raw = np.frombuffer(data, dtype='u1', count=stride * accessor['count'], offset=at).reshape(accessor['count'], stride)
        return raw[:, :item].copy().view(dtype).reshape(accessor['count'], width)

    for index, matrix in node_matrices(document).items():
        node = document['nodes'][index]
        if 'mesh' not in node:
            continue
        for primitive in document['meshes'][node['mesh']]['primitives']:
            if 'indices' not in primitive or primitive.get('mode', 4) != 4:
                continue
            indices = read(primitive['indices'], _COMPONENTS[accessors[primitive['indices']]['componentType']], 1).ravel().astype(np.int64)
            positions = read(primitive['attributes']['POSITION'], '<f4', 3).astype('f8')
            yield positions @ matrix[:3, :3].T + matrix[:3, 3], indices[:len(indices) // 3 * 3].reshape(-1, 3)


def budget(tiles: list[str], eye: np.ndarray, target: np.ndarray, fovy: float, size: tuple[int, int]) -> tuple[int, int, np.ndarray]:
    """``(triangles in all, triangles of the meshes whose boxes the frustum touches, rows from measure for those)``."""
    forward, normals = frustum_normals(eye, target, fovy, size[0] / size[1])
    focal = size[1] / 2.0 / np.tan(np.radians(fovy) / 2.0)
    everything = 0
    submitted = []
    for path in tiles:
        for positions, triangles in read_glb(path):
            everything += len(triangles)
            if not box_outside(positions.min(axis=0), positions.max(axis=0), eye, forward, normals):
                submitted.append(measure(positions[triangles], eye, forward, normals, focal))
    rows = np.concatenate(submitted) if submitted else np.zeros((0, 4))
    return everything, len(rows), rows


def report(everything: int, submitted: int, rows: np.ndarray) -> list[str]:
    """The lines of the table for the answer of :func:`budget`."""
    seen = rows[rows[:, 0] > 0]
    facing = seen[seen[:, 1] > 0]
    lines = ['triangles in the tiles: %d' % everything,
             'in meshes whose box the frustum touches: %d' % submitted,
             'inside the frustum: %d' % len(seen),
             'facing the camera: %d' % len(facing)]
    for limit in AREAS:
        under = int((facing[:, 2] < limit).sum())
        lines.append('  facing, under %g px2: %d (%.0f%%)' % (limit, under, 100.0 * under / max(len(facing), 1)))
    for low, high in DISTANCES:
        here = seen[(seen[:, 3] >= low) & (seen[:, 3] < high)]
        lines.append('  inside the frustum at %g to %s m: %d, median %.2f px2' % (
            low, 'infinity' if np.isinf(high) else '%g' % high, len(here), float(np.median(here[:, 2])) if len(here) else 0.0))
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--town', required=True, help='a baked town folder: tiles/*.glb and cameras.json')
    parser.add_argument('--camera', default='lane', help='a name in cameras.json (default %(default)s)')
    parser.add_argument('--fov', type=float, default=60.0, help='vertical field of view in degrees (default %(default)s)')
    parser.add_argument('--size', default='1920x1080', help='the frame in pixels (default %(default)s)')
    parser.add_argument('--skip', action='append', default=[], help='leave out the tiles whose file name holds this text')
    arguments = parser.parse_args(argv)
    with open(os.path.join(arguments.town, 'cameras.json'), encoding='utf-8') as handle:
        camera = json.load(handle)[arguments.camera]
    width, height = (int(each) for each in arguments.size.split('x'))
    tiles = [path for path in sorted(glob.glob(os.path.join(arguments.town, 'tiles', '*.glb')))
             if not any(text in os.path.basename(path) for text in arguments.skip)]
    answer = budget(tiles, np.array(camera['eye'], 'f8'), np.array(camera['target'], 'f8'), arguments.fov, (width, height))
    print('%s, %s at %.0f degrees, %s' % (arguments.town, arguments.camera, arguments.fov, arguments.size))
    print('\n'.join(report(*answer)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
