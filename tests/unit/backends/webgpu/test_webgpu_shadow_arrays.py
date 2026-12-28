"""The depth arrays of the shadow maps are made again when they must be larger or finer, and kept when a light leaves or comes back."""

from types import SimpleNamespace

import pytest

from OpenGLContext.passes.device import devicepass
from OpenGLContext.testing.glcontext import webgpu_unavailable


@pytest.fixture
def parts():
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.backends.webgpu.device import WebGPUDevice

    device = WebGPUDevice.create()
    yield devicepass.DevicePass(object()), device
    device.close()


def plan(layers=0, faces=0, resolution=64, cube_resolution=32):
    return SimpleNamespace(layers=[None] * layers, faces=[None] * faces, resolution=resolution, cube_resolution=cube_resolution)


class TestTheMaps:
    def test_an_array_that_holds_the_layers_is_kept_when_there_are_fewer(self, parts):
        held, device = parts
        first = held.shadows.shadow_maps(device, plan(layers=4))
        assert held.shadows.shadow_maps(device, plan(layers=3)) is first
        assert held.shadows.shadow_maps(device, plan(layers=4)) is first

    def test_more_layers_make_a_larger_array(self, parts):
        held, device = parts
        first = held.shadows.shadow_maps(device, plan(layers=3))
        larger = held.shadows.shadow_maps(device, plan(layers=5))
        assert larger is not first and larger.layers >= 5
        assert held.shadows.shadow_maps(device, plan(layers=2)) is larger

    def test_another_resolution_makes_another_array(self, parts):
        held, device = parts
        first = held.shadows.shadow_maps(device, plan(layers=3, resolution=64))
        finer = held.shadows.shadow_maps(device, plan(layers=3, resolution=128))
        assert finer is not first and finer.width == 128
        assert held.shadows.shadow_maps(device, plan(layers=3, resolution=64)).width == 64

    def test_a_frame_with_no_maps_leaves_the_array_for_the_next(self, parts):
        held, device = parts
        first = held.shadows.shadow_maps(device, plan(layers=4))
        assert held.shadows.shadow_maps(device, plan(layers=0)) is not first
        assert held.shadows.shadow_maps(device, plan(layers=4)) is first

    def test_the_bind_groups_are_not_made_again_while_the_array_is_kept(self, parts):
        held, device = parts
        held.shadows.shadow_maps(device, plan(layers=4))
        held.recorder.groups['a group'] = object()
        held.shadows.shadow_maps(device, plan(layers=2))
        assert 'a group' in held.recorder.groups
        held.shadows.shadow_maps(device, plan(layers=6))
        assert 'a group' not in held.recorder.groups


class TestTheCubes:
    def test_an_array_that_holds_the_faces_is_kept_when_there_are_fewer(self, parts):
        held, device = parts
        first = held.shadows.shadow_cubes(device, plan(faces=12))
        assert held.shadows.shadow_cubes(device, plan(faces=6)) is first

    def test_more_faces_make_a_larger_array(self, parts):
        held, device = parts
        first = held.shadows.shadow_cubes(device, plan(faces=6))
        larger = held.shadows.shadow_cubes(device, plan(faces=12))
        assert larger is not first and larger.layers >= 12

    def test_another_resolution_makes_another_array(self, parts):
        held, device = parts
        first = held.shadows.shadow_cubes(device, plan(faces=6, cube_resolution=32))
        assert held.shadows.shadow_cubes(device, plan(faces=6, cube_resolution=64)) is not first
