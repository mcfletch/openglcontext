"""Water shaded by ray query in the raster pass of an ``api='vulkan'`` context (``water.traced``).

A flat sheet of water seen from above and in front, over a bed, with a red panel high behind it that is above the top of the view: what
the sheet shows of the panel, no screen-space trace has to find it with.
"""
import dataclasses
import logging
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext import renderoptions  # noqa: E402 after the skip
from OpenGLContext.debug.passlog import PassLog  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import device_pass  # noqa: E402 after the skip
from OpenGLContext.passes.device import tracedwater  # noqa: E402 after the skip
from OpenGLContext.passes.device.tracedwater import pipeline_flags  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, PointLight, Shape, Transform, UnlitMaterial, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.scenegraph.water import BREEZE, CHOPPY, STILL, water_surface  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable, webgpu_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image  # noqa: E402 after the skip
from docbuild import framegraph  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (64, 64)
FLAT = STILL.varied(name='flat', steepness=0.0)
BED = (0.04, 0.04, 0.04)


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def lit(colour, roughness=0.8):
    return Appearance(material=PhysicalMaterial(baseColor=colour, metallic=0.0, roughness=roughness))


def red():
    return Appearance(material=UnlitMaterial(emissiveColor=(1.0, 0.0, 0.0)))


def placed(shape, at):
    return Transform(translation=at, children=[shape])


def sheet(style=FLAT, **given):
    mesh = water_surface(-10, 10, -10, 10, level=0.0, resolution=17, style=style, on_gpu=True, **given)
    return Shape(geometry=mesh, appearance=mesh.appearance)


def scene(*things, depth=1.0, style=FLAT, bed=BED):
    """A bed ``depth`` metres under a sheet of water, seen from above and in front, and a red panel above the view."""
    return [
        Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(0.0, -1.0, -0.2), intensity=2.0),
        placed(Shape(geometry=Box(size=(24.0, 0.2, 24.0)), appearance=lit(bed)), (0.0, -depth - 0.1, 0.0)),
        placed(Shape(geometry=Box(size=(4.0, 1.5, 0.2)), appearance=red()), (0.0, 6.0, -4.0)),
        sheet(style),
        *things,
    ]


def opened(children, api='vulkan', size=SIZE, **definition):
    reason = vulkan_unavailable(prefer='software') if api == 'vulkan' else webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    definition = merged({'water': {'traced': True}}, definition)
    definition.setdefault('ibl', 'off')
    definition.setdefault('shadows', False)
    return scene_context(children, size=size, api=api, software=True, **definition)


def settled(context, frames=3):
    """The last of ``frames`` frames drawn once the pass has prepared every shape (a loaded machine makes fewer shapes a frame)."""
    settled_image(context)
    for _ in range(frames):
        picture = drawn_image(context)
    assert not list(getattr(context.windowsystem.device, 'messages', []))
    return picture.astype(float)


def drawn(children, frames=3, size=SIZE, **definition):
    with opened(children, size=size, **definition) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        return settled(context, frames)


def plan_of(children, **definition):
    with opened(children, **definition) as context:
        settled(context, 1)
        return device_pass(context).prepare(context)


def test_the_sheet_reflects_a_panel_that_is_out_of_view():
    picture = drawn(scene(depth=3.0))
    reflecting, beside = picture[39:44, 20:44, 0].mean(), picture[30:35, 20:44, 0].mean()
    assert reflecting > beside + 20, (reflecting, beside)


def test_the_bed_shows_through_shallow_water_and_deep_water_is_the_medium():
    shallow = drawn(scene(depth=0.3, bed=(0.9, 0.8, 0.3)))[50:60, 20:44].mean()
    deep = drawn(scene(depth=60.0, bed=(0.9, 0.8, 0.3)))[50:60, 20:44].mean()
    assert shallow > 60 and deep < 0.5 * shallow, (shallow, deep)


