"""Whether the failures the engine tolerates are raised instead.

The render path catches what a node, an optional layer or a teardown raises,
logs it and goes on, so an application keeps its window.  The same handler in a
test hides the defect that raised.  Each of those handlers calls
:func:`reraise_if_strict` first::

    try:
        node.Render(mode=self)
    except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
        reraise_if_strict()
        self.renderFailed('opaque', node, err)

It does nothing for an application.  The pytest plugin
(:mod:`OpenGLContext.testing.plugin`) switches it on for every test, and a test
that makes something fail on purpose is marked ``tolerates_failures`` or uses
:func:`tolerating`.  Handlers of expected errors, such as a query a driver
refuses, do not call it.

The flag is one per process.  It is read only inside ``except`` blocks, so code
that raises nothing pays nothing for it.
"""
from __future__ import annotations

import contextlib
import sys
from collections.abc import Iterator

__all__ = ['reraise_if_strict', 'set_strict', 'tolerating']

_strict = False


def set_strict(strict: bool) -> bool:
    """Set whether tolerated failures are raised; the previous setting."""
    global _strict
    previous, _strict = _strict, bool(strict)
    return previous


@contextlib.contextmanager
def tolerating() -> Iterator[None]:
    """Tolerate failures, as an application does, for the body."""
    previous = set_strict(False)
    try:
        yield
    finally:
        set_strict(previous)


def reraise_if_strict() -> None:
    """Inside an ``except`` block, raise what is being handled where strict."""
    if _strict and sys.exc_info()[1] is not None:
        raise
