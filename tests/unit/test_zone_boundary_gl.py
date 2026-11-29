"""A surface lying on a zone's face is in the zone (GL).

A room's floor and the bottom of the zone that holds the room are the same plane. A zone with no blend decides
membership by the sign of a distance that is rounding noise on that plane, so the floor read the scene's
environment instead of the room's probe, or each fragment of it read one or the other by chance.
"""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

HALF = 36.0
HEIGHT = 10.0
#: The floor's height, a number no float holds exactly.
FLOOR = 1.65
SIZE = (160, 120)


def quad(corners, normal, material):
    appearance = basenodes.Appearance(material=material)
    mesh = PBRMesh(positions=np.array(corners, dtype=np.float32), normals=np.tile(np.array(normal, dtype=np.float32), (4, 1)),
                   indices=np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32),
                   texcoords=np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32), appearance=appearance)
    return basenodes.Shape(geometry=mesh, appearance=appearance)


def room(bottom):
    """A white floor at ``FLOOR`` under four lit walls, and a zone capturing the room whose lowest face is ``bottom`` below it."""
    glow = PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1.0, 0.6, 0.3), metallic=0.0, roughness=1.0)
    floor = PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=1.0)
    h, f, top = HALF, FLOOR, FLOOR + HEIGHT
    walls = [quad([(-h, f, z), (h, f, z), (h, top, z), (-h, top, z)][::s], (0, 0, -s), glow) for z, s in ((-h, 1), (h, -1))]
    walls += [quad([(x, f, -h), (x, f, h), (x, top, h), (x, top, -h)][::s], (-s, 0, 0), glow) for x, s in ((-h, 1), (h, -1))]
    ground = quad([(-h, f, h), (h, f, h), (h, f, -h), (-h, f, -h)], (0, 1, 0), floor)
    zone = basenodes.Transform(translation=(0, f - bottom + (HEIGHT + 1.0) / 2, 0), children=[basenodes.Zone(
        size=(2 * h + 0.2, HEIGHT + 1.0, 2 * h + 0.2), blend=0.0, settings=[basenodes.ZoneEnvironment(capture=True, intensity=1.0)])])
    return [basenodes.NavigationInfo(headlight=False, type=['NONE']),
            basenodes.Viewpoint(position=(0, FLOOR + 8.0, 20.0), orientation=(1, 0, 0, -0.7)), ground, *walls, zone]


def floor_blue(bottom):
    """The blue of the floor's middle: low where it is lit by the room's orange walls, high where it is lit by the scene's sky."""
    with scene_context(room(bottom), size=SIZE, environment={'OPENGLCONTEXT_IBL': 'full', 'OPENGLCONTEXT_TONE_MAPPING': 'none'}) as context:
        for _frame in range(12):
            image = drawn_image(context)
    patch = image[40:100, 50:110, 2].astype(float)
    return float(patch.mean()), float(patch.std())


def test_floor_on_the_zones_bottom_face_is_lit_by_the_zone():
    mean, spread = floor_blue(0.0)
    assert mean < 60 and spread < 2


def test_floor_inside_the_zone_is_lit_by_the_zone():
    mean, spread = floor_blue(0.5)
    assert mean < 60 and spread < 2
