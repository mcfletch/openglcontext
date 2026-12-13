"""oglc-showcase: the Vulkan renderer's showcase scene, without a window, and one frame drawn on a software device."""
from pathlib import Path

import numpy as np
import pytest

from OpenGLContext.bin.showcase import main as showcase_main
from OpenGLContext.bin.showcase import skyline, textures
from OpenGLContext.bin.showcase.scene import TIMES, Showcase
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import lod, rayproxy
from OpenGLContext.viewer.camerapath import CameraPath
from tests.helpers.tomlreader import tomllib


@pytest.fixture(scope='module')
def scene():
    return Showcase(detail=0.25, towers=8)


class TestTheScene:

    def test_it_has_more_than_a_hundred_lights(self, scene):
        counts = scene.light_counts()
        assert counts['total'] > 100
        assert counts['emissive lights'] > counts['nodes'] / 2, 'most of the light is from glowing shapes'

    def test_the_same_seed_makes_the_same_scene(self, scene):
        again = Showcase(detail=0.25, towers=8)
        assert len(again.children) == len(scene.children)
        assert again.light_counts() == scene.light_counts()
        first = [np.asarray(c.geometry.positions)[:4] for c in scene.children if getattr(getattr(c, 'geometry', None), 'positions', None) is not None][:30]
        second = [np.asarray(c.geometry.positions)[:4] for c in again.children if getattr(getattr(c, 'geometry', None), 'positions', None) is not None][:30]
        assert all(np.array_equal(a, b) for a, b in zip(first, second))

    def test_every_shape_of_the_scene_is_a_static_mesh_the_pass_pools(self, scene):
        from OpenGLContext.scenegraph import basenodes

        shapes = [child for child in scene.children if isinstance(child, basenodes.Shape)]
        assert len(shapes) > 100
        assert all(getattr(shape.geometry, 'static', False) for shape in shapes)

    def test_two_cars_drive_on_routes(self, scene):
        assert {route[1] for route in scene.routes} == {'fraction_changed', 'value_changed'}
        assert sum(route[3] == 'set_translation' for route in scene.routes) == 2

    def test_the_palm_crowns_sway_on_one_clock(self, scene):
        turning = [route for route in scene.routes if route[3] == 'set_rotation']
        assert len(turning) >= 4
        assert len({id(route[0]) for route in scene.routes if route[3] == 'set_fraction' and route[2] in [r[0] for r in turning]}) == 1

    def test_the_weather_is_damp_with_a_few_puddles_and_a_drizzle(self, scene):
        assert 0.4 <= scene.weather.wetness <= 0.7
        assert 0.1 <= scene.weather.puddles <= 0.3
        assert 0.0 < scene.weather.rainIntensity <= 0.5

    def test_the_sky_is_overcast_and_follows_the_weather(self, scene):
        assert scene.weather.overcast == 1.0
        assert scene.weather_sky.level == scene.weather_sky.levels

    def test_the_first_viewpoint_is_the_crane_shot_start(self, scene):
        from OpenGLContext.scenegraph import basenodes

        view = next(child for child in scene.children if isinstance(child, basenodes.Viewpoint))
        start = CameraPath.read(showcase_main.path_file('hero')).eye_at(0.0)
        assert np.allclose(view.position, start, atol=1e-3)


class TestWhatMayBeLeftOut:

    def test_leaving_parts_out_makes_a_smaller_scene(self, scene):
        bare = Showcase(detail=0.25, towers=3, omit=['litter', 'midrise', 'people', 'planters', 'sway'], traffic=False)
        assert len(bare.children) < len(scene.children)
        assert not any(route[3] == 'set_rotation' for route in bare.routes)
        assert bare.routes == []


