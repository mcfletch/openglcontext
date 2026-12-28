"""Volumetric fog and light shafts in the raster pass of an ``api='vulkan'`` context (``fog.enabled``).

The scenes are small and their pictures are read in linear light.  A wall that gives its own light is seen through a medium that
absorbs or scatters, so the picture can be compared with the arithmetic of a homogeneous medium: what is behind a medium of
extinction s and depth d keeps ``exp(-s * d)`` of its light, and what the medium scatters from an even light is ``L * (1 - exp(-s * d))``.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext import contextdefinition  # noqa: E402 after the skip
from OpenGLContext.passes import fogvolume  # noqa: E402 after the skip
from OpenGLContext.passes.device import fogpasses  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, PointLight, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.fog import Fog  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable, webgpu_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (64, 64)
MIDDLE = (slice(28, 36), slice(28, 36))


def wall(distance, emissive=(1.0, 1.0, 1.0)):
    """A wall across the view, `distance` metres from the eye along its centre, that gives light of its own and reflects none."""
    material = PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), emissiveColor=emissive, metallic=0.0, roughness=1.0)
    return Transform(translation=(0.0, 0.0, -distance), children=[
        Shape(geometry=Box(size=(80.0, 80.0, 0.2)), appearance=Appearance(material=material))])


def scene(*things, fog=None):
    return [Viewpoint(position=(0.0, 0.0, 0.0)), NavigationInfo(headlight=False), *([fog] if fog is not None else []), *things]


def linear(picture):
    """The picture's light, 0 to 1, where it is encoded as sRGB."""
    encoded = picture.astype(float) / 255.0
    return np.where(encoded <= 0.04045, encoded / 12.92, ((encoded + 0.055) / 1.055) ** 2.4)


def opened(children, api='vulkan', **definition):
    reason = vulkan_unavailable(prefer='software') if api == 'vulkan' else webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    definition = merged({'fog': {'enabled': True}}, definition)
    return scene_context(children, size=SIZE, api=api, software=True, ibl='off', toneMapping='none', colorSpace='linear', **definition)


def settled(context, frames=12):
    if context.windowsystem.device.api == 'vulkan' and not context.windowsystem.device.ray_queries:
        pytest.skip('no ray queries')
    for _ in range(frames):
        picture = drawn_image(context)
    assert not list(getattr(context.windowsystem.device, 'messages', []))
    return linear(picture).mean(axis=2)


def drawn(children, api='vulkan', frames=12, **definition):
    with opened(children, api, **definition) as context:
        return settled(context, frames)


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def test_a_medium_absorbs_what_is_behind_it():
    picture = drawn(scene(wall(20.0), fog=Fog(extinction=0.05, ambientIntensity=0.0)))
    assert picture[MIDDLE].mean() == pytest.approx(math.exp(-0.05 * 19.9), rel=0.08)


def test_a_wall_in_the_distance_keeps_less_of_its_light_than_one_near():
    near = drawn(scene(wall(5.0), fog=Fog(extinction=0.05, ambientIntensity=0.0)))[MIDDLE].mean()
    far = drawn(scene(wall(30.0), fog=Fog(extinction=0.05, ambientIntensity=0.0)))[MIDDLE].mean()
    assert near == pytest.approx(math.exp(-0.05 * 4.9), rel=0.08)
    assert far == pytest.approx(math.exp(-0.05 * 29.9), rel=0.15)


def test_the_medium_scatters_the_even_light_it_is_given():
    picture = drawn(scene(wall(20.0, emissive=(0.0, 0.0, 0.0)), fog=Fog(extinction=0.05, ambientIntensity=0.5)))
    assert picture[MIDDLE].mean() == pytest.approx(0.5 * (1.0 - math.exp(-0.05 * 19.9)), rel=0.1)


def test_the_density_scale_multiplies_the_extinction():
    picture = drawn(scene(wall(20.0), fog=Fog(extinction=0.025, ambientIntensity=0.0)), fog={'density': 2.0})
    assert picture[MIDDLE].mean() == pytest.approx(math.exp(-0.05 * 19.9), rel=0.08)


