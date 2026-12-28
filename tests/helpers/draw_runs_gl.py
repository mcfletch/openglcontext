"""What more than one test module takes from ``tests/unit/passes/test_draw_runs_gl.py``."""

import numpy as np

from OpenGLContext.passes import drawruns


def drawruns_available() -> bool:
    from OpenGLContext.testing.glcontext import hidden_window
    try:
        with hidden_window('draw-runs-caps', size=(32, 32)):
            return drawruns.draw_runs_supported()
    except Exception:  # noqa: BLE001 a machine with no context cannot draw runs; the fixture skips on it
        return False


def same_picture(runs, singly):
    """Whether two frames differ by no more than the rounding of a normal matrix made in the vertex shader rather than in NumPy"""
    return bool(np.abs(runs.astype(int) - singly.astype(int)).max() <= 1)
