"""The weather on an ``api='vulkan'`` context (``weather``): wet surfaces, puddles in traced reflections, and rain.

The surfaces are a floor seen from above and a panel standing behind it, lit by a point light.  Each test draws a scene with and without
the weather it is about and compares what the floor, or the air above it, shows.
"""
import collections
import gc
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, NavigationInfo, PointLight, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.scenegraph.weather import Weather  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def asphalt(**fields):
    return Appearance(material=PhysicalMaterial(baseColor=(0.3, 0.3, 0.32), metallic=0.0, roughness=0.9, **fields))


def panel(**fields):
    return Transform(translation=(0.0, 3.0, -4.0), children=[
        Shape(geometry=Box(size=(4.0, 3.0, 0.2)), appearance=Appearance(material=PhysicalMaterial(
            baseColor=(0.9, 0.2, 0.15), metallic=0.0, roughness=0.8, **fields)))])


def red_glow():
    return Transform(translation=(0.0, 3.0, -4.0), children=[
        Shape(geometry=Box(size=(4.0, 3.0, 0.2)), appearance=Appearance(material=PhysicalMaterial(
            baseColor=(0.0, 0.0, 0.0), emissiveColor=(1.0, 0.0, 0.0), emissiveStrength=40.0)))])


def scene(*things, floor=None, lit=True):
    return [
        Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))),
        NavigationInfo(headlight=False),
        *([PointLight(location=(0.0, 3.0, -2.0), color=(1.0, 0.9, 0.8), intensity=2.0, radius=40.0)] if lit else []),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(30.0, 0.2, 30.0)), appearance=floor or asphalt())]),
        *things,
    ]


def drawn(children, frames=3, **definition):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    definition.setdefault('weather', True)
    definition.setdefault('ibl', 'off')
    with scene_context(children, size=SIZE, api='vulkan', software=True, **definition) as context:
        device = context.windowsystem.device
        if definition.get('reflections', {}).get('method') == 'rays' and not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for _ in range(frames):
            picture = drawn_image(context)
        assert not list(getattr(device, 'messages', []))
        return picture.astype(float)


def test_the_option_off_leaves_the_weather_out():
    weather = Weather(wetness=1.0, puddles=1.0, rainIntensity=1.0, clock=1.0)
    assert np.array_equal(drawn(scene(weather), weather=False), drawn(scene()))


def test_a_scene_without_weather_draws_the_same_with_the_option_on():
    assert np.array_equal(drawn(scene()), drawn(scene(), weather=False))


def test_a_wet_floor_is_darker_where_the_light_falls_on_it_diffusely():
    dry = (drawn(scene(Weather(wetness=0.0), lit=True)))
    wet = (drawn(scene(Weather(wetness=1.0))))
    assert wet.mean() < 0.85 * dry.mean(), (wet.mean(), dry.mean())


def test_a_wet_floor_shows_the_lamp_as_a_sharper_highlight():
    dry = (drawn(scene(Weather(wetness=0.0))))
    wet = (drawn(scene(Weather(wetness=1.0))))
    assert wet.max() > 1.3 * dry.max(), (wet.max(), dry.max())


def edge(picture):
    """The steepest step down a column in the red of the picture beyond its green and blue, the median of the columns the panel's reflection covers.

    A mirror shows the panel with a crisp edge and a rough film spreads it.  The rays of a rough surface are noisy until many frames
    have been gathered, so a single pixel's step says little; the median column says how sharp the edge is.
    """
    red = picture[..., 0] - 0.5 * (picture[..., 1] + picture[..., 2])
    covered = red.max(axis=0) > 60.0
    if not covered.any():
        return 0.0
    return float(np.median(np.abs(np.diff(red, axis=0)).max(axis=0)[covered]))


def reflecting(weather, floor):
    return drawn(scene(red_glow(), weather, lit=False, floor=floor), reflections={'method': 'rays'})


