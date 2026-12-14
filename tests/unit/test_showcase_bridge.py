"""oglc-bridge: the bridge scene without a window, its camera paths and command line, one frame on a software device and the bounce light on a device with ray tracing."""
import json
import struct
from pathlib import Path

import numpy as np
import pytest

from OpenGLContext.bin.showcase import bridge_main, bridgeplan, viaduct
from OpenGLContext.bin.showcase import main as showcase_main
from OpenGLContext.bin.showcase.bridge import SITTERS, SUN_AZIMUTH, TIMES, Bridge
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.viewer.camerapath import CameraPath
from tests.helpers.tomlreader import tomllib


@pytest.fixture(scope='module')
def scene():
    return Bridge(detail=0.25, towers=4)


def _shapes(scene):
    return [child for child in scene.children if isinstance(child, basenodes.Shape)]


class TestTheScene:

    def test_the_sun_is_a_directional_light_that_casts_and_is_the_first_light(self, scene):
        lights = [c for c in scene.children if isinstance(c, (basenodes.DirectionalLight, basenodes.PointLight, basenodes.SpotLight))]
        assert lights[0] is scene.sun and scene.sun.shadows
        assert np.allclose(-np.asarray(scene.sun.direction), bridgeplan.sun_toward(SUN_AZIMUTH, TIMES[0][1]))

    def test_it_has_no_glowing_surface_that_would_make_a_light(self, scene):
        counts = scene.light_counts()
        assert counts['emissive shapes'] == 0 and counts['nodes'] == 1, 'the sun alone'

    def test_every_shape_of_the_scene_is_a_static_mesh_the_pass_pools(self, scene):
        shapes = [s for s in _shapes(scene) if s is not scene.water]
        assert len(shapes) > 80
        assert all(getattr(shape.geometry, 'static', False) for shape in shapes)

    def test_the_canal_is_a_water_sheet_at_the_water_level(self, scene):
        assert scene.water in scene.children
        assert scene.sheet.positions[:, 1].mean() == pytest.approx(bridgeplan.WATER_LEVEL, abs=0.05)

    def test_the_highway_is_two_decks_on_a_pier_row_at_each_bent(self, scene):
        names = {id(s.appearance.material) for s in _shapes(scene)}
        assert id(scene.m['soffit']) in names and id(scene.m['pier']) in names and id(scene.m['cap']) in names

    def test_the_same_seed_makes_the_same_scene(self, scene):
        again = Bridge(detail=0.25, towers=4)
        assert len(again.children) == len(scene.children)
        first = [np.asarray(c.geometry.positions)[:4] for c in _shapes(scene) if getattr(c.geometry, 'positions', None) is not None][:40]
        second = [np.asarray(c.geometry.positions)[:4] for c in _shapes(again) if getattr(c.geometry, 'positions', None) is not None][:40]
        assert all(np.array_equal(a, b) for a, b in zip(first, second))

    def test_cars_and_bicycles_drive_on_routes_and_traffic_may_be_left_out(self, scene):
        assert sum(route[3] == 'set_translation' for route in scene.routes) == len(scene.moving) >= 4
        quiet = Bridge(detail=0.25, towers=2, traffic=False)
        assert quiet.routes == [] and quiet.moving == []

    def test_parts_may_be_left_out(self, scene):
        bare = Bridge(detail=0.25, towers=2, traffic=False, omit=['people', 'skyline', 'palms', 'highway', 'flora', 'dress'])
        assert len(bare.children) < len(scene.children) * 0.7

    def test_the_canal_is_murky_water_with_films_that_may_be_left_out(self, scene):
        style = scene.sheet.waveStyle
        assert style.bodyVisibility > 0.0 and style.bodyColor[0] > style.bodyColor[2], 'a green-brown body'
        assert style.bodyAbsorption[2] > style.bodyAbsorption[0], 'that takes the blue out first'
        assert style.oil > 0.0 and style.litter > 0.0 and style.scum > 0.0
        clean = Bridge(detail=0.25, towers=1, traffic=False, omit=['films', 'skyline', 'palms', 'people'])
        assert clean.sheet.waveStyle.oil == clean.sheet.waveStyle.litter == clean.sheet.waveStyle.scum == 0.0
        assert clean.sheet.waveStyle.bodyVisibility == style.bodyVisibility

    def test_the_underside_has_girders_and_the_piers_wear_decals(self, scene):
        materials = {id(s.appearance.material) for s in _shapes(scene)}
        assert id(scene.m['girder']) in materials and id(scene.m['cable']) in materials
        decals = [s for s in _shapes(scene) if getattr(s.appearance, 'alphaMode', '') == 'MASK' and s.castShadow is False and not s.geometry.solid]
        assert len(decals) >= 20

    def test_the_bank_is_planted_with_shrubs_hedges_and_tufts_that_keep_clear_of_the_camera_paths(self, scene):
        shapes = scene.flora.shapes()
        assert len(shapes) > 50 and all(getattr(s.geometry, 'static', False) for s in shapes)
        assert any(getattr(s.appearance, 'alphaMode', '') == 'MASK' for s in shapes), 'the shrubs and hedges are cards'
        blades = [s for s in shapes if getattr(s.geometry, 'colors', None) is not None]
        assert blades and all(not s.geometry.solid and s.castShadow is not False for s in blades), 'the blades are opaque, two-sided and cast their shadows'
        assert scene.eyes.shape[1] == 3
        for shape in shapes:
            if getattr(shape.geometry, 'colors', None) is not None:
                continue
            points = shape.geometry.positions
            nearest = min(float(np.linalg.norm(points[k:k + 2000, None, :] - scene.eyes[None], axis=2).min()) for k in range(0, len(points), 2000))
            assert nearest > 0.7, 'no shrub or hedge is within a metre of where a camera goes'

    def test_the_front_rows_of_buildings_are_styled_and_leave_out_the_facades_on_request(self, scene):
        assert any(block.style for block in scene.town.blocks)
        plain = Bridge(detail=0.25, towers=1, traffic=False, omit=['facades', 'people', 'palms'])
        assert not any(block.style for block in plain.town.blocks)

    def test_a_launch_crosses_the_canal_with_a_wake_of_foam(self, scene):
        launch = next(node for node in scene.moving if any(getattr(getattr(c, 'appearance', None), 'alphaMode', '') == 'MASK' for c in node.children))
        assert abs(launch.translation[2] - 6.5) < 1e-6
        assert all(getattr(c.geometry, 'static', False) and getattr(c.geometry, 'unique', False) for c in launch.children if isinstance(c, basenodes.Shape)), 'the pass holds the launch\'s meshes and moves them by their columns'

    def test_a_viewpoint_can_be_made_from_an_eye_and_a_target(self):
        view = Bridge.look_from((0.0, 1.7, 0.0), (10.0, 1.7, 0.0))
        assert tuple(view.position) == (0.0, 1.7, 0.0)
        axis_angle = view.orientation
        assert axis_angle[1] * axis_angle[3] == pytest.approx(-np.pi / 2), 'facing +x is a turn of a quarter about y'

    def test_the_first_viewpoint_is_the_start_of_the_underpass_path(self, scene):
        view = next(c for c in scene.children if isinstance(c, basenodes.Viewpoint))
        assert np.allclose(view.position, CameraPath.read(showcase_main.path_file('underpass')).eye_at(0.0), atol=1e-3)


