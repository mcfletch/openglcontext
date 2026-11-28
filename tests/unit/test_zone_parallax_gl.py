"""A zone's probe is read from where each surface is, not from where it was captured (GL).

A mirror ball stands near the walls of a room whose six walls are six colours, and the room's zone captures a
probe at its centre. Where the ball shows a wall is compared with where a mirror puts it: the wall the ray
reflected at that point of the ball reaches. Read by direction alone, the probe puts the ball's reflection
where the room's centre would see it, which is not where the ball does.
"""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

HALF = np.array([4.0, 3.0, 5.0])
CENTRE = np.array([0.0, 3.0, 0.0])
#: (axis, side, colour) of each wall.
WALLS = [(2, +1, (1.0, 0.0, 0.0)), (2, -1, (0.0, 0.0, 1.0)), (0, -1, (1.0, 1.0, 0.0)),
         (0, +1, (0.0, 1.0, 0.0)), (1, +1, (1.0, 0.0, 1.0)), (1, -1, (0.0, 1.0, 1.0))]
BALL = np.array([2.4, 0.8, 1.0])
RADIUS = 0.8
EYE = np.array([0.0, 1.7, 4.5])
SIZE = (640, 360)


def wall(axis, side, colour):
    across = [a for a in range(3) if a != axis]
    middle = CENTRE.copy()
    middle[axis] += side * HALF[axis]
    u, v = np.zeros(3), np.zeros(3)
    u[across[0]], v[across[1]] = HALF[across[0]], HALF[across[1]]
    corners = np.array([middle - u - v, middle + u - v, middle + u + v, middle - u + v])
    if np.cross(corners[1] - corners[0], corners[2] - corners[0]) @ (CENTRE - middle) < 0:
        corners = corners[::-1]
    normal = np.cross(corners[1] - corners[0], corners[2] - corners[0])
    normal /= np.linalg.norm(normal)
    material = PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=colour, metallic=0.0, roughness=1.0)
    appearance = basenodes.Appearance(material=material)
    mesh = PBRMesh(positions=corners.astype(np.float32), normals=np.tile(normal, (4, 1)).astype(np.float32),
                   indices=np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32),
                   texcoords=np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32), appearance=appearance)
    return basenodes.Shape(geometry=mesh, appearance=appearance)


def room():
    mirror = PhysicalMaterial(baseColor=(1, 1, 1), metallic=1.0, roughness=0.02)
    return [basenodes.NavigationInfo(headlight=False, type=['NONE']), basenodes.Viewpoint(position=tuple(EYE)),
            *[wall(*spec) for spec in WALLS],
            basenodes.Transform(translation=tuple(BALL), children=[basenodes.Shape(
                geometry=basenodes.Sphere(radius=RADIUS), appearance=basenodes.Appearance(material=mirror))]),
            basenodes.Transform(translation=tuple(CENTRE), children=[basenodes.Zone(
                size=tuple(2 * HALF + 0.2), blend=0.0, settings=[basenodes.ZoneEnvironment(capture=True, intensity=1.0)])])]


def mirrored_walls(width, height, from_surface):
    """The wall each pixel of the ball should show, or -1 off the ball: cast from the point on the ball, or from the room's centre."""
    focal = (height / 2.0) / np.tan(np.radians(22.5))
    rows, columns = np.mgrid[0:height, 0:width]
    ray = np.stack([(columns + 0.5 - width / 2) / focal, -(rows + 0.5 - height / 2) / focal, -np.ones((height, width))], axis=-1)
    ray /= np.linalg.norm(ray, axis=-1, keepdims=True)
    toward = EYE - BALL
    b = ray @ toward
    discriminant = b * b - (toward @ toward - RADIUS ** 2)
    on_ball = discriminant > 0
    distance = -b - np.sqrt(np.where(on_ball, discriminant, 0))
    point = EYE + ray * distance[..., None]
    normal = (point - BALL) / RADIUS
    reflected = ray - 2 * (ray * normal).sum(-1, keepdims=True) * normal
    origin = point if from_surface else np.broadcast_to(CENTRE, point.shape)
    found = np.full((height, width), -1)
    nearest = np.full((height, width), np.inf)
    for index, (axis, side, _colour) in enumerate(WALLS):
        with np.errstate(divide='ignore', invalid='ignore'):
            reach = (CENTRE[axis] + side * HALF[axis] - origin[..., axis]) / reflected[..., axis]
        closer = on_ball & (reach > 0) & (reach < nearest)
        nearest = np.where(closer, reach, nearest)
        found = np.where(closer, index, found)
    return np.where(on_ball, found, -1)


def shown_walls(image):
    colours = np.array([colour for _axis, _side, colour in WALLS])
    pixels = image.astype(float) / 255.0
    scaled = pixels / np.maximum(pixels.max(axis=-1, keepdims=True), 1e-3)
    return np.argmin(((scaled[..., None, :] - colours) ** 2).sum(-1), axis=-1), pixels.max(axis=-1)


@pytest.fixture(scope='module')
def ball():
    with scene_context(room(), size=SIZE, environment={'OPENGLCONTEXT_IBL': 'full', 'OPENGLCONTEXT_TONE_MAPPING': 'none'}) as context:
        for _frame in range(40):
            image = drawn_image(context)
    shown, level = shown_walls(np.asarray(image))
    truth = mirrored_walls(*SIZE, True)
    return shown, truth, mirrored_walls(*SIZE, False), (truth >= 0) & (level > 0.05)


def test_a_ball_near_the_walls_shows_the_wall_a_mirror_would(ball):
    shown, truth, _centre, judged = ball
    assert judged.sum() > 5000
    assert (judged & (truth == shown)).sum() / judged.sum() > 0.95


def test_the_ball_does_not_show_what_the_rooms_centre_would_see(ball):
    shown, truth, centre, judged = ball
    assert (judged & (truth != centre)).sum() > 0.2 * judged.sum()
    assert (judged & (centre == shown)).sum() < 0.8 * judged.sum()
