"""The lights of the draws that glow (``devicepass._glowing``), made from the draws' tails together."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.device import framedraws, devicepass, framescene  # noqa: E402 after the skip


class Mesh:
    def box(self):
        return (0.0, 0.5, 0.0, 1.0, 1.0, 1.0)

    def surface(self):
        # No surface to measure: the shape lights as the body of its box.
        return (0.0, 0.0, 0.0, 0.0)


def draw(emissive, x, **named):
    tail = np.zeros(framescene.OBJECT_BYTES // 4 - 32, np.float32)
    tail[4:7] = emissive
    made = framedraws.Draw(Mesh(), b'', None, 'none', 'ccw', False, 0.0, kind=named.pop('kind', 'mesh'))
    made.tail = tail.tobytes()
    made.world = np.eye(4)
    made.world[3, 0] = x
    for key, value in named.items():
        setattr(made, key, value)
    return made


def test_the_draws_that_glow_make_a_light_each_and_the_others_none():
    draws = [draw((0.0, 0.0, 0.0), 0.0), draw((5.0, 1.0, 1.0), 1.0), draw((0.5, 0.5, 0.5), 2.0), draw((1.0, 4.0, 9.0), 3.0)]
    found = devicepass._glowing(draws, 3.0)
    assert found is not None and len(found) == 2
    assert sorted(float(each) for each in found.position[:, 0]) == pytest.approx([1.0, 3.0])


@pytest.mark.parametrize('left', [{'blended': True}, {'glass': True}, {'waved': True}, {'shadow_only': True}, {'kind': 'line'}])
def test_a_draw_that_is_not_an_opaque_triangle_mesh_makes_no_light(left):
    assert devicepass._glowing([draw((9.0, 9.0, 9.0), 0.0, **left)], 3.0) is None


def test_nothing_that_glows_makes_none():
    assert devicepass._glowing([draw((0.1, 0.0, 0.0), 0.0)], 3.0) is None and devicepass._glowing([], 3.0) is None
