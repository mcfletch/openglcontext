"""Ending the process at once, with what it wrote flushed first.

A capture, the regression harness and a game's own bounded run end the process
from inside a GL render callback, and have to end it *now*: ``sys.exit`` raises
``SystemExit``, which the windowing event loop swallows, so the exit is
``os._exit``. That skips the interpreter's shutdown, which is where buffered
standard output and error are written and where ``atexit`` handlers run --
``coverage run`` writes its data file from one. So :func:`flush_and_exit`
saves any active coverage data and flushes both streams before the hard exit.

This module imports nothing of the engine, so a shipped game ends through it
without importing the test machinery.
"""

import contextlib
import importlib
import inspect
import logging
import os
import sys
import weakref
from collections.abc import Callable
from types import ModuleType
from typing import NoReturn

try:
    _coverage: ModuleType | None = importlib.import_module('coverage')
except ImportError:   # an optional tool: without it there is nothing to save
    _coverage = None

__all__ = ['at_exit', 'flush_and_exit', 'forget']

log = logging.getLogger(__name__)


class _Hook:
    """A callback :func:`at_exit` holds: a bound method weakly, anything else by reference."""

    def __init__(self, callback: Callable[[], object]) -> None:
        self._method = weakref.WeakMethod(callback) if inspect.ismethod(callback) else None
        self._function = None if self._method is not None else callback

    def callback(self) -> Callable[[], object] | None:
        """The callback, None where it was a method of an object that is gone."""
        return self._method() if self._method is not None else self._function


_HOOKS: list[_Hook] = []


def at_exit(callback: Callable[[], object]) -> None:
    """Call ``callback`` from :func:`flush_and_exit`, before the process ends; ``os._exit`` skips ``atexit``.

    A bound method is held weakly, so registering an object's own method does
    not keep the object alive, and one whose object has gone is not called.
    Registering a callback already registered changes nothing.  An exception
    from a callback is logged and the others still run.
    """
    if not any(hook.callback() == callback for hook in _HOOKS):
        _HOOKS.append(_Hook(callback))


def forget(callback: Callable[[], object]) -> None:
    """Stop calling ``callback`` at exit; nothing happens where it was not registered."""
    _HOOKS[:] = [hook for hook in _HOOKS if hook.callback() not in (None, callback)]


def flush_and_exit(code: int) -> NoReturn:
    """Save any coverage data, run the :func:`at_exit` callbacks, flush standard output and error, then exit with ``code``.

    The exit happens whatever the save or a callback raises (it is logged), and
    whether or not a stream can be flushed: one replaced by None, closed, or a
    pipe nobody reads any more.
    """
    for hook in list(_HOOKS):
        callback = hook.callback()
        if callback is None:
            continue
        try:
            callback()
        except Exception:
            log.exception('an exit hook failed')
    if _coverage is not None:
        try:
            collector = _coverage.Coverage.current()
            if collector is not None:
                collector.save()
        except Exception:
            log.exception('coverage data was not saved before the exit')
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, OSError, ValueError):
            stream.flush()
    os._exit(code)
