"""A human body shaped by MakeHuman's targets, in NumPy.

The base mesh (``hm08``), the macro and detail targets and ``macro.json`` are
MakeHuman project data released CC0 1.0 (MPFB's ``LICENSE.md``, section C).
Nothing of MPFB's Python is read or run: the target file format, the macro
segments and the file-name patterns of the combinations all come from the data
files, and ``macro.json`` states the combinations as lists of macro names.

A target is a text file of ``vertex dx dy dz`` rows. A macro slider (gender,
age, muscle, weight, height, proportions) selects the two neighbouring named
states from ``macro.json`` and gives each a weight; a combination's target
carries the product of the weights of the states in its file name. The three
ancestry weights multiply into the ``<race>-<gender>-<age>`` targets. A detail
slider from ``target.json`` runs from -1 to 1 over a pair of opposite targets.

Units are MakeHuman's decimetres in the files and metres in the results.
"""

from __future__ import annotations

import gzip
import itertools
import json
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Optional

import numpy as np

__all__ = [
    'BaseMesh', 'Detail', 'DETAILS', 'GroupMesh', 'Macros', 'Shaper',
    'default_data_dir', 'normals_of',
]

#: MakeHuman's unit is the decimetre.
METRES_PER_UNIT = 0.1
#: Weights below this contribute nothing visible.
NEGLIGIBLE = 1e-3


def default_data_dir() -> Path:
    """Where ``fetch_data.py`` puts the MPFB data directory, under the user's cache directory."""
    from OpenGLContext import userpaths
    return (Path(userpaths.cachedirectory()) / 'opengl-people-spike' / 'mpfb2'
            / 'src' / 'mpfb' / 'data')


@dataclass(frozen=True)
class Macros:
    """The sliders MakeHuman calls macro details, each 0 to 1."""

    gender: float = 0.5
    age: float = 0.5
    muscle: float = 0.5
    weight: float = 0.5
    height: float = 0.5
    proportions: float = 0.5
    african: float = 1 / 3
    asian: float = 1 / 3
    caucasian: float = 1 / 3

    def ancestry(self) -> dict[str, float]:
        """The three ancestry weights, normalised to sum to one."""
        raw = {'african': self.african, 'asian': self.asian, 'caucasian': self.caucasian}
        total = sum(max(0.0, value) for value in raw.values())
        if total <= 0.0:
            return {name: 1 / 3 for name in raw}
        return {name: max(0.0, value) / total for name, value in raw.items()}

    @classmethod
    def names(cls) -> list[str]:
        return [item.name for item in fields(cls)]


@dataclass(frozen=True)
class Detail:
    """One detail slider: a pair of opposite targets, or one target alone."""

    group: str
    category: str
    label: str

    @property
    def key(self) -> str:
        return self.category.replace('-', '_')


def _d(group: str, category: str, label: str) -> Detail:
    return Detail(group, category, label)


#: The detail sliders the spike offers, by page.
DETAILS: dict[str, list[Detail]] = {
    'Head': [
        _d('head', 'head-scale-vert-decr-incr', 'Head height'),
        _d('head', 'head-scale-horiz-decr-incr', 'Head width'),
        _d('head', 'head-fat-decr-incr', 'Head fat'),
        _d('forehead', 'forehead-scale-vert-decr-incr', 'Forehead height'),
        _d('cheek', 'cheek-bones-decr-incr', 'Cheekbones'),
        _d('chin', 'chin-prominent-decr-incr', 'Chin prominence'),
        _d('chin', 'chin-width-decr-incr', 'Chin width'),
        _d('neck', 'neck-scale-vert-decr-incr', 'Neck length'),
        _d('neck', 'measure-neck-circ-decr-incr', 'Neck girth'),
    ],
    'Face': [
        _d('eyes', 'eye-scale-decr-incr', 'Eye size'),
        _d('eyes', 'eye-height1-decr-incr', 'Eye opening'),
        _d('nose', 'nose-scale-vert-decr-incr', 'Nose length'),
        _d('nose', 'nose-width1-decr-incr', 'Nose width'),
        _d('nose', 'nose-hump-decr-incr', 'Nose bridge hump'),
        _d('nose', 'nose-volume-decr-incr', 'Nose volume'),
        _d('mouth', 'mouth-scale-horiz-decr-incr', 'Mouth width'),
        _d('mouth', 'mouth-upperlip-volume-decr-incr', 'Upper lip'),
        _d('mouth', 'mouth-lowerlip-volume-decr-incr', 'Lower lip'),
        _d('ears', 'ear-scale-decr-incr', 'Ear size'),
        _d('ears', 'ear-wing-decr-incr', 'Ear stick-out'),
        _d('ears', 'ear-shape-pointed-triangle', 'Ear point'),
    ],
    'Body': [
        _d('torso', 'torso-scale-horiz-decr-incr', 'Torso width'),
        _d('torso', 'measure-shoulder-dist-decr-incr', 'Shoulder width'),
        _d('torso', 'torso-vshape-decr-incr', 'V-shape'),
        _d('stomach', 'stomach-pregnant-decr-incr', 'Belly'),
        _d('hip', 'hip-scale-horiz-decr-incr', 'Hip width'),
        _d('arms', 'measure-upperarm-length-decr-incr', 'Upper arm length'),
        _d('arms', 'measure-lowerarm-length-decr-incr', 'Forearm length'),
        _d('legs', 'measure-upperleg-height-decr-incr', 'Thigh length'),
        _d('legs', 'measure-lowerleg-height-decr-incr', 'Shin length'),
        _d('hands', 'hand-scale-decr-incr', 'Hand size'),
        _d('feet', 'foot-scale-decr-incr', 'Foot size'),
    ],
}


