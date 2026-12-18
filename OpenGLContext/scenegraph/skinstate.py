"""The pose counts and compute flags of the skinned meshes of a process, held as arrays a renderer reads by slot.

A renderer that keeps hundreds of figures asks each skinned mesh whether it was posed since the last frame
(:attr:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh.skin_version`) and whether a compute shader poses it
(:attr:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh.skin_is_computed`).  Each question is a property read for each mesh,
several times a frame.  A mesh that is given a slot here writes both answers into :data:`SKIN_STATE` where they
change, which is where a pose is set, so a frame reads them for all its figures with one indexing operation.
"""
from __future__ import annotations

import weakref
from collections.abc import Sequence
from typing import Any

import numpy as np

__all__ = ['SKIN_STATE', 'SkinState']

_START = 256


class SkinState:
    """``versions[slot]`` and ``computed[slot]`` of the meshes that hold a slot.

    A slot is held for as long as its mesh lives.  The arrays are replaced where they grow, so a reader asks for them
    again with each use and does not keep them.
    """

    def __init__(self) -> None:
        self.versions = np.zeros(_START, dtype=np.int64)
        self.computed = np.zeros(_START, dtype=np.bool_)
        self._free: list[int] = []
        self._used = 0
        #: The mesh of each slot, so that a copy of a mesh (which copies its slot number) is not taken for it.
        self._owners: list[Any] = []

    def claim(self, mesh: Any) -> int:
        """A slot for ``mesh``, holding its ``skin_version`` and ``skin_is_computed`` as they are now."""
        if self._free:
            slot = self._free.pop()
            self._owners[slot] = weakref.ref(mesh)
        else:
            slot = self._used
            self._used += 1
            self._owners.append(weakref.ref(mesh))
            if slot >= len(self.versions):
                self.versions = np.concatenate([self.versions, np.zeros_like(self.versions)])
                self.computed = np.concatenate([self.computed, np.zeros_like(self.computed)])
        self.versions[slot] = mesh.skin_version
        self.computed[slot] = mesh.skin_is_computed
        # The finalizer holds the table and the slot and not the mesh.
        weakref.finalize(mesh, self._release, slot)
        return slot

    def _release(self, slot: int) -> None:
        self._owners[slot] = None
        self._free.append(slot)

    def owns(self, slot: int, mesh: Any) -> bool:
        """Whether ``slot`` is the slot of ``mesh``."""
        if slot < 0 or slot >= len(self._owners):
            return False
        held = self._owners[slot]
        return held is not None and held() is mesh

    def posed(self, mesh: Any, slot: int, version: int) -> None:
        """Record that ``mesh``, whose slot is ``slot``, has the pose count ``version``."""
        if self.owns(slot, mesh):
            self.versions[slot] = version

    def computing(self, mesh: Any, slot: int, computed: bool) -> None:
        """Record whether a compute shader poses ``mesh``, whose slot is ``slot``."""
        if self.owns(slot, mesh):
            self.computed[slot] = computed

    def slots(self, meshes: Sequence[Any]) -> np.ndarray:
        """The slots of ``meshes``, claimed where a mesh has none."""
        return np.fromiter((each.skin_slot for each in meshes), np.int64, len(meshes))

    def held(self) -> int:
        """How many slots meshes hold."""
        return self._used - len(self._free)


#: The one table of the process.
SKIN_STATE = SkinState()
