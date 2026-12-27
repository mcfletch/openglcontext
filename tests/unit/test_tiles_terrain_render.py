"""Offscreen render regression for the streamed 3D Tiles terrain demo.

Runs `tests/tiles_terrain.py` in a subprocess with a hidden GLFW window, captures a
frame, and asserts the terrain actually rasterized (a substantial lit region), not a
blank frame. This exercises the whole Phase-1 path end to end: tileset parse, SSE
traversal, background glTF load, GL mount, and draw.
"""
import os
import sys

import pytest

pytest.importorskip("glfw")

from OpenGLContext.testing.paths import tests_root
from tests.unit.viewcapture import run_to_frame
TESTS_DIR = str(tests_root(__file__))


def _render(tmp_path):
    env = dict(
        os.environ,
        OPENGLCONTEXT_BACKEND="glfw",
        OPENGLCONTEXT_PROFILE="core",
        OPENGLCONTEXT_AUTO_EXIT_FRAMES="12",
        OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR=str(tmp_path),
        OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME="terrain",
        OPENGLCONTEXT_DISABLE_FPS_DISPLAY="1",
    )
    return run_to_frame([sys.executable, os.path.join(TESTS_DIR, "tiles_terrain.py")],
                        str(tmp_path / "terrain.png"), env=env)


def test_terrain_demo_renders_non_blank(tmp_path):
    frame = _render(tmp_path)
    lit = (frame.sum(axis=2) > 40)
    fraction = lit.mean()
    # The terrain fills a large part of the lower frame; well above any stray pixel.
    assert fraction > 0.15, "terrain frame is essentially blank (%.3f lit)" % fraction
