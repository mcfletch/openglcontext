"""The device pass's messages name the API of the device that is drawing, ``webgpu`` or ``vulkan``."""
import logging
from types import SimpleNamespace

import numpy as np
import pytest
from vrml import cache

from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.shapestatics import DeviceStatics
from OpenGLContext.backends.common.passdraws import PassDraws
from OpenGLContext.character.deviceskeleton import DeviceSkeleton
from OpenGLContext.passes.device.overlayrenderer import DeviceOverlayRenderer
from OpenGLContext.passes.layerguard import FailureLog
from OpenGLContext.passes.device.devicepass import DevicePass
from OpenGLContext.passes.device.changewatch import Changes
from OpenGLContext.render.device import DeviceUnavailable, PrimitiveTopology
from OpenGLContext.scenegraph import basenodes

APIS = ('vulkan', 'webgpu')


class Context:
    """A context whose overlay is ``renderShaderOverlay``; a namespace cannot be referred to weakly, as a context is."""

    def __init__(self, renderShaderOverlay):
        self.renderShaderOverlay = renderShaderOverlay


def refuse(*args, **kwargs):
    raise RuntimeError('refused')


def device_of(api):
    """A device of ``api`` that refuses to make anything."""
    return SimpleNamespace(api=api, create_sampler=refuse, create_compute_pipeline=refuse,
                           storage_stage_limit=0)


def pass_on(api):
    """What the pass's methods under test read of it, with a device of ``api``."""
    device = device_of(api)
    return SimpleNamespace(context=SimpleNamespace(windowsystem=SimpleNamespace(device=device)), _failures=FailureLog(logging.getLogger('OpenGLContext.passes'))), device


@pytest.mark.tolerates_failures
@pytest.mark.parametrize('api', APIS)
def test_a_shape_that_cannot_be_prepared(api, caplog, monkeypatch):
    pass_, device = pass_on(api)
    pass_.context.cache = cache.Cache()
    statics = DeviceStatics(FrameState(pass_.context), None, Changes())
    monkeypatch.setattr(statics, 'complete_static', refuse)
    monkeypatch.setattr(statics, 'note_remade', lambda shape: None)
    shape = basenodes.Shape(geometry=basenodes.Box())
    with caplog.at_level(logging.ERROR, logger='OpenGLContext'):
        for _frame in range(2):
            assert statics.static_for(device, shape).kind == 'none'
    assert caplog.messages == ['the shape %r could not be prepared for %s and is left out until a field of it is set' % (shape, api)]


@pytest.mark.tolerates_failures
@pytest.mark.parametrize('api', APIS)
def test_an_overlay_that_cannot_be_drawn(api, caplog):
    pass_, _device = pass_on(api)
    context = Context(renderShaderOverlay=refuse)
    with caplog.at_level(logging.ERROR, logger='OpenGLContext'):
        DevicePass.encode_overlay(pass_, context, None, None)
    assert caplog.messages == ['the overlay could not be drawn on %s' % api]


@pytest.mark.tolerates_failures
@pytest.mark.parametrize('api', APIS)
def test_an_overlay_renderer_that_cannot_be_made(api, caplog):
    renderer = DeviceOverlayRenderer(16, device_of(api))
    with caplog.at_level(logging.WARNING, logger='OpenGLContext'):
        assert renderer._buildProgram() is False
    [message] = caplog.messages
    assert message.startswith('the %s overlay renderer layer failed' % api)


@pytest.mark.parametrize('api', APIS)
def test_a_skeleton_that_cannot_be_built(api, caplog):
    skeleton = DeviceSkeleton.__new__(DeviceSkeleton)
    skeleton.device = device_of(api)
    skeleton._pipelines, skeleton._tables, skeleton._records = {}, {}, None
    skeleton.release = lambda: None
    with caplog.at_level(logging.WARNING, logger='OpenGLContext'):
        assert skeleton._build(np.zeros(1, np.int32)) is False
    assert caplog.messages[0].startswith('%s skeleton unavailable' % api)


def test_a_topology_a_render_pass_does_not_draw_is_refused_by_no_apis_name():
    with pytest.raises(DeviceUnavailable) as caught:
        PassDraws(None).draw_arrays(PrimitiveTopology.LINE_LOOP, 0, 3)
    assert 'WebGPU' not in str(caught.value)