@pytest.mark.parametrize('environment, options, halos', [
    (None, {}, 3), (None, {'fog': {'haloLights': 1}}, 1), (None, {'fog': {'haloLights': 0}}, 0),
    ('2', {}, 2), ('2', {'fog': {'haloLights': 1}}, 1),
])
def test_the_definition_and_the_environment_limit_the_lights_integrated_along_the_view_rays(monkeypatch, environment, options, halos):
    if environment is not None:
        monkeypatch.setenv('OPENGLCONTEXT_FOG_HALO_LIGHTS', environment)
    split, seen = fogvolume.halo_split, []

    def counted(*arguments):
        found = split(*arguments)
        seen.append(len(found.halos))
        return found

    monkeypatch.setattr(fogvolume, 'halo_split', counted)
    lamps = [PointLight(location=(x, 0.0, -5.0)) for x in (-1.0, 0.0, 1.0)]
    drawn(scene(wall(20.0), *lamps, fog=Fog(extinction=0.02)), frames=2, shadows=False, **options)
    assert set(seen) == {halos}


def halo_quadrature(position, radius, direction, extinction, end, steps=20_000):
    """What a lamp of constant attenuation that reaches ``radius`` metres scatters along a ray through a medium of no anisotropy, by the midpoint rule."""
    t = (np.arange(steps) + 0.5) * end / steps
    inside = np.linalg.norm(np.asarray(position)[None, :] - t[:, None] * direction[None, :], axis=1) <= radius
    return float((inside * extinction * np.exp(-extinction * t) / (4.0 * math.pi)).sum() * end / steps)


def test_a_lamp_s_halo_is_the_light_it_scatters_inside_its_reach():
    """A lamp reaching 3 m beside the view's axis, before a black wall: each pixel's light is the integral of what the lamp scatters to it.

    The rows are those whose rays pass the lamp a metre or more away.
    """
    position, radius, extinction, intensity = (0.6, 0.0, -10.0), 3.0, 0.2, 4.0
    lamp = PointLight(location=position, radius=radius, attenuation=(1.0, 0.0, 0.0), intensity=intensity)
    picture = drawn(scene(wall(30.0, emissive=(0.0, 0.0, 0.0)), lamp, fog=Fog(extinction=extinction, ambientIntensity=0.0, anisotropy=0.0)),
                    shadows=False)
    scale = math.tan(0.785398 / 2.0)
    for row in (20, 44):
        for column in range(16, 52, 3):
            x, y = ((column + 0.5) / SIZE[0] * 2.0 - 1.0) * scale, (1.0 - (row + 0.5) / SIZE[1] * 2.0) * scale
            direction = np.array([x, y, -1.0]) / math.sqrt(x * x + y * y + 1.0)
            expected = intensity * halo_quadrature(position, radius, direction, extinction, 29.9 * math.sqrt(x * x + y * y + 1.0))
            assert picture[row, column] == pytest.approx(expected, rel=0.06, abs=0.001), (row, column)


def pole_before_a_lamp():
    """A lamp reaching 3 m, a dark pole standing between it and the eye and a black wall behind: halos ending on two surfaces side by side."""
    pole = Transform(translation=(0.2, 0.0, -7.0), children=[
        Shape(geometry=Box(size=(0.3, 6.0, 0.3)), appearance=Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.0))))])
    lamp = PointLight(location=(0.6, 0.0, -10.0), radius=3.0, attenuation=(1.0, 0.0, 0.0), intensity=4.0)
    return scene(wall(30.0, emissive=(0.0, 0.0, 0.0)), pole, lamp, fog=Fog(extinction=0.2, ambientIntensity=0.0, anisotropy=0.0))


def test_the_halos_drawn_a_texel_a_block_are_the_halos_drawn_a_texel_a_pixel(monkeypatch):
    """The halo lights' scattering drawn at one pixel of each 2 x 2 block, about a pole whose edges cross the glow, against it drawn at every pixel."""
    blocks = drawn(pole_before_a_lamp(), shadows=False)
    monkeypatch.setattr(fogpasses, 'HALO_SCALE', 1)
    pixels = drawn(pole_before_a_lamp(), shadows=False)
    assert pixels.max() > 0.03
    difference = np.abs(blocks - pixels)
    assert difference.mean() < 0.0005 and difference.max() < 0.01, (difference.mean(), difference.max(), pixels.max())


