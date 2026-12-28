"""The skinned meshes of a device pass: the joint palette, each pose's box, and the first joints of the figures the
static store holds."""

from __future__ import annotations

import logging
import weakref
from collections.abc import Callable
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes.device import jointpalette
from OpenGLContext.passes.device.framedraws import (Static)
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.render.device import (
    Device,
)
from OpenGLContext.passes.device import staticstore

log = logging.getLogger(__name__)



class DeviceSkin:
    """The joint palette and the posed boxes of a pass's skinned meshes, kept from frame to frame on one device."""

    def __init__(self, state: FrameState, store: staticstore.StaticStore,
        renew: Callable[[Device], DeviceSkin]) -> None:
        self.state = state
        self._store = store
        #: Makes the pass ready for a device it has not drawn on, and returns the skin of the parts it makes for it.
        self._renew = renew
        #: Each posed geometry's box and the ``skin_version`` of the pose it holds.
        self._posed_boxes: 'weakref.WeakKeyDictionary[Any, tuple[int, np.ndarray]]' = weakref.WeakKeyDictionary()
        #: The palette's :attr:`~OpenGLContext.passes.device.jointpalette.SkinPalette.stamp` the stored figures' first
        #: joints were last found under.
        self.posed_stamp = -1
        #: The joint matrices of the skinned meshes, in one buffer; made when the first is drawn.
        self.palette: Optional[jointpalette.SkinPalette] = None

    def pose_stamp(self, skin: Any) -> object:
        """A value that is the same for as long as the pose of the skinned geometry ``skin`` is: its ``skin_version``;
        None for a mesh that is not skinned.

        A pose a compute pass writes (``skin_is_computed``) is new in every frame.
        """
        if skin is None:
            return None
        return self.state.frames if skin.skin_is_computed else skin.skin_version

    def pose_stored(self) -> None:
        """Keep the static store's skinned figures posed: the poses the CPU holds placed in the palette where they
        changed, and each record's first joint that of its figure's range where the palette's ranges changed
        (:attr:`~OpenGLContext.passes.device.jointpalette.SkinPalette.stamp`).

        A pose a compute pass writes is in its range already, and a frame in which the ranges are as they were asks
        nothing of its figure.
        """
        figures = self._store.figures()
        if not len(figures):
            return
        palette = self.skin_palette()
        stamp = palette.stamp
        renew, self.posed_stamp = stamp != self.posed_stamp, stamp
        computed = figures.computed()
        # Where the ranges are as they were, the figures a compute pass poses ask nothing, and those the CPU poses are
        # looked at where their pose count is not the one their record was made for.
        chosen = range(len(figures)) if renew else np.flatnonzero(~computed & (figures.versions() != figures.posed_at))
        for index in chosen:
            entry = figures.entry(int(index))
            skin = entry.static.skin
            if computed[index]:
                entry.pose_version = self.state.frames
                base = palette.reserved_base(skin)
            else:
                entry.pose_version = skin.skin_version
                base = self.joint_base(skin)
            figures.posed_at[index] = entry.pose_version
            if base is not None:
                tail = jointpalette.joint_scope(entry.tail, base)
                if tail != entry.tail:
                    self._store.retail(entry, tail)

    @staticmethod
    def posed_boxes_of(statics: list[Static]) -> list[np.ndarray]:
        """The box of each of ``statics``' posed geometries, which share their vertices, joints and weights; kept on the
        static until the pose moves.

        The boxes whose pose has moved are made together
        (:func:`~OpenGLContext.passes.device.jointpalette.posed_corners_of`).
        """
        stale = [each for each in statics if each.posed is None or each.posed[0] != each.skin.skin_version]
        if stale:
            for each, box in zip(stale, jointpalette.posed_corners_of([each.skin for each in stale]), strict=True):
                each.posed = (each.skin.skin_version, box)
        boxes: list[np.ndarray] = []
        for each in statics:
            assert each.posed is not None
            boxes.append(each.posed[1])
        return boxes

    def posed_boxes(self, geometries: list[Any]) -> list[np.ndarray]:
        """:meth:`posed_box` of each of ``geometries``, which share their vertices, joints and weights; the boxes whose
        pose has moved are made together."""
        held = self._posed_boxes
        stale = [each for each in geometries if (found := held.get(each)) is None or found[0] != each.skin_version]
        if stale:
            for each, box in zip(stale, jointpalette.posed_corners_of(stale), strict=True):
                held[each] = (each.skin_version, box)
        return [held[each][1] for each in geometries]

    def posed_box(self, geometry: Any) -> np.ndarray:
        """The eight corners of the box that holds ``geometry`` in its pose, made again when the pose is."""
        version = geometry.skin_version
        held = self._posed_boxes.get(geometry)
        if held is None or held[0] != version:
            held = self._posed_boxes[geometry] = (version, jointpalette.posed_corners(geometry))
        return held[1]

    def skin_palette(self) -> jointpalette.SkinPalette:
        """The device's joint palette, made when the first skinned mesh is drawn."""
        # Asked for between frames as well, as a crowd does: before the first frame, and after a loss, the window
        # system's device is the next frame's.
        if self.state.device is None or self.state.device.lost is not None:
            device = self.state.context.windowsystem.liveDevice()
            if device is not None and device is not self.state.device:
                return self._renew(device).skin_palette()
        if self.palette is None:
            assert self.state.device is not None
            self.palette = jointpalette.SkinPalette(self.state.device)
        return self.palette

    def joint_base(self, geometry: Any) -> Optional[int]:
        """The first joint of ``geometry``'s range of the palette, its pose written there; None for a mesh not yet
        posed.

        The range of a mesh whose pose a compute pass writes (``Crowd``) is not written here.
        """
        if geometry.skin_is_computed:
            return self.skin_palette().reserved_base(geometry)
        pose = geometry.skin_pose()
        if pose is None:
            return None
        return self.skin_palette().place(geometry, pose[0], pose[1])