class TestTheKeys:

    def test_rain_toggles(self, scene):
        definition = ContextDefinition()
        assert scene.press('r', definition) == 'rain off' and scene.weather.rainIntensity == 0
        assert scene.press('r', definition) == 'rain on' and scene.weather.rainIntensity > 0

    def test_wetness_steps_dry_damp_wet(self):
        local = Showcase(detail=0.25, towers=3)
        seen = [local.press('w', ContextDefinition()) for _ in range(3)]
        assert [round(local.weather.wetness, 2)] == [0.5]
        assert 'wet' in seen[1] and 'dry' in seen[2] or 'wet' in seen[1] + seen[2]

    def test_the_cloud_key_steps_clear_broken_overcast_and_repaints_the_sky(self):
        local = Showcase(detail=0.25, towers=3)
        overcast = np.array(local.sky._equirect, copy=True)
        assert local.press('c', ContextDefinition()) == 'cloud: clear' and local.weather.overcast == 0.0
        assert not np.array_equal(local.sky._equirect, overcast)
        assert local.press('c', ContextDefinition()) == 'cloud: broken' and local.weather.overcast == 0.5
        assert local.press('c', ContextDefinition()) == 'cloud: overcast' and np.array_equal(local.sky._equirect, overcast)

    def test_time_of_day_changes_the_sky_and_wraps(self):
        local = Showcase(detail=0.25, towers=3)
        first = np.array(local.sky._equirect, copy=True)
        assert local.press('n', ContextDefinition()) == 'time: %s' % TIMES[1][0]
        assert local.sky._equirect.mean() < first.mean()
        local.press('n', ContextDefinition())
        assert local.press('n', ContextDefinition()) == 'time: %s' % TIMES[0][0]

    @pytest.mark.parametrize('key, field', [('f', 'volumetricFog'), ('e', 'emissiveLights'), ('s', 'rayTracedShadows'),
                                            ('g', 'rayTracedReflections'), ('o', 'rayTracedOcclusion'), ('i', 'rayTracedGI')])
    def test_a_feature_key_toggles_its_option(self, scene, key, field):
        definition = ContextDefinition()
        before = bool(getattr(definition, field))
        scene.press(key, definition)
        assert bool(getattr(definition, field)) is not before
        scene.press(key, definition)
        assert bool(getattr(definition, field)) is before

    def test_the_haze_keys_scale_the_density(self, scene):
        definition = ContextDefinition()
        base = float(definition.volumetricFogDensity)
        scene.press(']', definition)
        assert definition.volumetricFogDensity > base
        scene.press('[', definition)
        scene.press('[', definition)
        assert definition.volumetricFogDensity < base

    def test_the_lamps_switch(self, scene):
        assert scene.press('l', ContextDefinition()) == 'street lamps off'
        assert not any(light.on for lamp in scene.lamps for light in lamp.lights)
        assert scene.press('l', ContextDefinition()) == 'street lamps on'

    def test_the_prices_change(self, scene):
        assert scene.press('p', ContextDefinition()) == 'prices changed'

    def test_a_key_the_scene_does_not_use_says_nothing(self, scene):
        assert scene.press('q', ContextDefinition()) == ''

    def test_the_help_names_every_key(self):
        assert all(key in Showcase.help() for key in Showcase.KEYS)


