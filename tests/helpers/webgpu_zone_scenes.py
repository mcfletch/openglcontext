"""Scenes of zones the WebGPU parity tests draw on both desktop GL and WebGPU.

A grey floor runs under two grey spheres, and a zone covers the left half of the floor and the left sphere, so that one picture
holds an object wholly inside a zone, one wholly outside and a floor that crosses the zone's edge.  The light is a dim sun, which
leaves the environment what the pictures measure.
"""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight

SIZE = (96, 96)


def grey():
    return basenodes.Appearance(material=basenodes.PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.7))


def shiny():
    return basenodes.Appearance(material=basenodes.PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.2))


def courtyard(appearance=grey):
    """A floor under two spheres, seen from above and in front, and a barely visible sun."""
    return [
        basenodes.Viewpoint(position=(0, 5.5, 8.0), orientation=(1, 0, 0, -0.55), fieldOfView=0.95),
        basenodes.Transform(translation=(0, -1.2, 0), children=[
            basenodes.Shape(geometry=basenodes.Box(size=(12.0, 0.2, 6.0)), appearance=appearance())]),
        basenodes.Transform(translation=(-2.5, 0, 0), children=[basenodes.Shape(geometry=basenodes.Sphere(radius=1.0), appearance=appearance())]),
        basenodes.Transform(translation=(2.5, 0, 0), children=[basenodes.Shape(geometry=basenodes.Sphere(radius=1.0), appearance=appearance())]),
        basenodes.DirectionalLight(direction=(0, -1, 0), color=(1, 1, 1), intensity=0.02),
    ]


def zone(*settings, place=(-3.07, 0.0, 0.0), size=(6.0, 4.0, 6.0), blend=0.0, **fields):
    return basenodes.Transform(translation=place, children=[basenodes.Zone(size=size, blend=blend, settings=list(settings), **fields)])


def a_zone_dims_the_environment():
    return [*courtyard(), zone(basenodes.ZoneEnvironment(intensity=0.1))]


def a_zone_dims_a_metal():
    return [*courtyard(shiny), zone(basenodes.ZoneEnvironment(intensity=0.2))]


def a_zone_that_fades_over_the_floor():
    return [*courtyard(), zone(basenodes.ZoneEnvironment(intensity=0.1), blend=2.0)]


def a_zone_that_is_not_enabled():
    return [*courtyard(), zone(basenodes.ZoneEnvironment(intensity=0.1, enabled=False))]


def a_sphere_zone_and_a_capsule_zone():
    sphere = basenodes.Transform(translation=(-2.5, 0, 0), children=[
        basenodes.Zone(shapeType='sphere', radius=1.4, blend=0.6, settings=[basenodes.ZoneEnvironment(intensity=0.15)])])
    capsule = basenodes.Transform(translation=(2.5, 0, 0), children=[
        basenodes.Zone(shapeType='capsule', height=2.0, radiusTop=0.9, radiusBottom=0.9, blend=0.4, settings=[basenodes.ZoneEnvironment(intensity=1.8)])])
    return [*courtyard(), sphere, capsule]


def a_cylinder_zone_and_an_ellipsoid_zone():
    cylinder = basenodes.Transform(translation=(-2.5, 0, 0), children=[
        basenodes.Zone(shapeType='cylinder', height=3.0, radiusTop=1.5, radiusBottom=1.0, blend=0.3, settings=[basenodes.ZoneEnvironment(intensity=0.1)])])
    ellipsoid = basenodes.Transform(translation=(2.5, 0, 0), scale=(1.5, 1.0, 1.0), children=[
        basenodes.Zone(shapeType='sphere', radius=1.1, blend=0.3, settings=[basenodes.ZoneEnvironment(intensity=2.0)])])
    return [*courtyard(), cylinder, ellipsoid]


def two_zones_layered_by_priority():
    """A zone over the whole left half and a smaller, higher one inside it."""
    big = zone(basenodes.ZoneEnvironment(intensity=0.1), place=(-3.0, 0, 0), size=(7.0, 4.0, 6.0), blend=0.5)
    small = zone(basenodes.ZoneEnvironment(intensity=1.5), place=(-2.5, 0, 0), size=(2.6, 4.0, 3.0), blend=0.8, priority=1)
    return [*courtyard(), big, small]


def a_zone_that_names_a_light():
    light = basenodes.PointLight(location=(-2.5, 2.5, 0), color=(1.0, 0.1, 0.1), intensity=4.0, attenuation=(1, 0, 0))
    return [*courtyard(), light, zone(basenodes.ZoneLights(lights=[light]))]


