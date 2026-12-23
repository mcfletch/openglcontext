"""Scenes of planar mirrors the WebGPU parity tests draw on both desktop GL and WebGPU.

A mirror is a flat mesh whose material carries a :class:`~OpenGLContext.scenegraph.reflector.PlanarReflector`.  The scenes are
a room seen from one corner: coloured shapes before a mirror, so that what is reflected is a picture with edges that an
error in the mirrored camera, the crop or the tile moves.  Each draws the planner's reflections the same frames on both APIs.
"""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.reflector import PlanarReflector

SIZE = (96, 96)


def sheet(width, height):
    """A rectangle in the x y plane facing +z, two triangles, with its own normals and no texture coordinates."""
    x, y = width / 2.0, height / 2.0
    return basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-x, -y, 0), (x, -y, 0), (x, y, 0), (-x, y, 0)]), coordIndex=[0, 1, 2, 3, -1], solid=False)


def mirror_material(reflector=None, base=(0.9, 0.9, 0.95), metallic=1.0, roughness=0.0, **fields):
    return basenodes.PhysicalMaterial(baseColor=base, metallic=metallic, roughness=roughness, reflector=reflector or PlanarReflector(interval=1), **fields)


def mirror(place=(0, 0, 0), size=(6.0, 4.0), rotation=(0, 1, 0, 0), reflector=None, **material):
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=mirror_material(reflector, **material)), geometry=sheet(*size))
    return basenodes.Transform(translation=place, rotation=rotation, children=[shape])


def slab_mirror(place=(0, 0, 0), size=(6.0, 4.0), depth=0.006):
    """A mirror modelled as a closed slab ``depth`` thick, as a document's mirror is: front, back and edges, each face with its own
    corners and normal, whose faces cancel."""
    x, y, z = size[0] / 2.0, size[1] / 2.0, depth / 2.0
    corners = [(-x, -y, z), (x, -y, z), (x, y, z), (-x, y, z), (-x, -y, -z), (x, -y, -z), (x, y, -z), (-x, y, -z)]
    quads = [((0, 1, 2, 3), (0, 0, 1)), ((5, 4, 7, 6), (0, 0, -1)), ((4, 5, 1, 0), (0, -1, 0)), ((6, 7, 3, 2), (0, 1, 0)),
             ((7, 4, 0, 3), (-1, 0, 0)), ((5, 6, 2, 1), (1, 0, 0))]
    points = np.array([corners[index] for quad, _normal in quads for index in quad], 'f')
    normals = np.array([normal for _quad, normal in quads for _corner in range(4)], 'f')
    indices = np.array([4 * face + corner for face in range(len(quads)) for corner in (0, 1, 2, 0, 2, 3)], np.uint32)
    geometry = PBRMesh(positions=points, normals=normals, indices=indices)
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=mirror_material()), geometry=geometry)
    return basenodes.Transform(translation=place, children=[shape])


def ball(place, colour, radius=0.7):
    material = basenodes.PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.6)
    return basenodes.Transform(translation=place, children=[
        basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=basenodes.Sphere(radius=radius))])


def crate(place, colour, size=(1.0, 1.0, 1.0)):
    material = basenodes.PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.6)
    return basenodes.Transform(translation=place, children=[
        basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=basenodes.Box(size=size))])


def room(camera=((0, 0.5, 7.0), (0, 1, 0, 0))):
    """A sun, a camera, and three shapes before the origin: red to the left, green in front, blue to the right and behind."""
    position, orientation = camera
    return [
        basenodes.Viewpoint(position=position, orientation=orientation, fieldOfView=0.9),
        basenodes.DirectionalLight(direction=(-0.4, -1, -0.6), intensity=1.0),
        ball((-1.6, -0.9, 2.0), (0.9, 0.15, 0.1)),
        crate((0.2, -1.2, 3.0), (0.1, 0.8, 0.2)),
        ball((1.8, -0.7, 1.0), (0.15, 0.3, 0.95)),
    ]


def a_mirror_on_the_wall():
    return [*room(), mirror((0, 0.3, -1.0))]


def a_slab_mirror_on_the_wall():
    return [*room(), slab_mirror((0, 0.3, -1.0))]


def a_mirror_seen_from_the_side():
    return [*room(((3.0, 0.5, 6.0), (0, 1, 0, 0.35))), mirror((0, 0.3, -1.0))]


def a_mirror_that_replaces_the_surface():
    return [*room(), mirror((0, 0.3, -1.0), reflector=PlanarReflector(interval=1, replace=True))]


def a_dim_mirror():
    return [*room(), mirror((0, 0.3, -1.0), reflector=PlanarReflector(interval=1, reflectance=0.5))]


def a_rough_mirror():
    return [*room(), mirror((0, 0.3, -1.0), reflector=PlanarReflector(interval=1), metallic=0.0, roughness=0.4, base=(0.8, 0.8, 0.85))]


def a_mirror_too_rough_to_reflect():
    return [*room(), mirror((0, 0.3, -1.0), reflector=PlanarReflector(interval=1), metallic=0.0, roughness=0.9)]


def a_polished_floor():
    floor = mirror((0, -1.6, 2.0), size=(10.0, 8.0), rotation=(1, 0, 0, -1.5708), metallic=0.0, roughness=0.05, base=(0.1, 0.1, 0.12))
    return [*room(), floor]


