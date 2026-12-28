"""What the device pass reads of a streamed shape, read before the frame that first draws it.

A shape that arrives has its pictures to decode and digest and its triangles to pack and bound, none of which
needs a device.  :func:`prepare` does that from a loader thread, which
:func:`~OpenGLContext.passes.priming.prime` hands each shape of a subtree to, and the pass takes what was made
(:func:`take_picture`, :func:`take_triangles`) in place of making it in the frame.  What is made is taken once.

A scene that was not primed (one made in ``OnInit``) has the same done by :class:`Ahead` while its first frames are
drawn: worker threads read the pictures and pack the triangles, and the frame builds the shapes whose reading has
finished.

Triangles are made ready for a ``PBRMesh`` whose ``static`` says its arrays do not change, which is what a tile
loader marks the meshes it reads.  A picture is held until the node's ``image`` is set.
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
import weakref
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import Any, NamedTuple, Optional

import numpy as np
from vrml import cache

from OpenGLContext.passes.device import rayrecords, framescene, jointpalette, statetable
from OpenGLContext.scenegraph import boundingvolume
from OpenGLContext.scenegraph.meshdata import geometry_arrays
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.strictfailures import reraise_if_strict

__all__ = ['Ahead', 'Picture', 'Triangles', 'digest_of', 'factors_of', 'prepare', 'read', 'take_picture',
           'take_triangles']

log = logging.getLogger(__name__)

#: Whether :func:`prepare` also makes the vertices a ray hit reads, which a pass that traces rays sets once it has made
#: its ray scene.
hit_rows_wanted = False

#: The keys, in the cache of what depends on a node alone, of a picture made ready, one the pass has read, and triangles
#: made ready.
_PICTURE, _READ, _TRIANGLES = 'webgpu.ready.picture', 'webgpu.ready.read', 'webgpu.ready.triangles'
#: The key of the factors a material was made ready with.
_FACTORS = 'webgpu.ready.factors'


class Picture(NamedTuple):
    """A texture node's pixels (:func:`~OpenGLContext.passes.device.framescene.texture_texels`), their digest and their
    alpha, counted.
    """

    texels: np.ndarray
    digest: bytes
    alpha: Optional[rayrecords.AlphaCounts] = None


class Triangles(NamedTuple):
    """A mesh's arrays, its packed vertices (:func:`~OpenGLContext.passes.device.framescene.vertex_data`), its second
    buffer (:func:`~OpenGLContext.passes.device.framescene.vertex_extras`) and the corners of its box."""

    arrays: Any
    packed: tuple[bytes, int, np.ndarray]
    extras: bytes
    corners: np.ndarray
    #: The vertices as a ray hit reads them (:func:`~OpenGLContext.passes.device.rayrecords.hit_vertices`), made where
    #: the pass traces rays.
    hit: Optional[np.ndarray] = None


#: Bytes from which a picture is hashed in parts, and the parts it is hashed in.  A part is hashed with the
#: interpreter's lock released, so the parts take one thread each.
PARALLEL_BYTES = 4 << 20
PARTS = 8
_pool: Optional[ThreadPoolExecutor] = None


def digest_of(texels: np.ndarray) -> bytes:
    """What names ``texels`` beside their shape.

    A picture of ``PARALLEL_BYTES`` or more is hashed in ``PARTS`` parts at once, and named by the hash of the parts'
    hashes; a 4096 by 4096 picture of four channels takes 7 ms where one hash of it takes 48.
    """
    global _pool
    flat = np.ascontiguousarray(texels).reshape(-1).view(np.uint8)
    if flat.nbytes < PARALLEL_BYTES:
        return hashlib.blake2b(flat, digest_size=16).digest()
    if _pool is None:
        _pool = ThreadPoolExecutor(max_workers=min(PARTS, os.cpu_count() or 1), thread_name_prefix='texel-digest')
    step = -(-flat.nbytes // PARTS)
    parts = _pool.map(lambda start: hashlib.blake2b(flat[start:start + step], digest_size=16).digest(),
                      range(0, flat.nbytes, step))
    return hashlib.blake2b(b''.join(parts), digest_size=16).digest()


def prepare(shape: Any) -> None:
    """Make ready what the pass will read of ``shape``.  Any thread may call it, while no other thread is drawing
    ``shape``.
    """
    geometry = getattr(shape, 'geometry', None)
    if _wants_triangles(geometry):
        made = _triangles_of(geometry)
        if made is not None:
            cache.CACHE.holder(geometry, made, _TRIANGLES)
    appearance = getattr(shape, 'appearance', None)
    if appearance:
        from OpenGLContext.passes import pbrpass  # noqa: PLC0415 the pass's module imports this one's siblings

        material = pbrpass.drawn_material(appearance, geometry)
        if isinstance(pbrpass.source_of(material), PhysicalMaterial):
            factors_of(material)
    for node in _textures(appearance):
        if _wants_picture(node):
            picture = _picture_of(node)
            if picture is not None:
                _hold_picture(node, picture)


def factors_of(material: Any) -> dict:
    """The uniform factors of ``material`` (:func:`~OpenGLContext.passes.pbrpass._material_factors`).

    A PhysicalMaterial's are made once for the node, whichever shapes draw with it, and kept until a field of it or of a
    node it holds is set; the dict is shared and is not changed.  The factors of any other kind of material are made at
    each call.
    """
    from OpenGLContext.passes import pbrpass, shapestate  # noqa: PLC0415 the pass's module imports this one's siblings

    source = pbrpass.source_of(material)
    if not isinstance(source, PhysicalMaterial):
        return pbrpass._material_factors(material)
    found: Optional[dict[Any, Any]] = cache.CACHE.getData(source, _FACTORS)
    if found is None:
        found = pbrpass._material_factors(material)
        shapestate.watch(cache.CACHE.holder(source, found, _FACTORS), source)
    return found


def _wants_triangles(geometry: Any) -> bool:
    """Whether ``geometry`` is a mesh whose triangles can be packed ahead of the frame and have not been."""
    return (isinstance(geometry, PBRMesh) and geometry.is_static and not jointpalette.is_skinned(geometry)
            and statetable.fog_depths_of(geometry) is None and cache.CACHE.getData(geometry, _TRIANGLES) is None)


def _triangles_of(geometry: Any) -> Optional[Triangles]:
    arrays = geometry_arrays(geometry)
    if arrays is None:
        return None
    from OpenGLContext.passes.device import rayrecords  # noqa: PLC0415 rayrecords names this module's switch

    packed = framescene.vertex_data(arrays)
    return Triangles(arrays, packed, framescene.vertex_extras(arrays, None, False),
                     framescene.box_corners(arrays.attributes['POSITION']),
                     rayrecords.hit_vertices(arrays, packed) if hit_rows_wanted else None)


def _is_large_mesh(geometry: Any) -> bool:
    positions = getattr(geometry, 'positions', None)
    return positions is not None and len(positions) >= LARGE_MESH


def _is_large_picture(image: Any) -> bool:
    """Whether a texture node's ``image`` has :data:`LARGE_PICTURE` texels: a PIL picture gives its width and height, an
    SFImage the words it holds (a texel each after the first three), and an image that gives neither, a compressed file,
    is taken as large."""
    size = getattr(image, 'size', None)
    if isinstance(size, tuple):
        return bool(size[0] * size[1] >= LARGE_PICTURE)
    return size is None or bool(size >= LARGE_PICTURE)


def _wants_picture(node: Any) -> bool:
    """Whether ``node``'s picture has been neither read by the pass nor made ready for it."""
    return not (cache.CACHE.getData(node, _READ) or cache.CACHE.getData(node, _PICTURE) is not None)