def test_water_takes_the_red_of_the_bed_out_before_the_blue():
    pixel = drawn(scene(depth=6.0, bed=(0.9, 0.8, 0.3)))[50:60, 20:44].mean(axis=(0, 1))
    assert pixel[2] > pixel[0], pixel


def test_an_opaque_surface_in_front_of_the_sheet_is_not_covered_by_it():
    wall = placed(Shape(geometry=Box(size=(12.0, 3.0, 0.2)), appearance=lit((0.0, 0.9, 0.0), roughness=1.0)), (0.0, 1.5, 3.0))
    found = drawn(scene(wall))
    assert found[..., 1].max() > 100
    greens = found[..., 1] > 100
    assert found[greens][:, 0].max() < 60 and found[greens][:, 2].max() < 60


def test_a_sheet_that_the_option_turns_off_is_the_blended_planar_surface():
    on = plan_of(scene())
    off = plan_of(scene(), water={'traced': False})
    assert len(on.water_draws) == 1 and not off.water_draws
    assert not on.generated_plans and off.generated_plans


def test_a_sheet_that_traces_leaves_the_blended_steps():
    on = plan_of(scene())
    assert all(not each.waved for each in on.draws)


def test_a_light_makes_a_highlight_on_the_sheet():
    lamp = PointLight(location=(0.0, 1.0, -1.0), intensity=4.0, color=(1.0, 1.0, 1.0), radius=40.0)
    without = drawn(scene(depth=6.0))
    with_lamp = drawn(scene(lamp, depth=6.0))
    assert with_lamp[24:44, 16:48].max() > without[24:44, 16:48].max() + 30


def test_moving_water_validates_over_frames():
    children = scene(style=CHOPPY)
    mesh = children[5].geometry
    with opened(children) as context:
        pictures = []
        for tick in range(5):
            mesh.wave_time = 0.4 * tick
            pictures.append(drawn_image(context).astype(int))
        assert not list(getattr(context.windowsystem.device, 'messages', []))
        assert np.abs(pictures[-1] - pictures[-2]).max() > 4


def test_a_sheet_is_a_water_draw_only_where_a_wave_moves_a_mesh():
    plan = plan_of(scene())
    (draw,) = plan.water_draws
    assert tracedwater.eligible(draw)
    sheet = tracedwater.sheet_of(draw)
    assert len(sheet.block) == tracedwater.SHEET_BYTES


def test_the_option_is_off_by_default():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    with scene_context(scene(), size=SIZE, api='vulkan', software=True) as context:
        assert context.contextDefinition.water.traced is False


def test_a_device_with_no_ray_queries_draws_the_blended_sheet_and_says_so_once(caplog):
    caplog.set_level(logging.INFO)
    with opened(scene(), api='webgpu') as context:
        picture = settled(context)
        assert not device_pass(context).prepare(context).water_draws
    assert picture[50:60, 20:44].mean() > 0
    assert caplog.text.count('water.traced is off') == 1


def test_switching_the_option_off_draws_the_sheet_blended_again():
    with opened(scene(depth=3.0)) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('no ray queries')
        settled(context)
        assert device_pass(context).prepare(context).water_draws
        context.contextDefinition.water.traced = False
        settled(context)
        assert not device_pass(context).prepare(context).water_draws


def overhead(style, depth=0.6):
    """A bed under a sheet of ``style`` seen from straight above, lit by a sun that is high in the sky."""
    children = scene(depth=depth, style=style, bed=(0.8, 0.7, 0.5))
    children[0] = Viewpoint(position=(0.0, 2.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2.0))
    children[2] = DirectionalLight(direction=(-0.1, -1.0, -0.05), intensity=3.0)
    return children


def bed_pattern(caustics, style=BREEZE, depth=0.6):
    picture = drawn(overhead(style.varied(name='lit', caustics=caustics), depth))
    return picture[16:48, 16:48].mean(axis=2)


