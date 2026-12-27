"""The state of a render pass and the textures it reads (``passes/webgpupassstate.py``) are values the pass hands to what it encodes, and nothing the pass object keeps."""
import numpy as np
import pytest

from OpenGLContext.passes.webgpupassstate import PassReads, PassState
from OpenGLContext.testing.glcontext import api_unavailable, vulkan_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


def test_equal_states_are_one_key():
    assert {PassState(hdr=True): 'kept'}[PassState()._replace(hdr=True)] == 'kept'


@pytest.mark.parametrize('name', PassState._fields)
def test_each_part_of_a_state_makes_another_key(name):
    default = PassState()
    changed = default._replace(**{name: 2 if name == 'primed' else not getattr(default, name)})
    assert changed != default and len({changed, default}) == 2


def test_a_pass_keeps_no_state_of_the_passes_it_encodes():
    """The scene has a scatter pass, colour passes and a G-buffer pass; what they are is in no attribute of the object after them."""
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)
    with scene_context(scenes.sphere_that_scatters(), size=(48, 48), api='webgpu', ibl='off') as context:
        drawn_image(context)
        frames = {'hdr', 'traced', 'mapped', 'weathered'}
        assert not [name for name in PassState._fields if name not in frames and hasattr(context._webgpuPass, '_' + name)]


def test_a_state_of_the_frame_says_what_the_frame_is_and_what_the_caller_says_of_the_pass():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)
    with scene_context(scenes.sphere_that_scatters(), size=(48, 48), api='webgpu', ibl='off', bloom=True) as context:
        drawn_image(context)
        found = context._webgpuPass.pass_state(sighting=True)
        assert found.hdr and found.sighting and not found.traced
        assert not context._webgpuPass.pass_state(hdr=False).hdr


def test_a_run_of_stored_shapes_is_drawn_wet_where_the_weather_is_switched_on_after_it_was_first_drawn(monkeypatch):
    """The plan a run was given in dry frames is not the one the frames with weather draw it with."""
    from OpenGLContext.scenegraph import basenodes
    from tests.unit.test_webgpu_mesh_pool import field

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)

    def picture(first, then):
        weather = basenodes.Weather(wetness=1.0, puddles=1.0)
        with scene_context([weather, *field()], size=(64, 64), api='vulkan', software=True, ibl='off', weather=first) as context:
            for wet in (first, then):
                context.contextDefinition.weather = wet
                for _ in range(3):
                    image = drawn_image(context)
            return image.astype(int)

    switched, always, never = picture(False, True), picture(True, True), picture(False, False)
    assert np.abs(always - never).max() > 4
    assert np.abs(switched - always).max() <= 1


def test_the_textures_of_what_a_pass_reads_are_each_named_once():
    from types import SimpleNamespace

    probe = SimpleNamespace(irradiance='irradiance', prefilter='prefilter')
    assert PassReads('maps', 'cubes', 0).textures() == ('maps', 'cubes')
    reads = PassReads('maps', 'cubes', 0, probe=probe, atlas='atlas', mask='mask', second='mask')
    assert reads.textures() == ('maps', 'cubes', 'atlas', 'mask', 'irradiance', 'prefilter')


def test_a_glass_pass_reads_the_backdrop_and_the_opaque_pass_before_it_does_not(monkeypatch):
    from OpenGLContext.passes import devicepipelines
    from tests.unit.webgpu_scenes import sun
    from OpenGLContext.scenegraph.basenodes import Appearance, Box, Shape, Transform
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)
    read = []
    encode = devicepipelines.DevicePipelines.encode
    monkeypatch.setattr(devicepipelines.DevicePipelines, 'encode', lambda self, device, encoder, draws, slot, reads, *rest, **named: (
        read.append(([bool(each.glass) for each in draws], reads)), encode(self, device, encoder, draws, slot, reads, *rest, **named))[1])
    glass, solid = (Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, transmission=amount)) for amount in (0.9, 0.0))
    children = [sun(), Shape(geometry=Box(size=(3.0, 3.0, 0.1)), appearance=solid),
                Transform(translation=(0.0, 0.0, 1.0), children=[Shape(geometry=Box(size=(1.0, 1.0, 1.0)), appearance=glass)])]
    with scene_context(children, size=(48, 48), api='webgpu', ibl='off', transmission='full') as context:
        for _ in range(3):
            drawn_image(context)
    backdrops = {any(glazed): reads.backdrop for glazed, reads in read if glazed}
    assert backdrops[True] is not None and backdrops[False] is None
