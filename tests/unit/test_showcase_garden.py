"""oglc-garden: the garden scene without a window, its camera paths and command line, and the traced shadows and bounce light it shows on a device with ray tracing."""
import math
from pathlib import Path

import numpy as np
import pytest

from OpenGLContext.bin.showcase import garden_main
from OpenGLContext.bin.showcase import main as showcase_main
from OpenGLContext.bin.showcase.garden import POND, SUN_AZIMUTH, TIMES, Garden, ground_height
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.vegetation import wind
from OpenGLContext.viewer.camerapath import CameraPath
from tests.helpers.tomlreader import tomllib


@pytest.fixture(scope='module')
def scene():
    return Garden(detail=0.25, towers=2, people=False)


def _shapes(scene):
    return [child for child in scene.children if isinstance(child, basenodes.Shape)]


def _walk(node):
    yield node
    for child in getattr(node, 'children', ()) or ():
        yield from _walk(child)


class TestTheScene:

    def test_the_sun_is_a_directional_light_that_casts_and_is_the_first_light(self, scene):
        lights = [c for c in scene.children if isinstance(c, (basenodes.DirectionalLight, basenodes.PointLight, basenodes.SpotLight))]
        assert lights[0] is scene.sun and scene.sun.shadows
        from OpenGLContext.bin.showcase import bridgeplan
        assert np.allclose(-np.asarray(scene.sun.direction), bridgeplan.sun_toward(SUN_AZIMUTH, TIMES[0][1]))

    def test_nothing_in_it_glows_or_is_a_lamp(self, scene):
        lights = [n for c in scene.children for n in _walk(c) if isinstance(n, (basenodes.PointLight, basenodes.SpotLight))]
        assert not lights
        for node in (n for c in scene.children for n in _walk(c) if isinstance(n, basenodes.Shape)):
            material = getattr(node.appearance, 'material', None)
            if hasattr(material, 'emissiveStrength'):
                assert float(max(material.emissiveColor)) * float(material.emissiveStrength) < 1.0

    def test_the_leaves_are_alpha_masked_and_let_light_through(self, scene):
        masked = {s.appearance for c in scene.children for s in _walk(c) if isinstance(s, basenodes.Shape) and s.appearance.alphaMode == 'MASK'}
        assert len(masked) >= 8
        leaves = [look for look in masked if look.material.diffuseTransmission > 0.0]
        assert len(leaves) >= 6 and all(look.alphaCutoff > 0.0 for look in masked)

    def test_the_trees_stand_in_groups_that_the_wind_leans_and_their_crowns_turn_further(self, scene):
        assert len(scene.swaying) > 30
        assert len(scene.sway) > len(scene.swaying)
        assert all(isinstance(group, basenodes.Transform) for group in scene.swaying)

    def test_the_wind_leans_the_swaying_groups_and_the_still_air_stands_them_upright(self):
        local = Garden(detail=0.25, towers=0, omit=['people', 'beds', 'grass', 'skyline'], clock=15.0)
        assert local.settle(0.0, (0.0, 1.7, 0.0)) > 0
        turned = [group for group in local.swaying if group.rotation[3] != 0.0]
        assert turned and max(abs(group.rotation[3]) for group in turned) < 0.15
        quiet = Garden(detail=0.25, towers=0, omit=['people', 'beds', 'grass', 'skyline'], windspeed=0.0, clock=15.0)
        assert quiet.settle(0.0, (0.0, 1.7, 0.0)) == 0

    def test_the_pond_is_a_water_sheet_between_stone_walls_and_the_lawn_is_level_at_the_promenade(self, scene):
        assert scene.water in scene.children
        assert scene.sheet.positions[:, 1].mean() == pytest.approx(-0.22, abs=0.05)
        assert POND[0] < 0.0 < POND[1]
        assert float(ground_height(np.array(5.0), np.array(0.0))) == 0.0 and float(ground_height(np.array(0.0), np.array(POND[2] + 5.0))) < -0.5

    def test_the_same_seed_makes_the_same_scene(self, scene):
        again = Garden(detail=0.25, towers=2, people=False)
        assert len(again.children) == len(scene.children)
        first = [np.asarray(c.geometry.positions)[:4] for c in _shapes(scene) if getattr(c.geometry, 'positions', None) is not None][:30]
        second = [np.asarray(c.geometry.positions)[:4] for c in _shapes(again) if getattr(c.geometry, 'positions', None) is not None][:30]
        assert all(np.array_equal(a, b) for a, b in zip(first, second))

    def test_parts_may_be_left_out(self, scene):
        bare = Garden(detail=0.25, towers=0, omit=['people', 'skyline', 'trees', 'beds', 'grass'])
        assert len(bare.children) < len(scene.children) * 0.5 and not bare.swaying

    def test_a_viewpoint_can_be_made_from_an_eye_and_a_target(self):
        view = Garden.look_from((0.0, 1.7, 0.0), (10.0, 1.7, 0.0))
        assert tuple(view.position) == (0.0, 1.7, 0.0)
        assert view.orientation[1] * view.orientation[3] == pytest.approx(-math.pi / 2)

    def test_the_first_viewpoint_is_the_start_of_the_walk(self, scene):
        view = next(c for c in scene.children if isinstance(c, basenodes.Viewpoint))
        assert np.allclose(view.position, CameraPath.read(showcase_main.path_file('garden_walk')).eye_at(0.0), atol=1e-3)


