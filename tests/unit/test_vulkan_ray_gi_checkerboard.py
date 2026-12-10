"""The traced bounce light's checkerboard drawn compact: the pixels a frame traces side by side, then put in their places.

``WebGPURayGI.COMPACT`` chooses between that and a draw of the whole half-size target in which half the pixels trace.  The two give the
same samples, texel for texel, on a scene with pixels that trace, pixels the cache lights because they are far, and pixels of the sky.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpudebug, webgpuraygi  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

#: An odd half width (97), so that the last column of the compact target has a pixel to trace on one row and none on the next.
SIZE = (194, 160)


@pytest.fixture(autouse=True)
def validating(monkeypatch, built_at_once):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def block(at, size, colour):
    material = PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.9)
    return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=Appearance(material=material))])


def scene():
    """A floor, a red wall the sun lights and a back wall, looked at from 3 m: the back wall and the far floor are past the cache's 4 m."""
    return [
        Viewpoint(position=(0.0, 1.5, 3.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.4),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -0.45, 0.0), intensity=3.0),
        block((0.0, -0.1, 0.0), (12.0, 0.2, 12.0), (0.8, 0.8, 0.8)),
        block((-2.1, 2.0, 0.0), (0.2, 4.0, 12.0), (0.8, 0.05, 0.05)),
        block((0.0, 2.0, -2.1), (12.0, 4.0, 0.2), (0.8, 0.8, 0.8)),
    ]


def traced_samples(monkeypatch, compact, frames=6):
    """The bounce light's samples of the last of ``frames`` frames, the checkerboard drawn compact or whole."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setattr(webgpuraygi.WebGPURayGI, 'COMPACT', compact)
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, toneMapping='none', rayTracedGI=True, rayTracedGIFar=4.0,
                       rayTracedShadows=True, ibl='off') as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        for _ in range(frames):
            drawn_image(context)
        samples = webgpudebug.read(context, 'ray-gi.traced')
        assert not list(getattr(context.windowsystem.device, 'messages', []))
        return samples


def test_the_compact_checkerboard_traces_what_the_whole_one_does(monkeypatch):
    whole = traced_samples(monkeypatch, False)
    compact = traced_samples(monkeypatch, True)
    assert whole.shape == compact.shape == (SIZE[1] // 2, SIZE[0] // 2, 4)
    traced = whole[..., 3] > 0.5
    # Pixels that send rays, pixels the cache lights and pixels with nothing behind them are all in the view.
    assert 0.2 < traced.mean() < 0.9
    np.testing.assert_array_equal(compact, whole)


def test_the_bounce_light_builds_the_first_level_of_the_depth_pyramid_alone():
    """The bounce light reads the pyramid of the frame before at its first level, and the traced reflections read none above it."""
    from OpenGLContext.debug.passlog import PassLog

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, toneMapping='none', rayTracedGI=True, rayTracedReflections=True,
                       rayTracedShadows=True, ibl='off') as context:
        device = context.windowsystem.device
        if not device.ray_queries:
            pytest.skip('no ray queries')
        log = PassLog.attach(device)
        for _ in range(3):
            drawn_image(context)
        programs = [each.program for each in log.last_frame()]
    assert programs.count('hiz:hiz_base') == 1
    assert 'hiz:hiz_reduce' not in programs

