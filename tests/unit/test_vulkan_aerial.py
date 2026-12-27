"""Aerial perspective in the raster pass of an ``api='vulkan'`` context: the medium past the froxel grid, read against the arithmetic of
:mod:`OpenGLContext.passes.atmosphere`.

The scenes give no light but the medium's own ambient radiance, so a surface that reflects nothing shows exactly the haze between it and the eye.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import atmosphere  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint  # noqa: E402 after the skip
from OpenGLContext.scenegraph.fog import Aerial, Fog  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (64, 64)
RANGE = 40.0
HAZE = (1.0, 0.5, 0.2)
EXTINCTION = 0.006
FOV = 0.785
EYE = 1.4


def linear(picture):
    encoded = picture.astype(float) / 255.0
    return np.where(encoded <= 0.04045, encoded / 12.92, ((encoded + 0.055) / 1.055) ** 2.4)


def dark(shape_size, at):
    material = PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), metallic=0.0, roughness=1.0)
    return Transform(translation=at, children=[Shape(geometry=Box(size=shape_size), appearance=Appearance(material=material))])


def drawn(children, medium_node, frames=12, **definition):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    definition = merged({'fog': {'enabled': True, 'range': RANGE}}, definition)
    definition.setdefault('ibl', 'off')
    with scene_context([Viewpoint(position=(0.0, 0.0, 0.0), fieldOfView=FOV), NavigationInfo(headlight=False), medium_node, *children], size=SIZE, api='vulkan', software=True,
                       toneMapping='none', colorSpace='linear', **definition) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('no ray queries')
        for _ in range(frames):
            picture = drawn_image(context)
        assert not list(getattr(context.windowsystem.device, 'messages', []))
    return linear(picture)


def haze_fog(**fields):
    return Fog(color=HAZE, extinction=EXTINCTION, ambientIntensity=1.0, anisotropy=0.0, hazeSource='color', **fields)


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def test_farther_surfaces_are_lighter_and_closer_to_the_haze_colour():
    distances = (60.0, 120.0, 240.0, 480.0)
    boxes = [dark((0.16 * d, 0.5 * d, 1.0), (position * d * math.tan(FOV / 2.0), 0.0, -d)) for d, position in zip(distances, (-0.75, -0.25, 0.25, 0.75))]
    picture = drawn(boxes, haze_fog())
    columns = [int((position + 1.0) * 0.5 * SIZE[0]) for position in (-0.75, -0.25, 0.25, 0.75)]
    colours = [picture[30:34, column - 1:column + 1].reshape(-1, 3).mean(axis=0) for column in columns]
    total = [colour.sum() for colour in colours]
    assert total == sorted(total) and total[-1] > 1.3 * total[0], total
    ratios = [colour[2] / colour[0] for colour in colours]
    assert ratios == pytest.approx([HAZE[2] / HAZE[0]] * 4, rel=0.15)
    expected = [np.asarray(HAZE) * (1.0 - math.exp(-EXTINCTION * d)) for d in distances]
    assert np.array(colours).ravel() == pytest.approx(np.array(expected).ravel(), rel=0.2), (colours, expected)


def floor_distances():
    """The distance along each row's ray, from the eye, to a floor that lies EYE metres below it."""
    ndc = 1.0 - (np.arange(SIZE[1]) + 0.5) / (SIZE[1] / 2.0)
    slope = ndc * math.tan(FOV / 2.0) / np.sqrt(1.0 + (ndc * math.tan(FOV / 2.0)) ** 2)
    with np.errstate(divide='ignore', invalid='ignore'):
        return slope, np.where(slope < 0.0, EYE / -slope, np.inf)