def _picture_of(node: Any) -> Optional[Picture]:
    texels = framescene.texture_texels(node)
    return None if texels is None else Picture(texels, digest_of(texels), rayrecords.count_alpha(texels))


def _hold_picture(node: Any, picture: Picture) -> None:
    cache.CACHE.holder(node, picture, _PICTURE).depend(node, 'image')


class _Mesh(NamedTuple):
    """What a worker makes of a mesh: its triangles, and the box that bounds the positions it was measured from."""

    triangles: Optional[Triangles]
    positions: np.ndarray
    volume: Any


def _mesh_of(geometry: Any) -> _Mesh:
    positions = geometry.positions
    volume = boundingvolume.AABoundingBox.fromPoints(positions) if positions is not None and len(positions) else None
    return _Mesh(_triangles_of(geometry), positions, volume)


class _Reading(NamedTuple):
    """The work on one node: what it reads as it was when the work was started, and what a worker thread is making of
    it.
    """

    source: Any
    work: 'Future[Any]'


#: The threads :class:`Ahead` reads pictures and packs triangles on, where the machine has that many beside the one that
#: draws.
WORKERS = 4
#: The vertices of a mesh, and the texels of a picture, from which :class:`Ahead` reads it.  A smaller one costs the
#: drawing thread as much to hand over as to read, and the workers hold the interpreter's lock for most of what they do
#: with it.
LARGE_MESH = 4096
LARGE_PICTURE = 128 * 128


