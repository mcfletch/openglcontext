"""The normals of a skinned mesh whose joints scale unevenly, on an ``api='vulkan'`` context.

A normal is carried by the inverse transpose of the matrix that carries the surface, which for a rotation followed by a scale along one axis is not
the matrix itself.  A bar posed by joints that turn and then stretch it is lit as the same bar under nodes that turn and then stretch it.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

ANGLE = np.pi / 4
STRETCH = (2.0, 1.0, 1.0)


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def drawn(children):
    with scene_context(children, size=(64, 64), api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}) as context:
        for _ in range(2):
            picture = drawn_image(context)
        assert not list(getattr(context.windowsystem.device, 'messages', []))
    return picture.astype(float)


def joint(angle, stretch):
    """The row-vector matrix of a joint that turns by ``angle`` about y, which the face of the bar toward the eye is turned by, and then scales by ``stretch``."""
    cos, sin = np.cos(angle), np.sin(angle)
    turn = np.array([[cos, 0.0, -sin, 0.0], [0.0, 1.0, 0.0, 0.0], [sin, 0.0, cos, 0.0], [0.0, 0.0, 0.0, 1.0]])
    return turn @ np.diag([*stretch, 1.0])


def test_a_bar_posed_by_joints_that_turn_and_stretch_it_is_lit_as_a_bar_under_nodes_that_do():
    posed = [scenes.bar_camera(), scenes.sun(), scenes.skinned_bar([joint(ANGLE, STRETCH), joint(ANGLE, STRETCH)])]
    turned = basenodes.Transform(scale=STRETCH, children=[basenodes.Transform(rotation=(0.0, 1.0, 0.0, ANGLE), children=[scenes.skinned_bar(None)])])
    placed = [scenes.bar_camera(), scenes.sun(), turned]
    difference = np.abs(drawn(posed) - drawn(placed))
    assert difference.mean() < 1.0 and np.percentile(difference, 99) < 12.0, (difference.mean(), np.percentile(difference, 99))


def test_a_bar_posed_by_joints_that_only_turn_it_is_lit_as_before():
    posed = [scenes.bar_camera(), scenes.sun(), scenes.skinned_bar([joint(ANGLE, (1.0, 1.0, 1.0)), joint(ANGLE, (1.0, 1.0, 1.0))])]
    turned = [scenes.bar_camera(), scenes.sun(), basenodes.Transform(rotation=(0.0, 1.0, 0.0, ANGLE), children=[scenes.skinned_bar(None)])]
    difference = np.abs(drawn(posed) - drawn(turned))
    assert difference.mean() < 1.0, difference.mean()