def test_a_floor_running_to_the_horizon_is_as_the_closed_form_has_it_with_no_step_at_the_range_of_the_grid():
    floor = dark((4000.0, 0.2, 8000.0), (0.0, -EYE - 0.1, -4000.0))
    fog = haze_fog()
    picture = drawn([floor], fog)
    column = picture[:, 30:34].mean(axis=1).mean(axis=1)
    slope, distance = floor_distances()
    medium = atmosphere.Atmosphere(EXTINCTION, 0.0, 0.0, tuple(c for c in HAZE), HAZE, Aerial(from_sky=False))
    found, expected = [], []
    for row in range(SIZE[1] // 2 + 2, SIZE[1]):
        d = float(distance[row])
        reached = min(d, RANGE)
        t_reached = math.exp(-EXTINCTION * reached)
        t_start = math.exp(-EXTINCTION * min(atmosphere.BLEND_START * RANGE, reached))
        light = np.asarray(HAZE) * (1.0 - t_reached)
        reference = atmosphere.composite(np.zeros(3), light, t_reached, t_start, atmosphere=medium, haze=atmosphere.Haze(HAZE, (0, 0, 0)),
                                         height=EYE, slope=float(slope[row]), distance=d, grid_range=RANGE)
        expected.append(reference.mean())
        found.append(column[row])
    found, expected = np.array(found), np.array(expected)
    assert found == pytest.approx(expected, rel=0.15, abs=0.01)
    steps = np.abs(np.diff(found)) / np.maximum(np.abs(np.diff(expected)), 1e-3)
    assert steps.max() < 2.5, steps


SKY = (1.0, 0.3, 0.1)


def sky_scene(exposure=1.0):
    from OpenGLContext.scenegraph.hdrbackground import HDRBackground  # noqa: PLC0415 kept with its use

    panorama = np.empty((16, 32, 3), np.float32)
    panorama[:] = SKY
    return HDRBackground(image=panorama, exposure=exposure)


def test_distant_surfaces_take_the_colour_of_the_sky_where_the_haze_is_read_from_it():
    distances = (50.0, 200.0, 800.0)
    boxes = [dark((0.2 * d, 0.5 * d, 1.0), (position * d * math.tan(FOV / 2.0), 0.0, -d)) for d, position in zip(distances, (-0.6, 0.0, 0.6))]
    fog = Fog(color=(0.2, 0.2, 0.2), extinction=EXTINCTION, ambientIntensity=0.0, anisotropy=0.0)
    picture = drawn([sky_scene(), *boxes], fog, ibl='full')
    columns = [int((position + 1.0) * 0.5 * SIZE[0]) for position in (-0.6, 0.0, 0.6)]
    colours = np.array([picture[30:34, column - 1:column + 1].reshape(-1, 3).mean(axis=0) for column in columns])
    assert colours[2] / colours[2].sum() == pytest.approx(np.asarray(SKY) / sum(SKY), abs=0.04), colours
    near_share = colours[0].sum() / (1.0 - math.exp(-EXTINCTION * distances[0]))
    assert colours[2].sum() > 1.2 * colours[0].sum() and near_share < colours[2].sum() * 3.0
    assert colours[2].sum() == pytest.approx(sum(SKY) * (1.0 - math.exp(-EXTINCTION * distances[2])), rel=0.25)


def test_with_no_aerial_perspective_the_medium_past_the_grid_scatters_only_its_own_light():
    box = dark((160.0, 400.0, 1.0), (0.0, 0.0, -800.0))
    fog = Fog(color=(0.2, 0.2, 0.2), extinction=EXTINCTION, ambientIntensity=0.0, anisotropy=0.0, aerialPerspective=0.0)
    picture = drawn([sky_scene(), box], fog, ibl='full')
    assert picture[30:34, 31:33].mean() < 0.05


def beam_scene(on, wall_at=10.0, shadows=False):
    from OpenGLContext.scenegraph.basenodes import SpotLight  # noqa: PLC0415 kept with its use

    beam = SpotLight(location=(0.0, -0.4, -1.0), direction=(0.0, 0.0, -1.0), beamWidth=0.12, cutOffAngle=0.2, intensity=on * 60.0,
                     attenuation=(0.0, 0.0, 1.0), radius=60.0, shadows=shadows)
    return [beam, dark((200.0, 100.0, 1.0), (0.0, 0.0, -wall_at))]


@pytest.mark.parametrize('shadows', [False, True], ids=['halo', 'grid'])
def test_a_headlamp_cone_is_a_wedge_in_the_haze_that_the_light_switches(shadows):
    fog = Fog(color=(1.0, 1.0, 1.0), extinction=0.03, ambientIntensity=0.0, anisotropy=0.3, hazeSource='color')
    options = dict(shadowing={'method': 'rays'}, shadows=True) if shadows else {}
    lit = drawn(beam_scene(1.0, shadows=shadows), fog, frames=16, **options).mean(axis=2)
    off = drawn(beam_scene(0.0, shadows=shadows), fog, frames=16, **options).mean(axis=2)
    axis, outside = lit[31:34, 31:34].mean(), lit[31:34, 6:12].mean()
    assert axis > 4.0 * outside + 0.002, (axis, outside)
    assert np.abs(off).max() < 1e-3
    assert off[31:34, 31:34].mean() == pytest.approx(off[31:34, 6:12].mean(), abs=1e-3)


def test_a_lamp_glows_in_the_haze_about_itself_and_not_where_it_is_off():
    from OpenGLContext.scenegraph.basenodes import PointLight  # noqa: PLC0415 kept with its use

    def glow(on):
        lamp = PointLight(location=(0.0, 0.0, -12.0), intensity=on * 80.0, attenuation=(0.0, 0.0, 1.0), radius=60.0, shadows=False)
        return drawn([lamp, dark((200.0, 100.0, 1.0), (0.0, 0.0, -60.0))], Fog(color=(1.0, 1.0, 1.0), extinction=0.03, ambientIntensity=0.0, anisotropy=0.0,
                                                                               hazeSource='color'), frames=16).mean(axis=2)

    lit, off = glow(1.0), glow(0.0)
    centre, ring = lit[31:34, 31:34].mean(), lit[31:34, 8:14].mean()
    assert centre > 3.0 * ring and ring > 0.0005, (centre, ring)
    assert np.abs(off).max() < 1e-3


def test_the_glow_about_a_lamp_follows_the_integral_where_the_grid_is_far_too_coarse_for_it():
    from OpenGLContext.scenegraph.basenodes import PointLight  # noqa: PLC0415 kept with its use

    lamp = PointLight(location=(0.0, 0.0, -12.0), intensity=80.0, attenuation=(0.0, 0.0, 1.0), radius=60.0, shadows=False)
    fog = Fog(color=(1.0, 1.0, 1.0), extinction=0.03, ambientIntensity=0.0, anisotropy=0.0, hazeSource='color')
    picture = drawn([lamp, dark((200.0, 100.0, 1.0), (0.0, 0.0, -60.0))], fog, frames=16, fog={'grid': ([8, 5, 8])}).mean(axis=2)
    medium = atmosphere.Atmosphere(0.03, 0.0, 0.0, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), Aerial())
    row = np.zeros(24, np.float32)
    row[:4] = (2.0, 80.0, 60.0, 1.0)
    row[4:7] = 1.0
    row[8:11] = (0.0, 0.0, -12.0)
    row[16:19] = (0.0, 0.0, 1.0)
    for column in (27, 29, 36):
        x = ((column + 0.5) / (SIZE[0] / 2.0) - 1.0) * math.tan(FOV / 2.0)
        direction = np.array([x, -(32.5 / 32.0 - 1.0) * math.tan(FOV / 2.0) * 0.0, -1.0])
        direction /= np.linalg.norm(direction)
        expected = atmosphere.light_scatter(row, direction=direction, end=RANGE * float(np.linalg.norm([x, 0.0, 1.0])), atmosphere=medium, anisotropy=0.0,
                                            eye_to_world=np.identity(4)).mean()
        assert picture[31:33, column].mean() == pytest.approx(expected, rel=0.25), column
