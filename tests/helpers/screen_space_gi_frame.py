"""What more than one test module takes from ``tests/unit/passes/test_screen_space_gi_frame.py``."""

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


SIZE = 96


def room():
    """A pale plaster floor in front of a wall that glows red."""
    plaster = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.85, 0.82, 0.78), metallic=0.0, roughness=0.9))
    glow = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=0.9,
                                                          emissiveColor=(1.0, 0.05, 0.03), emissiveStrength=3.0))
    floor = basenodes.Transform(translation=(0, -0.1, 0), children=[
        basenodes.Shape(appearance=plaster, geometry=basenodes.Box(size=(10, 0.2, 10)))])
    wall = basenodes.Transform(translation=(0, 2.0, -3.0), children=[
        basenodes.Shape(appearance=glow, geometry=basenodes.Box(size=(10, 4, 0.2)))])
    look = basenodes.Viewpoint(position=(0, 3.5, 5), orientation=(1, 0, 0, -0.55))
    return [look, floor, wall]


def floor_pixels(plain):
    """The pixels that are plaster floor: lit, and not red, in the picture drawn without the option."""
    return (plain.sum(axis=2) > 90) & (plain[..., 0] - plain[..., 2] < 40)


def floor_redness(image, where):
    return float((image[..., 0] - image[..., 2])[where].mean())
