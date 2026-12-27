"""``WebGPUPass.report()``: what a device pass has made and holds."""

import dataclasses

import pytest

from OpenGLContext.passes.renderpass import webgpu_pass
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

SIZE = (48, 48)


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def test_a_new_pass_reports_that_it_holds_nothing():
    with scene_context(scenes.sun_and_spot_shadows(), size=SIZE, api='webgpu') as context:
        report = webgpu_pass(context).report()
    assert report.stages == frozenset()
    assert (report.meshes, report.textures, report.pipelines, report.bind_groups, report.picks_in_flight, report.crowd_members) == (0, 0, 0, 0, 0, 0)


def test_a_drawn_frame_is_reported():
    with scene_context(scenes.sun_and_spot_shadows(), size=SIZE, api='webgpu') as context:
        drawn_image(context)
        report = webgpu_pass(context).report()
    assert 'shadow_maps' in report.stages
    assert report.meshes and report.pipelines and report.bind_groups and report.states
    assert not report.traced


def test_the_report_cannot_be_written():
    with scene_context(scenes.sun_and_spot_shadows(), size=SIZE, api='webgpu') as context:
        report = webgpu_pass(context).report()
    with pytest.raises(dataclasses.FrozenInstanceError):
        report.meshes = 1
