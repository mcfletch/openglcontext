"""Garments and hair from the MakeHuman asset pack, fitted to any shaped body.

A ``.mhclo`` file binds each vertex of a garment mesh to three vertices of the
base mesh with weights, plus an offset. Fitting a garment to a body is a gather
and a weighted sum over that body's positions, so a tunic follows every slider
with no work of its own. The offset is scaled per axis by how far two named
base-mesh vertices are apart on this body, against the distance the garment
was authored for (the ``x_scale``, ``y_scale`` and ``z_scale`` lines).
``delete_verts`` lists the body vertices a garment hides.

The files are CC0 (their headers say so). Units are MakeHuman's decimetres in
the files and metres in the results.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

from bodyshape import METRES_PER_UNIT, BaseMesh, GroupMesh

__all__ = ['AssetPack', 'Garment', 'SLOTS', 'catalogue', 'default_pack']


#: Slot name -> (pack folder prefix, the names it offers). The names are folders of the pack.
SLOTS: dict[str, tuple[str, list[str]]] = {
    'hair': ('hair', ['afro01', 'bob01', 'bob02', 'braid01', 'long01', 'ponytail01',
                      'short01', 'short02', 'short03', 'short04']),
    'outfit': ('clothes', ['female_casualsuit01', 'female_casualsuit02', 'female_elegantsuit01',
                           'female_sportsuit01', 'male_casualsuit01', 'male_casualsuit02',
                           'male_casualsuit03', 'male_casualsuit04', 'male_casualsuit05',
                           'male_casualsuit06', 'male_elegantsuit01', 'male_worksuit01']),
    'shoes': ('clothes', ['shoes01', 'shoes02', 'shoes03', 'shoes04', 'shoes05', 'shoes06']),
    'hat': ('clothes', ['fedora01', 'fedora_cocked']),
}


def default_pack() -> Path:
    """The MakeHuman system-assets archive in the workspace."""
    return Path(__file__).resolve().parents[3] / 'blender-asset-packs' / 'makehuman_system_assets_cc0.zip'


def catalogue() -> dict[str, list[str]]:
    """Slot -> option values, with 'none' first."""
    return {slot: ['none'] + names for slot, (_, names) in SLOTS.items()}


class AssetPack:
    """Reads members of the system-assets archive."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else default_pack()
        self._archive: Optional[zipfile.ZipFile] = None

    @property
    def available(self) -> bool:
        return self.path.exists()

    def read(self, member: str) -> bytes:
        if self._archive is None:
            self._archive = zipfile.ZipFile(self.path)
        return self._archive.read(member)

    def image(self, member: str, size: Optional[int] = None) -> Image.Image:
        picture = Image.open(io.BytesIO(self.read(member)))
        picture = picture.convert('RGBA')
        if size and max(picture.size) > size:
            picture = picture.resize((size, size), Image.LANCZOS)
        return picture


def _ranges(lines: list[str]) -> np.ndarray:
    """A ``delete_verts`` section: numbers and ``a - b`` ranges, as a sorted array of vertex numbers."""
    out: list[int] = []
    for line in lines:
        tokens = line.split()
        i = 0
        while i < len(tokens):
            if i + 2 < len(tokens) and tokens[i + 1] == '-':
                out.extend(range(int(tokens[i]), int(tokens[i + 2]) + 1))
                i += 3
            else:
                out.append(int(tokens[i]))
                i += 1
    return np.asarray(sorted(set(out)), dtype=np.int64)


