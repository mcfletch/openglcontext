"""The native core for the tests that compare it with NumPy, or a skip where the engine would not use the one installed."""
from types import ModuleType

import pytest

from OpenGLContext import nativecore

__all__ = ['native_core', 'use_core']


def native_core() -> ModuleType:
    """The core :func:`OpenGLContext.nativecore.load` takes; the test, or the module being imported, is skipped where it takes none."""
    core = nativecore.load()
    if core is None:
        pytest.skip('no native core for interface %d is in use (native/render_core)' % (nativecore.INTERFACE,),
                    allow_module_level=True)
    return core


def use_core(monkeypatch: pytest.MonkeyPatch, core: object) -> None:
    """Have :func:`OpenGLContext.nativecore.load` answer ``core`` for the test: None for the NumPy paths, or a stand-in."""
    monkeypatch.setattr(nativecore, 'load', lambda: core)
