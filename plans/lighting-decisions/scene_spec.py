"""One description of a scene, drawn by the engine and written for ``scene_reference.py`` to path trace.

A :class:`SceneSpec` holds meshes (triangles in the world with a material), lights and a camera. :meth:`SceneSpec.nodes` answers
the engine's nodes for them, one ``Shape`` a mesh, and :meth:`SceneSpec.write` writes ``scene.json`` and the texture images the
reference reads, so the two renderers draw the same geometry, the same materials and the same pictures on them.

Emissive materials make a scene whose light needs no calibration between the renderers: a surface's emission is its radiance in
both, so what is compared is where a reflection or a shadow lands and not how bright a lamp was thought to be.
"""
from __future__ import annotations

import json
import os
from typing import Any, Optional

import numpy as np
from PIL import Image

from OpenGLContext import atomicfiles
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph import light as lamps
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

__all__ = ['SceneSpec', 'grid_picture', 'quad']


def quad(origin: Any, u: Any, v: Any, toward: Any = None) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """``(positions, triangles, normals, uv)`` of the parallelogram from ``origin`` along ``u`` and ``v``, facing ``toward`` where that is given."""
    origin, u, v = (np.asarray(a, dtype=float) for a in (origin, u, v))
    corners = np.array([origin, origin + u, origin + u + v, origin + v])
    normal = np.cross(u, v)
    triangles = np.array([[0, 1, 2], [0, 2, 3]])
    if toward is not None and normal @ (np.asarray(toward, dtype=float) - corners.mean(axis=0)) < 0:
        triangles = triangles[:, ::-1]
        normal = -normal
    normal = normal / np.linalg.norm(normal)
    return corners, triangles, np.tile(normal, (4, 1)), np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)