def test_the_film_on_a_rough_floor_is_rough_and_the_water_of_a_puddle_is_a_mirror():
    damp = reflecting(Weather(wetness=0.5, puddles=0.0), asphalt())
    puddled = reflecting(Weather(wetness=0.5, puddles=1.0, clock=1.0), asphalt())
    assert edge(damp) > 20.0, 'the damp floor still reflects the panel'
    assert edge(puddled) > 1.6 * edge(damp), (edge(puddled), edge(damp))


def test_the_film_follows_the_floors_own_roughness():
    smooth = Appearance(material=PhysicalMaterial(baseColor=(0.3, 0.3, 0.32), metallic=0.0, roughness=0.1))
    rough = reflecting(Weather(wetness=0.5, puddles=0.0), asphalt())
    assert edge(reflecting(Weather(wetness=0.5, puddles=0.0), smooth)) > 1.4 * edge(rough)


def test_a_material_that_is_not_wettable_stays_dry():
    dry = drawn(scene(Weather(wetness=0.0), floor=asphalt(wettable=False)))
    wet = drawn(scene(Weather(wetness=1.0, puddles=1.0), floor=asphalt(wettable=False)))
    assert np.array_equal(dry, wet)


def red_in_the_floor(picture):
    rows = picture
    return int(((rows[..., 0] > 90) & (rows[..., 1] < 0.5 * rows[..., 0]) & (rows[..., 2] < 0.5 * rows[..., 0])).sum())


def test_puddles_mirror_what_is_behind_the_viewer_of_them_in_traced_reflections():
    weather = Weather(wetness=1.0, puddles=1.0, clock=1.0)
    still = drawn(scene(red_glow(), Weather(wetness=0.0), lit=False), reflections={'method': 'rays'})
    mirrored = drawn(scene(red_glow(), weather, lit=False), reflections={'method': 'rays'})
    assert red_in_the_floor(still) < 20
    assert red_in_the_floor(mirrored) > 100, red_in_the_floor(mirrored)


def test_a_wet_surface_that_a_traced_reflection_meets_is_wet_there():
    def mirror():
        return Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.04, wettable=False))

    dry = (drawn(scene(panel(), Weather(wetness=0.0), floor=mirror()), reflections={'method': 'rays'}))
    wet = (drawn(scene(panel(), Weather(wetness=1.0), floor=mirror()), reflections={'method': 'rays'}))
    reflected = (dry[..., 0] > 40) & (dry[..., 0] > 1.4 * dry[..., 1])
    assert reflected.sum() > 20
    assert wet[reflected].mean() < 0.85 * dry[reflected].mean(), (wet[reflected].mean(), dry[reflected].mean())


def changed(a, b, by=8.0):
    return int((np.abs(a - b).max(axis=2) > by).sum())


def test_rain_is_seen_where_a_light_shines_on_it():
    none = drawn(scene(Weather(rainIntensity=0.0, clock=2.0)))
    rain = drawn(scene(Weather(rainIntensity=1.0, clock=2.0)))
    assert changed(rain, none) > 60