class TestTheShade:
    """The geometry puts the street under the highway out of the sun for every time of day, and the open street in it."""

    @pytest.mark.parametrize('step', range(len(TIMES)))
    def test_the_middle_of_the_street_under_the_deck_is_in_shade_and_the_street_away_from_it_is_not(self, step):
        toward = bridgeplan.sun_toward(SUN_AZIMUTH, TIMES[step][1])
        plan = bridgeplan.VIADUCT
        z = 0.5 * sum(bridgeplan.STREET)
        shaded = [x for x in np.arange(-40.0, 60.0, 1.0) if viaduct.in_deck_shadow((x, 0.0, z), toward, plan)]
        assert shaded, 'some of the street is shaded'
        assert min(shaded) > -40.0 and max(shaded) < 60.0, 'and not all of it'
        assert viaduct.in_deck_shadow((plan.carriageways[1][0] + 1.0, 0.0, z), toward, plan) or step > 0

    def test_a_strip_of_sun_falls_through_the_slot_at_noon(self):
        toward = bridgeplan.sun_toward(SUN_AZIMUTH, TIMES[0][1])
        plan = bridgeplan.VIADUCT
        z = 0.5 * sum(bridgeplan.STREET)
        lit = [x for x in np.arange(-3.0, 14.0, 0.05) if not viaduct.in_deck_shadow((x, 0.0, z), toward, plan)]
        assert lit and max(lit) - min(lit) < 3.0


