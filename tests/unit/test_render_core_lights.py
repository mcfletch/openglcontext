"""The native tile lists (``native/render_core``) are the lists the NumPy ``bin_rows`` makes."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpulights as lights
from OpenGLContext.passes import webgpuscene as scene
from tests.unit.test_webgpu_lights import AREA, lamp, perspective
from tests.unit.requirednative import native_core

core = native_core()
if not hasattr(core, 'tile_lists'):
    pytest.skip('the installed opengl_render_core has no tile_lists', allow_module_level=True)


def crowd(count, seed):
    rng = np.random.default_rng(seed)
    found = []
    for number in range(count):
        if number % 17 == 0:
            found.append(scene.LightRecord(kind=1, intensity=float(rng.uniform(0.1, 2.0))))
            continue
        found.append(lamp(float(rng.uniform(-9, 9)), float(rng.uniform(-6, 6)), float(rng.uniform(-30, 2)),
                          intensity=float(rng.uniform(0.2, 40.0)), light_range=float(rng.choice([0.0, 2.0, 5.0, 12.0]))))
    return found


@pytest.mark.parametrize('count,seed', [(3, 1), (40, 2), (400, 3)])
def test_the_native_lists_are_the_numpy_lists(monkeypatch, count, seed):
    records = crowd(count, seed)
    clip = perspective()
    monkeypatch.setattr(lights, 'NATIVE', core)
    native = lights.bin_lights(records, clip, AREA)
    monkeypatch.setattr(lights, 'NATIVE', None)
    wanted = lights.bin_lights(records, clip, AREA)
    assert np.array_equal(native.words, wanted.words) and native.dropped == wanted.dropped
    assert len(wanted.words) > native.tiles


def test_a_budget_that_leaves_lights_out_leaves_the_same_ones_out(monkeypatch):
    records, clip = crowd(300, 4), perspective()
    monkeypatch.setattr(lights, 'NATIVE', core)
    native = lights.bin_lights(records, clip, AREA, budget=6000)
    monkeypatch.setattr(lights, 'NATIVE', None)
    wanted = lights.bin_lights(records, clip, AREA, budget=6000)
    assert wanted.dropped > 0
    assert np.array_equal(native.words, wanted.words) and native.dropped == wanted.dropped


def test_a_rectangle_outside_the_grid_is_refused():
    with pytest.raises(ValueError):
        core.tile_lists(np.array([[0, 5, 0, 5]], np.int64), np.array([0], np.uint32), 4, 16)


def test_a_rectangle_that_runs_past_the_width_of_a_row_is_refused_and_does_not_wrap_into_the_next():
    with pytest.raises(ValueError):
        core.tile_lists(np.array([[0, 5, 0, 0]], np.int64), np.array([0], np.uint32), 4, 16)

