"""A skeleton and skin weights for the base mesh, and skinning on the CPU.

MakeHuman's ``game_engine`` rig is an Unreal-mannequin skeleton. Its definition
(a JSON file under the CC0 rig data) names each bone's head and tail as the
middle of a group of helper vertices on the base mesh, so a shaped body has its
own joints: they move with the targets. Its weights file gives each base-mesh
vertex its bone influences. Bones are renamed to the VRM humanoid names the
engine reads, and every bone's rest rotation is the identity: a bone is a
translation from its parent, which is all a clip needs to rotate it.

``Pose`` skins vertices for a set of local joint rotations and translations in
NumPy, so the shape, the clothes and the animation can all change in one frame.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

__all__ = ['Rig', 'Pose', 'VRM_NAMES']

#: The rig's Unreal-style names to the VRM humanoid bone names the engine recognises.
VRM_NAMES: dict[str, str] = {
    'Root': 'root', 'pelvis': 'hips', 'spine_01': 'spine', 'spine_02': 'chest',
    'spine_03': 'upperChest', 'neck_01': 'neck', 'head': 'head',
}
for _side, _ours in (('l', 'left'), ('r', 'right')):
    VRM_NAMES.update({
        'clavicle_%s' % _side: '%sShoulder' % _ours,
        'upperarm_%s' % _side: '%sUpperArm' % _ours,
        'lowerarm_%s' % _side: '%sLowerArm' % _ours,
        'hand_%s' % _side: '%sHand' % _ours,
        'thigh_%s' % _side: '%sUpperLeg' % _ours,
        'calf_%s' % _side: '%sLowerLeg' % _ours,
        'foot_%s' % _side: '%sFoot' % _ours,
        'ball_%s' % _side: '%sToes' % _ours,
        'thumb_01_%s' % _side: '%sThumbMetacarpal' % _ours,
        'thumb_02_%s' % _side: '%sThumbProximal' % _ours,
        'thumb_03_%s' % _side: '%sThumbDistal' % _ours,
    })
    for _their, _our in (('index', 'Index'), ('middle', 'Middle'), ('ring', 'Ring'),
                         ('pinky', 'Little')):
        VRM_NAMES.update({
            '%s_01_%s' % (_their, _side): '%s%sProximal' % (_ours, _our),
            '%s_02_%s' % (_their, _side): '%s%sIntermediate' % (_ours, _our),
            '%s_03_%s' % (_their, _side): '%s%sDistal' % (_ours, _our),
        })

#: Influences kept for each vertex.
INFLUENCES = 4


def _ranges(spans: list[list[int]]) -> np.ndarray:
    """A vertex group, stored as inclusive [first, last] ranges, as vertex numbers."""
    if not spans:
        return np.zeros(0, dtype=np.int64)
    return np.concatenate([np.arange(first, last + 1) for first, last in spans])


@dataclass
class Rig:
    """Bones in parent-first order, how to find each joint on a shaped body, and the skin weights."""

    #: VRM names, parents before children.
    names: list[str]
    parent: np.ndarray
    #: For each bone, the base-mesh vertices whose mean is its head.
    head_vertices: list[np.ndarray]
    #: (base vertices, INFLUENCES) bone numbers and weights.
    skin_bones: np.ndarray
    skin_weights: np.ndarray

    @classmethod
    def load(cls, data: Path, rig: str = 'game_engine') -> 'Rig':
        root = Path(data)
        with open(root / 'rigs' / 'standard' / ('rig.%s.json' % rig), encoding='utf-8') as source:
            bones = json.load(source)
        with open(root / 'rigs' / 'standard' / ('weights.%s.json' % rig), encoding='utf-8') as source:
            weights = json.load(source)['weights']
        with open(root / 'mesh_metadata' / 'basemesh_vertex_groups.json', encoding='utf-8') as source:
            groups = json.load(source)
        order: list[str] = []

        def place(name: str) -> None:
            if name in order:
                return
            if bones[name]['parent']:
                place(bones[name]['parent'])
            order.append(name)

        for name in sorted(bones):
            place(name)
        index = {name: i for i, name in enumerate(order)}
        parent = np.asarray([index[bones[n]['parent']] if bones[n]['parent'] else -1 for n in order])
        heads = []
        for name in order:
            spec = bones[name]['head']
            if spec['strategy'] == 'CUBE':
                heads.append(_ranges(groups[spec['cube_name']]))
            else:
                heads.append(np.asarray(spec['vertex_indices'], dtype=np.int64))
        count = max(int(vertex) for rows in weights.values() for vertex, _ in rows) + 1
        dense = np.zeros((count, len(order)), dtype=np.float32)
        for name, rows in weights.items():
            for vertex, amount in rows:
                dense[int(vertex), index[name]] += amount
        pick = np.argsort(-dense, axis=1)[:, :INFLUENCES]
        strongest = np.take_along_axis(dense, pick, axis=1)
        strongest /= np.maximum(strongest.sum(axis=1, keepdims=True), 1e-9)
        return cls([VRM_NAMES.get(name, name) for name in order], parent, heads,
                   pick.astype(np.int64), strongest.astype(np.float32))

    # -- joints --------------------------------------------------------------
    def heads(self, positions: np.ndarray) -> np.ndarray:
        """(bones, 3) joint positions on a body whose base-mesh positions are given."""
        return np.stack([positions[vertices].mean(axis=0) for vertices in self.head_vertices])

    def rest_translations(self, heads: np.ndarray) -> np.ndarray:
        """Each bone's offset from its parent at rest."""
        offsets = heads.copy()
        has_parent = self.parent >= 0
        offsets[has_parent] -= heads[self.parent[has_parent]]
        return offsets

    def dense_weights(self) -> np.ndarray:
        """(base vertices, bones) skin weights, the strongest influences only."""
        dense = np.zeros((len(self.skin_bones), len(self.names)), dtype=np.float32)
        rows = np.arange(len(self.skin_bones))[:, None]
        dense[rows, self.skin_bones] = self.skin_weights
        return dense


