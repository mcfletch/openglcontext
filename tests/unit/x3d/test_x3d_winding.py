"""Which side of a solid surface is drawn, by its ``ccw``: the same side on every graphics API"""
import pytest

from OpenGLContext.scenegraph.basenodes import (
    Appearance, Coordinate, ElevationGrid, IndexedFaceSet, IndexedPolygons, Material, NurbsSurface, Shape, Transform, Viewpoint,
)
from OpenGLContext.testing.glcontext import vulkan_unavailable
from OpenGLContext.testing.scenes import scene_context, settled_image

SQUARE = [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)]


def faces(**fields):
    return IndexedFaceSet(coord=Coordinate(point=SQUARE), coordIndex=[0, 1, 2, 3, -1], **fields)


def polygons(**fields):
    return IndexedPolygons(polygonSides=4, index=[0, 1, 2, 3], coord=Coordinate(point=SQUARE), **fields)


def grid(**fields):
    """Flat in the plane of x and z, facing +y"""
    return ElevationGrid(xDimension=2, zDimension=2, xSpacing=2, zSpacing=2, height=[0] * 4, **fields)


def nurbs(**fields):
    return NurbsSurface(uDimension=2, vDimension=2, uOrder=2, vOrder=2, uKnot=[0, 0, 1, 1], vKnot=[0, 0, 1, 1],
                        controlPoint=[SQUARE[0], SQUARE[3], SQUARE[1], SQUARE[2]], **fields)


#: Each geometry, and the placement that turns its front to a viewer on +z.
SURFACES = {
    'IndexedFaceSet': (faces, {}),
    'IndexedPolygons': (polygons, {}),
    'ElevationGrid': (grid, {'translation': (-1, 1, 0), 'rotation': (1, 0, 0, 1.5707963)}),
    'NurbsSurface': (nurbs, {}),
}


def nearest_is_drawn(api, geometry, placement, copies):
    """Whether the side of the surface toward the viewer is drawn"""
    if api == 'vulkan' and vulkan_unavailable(prefer='software'):
        pytest.skip(vulkan_unavailable(prefer='software'))
    shape = Shape(geometry=geometry, appearance=Appearance(material=Material(diffuseColor=(0, 0, 0), emissiveColor=(0, 1, 0))))
    row = [Transform(translation=(4.0 * each, 0, 0), children=[Transform(children=[shape], **placement)]) for each in range(copies)]
    with scene_context([Viewpoint(position=(0, 0, 6)), *row], size=(96, 96), api=api, software=True) as context:
        return bool(settled_image(context, limit=600)[48, 48, 1] > 100)


@pytest.mark.parametrize('copies', [1, 8], ids=['one', 'instanced'])
@pytest.mark.parametrize('api', ['gl', 'vulkan'])
@pytest.mark.parametrize('name', list(SURFACES))
class TestASolidSurfaceIsSeenFromItsFront:
    def test_counterclockwise(self, name, api, copies):
        make, placement = SURFACES[name]
        assert nearest_is_drawn(api, make(solid=True, ccw=True), placement, copies)

    def test_clockwise_turns_it_round(self, name, api, copies):
        make, placement = SURFACES[name]
        assert not nearest_is_drawn(api, make(solid=True, ccw=False), placement, copies)

    def test_one_that_is_not_solid_is_seen_from_both(self, name, api, copies):
        make, placement = SURFACES[name]
        assert nearest_is_drawn(api, make(solid=False, ccw=False), placement, copies)


@pytest.mark.parametrize('api', ['gl', 'vulkan'])
def test_a_clockwise_face_that_is_not_solid_is_lit_by_the_headlight(api):
    """The light falls on the side toward the viewer, whichever way the corners go"""
    if api == 'vulkan' and vulkan_unavailable(prefer='software'):
        pytest.skip(vulkan_unavailable(prefer='software'))
    green = Appearance(material=Material(diffuseColor=(0, 1, 0)))
    turned = IndexedFaceSet(coord=Coordinate(point=SQUARE), coordIndex=[3, 2, 1, 0, -1], ccw=False, solid=False)
    with scene_context([Viewpoint(position=(0, 0, 6)), Shape(geometry=turned, appearance=green)],
                       size=(96, 96), api=api, software=True) as context:
        assert settled_image(context, limit=600)[48, 48, 1] > 100
