"""The pass of a mirror view that draws the surfaces its depth prepass drew holds the depth read-only."""
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from tests.unit import webgpu_mirror_scenes as scenes  # noqa: E402 after the skip
from tests.unit.test_webgpu_mesh_pool import triangle  # noqa: E402 after the skip

SIZE = (96, 96)


def stored_triangles():
    """Four static triangles in the mirror's view, which the static store draws in runs."""
    look = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.6, 0.9), roughness=0.9, metallic=0.0))
    return [basenodes.Transform(translation=(-1.5 + n, 0.2, 1.0), children=[basenodes.Shape(geometry=triangle(0.0, 0.0), appearance=look)])
            for n in range(4)]


def test_the_surfaces_a_mirror_views_prepass_drew_are_drawn_over_its_depth_without_writing_it(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    current = []
    drawn = []
    made = vulkan_device._VulkanFrame.render_pass
    encoded = WebGPUPass.encode

    def render_pass(self, color, depth=None, *args, **named):
        current.append(named.get('depth_read_only', False))
        return made(self, color, depth, *args, **named)

    def encode(self, device, encoder, draws, slot, maps, cubes, state, **named):
        if state.hdr and self._reading_atlas is not None and state.primed:
            drawn.append((state.primed, current[-1], any(each.prepassed for each in draws)))
        return encoded(self, device, encoder, draws, slot, maps, cubes, state, **named)

    monkeypatch.setattr(vulkan_device._VulkanFrame, 'render_pass', render_pass)
    monkeypatch.setattr(WebGPUPass, 'encode', encode)
    with scene_context([*scenes.a_mirror_on_the_wall(), *stored_triangles()], size=SIZE, api='vulkan', software=True, ibl='off', rayTracedShadows=True) as context:
        for _ in range(10):
            drawn_image(context)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        assert not context.windowsystem.device.messages
    lit = [read_only for primed, read_only, prepassed in drawn if prepassed]
    assert lit, 'no pass drew the surfaces the prepass drew'
    assert all(lit)
    assert not any(read_only for primed, read_only, prepassed in drawn if not prepassed)
