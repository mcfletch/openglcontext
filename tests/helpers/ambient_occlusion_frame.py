"""What more than one test module takes from ``tests/unit/passes/test_ambient_occlusion_frame.py``."""

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


SIZE = 96


#: How far the room is moved towards the camera: its crease is 6 m away, where the occlusion radius is many pixels.
NEARER = 10


def room():
    """A sandstone floor under a brick wall, lit by the environment alone."""
    stone = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.75, 0.62, 0.45), roughness=0.9))
    brick = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.55, 0.25, 0.18), roughness=0.8))
    floor = basenodes.Transform(translation=(0, -1.5, -3 + NEARER), children=[
        basenodes.Shape(appearance=stone, geometry=basenodes.Box(size=(8, 0.2, 8)))])
    wall = basenodes.Transform(translation=(0, 0, -6.5 + NEARER), children=[
        basenodes.Shape(appearance=brick, geometry=basenodes.Box(size=(8, 6, 0.2)))])
    return [floor, wall]
