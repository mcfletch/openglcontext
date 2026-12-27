#! /usr/bin/env python
"""``oglc-vrml`` -- another name for ``oglc-view``.

:mod:`OpenGLContext.bin.view` chooses the format from the source, so it opens
VRML97 worlds too. ``oglc-vrml`` says to use ``oglc-view`` and runs it. A world
that needs the fixed-function pipeline takes it from the environment::

    OPENGLCONTEXT_PROFILE=compatibility oglc-view world.wrl
"""
import sys
from typing import Any, Optional

from OpenGLContext.bin.view import main as view_main

#: What to type now.  Named here so the notice and the replacement cannot drift.
REPLACEMENT = 'oglc-view'


def main(argv: Optional[list] = None) -> Any:
    """Run ``oglc-view``, having said that is what this now is."""
    sys.stderr.write(
        "oglc-vrml is deprecated and will be removed; use %s instead "
        "(it opens every format, and a world gets the full viewer).\n"
        % REPLACEMENT)
    sys.stderr.flush()
    return view_main(argv, prog='oglc-vrml')


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    main()