@dataclass
class Garment:
    """One piece of clothing or hair: its binding to the base mesh, its faces and its picture."""

    name: str
    slot: str
    #: (G, 3) base-mesh vertices each garment vertex is bound to, and their weights.
    anchors: np.ndarray
    weights: np.ndarray
    #: (G, 3) offsets in decimetres.
    offsets: np.ndarray
    #: Per axis, the two base vertices and the reference distance in decimetres.
    scales: list[tuple[int, int, float]]
    deleted: np.ndarray
    mesh: GroupMesh
    texture: Optional[Image.Image] = None
    transparent: bool = False
    shininess: float = 0.4

    # -- reading -------------------------------------------------------------
    @classmethod
    def load(cls, pack: AssetPack, slot: str, name: str, texture_size: int = 1024) -> 'Garment':
        folder = '%s/%s' % (SLOTS[slot][0], name)
        lines = pack.read('%s/%s.mhclo' % (folder, name)).decode('utf-8').splitlines()
        scales: dict[str, tuple[int, int, float]] = {}
        obj_file = ''
        material = ''
        binding: list[list[float]] = []
        deleted: list[str] = []
        section = ''
        for line in lines:
            tokens = line.split()
            if not tokens or line.startswith('#'):
                continue
            key = tokens[0]
            if key.lstrip('-').isdigit():
                # A row of the current section: a binding, or vertex numbers to delete.
                if section == 'verts':
                    binding.append([float(token) for token in tokens])
                elif section == 'delete':
                    deleted.append(line)
            elif key in ('x_scale', 'y_scale', 'z_scale'):
                scales[key[0]] = (int(tokens[1]), int(tokens[2]), float(tokens[3]))
            elif key == 'obj_file':
                obj_file = tokens[1]
            elif key == 'material':
                material = tokens[1]
            elif key == 'verts':
                section = 'verts'
            elif key == 'delete_verts':
                section = 'delete'
        table = np.asarray(binding, dtype=np.float64)
        anchors = table[:, 0:3].astype(np.int64)
        weights = table[:, 3:6]
        offsets = table[:, 6:9]
        obj = pack.read('%s/%s' % (folder, obj_file)).decode('utf-8').splitlines()
        uvs = np.asarray([[float(v) for v in line.split()[1:3]]
                          for line in obj if line.startswith('vt ')], dtype=np.float32)
        polygons = []
        for line in obj:
            if line.startswith('f '):
                polygons.append([(int(token.split('/')[0]) - 1, int(token.split('/')[1]) - 1)
                                 for token in line.split()[1:]])
        mesh = BaseMesh._group(name, polygons, uvs)
        texture = None
        transparent = False
        shininess = 0.4
        if material:
            for line in pack.read('%s/%s' % (folder, material)).decode('utf-8').splitlines():
                tokens = line.split()
                if len(tokens) >= 2 and tokens[0] == 'diffuseTexture':
                    texture = pack.image('%s/%s' % (folder, tokens[1]), texture_size)
                elif len(tokens) >= 2 and tokens[0] == 'transparent':
                    transparent = tokens[1].lower() == 'true'
                elif len(tokens) >= 2 and tokens[0] == 'shininess':
                    shininess = float(tokens[1])
        return cls(name, slot, anchors, weights, offsets,
                   [scales['x'], scales['y'], scales['z']], _ranges(deleted), mesh,
                   texture, transparent, shininess)

    # -- fitting -------------------------------------------------------------
    def fit(self, positions: np.ndarray) -> np.ndarray:
        """The garment's vertices, in metres, on a body whose base-mesh positions (metres) are given."""
        factor = np.empty(3)
        for axis, (a, b, reference) in enumerate(self.scales):
            factor[axis] = abs(positions[a, axis] - positions[b, axis]) / (reference * METRES_PER_UNIT)
        bound = (positions[self.anchors] * self.weights[:, :, None]).sum(axis=1)
        return bound + self.offsets * METRES_PER_UNIT * factor

    def hidden_body_triangles(self, body: GroupMesh) -> np.ndarray:
        """A mask over the body's triangles: True where a deleted vertex is a corner."""
        gone = np.zeros(int(body.base_triangles.max()) + 1, dtype=bool)
        gone[self.deleted[self.deleted < len(gone)]] = True
        return gone[body.base_triangles].any(axis=1)

    def influences(self, base_weights: np.ndarray, count: int = 4) -> tuple[np.ndarray, np.ndarray]:
        """Skin weights for the garment's vertices, the bound base vertices' weights blended.

        ``base_weights`` is (base vertices, bones). Returns (bone indices, weights), each
        (G, count), the strongest influences renormalised.
        """
        blended = (base_weights[self.anchors] * self.weights[:, :, None]).sum(axis=1)
        order = np.argsort(-blended, axis=1)[:, :count]
        strongest = np.take_along_axis(blended, order, axis=1)
        strongest /= np.maximum(strongest.sum(axis=1, keepdims=True), 1e-9)
        return order.astype(np.int64), strongest.astype(np.float32)
