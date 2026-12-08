"""The depth of the colour pass that follows a depth prepass: tested against, never written."""
import math

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.passes import webgpugbuffer  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (64, 64)


def scene():
    material = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(12.0, 0.2, 12.0)), appearance=material)]),
        Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=material)]),
    ]


def test_the_pass_that_writes_the_g_buffer_as_it_shades_holds_the_prepass_depth_read_only(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    passes = []
    made = vulkan_device._VulkanFrame.render_pass

    def recording(self, color, depth=None, *args, **named):
        passes.append((len(named.get('extra_colors', ())), named.get('depth_read_only', False)))
        return made(self, color, depth, *args, **named)

    monkeypatch.setattr(vulkan_device._VulkanFrame, 'render_pass', recording)
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off', rayTracedShadows=True) as context:
        for _ in range(3):
            drawn_image(context)
        if not context.windowsystem.device.ray_queries:
            pytest.skip('%s offers no ray queries' % (context.windowsystem.device.description,))
    lit = [read_only for extra, read_only in passes if extra == len(webgpugbuffer.FORMATS)]
    assert lit, 'no pass wrote the colour and the G-buffer together'
    assert all(lit)