def test_the_ripple_gathers_the_sun_into_bright_patterns_on_the_bed():
    plain, gathered = bed_pattern(0.0), bed_pattern(1.0)
    assert gathered.std() > 1.5 * plain.std() + 1.0, (gathered.std(), plain.std())


def test_a_flat_sheet_gathers_no_light():
    plain, gathered = bed_pattern(0.0, FLAT), bed_pattern(1.0, FLAT)
    assert np.abs(plain - gathered).max() < 3, np.abs(plain - gathered).max()


def test_the_patterns_move_with_the_wave():
    children = overhead(BREEZE.varied(name='moving', caustics=1.0, speed=1.2))
    mesh = children[5].geometry
    with opened(children) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('no ray queries')
        mesh.wave_time = 0.0
        before = settled(context)[16:48, 16:48]
        mesh.wave_time = 0.7
        after = settled(context)[16:48, 16:48]
    assert np.abs(before - after).mean() > 1.0


def test_the_caustics_fade_with_the_depth_of_the_water():
    def effect(depth):
        return np.abs(bed_pattern(1.0, depth=depth) - bed_pattern(0.0, depth=depth)).mean()

    near, far = effect(0.3), effect(12.0)
    assert near > 1.0 and far < 0.4 * near, (near, far)


def test_the_bind_groups_of_the_sheet_are_kept_by_the_pipeline_they_were_made_for_and_not_by_its_address():
    """An address is reused once its object is collected, so a group made for a pipeline that is gone must not answer for the next."""
    with opened(scene(depth=1.0)) as context:
        settled(context)
        water = device_pass(context).screen.water
        pipelines = list(water._pipelines.values())
        assert pipelines and all(any(key[0] is each for key in water._groups) for each in pipelines)


def flags_of(children, **definition):
    """The ``SHEET_FLAGS`` (:func:`~OpenGLContext.passes.device.tracedwater.pipeline_flags`) of the pipelines the sheets of a drawn frame use."""
    with opened(children, **definition) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        settled(context)
        return {key[4] for key in device_pass(context).screen.water._pipelines}


def covered_bed(caustics):
    """The picture of a bed seen from straight above, lit by a sun that traced shadows keep from its left half by a slab over it."""
    children = overhead(BREEZE.varied(name='lit', caustics=caustics), 0.6)
    children.append(placed(Shape(geometry=Box(size=(1.4, 0.1, 3.0)), appearance=lit((0.5, 0.5, 0.5))), (-0.9, 1.0, 0.0)))
    return drawn(children, shadowing={'method': 'rays'}, shadows=True)[16:48, 8:56].mean(axis=2)


def test_the_caustics_are_on_the_bed_the_suns_shadow_leaves_lit_and_not_on_the_rest():
    gathered, plain = covered_bed(1.0), covered_bed(0.0)
    difference = np.abs(gathered - plain)
    shadowed, sunlit = difference[:, 4:16].mean(), difference[:, 32:44].mean()
    assert sunlit > 1.0 and shadowed < 0.3 * sunlit, (shadowed, sunlit)


def test_a_frame_with_traced_shadows_gives_the_sheet_the_shadow_mask_to_read():
    assert flags_of(scene(depth=1.0), shadowing={'method': 'rays'}, shadows=True) == {pipeline_flags(True, False, False)}
    assert flags_of(scene(depth=1.0)) == {pipeline_flags(False, False, False)}


def test_a_sheet_traces_against_the_thinned_copies_where_the_ray_alpha_mode_is_coarse(monkeypatch):
    assert flags_of(scene(depth=1.0)) == {pipeline_flags(False, False, False)}
    monkeypatch.setenv('OPENGLCONTEXT_RAY_ALPHA', 'coarse')
    renderoptions.reset_env_cache()
    assert flags_of(scene(depth=1.0)) == {pipeline_flags(False, True, False)}


