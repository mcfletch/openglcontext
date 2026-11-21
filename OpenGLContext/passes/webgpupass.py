"""The render pass of a ``api='webgpu'`` context."""
from __future__ import annotations

from typing import Any

__all__ = ['WebGPUPass']


class WebGPUPass:
    """Draws a frame of a context's scene through its WebGPU device."""

    def __init__(self, context: Any) -> None:
        self.context = context

    def __call__(self, context: Any) -> bool:
        system = context.windowsystem
        device = system.device
        frame = device.begin_frame()
        with frame.render_pass(system.color, system.depth, clear=(0.0, 0.0, 0.0, 1.0)):
            pass
        device.submit(frame)
        context.presentFrame()
        return True
