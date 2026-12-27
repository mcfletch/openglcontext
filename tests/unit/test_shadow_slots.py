"""A light's shadow is the same whichever slot, and so whichever layer or cube, its maps were given."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

#: Where each light stands along x, over a ball of its own size, so that no two lights have one shadow.
PLACES = ((-4.5, 0.3), (-1.5, 0.45), (1.5, 0.6), (4.5, 0.75))

#: Pixels across one unit of the floor, seen from above.
PIXELS = 11.1


def _point(x):
    return basenodes.PointLight(location=(x, 3, 0), radius=4.5, intensity=0.8, attenuation=(1, 0, 0.1))


def _spot(x):
    return basenodes.SpotLight(location=(x, 4, 0), direction=(0, -1, 0), cutOffAngle=0.5, beamWidth=0.4, radius=8, intensity=0.8)


def _picture(api, lights, **definition):
    balls = [basenodes.Transform(translation=(x + 0.4, 0.8, 0), children=[scenes.lit(basenodes.Sphere(radius=radius))])
             for x, radius in PLACES]
    floor = basenodes.Transform(translation=(0, -0.1, 0), children=[scenes.lit(basenodes.Box(size=(14, 0.2, 6)))])
    above = basenodes.Viewpoint(position=(0, 14, 0), orientation=(1, 0, 0, -np.pi / 2), fieldOfView=0.6)
    with scene_context([above, *lights, floor, *balls], size=(192, 96), api=api, ibl='off', **definition) as context:
        drawn_image(context)
        return drawn_image(context).astype(int)


@pytest.mark.parametrize('kind', [_point, _spot])
@pytest.mark.parametrize('api', ['webgpu', 'vulkan'])
def test_lights_in_another_order_cast_the_same_shadows(api, kind):
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    lights = [kind(x) for x, _radius in PLACES]
    forward, backward = _picture(api, lights), _picture(api, lights[::-1])
    plain = _picture(api, lights, shadows=False)
    centre = forward.shape[1] / 2
    for x, _radius in PLACES:
        near = slice(int(centre + (x - 1.4) * PIXELS), int(centre + (x + 1.4) * PIXELS))
        assert (plain[:, near] - forward[:, near]).max() > 40, 'the light at %s casts a shadow' % x
    assert np.abs(forward - backward).max() <= 2
