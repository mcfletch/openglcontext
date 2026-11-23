"""The scenes of the layer frame harness draw something on GL, and the harness reports one timing line."""
import json
import os
import subprocess
import sys

import numpy as np
import pytest

from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers import _layer_frame_harness as harness


@pytest.fixture(autouse=True)
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


@pytest.mark.parametrize('name', sorted(harness.SCENES))
def test_each_scene_draws_a_picture(name, monkeypatch):
    monkeypatch.setenv('BENCH_SIZE', '64x48')
    children, options = harness.scene_for(name)
    with scene_context(children, size=harness.size(), **options) as context:
        for _ in range(3):
            image = drawn_image(context)
    assert np.asarray(image).std() > 0.5, 'the scene draws nothing but a flat colour'


def test_a_camera_moved_about_its_start_still_sees_the_scene(monkeypatch):
    monkeypatch.setenv('BENCH_SIZE', '64x48')
    children, options = harness.scene_for('spheres')
    with scene_context(children, size=harness.size(), **options) as context:
        place = harness.moved(context)
        for index in range(3):
            place(index)
            image = drawn_image(context)
    assert np.asarray(image).std() > 0.5, 'the moved camera looks at nothing but a flat colour'


def test_the_harness_prints_one_json_line_of_timings():
    environment = {**os.environ, 'BENCH_SIZE': '64x48', 'OPENGLCONTEXT_BACKEND': os.environ.get('OPENGLCONTEXT_BACKEND', 'egl')}
    ran = subprocess.run([sys.executable, harness.__file__, 'gl', 'glass', '3'], env=environment, capture_output=True, text=True, timeout=300)
    lines = [line for line in ran.stdout.splitlines() if line.startswith('{')]
    assert len(lines) == 1, ran.stderr[-400:]
    found = json.loads(lines[0])
    assert found['api'] == 'gl' and found['scene'] == 'glass' and found['frames'] == 3
    assert found['min'] <= found['median'] and found['cpu'] > 0 and found['wait'] >= -found['cpu']