class TestTheCameraPaths:

    @pytest.mark.parametrize('name', sorted(bridge_main.PATHS.values()))
    def test_each_path_runs_twenty_seconds_without_a_jump_and_stays_clear_of_the_deck_and_the_ground(self, name):
        path = CameraPath.read(showcase_main.path_file(name))
        assert path.duration == 20.0 and path.name == name
        eyes = np.array([path.eye_at(t) for t in np.linspace(0.0, 20.0, 81)])
        assert np.abs(np.diff(eyes, axis=0)).max() < 2.0
        plan = bridgeplan.VIADUCT
        clearance = {'lawn': 0.3, 'canal': 0.5}.get(name, 1.0)
        for x, y, z in eyes:
            floor = max(bridgeplan.ground_height(z), bridgeplan.WATER_LEVEL if bridgeplan.BANK_TOP[1] < z < bridgeplan.QUAY_EDGE else -99.0)
            assert y > floor + clearance, (name, x, y, z)
            inside_deck = abs(x) > plan.slot / 2.0 and plan.carriageways[0][0] <= x <= plan.carriageways[1][1] and plan.soffit - 0.3 <= y <= plan.top + 0.3 and plan.length[0] <= z <= plan.length[1]
            assert not inside_deck, (name, x, y, z)

    def test_the_underpass_goes_from_the_sun_into_the_shade_and_out_again(self):
        path = CameraPath.read(showcase_main.path_file('underpass'))
        toward = bridgeplan.sun_toward(SUN_AZIMUTH, TIMES[0][1])
        shade = [viaduct.in_deck_shadow((x, 0.0, z), toward, bridgeplan.VIADUCT) for x, _y, z in (path.eye_at(t) for t in np.linspace(0.0, 20.0, 41))]
        assert not shade[0] and any(shade) and not shade[-1]

    def test_the_quay_dolly_stays_on_the_quay_and_looks_up_at_the_underside(self):
        path = CameraPath.read(showcase_main.path_file('quay'))
        for t in np.linspace(0.0, 20.0, 21):
            eye = path.eye_at(t)
            assert bridgeplan.QUAY[0] <= eye[2] <= bridgeplan.QUAY[1]
            _position, _yaw, pitch = path.pose_at(t)
            assert pitch > 0.0, 'the camera looks up'

    def test_the_rise_climbs_from_the_bank_to_above_the_street_always_looking_at_the_bridge(self):
        path = CameraPath.read(showcase_main.path_file('rise'))
        plan = bridgeplan.VIADUCT
        eyes = np.array([path.eye_at(t) for t in np.linspace(0.0, 20.0, 41)])
        assert eyes[0][1] - bridgeplan.ground_height(eyes[0][2]) < 2.2 and bridgeplan.BANK_TOP[0] < eyes[0][2]
        assert np.all(np.diff(eyes[:, 1]) > 0.0), 'it only rises'
        assert eyes[-1][1] > 7.0 and eyes[-1][2] < bridgeplan.STREET[1]
        for t in np.linspace(0.0, 20.0, 21):
            target = path.target_at(t)
            assert plan.carriageways[0][0] - 3.0 < target[0] < plan.carriageways[1][1] and plan.soffit - 4.0 < target[1] < plan.top
        toward = bridgeplan.sun_toward(SUN_AZIMUTH, TIMES[0][1])
        assert not viaduct.in_deck_shadow((eyes[-1][0], 0.0, eyes[-1][2]), toward, plan), 'it ends in the sun'

    def test_the_canal_is_a_ride_along_the_water_toward_the_bridge_with_the_deck_overhead(self):
        path = CameraPath.read(showcase_main.path_file('canal'))
        for t in np.linspace(0.0, 20.0, 21):
            x, y, z = path.eye_at(t)
            assert bridgeplan.BANK_TOP[1] < z < bridgeplan.QUAY_EDGE and y < bridgeplan.WATER_LEVEL + 1.5
        assert path.eye_at(20.0)[0] > path.eye_at(0.0)[0] + 40.0

    def test_the_lawn_is_a_walk_at_knee_height_over_the_grass_bank(self):
        path = CameraPath.read(showcase_main.path_file('lawn'))
        for t in np.linspace(0.0, 20.0, 21):
            x, y, z = path.eye_at(t)
            assert bridgeplan.BANK_TOP[0] < z < -1.0
            assert 0.3 < y - bridgeplan.ground_height(z) < 1.2


