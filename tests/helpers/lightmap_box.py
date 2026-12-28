"""A box room for the lightmap tests that compare a baked picture with the room lit by its lamp: a red wall, a green wall, white elsewhere, a white cube on the floor, one lamp in the ceiling."""
from __future__ import annotations

import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

#: The room's half width and depth, and its height, in metres.
HALF = 2.0
HEIGHT = 4.0

RED = (0.75, 0.08, 0.06)
GREEN = (0.08, 0.6, 0.1)
WHITE = (0.8, 0.8, 0.8)


def face(origin, across, up, color, toward):
    """A quad from ``origin`` spanned by ``across`` and ``up``, wound to face ``toward``, as a shape that carries a lightmap."""
    origin, across, up = (np.asarray(value, dtype=np.float64) for value in (origin, across, up))
    corners = np.array([origin, origin + across, origin + across + up, origin + up])
    normal = np.cross(across, up)
    if normal @ (np.asarray(toward, dtype=np.float64) - corners.mean(axis=0)) < 0:
        corners = corners[::-1]
        normal = -normal
    normal /= np.linalg.norm(normal)
    material = PhysicalMaterial(baseColor=color, metallic=0.0, roughness=1.0)
    appearance = basenodes.Appearance(material=material)
    mesh = PBRMesh(positions=corners.astype(np.float32), normals=np.tile(normal, (4, 1)).astype(np.float32),
                   indices=np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32),
                   texcoords=np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32), appearance=appearance)
    return basenodes.Shape(geometry=mesh, appearance=appearance)


def box_room(lamp=True, cube=True):
    """``(children, receivers)``: the room's nodes, and its shapes to bake. The camera is outside the open front, looking in."""
    h, d, t = HALF, HALF, HEIGHT
    centre = (0.0, t / 2, 0.0)
    shapes = [
        face((-h, 0, -d), (2 * h, 0, 0), (0, 0, 2 * d), WHITE, centre),
        face((-h, t, -d), (2 * h, 0, 0), (0, 0, 2 * d), WHITE, centre),
        face((-h, 0, -d), (2 * h, 0, 0), (0, t, 0), WHITE, centre),
        face((-h, 0, -d), (0, 0, 2 * d), (0, t, 0), RED, centre),
        face((h, 0, -d), (0, 0, 2 * d), (0, t, 0), GREEN, centre),
    ]
    if cube:
        side = 1.2
        x0, z0 = -0.9, -0.9
        inside = (x0 + side / 2, side / 2, z0 + side / 2)
        shapes += [
            face((x0, side, z0), (side, 0, 0), (0, 0, side), WHITE, (x0 + side / 2, 3, z0 + side / 2)),
            face((x0, 0, z0 + side), (side, 0, 0), (0, side, 0), WHITE, (x0 + side / 2, side / 2, 5)),
            face((x0 + side, 0, z0), (0, 0, side), (0, side, 0), WHITE, (5, side / 2, z0 + side / 2)),
            face((x0, 0, z0), (0, 0, side), (0, side, 0), WHITE, (-5, side / 2, z0 + side / 2)),
            face((x0, 0, z0), (side, 0, 0), (0, side, 0), WHITE, (x0 + side / 2, side / 2, -5)),
        ]
        del inside
    children: list = [basenodes.NavigationInfo(headlight=False, type=['NONE']),
                      basenodes.Viewpoint(position=(0.0, 2.0, 7.5))]
    children += shapes
    if lamp:
        children.append(basenodes.PointLight(location=(0.0, t - 0.4, 0.0), color=(1.0, 0.95, 0.9), intensity=2.6,
                                             attenuation=(1.0, 0.0, 0.05), radius=40.0))
    return children, shapes