def test_pixels_that_share_a_reflection_ray_show_the_reflection_the_rays_of_every_pixel_show():
    """A flat sheet over a panel: the pixels of a quad have the same reflected direction, so what they share is what each would trace."""
    each = drawn(scene(depth=3.0))
    shared = drawn(scene(depth=3.0), water={'reflectionShare': 4})
    reflecting = (slice(39, 44), slice(20, 44))
    assert shared[reflecting][..., 0].mean() > 0.9 * each[reflecting][..., 0].mean()
    assert np.abs(shared - each).mean() < 1.0, np.abs(shared - each).mean()


def test_pixels_that_share_a_reflection_ray_follow_the_ripple_as_closely_as_the_ripple_allows():
    """Over rippled water the pixels of a quad differ in the direction they reflect: sharing takes some of the detail and none of the colour."""
    each = drawn(scene(depth=3.0, style=BREEZE))
    shared = drawn(scene(depth=3.0, style=BREEZE), water={'reflectionShare': 4})
    assert abs(shared.mean() - each.mean()) < 0.03 * each.mean() + 1.0, (shared.mean(), each.mean())
    assert np.abs(shared - each).mean() < 6.0, np.abs(shared - each).mean()


def test_a_sheet_shares_reflection_rays_by_the_definitions_waterReflectionShare():  # noqa: N802 a field's name
    assert flags_of(scene(depth=1.0)) == {pipeline_flags(False, False, False)}
    assert flags_of(scene(depth=1.0), water={'reflectionShare': 4}) == {pipeline_flags(False, False, True)}