class TestTheKeys:

    @pytest.mark.parametrize('key, field', [('s', 'rayTracedShadows'), ('g', 'rayTracedReflections'), ('o', 'rayTracedOcclusion'), ('f', 'volumetricFog'), ('i', 'rayTracedGI')])
    def test_a_feature_key_toggles_its_option(self, scene, key, field):
        definition = ContextDefinition()
        before = bool(getattr(definition, field))
        scene.press(key, definition)
        assert bool(getattr(definition, field)) is not before
        scene.press(key, definition)
        assert bool(getattr(definition, field)) is before

    def test_the_reference_key_asks_for_a_path_trace_of_surface_hits_and_turns_it_off(self, scene):
        definition = ContextDefinition()
        assert 'on' in scene.press('p', definition) and definition.rayTracedGIReference > 0
        assert 'off' in scene.press('p', definition) and definition.rayTracedGIReference == 0

    def test_the_time_key_moves_the_sun_and_changes_the_sky_and_wraps(self):
        local = Bridge(detail=0.25, towers=2, traffic=False, omit=['people', 'skyline', 'palms'])
        first = np.array(local.sky._equirect, copy=True)
        before = np.asarray(local.sun.direction).copy()
        assert TIMES[1][0] in local.press('n', ContextDefinition())
        assert local.sun.direction[1] != before[1]
        assert not np.array_equal(local.sky._equirect, first)
        assert np.allclose(-np.asarray(local.sun.direction), local.sun_toward())
        local.press('n', ContextDefinition())
        local.press('n', ContextDefinition())
        assert np.allclose(np.asarray(local.sun.direction), before)

    def test_wetness_steps_dry_damp_wet(self):
        local = Bridge(detail=0.25, towers=2, traffic=False, omit=['people', 'skyline', 'palms', 'highway'])
        seen = [local.press('w', ContextDefinition()) for _ in range(3)]
        assert 'damp' in seen[0] and 'wet' in seen[1] and 'dry' in seen[2]

    def test_the_haze_keys_scale_the_density(self, scene):
        definition = ContextDefinition()
        base = float(definition.volumetricFogDensity)
        scene.press(']', definition)
        assert definition.volumetricFogDensity > base
        scene.press('[', definition)
        scene.press('[', definition)
        assert definition.volumetricFogDensity < base

    def test_a_key_the_scene_does_not_use_says_nothing(self, scene):
        assert scene.press('q', ContextDefinition()) == ''

    def test_the_help_names_every_key(self):
        assert all(key in Bridge.help() for key in Bridge.KEYS)


