"""Picking."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import lettering, lit, sun
from tests.helpers.scenes.material_maps import cutout_map, mapped
from tests.helpers.scenes.transmission import glass, stripes
from tests.helpers.scenes.order_independent_transparency import veil


def shapes_of(children):
    """Every shape under ``children``, in scene order: what a pick's path ends in is one of them."""
    found = []
    for node in children:
        if getattr(node, 'geometry', None):
            found.append(node)
        found.extend(shapes_of(getattr(node, 'children', None) or []))
    return found


def pick_row():
    """A box, a sphere and a cone side by side, and a far wall behind them all."""
    wall = basenodes.Transform(translation=(0.0, 0.0, -3.0), children=[lit(basenodes.Box(size=(9.0, 6.0, 0.2)), (0.5, 0.5, 0.6))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), wall,
            basenodes.Transform(translation=(-2.2, 0, 0), children=[lit(basenodes.Box(size=(1.6, 1.6, 1.6)), (0.8, 0.2, 0.1))]),
            basenodes.Transform(translation=(0.0, 0, 0.5), children=[lit(basenodes.Sphere(radius=0.9), (0.2, 0.8, 0.2))]),
            basenodes.Transform(translation=(2.2, 0, 0), children=[lit(basenodes.Cone(bottomRadius=0.8, height=1.8), (0.2, 0.3, 0.9))])]


def pick_through_a_veil():
    """A transparent sphere in front of a box: the nearest surface is the one a pick finds."""
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            basenodes.Transform(translation=(0.0, 0, -1.0), children=[lit(basenodes.Box(size=(3.0, 3.0, 1.0)), (0.8, 0.8, 0.2))]),
            veil((0.5, 0.0, 1.0), (0.9, 0.2, 0.2), radius=1.0)]


def pick_a_pane_of_glass():
    return [*stripes(), glass(radius=1.2)]


def pick_past_a_shape_that_cannot_be_picked():
    front = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.9, 0.1, 0.1))),
        geometry=basenodes.Sphere(radius=1.2), pickable=False)
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            basenodes.Transform(translation=(0.0, 0, -1.5), children=[lit(basenodes.Box(size=(3.0, 3.0, 1.0)), (0.2, 0.7, 0.2))]),
            front]


def pick_a_cut_out():
    """Cells of a quad are cut away by its alpha mask: a pick there reaches the wall behind."""
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 1), (2, -2, 1), (2, 2, 1), (-2, 2, 1)]),
        coordIndex=[0, 1, 2, 3, -1], solid=False,
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (1, 0), (1, 1), (0, 1)]))
    behind = basenodes.Transform(translation=(0, 0, -1), children=[lit(basenodes.Box(size=(5, 5, 0.3)), (0.6, 0.6, 0.8))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), behind,
            mapped(face, {'alphaMode': 'MASK', 'alphaCutoff': 0.5}, baseTexture=cutout_map())]


def pick_many_alike():
    """Eight spheres that draw as one instanced group: each pick still finds the sphere under it."""
    return [basenodes.Viewpoint(position=(0, 0, 8), fieldOfView=1.0), sun(),
            *[basenodes.Transform(translation=(-3.0 + 0.9 * index, 0.0, 0.0), children=[
                lit(basenodes.Sphere(radius=0.5), (0.3 + 0.08 * index, 0.5, 0.7))]) for index in range(8)]]


def pick_placements():
    import numpy as np  # noqa: PLC0415 kept with its use

    from OpenGLContext.scenegraph.instancedshape import InstancedShape, placement_matrices  # noqa: PLC0415 kept with its use

    where = np.array([(-0.9, 0.0, 0.0), (0.0, 0.0, 0.0), (0.9, 0.0, 0.0)])
    shape = InstancedShape(
        geometry=basenodes.Sphere(radius=0.5),
        appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.8, 0.5, 0.2))),
        placements=placement_matrices(translations=where))
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), shape]


def pick_text():
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0),
            lettering(('Pick',), (1.0, 1.0, 1.0), size=2.2)]


def pick_a_line():
    """A vertical line and a horizontal one, a box over part of the second."""
    def line(a, b):
        return basenodes.Shape(
            appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 1, 0))),
            geometry=basenodes.IndexedLineSet(coord=basenodes.Coordinate(point=[a, b]), coordIndex=[0, 1, -1]))

    box = basenodes.Transform(translation=(1.2, -0.4, 1.0), children=[lit(basenodes.Box(size=(1.4, 1.2, 1.0)), (0.2, 0.6, 0.8))])
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(),
            line((0.6, -2.0, 0.0), (0.6, 2.0, 0.0)), line((-2.5, 0.8, 0.0), (2.5, 0.8, 0.0)), box]


def pick_points_of_a_set():
    """A row of points and a pointset behind a sphere: the point of the set under the pointer is the set."""
    row = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 0.5, 0))),
        geometry=basenodes.PointSet(coord=basenodes.Coordinate(point=[(-2.0 + 0.5 * i, 1.0, 0.0) for i in range(9)])))
    ball = basenodes.Transform(translation=(0.0, -0.8, 1.0), children=[lit(basenodes.Sphere(radius=0.9), (0.8, 0.3, 0.2))])
    behind = basenodes.Shape(
        appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(0, 1, 0.5))),
        geometry=basenodes.PointSet(coord=basenodes.Coordinate(point=[(-0.5 + 0.25 * i, -0.8, -1.0) for i in range(5)])))
    return [basenodes.Viewpoint(position=(0, 0, 6), fieldOfView=1.0), sun(), row, ball, behind]


PICK_SCENES = {
    'a row of shapes': pick_row,
    'a veil in front of a box': pick_through_a_veil,
    'a pane of glass': pick_a_pane_of_glass,
    'a shape that cannot be picked': pick_past_a_shape_that_cannot_be_picked,
    'a cut out': pick_a_cut_out,
    'many alike': pick_many_alike,
    'placements': pick_placements,
    'text': pick_text,
    'a line': pick_a_line,
    'points of a set': pick_points_of_a_set,
}
#: The pixels a scene is picked at where they are not the grid every other scene uses: a row and a column through each line or point.
PICK_POINTS = {
    'a line': [(x, 48 + 12) for x in range(8, 90, 3)] + [(48 + 18, y) for y in range(4, 92, 3)],
    'points of a set': [(x, 48 - 8) for x in range(20, 80)] + [(x, 48 + 8) for x in range(20, 80)],
}
