"""Reflections traced by ray query in the raster pass of an ``api='vulkan'`` context (``reflections.method='rays'``).

A mirror floor seen from above and in front, and a panel high behind it that is
above the top of the view: what the floor shows of the panel, no screen-space
trace has to find it with.
"""
import logging
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from PIL import Image  # noqa: E402 after the skip

from OpenGLContext.passes import webgpudebug  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, PointLight, Shape, Transform, UnlitMaterial, Viewpoint, Zone, ZoneEnvironment,
)
from OpenGLContext.scenegraph.imagedata import ImageDataTexture  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable, webgpu_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (64, 64)
#: The pixel of the floor that mirrors the middle of the panel.
MIRRORED = (41, 32)
PANEL_AT = (0.0, 6.0, -4.0)


def mirror(roughness=0.04):
    return Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=roughness))


def red():
    return Appearance(material=UnlitMaterial(emissiveColor=(1.0, 0.0, 0.0)))


def panel(appearance=None, at=PANEL_AT, size=(4.0, 1.5, 0.2), **placement):
    return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=appearance or red())], **placement)


def scene(*things, floor=None):
    return [
        Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))),
        NavigationInfo(headlight=False),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(20.0, 0.2, 20.0)), appearance=floor or mirror())]),
        *things,
    ]


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def opened(children, api='vulkan', **definition):
    reason = vulkan_unavailable(prefer='software') if api == 'vulkan' else webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    definition = merged({'reflections': {'method': 'rays'}}, definition)
    definition.setdefault('ibl', 'off')
    return scene_context(children, size=SIZE, api=api, software=True, **definition)


def settled(context, frames=3):
    for _ in range(frames):
        picture = drawn_image(context)
    device = context.windowsystem.device
    assert not list(getattr(device, 'messages', []))
    return picture.astype(float)


def drawn(children, api='vulkan', frames=3, **definition):
    """The picture the scene settles to."""
    with opened(children, api, **definition) as context:
        device = context.windowsystem.device
        if api == 'vulkan' and not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        return settled(context, frames)


def test_the_floor_mirrors_a_panel_that_is_out_of_view():
    found = drawn(scene(panel()))[MIRRORED]
    assert found[0] > 100 and found[1] < 40 and found[2] < 40, found


def test_the_screen_space_trace_alone_finds_nothing_of_it():
    found = drawn(scene(panel()), reflections={'method': 'screen'}, ibl='analytic')[MIRRORED]
    assert abs(found[0] - found[1]) < 20, found


def test_the_panel_stands_in_front_of_the_environment():
    found = drawn(scene(panel()), ibl='analytic')[MIRRORED]
    assert found[0] > 100 and found[1] < 40, found


def test_a_surface_rougher_than_the_limit_takes_no_reflection():
    found = drawn(scene(panel(), floor=mirror(roughness=0.9)), reflections={'maxRoughness': 0.5})[MIRRORED]
    assert found.max() < 30, found


def test_the_panel_is_mirrored_with_its_texture():
    green = ImageDataTexture(image=Image.new('RGB', (4, 4), (0, 255, 0)))
    found = drawn(scene(panel(Appearance(material=UnlitMaterial(emissiveColor=(1.0, 1.0, 1.0), emissiveTexture=green)))))[MIRRORED]
    assert found[1] > 100 and found[0] < 40, found


def test_the_part_of_a_texture_at_the_hit_is_what_is_mirrored():
    """The image is red on its left half and blue on its right, and the floor shows each side on its own side."""
    image = Image.new('RGB', (8, 8), (255, 0, 0))
    image.paste((0, 0, 255), (4, 0, 8, 8))
    halves = Appearance(material=UnlitMaterial(emissiveColor=(1.0, 1.0, 1.0), emissiveTexture=ImageDataTexture(image=image)))
    found = drawn(scene(panel(halves)))[MIRRORED[0]]
    left, right = found[26], found[38]
    assert left[0] > 2 * left[2] and right[2] > 2 * right[0], (left, right)


def lit_blue():
    return Appearance(material=PhysicalMaterial(baseColor=(0.0, 0.0, 0.8), metallic=0.0, roughness=1.0))


def toward_the_panel():
    return DirectionalLight(direction=(0.0, 0.0, -1.0), intensity=3.0)


