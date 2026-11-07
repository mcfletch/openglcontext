"""One figure: a shaped body, its garments and a pose, with no GL.

``Figure`` owns the arrays the window copies into meshes. ``reshape`` recomputes
the body, the joints and every garment for new slider values; ``dress`` swaps
garments; ``posed`` skins every part for a clip at a time. Parts are the body,
the eyes and each garment: each has rest positions and normals, skin
influences, and the triangles to draw.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

from bodyshape import GroupMesh, Macros, Shaper, normals_of
from clothing import SLOTS, AssetPack, Garment
from motion import Clips
from rigging import Pose, Rig

__all__ = ['Figure', 'Part']


@dataclass
class Part:
    """One drawn piece: the body, an eye, or a garment."""

    name: str
    mesh: GroupMesh
    garment: Optional[Garment]
    triangles: np.ndarray
    bones: np.ndarray
    weights: np.ndarray
    rest_positions: np.ndarray
    rest_normals: np.ndarray


class Figure:
    """A body shaped by sliders, dressed, and posed by a retargeted clip."""

    EYES = ('helper-l-eye', 'helper-r-eye')

    def __init__(self, shaper: Shaper, rig: Rig, clips: Clips, pack: AssetPack) -> None:
        self.shaper = shaper
        self.rig = rig
        self.clips = clips
        self.pack = pack
        self.hips = rig.names.index('hips')
        self.weights = rig.dense_weights()
        self.garments: dict[tuple[str, str], Garment] = {}
        self.outfit: dict[str, str] = {slot: 'none' for slot in SLOTS}
        self.positions = np.zeros((0, 3))
        self.heads = np.zeros((len(rig.names), 3))
        self.rest = np.zeros((len(rig.names), 3))
        self.parts: list[Part] = []
        self.height = 0.0

    # -- shape ---------------------------------------------------------------
    def reshape(self, macros: Macros, details: dict[str, float]) -> None:
        """Shape the body for these sliders and refit everything on it."""
        self.positions = self.shaper.shape(macros, details)
        self.heads = self.rig.heads(self.positions)
        self.rest = self.rig.rest_translations(self.heads)
        body = self.shaper.base.groups['body']
        self.height = float(self.positions[body.source, 1].max())
        self._refit()

    def _refit(self) -> None:
        for part in self.parts:
            if part.garment is None:
                positions = self.positions[part.mesh.source]
                normals = normals_of(self.positions, part.mesh.base_triangles)[part.mesh.source]
            else:
                fitted = part.garment.fit(self.positions)
                positions = fitted[part.mesh.source]
                normals = normals_of(fitted, part.mesh.base_triangles)[part.mesh.source]
            part.rest_positions = positions.astype(np.float32)
            part.rest_normals = normals.astype(np.float32)

    # -- clothes -------------------------------------------------------------
    def garment(self, slot: str, name: str) -> Garment:
        key = (slot, name)
        if key not in self.garments:
            self.garments[key] = Garment.load(self.pack, slot, name)
        return self.garments[key]

    def dress(self, outfit: dict[str, str]) -> bool:
        """Put on the named garments ('none' for none); True if the set of parts changed."""
        wanted = {slot: outfit.get(slot, 'none') for slot in SLOTS}
        if wanted == self.outfit and self.parts:
            return False
        self.outfit = wanted
        worn = [self.garment(slot, name) for slot, name in wanted.items() if name != 'none']
        body = self.shaper.base.groups['body']
        hidden = np.zeros(len(body.triangles), dtype=bool)
        for garment in worn:
            hidden |= garment.hidden_body_triangles(body)
        parts = [self._part('body', body, None, body.triangles[~hidden])]
        for group in self.EYES:
            mesh = self.shaper.base.groups[group]
            parts.append(self._part(group, mesh, None, mesh.triangles))
        for garment in worn:
            parts.append(self._part(garment.name, garment.mesh, garment, garment.mesh.triangles))
        self.parts = parts
        if len(self.positions):
            self._refit()
        return True

    def _part(self, name: str, mesh: GroupMesh, garment: Optional[Garment],
              triangles: np.ndarray) -> Part:
        if garment is None:
            bones = self.rig.skin_bones[mesh.source]
            weights = self.rig.skin_weights[mesh.source]
        else:
            bones, weights = garment.influences(self.weights)
            bones, weights = bones[mesh.source], weights[mesh.source]
        empty = np.zeros((len(mesh.source), 3), dtype=np.float32)
        return Part(name, mesh, garment, triangles, bones, weights, empty, empty.copy())

    # -- pose ----------------------------------------------------------------
    def posed(self, clip: str, when: float) -> list[tuple[Part, np.ndarray, np.ndarray]]:
        """Every part's positions and normals in a clip at ``when`` seconds; the rest pose for 'rest'."""
        if clip not in self.clips.clips:
            return [(part, part.rest_positions, part.rest_normals) for part in self.parts]
        rotation, translation = self.clips.sample(clip, when, self.rest, self.hips)
        pose = Pose(self.rig, self.heads, rotation, translation)
        return [(part, *pose.skin(part.rest_positions, part.bones, part.weights, part.rest_normals))
                for part in self.parts]