class Ahead:
    """The pictures and triangles of shapes, made on worker threads while the thread that draws goes on.

    :meth:`start` gives the workers the shapes a view holds, and :meth:`ready` says whether what one shape reads has
    been made, and puts it where :func:`take_picture`, :func:`take_triangles` and the mesh's ``boundingVolume`` find it.
     The workers read the nodes and make arrays; the thread that calls :meth:`ready` writes the nodes' caches.  A node
    that was set while a worker read it is left for the frame to read.
    """

    def __init__(self, workers: int = WORKERS) -> None:
        self.workers = max(1, min(workers, (os.cpu_count() or 2) - 1))
        self._pool: Optional[ThreadPoolExecutor] = None
        #: The shapes started, each with the nodes it still waits for.
        self._shapes: 'weakref.WeakKeyDictionary[Any, list[Any]]' = weakref.WeakKeyDictionary()
        self._reading: 'weakref.WeakKeyDictionary[Any, _Reading]' = weakref.WeakKeyDictionary()

    def start(self, shapes: Iterable[Any], built: Callable[[Any], bool] = lambda geometry: False,
              seconds: Optional[float] = None) -> None:
        """Read what each of ``shapes`` not started before will ask for, of meshes of :data:`LARGE_MESH` vertices and
        pictures of :data:`LARGE_PICTURE` texels or more; ``built`` is true of a geometry whose mesh has been made
        already.

        With ``seconds``, the call ends at the first shape it starts after that long, and the next call goes on from
        there.
        """
        started = self._shapes
        until = None if seconds is None else time.perf_counter() + seconds
        for shape in shapes:
            if shape in started:
                continue
            waits = started[shape] = []
            geometry = getattr(shape, 'geometry', None)
            if geometry is not None and (geometry in self._reading or (
                    _is_large_mesh(geometry) and _wants_triangles(geometry) and not built(geometry))):
                if geometry not in self._reading:
                    self._submit(geometry, geometry.positions, _mesh_of)
                waits.append(geometry)
            for node in _textures(getattr(shape, 'appearance', None)):
                if node in self._reading or (_is_large_picture(node.image) and _wants_picture(node)):
                    if node not in self._reading:
                        self._submit(node, node.image, _picture_of)
                    waits.append(node)
            if until is not None and time.perf_counter() >= until:
                break

    def _submit(self, node: Any, source: Any, make: Callable[[Any], Any]) -> None:
        if self._pool is None:
            self._pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix='shape-prepare')
        self._reading[node] = _Reading(source, self._pool.submit(make, node))

    def ready(self, shape: Any, timeout: Optional[float]) -> bool:
        """Whether what ``shape`` reads has been made, waiting ``timeout`` seconds for it at most, and however long it
        takes where None.

        True for a shape that was not started.
        """
        waits = self._shapes.get(shape)
        if not waits:
            return True
        pending = [reading.work for node in waits if (reading := self._reading.get(node)) is not None]
        if pending and wait(pending, timeout).not_done:
            return False
        for node in waits:
            self._take_up(node)
        waits.clear()
        return True

    def _take_up(self, node: Any) -> None:
        """Put what a worker made of ``node`` where the pass takes it from."""
        reading = self._reading.pop(node, None)
        if reading is None:
            return      # another shape that reads it took it up
        try:
            made = reading.work.result()
        except Exception:  # noqa: BLE001 the frame that draws the shape does the work in its place
            reraise_if_strict()
            log.exception('%r could not be read ahead of the frame that draws it', node)
            return
        if isinstance(made, _Mesh):
            if node.positions is not made.positions:
                return
            if made.volume is not None:
                node.adopt_bounding_volume(made.positions, made.volume)
            if made.triangles is not None:
                cache.CACHE.holder(node, made.triangles, _TRIANGLES)
        elif made is not None and node.image is reading.source:
            _hold_picture(node, made)

    def close(self) -> None:
        """Drop the work not started and what was made and not taken."""
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        self._shapes = weakref.WeakKeyDictionary()
        self._reading = weakref.WeakKeyDictionary()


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
