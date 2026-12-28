"""Static meshes of the device pass held in shared buffers, so a run of them is one multi-draw.

A mesh that never changes (a ``PBRMesh`` marked ``static``, as a tile loader marks the meshes it reads, or a skinned
mesh, whose pose the vertex stage applies) is kept as a range of a page: one vertex buffer, one second vertex buffer and
one index buffer that many meshes share, and for skinned meshes a third buffer of each vertex's joints and weights
(:data:`~OpenGLContext.passes.device.jointpalette.SKIN_LAYOUT`).  A page holds skinned meshes or meshes that are not
skinned, so the runs of either draw with one set of vertex buffers. Draws of meshes on one page that bind the same maps
are then made in one call (:meth:`~OpenGLContext.render.device.RenderPassEncoder.draw_indexed_indirect_many`) on a
device whose ``multi_draw`` says it makes one.  A range is given back when the :class:`Range` is collected.  It names no
graphics API.
"""
from __future__ import annotations

import weakref
from dataclasses import dataclass
from typing import Optional

import numpy as np

from OpenGLContext.passes.device import framescene, jointpalette
from OpenGLContext.render.device import Buffer, BufferUsage, Device
from OpenGLContext.scenegraph.meshpool import RangeAllocator

__all__ = ['INDEX_PAGE', 'VERTEX_PAGE', 'DeviceMeshPool', 'Page', 'Range']

#: The vertices and indices a page holds; a mesh larger than either is drawn from buffers of its own.
VERTEX_PAGE, INDEX_PAGE = 1 << 18, 3 << 18


class Page:
    """The buffers one run of pooled meshes share: ``skin`` holds the joints and weights of a page of skinned meshes,
    and is None on any other.
    """

    def __init__(self, device: Device, skinned: bool = False) -> None:
        self.vertices: Buffer = device.create_buffer(
            BufferUsage.VERTEX, size=VERTEX_PAGE * 4 * framescene.VERTEX_FLOATS
        )
        self.extras: Buffer = device.create_buffer(
            BufferUsage.VERTEX, size=VERTEX_PAGE * framescene.EXTRAS_LAYOUT.stride
        )
        self.indices: Buffer = device.create_buffer(BufferUsage.INDEX, size=INDEX_PAGE * 4)
        # Read as storage as well, by a skinned draw of lines or points.
        self.skin: Optional[Buffer] = (device.create_buffer(BufferUsage.VERTEX | BufferUsage.STORAGE,
                                                            size=VERTEX_PAGE * jointpalette.SKIN_LAYOUT.stride)
                                       if skinned else None)
        self.vertex_ranges = RangeAllocator(VERTEX_PAGE)
        self.index_ranges = RangeAllocator(INDEX_PAGE)


@dataclass(frozen=True)
class Range:
    """Where a mesh is on its page: its vertices from ``base_vertex`` and its indices from ``first_index``."""

    page: Page
    base_vertex: int
    first_index: int


class DeviceMeshPool:
    """The pages of one device, made as meshes fill them."""

    def __init__(self, device: Device) -> None:
        self.device = device
        self.pages: list[Page] = []

    def add(self, vertices: bytes, extras: bytes, indices: np.ndarray, skin: Optional[bytes] = None) -> Optional[Range]:
        """A range holding a mesh's packed ``vertices``, ``extras`` and ``indices``, and the joints and weights ``skin``
        of a skinned mesh, given back when it is collected.

        None for a mesh too large for a page, or whose ``skin`` is not one record for each vertex.
        """
        count = len(vertices) // (4 * framescene.VERTEX_FLOATS)
        corners = np.ascontiguousarray(indices, dtype=np.uint32).ravel()
        if not count or not corners.size or count > VERTEX_PAGE or corners.size > INDEX_PAGE:
            return None
        skinned = skin is not None
        if skin is not None and len(skin) != count * jointpalette.SKIN_LAYOUT.stride:
            return None
        for page in self.pages:
            if (page.skin is not None) != skinned:
                continue
            found = self._take(page, count, corners.size)
            if found is not None:
                break
        else:
            self.pages.append(Page(self.device, skinned))
            found = self._take(self.pages[-1], count, corners.size)
            assert found is not None
        found.page.vertices.write(vertices, found.base_vertex * 4 * framescene.VERTEX_FLOATS)
        found.page.extras.write(extras, found.base_vertex * framescene.EXTRAS_LAYOUT.stride)
        found.page.indices.write(corners, found.first_index * 4)
        if found.page.skin is not None:
            assert skin is not None
            found.page.skin.write(skin, found.base_vertex * jointpalette.SKIN_LAYOUT.stride)
        weakref.finalize(found, _give_back, found.page, found.base_vertex, count, found.first_index, corners.size)
        return found

    @staticmethod
    def _take(page: Page, vertices: int, indices: int) -> Optional[Range]:
        base = page.vertex_ranges.allocate(vertices)
        if base is None:
            return None
        first = page.index_ranges.allocate(indices)
        if first is None:
            page.vertex_ranges.release(base, vertices)
            return None
        return Range(page, base, first)


def _give_back(page: Page, base: int, vertices: int, first: int, indices: int) -> None:
    page.vertex_ranges.release(base, vertices)
    page.index_ranges.release(first, indices)
