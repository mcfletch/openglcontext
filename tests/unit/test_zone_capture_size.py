"""A zone's capture is as wide as the zone asks for: 128 texels a face unless it says otherwise."""
import pytest

from OpenGLContext.loaders.gltf import zoning
from OpenGLContext.loaders.documentvalues import DocumentValues
from OpenGLContext.passes import renderpass
from OpenGLContext.passes.zonebake import bake_zone_lights
from OpenGLContext.passes.zoneprobes import MAXIMUM_CAPTURE_SIZE, MINIMUM_CAPTURE_SIZE, capture_size
from OpenGLContext.scenegraph.basenodes import Appearance, Box, DirectionalLight, Shape, Sphere, Zone, ZoneEnvironment
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import scene_context


def test_no_request_is_the_probes_own_size():
    assert capture_size(0, 128) == 128
    assert capture_size(-4, 128) == 128


def test_a_request_is_rounded_down_to_a_power_of_two():
    assert capture_size(64, 128) == 64
    assert capture_size(100, 128) == 64
    assert capture_size(255, 128) == 128
    assert capture_size(256, 128) == 256


def test_a_request_is_held_between_the_least_and_the_most():
    assert capture_size(8, 128) == MINIMUM_CAPTURE_SIZE
    assert capture_size(4096, 128) == MAXIMUM_CAPTURE_SIZE


def test_a_zones_capture_size_is_a_field_that_defaults_to_the_probes():
    assert ZoneEnvironment().captureSize == 0
    assert ZoneEnvironment(captureSize=64).captureSize == 64


def test_a_gltf_zone_names_its_capture_size():
    environment = zoning._environment({'capture': {'position': [0, 1, 0], 'size': 64}}, DocumentValues())  # noqa: SLF001 the reader of one block
    assert environment.captureSize == 64 and tuple(environment.captureCentre) == (0.0, 1.0, 0.0)
    assert zoning._environment({'capture': True}, DocumentValues()).captureSize == 0  # noqa: SLF001 the reader of one block


def grey():
    return Appearance(material=PhysicalMaterial(baseColor=(0.55, 0.3, 0.2), metallic=0.0, roughness=0.7))


@pytest.mark.parametrize(('asked', 'drawn'), [(0, 128), (64, 64)])
def test_a_zone_is_captured_at_its_size_and_convolved_into_a_layer(asked, drawn):
    zone = Zone(size=(6.0, 4.0, 6.0), blend=0.0, settings=[ZoneEnvironment(capture=True, captureSize=asked)])
    children = [Shape(geometry=Box(size=(8.0, 0.2, 8.0)), appearance=grey()),
                Shape(geometry=Sphere(radius=1.0), appearance=grey()),
                DirectionalLight(direction=(0, -1, 0), color=(1, 1, 1), intensity=1.0), zone]
    with scene_context(children, size=(64, 64), ibl='full') as context:
        baked = bake_zone_lights(context, frames_per_zone=30)
        flat = renderpass.current_pass()
        assert flat.zoneStage.captureTarget is not None and flat.zoneStage.captureTarget.size == drawn  # noqa: SLF001 the target the capture is drawn into
    assert len(baked) == 1 and len(baked[0].irradiance) == 6
