"""Which WebGPU adapters can present to a window's surface.

wgpu configures a surface for an adapter without checking that the adapter can present to it.  Where it cannot
(wgpu's OpenGL backend on a Wayland window, or a GPU that is not the one driving the display), wgpu-native panics
inside ``wgpuSurfaceConfigure``, the panic cannot cross the FFI boundary, and the process aborts.  Nothing in
Python catches that, so the question is answered before the surface is configured.

``wgpu.gpu.request_adapter_sync(canvas=...)`` asks wgpu for an adapter that can render to a canvas's surface and
raises where a backend has none.  It names no adapter, so :func:`presentable_adapters` asks once for each backend
that has an adapter, with the ``WGPU_BACKEND_TYPE`` variable wgpu-py reads to pick one, and for the CPU rasteriser
and each power preference, and reads which of the enumerated adapters came back.
"""
from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Callable, Iterator, Sequence
from typing import Any, Optional

from OpenGLContext import renderoptions
from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.renderapi.webgpu import glbackend
from OpenGLContext.renderapi.webgpu.device import _info, _wgpu

log = logging.getLogger(__name__)

__all__ = ['NotPresentable', 'presentable_adapters', 'require_presentable']

_BACKEND_VARIABLE = 'WGPU_BACKEND_TYPE'
#: The variable that makes wgpu-py return the adapter it names, with no check against a canvas.
_NAME_VARIABLE = 'WGPUPY_WGPU_ADAPTER_NAME'
_POWER = ('high-performance', 'low-power')
#: Serialises the environment changes of :func:`_environment`; the variables are the process's.
_ENVIRONMENT = threading.Lock()


class NotPresentable(DeviceUnavailable):
    """The adapter chosen cannot present to the window's surface.

    ``adapter`` and ``presentable`` are descriptions; ``window`` names the window system, ``a window`` until the
    window system says.
    """

    def __init__(self, adapter: str, presentable: Sequence[str], window: str = 'a window') -> None:
        super().__init__(adapter)
        self.adapter = adapter
        self.presentable = tuple(presentable)
        self.window = window

    def __str__(self) -> str:
        if self.presentable:
            can = 'adapters that can present to it: %s.  Name one with OPENGLCONTEXT_WEBGPU_ADAPTER or the ' \
                  "definition's webgpuAdapter" % ('; '.join(self.presentable),)
        else:
            can = 'no adapter wgpu found can present to it'
        return 'the WebGPU adapter %s cannot present to a %s window; %s' % (self.adapter, self.window, can)


def describe(adapter: Any) -> str:
    """``device (adapter type, backend)``, the form the adapter choice errors list adapters in."""
    return '%s (%s, %s)' % (adapter.info.get('device'), _info(adapter, 'adapter_type'), _info(adapter, 'backend_type'))


def _identity(adapter: Any) -> tuple[str, ...]:
    """What tells one enumerated adapter from another: the backend, kind, vendor, device id and name."""
    return tuple(_info(adapter, key) for key in ('backend_type', 'adapter_type', 'vendor_id', 'device_id', 'device'))


class _QuietForcing(logging.Filter):
    """Drops wgpu-py's warning that ``WGPU_BACKEND_TYPE`` forced a backend, which every probe here would log."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not record.getMessage().startswith('Forcing backend')


@contextlib.contextmanager
def _environment(backend: str) -> Iterator[None]:
    """Run with wgpu-py asked for ``backend`` and not for an adapter by name; the variables are restored afterwards."""
    quiet = _QuietForcing()
    # wgpu-py makes its logger with a class of its own; asking for it here first would make a plain one, so it is read only once wgpu is imported.
    found = logging.Logger.manager.loggerDict.get('wgpu')
    logger = found if isinstance(found, logging.Logger) else None
    with _ENVIRONMENT, renderoptions.scoped_env({_BACKEND_VARIABLE: backend, _NAME_VARIABLE: None}):
        if logger is not None:
            logger.addFilter(quiet)
        try:
            yield
        finally:
            if logger is not None:
                logger.removeFilter(quiet)


def request_for(canvas: Any, backend: str, fallback: bool, power: str) -> Any:
    """The adapter wgpu gives for ``canvas`` on ``backend`` (a ``backend_type`` name), or None where that backend has none for it."""
    with _environment(backend):
        try:
            return glbackend.request_adapter(_wgpu(), canvas=canvas, force_fallback_adapter=fallback, power_preference=power)
        except RuntimeError as err:
            log.debug('no %s adapter can present to the surface (fallback=%s, %s): %s', backend, fallback, power, err)
            # wgpu-py keeps the error in the promise that is a local of a frame the error's traceback holds, and that
            # frame holds ``canvas``: without this the canvas context, and the native surface it owns, wait for the
            # cycle collector, which may run after GLFW has closed the display the surface is on.
            err.__traceback__ = None
            return None


def presentable_adapters(
    adapters: Sequence[Any], canvas: Any, request: Optional[Callable[[Any, str, bool, str], Any]] = None,
) -> list[Any]:
    """The ``adapters`` that can present to the surface of ``canvas``, in their order.

    ``request(canvas, backend, fallback, power)`` is :func:`request_for`; a test gives it one that answers from a table.
    """
    request = request or request_for
    wanted = {(_info(a, 'backend_type'), _info(a, 'adapter_type') == 'CPU') for a in adapters}
    found = set()
    for backend, fallback in sorted(wanted):
        for power in _POWER:
            answered = request(canvas, backend, fallback, power)
            if answered is not None:
                found.add(_identity(answered))
    return [adapter for adapter in adapters if _identity(adapter) in found]


def require_presentable(
    adapter: Any, adapters: Sequence[Any], canvas: Any, request: Optional[Callable[[Any, str, bool, str], Any]] = None,
) -> Any:
    """``adapter``, or :class:`NotPresentable` naming it and the ``adapters`` that can present to the surface of ``canvas``."""
    able = presentable_adapters(adapters, canvas, request)
    if _identity(adapter) in {_identity(a) for a in able}:
        return adapter
    raise NotPresentable(describe(adapter), [describe(a) for a in able])
