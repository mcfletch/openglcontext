"""What the device pass reads of a streamed shape, read before the frame that first draws it.

A shape that arrives has its pictures to decode and digest and its triangles to pack and bound, none of which
needs a device.  :func:`prepare` does that from a loader thread, which
:func:`~OpenGLContext.passes.priming.prime` hands each shape of a subtree to, and the pass takes what was made
(:func:`take_picture`, :func:`take_triangles`) in place of making it in the frame.  What is made is taken once.

Triangles are made ready for a ``PBRMesh`` whose ``static`` says its arrays do not change, which is what a tile
loader marks the meshes it reads.  A picture is held until the node's ``image`` is set.
"""
from __future__ import annotations

import hashlib
import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any, NamedTuple, Optional

import numpy as np
from vrml import cache

from OpenGLContext.passes import webgpuscene, webgpuskin, webgpustate
from OpenGLContext.scenegraph.meshdata import geometry_arrays
from OpenGLContext.scenegraph.pbrmesh import PBRMesh

__all__ = ['Picture', 'Triangles', 'digest_of', 'prepare', 'read', 'take_picture', 'take_triangles']

#: Whether :func:`prepare` also makes the vertices a ray hit reads, which a pass that traces rays sets once it has made its ray scene.
hit_rows_wanted = False

#: The keys, in the cache of what depends on a node alone, of a picture made ready, one the pass has read, and triangles made ready.
_PICTURE, _READ, _TRIANGLES = 'webgpu.ready.picture', 'webgpu.ready.read', 'webgpu.ready.triangles'


class Picture(NamedTuple):
    """A texture node's pixels (:func:`~OpenGLContext.passes.webgpuscene.texture_texels`) and their digest."""

    texels: np.ndarray
    digest: bytes


class Triangles(NamedTuple):
    """A mesh's arrays, its packed vertices (:func:`~OpenGLContext.passes.webgpuscene.vertex_data`), its second buffer
    (:func:`~OpenGLContext.passes.webgpuscene.vertex_extras`) and the corners of its box."""

    arrays: Any
    packed: tuple[bytes, int, np.ndarray]
    extras: bytes
    corners: np.ndarray
    #: The vertices as a ray hit reads them (:func:`~OpenGLContext.passes.webgpurays.hit_vertices`), made where the pass traces rays.
    hit: Optional[np.ndarray] = None


#: Bytes from which a picture is hashed in parts, and the parts it is hashed in.  A part is hashed with the interpreter's lock released, so
#: the parts take one thread each.
PARALLEL_BYTES = 4 << 20
PARTS = 8
_pool: Optional[ThreadPoolExecutor] = None


def digest_of(texels: np.ndarray) -> bytes:
    """What names ``texels`` beside their shape.

    A picture of ``PARALLEL_BYTES`` or more is hashed in ``PARTS`` parts at once, and named by the hash of the parts' hashes; a
    4096 by 4096 picture of four channels takes 7 ms where one hash of it takes 48.
    """
    global _pool
    flat = np.ascontiguousarray(texels).reshape(-1).view(np.uint8)
    if flat.nbytes < PARALLEL_BYTES:
        return hashlib.blake2b(flat, digest_size=16).digest()
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=min(PARTS, os.cpu_count() or 1), thread_name_prefix='texel-digest')
    step = -(-flat.nbytes // PARTS)
    parts = _pool.map(lambda start: hashlib.blake2b(flat[start:start + step], digest_size=16).digest(), range(0, flat.nbytes, step))
    return hashlib.blake2b(b''.join(parts), digest_size=16).digest()


def prepare(shape: Any) -> None:
    """Make ready what the pass will read of ``shape``.  Any thread may call it, while no other thread is drawing ``shape``."""
    geometry = getattr(shape, 'geometry', None)
    if (isinstance(geometry, PBRMesh) and geometry.static and not webgpuskin.is_skinned(geometry)
            and webgpustate.fog_depths_of(geometry) is None and cache.CACHE.getData(geometry, _TRIANGLES) is None):
        arrays = geometry_arrays(geometry)
        if arrays is not None:
            from OpenGLContext.passes import webgpurays  # noqa: PLC0415 webgpurays names this module's switch

            packed = webgpuscene.vertex_data(arrays)
            made = Triangles(arrays, packed, webgpuscene.vertex_extras(arrays, None, False),
                             webgpuscene.box_corners(arrays.attributes['POSITION']),
                             webgpurays.hit_vertices(arrays, packed) if hit_rows_wanted else None)
            cache.CACHE.holder(geometry, made, _TRIANGLES)
    for node in _textures(getattr(shape, 'appearance', None)):
        if cache.CACHE.getData(node, _READ) or cache.CACHE.getData(node, _PICTURE) is not None:
            continue
        texels = webgpuscene.texture_texels(node)
        if texels is not None:
            cache.CACHE.holder(node, Picture(texels, digest_of(texels)), _PICTURE).depend(node, 'image')


def _textures(appearance: Any) -> Iterator[Any]:
    """The texture nodes of ``appearance`` and of its material's maps that hold a picture."""
    material = getattr(appearance, 'material', None)
    for node in (*(getattr(material, 'textures', None) or {}).values(), getattr(appearance, 'texture', None)):
        # A map the GL pass alone decodes is not read.
        if node and not getattr(node, 'directional', False) and getattr(node, 'image', None) is not None:
            yield node


def _take(node: Any, key: str) -> Any:
    holder = cache.CACHE.getHolder(node, key)
    if holder is None:
        return None
    found = holder.data
    if found is not None:
        holder.clear()
    return found


def take_picture(node: Any) -> Optional[Picture]:
    """The picture made ready for ``node``'s image as it is now; None where there is none."""
    found: Optional[Picture] = _take(node, _PICTURE)
    return found


def take_triangles(geometry: Any) -> Optional[Triangles]:
    """The triangles made ready for ``geometry``; None where there are none."""
    found: Optional[Triangles] = _take(geometry, _TRIANGLES)
    return found


def read(node: Any) -> None:
    """Say that the pass has read ``node``'s picture, which :func:`prepare` then leaves until its ``image`` is set."""
    cache.CACHE.holder(node, True, _READ).depend(node, 'image')
