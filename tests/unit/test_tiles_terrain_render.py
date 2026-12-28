"""Offscreen render regression for the streamed 3D Tiles terrain demo.

Runs `tests/tiles_terrain.py` in a subprocess with a hidden GLFW window, captures a
frame, and asserts the terrain actually rasterized (a substantial lit region), not a
blank frame. This exercises the whole Phase-1 path end to end: tileset parse, SSE
traversal, background glTF load, GL mount, and draw.
"""
import pytest

pytest.importorskip("glfw")

from tests.helpers.tiles_demos import assert_terrain_demo_renders  # noqa: E402 after the skip


def test_terrain_demo_renders_non_blank(tmp_path):
    assert_terrain_demo_renders(tmp_path)