def test_a_lit_surface_is_mirrored_lit():
    found = drawn(scene(toward_the_panel(), panel(lit_blue())))[MIRRORED]
    assert found[2] > 60 and found[0] < 0.5 * found[2], found


def test_a_turned_surface_is_lit_by_its_turned_normal():
    """A slab thin along x, turned to face the light: its normal reaches the world through the instance's transform."""
    turned = panel(lit_blue(), size=(0.2, 1.5, 4.0), rotation=(0.0, 1.0, 0.0, math.pi / 2))
    found = drawn(scene(toward_the_panel(), turned))[MIRRORED]
    assert found[2] > 60, found


def test_what_shades_a_surface_shades_its_reflection():
    def from_above():
        return DirectionalLight(direction=(0.0, -1.0, -1.0), intensity=4.0)

    # A slab over the panel, between it and the light, and above the rays from the floor to the panel.
    slab = panel(at=(0.0, 7.5, -2.4), size=(8.0, 0.2, 2.0))
    lit = drawn(scene(from_above(), panel(lit_blue())))[MIRRORED]
    shaded = drawn(scene(from_above(), panel(lit_blue()), slab))[MIRRORED]
    assert shaded[2] < 0.5 * lit[2], (shaded, lit)


def test_a_zone_about_a_surface_lights_its_reflection():
    dim = Transform(translation=PANEL_AT, children=[Zone(size=(6.0, 3.0, 2.0), settings=[ZoneEnvironment(intensity=0.0)])])
    lit = drawn(scene(panel(lit_blue())), ibl='analytic')[MIRRORED]
    dimmed = drawn(scene(panel(lit_blue()), dim), ibl='analytic')[MIRRORED]
    assert dimmed[2] < 0.5 * lit[2], (dimmed, lit)


def test_a_light_that_does_not_reach_a_surface_does_not_light_its_reflection():
    light = DirectionalLight(direction=(0.0, 0.0, -1.0), intensity=3.0, **{'global': False})
    scoped = Transform(children=[light])
    found = drawn(scene(scoped, panel(lit_blue())))[MIRRORED]
    assert found[2] < 30, found


def test_repeated_shapes_are_mirrored():
    """Shapes drawn together as one instanced batch, which the pass keeps apart from its single draws."""
    shape = Shape(geometry=Box(size=(4.0, 1.5, 0.2)), appearance=red())
    children = [Transform(translation=PANEL_AT, children=[shape])]
    children.extend(Transform(translation=(0.0, 6.0, -40.0 - 3.0 * number), children=[shape]) for number in range(40))
    found = drawn(scene(*children))[MIRRORED]
    assert found[0] > 100 and found[1] < 40, found


def test_a_reflection_follows_what_moves():
    moved = panel()
    with opened(scene(moved)) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('no ray queries')
        before = settled(context)[MIRRORED]
        moved.translation = (40.0, 6.0, -4.0)
        after = settled(context, 40)[MIRRORED]
    assert before[0] > 100 and after[0] < 40, (before, after)


def test_a_surface_in_view_is_mirrored_as_it_was_drawn():
    """A panel low enough to be seen is mirrored in the colour the frame before gave it."""
    low = panel(at=(0.0, 0.75, -3.0))
    picture = drawn(scene(low), frames=6)
    red_pixels = np.argwhere((picture[..., 0] > 100) & (picture[..., 1] < 40))
    rows = np.unique(red_pixels[:, 0])
    assert len(rows) > 8, rows


def test_switching_the_option_off_leaves_the_floor_dark():
    with opened(scene(panel())) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('no ray queries')
        before = settled(context)[MIRRORED]
        context.contextDefinition.reflections.method = 'off'
        after = settled(context)[MIRRORED]
    assert before[0] > 100 and after.max() < 30, (before, after)


def test_a_device_with_no_ray_queries_draws_without_them_and_says_so_once(caplog):
    caplog.set_level(logging.INFO)
    found = drawn(scene(panel()), api='webgpu')[MIRRORED]
    assert np.all(found < 30), found
    assert caplog.text.count('reflections.method rays is off') == 1


