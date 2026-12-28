"""What a frame works out of its lamps that no camera moves is worked out when the lamps change and not each frame.

The slots that cast a ray of their own and the scoped lights are decided by the lamps' fields and the rows' slots.  A frame over the
same lamps, from a camera that has moved, asks neither.
"""

import pytest

from OpenGLContext.passes import lightscope, webgpurayshadows
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


@pytest.fixture
def asked(monkeypatch):
    """The count of calls to the two functions a frame asks of its lamps."""
    calls = {'casting_mask': 0, 'scoped_lights': 0}
    casting_mask, scoped_lights = webgpurayshadows.casting_mask, lightscope.scoped_lights

    def counted_mask(*args, **named):
        calls['casting_mask'] += 1
        return casting_mask(*args, **named)

    def counted_scoped(*args, **named):
        calls['scoped_lights'] += 1
        return scoped_lights(*args, **named)

    monkeypatch.setattr(webgpurayshadows, 'casting_mask', counted_mask)
    monkeypatch.setattr(lightscope, 'scoped_lights', counted_scoped)
    return calls


def settled(context):
    for _ in range(20):
        drawn_image(context)
        if not context._webgpuPass.frame_state.loading:
            break
    for _ in range(3):
        drawn_image(context)


def test_frames_over_the_same_lamps_ask_nothing_of_them(asked):
    with scene_context(scenes.sun_shadow(), size=SIZE, api='webgpu', ibl='off') as context:
        settled(context)
        before = dict(asked)
        for _ in range(3):
            drawn_image(context)
        assert asked == before


def test_a_camera_that_moves_asks_nothing_of_the_lamps(asked):
    with scene_context(scenes.sun_shadow(), size=SIZE, api='webgpu', ibl='off') as context:
        settled(context)
        before = dict(asked)
        context.platform.setPosition((3.0, 5, 3))
        drawn_image(context)
        assert asked == before


def test_a_light_whose_shadows_are_turned_off_is_asked_again(asked):
    children = scenes.sun_shadow()
    light = next(each for each in children if isinstance(each, basenodes.DirectionalLight))
    with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
        settled(context)
        before = dict(asked)
        light.shadows = False
        drawn_image(context)
        assert asked['casting_mask'] == before['casting_mask'] + 1
        assert context._webgpuPass.shadows.facts.dedicated == 0


def test_a_light_that_becomes_scoped_is_asked_again(asked):
    children = scenes.sun_shadow()
    light = next(each for each in children if isinstance(each, basenodes.DirectionalLight))
    with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
        settled(context)
        assert context._webgpuPass.shadows.facts.scoped == ()
        setattr(light, 'global', False)
        drawn_image(context)
        assert len(context._webgpuPass.shadows.facts.scoped) == 1


def test_a_light_carried_by_a_transform_that_moves_draws_its_map_again():
    spot = basenodes.SpotLight(location=(0, 0, 0), direction=(-0.4, -1, -0.6), cutOffAngle=0.6, beamWidth=0.4, intensity=2.0)
    carrier = basenodes.Transform(translation=(2, 5, 3), children=[spot])
    children = [scenes.overlooking(), carrier, scenes.floor(), scenes.ball()]
    with scene_context(children, size=SIZE, api='webgpu', ibl='off', shadowCascades=2) as context:
        settled(context)
        drawn_image(context)
        assert context._webgpuPass.shadow_passes_drawn == 0
        carrier.translation = (-2, 5, 3)
        drawn_image(context)
        assert context._webgpuPass.shadow_passes_drawn == 1
