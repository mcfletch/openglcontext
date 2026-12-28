"""The list of a drawn frame for sets of the lighting options: the passes the device records, in an order in which each reads what was written.

The device has the validation layer's synchronization checks on.
"""
import math
import pkgutil

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.device import VALIDATION_FEATURES_VARIABLE  # noqa: E402 the import skips above
from OpenGLContext.debug.passlog import PassLog  # noqa: E402 the import skips above
from OpenGLContext.passes import device as device_passes  # noqa: E402 the import skips above
from OpenGLContext.render.framelist import FrameList  # noqa: E402 the import skips above
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 the import skips above
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 the import skips above
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 the import skips above
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 the import skips above

RAYS = {'reflections': {'method': 'rays'}, 'occlusion': {'method': 'rays'}, 'shadowing': {'method': 'rays'}}
OPTIONS = {
    'none': {'shadowing': {'method': 'maps'}},
    'shadow maps and bloom': {'bloom': True, 'shadowing': {'method': 'maps'}},
    'screen space': {'bloom': True, 'reflections': {'method': 'screen'}, 'gi': {'method': 'screen'}, 'occlusion': {'method': 'screen'}, 'shadowing': {'method': 'maps'}, 'quality': {'temporalAA': 'taa'}},
    'rays': {**RAYS, 'bloom': True, 'quality': {'temporalAA': 'taau', 'renderScale': 0.5}},
    'rays, bounce light and fog': {**RAYS, 'bloom': True, 'gi': {'method': 'rays'}, 'fog': {'enabled': True}},
}


def scene():
    def box(size, at, **material):
        appearance = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.6, 0.4), roughness=0.4, **material))
        return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=appearance)])

    return [
        Viewpoint(position=(0.0, 4.0, 8.0), orientation=(1.0, 0.0, 0.0, -math.radians(20))), NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -1.0, -0.5), intensity=2.0),
        box((12.0, 0.2, 12.0), (0.0, -0.1, 0.0), metallic=1.0), box((2.0, 2.0, 2.0), (0.0, 1.0, 0.0), metallic=0.0),
        box((1.0, 1.0, 1.0), (2.0, 1.0, 1.0), metallic=0.0, transmission=0.9), box((1.0, 1.0, 1.0), (-2.0, 1.0, 1.0), metallic=0.0, transparency=0.5)]


@pytest.fixture(params=OPTIONS)
def drawn(request, monkeypatch):
    """``(pass, list, log)`` of the frame drawn last with a set of the options."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv(VALIDATION_FEATURES_VARIABLE, 'sync')
    lists, play = [], FrameList.play
    monkeypatch.setattr(FrameList, 'play', lambda self: (lists.append(self), play(self))[1])
    options = OPTIONS[request.param]
    with scene_context(scene(), size=(64, 64), api='vulkan', software=True, **options) as context:
        device = context.windowsystem.device
        if options.get('shadowing', {}).get('method') == 'rays' and not device.ray_queries:
            pytest.skip('%s offers no ray queries' % (device.description,))
        log = PassLog.attach(device)
        for _ in range(4):
            image = drawn_image(context)
        assert np.asarray(image).std() > 0
        yield context._devicePass, lists[-1], log.frame_with(len(lists[-1].passes))
        assert not device.messages


def histories(device_pass):
    """The textures a frame reads as the frame before left them: the finished colour, and which probes of the bounce light see each other."""
    held = set()
    if device_pass.screen.frame_history is not None:
        held.add(device_pass.screen.frame_history._texture)
    if device_pass.screen.traced_bounce is not None:
        held.add(device_pass.screen.traced_bounce._links)
    return held


def test_the_list_is_what_the_device_records_and_each_pass_reads_what_was_written(drawn):
    device_pass, frame, recorded = drawn
    assert [(each.kind, each.recorder) for each in recorded] == [(each.kind, each.recorder) for each in frame.passes]
    modules = {name for _finder, name, _package in pkgutil.iter_modules(device_passes.__path__)}
    assert {each.recorder.split('.')[0] for each in frame.passes} <= modules, 'a pass is not named by the module that records it'
    assert frame.carried() <= histories(device_pass), 'a pass reads a target that a later pass draws'
    lives = frame.lives()
    assert lives and all(first <= last for first, last in lives.values())
