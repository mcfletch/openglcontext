"""``quality.adapt='resolution'`` on WebGPU: the frame's GPU time moves the render scale of ``taau`` as it does on GL (``test_taau_frame.py``).

The controller is :class:`~OpenGLContext.passes.dynamicresolution.DynamicResolution`; the pass stamps the start of the colour passes and the end
of the resolve with a timestamp query where the adapter has them, and gives the controller each reading with the scale its frame was drawn at.
"""
import logging

import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import webgputemporal
from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.rendersettings import merged

SPHERE = b"""<X3D version='4.0'><Scene><Shape><Appearance><Material emissiveColor='1 1 1'/></Appearance>
<Sphere radius='1.2'/></Shape></Scene></X3D>"""
WINDOW = (160, 96)
LOGGER = 'OpenGLContext.passes'


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


class CostModel:
    """A stand-in for the GPU's reading: each frame costs ``fixed`` plus ``variable`` times the square of its scale."""

    def __init__(self, fixed, variable):
        self.fixed, self.variable = fixed, variable

    def milliseconds(self, scale):
        return self.fixed + self.variable * scale ** 2


def context_of(**definition):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    return scene_context(scene, size=WINDOW, api='webgpu', ibl='off', **merged({'quality': {'temporalAA': 'taau'}}, definition))


def test_the_render_scale_settles_where_the_frame_fits_the_target(monkeypatch):
    model = CostModel(4.0, 25.0)
    sizes = []
    real_targets = webgputemporal.WebGPUTemporal.targets

    def targets(self, size, depth_format):
        sizes.append(size)
        return real_targets(self, size, depth_format)

    def timed(self, frame):
        # the reading of the frame before, as a timer gives it a frame late
        scale = float(self.driver.plan.effective_scale)
        self.driver.observe_gpu(model.milliseconds(scale), scale)

    monkeypatch.setattr(webgputemporal.WebGPUTemporal, 'targets', targets)
    monkeypatch.setattr(webgputemporal.WebGPUTemporal, 'start_timing', timed)
    with context_of(quality={'adapt': 'resolution'}) as context:
        for _ in range(120):
            drawn_image(context)
    assert sizes[0] == WINDOW
    assert sizes[-1] == (94, 56)
    assert sizes[-30:] == [(94, 56)] * 30
    widths = [size[0] for size in sizes]
    assert widths == sorted(widths, reverse=True)


def test_no_timer_is_made_where_the_scale_is_the_definitions():
    with context_of(quality={'renderScale': 0.5}) as context:
        drawn_image(context)
        assert webgpu_pass(context).screen.temporal._timer is None


def test_the_adapter_s_timestamps_are_read_and_given_to_the_controller(monkeypatch):
    seen = []
    real = webgputemporal.WebGPUTemporal.observe

    def observe(self, timer):
        before = self._readings
        real(self, timer)
        if self._readings != before:
            seen.append((timer.milliseconds, timer.tag))

    monkeypatch.setattr(webgputemporal.WebGPUTemporal, 'observe', observe)
    with context_of(quality={'adapt': 'resolution'}) as context:
        drawn_image(context)
        if webgpu_pass(context).frame_state.device.create_timer() is None:
            pytest.skip('this adapter has no timestamp queries')
        for _ in range(8):
            timer = webgpu_pass(context).screen.temporal._timer
            if timer is not None:
                timer.wait()
            drawn_image(context)
    assert seen
    assert all(milliseconds > 0.0 and 0.5 <= tag <= 1.0 for milliseconds, tag in seen)


def test_a_device_with_no_timestamp_queries_leaves_the_scale_at_render_scale_and_says_so_once(monkeypatch, caplog):
    with context_of(quality={'adapt': 'resolution', 'renderScale': 0.667}) as context:
        monkeypatch.setattr(context.windowsystem.liveDevice(), 'create_timer', lambda: None)
        with caplog.at_level(logging.INFO, logger=LOGGER):
            for _ in range(6):
                drawn_image(context)
        assert webgpu_pass(context).screen.temporal.driver.plan.effective_scale == pytest.approx(0.667)
    said = [record for record in caplog.records if 'quality.adapt is off: the device has no timestamp queries' in record.getMessage()]
    assert len(said) == 1
