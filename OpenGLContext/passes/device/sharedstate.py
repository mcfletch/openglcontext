"""The state the parts of a device pass share: the context, the device, the count of frames and what the frame being
drawn does.

:class:`FrameState` is held by the pass and by each of its parts.  It holds what four or more of them read, and the two
requests each
makes of the context: that it log something once (:meth:`FrameState.note`) and that it draw another frame
(:meth:`FrameState.request_redraw`).
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from OpenGLContext import renderoptions
from OpenGLContext.render.device import Device

log = logging.getLogger(__name__)


class FrameState:
    """What the parts of a device pass share."""

    __slots__ = ('context', 'device', 'frames', 'loading', 'traced', 'traced_figures', 'picking', '_noted')

    def __init__(self, context: Any) -> None:
        self.context = context
        #: The frames planned over the life of the pass.
        self.frames = 0
        self._noted: set[str] = set()
        self.new_device()

    def new_device(self) -> None:
        """Drop what belongs to one device: the count of frames and what has been logged stay."""
        self.device: Optional[Device] = None
        #: Whether the pass has yet to draw a frame with all the shapes it was given, which it builds in longer slices
        #: (:data:`~OpenGLContext.passes.device.framedraws.LOADING_SECONDS`).
        self.loading = True
        #: Whether this frame's shadows are traced (``shadowing.method`` on a device with ray queries).
        self.traced = False
        #: Whether this frame's traced shadows have the store's figures in the ray scene (``shadowing.figures``).
        self.traced_figures = False
        #: Whether the frame being planned has pointer events, so that its draws carry their paths.
        self.picking = False

    def note(self, key: str, message: str, level: int = logging.INFO) -> None:
        """Say once that something the scene asks for is not drawn."""
        if key not in self._noted:
            self._noted.add(key)
            log.log(level, message)

    def instancing_enabled(self) -> bool:
        """Whether shapes that draw alike are collapsed: the definition's ``instancing``, else
        ``OPENGLCONTEXT_INSTANCING``."""
        return renderoptions.option_flag(self.context, 'instancing')

    @staticmethod
    def instance_minimum() -> int:
        """The fewest instances worth one instanced draw: ``OPENGLCONTEXT_INSTANCE_MIN``, 4 where it is unset."""
        return int(renderoptions.env_number_once('OPENGLCONTEXT_INSTANCE_MIN', 4, integer=True))

    @property
    def keeps_targets(self) -> bool:
        """Whether the targets the frame is drawn into are copy sources, which ``DevicePass.debug_targets`` reads them
        through:
        ``OPENGLCONTEXT_DEBUG_TARGETS``."""
        return renderoptions.env_flag_once('OPENGLCONTEXT_DEBUG_TARGETS', False)

    def request_redraw(self) -> None:
        """Ask the context for another frame."""
        trigger = getattr(self.context, 'triggerRedraw', None)
        if trigger is not None:
            trigger(0)
