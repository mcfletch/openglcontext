"""Diffuse global illumination traced by ray query in the raster pass of an ``api='vulkan'`` context (``gi.method='rays'``).

The scenes are lit by a sun and have no environment light, so that what lights a surface the sun does not reach is
what the rays gather from the surfaces it does: its colour, and what the surface that sends it is made of.
"""
import logging
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes import webgpurayfilter, webgpuraygi, webgpuscreenapply  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, PointLight, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable, webgpu_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (192, 192)
WHITE = (0.8, 0.8, 0.8)
RED = (0.8, 0.05, 0.05)


def material(colour, emissive=(0.0, 0.0, 0.0), strength=1.0):
    return Appearance(material=PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.9, emissiveColor=emissive, emissiveStrength=strength))


def block(at, size, colour=WHITE, **kwargs):
    return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=material(colour, **kwargs))])


def corner(wall=RED, sun=True, more=()):
    """A white floor, a wall at its left that the sun lights, and a white wall at its back that the sun only grazes.

    The camera looks at the back wall from the floor's open side.
    """
    return [
        Viewpoint(position=(0.0, 1.5, 3.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.4),
        NavigationInfo(headlight=False),
        *([DirectionalLight(direction=(-1.0, -0.45, 0.0), intensity=3.0)] if sun else []),
        block((0.0, -0.1, 0.0), (12.0, 0.2, 12.0)),
        block((-2.1, 2.0, 0.0), (0.2, 4.0, 12.0), wall),
        block((0.0, 2.0, -2.1), (12.0, 4.0, 0.2)),
        *more,
    ]


@pytest.fixture(autouse=True)
def validating(monkeypatch, built_at_once):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def opened(children, api='vulkan', **definition):
    reason = vulkan_unavailable(prefer='software') if api == 'vulkan' else webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    definition = merged({'gi': {'method': 'rays', 'far': 0.0}, 'shadowing': {'method': 'rays'}}, definition)
    definition.setdefault('ibl', 'off')
    return scene_context(children, size=SIZE, api=api, software=True, toneMapping='none', **definition)


#: The most frames a scene is given to build and settle: the engine says when it has (``Context.shapesPreparing`` and ``framesToConverge``), and a
#: scene that has not by then is a failure and not a wait.
LIMIT = 3000


def settled(context):
    """The picture of the context once it wants no more frames: its ray scene built, the grain gone and the light of the bounces gathered."""
    if context.windowsystem.device.api == 'vulkan' and not context.windowsystem.device.ray_queries:
        pytest.skip('no ray queries')
    picture = settled_image(context, limit=LIMIT)
    assert not list(getattr(context.windowsystem.device, 'messages', []))
    return picture.astype(float)


def drawn(children, api='vulkan', **definition):
    with opened(children, api, **definition) as context:
        return settled(context)


#: The frames a settled picture of the bounce light is averaged over.  Where the light comes from a small bright patch, few rays meet it, and the
#: mean of the settled picture varies by about 5 per cent from frame to frame over tens of frames (``docs/vulkan.rst``).
STILL_FRAMES = 64


def settled_light(children, **definition):
    """The mean linear light of the ``STILL_FRAMES`` frames the context draws once it wants no more, the channels averaged."""
    with opened(children, **definition) as context:
        pictures = [linear(settled(context))]
        pictures += [linear(drawn_image(context).astype(float)) for _ in range(STILL_FRAMES - 1)]
    return np.mean(pictures, axis=0).mean(axis=2)


#: The columns of the back wall beside its corner with the wall at the left, and away from it.
NEAR, FAR = (56, 80), (152, 184)


def back_wall(picture, columns):
    """The mean colour of the back wall's ``columns``, between the floor and the top of the view."""
    return picture[44:100, columns[0]:columns[1]].mean(axis=(0, 1))


def test_a_surface_the_sun_does_not_reach_is_lit_by_what_it_does():
    plain = drawn(corner(), gi={'method': 'off'})
    traced = drawn(corner())
    assert back_wall(plain, FAR).max() < 3.0, back_wall(plain, FAR)
    assert back_wall(traced, FAR).min() > 8.0, back_wall(traced, FAR)


def test_a_wall_that_is_lit_gives_its_colour_to_the_wall_beside_it():
    picture = drawn(corner())
    near, far = back_wall(picture, NEAR), back_wall(picture, FAR)
    assert near[0] / near[1] > 1.15 * far[0] / far[1], (near, far)
    assert near[0] / near[1] > 1.3, near


def test_a_white_wall_gives_none_of_it():
    picture = drawn(corner(WHITE))
    near = back_wall(picture, NEAR)
    assert near[0] / near[1] < 1.1, near


def test_a_surface_nothing_stands_near_is_lit_as_the_environment_lights_it():
    open_floor = [Viewpoint(position=(0.0, 4.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False),
                  block((0.0, -0.1, 0.0), (20.0, 0.2, 20.0))]
    plain = drawn(open_floor, gi={'method': 'off'}, ibl='analytic')
    traced = drawn(open_floor, ibl='analytic')
    # The analytic sky is lit by its colour in the direction of the normal; the rays average it over the hemisphere.
    assert np.abs(traced - plain).max() < 12.0, np.abs(traced - plain).max()


def under_the_sky(children, gi, sky):
    """The picture of ``children`` where the environment is ``sky``: the analytic studio sky, or a flat fill of 0.3 (``'flat'``)."""
    definition = {'ibl': 'analytic'} if sky == 'analytic' else {'ibl': 'off'}
    with opened(children, **merged({'gi': {'method': 'rays' if gi else 'off'}}, definition)) as context:
        if sky == 'flat':
            context.gltf_scene_ambient = 0.3
        return settled(context)


@pytest.mark.parametrize('sky', ['analytic', 'flat'])
def test_a_surface_under_an_open_sky_is_as_bright_with_the_bounce_light_as_without(sky):
    """The bounce light replaces the environment's diffuse light and must leave the exposure of what nothing covers as it was."""
    open_floor = [Viewpoint(position=(0.0, 4.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False),
                  block((0.0, -0.1, 0.0), (20.0, 0.2, 20.0))]
    plain = linear(under_the_sky(open_floor, False, sky)[80:112, 80:112]).mean()
    traced = linear(under_the_sky(open_floor, True, sky)[80:112, 80:112]).mean()
    assert 0.95 < traced / plain < 1.05, (traced, plain)


def leaf(at, size, translucent):
    """A thin white panel facing the camera that lets half the light behind it through, or none of it."""
    transmission = {'diffuseTransmission': 0.5, 'diffuseTransmissionColor': (1.0, 1.0, 1.0)} if translucent else {}
    return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=Appearance(material=PhysicalMaterial(
        baseColor=WHITE, metallic=0.0, roughness=0.9, **transmission)))])


