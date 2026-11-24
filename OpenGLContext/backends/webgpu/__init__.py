"""WebGPU: the backend object of ``api='webgpu'``.

A WebGPU context owns a wgpu device and no GL-family context, so there is no driver report
to read and no calls to make on a current context.  The device itself is
:class:`~OpenGLContext.renderapi.webgpu.device.WebGPUDevice`, which the window system makes.
"""
from __future__ import annotations

from typing import Any

from OpenGLContext.render.capabilities import DriverReport
from OpenGLContext.render.device import DeviceUnavailable

__all__ = ['WebGPUBackend']


class WebGPUBackend:
    """WebGPU through wgpu, which reaches Vulkan, Metal and Direct3D 12."""

    api = 'webgpu'

    def context_key(self) -> Any:
        """None: a WebGPU context has no GL-family context to name."""
        return None

    def read_driver(self) -> DriverReport:
        """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: WebGPU reports no GL driver strings."""
        raise DeviceUnavailable('a WebGPU context has no GL-family driver report; ask its device')

    def draws(self, encoder: Any) -> Any:
        """The draw verbs and meshes, recording into ``encoder``, a render pass; see :mod:`OpenGLContext.backends.webgpu.draws`."""
        from OpenGLContext.backends.webgpu.draws import PassDraws

        return PassDraws(encoder)
