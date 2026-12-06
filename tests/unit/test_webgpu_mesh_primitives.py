"""A ``PBRMesh`` of glTF's lines and points is drawn by the device pass as the lines and points of its X3D equivalent."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.pbrmesh import LINE_LOOP, LINE_STRIP, LINES, POINTS, PBRMesh  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def primitive(mode, positions, indices=None):
    count = len(positions)
    mesh = PBRMesh(positions=np.asarray(positions, np.float32), colors=np.tile((1.0, 0.0, 0.0, 1.0), (count, 1)).astype(np.float32),
                   indices=indices, draw_mode=mode)
    return basenodes.Shape(geometry=mesh, appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), roughness=0.9, metallic=0.0)))


def red_pixels(shape):
    with scene_context([scenes.sun(), shape], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            picture = drawn_image(context)
    found = picture.astype(int)
    return int(((found[..., 0] > 120) & (found[..., 1] < 60) & (found[..., 2] < 60)).sum())


@pytest.mark.parametrize('mode, positions, indices', [
    (LINES, [(-2, -2, 0), (2, 2, 0)], None),
    (LINE_STRIP, [(-2, -2, 0), (0, 2, 0), (2, -2, 0)], None),
    (LINE_LOOP, [(-2, -2, 0), (2, -2, 0), (0, 2, 0)], None),
    (LINES, [(-2, -2, 0), (2, 2, 0), (0, 0, 0)], [0, 1]),
], ids=['lines', 'strip', 'loop', 'indexed lines'])
def test_the_lines_of_a_mesh_are_drawn(mode, positions, indices):
    assert red_pixels(primitive(mode, positions, indices)) > 20


def test_the_points_of_a_mesh_are_drawn():
    positions = [(x, y, 0) for x in (-1.5, 0.0, 1.5) for y in (-1.5, 0.0, 1.5)]
    assert red_pixels(primitive(POINTS, positions)) > 5
