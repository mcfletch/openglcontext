"""A shape with ``shadowOnly`` is in the shadow maps and out of the frame (``Shape.shadowOnly``)."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_mesh_pool import triangle  # noqa: E402 after the skip

SIZE = (64, 64)
GREEN, RED = (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def appearance(colour):
    return basenodes.Appearance(material=PhysicalMaterial(baseColor=colour, roughness=0.9, metallic=0.0))


def stacked(shadow_only, depth=0.5):
    """A green triangle, and in front of it a red one that is ``shadow_only`` where that is asked."""
    behind = basenodes.Shape(geometry=triangle(-1.0, -1.0, 2.4), appearance=appearance(GREEN))
    front = basenodes.Shape(geometry=triangle(-1.0, -1.0, 2.4), appearance=appearance(RED), shadowOnly=shadow_only)
    return [scenes.sun(), behind, basenodes.Transform(translation=(0.0, 0.0, depth), children=[front])]


def drawn(context, frames=12):
    for _ in range(frames):
        picture = drawn_image(context)
    assert not context.windowsystem.device.messages
    return picture.astype(int)


def centre(picture):
    return picture[SIZE[1] // 2 - 4:SIZE[1] // 2 + 4, SIZE[0] // 2 - 4:SIZE[0] // 2 + 4].reshape(-1, 3).mean(axis=0)


@pytest.mark.parametrize('definition', [{}, {'reflections': {'method': 'rays'}, 'shadowing': {'method': 'rays'}}], ids=['plain', 'traced'])
def test_a_shadow_only_shape_is_not_in_the_frame(definition):
    with scene_context(stacked(True), size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        seen = centre(drawn(context))
    assert seen[1] > 60 and seen[0] < 30, seen


def test_a_shape_that_is_not_shadow_only_hides_what_is_behind_it():
    with scene_context(stacked(False), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        seen = centre(drawn(context))
    assert seen[0] > 60 and seen[1] < 30, seen


def test_a_shadow_only_shape_is_still_a_caster():
    with scene_context(stacked(True), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True) as context:
        drawn(context)
        planned = webgpu_pass(context).prepare(context)
        meshes = {id(each.mesh) for each in planned.casters}
        assert len(planned.casters) == 2 and len(meshes) == 2