def test_traced_reflections_make_the_first_level_of_the_depth_pyramid_alone(monkeypatch):
    """No pass of a frame with traced reflections reads a level above the first; one that traces through the pyramid asks for the rest."""
    from OpenGLContext.passes import webgpureflections

    recorded = []
    original = webgpureflections.WebGPUHiZ._record
    monkeypatch.setattr(webgpureflections.WebGPUHiZ, '_record', lambda self, frame, depth, texture, until: recorded.append(until) or original(self, frame, depth, texture, until))
    with opened(scene(panel()), occlusion={'method': 'off'}) as context:
        for _ in range(3):
            drawn_image(context)
        assert recorded and set(recorded) == {1}
    recorded.clear()
    with opened(scene(panel()), reflections={'method': 'screen'}, occlusion={'method': 'off'}) as context:
        for _ in range(3):
            drawn_image(context)
        assert recorded and max(recorded) > 1


def lamps_over_the_panel(bright_at):
    """Nine point lights that cast, the one at place ``bright_at`` of them bright and above the panel, and the rest dim and far: the first eight have a ray of their own, the ninth is sampled."""
    found = []
    for number in range(9):
        if number == bright_at:
            found.append(PointLight(location=(0.0, 10.0, -2.0), intensity=60.0, attenuation=(0.0, 0.0, 1.0), radius=40.0, shadows=True))
        else:
            found.append(PointLight(location=(30.0 + number, 30.0, 30.0), intensity=0.001, attenuation=(0.0, 0.0, 1.0), radius=1.0, shadows=True))
    return found


def shaded_share(bright_at):
    """What a slab between the lamp and the panel leaves of the panel's reflection."""
    slab = panel(at=(0.0, 7.5, -2.4), size=(8.0, 0.2, 2.0))
    options = dict(shadowing={'method': 'rays'})
    lit = drawn(scene(*lamps_over_the_panel(bright_at), panel(lit_blue())), **options)[MIRRORED]
    shaded = drawn(scene(*lamps_over_the_panel(bright_at), panel(lit_blue()), slab), **options)[MIRRORED]
    return shaded[2], lit[2]


def test_a_light_with_a_ray_of_its_own_is_shadowed_in_the_reflection_of_what_it_lights():
    shaded, lit = shaded_share(0)
    assert lit > 30 and shaded < 0.5 * lit, (shaded, lit)


def test_a_sampled_light_lights_the_reflection_of_what_it_reaches_whole():
    shaded, lit = shaded_share(8)
    assert lit > 30 and shaded > 0.8 * lit, (shaded, lit)


def closed_room():
    """Walls and a ceiling about the scene, through which none of the environment's light comes in."""
    grey = Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.7, 0.7), metallic=0.0, roughness=1.0))

    def wall(at, size):
        return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=grey)])

    return [
        wall((-10.1, 5.0, 0.0), (0.2, 12.0, 20.4)), wall((10.1, 5.0, 0.0), (0.2, 12.0, 20.4)),
        wall((0.0, 5.0, -10.1), (20.4, 12.0, 0.2)), wall((0.0, 5.0, 10.1), (20.4, 12.0, 0.2)),
        wall((0.0, 10.1, 0.0), (20.4, 0.2, 20.4)),
    ]


def test_a_surface_the_environment_does_not_reach_is_mirrored_without_its_light():
    """With the bounce light traced, a hit takes the light the bounce light's cache holds where it is, as the surface drawn on screen does."""
    options = dict(ibl='analytic', gi={'method': 'rays'})
    open_air = drawn(scene(panel(lit_blue())), frames=18, **options)[MIRRORED]
    enclosed = drawn(scene(panel(lit_blue()), *closed_room()), frames=18, **options)[MIRRORED]
    assert open_air[2] > 30 and enclosed[2] < 0.3 * open_air[2], (enclosed, open_air)


def test_a_still_view_keeps_its_reflection_where_it_is():
    """The frames a still view averages are each found where the surface was: the reflection of a mirror settles where its first frames put it."""
    with opened(scene(panel())) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('no ray queries')
        early = settled(context, 6)
        late = settled(context, 60)
    region = (slice(24, 60), slice(8, 56))
    assert np.abs(late - early)[region].mean() < 2.0, np.abs(late - early)[region].mean()
    assert late[MIRRORED][0] > 0.9 * early[MIRRORED][0], (late[MIRRORED], early[MIRRORED])


