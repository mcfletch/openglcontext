"""The Parthenon model read into a :class:`scene_spec.SceneSpec`: flat diffuse materials, the sun and the sky, and no lamps of its own.

``parthenon/parthenon.gltf`` carries two spot lights in the doorways that stand in for the daylight coming into the cella, and
zones that capture the rooms. Neither is read here. What lights the inside is what lights a building: the sun through the doors
and the sky, and the light the walls, floor and ceiling send back.

Surfaces are matte, one colour for each of the model's materials, so that what differs between the engine's lighting modes
and the path traced picture is the light and not the shine of a marble.
"""
from __future__ import annotations

import base64
import json
import os
from typing import Any

import numpy as np

from scene_spec import SceneSpec, quad

HERE = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(HERE, '..', '..', '..', 'parthenon', 'parthenon.gltf')

#: glTF material index (None for a primitive with none) -> (name, colour).
SURFACES: dict[Any, tuple[str, tuple[float, float, float]]] = {
    0: ('marble', (0.78, 0.76, 0.72)),
    1: ('masonry', (0.62, 0.55, 0.45)),
    2: ('ceiling', (0.36, 0.34, 0.31)),
    3: ('frieze', (0.36, 0.34, 0.31)),
    4: ('athena', (0.80, 0.79, 0.76)),
    None: ('door frames', (0.5, 0.45, 0.38)),
}
#: The sun's light travels this way: from the east, low, through the east doorway of the cella.
SUN_DIRECTION = (-0.96, -0.26, 0.08)
SUN_COLOR = (1.0, 0.95, 0.85)
SUN_INTENSITY = 3.0
SKY = (0.45, 0.62, 0.92)
GROUND = (0.45, 0.40, 0.33)
GROUND_Y = -0.6

#: View name -> (eye, target, vertical field of view in degrees), from the model's own cameras.
VIEWS = {
    'naos-floor': ((3.0, 6.5, 8.6), (17.0, 2.0, -1.5), 80.0),
    'naos-axis': ((3.5, 3.45, 0.0), (23.0, 3.2, 0.0), 70.0),
    'naos-statue': ((16.0, 4.5, 6.0), (-2.0, 5.0, -1.0), 85.0),
    'naos-look-out': ((3.3, 3.45, 0.0), (23.0, 5.2, 0.0), 76.0),
    'naos-entering': ((20.0, 3.45, 0.0), (-10.0, 4.5, 0.0), 80.0),
    'west-chamber': ((-9.5, 3.45, 0.0), (10.0, 4.0, 0.0), 80.0),
}

#: The cella's two rooms, inside their walls, metres: the naos (the statue's room, entered from the east) and the west chamber,
#: with the wall between them from x = -8.5 to -7.5. Each has a zone; the probe grid spans both.
ROOMS = {
    'naos': ((-7.5, 1.65, -9.53), (22.1, 11.6, 9.53)),
    'west chamber': ((-22.1, 1.65, -9.53), (-8.5, 11.6, 9.53)),
}
#: The box both rooms are inside.
CELLA = ((-22.1, 1.65, -9.53), (22.1, 11.6, 9.53))


def _read_accessor(document: dict[str, Any], buffer: bytes, index: int) -> np.ndarray:
    accessor = document['accessors'][index]
    view = document['bufferViews'][accessor['bufferView']]
    width = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[accessor['type']]
    kind = {5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[accessor['componentType']]
    size = np.dtype(kind).itemsize
    stride = view.get('byteStride') or width * size
    start = view.get('byteOffset', 0) + accessor.get('byteOffset', 0)
    count = accessor['count']
    raw = np.frombuffer(buffer, dtype=np.uint8, count=(count - 1) * stride + width * size, offset=start)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(count, width * size), strides=(stride, 1))
    return np.ascontiguousarray(rows).view(kind).reshape(count, width)


def _matrix(node: dict[str, Any]) -> np.ndarray:
    if 'matrix' in node:
        return np.array(node['matrix'], dtype=float).reshape(4, 4).T
    x, y, z, w = node.get('rotation', (0.0, 0.0, 0.0, 1.0))
    rotation = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    result = np.eye(4)
    result[:3, :3] = rotation * np.asarray(node.get('scale', (1.0, 1.0, 1.0)), dtype=float)
    result[:3, 3] = node.get('translation', (0.0, 0.0, 0.0))
    return result


def _vertex_normals(positions: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """Area weighted normals at the vertices, for a primitive that carries none."""
    corners = positions[triangles]
    face = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normals = np.zeros_like(positions)
    for k in range(3):
        np.add.at(normals, triangles[:, k], face)
    return normals


def model_surfaces(path: str = MODEL) -> dict[Any, tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """The model's triangles in the world joined by material: ``{material: (positions, normals, triangles)}``."""
    with open(path) as handle:
        document = json.load(handle)
    buffer = base64.b64decode(document['buffers'][0]['uri'].split(',', 1)[1])
    joined: dict[Any, list[tuple[np.ndarray, np.ndarray, np.ndarray]]] = {}
    for node in document['nodes']:
        if 'mesh' not in node:
            continue
        matrix = _matrix(node)
        normal_matrix = np.linalg.inv(matrix[:3, :3]).T
        for primitive in document['meshes'][node['mesh']]['primitives']:
            positions = _read_accessor(document, buffer, primitive['attributes']['POSITION']).astype(float)
            triangles = _read_accessor(document, buffer, primitive['indices']).reshape(-1, 3).astype(np.int64)
            normals = (_read_accessor(document, buffer, primitive['attributes']['NORMAL']).astype(float)
                       if 'NORMAL' in primitive['attributes'] else _vertex_normals(positions, triangles))
            positions = positions @ matrix[:3, :3].T + matrix[:3, 3]
            normals = normals @ normal_matrix.T
            normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
            if np.linalg.det(matrix[:3, :3]) < 0:
                triangles = triangles[:, ::-1]
            joined.setdefault(primitive.get('material'), []).append((positions, normals, triangles))
    surfaces = {}
    for material, parts in joined.items():
        offsets = np.cumsum([0] + [len(p[0]) for p in parts[:-1]])
        surfaces[material] = (np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts]),
                              np.concatenate([p[2] + o for p, o in zip(parts, offsets)]))
    return surfaces


def build(view: str = 'naos-look-out', size: tuple[int, int] = (640, 480)) -> SceneSpec:
    """The model with matte surfaces, the ground it stands on, the sun and the camera of ``view``."""
    eye, target, fov = VIEWS[view]
    spec = SceneSpec(size, fov_degrees=fov)
    spec.look(eye, target)
    for material, (positions, normals, triangles) in model_surfaces().items():
        if material == 5:     # the pool's water: a dark sheet that only reflects, which a matte comparison leaves out
            continue
        name, colour = SURFACES[material]
        spec.add(name, positions, triangles, normals=normals, base_color=colour, roughness=1.0, receiver=True)
    corners, triangles, normals, uv = quad((-200.0, GROUND_Y, -200.0), (400.0, 0.0, 0.0), (0.0, 0.0, 400.0), (0.0, 10.0, 0.0))
    spec.add('ground', corners, triangles, normals=normals, uv=uv, base_color=GROUND, roughness=1.0)
    spec.add_sun(SUN_DIRECTION, SUN_COLOR, SUN_INTENSITY, angle_degrees=0.5)
    return spec