@dataclass
class GroupMesh:
    """The faces of some obj groups as GL-ready arrays.

    A GL vertex is a (position, texture coordinate) pair, so a vertex on a
    texture seam appears twice. ``source`` says which base-mesh vertex each GL
    vertex takes its position from.
    """

    name: str
    source: np.ndarray
    texcoords: np.ndarray
    triangles: np.ndarray
    #: The triangles in base-mesh vertex numbers, for normals shared across seams.
    base_triangles: np.ndarray


@dataclass
class BaseMesh:
    """``base.obj``: positions, texture coordinates and the faces of each group."""

    positions: np.ndarray
    groups: dict[str, GroupMesh] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path, wanted: tuple[str, ...]) -> 'BaseMesh':
        positions: list[tuple[float, float, float]] = []
        uvs: list[tuple[float, float]] = []
        faces: dict[str, list[list[tuple[int, int]]]] = {name: [] for name in wanted}
        current = ''
        with open(path, encoding='utf-8') as source:
            for line in source:
                if line.startswith('v '):
                    _, x, y, z = line.split()[:4]
                    positions.append((float(x), float(y), float(z)))
                elif line.startswith('vt '):
                    _, u, v = line.split()[:3]
                    uvs.append((float(u), float(v)))
                elif line.startswith('g '):
                    current = line.split()[1]
                elif line.startswith('f ') and current in faces:
                    corners = []
                    for token in line.split()[1:]:
                        parts = token.split('/')
                        corners.append((int(parts[0]) - 1, int(parts[1]) - 1))
                    faces[current].append(corners)
        mesh = cls(np.asarray(positions, dtype=np.float64))
        uv_array = np.asarray(uvs, dtype=np.float32)
        for name, polygons in faces.items():
            mesh.groups[name] = cls._group(name, polygons, uv_array)
        return mesh

    @staticmethod
    def _group(name: str, polygons: list[list[tuple[int, int]]], uvs: np.ndarray) -> GroupMesh:
        pair_ids: dict[tuple[int, int], int] = {}
        source: list[int] = []
        texcoords: list[int] = []
        triangles: list[tuple[int, int, int]] = []
        base_triangles: list[tuple[int, int, int]] = []
        for polygon in polygons:
            ids = []
            for pair in polygon:
                found = pair_ids.get(pair)
                if found is None:
                    found = len(source)
                    pair_ids[pair] = found
                    source.append(pair[0])
                    texcoords.append(pair[1])
                ids.append(found)
            # Fan: a quad becomes two triangles, a triangle one.
            for i in range(1, len(polygon) - 1):
                triangles.append((ids[0], ids[i], ids[i + 1]))
                base_triangles.append((polygon[0][0], polygon[i][0], polygon[i + 1][0]))
        return GroupMesh(
            name, np.asarray(source, dtype=np.int64), uvs[np.asarray(texcoords, dtype=np.int64)],
            np.asarray(triangles, dtype=np.uint32), np.asarray(base_triangles, dtype=np.int64))


def normals_of(positions: np.ndarray, triangles: np.ndarray) -> np.ndarray:
    """Area-weighted vertex normals of a triangle list, shared by vertex number."""
    a = positions[triangles[:, 0]]
    b = positions[triangles[:, 1]]
    c = positions[triangles[:, 2]]
    face = np.cross(b - a, c - a)
    normals = np.zeros_like(positions)
    for corner in range(3):
        np.add.at(normals, triangles[:, corner], face)
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    return normals / np.maximum(length, 1e-12)