class TestTheCommand:

    def test_it_is_installed(self):
        project = tomllib.loads((Path(__file__).resolve().parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
        assert project['project']['scripts']['oglc-showcase'] == 'OpenGLContext.bin.showcase.main:main'

    def test_help_prints_the_keys_and_opens_no_window(self, capsys):
        with pytest.raises(SystemExit):
            showcase_main.main(['--help'])
        assert 'keys:' in capsys.readouterr().out

    def test_the_defaults_turn_every_feature_on(self):
        fields = showcase_main.definition_fields(showcase_main.arguments([]))
        for name in ('emissiveLights', 'volumetricFog', 'weather', 'bloom', 'rayTracedShadows', 'rayTracedReflections', 'rayTracedOcclusion'):
            assert fields[name], name
        assert fields['api'] == 'vulkan' and fields['temporalAA'] == 'taau'
        assert not fields['rayTracedGI'] and showcase_main.definition_fields(showcase_main.arguments(['--gi']))['rayTracedGI']

    def test_the_command_line_turns_features_off(self):
        fields = showcase_main.definition_fields(showcase_main.arguments(['--no-rays', '--no-fog', '--render-scale', '0.5']))
        assert 'rayTracedShadows' not in fields and not fields['volumetricFog'] and fields['renderScale'] == 0.5

    def test_quality_gives_way_to_the_frame_rate(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_QUALITY_LADDER', raising=False)
        assert showcase_main.definition_fields(showcase_main.arguments([]))['qualityLadder'] is True

    @pytest.mark.parametrize('line', [['--full-quality'], ['--at', 'hero:6']])
    def test_full_quality_and_a_still_are_drawn_whatever_the_frame_rate(self, line, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_QUALITY_LADDER', raising=False)
        assert showcase_main.definition_fields(showcase_main.arguments(line))['qualityLadder'] is False

    def test_the_shell_switches_the_quality_ladder_off(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_QUALITY_LADDER', '0')
        assert showcase_main.definition_fields(showcase_main.arguments([]))['qualityLadder'] is False

    @pytest.mark.parametrize('name', sorted(showcase_main.PATHS.values()))
    def test_each_camera_path_runs_twenty_seconds_and_stays_off_the_ground(self, name):
        path = CameraPath.read(showcase_main.path_file(name))
        assert path.duration == 20.0 and path.name == name
        eyes = np.array([path.eye_at(t) for t in np.linspace(0.0, 20.0, 41)])
        assert eyes[:, 1].min() > 1.0
        assert np.abs(np.diff(eyes, axis=0)).max() < 4.0, 'no jump between samples a half second apart'


class TestTheSkyline:

    def test_towers_stand_between_three_and_eight_hundred_metres_out_and_are_tall(self):
        towers = skyline.plan_towers(2, 14)
        assert len(towers) == 14
        for tower in towers:
            assert 295.0 <= np.hypot(tower.x, tower.z) <= 805.0
            assert tower.height >= 120.0

    def test_the_same_seed_plans_the_same_towers(self):
        assert skyline.plan_towers(5, 10) == skyline.plan_towers(5, 10)
        assert skyline.plan_towers(5, 10) != skyline.plan_towers(6, 10)

    def test_a_windows_picture_is_lit_in_runs_of_floors_and_varies_with_the_seed(self):
        one = textures.tower_windows(10, 30, 1, size=(80, 240))
        assert one.shape == (240, 80, 3) and one.dtype == np.uint8
        assert 0.1 < (one.max(axis=2) > 0).mean() < 0.6
        assert not np.array_equal(one, textures.tower_windows(10, 30, 2, size=(80, 240)))
        assert np.array_equal(one, textures.tower_windows(10, 30, 1, size=(80, 240)))

    def test_a_towers_faces_read_the_whole_picture(self):
        sides, roof = skyline.tower_geometry(skyline.Tower(0, 0, 30, 20, 100, 8, 25, 1, None, 0))
        assert sides.texcoords.min() == 0.0 and sides.texcoords.max() == 1.0
        assert sides.positions[:, 1].max() == 100.0 and roof.positions[:, 1].min() >= 100.0


    def test_a_tall_tower_sets_back_in_three_tiers_that_stack_to_its_height(self):
        tower = skyline.Tower(0, 0, 40, 30, 300, 11, 75, 1, (1.0, 0.0, 0.5), 0)
        tiers = skyline.Skyline.tiers(tower)
        assert len(tiers) == 3
        assert sum(tier.height for tier in tiers) == pytest.approx(300.0)
        assert tiers[0].width > tiers[1].width > tiers[2].width
        assert [tier.crown for tier in tiers] == [None, None, (1.0, 0.0, 0.5)]
        assert len(skyline.Skyline.tiers(skyline.Tower(0, 0, 40, 30, 150, 11, 37, 1, None, 0))) == 2

    def test_blocks_are_built_as_geometry_with_rooms_behind_their_lit_windows(self, scene):
        cells = scene.skyline.cells
        rooms = [cells.geometry(cell, 0, 'room') for cell in cells.occupied]
        assert sum(len(g.positions) for g in rooms if g is not None) > 4 * 1000
        assert all(look.wall in skyline.WALL_MATERIALS for look in skyline.BLOCK_LOOKS.values())
        walls = {key for cell in cells.occupied for key in ('wall:brick', 'wall:concrete') if cells.geometry(cell, 0, key) is not None}
        assert walls == {'wall:brick', 'wall:concrete'}

    def test_a_block_takes_its_decor_from_the_stream_only_near_the_site(self, scene):
        sky = scene.skyline
        assert [sky._near_site(0.0, -distance) for distance in (100.0, 200.0, 320.0)] == [True, True, False]

    def test_each_cell_is_a_chain_of_the_blocks_levels_that_the_pass_culls_and_chooses_among(self, scene):
        sky = scene.skyline
        assert len(sky.chains) == len(sky.cells.occupied) > 20
        assert all(chain in sky.nodes and len(chain.level) == len(skyline.LEVEL_DETAILS) for chain in sky.chains)
        near, mid, far = sky.cells.triangles()
        assert near > mid > 4 * far > 0
        for chain in sky.chains:
            assert chain.radius < 2.5 * sky.CELL and chain.screenCoverage[-1] == 0.0
            assert chain.levelAt(sky.HANDOVER[0] - 5.0, 1.0, lod.viewer_tangent()) == 0
            assert chain.levelAt(sky.HANDOVER[1] + 5.0, 1.0, lod.viewer_tangent()) == 2

    def test_the_ray_scene_holds_the_blocks_flat_and_not_the_chains(self, scene):
        sky = scene.skyline
        proxies = [node for node in sky.nodes if isinstance(node, rayproxy.RayProxy)]
        assert len(proxies) == 1
        assert sum(len(shape.geometry.indices) // 3 for shape in proxies[0].children) == sky.cells.triangles()[-1]
        assert all(shape.visibleToRays is False for chain in sky.chains for level in chain.level for shape in level.children)

    def test_the_levels_light_the_same_windows(self, scene):
        cells = scene.skyline.cells
        checked = 0
        for cell in cells.occupied:
            fine, recess, flat = (cells.geometry(cell, level, 'room') for level in range(3))
            if fine is None or recess is None or flat is None:
                continue
            # a lit window is a quad at the two coarser levels, and a room of five at the finest, on the faces that look toward the site
            assert len(recess.positions) == len(flat.positions) <= len(fine.positions) <= 5 * len(flat.positions)
            checked += 1
        assert checked > 10

    def test_the_same_seed_makes_the_same_blocks(self, scene):
        again = Showcase(detail=0.25, towers=8).skyline
        assert again.cells.triangles() == scene.skyline.cells.triangles()

    def test_the_shops_of_the_mid_rise_row_are_lit_rooms_four_metres_up(self, scene):
        cells = scene.skyline.cells
        shops = []
        for cell in cells.occupied:
            rooms = cells.geometry(cell, 0, 'room')
            if rooms is not None:
                shops.append(rooms.positions[np.abs(rooms.positions[:, 2] - (-84.0 - 0.3)) < 0.5])
        front = np.concatenate(shops)
        assert len(front) > 0 and front[:, 1].min() < 1.0

    def test_a_facade_has_metal_mullions_between_columns_and_glass_between_them(self):
        maps = textures.facade(4, 6, 8)
        assert maps.base.shape == (48, 32, 3) and maps.metallic[:, 0].min() == 1.0
        assert maps.metallic[20, 3] == 0.0 and maps.roughness[20, 3] < maps.roughness[20, 0]


class TestTheGroundMaps:

    def test_concrete_stays_rough_and_is_swept_by_the_broom(self):
        maps = textures.concrete_apron((2.0, 2.0), 96.0, 3)
        roughness = np.asarray(maps.roughness)
        assert roughness.min() >= 0.4 and roughness.mean() > 0.8
        relief = np.asarray(maps.height)
        sweep = textures._sweeps((192, 192), 4, 96.0)
        assert np.abs(np.diff(sweep, axis=0)).mean() > 2.0 * np.abs(np.diff(sweep, axis=1)).mean(), 'ridges run along a row and change from row to row'
        assert relief.std() > 0.05

    def test_asphalt_is_rougher_than_the_polish_of_its_wheel_tracks(self):
        maps = textures.asphalt_road(8.0, 6.0, 24.0, 3)
        assert 0.35 < np.asarray(maps.roughness).mean() < np.asarray(textures.concrete_apron((2.0, 2.0), 24.0, 3).roughness).mean()

    def test_a_patch_of_apron_is_the_size_asked_and_the_same_for_a_seed(self):
        one = textures.concrete_apron((2.0, 2.0), 48.0, seed=3)
        assert one.base.shape == (96, 96, 3)
        assert np.array_equal(one.base, textures.concrete_apron((2.0, 2.0), 48.0, seed=3).base)
        assert not np.array_equal(one.base, textures.concrete_apron((2.0, 2.0), 48.0, seed=4).base)

    def test_wear_darkens_and_a_joint_is_darker_than_the_slab(self):
        worn = textures.concrete_apron((4.0, 4.0), 48.0, seed=1, slab=2.0, wear=2.0)
        clean = textures.concrete_apron((4.0, 4.0), 48.0, seed=1, slab=2.0, wear=0.0, stains=0, cracks=0, patches=0, tyre_marks=0)
        assert worn.base.mean() < clean.base.mean()
        joint = clean.base[:, 0:2].mean()
        assert joint < clean.base[:, 24:40].mean() * 0.85

    def test_the_road_paint_continues_across_patches(self):
        # patches of 30 m with a 9 m period of dashes (3 m of paint): the second patch's first dash is where the pattern puts it
        first = textures.asphalt_road(30.0, 6.0, 16.0, 1, x0=0.0)
        second = textures.asphalt_road(30.0, 6.0, 16.0, 1, x0=30.0)
        row = int(3.0 * 16.0)

        def painted(maps, x0):
            columns = np.nonzero(maps.base[row - 1:row + 1].mean(axis=2).min(axis=0) > 0.15)[0]
            return [x0 + (i + 0.5) / 16.0 for i in columns]
        found = painted(first, 0.0) + painted(second, 30.0)
        assert any(x < 30.0 for x in found) and any(x >= 30.0 for x in found)
        assert all((x % 9.0) < 3.2 for x in found), 'every painted column is in a dash of the 9 m pattern'

    def test_features_are_drawn_where_they_are_asked(self):
        plain = textures.concrete_apron((4.0, 4.0), 40.0, seed=2, wear=0.0, stains=0, cracks=0, patches=0, tyre_marks=0)
        marked = textures.concrete_apron((4.0, 4.0), 40.0, seed=2, wear=0.0, stains=0, cracks=0, patches=0, tyre_marks=0,
                                         features=textures.Features(oil=((1.0, 1.0, 0.4),), bays=((0.5, 2.0, 1.5, 1.5, 2),)))
        oiled = marked.base[40:41 * 1, 40:41].mean() < plain.base[40:41, 40:41].mean() * 0.8
        assert oiled, 'oil darkens the patch at its place'
        assert marked.base[110:140, 20:24].mean() > plain.base[110:140, 20:24].mean() * 1.1, 'a bay line is painted'
        assert np.allclose(marked.base[10:60, 100:150], plain.base[10:60, 100:150], atol=0.05), 'elsewhere is as it was'

    def test_a_patch_of_the_forecourt_is_given_the_features_that_fall_in_it(self):
        from OpenGLContext.bin.showcase import ground

        pumps = ground.Ground._features((-16.0, -8.0, -8.1, -0.2))
        assert pumps is not None and len(pumps.oil) >= 3
        far = ground.Ground._features((-44.0, -36.0, -28.0, -20.1))
        assert far is None
        bays = ground.Ground._features((-28.0, -20.0, -12.2, -4.3))
        assert bays is not None and bays.bays and bays.bays[0][0] == pytest.approx(5.0)

    def test_kerb_paint_is_yellow_on_the_kerbs_face_only(self):
        maps = textures.kerb_painted(128)
        face, top = maps.base[20:30].mean(axis=(0, 1)), maps.base[70:100].mean(axis=(0, 1))
        assert face[0] > face[2] * 3 and top[0] < top[2] * 1.4

    def test_the_price_board_is_a_picture_of_the_size_asked(self):
        image = textures.price_board((('UNL', '1.89'), ('DSL', '1.95')), (128, 128), name='X')
        assert image.size == (128, 128)

    def test_a_tyre_map_carries_lettering_on_the_sidewalls_and_none_on_the_tread(self):
        maps = textures.tyre_rubber((256, 64))
        assert maps.base[:, :].max() > 0.3
        assert maps.base[28:36].max() < 0.1, 'the tread band between the sidewalls is plain rubber'


def test_one_frame_is_drawn_lit_by_its_neon_on_a_vulkan_device():
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 GL
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    local = Showcase(detail=0.25, towers=6)
    local.children[1] = Showcase.viewpoint('walk', 5.0)    # under the canopy, where the neon fills the view
    fields = showcase_main.definition_fields(showcase_main.arguments([]))
    fields.pop('api'), fields.pop('windowsystem', None)
    fields['temporalAA'] = 'off'
    fields['qualityLadder'] = False    # the picture is the same however fast the machine draws it
    with scene_context(local.children, size=(192, 108), api='vulkan', software=True, **fields) as context:
        image = settled_image(context, limit=300)
        assert not context.windowsystem.device.messages
    picture = np.asarray(image, 'f8')
    assert np.isfinite(picture).all()
    assert picture.max() > 150, 'something glows'
    assert picture.mean() > 12, 'the frame is not black'
    red = (picture[..., 0] > 140) & (picture[..., 0] > 1.5 * picture[..., 1]) & (picture[..., 0] > 1.5 * picture[..., 2])
    assert red.sum() > 20, 'the red neon of the canopy shows'


def test_a_camera_path_that_plays_keeps_an_offscreen_loop_running_its_idle_phases_every_frame(monkeypatch):
    """The offscreen loop runs a frame's idle phases (the camera path, the people) while the context wants more frames; a window runs them every frame."""
    from types import SimpleNamespace

    from OpenGLContext.bin.showcase import main as showcase
    from OpenGLContext.context import Context

    found = []
    monkeypatch.setattr(Context, 'ContextMainLoop', classmethod(lambda cls, **named: found.append(cls)))
    showcase.main(['--size', '64x64', '--path', 'hero'])
    (context,) = found

    def idle(playing, converge=0):
        return SimpleNamespace(playing=playing, framesToConverge=lambda: converge, shapesPreparing=lambda: 0, _autoExitFrames=None)

    assert context.wantsMoreFrames(idle('hero')) is True
    assert context.wantsMoreFrames(idle(None)) is False
    assert context.wantsMoreFrames(idle(None, converge=2)) is True