def grid_picture(path: str, colour: Any, cells: int = 8, size: int = 512) -> str:
    """A picture of ``colour`` in ``cells`` squares of a checker, a stripe down the middle and a corner mark, written to ``path``.

    Placement shows in a reflection when the picture has structure to follow; the mark in one corner says which way is round.
    """
    rows, columns = np.mgrid[0:size, 0:size]
    cell = (rows * cells // size + columns * cells // size) % 2
    image = np.where(cell[..., None] == 0, 0.35, 1.0) * np.asarray(colour, dtype=float)
    image[:, size // 2 - 6:size // 2 + 6] = 1.0 - 0.5 * np.asarray(colour, dtype=float)
    image[:size // 4, :size // 4] = 0.0
    image[size // 16:size // 4 - size // 16, size // 16:size // 4 - size // 16] = np.asarray(colour, dtype=float)
    Image.fromarray((np.clip(image, 0, 1) * 255 + 0.5).astype(np.uint8)).save(path)
    return path


class SceneSpec:
    """The meshes, lights, sky and camera of one scene."""

    def __init__(self, size: tuple[int, int] = (640, 480), fov_degrees: float = 45.0) -> None:
        self.size = size
        self.fov_degrees = fov_degrees
        self.eye = (0.0, 1.5, 6.0)
        self.target = (0.0, 1.0, 0.0)
        self.meshes: list[dict[str, Any]] = []
        self.lights: list[dict[str, Any]] = []
        self.sky: Optional[dict[str, Any]] = None
        self.renders: list[dict[str, Any]] = []

    def look(self, eye: Any, target: Any) -> None:
        self.eye, self.target = tuple(float(c) for c in eye), tuple(float(c) for c in target)

    def add(self, name: str, positions: Any, triangles: Any, *, normals: Any = None, uv: Any = None, **material: Any) -> None:
        """A mesh; ``material`` holds ``base_color``, ``emissive``, ``metallic``, ``roughness``, ``base_texture`` and ``emissive_texture`` (file names under the scene's directory)."""
        self.meshes.append({'name': name, 'positions': np.asarray(positions, dtype=float), 'triangles': np.asarray(triangles, dtype=np.int64),
                            'normals': None if normals is None else np.asarray(normals, dtype=float),
                            'uv': None if uv is None else np.asarray(uv, dtype=float), **material})

    def add_sun(self, direction: Any, color: Any = (1.0, 1.0, 1.0), strength: float = 3.0, angle_degrees: float = 0.5) -> None:
        self.lights.append({'type': 'sun', 'direction': [float(c) for c in direction], 'color': list(color), 'strength': strength,
                            'angle_degrees': angle_degrees})

    def add_point(self, location: Any, color: Any = (1.0, 1.0, 1.0), power: float = 1000.0) -> None:
        self.lights.append({'type': 'point', 'location': [float(c) for c in location], 'color': list(color), 'power': power})

    def nodes(self, directory: str) -> list[Any]:
        """The engine's nodes: a viewpoint with no headlight, a shape for each mesh and a node for each light."""
        children: list[Any] = [basenodes.NavigationInfo(headlight=False, type=['NONE']),
                               basenodes.Viewpoint(position=self.eye, orientation=self._orientation(), fieldOfView=np.radians(self.fov_degrees))]
        for mesh in self.meshes:
            children.append(self._shape(mesh, directory))
        for light in self.lights:
            if light['type'] == 'sun':
                children.append(lamps.DirectionalLight(direction=tuple(light['direction']), color=tuple(light['color']),
                                                       intensity=float(light['strength'])))
        return children

    def _orientation(self) -> tuple[float, float, float, float]:
        """The viewpoint's axis-angle turn from looking down -Z, up +Y, to looking from ``eye`` at ``target`` with +Y up."""
        back = np.asarray(self.eye, dtype=float) - np.asarray(self.target, dtype=float)
        back = back / np.linalg.norm(back)
        right = np.cross([0.0, 1.0, 0.0], back)
        right = right / np.linalg.norm(right)
        up = np.cross(back, right)
        turn = np.stack([right, up, back], axis=1)
        angle = float(np.arccos(np.clip((np.trace(turn) - 1.0) / 2.0, -1.0, 1.0)))
        if angle < 1e-9:
            return (0.0, 1.0, 0.0, 0.0)
        axis = np.array([turn[2, 1] - turn[1, 2], turn[0, 2] - turn[2, 0], turn[1, 0] - turn[0, 1]])
        if np.linalg.norm(axis) < 1e-9:      # a half turn
            axis = np.sqrt(np.maximum((np.diag(turn) + 1.0) / 2.0, 0.0))
        return (*(axis / np.linalg.norm(axis)), angle)

    @staticmethod
    def _shape(mesh: dict[str, Any], directory: str) -> Any:
        def texture(key: str) -> Any:
            name = mesh.get(key)
            return None if not name else ImageDataTexture(image=Image.open(os.path.join(directory, name)).convert('RGB'))
        material = PhysicalMaterial(baseColor=tuple(mesh.get('base_color', (0.8, 0.8, 0.8))), emissiveColor=tuple(mesh.get('emissive', (0.0, 0.0, 0.0))),
                                    metallic=float(mesh.get('metallic', 0.0)), roughness=float(mesh.get('roughness', 1.0)))
        if mesh.get('emissive_texture'):
            material.emissiveColor = (1.0, 1.0, 1.0)
            material.emissiveTexture = texture('emissive_texture')
        if mesh.get('base_texture'):
            material.baseColorTexture = texture('base_texture')
        appearance = basenodes.Appearance(material=material)
        positions = mesh['positions']
        normals = mesh['normals']
        if normals is None:
            normals = np.zeros_like(positions)
            corners = positions[mesh['triangles']]
            face = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
            for k in range(3):
                np.add.at(normals, mesh['triangles'][:, k], face)
            normals = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
        geometry = PBRMesh(positions=positions.astype(np.float32), normals=normals.astype(np.float32),
                           texcoords=None if mesh['uv'] is None else mesh['uv'].astype(np.float32),
                           indices=mesh['triangles'].astype(np.uint32).ravel(), appearance=appearance)
        return basenodes.Shape(geometry=geometry, appearance=appearance)

    def write(self, directory: str) -> None:
        """``scene.json`` in ``directory``, for ``scene_reference.py``."""
        def row(mesh: dict[str, Any]) -> dict[str, Any]:
            out = {key: value for key, value in mesh.items() if key not in ('positions', 'triangles', 'normals', 'uv')}
            out['positions'] = mesh['positions'].tolist()
            out['triangles'] = mesh['triangles'].tolist()
            if mesh['normals'] is not None:
                out['normals'] = mesh['normals'].tolist()
            if mesh['uv'] is not None:
                # the engine's v runs down a picture and Blender's up it
                out['uv'] = np.column_stack([mesh['uv'][:, 0], 1.0 - mesh['uv'][:, 1]]).tolist()
            return out
        document: dict[str, Any] = {'size': list(self.size), 'camera': {'position': list(self.eye), 'target': list(self.target),
                                                                          'fov_degrees': self.fov_degrees},
                                    'objects': [row(mesh) for mesh in self.meshes], 'lights': self.lights}
        if self.sky is not None:
            document['sky'] = self.sky
        if self.renders:
            document['renders'] = self.renders
        os.makedirs(directory, exist_ok=True)
        atomicfiles.write_text(os.path.join(directory, 'scene.json'), json.dumps(document))
