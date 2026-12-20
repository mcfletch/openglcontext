"""The native loop of the device pass (``native/render_core``), where it is installed, built for this engine and switched on.

The modules that have a native path hold :func:`load`'s answer as their ``NATIVE`` and use NumPy where it is None.
The core declares the interface it was built with as ``INTERFACE``, a number raised whenever a function of it changes
its arguments or its answer, so a core built from older sources than the engine is refused and the NumPy path taken,
rather than a call into it raising ``TypeError`` mid-frame. ``OPENGLCONTEXT_NATIVE=off`` refuses it too.
"""
from __future__ import annotations

import functools
import logging
from types import ModuleType
from typing import Any, Optional

from OpenGLContext import renderoptions

__all__ = ['INTERFACE', 'MODULE', 'checked', 'load']

log = logging.getLogger(__name__)

#: The interface of ``native/render_core`` this engine calls: the ``INTERFACE`` its ``lib.rs`` declares.
INTERFACE = 1
#: The name the core is imported by.
MODULE = 'opengl_render_core'


def checked(module: Optional[ModuleType]) -> Optional[ModuleType]:
    """``module`` where it declares :data:`INTERFACE`, else None with a warning naming what it declares."""
    if module is None:
        return None
    declared: Any = getattr(module, 'INTERFACE', None)
    if declared != INTERFACE:
        log.warning('%s at %s declares interface %r and this engine calls interface %d; the NumPy paths are used. '
                    'Build it again from native/render_core: pip install ./native/render_core',
                    MODULE, getattr(module, '__file__', '?'), declared, INTERFACE)
        return None
    return module


@functools.cache
def load() -> Optional[ModuleType]:
    """The core where it is installed, declares :data:`INTERFACE` and ``OPENGLCONTEXT_NATIVE`` is not ``off``; else None."""
    if renderoptions.env_text('OPENGLCONTEXT_NATIVE').strip().lower() == 'off':
        return None
    try:
        import opengl_render_core as module  # noqa: PLC0415 optional, built from native/render_core
    except ImportError:
        return None
    return checked(module)
