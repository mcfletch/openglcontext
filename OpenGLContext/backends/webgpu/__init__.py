"""WebGPU: the backend object of ``api='webgpu'``.

A WebGPU context owns a wgpu device and no GL-family context, so there is no driver report
to read and no calls to make on a current context.  The device itself is
:class:`~OpenGLContext.renderapi.webgpu.device.WebGPUDevice`, which this object makes.
"""
from __future__ import annotations

from collections.abc import Hashable
from typing import Any

from OpenGLContext.render.capabilities import DriverReport
from OpenGLContext.render.device import DeviceUnavailable

__all__ = ['WebGPUBackend']


class WebGPUBackend:
    """WebGPU through wgpu, which reaches Vulkan, Metal and Direct3D 12."""

    api = 'webgpu'

    #: A WebGPU context draws through a device it owns, not through calls on a current context.
    drives_current_context = False

    def context_key(self) -> Any:
        """None: a WebGPU context has no GL-family context to name."""
        return None

    def bind_context(self, handle: Hashable) -> None:
        """Nothing: a WebGPU context has no handle for the dispatch layer to route through."""

    def release_current_context(self) -> bool:
        """False: a WebGPU context is never current on a thread, so there is none to release."""
        return False

    def forget_context(self, handle: Hashable) -> None:
        """Nothing: a WebGPU context's device is closed by its window system."""

    def drawing_pass(self, context: Any, create: bool = True) -> Any:
        """The :class:`~OpenGLContext.passes.webgpupass.WebGPUPass` that draws ``context``, kept on the context and made at the first ask unless ``create`` is False."""
        if create:
            from OpenGLContext.passes.renderpass import webgpu_pass

            return webgpu_pass(context)
        return getattr(context, '_webgpuPass', None)

    def gpu_skeleton(self, mode: Any, parents: Any, joints_per_figure: int) -> Any:
        """``(skeleton, palette)`` of WGSL compute passes for the context ``mode`` is or belongs to; None where it could not be built."""
        from OpenGLContext.character.webgpuskeleton import WebGPUSkeleton

        return WebGPUSkeleton.for_context(mode, parents, joints_per_figure)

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