class Shaper:
    """Turns slider values into body positions."""

    def __init__(self, data: Optional[Path] = None,
                 groups: tuple[str, ...] = ('body', 'helper-l-eye', 'helper-r-eye')) -> None:
        self.data = Path(data) if data else default_data_dir()
        targets = self.data / 'targets'
        if not (targets / 'target.json').exists():
            raise FileNotFoundError(
                'MakeHuman data not found at %s; run fetch_data.py or pass --data' % self.data)
        with open(targets / 'macrodetails' / 'macro.json', encoding='utf-8') as source:
            self.macro = json.load(source)['macrotargets']
        with open(targets / 'target.json', encoding='utf-8') as source:
            self.catalogue = json.load(source)
        self.base = BaseMesh.load(self.data / '3dobjs' / 'base.obj', groups)
        self._targets: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._categories: dict[str, dict] = {}
        for group in self.catalogue.values():
            for category in group['categories']:
                self._categories[category['name']] = category

    # -- targets ----------------------------------------------------------
    def target(self, name: str) -> Optional[tuple[np.ndarray, np.ndarray]]:
        """The (vertices, deltas) of a target by its path under ``targets/``, or None if there is no such file."""
        cached = self._targets.get(name)
        if cached is not None:
            return cached
        path = self.data / 'targets' / (name + '.target.gz')
        if not path.exists():
            return None
        with gzip.open(path, 'rt', encoding='utf-8') as source:
            text = ' '.join(line for line in source if not line.lstrip().startswith('#'))
        rows = np.asarray(text.split(), dtype=np.float64).reshape(-1, 4)
        loaded = (rows[:, 0].astype(np.int64), rows[:, 1:].astype(np.float64))
        self._targets[name] = loaded
        return loaded

    def preload(self) -> int:
        """Read every macro target into the cache; returns how many. Safe to run on a thread."""
        root = self.data / 'targets'
        names = sorted(path.relative_to(root).as_posix()[:-len('.target.gz')]
                       for path in (root / 'macrodetails').rglob('*.target.gz'))
        for name in names:
            self.target(name)
        return len(names)

    # -- weights ----------------------------------------------------------
    def _segment(self, macro: str, value: float) -> dict[str, float]:
        """The named states a slider value sits between, with their weights."""
        parts = self.macro[macro]['parts']
        chosen = parts[-1]
        for part in parts:
            if value <= part['highest']:
                chosen = part
                break
        # The file pads its outer bounds (-0.01 and 1.01) so that the ends of the slider
        # fall inside a segment. The named states sit at the bounds clamped to 0 and 1.
        lowest = max(0.0, chosen['lowest'])
        span = max(min(1.0, chosen['highest']) - lowest, 1e-9)
        high = min(1.0, max(0.0, (value - lowest) / span))
        states: dict[str, float] = {}
        if chosen['low']:
            states[chosen['low']] = 1.0 - high
        if chosen['high']:
            states[chosen['high']] = high
        return {name: weight for name, weight in states.items() if weight > NEGLIGIBLE}

    def macro_weights(self, macros: Macros) -> dict[str, float]:
        """Every macro target to apply, by path, with its weight."""
        gender = self._segment('gender', macros.gender)
        age = self._segment('age', macros.age)
        muscle = self._segment('muscle', macros.muscle)
        weight = self._segment('weight', macros.weight)
        proportions = self._segment('proportions', macros.proportions)
        height = self._segment('height', macros.height)
        found: dict[str, float] = {}

        def add(name: str, amount: float) -> None:
            if amount > NEGLIGIBLE:
                found[name] = found.get(name, 0.0) + amount

        for (g, gw), (a, aw), (m, mw), (w, ww) in itertools.product(
                gender.items(), age.items(), muscle.items(), weight.items()):
            base = gw * aw * mw * ww
            add('macrodetails/universal-%s-%s-%s-%s' % (g, a, m, w), base)
            for p, pw in proportions.items():
                add('macrodetails/proportions/%s-%s-%s-%s-%s' % (g, a, m, w, p), base * pw)
            for h, hw in height.items():
                add('macrodetails/height/%s-%s-%s-%s-%s' % (g, a, m, w, h), base * hw)
        for race, rw in macros.ancestry().items():
            for (g, gw), (a, aw) in itertools.product(gender.items(), age.items()):
                add('macrodetails/%s-%s-%s' % (race, g, a), rw * gw * aw)
        return found

    def detail_weights(self, detail: Detail, value: float) -> dict[str, float]:
        """The targets a detail slider at ``value`` (-1 to 1) applies, by path."""
        category = self._categories.get(detail.category)
        if category is None or abs(value) < NEGLIGIBLE:
            return {}
        opposites = category['opposites']
        side = 'positive' if value > 0 else 'negative'
        amount = abs(value)
        names = [opposites['%s-%s' % (side, kind)]
                 for kind in ('unsided', 'left', 'right')]
        paths = {'%s/%s' % (detail.group, name): amount for name in names if name}
        if not any(paths) and side == 'negative':
            return {}
        return paths

    # -- shaping ----------------------------------------------------------
    def shape(self, macros: Macros, details: Optional[dict[str, float]] = None) -> np.ndarray:
        """All base-mesh positions in metres, feet on y = 0, for these sliders.

        ``details`` maps a detail category name to its value.
        """
        weights = self.macro_weights(macros)
        for page in DETAILS.values():
            for detail in page:
                value = (details or {}).get(detail.category, 0.0)
                for name, amount in self.detail_weights(detail, value).items():
                    weights[name] = weights.get(name, 0.0) + amount
        positions = self.base.positions.copy()
        for name, amount in weights.items():
            loaded = self.target(name)
            if loaded is not None:
                vertices, deltas = loaded
                positions[vertices] += deltas * amount
        positions *= METRES_PER_UNIT
        body = self.base.groups['body'].source
        positions[:, 1] -= positions[body, 1].min()
        return positions
