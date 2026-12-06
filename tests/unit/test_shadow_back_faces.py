"""A surface seen from its back is shadowed as it is lit: from the side it is seen from.

A floor wound to face down and drawn on both sides, under a sun and an occluder: the vertex normals point away from
the viewer, and the shadows are received on the side the viewer sees.
"""
import math

import pytest

from OpenGLContext.scenegraph.basenodes import (
    Appearance, Box, Coordinate, DirectionalLight, IndexedFaceSet, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = (64, 64)
#: The columns of the middle row that see the floor in the occluder's shadow, and out of it.
SHADED, LIT = 9, 55


def white():
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.9))


def seen_from_behind():
    floor = IndexedFaceSet(coord=Coordinate(point=[(-6, 0, -6), (6, 0, -6), (6, 0, 6), (-6, 0, 6)]),
                           coordIndex=[0, 1, 2, 3, -1], solid=False)
    return [
        Viewpoint(position=(0.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0),
        Shape(geometry=floor, appearance=white()),
        Transform(translation=(0.0, 2.0, 0.0), children=[Shape(geometry=Box(size=(2.0, 0.2, 2.0)), appearance=white())]),
    ]


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
def test_a_floor_seen_from_behind_is_lit_where_nothing_shades_it(api):
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    with scene_context(seen_from_behind(), size=SIZE, api=api, ibl='off', shadows=True) as context:
        for _ in range(3):
            picture = drawn_image(context)
    row = picture[SIZE[1] // 2].astype(float).mean(axis=1)
    assert row[LIT] > 100 and row[SHADED] < 0.6 * row[LIT], (row[SHADED], row[LIT])