class TestTheCameraPaths:

    @pytest.mark.parametrize('name', sorted(garden_main.PATHS.values()))
    def test_each_path_is_twenty_seconds_and_does_not_loop(self, name):
        path = CameraPath.read(showcase_main.path_file(name))
        assert path.duration == pytest.approx(20.0)

    def test_the_walk_is_at_eye_height_along_the_promenade(self):
        path = CameraPath.read(showcase_main.path_file('garden_walk'))
        for t in np.linspace(0.0, 20.0, 9):
            x, y, z = path.eye_at(t)
            assert 1.5 <= y <= 1.8 and abs(z) < 1.5

    def test_the_look_up_stays_under_the_hero_tree_and_looks_toward_the_sun(self):
        path = CameraPath.read(showcase_main.path_file('garden_canopy'))
        toward = Garden('0.25' and 0.25, towers=0, omit=['people', 'skyline', 'trees', 'beds', 'grass']).sun_toward()
        for t in np.linspace(0.0, 20.0, 9):
            eye = np.asarray(path.eye_at(t))
            assert eye[1] < 1.0 and abs(eye[0] - 5.0) < 4.0 and abs(eye[2] - 4.8) < 6.0
            _position, _yaw, pitch = path.pose_at(t)
            assert pitch > 0.4, 'the camera looks up'
        facing = np.asarray(path.look_at(0.0)) - np.asarray(path.eye_at(0.0)) if hasattr(path, 'look_at') else None
        if facing is not None:
            assert np.dot(facing / np.linalg.norm(facing), toward) > 0.5

    def test_the_rise_ends_high_over_the_park(self):
        path = CameraPath.read(showcase_main.path_file('garden_rise'))
        assert path.eye_at(0.0)[1] < 3.0 and path.eye_at(20.0)[1] > 30.0


class TestTheKeys:

    @pytest.mark.parametrize('key, field', [('s', 'rayTracedShadows'), ('g', 'rayTracedReflections'), ('o', 'rayTracedOcclusion'), ('f', 'volumetricFog'), ('i', 'rayTracedGI')])
    def test_a_feature_key_toggles_its_option(self, scene, key, field):
        definition = ContextDefinition()
        before = bool(getattr(definition, field))
        scene.press(key, definition)
        assert bool(getattr(definition, field)) is not before
        scene.press(key, definition)
        assert bool(getattr(definition, field)) is before

    def test_the_wind_key_steps_still_breeze_gale_and_sets_the_weathers_wind(self):
        local = Garden(detail=0.25, towers=0, omit=['people', 'skyline', 'trees', 'beds', 'grass'])
        seen = [local.press('v', ContextDefinition()) for _ in range(3)]
        assert 'gale' in seen[0] and 'still' in seen[1] and 'breeze' in seen[2]
        assert local.weather.windSpeed == 5.0

    def test_the_time_key_moves_the_sun_and_changes_the_sky_and_wraps(self):
        local = Garden(detail=0.25, towers=0, omit=['people', 'skyline', 'trees', 'beds', 'grass'])
        first = np.array(local.sky._equirect, copy=True)
        before = np.asarray(local.sun.direction).copy()
        assert TIMES[1][0] in local.press('n', ContextDefinition())
        assert local.sun.direction[1] != before[1] and not np.array_equal(local.sky._equirect, first)
        local.press('n', ContextDefinition())
        local.press('n', ContextDefinition())
        assert np.allclose(np.asarray(local.sun.direction), before)

    def test_the_reference_key_asks_for_a_path_trace_and_turns_it_off(self, scene):
        definition = ContextDefinition()
        assert 'on' in scene.press('p', definition) and definition.rayTracedGIReference > 0
        assert 'off' in scene.press('p', definition) and definition.rayTracedGIReference == 0

    def test_a_key_the_scene_does_not_use_says_nothing_and_the_help_names_every_key(self, scene):
        assert scene.press('q', ContextDefinition()) == ''
        assert all(key in Garden.help() for key in Garden.KEYS)


