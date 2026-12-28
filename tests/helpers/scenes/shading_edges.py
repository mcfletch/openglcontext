"""Shading as edges and corners."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import DEFINITIONS, SCENES, lit, sphere, sun
from tests.helpers.scenes.x3d_documents import SPHERE, SUN, document, shape


def wire_scene(geometry=SPHERE):
    """``geometry`` of a document, turned and moved a little so that no edge lies on the boundary of two rows of pixels."""
    return lambda: document(b"<Transform translation='0.013 0.017 0' rotation='0.3 1 0.2 0.1'>" + shape(
        b"<Material diffuseColor='0.9 0.5 0.2'/>", geometry) + b"</Transform>", SUN)


def bent_sheet():
    """A strip of triangles bent into a curve, with no back to cull: both sides are drawn."""
    points = b' '.join(b'%.3f %.3f %.3f' % (x, y, 0.4 * x * x - 0.5) for y in (-1.6, 0.0, 1.6) for x in (-2.4, -0.8, 0.8, 2.4))
    faces = b' '.join(b'%d %d %d -1' % corners for row in range(2) for column in range(3) for corners in (
        (4 * row + column, 4 * row + column + 1, 4 * row + column + 5),
        (4 * row + column, 4 * row + column + 5, 4 * row + column + 4)))
    return (b"<IndexedFaceSet solid='false' coordIndex='" + faces + b"'><Coordinate point='" + points
            + b"'/></IndexedFaceSet>")


WIRE_SCENES = {
    'a wireframe box': wire_scene(b"<Box size='2.5 2.5 2.5'/>"),
    'a wireframe sphere': wire_scene(b"<Sphere radius='1.8'/>"),
    'a wireframe of a sheet drawn on both sides': wire_scene(bent_sheet()),
    'points of a box': wire_scene(b"<Box size='2.5 2.5 2.5'/>"),
    'points of a sphere': wire_scene(b"<Sphere radius='1.8'/>"),
    'a wireframe engine sphere': sphere,
    'a wireframe of a moved box': lambda: [sun(), basenodes.Transform(rotation=(0.3, 1, 0.2, 0.6), translation=(0.5, 0.01, 0), children=[
        lit(basenodes.Box(size=(2.5, 2.5, 2.5)))])],
}
for name in WIRE_SCENES:
    DEFINITIONS[name] = {'shading': 'point' if name.startswith('points') else 'wireframe'}
SCENES.update(WIRE_SCENES)
