"""A :class:`~OpenGLContext.scenegraph.vegetation.field.TreeSpecies` as ordinary meshes.

:class:`~OpenGLContext.scenegraph.vegetation.field.VegetationField` draws a
forest from a species' files with its own programs. Where the trees have to be
plain geometry instead (a tree written into a glTF tile, or one placed in a
scenegraph), :func:`near_meshes` is the tree and :func:`card_mesh` the two
crossed cards it becomes at a distance, both as
:class:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh`.

``texture`` says how a material names a picture: it is called with the file's
path and answers a texture node. By default the picture's bytes are carried in
the node; a baker passes a function answering a
:class:`~OpenGLContext.loaders.gltf.writer.ReferencedImage` of where it writes
the file.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from OpenGLContext.loaders.gltf.writer import EncodedImage
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.cutout import bled_png
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.vegetation.field import TreeSpecies
from OpenGLContext.scenegraph.vegetation.nearmesh import InstancedMeshLOD

__all__ = ['ALPHA_CUTOFF', 'card_mesh', 'near_meshes']

#: The alpha below which a pixel of foliage or of a card is not drawn.
ALPHA_CUTOFF = 0.4

Texture = Callable[[str], Any]


def embedded_picture(path: str) -> EncodedImage:
    """A species' picture as a texture, its transparent pixels coloured (:mod:`~OpenGLContext.scenegraph.cutout`)."""
    return EncodedImage(data=bled_png(EncodedImage.from_path(path).data), mime_type='image/png')


def _appearance(picture: str, texture: Texture, cutout: bool) -> Appearance:
    return Appearance(
        material=PhysicalMaterial(baseTexture=texture(picture), metallic=0.0, roughness=1.0),
        alphaMode='MASK' if cutout else 'OPAQUE', alphaCutoff=ALPHA_CUTOFF)


def near_meshes(species: TreeSpecies, height: float = 1.0,
                texture: Texture = embedded_picture) -> list[PBRMesh]:
    """The tree ``height`` tall, foot at the origin: its trunk, then its foliage.

    Two meshes, one for each of the species' textures. ``species`` names files
    that exist (:meth:`~OpenGLContext.scenegraph.vegetation.field.TreeSpecies.beside`).
    """
    parts = InstancedMeshLOD.species_parts(species.near_entry())
    scale = float(height)
    return [
        PBRMesh(positions=(positions * scale).astype('f4'), normals=normals.astype('f4'),
                texcoords=uvs.astype('f4'), indices=indices.astype('u4'), solid=solid,
                appearance=_appearance(picture, texture, not solid))
        for ((positions, normals, uvs, indices), picture), solid in zip(
            parts, (True, False), strict=True)]


def card_mesh(species: TreeSpecies, height: float = 1.0,
              texture: Texture = embedded_picture) -> PBRMesh:
    """Two crossed cards wearing the species' impostor: four triangles for a tree."""
    half = float(height) * species.cardWidth / 2.0
    positions: list[np.ndarray] = []
    normals: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    indices: list[int] = []
    for card, across in enumerate(((1.0, 0.0, 0.0), (0.0, 0.0, 1.0))):
        side = np.asarray(across) * half
        up = np.array((0.0, float(height), 0.0))
        positions.extend([-side, side, side + up, -side + up])
        # Lit as ground-facing foliage rather than as a wall: a card turned
        # away from the sun would otherwise go black where its tree does not.
        normals.extend([(0.0, 1.0, 0.0)] * 4)
        uvs.extend([(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)])
        indices.extend(4 * card + i for i in (0, 1, 2, 0, 2, 3))
    return PBRMesh(positions=np.asarray(positions, 'f4'), normals=np.asarray(normals, 'f4'),
                   texcoords=np.asarray(uvs, 'f4'), indices=np.asarray(indices, 'u4'),
                   solid=False, appearance=_appearance(species.impostor, texture, True))
