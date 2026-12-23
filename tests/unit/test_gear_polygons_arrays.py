"""Gear and IndexedPolygons answer their triangles as arrays, which the device passes draw from."""

import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.meshdata import geometry_arrays
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

SQUARE = [(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)]


def polygons(**named):
    named = {'polygonSides': 4, 'index': [0, 1, 2, 3], **named}
    return basenodes.IndexedPolygons(coord=basenodes.Coordinate(point=SQUARE), **named)


def facing(found):
    """The z of each triangle's normal by its winding."""
    corners = found.attributes['POSITION'][np.asarray(found.indices).reshape(-1, 3)]
    return np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])[:, 2]


def test_a_gears_arrays_are_its_triangles():
    found = geometry_arrays(basenodes.Gear(teeth=8))
    assert found.indices is None
    assert len(found.attributes['POSITION']) % 3 == 0 and len(found.attributes['POSITION'])
    assert found.attributes['NORMAL'].shape == found.attributes['POSITION'].shape


def test_a_gear_of_no_teeth_has_no_triangles():
    assert geometry_arrays(basenodes.Gear(teeth=0)) is None


def test_quads_are_two_triangles_each_wound_as_given():
    found = geometry_arrays(polygons())
    assert len(found.indices) == 6
    assert (facing(found) > 0).all()


def test_clockwise_polygons_are_wound_the_other_way():
    assert (facing(geometry_arrays(polygons(ccw=False))) < 0).all()


def test_a_quad_strip_is_two_triangles_a_quad():
    found = geometry_arrays(polygons(polygonSides=8, index=[0, 1, 3, 2]))
    assert len(found.indices) == 6 and (facing(found) > 0).all()


def test_the_normals_colours_and_texture_coordinates_are_the_nodes_own():
    found = geometry_arrays(polygons(
        normal=basenodes.Normal(vector=[(0, 1, 0)] * 4),
        color=basenodes.Color(color=[(1, 0, 0)] * 4),
        texCoord=basenodes.TextureCoordinate(point=[(0, 0), (1, 0), (1, 1), (0, 1)])))
    assert np.allclose(found.attributes['NORMAL'], (0, 1, 0))
    assert found.attributes['COLOR_0'].shape[0] == 4
    assert found.attributes['TEXCOORD_0'].shape == (4, 2)


@pytest.mark.parametrize('empty', [
    basenodes.IndexedPolygons(),
    polygons(index=[]),
    basenodes.IndexedPolygons(index=[0, 1, 2]),
])
def test_polygons_with_nothing_to_draw_have_no_arrays(empty):
    assert geometry_arrays(empty) is None


@pytest.mark.parametrize('geometry', [
    basenodes.Gear(outer_radius=2.0, tooth_depth=0.3),
    polygons(),
])
def test_the_webgpu_pass_draws_them(geometry):
    if api_unavailable('webgpu'):
        pytest.skip(api_unavailable('webgpu'))
    shape = scenes.lit(geometry)
    with scene_context([scenes.sun(), shape], size=(48, 48), api='webgpu', ibl='off') as context:
        assert drawn_image(context).any()


def test_edited_coordinates_are_drawn_by_the_webgpu_pass():
    if api_unavailable('webgpu'):
        pytest.skip(api_unavailable('webgpu'))
    geometry = polygons()
    with scene_context([scenes.sun(), scenes.lit(geometry)], size=(48, 48), api='webgpu', ibl='off') as context:
        whole = drawn_image(context).any(axis=2).sum()
        geometry.coord.point = np.asarray(SQUARE, 'f') * 0.25
        assert 0 < drawn_image(context).any(axis=2).sum() < whole / 4