def a_mirror_at_half_scale():
    return [*room(), mirror((0, 0.3, -1.0), reflector=PlanarReflector(interval=1, scale=0.25))]


def a_mirror_with_distortion():
    from PIL import Image

    wave = np.zeros((16, 16, 3), np.uint8)
    wave[..., 0] = 128 + (np.sin(np.arange(16) * 0.8) * 40).astype(np.uint8)[None, :]
    wave[..., 1] = 128 + (np.cos(np.arange(16) * 0.8) * 40).astype(np.uint8)[:, None]
    wave[..., 2] = 255
    picture = Image.fromarray(wave)
    picture.info['url'] = 'memory:webgpu-parity-mirror-normals'
    texture = basenodes.ImageTexture()
    texture.setImage(picture)
    return [*room(), mirror((0, 0.3, -1.0), reflector=PlanarReflector(interval=1, distortion=0.3), normalTexture=texture)]


def two_mirrors_in_one_plane():
    shared = PlanarReflector(interval=1)
    return [*room(), mirror((-1.8, 0.3, -1.0), size=(3.4, 4.0), reflector=shared), mirror((1.8, 0.3, -1.0), size=(3.4, 4.0), reflector=shared)]


def two_mirrors_facing_each_other():
    """The mirror behind the camera and the one ahead reflect one another: a chain of reflections."""
    return [*room(), mirror((0, 0.3, -1.0), size=(5.0, 4.0)), mirror((0, 0.3, 8.5), size=(5.0, 4.0), rotation=(0, 1, 0, 3.14159))]


def two_mirrors_in_a_corner():
    """Two mirrors at a right angle: each shows the other, so the reflection of one holds the reflection of the second."""
    return [*room(), mirror((0, 0.3, -1.0), size=(4.0, 4.0)), mirror((-2.0, 0.3, 1.0), size=(4.0, 4.0), rotation=(0, 1, 0, 1.5708))]


def a_mirror_showing_shadows():
    """A floor under the shapes, which shade it: the reflection of the floor holds the shadows the main view has."""
    return [*room(), mirror((0, 0.3, -1.0)), crate((0, -2.1, 2.0), (0.7, 0.7, 0.7), size=(9.0, 0.2, 9.0))]


def a_mirror_in_fog():
    """The fog fades the shapes in the reflection by their distance from the mirrored camera, as it fades the room by their distance from the viewer."""
    return [*room(), mirror((0, 0.3, -1.0)), basenodes.Fog(color=(0.6, 0.7, 0.9), visibilityRange=14.0)]


def a_mirror_with_a_ball_in_front_of_it():
    return [*room(), mirror((0, 0.3, -1.0)), ball((0, 0.2, -0.2), (0.9, 0.8, 0.1), radius=0.6)]


def a_mirror_a_zone_switches_off():
    """A zone round the camera names no mirror: a camera wholly inside it draws no reflection of any mirror it does not name."""
    zone = basenodes.Transform(translation=(0, 0.5, 7.0), children=[
        basenodes.Zone(size=(4.0, 4.0, 4.0), settings=[basenodes.ZoneMirrors(enabled=False)])])
    return [*room(), mirror((0, 0.3, -1.0)), zone]


def a_mirror_a_zone_names():
    target = mirror((0, 0.3, -1.0))
    zone = basenodes.Transform(translation=(0, 0.5, 7.0), children=[
        basenodes.Zone(size=(4.0, 4.0, 4.0), settings=[basenodes.ZoneMirrors(nodes=[target])])])
    return [*room(), target, zone]


def a_mirror_under_a_sky():
    """A mirror facing open space in a scene with a Background, which a mirror view does not draw: the probe fills what nothing covers."""
    sky = basenodes.Background(skyColor=[(0.1, 0.3, 0.9)], groundColor=[(0.6, 0.5, 0.2)], groundAngle=[1.5708])
    return [*room(), sky, mirror((0, 0.3, -1.0))]


SCENES = {
    'a mirror under a sky': a_mirror_under_a_sky,
    'a mirror on the wall': a_mirror_on_the_wall,
    'a mirror seen from the side': a_mirror_seen_from_the_side,
    'a mirror that replaces the surface': a_mirror_that_replaces_the_surface,
    'a dim mirror': a_dim_mirror,
    'a rough mirror': a_rough_mirror,
    'a mirror too rough to reflect': a_mirror_too_rough_to_reflect,
    'a polished floor': a_polished_floor,
    'a mirror at a quarter of the pixels': a_mirror_at_half_scale,
    'a mirror with distortion': a_mirror_with_distortion,
    'two mirrors in one plane': two_mirrors_in_one_plane,
    'two mirrors facing each other': two_mirrors_facing_each_other,
    'two mirrors in a corner': two_mirrors_in_a_corner,
    'a mirror showing shadows': a_mirror_showing_shadows,
    'a mirror in fog': a_mirror_in_fog,
    'a ball in front of a mirror': a_mirror_with_a_ball_in_front_of_it,
    'a mirror a zone switches off': a_mirror_a_zone_switches_off,
    'a mirror a zone names': a_mirror_a_zone_names,
}
#: The definition fields a scene is drawn with.  The budget is four mirror views a frame on both APIs: left to its default, the desktop's
#: strategy for the machine (one submission for many views, or a draw of the scene for each) chooses how many.
DEFINITIONS = {name: {'ibl': 'full', 'reflectionViews': 4} for name in SCENES}