def _rotation_matrices(quaternions: np.ndarray) -> np.ndarray:
    """(N, 4) unit quaternions (x, y, z, w) as (N, 3, 3) column-vector rotation matrices."""
    q = quaternions / np.maximum(np.linalg.norm(quaternions, axis=1, keepdims=True), 1e-12)
    x, y, z, w = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    out = np.empty((len(q), 3, 3))
    out[:, 0, 0] = 1 - 2 * (y * y + z * z)
    out[:, 0, 1] = 2 * (x * y - w * z)
    out[:, 0, 2] = 2 * (x * z + w * y)
    out[:, 1, 0] = 2 * (x * y + w * z)
    out[:, 1, 1] = 1 - 2 * (x * x + z * z)
    out[:, 1, 2] = 2 * (y * z - w * x)
    out[:, 2, 0] = 2 * (x * z - w * y)
    out[:, 2, 1] = 2 * (y * z + w * x)
    out[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return out


class Pose:
    """The joint transforms of a pose, and what they do to vertices skinned to a rig."""

    def __init__(self, rig: Rig, heads: np.ndarray, rotations: np.ndarray,
                 translations: np.ndarray) -> None:
        """``rotations`` are local (bones, 4) quaternions; ``translations`` are local offsets."""
        self.rig = rig
        local = _rotation_matrices(rotations)
        count = len(rig.names)
        rotation = np.empty((count, 3, 3))
        position = np.empty((count, 3))
        for bone in range(count):
            up = int(rig.parent[bone])
            if up < 0:
                rotation[bone] = local[bone]
                position[bone] = translations[bone]
            else:
                rotation[bone] = rotation[up] @ local[bone]
                position[bone] = rotation[up] @ translations[bone] + position[up]
        # The skinning transform of a bone takes a rest vertex to where it is now:
        # p' = R (p - head) + position.
        self.rotation = rotation.astype(np.float32)
        self.offset = (position - np.einsum('bij,bj->bi', rotation, heads)).astype(np.float32)

    def skin(self, rest: np.ndarray, bones: np.ndarray, weights: np.ndarray,
             normals: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Posed positions and normals of vertices with (V, k) bone numbers and weights."""
        out = np.zeros_like(rest)
        turned = np.zeros_like(normals)
        for k in range(bones.shape[1]):
            rows = bones[:, k]
            amount = weights[:, k:k + 1]
            matrix = self.rotation[rows]
            out += amount * (np.einsum('vij,vj->vi', matrix, rest) + self.offset[rows])
            turned += amount * np.einsum('vij,vj->vi', matrix, normals)
        length = np.maximum(np.linalg.norm(turned, axis=1, keepdims=True), 1e-9)
        return out, turned / length