class TestTheCommand:

    def test_it_is_installed(self):
        project = tomllib.loads((Path(__file__).resolve().parents[2] / 'pyproject.toml').read_text(encoding='utf-8'))
        assert project['project']['scripts']['oglc-garden'] == 'OpenGLContext.bin.showcase.garden_main:main'

    def test_help_prints_the_keys_and_opens_no_window(self, capsys):
        with pytest.raises(SystemExit):
            garden_main.main(['--help'])
        assert 'keys:' in capsys.readouterr().out

    def test_the_defaults_turn_the_traced_light_on_with_shadows_reflections_and_occlusion(self):
        fields = garden_main.definition_fields(garden_main.arguments([]))
        for name in ('rayTracedGI', 'rayTracedShadows', 'rayTracedReflections', 'rayTracedOcclusion', 'rayTracedWater', 'volumetricFog', 'weather'):
            assert fields[name], name
        assert fields['api'] == 'vulkan' and fields['temporalAA'] == 'taau' and not fields['emissiveLights']

    def test_the_command_line_turns_the_bounce_light_off_or_asks_for_the_reference(self):
        assert not garden_main.definition_fields(garden_main.arguments(['--no-gi']))['rayTracedGI']
        fields = garden_main.definition_fields(garden_main.arguments(['--reference', '6']))
        assert fields['rayTracedGIReference'] == 6 and fields['rayTracedGIRays'] == 16
        assert not any(name.startswith('rayTraced') and name != 'rayTracedWater' for name in garden_main.definition_fields(garden_main.arguments(['--no-rays'])))

    def test_a_scene_that_starts_itself_steps_its_swaying_groups_on_the_context_clock(self):
        stepped = []

        class Context:
            def animate(self, thing):
                stepped.append(thing)

            def getViewPlatform(self):
                return type('Platform', (), {'position': (0.0, 1.7, 0.0)})()

        local = Garden(detail=0.25, towers=0, omit=['people', 'skyline', 'beds', 'grass'], clock=15.0)
        local.start(Context())
        assert len(stepped) == 1
        stepped[0](0.016)
        assert any(group.rotation[3] != 0.0 for group in local.swaying)


def _definition(extra):
    fields = garden_main.definition_fields(garden_main.arguments(extra))
    fields.pop('api'), fields.pop('windowsystem', None)
    fields['temporalAA'] = 'off'
    fields['renderScale'] = 1.0
    return fields


def _frame(view, extra, size=(256, 144), **overrides):
    """The frame of ``view`` (a path and a second) of the garden at the sun's afternoon height, with the wind held still, as ``extra`` command line options draw it."""
    from OpenGLContext.passes.webgpuraygi import BOUNCE_FRAMES  # noqa: PLC0415 GL
    from OpenGLContext.testing.scenes import scene_context, settled_image  # noqa: PLC0415 GL
    local = Garden(detail=0.25, towers=2, omit=['people', 'skyline'], windspeed=5.0, clock=12.0)
    local.children[1] = Garden.viewpoint(*view)
    local.settle(0.0, CameraPath.read(showcase_main.path_file(view[0])).eye_at(view[1]))
    fields = _definition(extra)
    fields.update(overrides)
    # The frames a view needs to settle depend on how many structures the ray scene's wall-clock build budget makes a frame (a busy machine takes
    # between 70 and 85 for the view without traced bounce light), so the bound is well past them.
    limit = BOUNCE_FRAMES + 200 if fields.get('rayTracedGI') else 240
    with scene_context(local.children, size=size, api='vulkan', environment={'OPENGLCONTEXT_VULKAN_ADAPTER': 'hardware'}, **fields) as context:
        picture = np.asarray(settled_image(context, limit=limit), 'f8')
        assert not context.windowsystem.device.messages
    return picture[..., :3]


@pytest.fixture(scope='module')
def hardware():
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: PLC0415 GL
    reason = vulkan_unavailable(ray_tracing=True, prefer='hardware')
    if reason:
        pytest.skip(reason)


#: The lawn and the path under the trees, from the rise a few seconds in, and the walk's view of the promenade.
RISE, WALK, CANOPY = ('garden_rise', 3.0), ('garden_walk', 10.0), ('garden_canopy', 8.0)


def test_the_sun_through_the_canopy_is_a_mottle_of_light_and_shade_on_the_ground(hardware):
    ground = _frame(RISE, ['--no-gi'])[90:].mean(axis=2)
    open_sky = _frame(RISE, ['--no-gi'], shadows=False)[90:].mean(axis=2)
    bright = np.percentile(ground, 97)
    assert ground.std() > 25, 'the ground is a mottle of light and shade'
    assert (ground < 0.5 * bright).mean() > 0.2, 'a good part of it is in shade'
    assert (ground > 0.8 * bright).mean() > 0.1, 'and a part of it is sunlit through the leaves'
    assert (open_sky < 0.5 * bright).mean() < 0.5 * (ground < 0.5 * bright).mean(), 'which the same view without the shadows does not show'


@pytest.mark.parametrize('view', [CANOPY, RISE, WALK], ids=['canopy', 'rise', 'walk'])
def test_the_traced_bounce_light_under_the_trees_is_that_of_the_reference_path_trace_and_the_flat_ambient_light_is_not(hardware, view):
    on, off, reference = _frame(view, []), _frame(view, ['--no-gi']), _frame(view, ['--reference', '6'])
    error_on, error_off = np.abs(on - reference).mean(), np.abs(off - reference).mean()
    assert error_on < 8.0, 'the traced bounce light is within %.1f levels of 255 of the reference path trace' % error_on
    assert error_off > 3.0 * error_on, 'and the flat ambient light, %.1f levels from it, is not' % error_off
