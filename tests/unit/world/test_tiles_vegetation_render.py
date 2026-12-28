"""Offscreen render regression for instanced vegetation on terrain.

Renders the vegetation demo and asserts many green (foliage) pixels appear over the
terrain — i.e. the scattered, instanced shrubs actually rasterized, and rasterized
whole. A shrub seated on its own centre rather than its foot is half inside the
hill, which still draws foliage — its tip — so the count has to be high enough to
tell a field of shrubs from a field of tips. The seating itself is measured, in
metres rather than in pixels, by
``tests/unit/world/test_scattered_plants_stand_on_the_ground.py``.
"""
import pytest

pytest.importorskip("glfw")

from tests.helpers.tiles_demos import assert_vegetation_renders  # noqa: E402 after the skip


def test_vegetation_renders_green_foliage(tmp_path):
    assert_vegetation_renders(tmp_path)
