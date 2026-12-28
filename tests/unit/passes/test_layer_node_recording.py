"""A layer node whose draw raises as it is recorded is left out of the frame, and the rest of the scene is drawn."""
import logging

import numpy as np
import pytest

from OpenGLContext.passes.device import volumedrawer
from OpenGLContext.render.device import DeviceUnavailable
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers import webgpu_volume_scenes as scenes


@pytest.fixture(params=['vulkan', 'webgpu'])
def api(request):
    reason = api_unavailable(request.param, software=True)
    if reason:
        pytest.skip(reason)
    return request.param


def beside_a_volume():
    return [*scenes.lit(scenes.opaque((1.0, 0.2, 0.1), 2.5)), scenes.volume()]


def frames(api, children, count=2):
    with scene_context(children, size=scenes.SIZE, software=True, api=api) as context:
        return [np.array(drawn_image(context)) for _ in range(count)]


def failures(caplog):
    return [record for record in caplog.records if 'could not be drawn' in record.getMessage()]


@pytest.mark.tolerates_failures
def test_a_pipeline_that_cannot_be_made_leaves_the_node_out(api, monkeypatch, caplog):
    without = frames(api, beside_a_volume()[:-1])

    def unavailable(*_arguments):
        raise DeviceUnavailable('no translator')

    monkeypatch.setattr(volumedrawer._Program, 'pipeline', unavailable)
    with caplog.at_level(logging.ERROR):
        found = frames(api, beside_a_volume())
    assert without[0].any()
    for frame, expected in zip(found, without):
        assert np.abs(frame.astype(int) - expected.astype(int)).max() <= 1
    assert len(failures(caplog)) == 1
    assert 'no translator' in str(failures(caplog)[0].exc_info[1])


@pytest.mark.tolerates_failures
def test_compute_work_that_raises_leaves_the_node_out(api, monkeypatch, caplog):
    without = frames(api, beside_a_volume()[:-1])
    drawn = volumedrawer.VolumeDrawer.draws
    recorded = []

    def draws(self, frame, path):
        def compute(_encoder):
            raise ValueError('no cull')

        made = drawn(self, frame, path)
        for each in made:
            each.compute = compute
            each.record = lambda *_arguments: recorded.append(1)
        return made

    monkeypatch.setattr(volumedrawer.VolumeDrawer, 'draws', draws)
    with caplog.at_level(logging.ERROR):
        found = frames(api, beside_a_volume())
    for frame, expected in zip(found, without):
        assert np.abs(frame.astype(int) - expected.astype(int)).max() <= 1
    assert len(failures(caplog)) == 1
    assert not recorded, 'a draw whose compute work failed was recorded'
