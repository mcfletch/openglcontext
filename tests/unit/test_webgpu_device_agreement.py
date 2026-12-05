"""A scene whose pixels come from a hash is the same picture on a GPU as on a CPU rasteriser.

A hash made of a sine of a large number (``fract(sin(dot(p, k)) * 43758.5453)``) takes its pattern from how
the device rounds the sine: a GPU and a CPU rasteriser each give a pattern of their own, and so does each vendor's GPU.  The
shaders hash with integer arithmetic, which every device and both graphics APIs compute alike.  Each case draws
the scene on the machine's GPU and on a CPU rasteriser (``scene_context(software=True)``) and skips where the machine has
no GPU for the API.
"""
import re
from pathlib import Path

import numpy as np
import pytest

import OpenGLContext
from OpenGLContext.testing.glcontext import api_unavailable, describe_gl, webgpu_unavailable
from tests.unit import test_webgpu_parity as parity
from tests.unit import webgpu_scenes as scenes
from tests.unit import webgpu_volume_scenes as volumes
from tests.unit.webgpu_picks import POINTS, picked

#: Value noise on a lattice of hashed cells, drawn as a texture coordinate.
NOISE = 'noise generators'
#: A ray that starts at a hashed place in its step: where its first sample is half opaque depends on the start.
RAY = 'volume with a maximum projection'


@pytest.fixture(autouse=True)
def the_environment_names_no_adapter(monkeypatch):
    monkeypatch.delenv('OPENGLCONTEXT_WEBGPU_ADAPTER', raising=False)


@pytest.fixture(params=['gl', 'webgpu'])
def devices(request):
    """The API, and the definition fields that draw it on the machine's GPU; skips where there is no GPU or no CPU rasteriser."""
    api = request.param
    reason = api_unavailable(api, software=True)
    if reason:
        pytest.skip(reason)
    if api == 'gl':
        found = describe_gl()
        if found is None or found.software:
            pytest.skip('desktop GL is rasterised by the CPU here: there is no GPU to compare it with')
        return api, {}
    reason = webgpu_unavailable('hardware')
    if reason:
        pytest.skip(reason)
    return api, {'webgpuAdapter': 'hardware'}


def test_a_noise_generator_draws_the_same_noise_on_a_gpu_and_a_cpu(devices):
    api, gpu = devices
    place = {'size': scenes.SIZES.get(NOISE, scenes.SIZE), **scenes.DEFINITIONS.get(NOISE, {})}
    on_gpu, errors = parity.render(api, parity.CASES[NOISE](), **place, **gpu)
    assert not errors
    on_cpu, errors = parity.render(api, parity.CASES[NOISE](), **place, software=True)
    assert not errors
    assert on_gpu.any() and on_cpu.any()
    difference = np.abs(on_gpu - on_cpu).max(axis=2)
    assert difference.max() <= 2, 'the devices drew different noise: %d pixels differ by more than 2, the mean is %.2f' % (
        (difference > 2).sum(), difference.mean())


def test_a_volume_is_picked_where_a_cpu_picks_it_whatever_the_gpu(devices):
    api, gpu = devices
    on_gpu = picked(api, volumes.SCENES[RAY](), size=volumes.SIZE, **gpu)
    on_cpu = picked(api, volumes.SCENES[RAY](), size=volumes.SIZE, software=True)
    assert any(index is not None for index, _depth in on_cpu.values()), 'the scene has something to pick'
    assert {point: on_gpu[point][0] for point in POINTS} == {point: on_cpu[point][0] for point in POINTS}


def shader_sources():
    root = Path(OpenGLContext.__file__).parent / 'shaders'
    sources = [path for path in root.iterdir() if path.suffix in ('.frag', '.vert', '.geom', '.comp', '.glsl', '.wgsl')]
    return sorted(sources + list((root / 'slang').glob('*.slang')))


@pytest.mark.parametrize('path', shader_sources(), ids=lambda path: path.name)
def test_no_shader_hashes_a_value_with_a_sine(path):
    """The fractional part of a large multiple of a sine is the device's rounding of the sine, so no two devices draw the same pattern."""
    found = [line.strip() for line in path.read_text(encoding='utf-8').splitlines() if re.search(r'\b(fract|frac)\s*\(\s*sin\s*\(', line)]
    assert not found, 'hashes a value with a sine: %s' % (found,)
