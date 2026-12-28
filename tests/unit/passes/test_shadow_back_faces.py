"""A surface seen from its back is shadowed as it is lit: from the side it is seen from.

A floor wound to face down and drawn on both sides, under a sun and an occluder: the vertex normals point away from
the viewer, and the shadows are received on the side the viewer sees.
"""

import pytest

from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import draw_scene
from tests.helpers.shadow_back_faces import seen_from_behind

SIZE = (64, 64)
#: The columns of the middle row that see the floor in the occluder's shadow, and out of it.
SHADED, LIT = 9, 55


@pytest.mark.parametrize('api', ['gl', 'webgpu'])
def test_a_floor_seen_from_behind_is_lit_where_nothing_shades_it(api):
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    picture = draw_scene(seen_from_behind(), size=SIZE, api=api, ibl='off', shadows=True, frames=3)
    row = picture[SIZE[1] // 2].astype(float).mean(axis=1)
    assert row[LIT] > 100 and row[SHADED] < 0.6 * row[LIT], (row[SHADED], row[LIT])