def test_a_frame_with_rain_leaves_nothing_of_itself_for_the_collector():
    """The plan of a frame is freed when the frame is done, without a collection."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    children = scene(Weather(rainIntensity=1.0, clock=2.0))
    with scene_context(children, size=SIZE, api='vulkan', software=True, weather=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        gc.collect()
        enabled = gc.isenabled()
        gc.disable()
        try:
            for _ in range(3):
                drawn_image(context)
            gc.set_debug(gc.DEBUG_SAVEALL)
            gc.collect()
            left = collections.Counter(type(each).__name__ for each in gc.garbage)
        finally:
            gc.set_debug(0)
            gc.garbage.clear()
            if enabled:
                gc.enable()
    assert {name: left[name] for name in ('_Planned', 'NodeFrame', 'NodeDraw', '_Draw') if left[name]} == {}


def neon_strip():
    return Transform(translation=(0.0, 3.0, -1.0), children=[
        Shape(geometry=Box(size=(6.0, 0.3, 0.3)), appearance=Appearance(material=PhysicalMaterial(
            baseColor=(0.0, 0.0, 0.0), emissiveColor=(1.0, 0.1, 0.1), emissiveStrength=60.0)))])


def test_rain_is_seen_where_a_glowing_shape_shines_on_it():
    """With ``lights.emissive`` a neon strip is a row of lights, which the streaks near it scatter."""
    none = drawn(scene(neon_strip(), Weather(rainIntensity=0.0, clock=2.0), lit=False), lights={'emissive': True, 'emissiveThreshold': 3.0})
    rain = drawn(scene(neon_strip(), Weather(rainIntensity=1.0, clock=2.0), lit=False), lights={'emissive': True, 'emissiveThreshold': 3.0})
    assert changed(rain, none) > 40, changed(rain, none)


def test_rain_is_not_seen_against_nothing():
    none = drawn(scene(Weather(rainIntensity=0.0, clock=2.0), lit=False))
    rain = drawn(scene(Weather(rainIntensity=1.0, clock=2.0), lit=False))
    assert changed(rain, none) == 0


def test_more_rain_draws_more_streaks():
    light = changed(drawn(scene(Weather(rainIntensity=0.1, clock=2.0))), drawn(scene(Weather(clock=2.0))))
    heavy = changed(drawn(scene(Weather(rainIntensity=1.0, clock=2.0))), drawn(scene(Weather(clock=2.0))))
    assert heavy > 2 * light


def test_the_rain_moves_with_the_clock():
    assert changed(drawn(scene(Weather(rainIntensity=1.0, clock=2.0))), drawn(scene(Weather(rainIntensity=1.0, clock=2.1)))) > 60


def test_a_disabled_weather_draws_no_rain():
    assert np.array_equal(drawn(scene(Weather(rainIntensity=1.0, enabled=False))), drawn(scene()))


def lit_constants(monkeypatch, children, **definition):
    """The constants of every pipeline of the lit surface's module that drawing ``children`` made."""
    from OpenGLContext.passes.device import devicepass  # noqa: PLC0415 after the skip

    seen = []
    real = devicepass.pipelines.description

    def spy(state, *, program=None, constants=None, **named):
        if program is not None and program.description.label == 'pbr_lit':
            seen.append(dict(constants or {}))
        return real(state, program=program, constants=constants, **named)

    with monkeypatch.context() as patched:
        patched.setattr(devicepass.pipelines, 'description', spy)
        drawn(children, frames=1, **definition)
    return seen


def test_the_lit_pipelines_carry_the_weather_only_where_the_option_is_on(monkeypatch):
    off = lit_constants(monkeypatch, scene(Weather(wetness=1.0)), weather=False)
    on = lit_constants(monkeypatch, scene(Weather(wetness=1.0)), weather=True)
    assert off and on
    assert not any('WEATHER' in each for each in off)
    assert all(each.get('WEATHER') == 1.0 for each in on if 'FEATURES' in each)


def lamp_far_off(weather):
    """A black wall 60 metres off and a lamp 28 metres off that reaches 6 metres: of the rain, only what falls near the lamp is lit."""
    dark = Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=1.0))
    return [Viewpoint(position=(0.0, 0.0, 0.0)), NavigationInfo(headlight=False),
            PointLight(location=(0.0, 0.0, -24.0), color=(1.0, 0.9, 0.8), intensity=300.0, attenuation=(0.0, 0.0, 1.0), radius=8.0, shadows=False),
            Transform(translation=(0.0, 0.0, -60.0), children=[Shape(geometry=Box(size=(200.0, 200.0, 0.5)), appearance=dark)]), weather]


def test_rain_is_seen_thirty_metres_off_at_a_drizzle_and_not_when_it_does_not_rain():
    """The near box of ``rainRadius`` 10 metres reaches 17 at its corners; what the lamp lights, 22 to 34 metres off, is the far box's."""
    dry = drawn(lamp_far_off(Weather(rainIntensity=0.0, rainRadius=10.0, clock=2.0)), frames=2)
    drizzle = drawn(lamp_far_off(Weather(rainIntensity=0.3, rainRadius=10.0, clock=2.0)), frames=2)
    assert changed(drizzle, dry, by=6.0) >= 40
    nothing = drawn(lamp_far_off(Weather(rainIntensity=0.0, rainRadius=10.0, clock=3.0)), frames=2)
    assert np.array_equal(nothing, dry)
