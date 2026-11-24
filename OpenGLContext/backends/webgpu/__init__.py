"""WebGPU: the backend object of ``api='webgpu'``.

A WebGPU context owns a wgpu device and no GL-family context, so there is no driver report
to read and no calls to make on a current context.  The device itself is
:class:`~OpenGLContext.renderapi.webgpu.device.WebGPUDevice`, which this object makes.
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

    def resources(self, device: Any) -> Any:
        """The buffers, textures and samplers of ``device`` as the shared resource protocols; see :mod:`OpenGLContext.backends.webgpu.resources`."""
        from OpenGLContext.backends.webgpu.resources import WebGPUResources

        return WebGPUResources(device)

    def draws(self, encoder: Any) -> Any:
        """The draw verbs and meshes, recording into ``encoder``, a render pass; see :mod:`OpenGLContext.backends.webgpu.draws`."""
        from OpenGLContext.backends.webgpu.draws import PassDraws

        return PassDraws(encoder)

    def create_device(self, prefer: str = '') -> Any:
        """A new :class:`~OpenGLContext.renderapi.webgpu.device.WebGPUDevice` on the adapter ``prefer`` names (``hardware:vulkan``, ``software``; see
        :func:`~OpenGLContext.renderapi.webgpu.device.choose_adapter`), which ``OPENGLCONTEXT_WEBGPU_ADAPTER`` outranks; the best adapter for ``''``."""
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

        return WebGPUDevice.create(prefer=prefer)