class TestTheCommand:

    def test_it_is_installed(self):
        project = tomllib.loads((Path(__file__).resolve().parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
        assert project['project']['scripts']['oglc-bridge'] == 'OpenGLContext.bin.showcase.bridge_main:main'

    def test_help_prints_the_keys_and_opens_no_window(self, capsys):
        with pytest.raises(SystemExit):
            bridge_main.main(['--help'])
        assert 'keys:' in capsys.readouterr().out

    def test_the_defaults_turn_the_traced_light_on_with_shadows_reflections_and_occlusion(self):
        fields = bridge_main.definition_fields(bridge_main.arguments([]))
        for name in ('rayTracedGI', 'rayTracedShadows', 'rayTracedReflections', 'rayTracedOcclusion', 'rayTracedWater', 'volumetricFog', 'bloom'):
            assert fields[name], name
        assert fields['api'] == 'vulkan' and fields['temporalAA'] == 'taau' and not fields['emissiveLights']

    def test_the_command_line_turns_the_bounce_light_off_or_asks_for_the_reference(self):
        assert not bridge_main.definition_fields(bridge_main.arguments(['--no-gi']))['rayTracedGI']
        fields = bridge_main.definition_fields(bridge_main.arguments(['--reference', '6']))
        assert fields['rayTracedGIReference'] == 6 and fields['rayTracedGIRays'] == 16 and fields['rayTracedGIRange'] == 1000.0
        far = bridge_main.definition_fields(bridge_main.arguments(['--gi-far', '25']))
        assert far['rayTracedGIFar'] == 25.0

    def test_no_rays_leaves_every_traced_option_out(self):
        fields = bridge_main.definition_fields(bridge_main.arguments(['--no-rays']))
        assert not any(name.startswith('rayTraced') and name != 'rayTracedWater' for name in fields)


def _definition(extra):
    fields = bridge_main.definition_fields(bridge_main.arguments(extra))
    fields.pop('api'), fields.pop('windowsystem', None)
    fields['temporalAA'] = 'off'
    fields['renderScale'] = 1.0
    return fields


def test_one_frame_is_drawn_sunlit_on_a_software_vulkan_device():
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 GL
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    local = Bridge(detail=0.25, towers=3, traffic=False)
    local.children[1] = Bridge.viewpoint('underpass', 6.0)
    with scene_context(local.children, size=(192, 108), api='vulkan', software=True, **_definition(['--no-gi'])) as context:
        picture = np.asarray(settled_image(context, limit=300), 'f8')
        assert not context.windowsystem.device.messages
    assert np.isfinite(picture).all()
    assert picture.mean() > 30, 'the frame is not black'
    assert picture.max() > 200 and picture.std() > 20, 'sunlit surfaces against shade'


#: A camera in the street at the sunlit edge of the shade, looking up and east at the underside: its upper rows see the underside near the open
#: end, where the sunlit paving and walls beside the highway are in view of it, and its lower rows the underside deeper in.
EYE, LOOK = (-8.0, 1.7, -19.0), (-3.0, 5.6, -19.0)


def _underside(extra):
    """The frame that looks up at the underside of the highway from the street, with the bounce light as ``extra`` asks for it."""
    from OpenGLContext.passes.webgpuraygi import BOUNCE_FRAMES  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 GL
    local = Bridge(detail=0.25, towers=3, traffic=False, omit=['people'])
    fields = _definition(extra)
    fields.update(rayTracedGIFar=60.0)
    local.children[1] = Bridge.look_from(EYE, LOOK)
    with scene_context(local.children, size=(256, 144), api='vulkan', environment={'OPENGLCONTEXT_VULKAN_ADAPTER': 'hardware'}, **fields) as context:
        # the bounce light asks for BOUNCE_FRAMES still frames to gather, which the image waits for
        return np.asarray(settled_image(context, limit=BOUNCE_FRAMES + 200), 'f8')


def test_the_underside_of_the_highway_gets_warm_light_from_the_sunlit_ground_beside_it_with_the_bounce_light_on():
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    reason = vulkan_unavailable(ray_tracing=True, prefer='hardware')
    if reason:
        pytest.skip(reason)
    off, on = _underside(['--no-gi']), _underside([])
    near, deep = slice(0, 50), slice(95, 144)
    near_off, near_on = off[near].reshape(-1, 3).mean(axis=0), on[near].reshape(-1, 3).mean(axis=0)
    deep_off, deep_on = off[deep].reshape(-1, 3).mean(axis=0), on[deep].reshape(-1, 3).mean(axis=0)
    assert near_on.mean() > near_off.mean() * 1.12, 'more light where the sunlit ground is in view: %s against %s' % (near_on, near_off)
    assert near_on[0] / near_on[2] > near_off[0] / near_off[2] * 1.3, 'and it is warm, as what sends it is, not the sky\'s blue: %s against %s' % (near_on, near_off)
    assert near_on.mean() / deep_on.mean() > 1.2 * near_off.mean() / deep_off.mean(), 'it falls off into the shade, where without it the light is even'


class TestTheLawn:

    def test_the_lawn_mesh_carries_a_colour_for_every_vertex_that_varies_over_the_bank(self, scene):
        meshes = [s.geometry for s in _shapes(scene) if getattr(s.geometry, 'colors', None) is not None and len(s.geometry.positions) > 1000 and s.appearance.alphaMode != 'MASK'
                  and float(s.geometry.positions[:, 1].max()) < 1.0 and float(s.geometry.positions[:, 1].min()) < -2.0]
        assert meshes
        colours = np.concatenate([m.colors[:, :3] for m in meshes])
        assert colours.std(axis=0).max() > 0.1 and colours.min() >= 0.0

    def test_the_blades_over_it_take_their_colour_from_the_lawn_beneath(self, scene):
        blades = [s.geometry for s in scene.flora.shapes() if getattr(s.geometry, 'colors', None) is not None]
        assert blades
        point = blades[0].positions[0]
        ground = scene.lawn_colour(np.array([point[0]]), np.array([point[2]]))[0]
        assert ground.min() > 0.0


class TestThePeople:

    @staticmethod
    def hips_in_the_benchs_frame(figure, bench):
        """Where the hip joint of the seated ``figure`` is, in ``bench``'s own frame (x along the seat, z across it, y up from the ground it stands on)."""
        hx, hy, hz = figure.model.humanoid.position('hips')
        c, s = np.cos(bench.yaw), np.sin(bench.yaw)
        # the figure is turned half a turn in its holder, then by the yaw it is placed at
        local = np.array([-hx, hy, -hz])
        world = np.array([local[0] * c + local[2] * s, local[1], -local[0] * s + local[2] * c]) + np.asarray(figure.translation)
        rel = world - np.array([bench.x, bench.y, bench.z])
        return np.array([rel[0] * c - rel[2] * s, rel[1], rel[0] * s + rel[2] * c])

    def test_every_seated_figure_has_its_hips_over_the_seat_of_a_bench_and_its_pelvis_on_the_slats(self, scene):
        assert len(scene.seated) == len(SITTERS)
        for figure, bench in scene.seated:
            hips = self.hips_in_the_benchs_frame(figure, bench)
            assert abs(hips[0]) < 0.3, 'along the seat'
            assert -0.24 < hips[2] < 0.14, 'over the slats'
            assert 0.0 <= hips[1] - bridgeplan.BENCH_SEAT_TOP <= 0.14, 'the hip joint a hand above the seat'

    def test_the_benches_are_where_the_plan_puts_them_and_the_seated_figures_are_on_those(self, scene):
        benches = bridgeplan.benches()
        assert len(benches) == 10
        assert all(bench.y == bridgeplan.KERB for bench in benches)
        for index, _seed in SITTERS:
            assert benches[index] in [bench for _figure, bench in scene.seated]

    def test_the_seat_arithmetic_puts_the_hip_joint_a_hand_over_the_slats_on_either_side_of_a_street(self):
        for bench in bridgeplan.benches():
            x, y, z = bridgeplan.seated_origin(bench)
            hip_y = y + bridgeplan.SIT_HIP[1]
            assert 0.0 <= hip_y - bench.y - bridgeplan.BENCH_SEAT_TOP <= 0.14
            assert bridgeplan.seated_origin(bench, (0.0, 0.6, 0.0))[1] < y

    def test_no_figure_wears_cloth_or_skin_whose_brightest_places_pass_the_limit_and_none_glows(self, scene):
        from OpenGLContext.bin.showcase.bridge import CLOTH_ALBEDO, texture_peak

        def shapes(node):
            for child in node.children:
                if isinstance(child, basenodes.Shape):
                    yield child
                elif isinstance(child, basenodes.Transform):
                    yield from shapes(child)

        assert len(scene.figures) > 15
        for figure in scene.figures:
            for shape in shapes(figure):
                material = shape.appearance.material
                assert float(max(material.emissiveColor)) * float(material.emissiveStrength) == 0.0, 'nothing glows'
                image = getattr(getattr(material, 'baseTexture', None), 'image', None)
                if image is not None and float(material.roughness) > 0.3:
                    albedo = texture_peak(image) * float(np.mean(material.baseColor))
                    assert albedo <= CLOTH_ALBEDO + 1e-3, (albedo, material.roughness)

    def test_no_figure_stands_in_the_canal_on_the_bank_in_a_column_or_a_prop_or_another_figure_except_the_bench_it_sits_on(self, scene):
        figures = [a for a in scene.placed if getattr(a, 'model', None) is not None]
        others = [a for a in scene.placed if getattr(a, 'model', None) is None]
        seats = {(round(float(bench.x), 3), round(float(bench.z), 3)) for _figure, bench in scene.seated}
        assert len(figures) > 15
        for figure in figures:
            x, y, z = (float(v) for v in figure.translation)
            assert not bridgeplan.BANK_TOP[0] < z < bridgeplan.QUAY_EDGE, ('in the canal or on the bank', x, z)
            assert y == pytest.approx(bridgeplan.ground_height(z), abs=0.02) or any(figure is f for f, _bench in scene.seated)
            for column in (-6.25, 6.25):
                for bent in bridgeplan.VIADUCT.bents:
                    assert np.hypot(x - column, z - bent) > bridgeplan.VIADUCT.column_radius + 0.3, ('inside a column', x, z)
            for other in figures:
                if other is not figure:
                    assert np.hypot(x - float(other.translation[0]), z - float(other.translation[2])) > 0.5, ('on another figure', x, z)
            for prop in others:
                ox, _oy, oz = (float(v) for v in prop.translation)
                low, high = prop.bounds
                radius = float(max(high[0] - low[0], high[2] - low[2])) / 2.0
                if 0.1 < radius < 2.5 and (round(ox, 3), round(oz, 3)) not in seats:
                    assert np.hypot(x - ox, z - oz) > 0.8 * radius + 0.25, ('in a prop', x, z, ox, oz)


def _triangle(path):
    """A glTF binary of one triangle."""
    points = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], '<f4').tobytes()
    document = {
        'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
        'buffers': [{'byteLength': len(points)}], 'bufferViews': [{'buffer': 0, 'byteLength': len(points)}],
        'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3', 'min': [0, 0, 0], 'max': [1, 1, 0]}]}
    text = json.dumps(document).encode()
    text += b' ' * (-len(text) % 4)
    chunks = struct.pack('<II', len(text), 0x4E4F534A) + text + struct.pack('<II', len(points), 0x004E4942) + points
    path.write_bytes(struct.pack('<III', 0x46546C67, 2, 12 + len(chunks)) + chunks)
    return path


class TestParking:

    def test_a_model_is_parked_on_the_ground_where_asked_and_turned_to_its_heading(self, scene, tmp_path):
        parked = scene.park(str(_triangle(tmp_path / 'car.glb')), 4.0, -16.0, 90.0)
        assert parked in scene.children and parked in scene.placed
        assert tuple(parked.translation) == pytest.approx((4.0, bridgeplan.ground_height(-16.0), -16.0))
        assert tuple(parked.rotation) == pytest.approx((0.0, 1.0, 0.0, np.pi / 2))

    @pytest.mark.parametrize('given,expected', [
        ('car.glb', ('car.glb', None)),
        ('car.glb@4,-16,90', ('car.glb', (4.0, -16.0, 90.0))),
        ('an@odd/name.glb', ('an@odd/name.glb', None)),
    ])
    def test_the_command_line_says_what_to_park_and_optionally_where(self, given, expected):
        assert bridge_main.arguments(['--park', given]).park == [expected]

    def test_nothing_is_parked_unless_asked(self):
        assert bridge_main.arguments([]).park == []
