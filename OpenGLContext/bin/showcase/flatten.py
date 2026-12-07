"""Placed assets folded into a few shapes: the meshes that are never moved, merged by material and by place.

An asset is a tree of ``Transform`` nodes with a ``Shape`` for each part, which is what lets a car's wheels turn and a light sit at a
lamp's head; a scene of hundreds of them is hundreds of shapes the pass asks about each frame.  :func:`flatten` takes the
assets' opaque meshes into world space, merges those of one material that lie in one cell of a grid into a single static unique mesh
(which the pass pools), and takes the merged shapes out of the assets, leaving their lights, their glowing and blended parts and the
transforms those hang from.  Nothing else about the assets changes.  No GL.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from OpenGLContext.bin.showcase import build
from OpenGLContext.bin.showcase.assets import kit
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.surfaces import Geometry, merge

__all__ = ['flatten']


def _glows(material: Any, threshold: float) -> bool:
    colour = getattr(material, 'emissiveColor', (0.0, 0.0, 0.0))
    return float(max(colour)) * float(getattr(material, 'emissiveStrength', 0.0)) >= threshold


def _mergeable(shape: Any, threshold: float, masked: bool = False) -> bool:
    mesh = shape.geometry
    look = shape.appearance
    mode = getattr(look, 'alphaMode', 'OPAQUE')
    return (getattr(mesh, 'positions', None) is not None and getattr(mesh, 'static', False) and mesh.colors is None
            and mesh.texcoords1 is None and mesh.indices is not None and not mesh.vertex_attributes and mesh.skin_joints is None
            and (mode == 'OPAQUE' and bool(mesh.solid) or masked and mode == 'MASK') and getattr(look, 'material', None) is not None
            and not getattr(look.material, 'transparency', 0.0) and not _glows(look.material, threshold))


def _matrix(node: Any) -> np.ndarray:
    return kit.trs(tuple(node.translation), tuple(node.rotation), tuple(node.scale))


def flatten(assets: list[Any], *, cell: float = 64.0, threshold: float = 3.0, masked: bool = False) -> list[Any]:
    """Merge the opaque static meshes of ``assets`` and remove them from the assets; the merged shapes, in world space.  ``masked`` merges the alpha-masked ones (leaf cards) too.

    ``cell`` is the side in metres of the squares of the ground a material's meshes are merged within, so that what is far from the
    camera is still left out of the frame; ``threshold`` is the emissive radiance from which a part is a light and so stays a shape
    of its own.
    """
    groups: dict[tuple[int, int, int], tuple[Any, list[Geometry]]] = {}
    order: list[tuple[int, int, int]] = []

    def visit(node: Any, matrix: np.ndarray) -> None:
        keep = []
        for child in list(node.children or ()):
            if isinstance(child, basenodes.Shape) and _mergeable(child, threshold, masked):
                geometry = Geometry(child.geometry.positions, child.geometry.normals, child.geometry.texcoords, child.geometry.tangents,
                                    child.geometry.indices)
                placed = kit.transformed(geometry, matrix)
                centre = placed.positions.mean(axis=0)
                key = (id(child.appearance), math.floor(centre[0] / cell), math.floor(centre[2] / cell))
                if key not in groups:
                    groups[key] = (child.appearance, [])
                    order.append(key)
                groups[key][1].append(placed)
                continue
            keep.append(child)
            if isinstance(child, basenodes.Transform):
                visit(child, matrix @ _matrix(child))
        node.children = keep

    for asset in assets:
        visit(asset, _matrix(asset))
    shapes = []
    for key in order:
        look, parts = groups[key]
        shape = build.static_shape(merge(parts), look.material)
        shape.appearance = look
        shape.geometry.solid = bool(look.alphaMode == 'OPAQUE')
        shapes.append(shape)
    return shapes
