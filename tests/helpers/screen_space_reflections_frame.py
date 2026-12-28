"""What more than one test module takes from ``tests/unit/passes/test_screen_space_reflections_frame.py``."""

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


SIZE = 96


def room():
    """A polished steel floor under a red-brick wall, lit by the environment alone."""
    steel = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.92), metallic=1.0, roughness=0.05))
    brick = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.75, 0.12, 0.08), roughness=0.9))
    floor = basenodes.Transform(translation=(0, -1.5, -3), children=[
        basenodes.Shape(appearance=steel, geometry=basenodes.Box(size=(12, 0.2, 12)))])
    wall = basenodes.Transform(translation=(0, 0, -6.5), children=[
        basenodes.Shape(appearance=brick, geometry=basenodes.Box(size=(12, 8, 0.2)))])
    return [floor, wall]


def room_without_an_environment():
    """:func:`room` lit by one directional light, for a context with ``ibl='off'``."""
    return room() + [basenodes.DirectionalLight(direction=(0, -0.4, -1), intensity=2.0)]


def varnished_room():
    """:func:`room` with a floor that is rough beneath a smooth clear coat."""
    scene = room()
    material = scene[0].children[0].appearance.material
    material.metallic, material.roughness, material.baseColor = 0.0, 1.0, (0.2, 0.2, 0.2)
    material.clearcoat, material.clearcoatRoughness = 1.0, 0.05
    return scene


def redness(image):
    lower = image[SIZE // 2 + 6:]
    return float((lower[..., 0] - lower[..., 2]).mean())
