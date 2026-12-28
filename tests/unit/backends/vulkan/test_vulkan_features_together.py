"""The Vulkan renderer's lighting features on at once: traced shadows, reflections, occlusion, bounce light and water, volumetric fog, weather,
emissive lights and temporal upscaling, in one small scene.

The scene is a wet street at dusk beside a canal.  A column stands on the street under a neon strip, thirty lamps line it, a sheet of
water lies beyond it, a haze fills the air and rain falls.  Each feature is checked by drawing the scene with the feature off and
comparing the region it acts on with the picture of everything on.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, NavigationInfo, PointLight, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.fog import Fog  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.scenegraph.water import STILL, water_surface  # noqa: E402 after the skip
from OpenGLContext.scenegraph.weather import Weather  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import software_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (160, 120)
FRAMES = 10
LAMPS = 30

#: Each option this scene draws with: the definition's fields with it on, and with it off.
FEATURES = {
    'weather': ({'weather': True}, {'weather': False}),
    'reflections.method': ({'reflections': {'method': 'rays'}}, {'reflections': {'method': 'off'}}),
    'gi.method': ({'gi': {'method': 'rays'}}, {'gi': {'method': 'off'}}),
    'occlusion.method': ({'occlusion': {'method': 'rays'}}, {'occlusion': {'method': 'off'}}),
    'shadowing.method': ({'shadowing': {'method': 'rays'}}, {'shadowing': {'method': 'maps'}}),
    'water.traced': ({'water': {'traced': True}}, {'water': {'traced': False}}),
    'fog.enabled': ({'fog': {'enabled': True}}, {'fog': {'enabled': False}}),
    'lights.emissive': ({'lights': {'emissive': True}}, {'lights': {'emissive': False}}),
}

#: Where in the picture (rows, columns) each feature acts, and the least mean change in 8-bit levels that switching it off makes there.
REGIONS = {
    'shadowing.method': (slice(0, 120), slice(0, 160), 0.4),
    'reflections.method': (slice(60, 120), slice(0, 160), 1.0),
    'occlusion.method': (slice(30, 70), slice(0, 160), 0.03),
    'water.traced': (slice(40, 62), slice(0, 160), 5.0),
    'gi.method': (slice(0, 120), slice(0, 160), 0.3),
    'fog.enabled': (slice(0, 120), slice(0, 160), 10.0),
    'weather': (slice(45, 120), slice(0, 160), 5.0),
    'lights.emissive': (slice(0, 120), slice(0, 160), 1.0),
}


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def material(colour, roughness=0.8, **fields):
    return Appearance(material=PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=roughness, **fields))


def placed(shape, at):
    return Transform(translation=at, children=[shape])


def block(size, appearance, at):
    return placed(Shape(geometry=Box(size=size), appearance=appearance), at)


def canal():
    mesh = water_surface(-12, 12, -11.5, -1.5, level=-0.1, resolution=17, style=STILL.varied(name='flat', steepness=0.0), on_gpu=True)
    return Shape(geometry=mesh, appearance=mesh.appearance)


def lamps():
    """Thirty small lights in a row along the street, warm and cool in turn, with a few strong enough to cast."""
    found = []
    for index in range(LAMPS):
        warm = index % 2 == 0
        found.append(PointLight(
            location=(-9.0 + 0.62 * index, 0.9 + 0.8 * (index % 3), 2.0 + 0.5 * math.sin(index)),
            color=(1.0, 0.7, 0.4) if warm else (0.45, 0.6, 1.0), intensity=1.2 if index % 6 == 0 else 0.5, radius=5.0))
    return found


def scene():
    """A wet street beside a canal, a column under a neon strip, thirty lamps, a haze and rain."""
    return [
        Viewpoint(position=(0.0, 3.5, 12.0), orientation=(1.0, 0.0, 0.0, -math.radians(16.0))),
        NavigationInfo(headlight=False),
        Fog(color=(0.55, 0.62, 0.8), extinction=0.025, anisotropy=0.4, ambientIntensity=0.05),
        Weather(wetness=1.0, puddles=0.9, rainIntensity=0.6, clock=2.0),
        block((24.0, 0.2, 13.5), material((0.12, 0.12, 0.13), roughness=0.9), (0.0, -0.1, 5.25)),
        block((24.0, 0.2, 10.0), material((0.35, 0.3, 0.2), roughness=0.9), (0.0, -1.1, -6.5)),
        block((0.8, 3.4, 0.8), material((0.5, 0.48, 0.45), roughness=0.7), (-3.0, 1.7, 1.0)),
        block((4.0, 0.14, 0.14), material((0.0, 0.0, 0.0), emissiveColor=(1.0, 0.1, 0.6), emissiveStrength=25.0), (-3.0, 3.6, 1.0)),
        block((1.6, 1.0, 0.3), material((0.2, 0.25, 0.3), roughness=0.4), (3.0, 0.5, 0.0)),
        block((7.0, 0.15, 5.0), material((0.3, 0.3, 0.32), roughness=0.6), (6.0, 2.0, 2.5)),
        canal(),
        *lamps(),
    ]


def draw(without=None):
    """The scene drawn with every feature on except the one ``without`` names, as a float picture, once its frames have settled."""
    reason = software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)
    options = merged(*(off if name == without else on for name, (on, off) in FEATURES.items()),
                     {'quality': {'temporalAA': 'taau', 'renderScale': 0.5}, 'occlusion': {'radius': 3.0}, 'fog': {'grid': [32, 18, 24]},
                      'ibl': 'analytic', 'iblIntensity': 2.0})
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, **options) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for _ in range(FRAMES):
            picture = drawn_image(context)
        assert not list(getattr(device, 'messages', []))
    return picture.astype(float)


@pytest.fixture(scope='module')
def everything():
    return draw()


def test_the_scene_draws_with_every_feature_on(everything):
    assert np.isfinite(everything).all()
    assert everything.mean() > 8.0
    assert everything.std() > 8.0
    assert everything.max() > 128.0


@pytest.mark.parametrize('feature', sorted(FEATURES))
def test_each_feature_changes_the_picture_where_it_acts(everything, feature):
    without = draw(without=feature)
    rows, columns, least = REGIONS[feature]
    changed = np.abs(everything[rows, columns] - without[rows, columns]).mean()
    assert changed > least, (feature, changed)