@pytest.mark.parametrize('lamps', [0, 1])
def test_the_halos_are_drawn_at_a_texel_for_each_block_of_a_frame_that_has_them(monkeypatch, lamps):
    drawn_halos = []

    class Recording(fogpasses.ScreenPass):
        def __init__(self, device, module, entry, *arguments, **keywords):
            super().__init__(device, module, entry, *arguments, **keywords)
            self.entry = entry

        def run(self, frame, outputs, *arguments, **keywords):
            if self.entry == 'halo_fragment':
                drawn_halos.append((outputs[0].width, outputs[0].height))
            return super().run(frame, outputs, *arguments, **keywords)

    monkeypatch.setattr(fogpasses, 'ScreenPass', Recording)
    lamp = [PointLight(location=(0.6, 0.0, -10.0), radius=3.0)] * lamps
    drawn(scene(wall(30.0), *lamp, fog=Fog(extinction=0.05)), frames=3, shadows=False)
    assert drawn_halos == [(SIZE[0] // 2, SIZE[1] // 2)] * (3 * lamps)


def test_the_environment_sets_how_many_halo_lights_a_definition_starts_with(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_FOG_HALO_LIGHTS', '2')
    assert contextdefinition.ContextDefinition().fog.haloLights == 2


def test_the_medium_beyond_the_grid_continues_to_the_surface():
    picture = drawn(scene(wall(20.0), fog=Fog(extinction=0.05, ambientIntensity=0.0)), fog={'range': 8.0})
    assert picture[MIDDLE].mean() == pytest.approx(math.exp(-0.05 * 19.9), rel=0.1)


def test_a_medium_that_thins_with_height_lets_more_through_above():
    fog = Fog(extinction=0.06, ambientIntensity=0.0, heightFalloff=0.4, baseHeight=-1.0)
    picture = drawn(scene(wall(20.0), fog=fog))
    assert picture[2:8, 28:36].mean() > 1.5 * picture[56:62, 28:36].mean()


def test_a_scene_with_no_fog_is_drawn_as_it_is_without_the_option():
    plain = drawn(scene(wall(20.0)), fog={'enabled': False})
    assert np.array_equal(drawn(scene(wall(20.0))), plain)


def test_without_the_option_the_fog_fades_by_distance_as_before():
    fog = Fog(visibilityRange=40.0, color=(1.0, 0.0, 0.0), fogType='EXPONENTIAL')
    off = drawn(scene(wall(20.0), fog=fog), fog={'enabled': False})
    on = drawn(scene(wall(20.0), fog=fog))
    assert not np.allclose(off, on, atol=0.02)


def shaft_scene():
    """A sun straight down on air that a roof covers on the left of the view and leaves open on the right, before a dark wall."""
    roof = Transform(translation=(-30.0, 5.0, -20.0), children=[
        Shape(geometry=Box(size=(60.0, 0.2, 60.0)), appearance=Appearance(material=PhysicalMaterial(baseColor=(0.1, 0.1, 0.1))))])
    return scene(DirectionalLight(direction=(0.0, -1.0, 0.0), intensity=3.0), roof, wall(40.0, emissive=(0.0, 0.0, 0.0)),
                 fog=Fog(extinction=0.04, ambientIntensity=0.0, anisotropy=0.0))


@pytest.mark.parametrize('traced', [True, False], ids=['rays', 'shadow maps'])
def test_a_light_shows_in_the_air_it_reaches_and_not_in_the_air_it_does_not(traced):
    picture = drawn(shaft_scene(), shadowing={'method': 'rays' if traced else 'maps'}, shadows=True)
    left, right = picture[26:38, 4:20].mean(), picture[26:38, 44:60].mean()
    assert right > 4.0 * left + 0.01, (left, right)


def dusk_hall():
    """The hall of ``bin.mirrorhall`` in a haze, under a low sun through its windows and no other light."""
    from OpenGLContext.bin.mirrorhall import Hall  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph import basenodes, surfaces  # noqa: PLC0415 kept with its use
    hall = Hall()
    unwanted = (basenodes.DirectionalLight, basenodes.PointLight, basenodes.Viewpoint, basenodes.Background)
    return [
        basenodes.Viewpoint(position=(-7.2, 1.4, 3.5), orientation=(0.0, 1.0, 0.0, -1.745)),
        DirectionalLight(direction=(-0.88, -0.40, -0.25), color=(1.0, 0.66, 0.38), intensity=30.0),
        Fog(color=(1.0, 0.86, 0.70), extinction=0.045, anisotropy=0.45, ambientIntensity=0.04),
        basenodes.Background(skyColor=[(0.10, 0.12, 0.24), (0.55, 0.36, 0.30), (0.95, 0.62, 0.36)], skyAngle=[1.2, 1.5],
                             groundColor=[(0.10, 0.09, 0.08), (0.20, 0.15, 0.11)], groundAngle=[1.35]),
        *(node for node in hall.room() if not isinstance(node, unwanted)),
        *hall.floor(surfaces.pbr_material(hall.finish.floor, roughness=0.14), surfaces.pbr_material(hall.finish.border, roughness=0.18)),
    ]


@pytest.mark.parametrize('slices', ['as-timed', 'one-a-frame'])
def test_the_light_of_frames_drawn_before_the_ray_scene_is_built_is_not_kept(slices, monkeypatch):
    """The hall's meshes take frames to build into the ray scene, and the air they shade is lit meanwhile as if they were not there."""
    from OpenGLContext.passes.device import framedraws, rayrecords
    if slices == 'one-a-frame':
        # Slices of no time make one shape and one structure a frame, as a loaded machine does.
        for module, name in ((framedraws, 'LOADING_SECONDS'), (framedraws, 'STATIC_SECONDS'), (framedraws, 'STATIC_FREE_SECONDS'),
                             (rayrecords, 'LOADING_BUILD_SECONDS'), (rayrecords, 'BUILD_SECONDS')):
            monkeypatch.setattr(module, name, 0.0)
    with opened(dusk_hall(), shadowing={'method': 'rays'}, fog={'grid': ([40, 22, 32])}) as context:
        pictures, built = [], None
        # The structures are built in slices of wall-clock time, so the frame that finishes them depends on the machine's load.
        while built is None or len(pictures) < built + 30:
            pictures.append(linear(drawn_image(context)).mean(axis=2)[2:10, 30:60].mean())
            if built is None and not context.shapesPreparing():
                built = len(pictures) - 1
            assert len(pictures) < 400, 'the ray scene was never built'
        assert not list(getattr(context.windowsystem.device, 'messages', []))
    early = pictures[built + 9]
    assert early < 1.5 * pictures[-1] + 0.01, (built, early, pictures[-1])


def test_a_view_that_stays_as_it_is_settles(built_at_once):
    with opened(shaft_scene(), shadowing={'method': 'rays'}) as context:
        settled(context, 20)
        first = settled(context, 1)
        second = settled(context, 1)
    assert np.abs(first - second).max() < 0.01


def test_a_light_that_moves_is_followed():
    sun = DirectionalLight(direction=(0.0, -1.0, 0.0), intensity=3.0)
    children = scene(sun, wall(40.0, emissive=(0.0, 0.0, 0.0)), fog=Fog(extinction=0.04, ambientIntensity=0.0, anisotropy=0.0))
    with opened(children) as context:
        bright = settled(context, 30)[MIDDLE].mean()
        sun.intensity = 0.0
        dark = settled(context, 60)[MIDDLE].mean()
    assert bright > 0.01 and dark < 0.1 * bright, (bright, dark)


def test_a_device_that_cannot_run_it_draws_without():
    children = scene(wall(20.0), fog=Fog(extinction=0.05, ambientIntensity=0.0))
    with_option = drawn(children, api='webgpu')
    without = drawn(children, api='webgpu', fog={'enabled': False})
    assert np.array_equal(with_option, without)


@pytest.mark.parametrize('option', [{'gi': {'method': 'rays'}}, {'reflections': {'method': 'screen'}}], ids=['traced bounce', 'reflections'])
def test_the_frame_the_rays_read_back_is_the_light_before_the_medium(option):
    """What the reflections and the bounce light gather from the frame before is fogged once, by the pixel they are drawn at, and not again."""
    from OpenGLContext.passes.renderpass import device_pass  # noqa: PLC0415 kept with its use
    fog = Fog(extinction=0.05, ambientIntensity=0.0)
    with opened(scene(wall(20.0), fog=fog), **merged({'shadowing': {'method': 'rays'}}, option)) as context:
        settled(context, 14)
        kept = context.windowsystem.device.read_texture(device_pass(context).screen.frame_history.texture)    # noqa: SLF001 the frame before is the pass's own
    assert kept[28:36, 28:36, :3].mean() == pytest.approx(1.0, rel=0.1)


def test_the_sun_behind_a_wall_does_not_light_the_medium_in_front_of_it():
    """The slices are metres deep where the wall stands, so a cell that holds it reaches into the lit air behind; its point is held before the wall."""
    sun = DirectionalLight(direction=(0.0, 0.0, 1.0), intensity=5.0)
    picture = drawn(scene(wall(20.0, emissive=(0.0, 0.0, 0.0)), sun, fog=Fog(extinction=0.05, ambientIntensity=0.0)),
                    shadowing={'method': 'rays'}, fog={'grid': ((16, 16, 8))})
    assert picture.max() < 0.01