def test_a_still_view_averages_out_the_grain_of_a_rough_reflection():
    """A rough lobe's rays find the panel now and then: a still view averages them over enough frames that one frame is much like the next."""
    with opened(scene(panel(), floor=mirror(roughness=0.35))) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('no ray queries')
        before = settled(context, 48)
        after = settled(context, 1)
    region = (slice(30, 56), slice(16, 48))
    assert after[region][..., 0].mean() > 15, after[region][..., 0].mean()
    assert np.abs(after - before)[region].mean() < 0.6, np.abs(after - before)[region].mean()


def test_a_ray_that_leaves_the_scene_brings_the_sky_it_went_toward():
    """A miss that keeps the surface's environment light keeps the sky of the whole lobe, the part the scene blocks included."""
    with opened(scene(panel()), ibl='analytic', reflections={'rayShare': 1}) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        settled(context)
        traced = webgpudebug.read(context, 'reflections.traced')
    # the floor's rays toward the sky about the panel: each found something, and it is the sky's light
    height, width = traced.shape[:2]
    low = traced[int(height * 0.75):, :]
    assert (low[..., 3] == 1.0).all(), low[..., 3].min()
    assert low[..., :3].max() > 0.05


def test_a_rough_surface_traces_a_ray_for_every_pixel():
    """A rough lobe samples directions below the surface.  A pixel without a ray keeps the environment's specular light, unoccluded."""
    with opened(scene(panel(), floor=mirror(roughness=0.55)), ibl='analytic', reflections={'rayShare': 1}) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        settled(context)
        traced = webgpudebug.read(context, 'reflections.traced')
    low = traced[int(traced.shape[0] * 0.5):, :]
    assert (low[..., 3] == 1.0).all(), float((low[..., 3] != 1.0).mean())


def upright_glass():
    """A clear pane facing the eye, standing on the floor, with what it mirrors behind the camera."""
    glass = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.04, transmission=1.0, ior=1.5)
    return panel(Appearance(material=glass), at=(0.0, 1.0, 0.0), size=(3.0, 2.0, 0.05), rotation=(1.0, 0.0, 0.0, -math.radians(35.0)))


def test_glass_mirrors_what_stands_behind_the_eye():
    # A wall of light behind the camera: the pane is tipped to face the eye, so its reflected ray goes back past it.
    bright = Appearance(material=UnlitMaterial(emissiveColor=(1.0, 0.0, 0.0)))
    behind = panel(bright, at=(0.0, 12.0, 10.0), size=(20.0, 30.0, 0.2))
    dark = drawn(scene(upright_glass(), floor=mirror(roughness=1.0)), frames=8, transmission='full', reflections={'maxRoughness': 0.5})
    lit = drawn(scene(upright_glass(), behind, floor=mirror(roughness=1.0)), frames=8, transmission='full', reflections={'maxRoughness': 0.5})
    within = (slice(2, 20), slice(16, 48))
    gain = lit[within].mean(axis=(0, 1)) - dark[within].mean(axis=(0, 1))
    assert gain[0] > 20.0 and gain[1] < 10.0, gain


def from_far_away(children, times, near):
    """``children`` seen through a lens ``times`` longer from ``times`` as far along the view, so that neighbouring pixels of the depth
    buffer are nearer together than it can tell apart."""
    pitch = math.radians(35.0)
    aimed = (0.0, 0.0, 6.0 - 3.0 / math.tan(pitch))
    distance = times * 3.0 / math.sin(pitch)
    viewpoint = Viewpoint(position=(0.0, distance * math.sin(pitch), aimed[2] + distance * math.cos(pitch)),
                          orientation=(1.0, 0.0, 0.0, -pitch), fieldOfView=0.785 / times,
                          nearDistance=near, farDistance=10.0 * distance)
    return [viewpoint, *children[1:]]


def test_a_mirror_far_from_a_long_lens_shows_the_panel_without_lines():
    """The rays of a reflection start off the triangle the depth buffer shows, found where the buffer cannot tell adjacent pixels apart."""
    found = drawn(from_far_away(scene(panel()), 100.0, 0.125))[48:62, 8:56]
    assert found[..., 0].min() > 100 and found[..., 1].max() < 40, found[..., 0].mean(axis=1)