def a_light_that_no_zone_names():
    light = basenodes.PointLight(location=(-2.5, 2.5, 0), color=(1.0, 0.1, 0.1), intensity=4.0, attenuation=(1, 0, 0))
    return [*courtyard(), light]


def a_zone_that_switches_the_lights_off():
    light = basenodes.PointLight(location=(0, 3.0, 0), color=(0.2, 0.9, 0.3), intensity=4.0, attenuation=(1, 0, 0))
    return [*courtyard(), light, zone(basenodes.ZoneLights(enabled=False))]


def a_zone_that_shows_a_shape_from_inside():
    """A gold box shown only to a camera inside the zone: this camera is outside it."""
    gold = basenodes.Transform(translation=(0, 1.8, -1.5), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(1.0, 1.0, 1.0)), appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(
            baseColor=(1.0, 0.8, 0.2), metallic=1.0, roughness=0.3)))])
    return [*courtyard(), gold, zone(basenodes.ZoneVisibility(nodes=[gold], visible=True), place=(-2.5, 0, 6.0), size=(3, 3, 3))]


def a_zone_that_hides_a_shape_from_inside():
    gold = basenodes.Transform(translation=(0, 1.8, -1.5), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(1.0, 1.0, 1.0)), appearance=basenodes.Appearance(material=basenodes.PhysicalMaterial(
            baseColor=(1.0, 0.8, 0.2), metallic=1.0, roughness=0.3)))])
    return [*courtyard(), gold, zone(basenodes.ZoneVisibility(nodes=[gold], visible=False), place=(-2.5, 0, 6.0), size=(3, 3, 3))]


def a_zone_lit_by_an_image_light():
    red = ImageBasedLight(specular=[[np.full((8, 8, 3), (1.5, 0.05, 0.05), 'f4')] * 6],
                          irradianceCoefficients=[(5.0, 0.2, 0.2)] + [(0.0, 0.0, 0.0)] * 8)
    return [*courtyard(), zone(basenodes.ZoneEnvironment(light=red))]


def a_zone_that_captures_its_probe():
    """The zone is a room of four walls round the left sphere, open to a black sky, that captures the probe the sphere and its floor read."""
    walls = []
    wall, side = basenodes.Box(size=(0.2, 3.0, 4.0)), basenodes.Box(size=(4.0, 3.0, 0.2))
    for place, box in (((-4.6, 0.3, 0), wall), ((-0.4, 0.3, 0), wall), ((-2.5, 0.3, -2.1), side), ((-2.5, 0.3, 2.1), side)):
        walls.append(basenodes.Transform(translation=place, children=[basenodes.Shape(geometry=box, appearance=grey())]))
    return [*courtyard(), *walls, zone(basenodes.ZoneEnvironment(capture=True))]


def a_zone_that_captures_its_probe_in_the_shade():
    """The same room, with a low sun on its east side: the east wall shadows the floor and the west wall inside, which the capture must see
    as shadowed for the sphere to read a dim probe."""
    return [*a_zone_that_captures_its_probe(),
            basenodes.DirectionalLight(direction=(-1.0, -0.55, 0.0), color=(1, 1, 1), intensity=4.0)]


SCENES = {
    'a zone dims the environment': a_zone_dims_the_environment,
    'a zone dims a metal': a_zone_dims_a_metal,
    'a zone that fades over the floor': a_zone_that_fades_over_the_floor,
    'a zone that is not enabled': a_zone_that_is_not_enabled,
    'a sphere zone and a capsule zone': a_sphere_zone_and_a_capsule_zone,
    'a cylinder zone and an ellipsoid zone': a_cylinder_zone_and_an_ellipsoid_zone,
    'two zones layered by priority': two_zones_layered_by_priority,
    'a zone that names a light': a_zone_that_names_a_light,
    'a light that no zone names': a_light_that_no_zone_names,
    'a zone that switches the lights off': a_zone_that_switches_the_lights_off,
    'a zone that shows a shape from inside': a_zone_that_shows_a_shape_from_inside,
    'a zone that hides a shape from inside': a_zone_that_hides_a_shape_from_inside,
    'a zone lit by an image light': a_zone_lit_by_an_image_light,
    'a zone that captures its probe': a_zone_that_captures_its_probe,
    'a zone that captures its probe in the shade': a_zone_that_captures_its_probe_in_the_shade,
}
#: The definition fields a scene is drawn with; ``ibl`` is ``full`` for every one of them, since the zones scale the probe.
DEFINITIONS = {name: {'ibl': 'full'} for name in SCENES}
