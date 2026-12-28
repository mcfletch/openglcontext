"""The streamed 3D Tiles demos run to a captured frame, and what the frame has to show."""
import os
import sys

from OpenGLContext.testing.paths import tests_root
from tests.helpers.viewcapture import run_to_frame

TESTS_DIR = str(tests_root(__file__))


def _render_terrain(tmp_path):
    """The captured frame of the terrain demo."""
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


def assert_terrain_demo_renders(tmp_path):
    """Assert that the terrain demo's captured frame has ground in it."""
    frame = _render_terrain(tmp_path)
    lit = (frame.sum(axis=2) > 40)
    fraction = lit.mean()
    # The terrain fills a large part of the lower frame; well above any stray pixel.
    assert fraction > 0.15, "terrain frame is essentially blank (%.3f lit)" % fraction


def assert_vegetation_renders(tmp_path):
    """Assert that the vegetation demo's captured frame has a field of shrubs in it."""
    env = dict(
        os.environ,
        OPENGLCONTEXT_IBL="off",
        OPENGLCONTEXT_BACKEND="glfw",
        OPENGLCONTEXT_PROFILE="core",
        OPENGLCONTEXT_AUTO_EXIT_FRAMES="12",
        OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR=str(tmp_path),
        OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME="veg",
        OPENGLCONTEXT_DISABLE_FPS_DISPLAY="1",
    )
    rgb = run_to_frame([sys.executable, os.path.join(TESTS_DIR, "tiles_vegetation.py")],
                       str(tmp_path / "veg.png"), env=env)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    # Foliage: clearly green pixels (green channel dominant over red and blue).
    green = (g > 60) & (g > r + 25) & (g > b + 25)
    # 236 shrubs standing on the ground cover about 6.7k pixels of this view; the
    # same scatter sunk to its shrubs' waists covers under 2k.
    assert green.sum() > 4000, \
        "expected a field of shrubs, got %d px of foliage" % green.sum()