def test_the_environment_names_the_reflection_share_where_the_definition_does_not(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_WATER_REFLECTION_SHARE', '4')
    renderoptions.reset_env_cache()
    assert flags_of(scene(depth=1.0)) == {pipeline_flags(False, False, True)}


def lamps(count, seed=11):
    """``count`` white lamps over the sheet, each reaching a few metres."""
    rng = np.random.default_rng(seed)
    return [PointLight(location=(float(x), 1.0, float(z)), intensity=4.0, color=(1.0, 1.0, 1.0), radius=3.0, attenuation=(0.0, 0.0, 1.0))
            for x, z in (rng.random((count, 2)) - 0.5) * 16.0]


def test_water_lit_by_many_lamps_is_what_every_lamp_gives_it(monkeypatch):
    """With more lights than ``TILED_FROM`` the sheet reads its tile's list, which holds every lamp that reaches the tile."""
    from OpenGLContext.passes.device import lighttiles
    children = scene(*lamps(40), depth=6.0)
    tiled = drawn(children)
    monkeypatch.setattr(lighttiles, 'TILED_FROM', 10 ** 6)
    untiled = drawn(scene(*lamps(40), depth=6.0))
    assert np.abs(tiled - untiled).max() < 3.0, np.abs(tiled - untiled).max()


def test_water_is_lit_by_the_lights_of_its_tile_and_no_others(monkeypatch):
    """Lamps that reach no tile light the lit surfaces nowhere, and the sheet takes no light from them either."""
    from OpenGLContext.passes.device import lighttiles
    shown = drawn(scene(*lamps(40), depth=6.0))
    none = drawn(scene(depth=6.0))
    assert shown[24:44, 16:48].max() > none[24:44, 16:48].max() + 30
    monkeypatch.setattr(lighttiles, 'reaches', lambda rows: np.zeros(len(rows)))
    out_of_reach = drawn(scene(*lamps(40), depth=6.0))
    assert out_of_reach[24:44, 16:48].max() < none[24:44, 16:48].max() + 5, (out_of_reach[24:44, 16:48].max(), none[24:44, 16:48].max())


def crests_from_above(style):
    """Deep water of ``style`` seen from straight above on a fine mesh, lit from high up: the picture of its middle."""
    children = overhead(style, depth=8.0)
    children[0] = Viewpoint(position=(0.0, 14.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2.0), fieldOfView=1.4)
    mesh = water_surface(-10, 10, -10, 10, level=0.0, resolution=81, style=style, on_gpu=True, when=0.0)
    mesh.wave_time = 2.0
    children[5] = Shape(geometry=mesh, appearance=mesh.appearance)
    return drawn(children, size=(96, 96))[16:80, 16:80]


def test_crests_that_are_pinched_carry_foam():
    """Foam is where the swell's plan is pinched: a style with a crest shows white on its crests that the same style without one does not."""
    steep = CHOPPY.varied(name='steep', steepness=0.0, caustics=0.0, crest=0.95)
    plain = steep.varied(name='plain', crest=0.0)
    foam = (crests_from_above(steep) > 150).all(axis=2).sum()
    none = (crests_from_above(plain) > 150).all(axis=2).sum()
    assert foam > 2 * none + 10, (foam, none)


def test_a_style_with_a_body_and_films_packs_them_in_the_sheets_block():
    """The body of the water and its films are the last rows of a sheet's block: colour and visibility, absorption, then oil, litter and scum."""
    from types import SimpleNamespace
    style = BREEZE.varied(name='canal', bodyVisibility=2.5, bodyColor=(0.1, 0.08, 0.02), bodyAbsorption=(0.7, 0.5, 1.0), oil=0.4, litter=0.3, scum=0.2)
    mesh = water_surface(-10, 10, -10, 10, level=0.0, resolution=9, style=style, on_gpu=True)
    draw = SimpleNamespace(wave=mesh, block=bytes(512), world=None, cull='none', front_face='ccw', mesh=object())
    sheet = tracedwater.sheet_of(draw)
    rows = np.frombuffer(sheet.block[128:128 + 9 * 16], np.float32).reshape(9, 4)
    assert np.allclose(rows[4], (0.1, 0.08, 0.02, 2.5))
    assert np.allclose(rows[7, :3], (0.7, 0.5, 1.0))
    assert np.allclose(rows[8, :3], (0.4, 0.3, 0.2))


def test_a_style_with_no_body_takes_the_medium_and_clear_water_absorption():
    from types import SimpleNamespace
    from OpenGLContext.scenegraph.water import medium
    mesh = water_surface(-10, 10, -10, 10, level=0.0, resolution=9, style=BREEZE, on_gpu=True)
    draw = SimpleNamespace(wave=mesh, block=bytes(512), world=None, cull='none', front_face='ccw', mesh=object())
    rows = np.frombuffer(tracedwater.sheet_of(draw).block[128:128 + 9 * 16], np.float32).reshape(9, 4)
    held = medium.MEDIA[medium.WATER]
    assert np.allclose(rows[4], (*held.color, held.visibility))
    assert np.allclose(rows[7, :3], tracedwater.CLEAR_ABSORPTION)
    assert np.allclose(rows[8], 0.0)


def test_a_silty_body_takes_the_blue_out_of_deep_water_first():
    silty = FLAT.varied(name='silty', bodyVisibility=3.0, bodyColor=(0.03, 0.025, 0.008), bodyAbsorption=(0.7, 0.45, 1.0))
    pixel = drawn(scene(depth=6.0, bed=(0.9, 0.8, 0.3), style=silty))[50:60, 20:44].mean(axis=(0, 1))
    assert pixel[0] > pixel[2], pixel


def close_over(style, at=0.0, height=1.2):
    """A sheet of ``style`` seen from straight above at ``height`` metres, ``at`` metres along x, lit from high up: the picture of its middle."""
    children = overhead(style, depth=3.0)
    children[0] = Viewpoint(position=(at, height, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2.0))
    children[5] = sheet(style)
    return drawn(children, size=(96, 96))[16:80, 16:80]


STRETCH = (0.0, 3.0, 6.0, 9.0)


def test_litter_floats_on_the_surface_in_flecks():
    clean = close_over(FLAT.varied(name='clean', litter=0.0))
    dirty = close_over(FLAT.varied(name='dirty', litter=1.0))
    assert dirty.mean(axis=2).std() > clean.mean(axis=2).std() + 2.0, (dirty.mean(axis=2).std(), clean.mean(axis=2).std())


def test_foam_gathers_in_lines_along_the_wind():
    """Seen from 3 m, over a stretch of the water, a style with ``scum`` has pale foam in lines that the same style without it does not."""
    def foam(at):
        clean = close_over(FLAT.varied(name='clean', scum=0.0, flow=(1.0, 0.0)), at, 3.0)
        lined = close_over(FLAT.varied(name='lined', scum=1.0, flow=(1.0, 0.0)), at, 3.0)
        return int(((lined - clean).mean(axis=2) > 25).sum()), int(((clean - lined).mean(axis=2) > 25).sum())
    found = [foam(at) for at in STRETCH]
    assert sum(more for more, _less in found) > 60 and sum(less for _more, less in found) == 0, found


def test_an_oil_slick_changes_what_the_water_reflects_and_the_picture_stays_valid():
    def difference(at):
        return np.abs(close_over(BREEZE.varied(name='clean', oil=0.0, caustics=0.0), at, 3.0) - close_over(BREEZE.varied(name='slick', oil=1.0, caustics=0.0), at, 3.0)).mean()
    assert max(difference(at) for at in STRETCH) > 0.3


def posts(depth=1.5):
    """A field of white posts 0.2 m apart on a bed ``depth`` metres down, reaching to 0.1 m under the sheet: corners that occlude each other."""
    return [placed(Shape(geometry=Box(size=(0.6, depth - 0.1, 0.6)), appearance=lit((0.9, 0.9, 0.9))), (x, -0.5 * (depth + 0.1), z))
            for x in np.arange(-4.0, 4.5, 0.8) for z in np.arange(-6.0, 3.5, 0.8)]


def occluding_bed(**definition):
    """The frame of :func:`posts` under a sheet in a bright environment, and its G-buffer's surface classes."""
    return corrected_frame(scene(*posts(), depth=1.5, bed=(0.9, 0.9, 0.9)), ibl='analytic', iblIntensity=4.0, **definition)


def corrected_frame(children, **definition):
    """The picture of a drawn frame, top row first, and the surface classes of its G-buffer (``gbuffertargets``), top row first, or None where it has none."""
    with opened(children, **definition) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        picture = settled(context)
        textures = device_pass(context).screen.gbuffer_textures
        if textures is None:
            return picture, None
        return picture, np.rint(device.read_texture(textures.surface)[..., 2].astype(float)).astype(int)


#: Rows of the picture of :func:`scene` that the sheet covers from side to side.
UNDER_THE_SHEET = (slice(44, 64), slice(0, 64))


def test_the_pixels_of_the_water_are_a_surface_the_screen_space_passes_leave_alone():
    """The G-buffer holds the bed under a sheet; over the sheet's pixels its class is 0, which no screen-space pass corrects."""
    _picture, classes = occluding_bed(occlusion={'method': 'screen'})
    assert classes is not None and (classes[UNDER_THE_SHEET] == 0).all(), np.unique(classes[UNDER_THE_SHEET], return_counts=True)


def test_ambient_occlusion_does_not_darken_the_water_with_the_bed_under_it():
    """Posts under the sheet make a bed that occludes itself; the water over it is the same picture with the occlusion on and off."""
    occluded, _classes = occluding_bed(occlusion={'method': 'screen'})
    open_, _classes = occluding_bed(occlusion={'method': 'off'})
    difference = np.abs(occluded - open_)[UNDER_THE_SHEET]
    assert difference.mean() < 0.1, (difference.mean(), difference.max())


def far_wall(**definition):
    """The red of the sheet's pixels where it reflects a red wall 120 m behind it, the near panel taken away."""
    children = scene(depth=3.0)
    children[4] = placed(Shape(geometry=Box(size=(400.0, 400.0, 1.0)), appearance=red()), (0.0, 0.0, -120.0))
    return drawn(children, **definition)[16:40, 20:44, 0].mean()


def test_the_water_reflects_a_wall_120_metres_away_by_default():
    assert far_wall() > 60, far_wall()


def test_a_reflection_reach_leaves_what_is_further_to_the_environment():
    """``water.reflectionReach`` ends the sheet's reflection rays: a wall past it is not met, and the ray reads the environment."""
    reflected, ended = far_wall(), far_wall(water={'reflectionReach': 60.0})
    assert ended < 0.2 * reflected, (reflected, ended)
    assert far_wall(water={'reflectionReach': 200.0}) > 0.9 * reflected


def test_the_environment_names_the_reflection_reach_where_the_definition_does_not(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_WATER_REFLECTION_REACH', '60')
    renderoptions.reset_env_cache()
    assert far_wall() < 0.2 * far_wall(water={'reflectionReach': 0.0})


def test_a_sheet_traces_along_the_swell_where_the_ripple_is_shaded(monkeypatch):
    assert flags_of(scene(depth=1.0), water={'reflectionRipple': 'shaded'}) == {pipeline_flags(False, False, False, True)}
    monkeypatch.setenv('OPENGLCONTEXT_WATER_REFLECTION_RIPPLE', 'shaded')
    renderoptions.reset_env_cache()
    assert flags_of(scene(depth=1.0)) == {pipeline_flags(False, False, False, True)}
    assert flags_of(scene(depth=1.0), water={'reflectionRipple': 'traced'}) == {pipeline_flags(False, False, False, False)}


def test_a_flat_sheet_reflects_the_same_with_the_ripple_traced_or_shaded():
    traced = drawn(scene(depth=3.0))
    shaded = drawn(scene(depth=3.0), water={'reflectionRipple': 'shaded'})
    assert np.abs(shaded - traced).mean() < 0.2, np.abs(shaded - traced).mean()


def test_a_shaded_ripple_keeps_the_colour_and_the_ripple_of_what_the_water_reflects():
    """Over rippled water the shaded ripple moves what the frame before showed and the environment by the ripple, as the traced rays do."""
    traced = drawn(scene(depth=3.0, style=BREEZE), ibl='analytic')
    shaded = drawn(scene(depth=3.0, style=BREEZE), ibl='analytic', water={'reflectionRipple': 'shaded'})
    flat = drawn(scene(depth=3.0, style=FLAT), ibl='analytic')
    sheet = (slice(30, 64), slice(0, 64))
    assert abs(shaded[sheet].mean() - traced[sheet].mean()) < 0.03 * traced[sheet].mean() + 1.0, (shaded[sheet].mean(), traced[sheet].mean())
    assert np.abs(shaded - traced)[sheet].mean() < 6.0, np.abs(shaded - traced)[sheet].mean()
    ripple = np.abs(traced - flat)[sheet].mean()
    assert np.abs(shaded - flat)[sheet].mean() > 0.5 * ripple, (np.abs(shaded - flat)[sheet].mean(), ripple)


def test_a_sheet_reads_its_reflection_from_a_pass_at_half_the_size(monkeypatch):
    assert flags_of(scene(depth=1.0), water={'reflectionScale': 0.5}) == {pipeline_flags(False, False, False, False, True)}
    monkeypatch.setenv('OPENGLCONTEXT_WATER_REFLECTION_SCALE', '0.5')
    renderoptions.reset_env_cache()
    assert pipeline_flags(False, False, False, False, True) in flags_of(scene(depth=1.0))


def test_a_reflection_at_half_the_size_shows_what_a_ray_for_each_pixel_shows():
    """A flat sheet over a panel: the reflection of the four nearest texels the sheet covers is the reflection of the pixel."""
    each = drawn(scene(depth=3.0))
    half = drawn(scene(depth=3.0), water={'reflectionScale': 0.5})
    reflecting = (slice(39, 44), slice(20, 44))
    assert half[reflecting][..., 0].mean() > 0.9 * each[reflecting][..., 0].mean()
    assert np.abs(half - each).mean() < 1.0, np.abs(half - each).mean()


def test_a_reflection_at_half_the_size_takes_nothing_from_beside_the_sheet():
    """A green wall in front of the sheet: the water's pixels beside it read the texels the sheet covers, and the wall stays green."""
    wall = placed(Shape(geometry=Box(size=(12.0, 3.0, 0.2)), appearance=lit((0.0, 0.9, 0.0), roughness=1.0)), (0.0, 1.5, 3.0))
    each = drawn(scene(wall, depth=3.0))
    half = drawn(scene(wall, depth=3.0), water={'reflectionScale': 0.5})
    assert np.abs(half - each).mean() < 1.0, np.abs(half - each).mean()
    greens = each[..., 1] > 100
    assert np.abs(half - each)[greens].max() < 3, np.abs(half - each)[greens].max()


def low_over(style, **definition):
    """A sheet of ``style`` seen from 1 m above it at a glance, 128 pixels square, where the ripple's waves are a few pixels across."""
    children = scene(depth=3.0, style=style)
    children[0] = Viewpoint(position=(0.0, 1.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(12.0)))
    return drawn(children, size=(128, 128), ibl='analytic', **definition)[64:128]


def test_a_reflection_at_half_the_size_follows_the_ripple_of_the_pixels():
    """The ripple's waves a few of the water pass's pixels across, which the half-size pass leaves out, move what each pixel reads of it."""
    each, half = low_over(BREEZE), low_over(BREEZE, water={'reflectionScale': 0.5})
    assert np.abs(half - each).mean() < 1.0, np.abs(half - each).mean()


def water_records(**definition):
    """The passes of a drawn frame that run a program of the water's sheet (:class:`~OpenGLContext.debug.passlog.PassRecord`), in order."""
    with opened(scene(depth=3.0), **definition) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        log = PassLog.attach(device)
        try:
            settled(context)
        finally:
            log.detach()
        return [record for record in log.last_frame() if 'water:' in record.name]


def traced_passes(**definition):
    """``(entry, size)`` of each of :func:`water_records`."""
    return [(record.name.rsplit(':', 1)[-1], record.size) for record in water_records(**definition)]


def test_the_guides_frame_catalogue_files_the_waters_passes_under_water():
    filed = [framegraph.entry_for(dataclasses.asdict(record)).id for record in water_records()]
    assert filed == ['water'] * 3


@pytest.mark.parametrize('share', [1, 4])
def test_the_reflection_of_a_sheet_is_traced_by_a_compute_pass_from_the_rays_the_sheet_draws(share):
    assert traced_passes(water={'reflectionShare': share}) == [
        ('water_rays_fragment', SIZE), ('water_trace_compute', SIZE), ('water_fragment', SIZE)]


def test_a_reflection_at_half_the_size_has_its_rays_drawn_and_traced_at_half_the_size():
    half = (SIZE[0] // 2, SIZE[1] // 2)
    assert traced_passes(water={'reflectionScale': 0.5}) == [
        ('water_rays_fragment', half), ('water_trace_compute', half), ('water_fragment', SIZE)]


def test_of_two_sheets_over_each_other_a_pixel_reflects_along_the_ray_of_the_nearer():
    """A rippled sheet under a flat one: the rays of the pixels both cover are the flat sheet's, as their colour is."""
    alone = drawn(scene(depth=3.0))
    both = drawn(scene(placed(sheet(BREEZE), (0.0, -0.5, 0.0)), depth=3.0))
    reflecting = (slice(39, 44), slice(20, 44))
    assert np.abs(both - alone)[reflecting].mean() < 0.5, np.abs(both - alone)[reflecting].mean()