@pytest.mark.parametrize('sky', ['analytic', 'flat'])
def test_a_surface_that_lets_light_through_is_as_bright_under_an_open_sky_with_the_bounce_light_as_without(sky):
    """The environment's light from behind a translucent surface is part of the diffuse light the bounce light replaces, and where nothing
    covers the surface the replacement is what it replaces."""
    open_floor = [Viewpoint(position=(0.0, 4.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False),
                  leaf((0.0, -0.1, 0.0), (20.0, 0.2, 20.0), True)]
    plain = linear(under_the_sky(open_floor, False, sky)[80:112, 80:112]).mean()
    traced = linear(under_the_sky(open_floor, True, sky)[80:112, 80:112]).mean()
    assert 0.9 < traced / plain < 1.1, (traced, plain)


def under_a_leaf(translucent, **definition):
    """The light on a floor in the shade of a leaf, a single sheet the sun lights from above and that faces the floor, seen from between them,
    so that the leaf is out of sight."""
    from OpenGLContext.scenegraph import surfaces  # noqa: PLC0415 after the skip
    transmission = {'diffuseTransmission': 0.5, 'diffuseTransmissionColor': (1.0, 1.0, 1.0)} if translucent else {}
    sheet = surfaces.shape(surfaces.panel(4.0, 4.0), PhysicalMaterial(baseColor=WHITE, metallic=0.0, roughness=0.9, **transmission),
                           (0.0, 3.0, 0.0), (1.0, 0.0, 0.0, math.pi / 2))
    children = [
        Viewpoint(position=(0.0, 1.5, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=1.0), NavigationInfo(headlight=False),
        DirectionalLight(direction=(0.0, -1.0, 1e-4), intensity=3.0),
        block((0.0, -0.1, 0.0), (12.0, 0.2, 12.0)),
        sheet,
    ]
    return linear(drawn(children, **definition)[64:128, 64:128]).mean()


def test_a_ray_that_meets_the_shaded_side_of_a_translucent_surface_finds_it_lit_through():
    """The sun lights a translucent panel through to its shaded side, which lights the floor beneath it.  The rays meet the panel out of sight
    and shade it where they meet it, as the reference trace does: the light the panel adds to the floor is the reference's to 25 per cent."""
    added = under_a_leaf(True) - under_a_leaf(False)
    reference = under_a_leaf(True, gi={'reference': 4}) - under_a_leaf(False, gi={'reference': 4})
    assert reference > 0.02, reference
    assert 0.75 * reference < added < 1.25 * reference, (added, reference)


def closed_room(translucent):
    """A panel in the middle of a closed box of dark walls, seen from inside the box: nothing of the environment reaches either side of it."""
    side, thick = 2.0, 0.2

    def wall(at, size):
        return block(at, size, (0.05, 0.05, 0.05))
    return [
        Viewpoint(position=(0.0, 0.0, 1.5), fieldOfView=1.2), NavigationInfo(headlight=False),
        wall((0, -side - thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((0, side + thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((-side - thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((side + thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((0, 0, -side - thick / 2), (2 * side, 2 * side, thick)), wall((0, 0, side + thick / 2), (2 * side, 2 * side, thick)),
        leaf((0.0, 0.0, 0.0), (1.0, 1.0, 0.02), translucent),
    ]


def lamps_outside_a_closed_room(count):
    """A closed box of white walls seen from inside, with ``count`` point lights that cast shadows outside its left wall.

    The first :data:`~OpenGLContext.passes.webgpurayshadows.OWN_RAYS` of them trace a ray each and the rest have a sampled shadow; the inside
    of the box faces them, and the wall between keeps their light out.
    """
    side, thick = 2.0, 0.2
    lamps = [PointLight(location=(-side - 1.0, -1.5 + 0.375 * number, 0.0), intensity=4.0, attenuation=(0.0, 0.0, 1.0), radius=20.0,
                        shadows=True) for number in range(count)]
    return [
        Viewpoint(position=(0.0, 0.0, 1.5), fieldOfView=1.2), NavigationInfo(headlight=False), *lamps,
        block((0, -side - thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        block((0, side + thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        block((-side - thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        block((side + thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        block((0, 0, -side - thick / 2), (2 * side, 2 * side, thick)), block((0, 0, side + thick / 2), (2 * side, 2 * side, thick)),
    ]


def test_the_reference_trace_keeps_out_the_light_of_lamps_with_sampled_shadows_behind_a_wall():
    """Nine lamps that cast stand outside a closed room: eight trace rays of their own and the ninth has a sampled shadow.  The paths of the
    reference trace shadow every lamp that casts, so the room is as dark with the lamps as without them, as the cache finds it."""
    dark = linear(drawn(lamps_outside_a_closed_room(0), ibl='flat', gi={'reference': 4})).mean()
    reference = linear(drawn(lamps_outside_a_closed_room(9), ibl='flat', gi={'reference': 4})).mean()
    cached = linear(drawn(lamps_outside_a_closed_room(9), ibl='flat')).mean()
    assert reference < dark + 0.01, (reference, dark)
    assert cached < dark + 0.01, (cached, dark)


def test_what_covers_both_sides_of_a_surface_that_lets_light_through_takes_the_environment_from_both():
    """In a closed room the environment lights neither side of a panel, so the light that passes through a translucent one from behind is
    taken away with the light in front: it is as dark as an opaque one, where without the bounce light it is lit by the flat fill."""
    plain = linear(under_the_sky(closed_room(True), False, 'flat')[72:120, 72:120]).mean()
    opaque = linear(under_the_sky(closed_room(False), True, 'flat')[72:120, 72:120]).mean()
    translucent = linear(under_the_sky(closed_room(True), True, 'flat')[72:120, 72:120]).mean()
    assert opaque < 0.1 * plain, (opaque, plain)
    assert translucent < opaque + 0.05 * plain, (translucent, opaque, plain)


def test_a_surface_the_cache_lights_is_as_bright_under_an_open_sky_as_without_the_bounce_light():
    """A pixel farther from the eye than ``gi.far`` takes the light of the cache, which has the environment's light where nothing covers it."""
    open_floor = [Viewpoint(position=(0.0, 4.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False),
                  block((0.0, -0.1, 0.0), (20.0, 0.2, 20.0))]
    plain = linear(drawn(open_floor, gi={'method': 'off'}, ibl='analytic')[80:112, 80:112]).mean()
    cached = linear(drawn(open_floor, ibl='analytic', gi={'far': 1.0})[80:112, 80:112]).mean()
    assert 0.95 < cached / plain < 1.05, (cached, plain)


def test_a_wall_that_stands_in_the_sky_is_as_bright_on_the_side_that_is_open_as_without_the_bounce_light():
    """A vertical wall of an open field sees the sky over a half of its hemisphere and the ground under it, as the flat fill of the environment
    has it, and the ground is as the sky: the wall is as bright as it is without the bounce light."""
    field = [Viewpoint(position=(0.0, 1.5, 4.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.0), NavigationInfo(headlight=False),
             block((0.0, 2.0, 0.0), (0.2, 4.0, 40.0)), block((0.0, -0.1, 0.0), (40.0, 0.2, 40.0))]
    field[0] = Viewpoint(position=(4.0, 2.0, 0.0), orientation=(0.0, 1.0, 0.0, math.pi / 2), fieldOfView=0.8)
    plain = linear(under_the_sky(field, False, 'flat')[60:130, 60:130]).mean()
    traced = linear(under_the_sky(field, True, 'flat')[60:130, 60:130]).mean()
    # The flat fill is the same on every side and the floor, a surface of albedo 0.8 under a sky of 0.3, gives the wall only what it reflects
    # of what reaches it: the sky above and the ground below, of a half each.  The wall is lit by 0.3 above its horizon, and by 0.8 * 0.3 times
    # the share of the sky the ground has below it.
    assert 0.8 * plain < traced < 1.15 * plain, (traced, plain)


def open_box(side, albedo, thick=0.2):
    """A box of walls of ``albedo`` that nothing covers, whose inside is the cube [-side, side]^3, seen from far above."""
    def wall(at, size):
        return block(at, size, (albedo,) * 3)
    return [
        Viewpoint(position=(0.0, 5.5, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=1.6), NavigationInfo(headlight=False),
        wall((0, -side - thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((-side - thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)), wall((side + thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((0, 0, -side - thick / 2), (2 * side, 2 * side, thick)), wall((0, 0, side + thick / 2), (2 * side, 2 * side, thick)),
    ]


@pytest.mark.parametrize('albedo', [0.3, 0.5])
def test_a_box_open_to_a_flat_sky_settles_to_its_radiosity(albedo):
    """Each patch of the walls is its albedo times the light of the sky through the opening and of the other patches: with the opening a surface
    of the sky's radiance, the radiosity of the enclosure is what the picture shows, to the exposure of the open sky."""
    side, sky = 3.0, 0.3
    picture = linear(under_the_sky(open_box(side, albedo), True, 'flat')).mean(axis=2)
    centres, normals, faces, step = cube_patches(side, 12)
    open_lid = faces == 2
    radiance = radiosity(centres, normals, step, np.where(open_lid, 0.0, albedo), np.where(open_lid, sky, 0.0))
    seen = view_of_cube(picture, side, 5.5, 1.6)
    shown, expected = 0.0, 0.0
    for row, column, point in seen:
        there = radiance[np.argmin(((centres - point) ** 2).sum(1))]
        shown += picture[row, column]
        expected += there
    assert len(seen) > 400
    assert 0.88 < shown / expected < 1.12, (shown / expected, shown / len(seen), expected / len(seen))


def test_what_covers_a_surface_takes_the_environment_from_it():
    open_floor = [Viewpoint(position=(0.0, 4.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False),
                  block((0.0, -0.1, 0.0), (20.0, 0.2, 20.0))]
    covered = open_floor + [block((0.0, 4.5, 0.0), (200.0, 0.2, 200.0), (0.05, 0.05, 0.05))]
    bare = drawn(open_floor, ibl='analytic')[80:112, 80:112].mean()
    under = drawn(covered, ibl='analytic')[80:112, 80:112].mean()
    assert under < 0.4 * bare, (under, bare)


def test_nothing_farther_than_the_range_is_gathered():
    full = back_wall(drawn(corner()), FAR).mean()
    short = back_wall(drawn(corner(), gi={'range': 0.5}), FAR).mean()
    assert short < 0.1 * full, (short, full)


def test_an_emissive_surface_lights_what_is_near_it():
    lamp = [block((0.0, 1.0, -1.0), (0.4, 1.0, 0.4), (0.0, 0.0, 0.0), emissive=(0.0, 6.0, 0.0))]
    lit = drawn(corner(WHITE, sun=False, more=lamp))[40:100, 80:120].mean(axis=(0, 1))
    plain = drawn(corner(WHITE, sun=False, more=lamp), gi={'method': 'off'})[40:100, 80:120].mean(axis=(0, 1))
    assert lit[1] > 1.5 * lit[0] and lit[1] > plain[1] + 5.0, (lit, plain)


def test_the_intensity_scales_the_light():
    one = back_wall(drawn(corner()), FAR).mean()
    two = back_wall(drawn(corner(), gi={'intensity': 2.0}), FAR).mean()
    assert 1.4 < two / one < 3.0, (one, two)


def test_a_settled_picture_has_little_grain():
    picture = drawn(corner())[44:96, 88:176].mean(axis=2)
    # The second difference along a row leaves the slope of the light across the wall out.
    grain = np.diff(picture, n=2, axis=1).std()
    assert grain < 1.5, grain


def test_the_light_follows_what_moves():
    wall = block((-2.1, 2.0, 0.0), (0.2, 4.0, 12.0), RED)
    children = corner()
    children[4] = wall
    with opened(children) as context:
        before = back_wall(settled(context), NEAR)
        wall.translation = (-40.0, 2.0, 0.0)
        after = back_wall(settled(context), NEAR)
    assert after[0] / after[1] < 0.9 * before[0] / before[1], (before, after)


def test_a_frame_drawn_while_the_ray_scene_is_incomplete_is_lit_by_the_light_gathered_before(monkeypatch):
    with opened(corner()) as context:
        lit = back_wall(settled(context), FAR).mean()
        original = webgpuraygi.WebGPURayGI.trace
        # the pass says the ray scene is incomplete, as it does while a build is pending: `complete` is its ninth argument
        monkeypatch.setattr(webgpuraygi.WebGPURayGI, 'trace', lambda self, *args, **named: original(self, *args[:8], False, *args[9:], **named))
        held = [back_wall(drawn_image(context).astype(float), FAR).mean() for _ in range(3)]
    assert min(held) > 0.8 * lit, (lit, held)


def neighbours_in_sight(shift):
    """Which probes of the cache see their neighbours (``rt_gi_links.slang``) in a room whose walls' surfaces are at 2.5 m, moved by ``shift``."""
    room = Transform(translation=(shift, 0.0, shift), children=[
        block((0.0, -0.1, 0.0), (5.4, 0.2, 5.4)), block((-2.6, 2.0, 0.0), (0.2, 4.0, 5.4)), block((2.6, 2.0, 0.0), (0.2, 4.0, 5.4)),
        block((0.0, 2.0, -2.6), (5.4, 4.0, 0.2)),
    ])
    with opened([Viewpoint(position=(0.0, 1.5, 2.0), fieldOfView=1.4), NavigationInfo(headlight=False), room]) as context:
        settled(context)
        return np.asarray(context.windowsystem.device.read_texture(webgpu_pass(context).screen.traced_bounce._links)) > 0.5


def test_no_probe_of_the_cache_is_in_the_plane_of_a_wall_at_a_half_metre():
    """Whether a ray from a probe in a wall's own plane meets the wall is rounding, which gives each device its own picture of the room."""
    at_half, inside, outside = (neighbours_in_sight(shift) for shift in (0.0, 0.002, -0.002))
    assert not at_half.all()
    assert (at_half == inside).all() and (at_half == outside).all()


def atlas_changes(context, nudge):
    """How often each probe of the cache changed over eight frames in which ``nudge`` moves, and which are in use: ``(16, 32, 32)`` arrays."""
    device, light = context.windowsystem.device, webgpu_pass(context).screen.traced_bounce
    changed = np.zeros((16, 32, 32), int)
    held = None
    for frame in range(9):
        nudge.translation = (0.0, 9.0 + 0.001 * frame, 0.0)
        drawn_image(context)
        atlas = np.asarray(device.read_texture(light.held_cache().atlas)).reshape(16, 32, 32, 6, 4)
        if held is not None:
            changed += (atlas != held).any(axis=(3, 4))
        held = atlas
    marks = np.asarray(device.read_texture(light.held_cache().marks)).reshape(16, 32, 32)
    first = marks.max() - marks < webgpuraygi.USE_FRAMES
    used = np.zeros_like(first)
    for offset in np.ndindex(2, 2, 2):
        used |= np.roll(first, offset, (0, 1, 2))
    return changed, used


def test_while_the_scene_moves_the_probes_nothing_on_the_screen_reads_are_updated_one_frame_in_four():
    nudge = block((0.0, 9.0, 0.0), (0.2, 0.2, 0.2))
    with opened(corner(more=[nudge])) as context:
        settled(context)
        changed, used = atlas_changes(context, nudge)
    assert 0.0 < used.mean() < 0.5
    # A probe under an open sky takes the same light from any direction, so only those that see a surface tell how often they are updated.
    assert np.median(changed[used & (changed > 0)]) >= 7
    assert changed[~used].max() <= 3
    assert (changed[~used] > 0).any()


def test_the_light_is_the_same_where_the_probes_nothing_reads_are_updated_less_often(monkeypatch):
    light = []
    for spare in (True, False):
        monkeypatch.setattr(webgpuraygi.WebGPURayGI, 'SPARE', spare)
        nudge = block((0.0, 9.0, 0.0), (0.2, 0.2, 0.2))
        with opened(corner(more=[nudge])) as context:
            pictures = []
            settled(context)
            for frame in range(96):
                nudge.translation = (0.0, 9.0 + 0.001 * frame, 0.0)
                pictures.append(linear(drawn_image(context).astype(float)))
        light.append(np.mean(pictures[32:], axis=0).mean(axis=2))
    for columns in (NEAR, FAR):
        few, every = (back_wall(np.repeat(each[..., None], 3, axis=2), columns).mean() for each in light)
        assert few == pytest.approx(every, rel=0.05)


def test_switching_it_off_leaves_the_surface_dark():
    with opened(corner()) as context:
        lit = back_wall(settled(context), FAR).mean()
        context.contextDefinition.gi.method = 'off'
        unlit = back_wall(settled(context), FAR).mean()
    assert lit > 4.0 * unlit + 3.0, (lit, unlit)


def test_with_traced_reflections_and_occlusion_it_is_drawn_too():
    picture = drawn(corner(), reflections={'method': 'rays'}, occlusion={'method': 'rays'})
    assert back_wall(picture, FAR).min() > 8.0, back_wall(picture, FAR)


def test_one_draw_applies_it_with_the_reflections_and_the_occlusion_as_the_three_draws_do(monkeypatch):
    pictures = []
    for fuse in (True, False):
        monkeypatch.setattr(webgpuscreenapply, 'FUSE', fuse)
        with opened(corner(), reflections={'method': 'rays'}, occlusion={'method': 'rays'}) as context:
            pictures.append([drawn_image(context).astype(int) for _ in range(12)][-1])
            assert ('screen_apply' in webgpu_pass(context).report().stages) is fuse
    one, three = pictures
    assert one.max() > 40
    assert np.abs(one - three).max() <= 4
    assert abs(one.mean() - three.mean()) < 0.5


def test_a_device_with_no_ray_queries_draws_without_it_and_says_so_once(caplog):
    caplog.set_level(logging.INFO)
    picture = drawn(corner(), api='webgpu')
    assert back_wall(picture, FAR).max() < 3.0
    assert caplog.text.count('gi.method rays is off') == 1


def test_every_probe_is_updated_alike_unless_the_frame_spares_those_not_in_use():
    def marking(**named):
        return list(np.frombuffer(webgpuraygi.gi_block(1, 1.0, **named), np.float32)[20:24])

    kept, stride, cycle = webgpuraygi.USE_FRAMES, webgpuraygi.SPARE_STRIDE, webgpuraygi.MARK_CYCLE
    assert marking(number=7) == [7.0, 0.0, stride, cycle]
    assert marking(number=7, spares=True) == [7.0, kept, stride, cycle]
    assert marking(number=cycle + 3, spares=True) == [3.0, kept, stride, cycle]
    # A cache whose light has gathered updates every probe one frame in CACHE_STRIDE already.
    assert marking(number=7, spares=True, stride=4)[1] == 0.0


def test_the_options_are_held_to_their_ranges():
    assert webgpuraygi.gi_block(webgpuraygi.MAX_RAYS + 5, 2.0) == webgpuraygi.gi_block(webgpuraygi.MAX_RAYS, 2.0)
    assert webgpuraygi.gi_block(0, 2.0) == webgpuraygi.gi_block(1, 2.0)
    block_values = np.frombuffer(webgpuraygi.gi_block(3, 1.5), np.float32)
    assert list(block_values[:2]) == [3.0, 1.5]


def test_the_cache_is_updated_a_group_at_a_time_only_once_the_light_has_gathered():
    stride = webgpuraygi.CACHE_STRIDE
    assert stride > 1
    assert webgpuraygi.cache_stride(wanted=5, readable=True) == 1
    assert webgpuraygi.cache_stride(wanted=0, readable=False) == 1
    assert webgpuraygi.cache_stride(wanted=0, readable=True) == stride


def test_the_block_says_which_frames_update_which_probes():
    values = np.frombuffer(webgpuraygi.gi_block(1, 1.0, far=6.0, stride=4, phase=6), np.float32)
    assert list(values[16:20]) == [6.0, 4.0, 2.0, 0.0]
    assert list(np.frombuffer(webgpuraygi.gi_block(1, 1.0), np.float32)[16:20]) == [0.0, 1.0, 0.0, 0.0]
    assert np.frombuffer(webgpuraygi.gi_block(1, 1.0, stride=0), np.float32)[17] == 1.0


@pytest.mark.parametrize('rays', [1, 2, webgpuraygi.MAX_RAYS])
def test_no_frame_of_a_cycle_sends_a_pixel_a_direction_another_frame_sends(rays):
    sent = [webgpuraygi.first_ray(frame, rays) + ray for frame in range(webgpuraygi.FRAME_CYCLE) for ray in range(rays)]
    assert len(set(sent)) == len(sent)
    assert webgpuraygi.first_ray(webgpuraygi.FRAME_CYCLE, rays) == webgpuraygi.first_ray(0, rays)


def test_the_cycle_is_far_longer_than_the_frames_a_still_view_averages():
    """A pixel traces every other frame, and the filter averages ``SETTLED_FRAME``\'s worth of them."""
    assert webgpuraygi.FRAME_CYCLE >= 8 / webgpurayfilter.SETTLED_FRAME


def test_the_block_says_which_ray_a_frame_starts_at():
    values = np.frombuffer(webgpuraygi.gi_block(16, 1.0, first=48), np.float32)
    assert values[19] == 48.0


def test_a_settled_cache_is_updated_by_one_group_of_probes_in_a_frame():
    """Frames after the light has gathered write the rows of one group of the atlas and leave the rest as the frame before had them."""
    from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: PLC0415 only this test reads the atlas
    with opened(corner()) as context:
        settled(context)
        gi = webgpu_pass(context).screen.traced_bounce
        device = context.windowsystem.device

        def atlas():
            drawn_image(context)
            return device.read_texture(gi.debug_textures()['cache']).astype('d')

        frames = [atlas() for _ in range(webgpuraygi.CACHE_STRIDE * 2 + 1)]
    groups = []
    for before, after in zip(frames, frames[1:]):
        rows = np.flatnonzero((before != after).any(axis=(1, 2)))
        assert len(rows), 'a frame updated no probe'
        groups.append({int(row) // 8 % webgpuraygi.CACHE_STRIDE for row in rows})
    assert all(len(found) == 1 for found in groups), groups
    assert len({next(iter(found)) for found in groups}) == webgpuraygi.CACHE_STRIDE, groups


def test_the_filter_block_says_the_stride_and_whether_to_accumulate():
    from OpenGLContext.passes import webgpurayfilter  # noqa: PLC0415 after the skip
    identity = np.identity(4)
    packed = webgpurayfilter.resolve_block(identity, identity, (64, 32), 0.25, stride=3, accumulate=False)
    assert len(packed) == webgpurayfilter.RESOLVE_BYTES
    history = np.frombuffer(packed[-16:], np.float32)
    assert list(history) == [1.0, 0.25, 3.0, 0.0]
    assert list(np.frombuffer(webgpurayfilter.resolve_block(identity, None, (64, 32), 0.25)[-16:], np.float32)) == [0.0, 0.25, 1.0, 1.0]


def degenerate_panel():
    """A panel facing the camera whose vertex normals have no length, as a degenerate triangle's have."""
    from OpenGLContext.scenegraph import surfaces  # noqa: PLC0415 after the skip
    geometry = surfaces.panel(1.5, 1.5)
    flat = geometry._replace(normals=np.zeros_like(geometry.normals))
    return surfaces.shape(flat, PhysicalMaterial(baseColor=WHITE, metallic=0.0, roughness=0.9), (0.0, 1.0, 0.0))


@pytest.mark.parametrize('traced', [False, True])
def test_a_surface_whose_vertex_normals_have_no_length_is_lit_by_its_face(traced):
    """Normalising a normal of no length makes every term of the surface not a number, which reads as black and, in the G-buffer, spreads."""
    children = [Viewpoint(position=(0.0, 1.0, 3.0), orientation=(0.0, 1.0, 0.0, 0.0)), NavigationInfo(headlight=False),
                DirectionalLight(direction=(0.0, -0.3, -1.0), intensity=3.0), degenerate_panel()]
    picture = drawn(children, gi={'method': 'rays' if traced else 'off'}, ibl='analytic')
    centre = picture[80:112, 80:112].mean()
    assert centre > 40.0, centre


def linear(levels):
    """sRGB levels as linear light."""
    scaled = np.asarray(levels, dtype=float) / 255.0
    return np.where(scaled <= 0.04045, scaled / 12.92, ((scaled + 0.055) / 1.055) ** 2.4)


def furnace(albedo, glow):
    """A closed box whose walls all glow with ``glow`` and have ``albedo``, seen from its middle: every point of it sees the radiance of every other."""
    side, thick = 2.0, 0.2

    def wall(at, size):
        return block(at, size, (albedo,) * 3, emissive=(glow,) * 3)
    return [
        Viewpoint(position=(0.0, 0.0, 0.0), fieldOfView=1.6), NavigationInfo(headlight=False),
        wall((0, -side - thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((0, side + thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((-side - thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((side + thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((0, 0, -side - thick / 2), (2 * side, 2 * side, thick)), wall((0, 0, side + thick / 2), (2 * side, 2 * side, thick)),
    ]


@pytest.mark.parametrize('albedo', [0.4, 0.6])
def test_a_closed_box_of_glowing_walls_settles_to_the_light_every_bounce_adds_up_to(albedo):
    """Each wall is its own glow and albedo times what it receives, which is the radiance of the walls: radiance = glow / (1 - albedo)."""
    glow = 0.2
    plain = linear(drawn(furnace(albedo, glow), gi={'method': 'off'})[40:150, 40:150].mean())
    traced = linear(drawn(furnace(albedo, glow))[40:150, 40:150].mean())
    expected = glow / (1.0 - albedo)
    assert abs(plain - glow) < 0.1 * glow, plain
    assert 0.89 * expected < traced < 1.07 * expected, (traced, expected)


@pytest.mark.parametrize('albedo, least', [(0.6, 0.988), (0.8, 0.91)])
def test_the_bounces_of_a_still_view_go_on_gathering_once_the_cache_has_settled(albedo, least):
    """In a box of light walls most of the light is that of many bounces, which reach the cache over hundreds of frames, after it blends a
    frame in at its least weight.  A probe moved by less than a half float's step a frame keeps the light it had unless it is stored rounded to
    move by the blend on average; rounded, the box comes close to glow / (1 - albedo) by the time the view has settled."""
    glow = 0.2
    traced = linear(drawn(furnace(albedo, glow))[40:150, 40:150].mean())
    expected = glow / (1.0 - albedo)
    assert least * expected < traced < 1.03 * expected, (traced, expected)


def cube_patches(side, cells):
    """The patches of the inside of the cube [-side, side]^3, ``cells`` along each edge of each face: their centres, the normals that face inward, the
    face each lies on (``2 * axis`` for the face at the positive end of the axis and ``2 * axis + 1`` for the negative end) and the side of a patch."""
    step = 2 * side / cells
    centres, normals, faces = [], [], []
    along = (np.arange(cells) + 0.5) * step - side
    for axis in range(3):
        for sign in (1.0, -1.0):
            for first in along:
                for second in along:
                    centre, normal = np.zeros(3), np.zeros(3)
                    centre[axis], normal[axis] = sign * side, -sign
                    centre[[k for k in range(3) if k != axis]] = (first, second)
                    centres.append(centre)
                    normals.append(normal)
                    faces.append(2 * axis + (0 if sign > 0 else 1))
    return np.array(centres), np.array(normals), np.array(faces), step


def radiosity(centres, normals, step, albedos, emission):
    """The radiance of each patch of an enclosure of diffuse surfaces, each of ``albedos`` that emits ``emission``: B = emission + albedo * (form factors B)."""
    between = centres[None, :, :] - centres[:, None, :]
    squared = (between ** 2).sum(-1)
    np.fill_diagonal(squared, 1.0)
    length = np.sqrt(squared)
    from_here = np.clip(np.einsum('ijk,ik->ij', between, normals) / length, 0, None)
    to_there = np.clip(-np.einsum('ijk,jk->ij', between, normals) / length, 0, None)
    form = from_here * to_there / (np.pi * squared) * step * step
    np.fill_diagonal(form, 0.0)
    return np.linalg.solve(np.eye(len(centres)) - albedos[:, None] * form, emission)


def radiosity_of_a_lit_box(side, albedo, sun, hole, cells=16, closed=False):
    """The radiance of each patch of the inside of the cube [-side, side]^3 whose ceiling has a square hole of half-width ``hole``
    that a vertical sun of irradiance ``sun`` comes through (``closed`` fills the hole), solved for diffuse surfaces of one albedo: the centres, and the radiances."""
    centres, normals, faces, step = cube_patches(side, cells)
    under = (np.abs(centres[:, 0]) < hole) & (np.abs(centres[:, 2]) < hole)
    albedos = np.where((faces == 2) & under & (not closed), 0.0, albedo)
    lit = np.where((faces == 3) & under, sun, 0.0)
    return centres, radiosity(centres, normals, step, albedos, albedos * lit / np.pi)


def view_of_cube(picture, side, height, field, cells_per_pixel=3):
    """The pixels of a picture drawn from (0, ``height``, 0) looking down with ``field`` radians of view across, that see the inside of the cube
    [-side, side]^3: the pixel's row, its column and the point of the cube it sees."""
    size, reach_of_view = picture.shape[0], math.tan(field / 2)
    origin = np.array([0.0, height, 0.0])
    seen = []
    for row in range(0, size, cells_per_pixel):
        for column in range(0, size, cells_per_pixel):
            direction = np.array([((column + 0.5) / size * 2 - 1) * reach_of_view, -1.0, -(1 - (row + 0.5) / size * 2) * reach_of_view])
            at_top = origin + direction * ((height - side) / -direction[1])
            if height > side and (abs(at_top[0]) >= side or abs(at_top[2]) >= side):
                continue
            hits = [(side * sign - origin[axis]) / direction[axis] for axis in range(3) for sign in (-1, 1)
                    if abs(direction[axis]) > 1e-9 and not (axis == 1 and sign > 0 and height > side)]
            seen.append((row, column, origin + min(each for each in hits if each > 0) * direction))
    return seen


def test_a_box_lit_through_a_hole_settles_to_its_radiosity():
    """The light the context settles on, 400 frames after the box is whole and averaged over the frames after, is at 1.21 of the radiosity.

    The cells of 1 m of the irradiance cache in a box of 8 m give the light of the further bounces more than the radiosity: a probe at the
    centre of a cell beside a wall is half a cell nearer to everything the room sends than the wall is (``docs/vulkan.rst``).  The bound
    is 1.25 above and 0.88 below.
    """
    side, thick, hole, albedo, sun = 4.0, 0.2, 0.5, 0.5, 12.0

    def wall(at, size):
        return block(at, size, (albedo,) * 3)
    reach = (side + thick + hole) / 2
    children = [
        Viewpoint(position=(0.0, 3.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=1.2), NavigationInfo(headlight=False),
        DirectionalLight(direction=(0.0, -1.0, 1e-4), intensity=sun),
        wall((0, -side - thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((-side - thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)), wall((side + thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((0, 0, -side - thick / 2), (2 * side, 2 * side, thick)), wall((0, 0, side + thick / 2), (2 * side, 2 * side, thick)),
        wall((-reach, side + thick / 2, 0), (side + thick - hole, thick, 2 * side + 2 * thick)),
        wall((reach, side + thick / 2, 0), (side + thick - hole, thick, 2 * side + 2 * thick)),
        wall((0, side + thick / 2, -reach), (2 * hole, thick, side + thick - hole)),
        wall((0, side + thick / 2, reach), (2 * hole, thick, side + thick - hole)),
    ]
    picture = settled_light(children)
    centres, radiance = radiosity_of_a_lit_box(side, albedo, sun, hole)
    size, reach_of_view = picture.shape[0], math.tan(0.6)
    seen, expected = 0.0, 0.0
    for row in range(0, size, 3):
        for column in range(0, size, 3):
            direction = np.array([((column + 0.5) / size * 2 - 1) * reach_of_view, -1.0, -(1 - (row + 0.5) / size * 2) * reach_of_view])
            origin = np.array([0.0, 3.0, 0.0])
            hits = [(side * sign - origin[axis]) / direction[axis] for axis in range(3) for sign in (-1, 1) if abs(direction[axis]) > 1e-9]
            point = origin + min(each for each in hits if each > 0) * direction
            there = radiance[np.argmin(((centres - point) ** 2).sum(1))]
            if there < 0.05 * sun / 3.0:
                seen += picture[row, column]
                expected += there
    assert 0.88 < seen / expected < 1.25, seen / expected


GLOW_BOX = {'side': 4.0, 'thick': 0.2, 'hole': 0.5, 'albedo': 0.5, 'glow': 6.0}


def glowing_box():
    """A closed box of diffuse walls seen from inside its top, a square patch of its floor glowing."""
    side, thick, hole, albedo, glow = (GLOW_BOX[name] for name in ('side', 'thick', 'hole', 'albedo', 'glow'))

    def wall(at, size):
        return block(at, size, (albedo,) * 3)
    return [
        Viewpoint(position=(0.0, 3.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=1.2), NavigationInfo(headlight=False),
        wall((0, -side - thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((-side - thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)), wall((side + thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((0, 0, -side - thick / 2), (2 * side, 2 * side, thick)), wall((0, 0, side + thick / 2), (2 * side, 2 * side, thick)),
        wall((0, side + thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        block((0, -side + 0.01, 0), (2 * hole, 0.02, 2 * hole), (albedo,) * 3, emissive=(1.0, 1.0, 1.0), strength=glow),
    ]


def dark_box_with_metal():
    """The closed box of ``glowing_box`` with no glow, a rough metal block on its floor, under the bright sky outside."""
    side, thick, albedo = (GLOW_BOX[name] for name in ('side', 'thick', 'albedo'))

    def wall(at, size):
        return block(at, size, (albedo,) * 3)
    metal = Appearance(material=PhysicalMaterial(baseColor=(0.95, 0.95, 0.95), metallic=1.0, roughness=0.8))
    return [
        Viewpoint(position=(0.0, 3.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=1.2), NavigationInfo(headlight=False),
        wall((0, -side - thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((-side - thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)), wall((side + thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((0, 0, -side - thick / 2), (2 * side, 2 * side, thick)), wall((0, 0, side + thick / 2), (2 * side, 2 * side, thick)),
        wall((0, side + thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        Transform(translation=(0.0, -side + 0.5, 0.0), children=[Shape(geometry=Box(size=(3.0, 1.0, 3.0)), appearance=metal)]),
    ]


def test_a_closed_room_hides_the_sky_from_the_specular_light_of_its_surfaces():
    """The traced bounce light scales the environment's specular light by the diffuse light the rays found over the environment's: a rough
    metal block in a closed box with no light inside reflects almost none of the sky outside, where without the traced bounce it reflects
    it fully."""
    centre = np.s_[72:120, 72:120]
    plain = linear(drawn(dark_box_with_metal(), gi={'method': 'off'}, ibl='analytic')[centre]).mean()
    traced = linear(drawn(dark_box_with_metal(), ibl='analytic')[centre]).mean()
    assert plain > 0.05
    assert traced < 0.1 * plain


def test_the_context_wants_frames_until_the_bounce_light_has_gathered():
    """``framesToConverge`` counts the frames the light of the bounces takes to gather: the walls of a box lit by a glowing patch, in the rows
    of the picture above and below the patch, are within 10 per cent of their light 200 frames after the context wants no more frames."""
    walls = np.r_[0:48, 144:192]
    with opened(glowing_box(), lights={'emissive': False}) as context:
        wanted = 0
        while True:
            picture = drawn_image(context)
            if not (context.framesToConverge() or context.shapesPreparing()):
                break
            wanted += 1
        first = linear(picture.astype(float)[walls]).mean()
        for _ in range(200):
            picture = drawn_image(context)
        later = linear(picture.astype(float)[walls]).mean()
    assert later / first < 1.1, (first, later)
    assert wanted >= webgpuraygi.BOUNCE_FRAMES, wanted


def test_a_box_with_a_glowing_patch_on_its_floor_settles_to_its_radiosity():
    """The same box closed, the patch glowing in place of the sun: what the rest of the box receives from it, bounce after bounce, is the radiosity.

    The light the context settles on, 400 frames after the box is whole and averaged over the frames after, is at 1.15 of the radiosity, which the
    cells of 1 m of the irradiance cache give in a box of 8 m (``docs/vulkan.rst``).  The bound is 20 per cent above it and 10 below.
    """
    side, hole, albedo, glow = (GLOW_BOX[name] for name in ('side', 'hole', 'albedo', 'glow'))
    picture = settled_light(glowing_box(), lights={'emissive': False})
    centres, radiance = radiosity_of_a_lit_box(side, albedo, glow * np.pi / albedo, hole, closed=True)
    size, reach_of_view = picture.shape[0], math.tan(0.6)
    seen, expected = 0.0, 0.0
    for row in range(0, size, 3):
        for column in range(0, size, 3):
            direction = np.array([((column + 0.5) / size * 2 - 1) * reach_of_view, -1.0, -(1 - (row + 0.5) / size * 2) * reach_of_view])
            origin = np.array([0.0, 3.0, 0.0])
            hits = [(side * sign - origin[axis]) / direction[axis] for axis in range(3) for sign in (-1, 1) if abs(direction[axis]) > 1e-9]
            point = origin + min(each for each in hits if each > 0) * direction
            there = radiance[np.argmin(((centres - point) ** 2).sum(1))]
            if there < 0.1 * glow:
                seen += picture[row, column]
                expected += there
    assert 0.9 < seen / expected < 1.2, seen / expected


def neon_and_wall():
    """A white wall seen from a floor, and a neon strip beside it that lights nothing but through the traced bounce light."""
    strip = [block((0.0, 1.0, -1.0), (0.4, 1.0, 0.4), (0.0, 0.0, 0.0), emissive=(0.0, 6.0, 0.0))]
    return corner(WHITE, sun=False, more=strip)


def wall_and_strip(traced, lamps):
    """The mean green of the wall beside the strip, and the brightest green of the picture (the strip itself), with ``lights.emissive`` as ``lamps``."""
    picture = drawn(neon_and_wall(), gi={'method': 'rays' if traced else 'off'}, lights={'emissive': lamps})
    return picture[40:100, 120:160].mean(axis=(0, 1))[1], picture[..., 1].max()


def test_where_lamps_give_the_light_of_an_emissive_surface_the_traced_bounce_light_does_not_count_it():
    """With ``lights.emissive`` on, the lamps of a glowing shape light what is near it directly, so a ray that hits the shape brings none of
    its glow; the shape still shows its glow where it is seen.  Off, the rays bring it.  Counted twice, the wall would have the light of
    the lamps and the whole of the bounce light."""
    plain, _ = wall_and_strip(False, False)
    counted, glow_counted = wall_and_strip(True, False)
    lamps_alone, _ = wall_and_strip(False, True)
    both, glow_with_lamps = wall_and_strip(True, True)
    assert counted > plain + 8.0, (plain, counted)
    assert lamps_alone > plain + 8.0, (plain, lamps_alone)
    assert both < lamps_alone + 0.5 * (counted - plain), (plain, counted, lamps_alone, both)
    assert glow_with_lamps > 150.0 and glow_counted > 150.0, (glow_counted, glow_with_lamps)


def test_a_wall_beside_a_neon_strip_is_as_bright_with_its_lamps_as_with_the_bounce_light_alone():
    """The rule's other half, which wants the lamps of the ``lights.emissive`` option: the wall is lit once, not twice."""
    plain = drawn(neon_and_wall(), gi={'method': 'off'}, lights={'emissive': False})[40:100, 120:160].mean()
    alone = drawn(neon_and_wall(), lights={'emissive': False})[40:100, 120:160].mean()
    with_lamps = drawn(neon_and_wall(), lights={'emissive': True})[40:100, 120:160].mean()
    assert alone > plain + 8.0 and with_lamps > plain + 8.0, (plain, alone, with_lamps)
    # Lit twice the wall would be about 1.8 times as bright with the lamps: their direct light alone is 0.8 of the bounce light.  The strip is a
    # box a metre from the wall, which its lamps and the bounce light they make light 1.2 times as much as the rays that hit the box itself do.
    assert 0.85 * alone < with_lamps < 1.3 * alone, (alone, with_lamps)



def grain_beside_a_strip(lamps, frames=8):
    """The grain of the wall beside a bright neon strip, in levels, and the wall's mean level, with ``lights.emissive`` as ``lamps``.

    The grain is measured two ways.  Within a settled picture, it is the deviation of the second difference along a row, which leaves the slope of
    the light out.  Between the settled picture and the ``frames`` after it, it is the deviation of the change from one frame to the next: the
    filter spreads a ray's light over 12 pixels of the half-size target, so what grain the rays leave is a mottle that changes from frame to frame.
    """
    strip = [block((0.0, 1.0, -1.0), (0.4, 1.0, 0.4), (0.0, 0.0, 0.0), emissive=(0.0, 1.0, 0.0), strength=30.0)]
    with opened(corner(WHITE, sun=False, more=strip), lights={'emissive': lamps}) as context:
        walls = [settled(context)[40:100, 100:180].mean(axis=2)]
        walls += [drawn_image(context).astype(float)[40:100, 100:180].mean(axis=2) for _ in range(frames)]
    return np.diff(walls[0], n=2, axis=1).std(), np.diff(walls, axis=0).std(), walls[0].mean()


def test_a_wall_beside_a_neon_strip_has_no_grain_where_the_strip_is_a_lamp():
    """A small bright emitter is met by few rays, so the light it casts by them is grain; as a lamp it is sampled by a ray toward it.

    A still view averages 64 frames of the filter and 256 of the cache, which leaves little of the grain either way: the frames after the
    settled one change by 0.26 levels without the lamps and 0.14 with them.
    """
    still, steady, level = grain_beside_a_strip(True)
    _, flickering, _ = grain_beside_a_strip(False)
    assert level > 30.0, level
    assert still < 1.5, still
    assert flickering > 1.5 * steady, (flickering, steady)


def test_a_box_lit_through_a_hole_has_its_radiosity_where_the_cache_lights_every_pixel():
    """The cache has the resolution of its cells, so the light it gives a pixel is within 45 per cent of the radiosity where the rays' is within 25.

    With cells of 1 m the walls the sun does not reach are at 1.41 of the radiosity read from the cache alone, most of the excess in the
    corners (``docs/vulkan.rst``).
    """
    side, thick, hole, albedo, sun = 4.0, 0.2, 0.5, 0.5, 12.0

    def wall(at, size):
        return block(at, size, (albedo,) * 3)
    reach = (side + thick + hole) / 2
    children = [
        Viewpoint(position=(0.0, 3.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=1.2), NavigationInfo(headlight=False),
        DirectionalLight(direction=(0.0, -1.0, 1e-4), intensity=sun),
        wall((0, -side - thick / 2, 0), (2 * side + 2 * thick, thick, 2 * side + 2 * thick)),
        wall((-side - thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)), wall((side + thick / 2, 0, 0), (thick, 2 * side, 2 * side + 2 * thick)),
        wall((0, 0, -side - thick / 2), (2 * side, 2 * side, thick)), wall((0, 0, side + thick / 2), (2 * side, 2 * side, thick)),
        wall((-reach, side + thick / 2, 0), (side + thick - hole, thick, 2 * side + 2 * thick)),
        wall((reach, side + thick / 2, 0), (side + thick - hole, thick, 2 * side + 2 * thick)),
        wall((0, side + thick / 2, -reach), (2 * hole, thick, side + thick - hole)),
        wall((0, side + thick / 2, reach), (2 * hole, thick, side + thick - hole)),
    ]
    picture = linear(drawn(children, gi={'far': 1.0})).mean(axis=2)
    centres, radiance = radiosity_of_a_lit_box(side, albedo, sun, hole)
    seen, expected = 0.0, 0.0
    for row, column, point in view_of_cube(picture, side, 3.0, 1.2):
        there = radiance[np.argmin(((centres - point) ** 2).sum(1))]
        if there < 0.05 * sun / 3.0:
            seen += picture[row, column]
            expected += there
    assert 0.75 < seen / expected < 1.45, seen / expected


def test_the_top_of_a_wall_under_a_ceiling_is_lit_by_the_room_and_not_by_the_dark_above_it():
    """A pixel the cache lights takes its light from the probes the point sees: the top of a wall below a ceiling has the probes above the
    ceiling nearest, which hold the dark of the space over it, and the probes of the room below, which hold the room's light.

    The ceiling is a slab from 2.2 to 2.4 m with a closed, unlit room over it, so the probes of 1 m cells at 2.5 m are in the dark just above
    it and weigh most for the wall at 2.0 to 2.1 m, which is within 10 per cent of the wall below it. The room is lit by a glowing patch on its floor, through the bounce light alone, and every
    pixel is past ``gi.far``.
    """
    half, height, thick, attic = 3.0, 2.2, 0.2, 3.6
    children = [
        Viewpoint(position=(0.0, 1.1, 2.5), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.2), NavigationInfo(headlight=False),
        block((0.0, -thick / 2, 0.0), (2 * half + 2 * thick, thick, 2 * half + 2 * thick)),
        block((0.0, height + thick / 2, 0.0), (2 * half + 2 * thick, thick, 2 * half + 2 * thick)),
        block((-half - thick / 2, height / 2, 0.0), (thick, height, 2 * half)), block((half + thick / 2, height / 2, 0.0), (thick, height, 2 * half)),
        block((0.0, height / 2, -half - thick / 2), (2 * half + 2 * thick, height, thick)),
        block((0.0, height / 2, half + thick / 2), (2 * half + 2 * thick, height, thick)),
        block((0.0, attic + thick / 2, 0.0), (2 * half + 2 * thick, thick, 2 * half + 2 * thick)),
        block((-half - thick / 2, (height + attic) / 2 + thick / 2, 0.0), (thick, attic - height, 2 * half + 2 * thick)),
        block((half + thick / 2, (height + attic) / 2 + thick / 2, 0.0), (thick, attic - height, 2 * half + 2 * thick)),
        block((0.0, (height + attic) / 2 + thick / 2, -half - thick / 2), (2 * half, attic - height, thick)),
        block((0.0, (height + attic) / 2 + thick / 2, half + thick / 2), (2 * half, attic - height, thick)),
        block((0.0, 0.01, 0.0), (1.0, 0.02, 1.0), WHITE, emissive=(1.0, 1.0, 1.0), strength=1.5),
    ]
    picture = linear(drawn(children, gi={'far': 0.5}, lights={'emissive': False})).mean(axis=2)
    seen = math.tan(0.6) * (half + 2.5)

    def band(low, high):
        rows = [row for row in range(SIZE[1]) if low <= 1.1 + (1.0 - 2.0 * (row + 0.5) / SIZE[1]) * seen <= high]
        return float(picture[rows, 72:120].mean())
    top, below = band(2.0, 2.12), band(1.35, 1.55)
    assert below > 0.0
    # Taking the probes above the ceiling for the wall's own leaves its top at 0.69 of the wall below it.
    assert top > 0.9 * below, (top, below)

def pane(colour=(1.0, 1.0, 1.0)):
    """A pane of glass before the back wall where the sun does not reach, refracting nothing: what shows through it
    is what the rays bring that wall, in its ``colour``."""
    glass = PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=0.0, transmission=1.0, ior=1.0)
    return Transform(translation=(0.9, 1.0, -1.0),
                     children=[Shape(geometry=Box(size=(1.4, 1.6, 0.02)), appearance=Appearance(material=glass))])


def in_the_pane(*more):
    """The mean colour of the pixels :func:`pane` covers, in the corner with ``more`` in it."""
    return drawn(corner(more=more), transmission='full')[92:126, 108:136].mean(axis=(0, 1))


def test_clear_glass_shows_the_light_of_the_bounces_on_what_is_behind_it():
    seen, through = in_the_pane(), in_the_pane(pane())
    assert seen.mean() > 8.0, seen
    assert through.mean() > 0.7 * seen.mean(), (seen, through)


def test_black_glass_passes_none_of_the_light_of_the_bounces_behind_it():
    seen, through = in_the_pane(), in_the_pane(pane((0.0, 0.0, 0.0)))
    assert through.mean() < 0.2 * seen.mean(), (seen, through)


def panel_before_a_wall(front):
    """A thin panel the sun lights from the camera's side, its back white, standing just in front of a white wall that the back looks at.

    The wall is seen past the panel's left edge, and the rays it sends to its right meet the back of the panel, which the sun does not reach.
    """
    return [
        Viewpoint(position=(0.0, 0.0, 3.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.0),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(0.0, 0.0, -1.0), intensity=3.0),
        block((0.6, 0.0, 0.01), (1.2, 4.0, 0.02), front),
        block((0.6, 0.0, -0.01), (1.2, 4.0, 0.02)),
        block((0.0, 0.0, -0.17), (8.0, 8.0, 0.1)),
    ]


def test_the_back_of_a_thin_surface_does_not_take_the_colour_of_its_front():
    """A ray that meets a side the camera does not see has no colour on the screen to take."""
    scene = panel_before_a_wall(RED)
    bounce = linear(drawn(scene)) - linear(drawn(scene, gi={'method': 'off'}))
    beside = bounce[76:116, 76:94].mean(axis=(0, 1))
    # The wall is bright in the sun, so a level of the picture is near 0.01 of linear light.
    assert beside[0] - beside[1] < 0.02, beside


def test_light_behind_a_wall_does_not_come_through_a_narrow_gap():
    """The probes of the cache are a metre apart, and a hit in a gap narrower than that has probes on the far side of the walls about it."""
    scene = panel_before_a_wall(WHITE)
    glowing = block((0.0, 0.0, -0.9), (8.0, 8.0, 0.1), emissive=(1.0, 0.0, 0.0), strength=4.0)
    bounce = linear(drawn(scene + [glowing])) - linear(drawn(scene))
    beside = bounce[76:116, 76:94].mean(axis=(0, 1))
    assert beside[0] < 0.02, beside


def slab_seen_edge_on():
    """A deep slab whose red front the sun lights, its left side seen almost edge on, with a white wall at the left that looks at that side."""
    return [
        Viewpoint(position=(0.0, 0.0, 3.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=1.0),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(0.0, 0.0, -1.0), intensity=3.0),
        block((0.62, 0.0, 0.01), (1.2, 4.0, 0.02), RED),
        block((0.62, 0.0, -1.0), (1.2, 4.0, 2.0)),
        block((-0.7, 0.0, -1.0), (0.1, 4.0, 2.0)),
        block((0.0, 0.0, -2.1), (8.0, 8.0, 0.1)),
    ]


def test_a_side_seen_edge_on_does_not_take_the_colour_of_what_is_beside_it():
    """The sliver of the screen such a side covers holds the colour of its neighbours."""
    bounce = linear(drawn(slab_seen_edge_on())) - linear(drawn(slab_seen_edge_on(), gi={'method': 'off'}))
    beside = bounce[60:132, 56:94].mean(axis=(0, 1))
    assert beside[0] - beside[1] < 0.01, beside


def slab_over_a_mirror(under, slab=(3.0, 2.0)):
    """A slab standing 0.1 above a mirroring floor, seen from low enough that the floor beneath it shows, with a block below the floor."""
    mirror = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.04))
    return [
        Viewpoint(position=(0.0, 0.2, 3.0), orientation=(0.0, 1.0, 0.0, 0.0), fieldOfView=0.5),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(0.0, -1.0, 0.0), intensity=3.0),
        Transform(translation=(0.0, -0.05, 0.0), children=[Shape(geometry=Box(size=(8.0, 0.1, 8.0)), appearance=mirror)]),
        block((0.0, 0.2, 1.5 - slab[1] / 2.0), (slab[0], 0.2, slab[1])),
        under,
    ]


def test_a_reflection_in_a_narrow_gap_takes_no_light_from_behind_the_surface_that_reflects():
    """The cache is read a little off a surface a reflection meets, and in a gap narrower than that the point is on the far side of the floor."""
    glowing = block((0.0, -0.65, 0.0), (8.0, 0.1, 8.0), emissive=(1.0, 0.0, 0.0), strength=4.0)
    dark = block((0.0, -0.65, 0.0), (8.0, 0.1, 8.0))
    through = linear(drawn(slab_over_a_mirror(glowing), reflections={'method': 'rays'})) - linear(drawn(slab_over_a_mirror(dark), reflections={'method': 'rays'}))
    beneath = through[125:145, 60:132].mean(axis=(0, 1))
    assert beneath[0] < 0.02, beneath


def test_a_reflection_in_a_narrow_gap_takes_no_environment_light_where_no_probe_is_in_sight():
    """Under a slab no probe of the cache is in sight, and the underside is not under the sky."""
    dark = block((0.0, -0.65, 0.0), (8.0, 0.1, 8.0))
    with opened(slab_over_a_mirror(dark, slab=(7.0, 3.5)), reflections={'method': 'rays'}) as context:
        context.gltf_scene_ambient = 0.3
        picture = linear(settled(context))
    beneath = picture[125:145, 60:132].mean(axis=(0, 1))
    assert beneath.max() < 0.05, beneath


def open_pocket():
    """A small white-walled pocket with a mirroring floor, open to the sky and narrower than a cell of the cache, seen from above."""
    mirror = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.04))
    return [
        Viewpoint(position=(0.0, 2.82, 1.03), orientation=(1.0, 0.0, 0.0, math.radians(-70.0)), fieldOfView=0.14),
        NavigationInfo(headlight=False),
        Transform(translation=(0.0, -0.05, 0.0), children=[Shape(geometry=Box(size=(0.4, 0.1, 0.4)), appearance=mirror)]),
        *(block((side * 0.25, 0.35, 0.0), (0.1, 0.7, 0.6)) for side in (-1, 1)),
        *(block((0.0, 0.35, side * 0.25), (0.4, 0.7, 0.1)) for side in (-1, 1)),
    ]


def test_a_reflection_in_an_open_pocket_takes_the_environment_where_no_probe_is_in_sight():
    """A surface no probe can see is under the sky still, where a ray from it gets out."""
    with opened(open_pocket(), reflections={'method': 'rays'}) as context:
        context.gltf_scene_ambient = 0.3
        picture = linear(settled(context))
    floor = picture[28:60, 40:152].mean(axis=(0, 1))
    assert floor.min() > 0.08, floor


def steel_over_steel(more=()):
    """A polished steel floor seen from above and, out of view over it, a steel slab tilted so that what the floor shows of it is the sky beyond."""
    steel = Appearance(material=PhysicalMaterial(baseColor=(0.95, 0.95, 0.95), metallic=1.0, roughness=0.04))
    over = Transform(translation=(0.0, 1.6, 0.37), rotation=(1.0, 0.0, 0.0, 0.61),
                     children=[Shape(geometry=Box(size=(3.0, 0.1, 1.2)), appearance=steel)])
    return [
        Viewpoint(position=(0.0, 1.5, 1.5), orientation=(1.0, 0.0, 0.0, math.radians(-70.0)), fieldOfView=0.2),
        NavigationInfo(headlight=False),
        Transform(translation=(0.0, -0.05, 0.0), children=[Shape(geometry=Box(size=(4.0, 0.1, 4.0)), appearance=steel)]),
        over, *more,
    ]


def middle_of(children, **definition):
    return float(linear(drawn(children, ibl='flat', **merged({'reflections': {'method': 'rays'}}, definition)))[64:128, 64:128].mean())


def test_metal_mirrored_in_metal_shows_the_sky_it_reflects():
    """Nothing stands between the slab and the sky, so it is as bright with the traced bounce light as without, where every hit takes the sky."""
    plain, traced = middle_of(steel_over_steel(), gi={'method': 'off'}), middle_of(steel_over_steel())
    assert plain > 0.1, plain
    assert traced == pytest.approx(plain, rel=0.05), (plain, traced)


def test_metal_mirrored_in_metal_shows_no_sky_in_a_closed_room():
    """The slab reflects the far wall of the room, which the sky outside does not light."""
    side, thick = 3.0, 0.2
    across = 2 * side + 2 * thick
    walls = [block((0.0, y, 0.0), (across, thick, across)) for y in (-side, side + thick)]
    walls += [block((x, 0.0, 0.0), (thick, 2 * side + 2 * thick, across)) for x in (-side - thick / 2, side + thick / 2)]
    walls += [block((0.0, 0.0, z), (across, 2 * side + 2 * thick, thick)) for z in (-side - thick / 2, side + thick / 2)]
    outside, inside = middle_of(steel_over_steel()), middle_of(steel_over_steel(more=walls))
    assert inside < 0.1 * outside, (outside, inside)
