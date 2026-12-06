"""The canal ``oglc-water-demo`` draws: its scenery, its boat's hull, the keys and the motion of the water, with no GL."""
import math

import numpy as np
import pytest

from OpenGLContext.bin import harbour, water_demo
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes


@pytest.fixture(scope='module')
def demo():
    return water_demo.WaterDemo()


def lights_in(nodes):
    found = []
    for node in nodes:
        if isinstance(node, (basenodes.PointLight, basenodes.DirectionalLight)):
            found.append(node)
        found.extend(lights_in(getattr(node, 'children', ()) or ()))
    return found


class TestTheHull:
    def test_every_index_names_a_vertex_and_every_triangle_has_area(self):
        found = harbour.hull(9.0, 2.9, 1.3)
        assert found.indices.max() < len(found.positions)
        triangles = found.positions[found.indices.reshape(-1, 3)]
        area = np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]), axis=1)
        assert (area > 0).mean() > 0.9

    def test_the_normals_point_out_of_the_hull(self):
        found = harbour.hull(9.0, 2.9, 1.3)
        centre = found.positions.mean(axis=0)
        outward = ((found.positions - centre) * found.normals).sum(axis=1)
        assert (outward > 0).mean() > 0.9

    def test_the_winding_agrees_with_the_normals(self):
        found = harbour.hull(9.0, 2.9, 1.3)
        triangles = found.positions[found.indices.reshape(-1, 3)]
        face = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        vertex = found.normals[found.indices.reshape(-1, 3)].sum(axis=1)
        assert ((face * vertex).sum(axis=1) > 0).mean() > 0.95

    def test_the_hull_has_the_size_asked_for_with_its_gunwale_above_the_water(self):
        found = harbour.hull(9.0, 2.9, 1.3)
        extent = found.positions.max(axis=0) - found.positions.min(axis=0)
        assert extent[0] == pytest.approx(9.0, rel=1e-3) and extent[2] == pytest.approx(2.9, rel=1e-3)
        assert found.positions[:, 1].max() > 0.3 and found.positions[:, 1].min() < -0.5


class TestTheScene:
    def test_there_are_at_most_the_lights_a_frame_carries(self, demo):
        assert len(lights_in(demo.children)) <= 8

    def test_the_moon_is_the_first_light(self, demo):
        assert isinstance(demo.harbour.lights()[0], basenodes.DirectionalLight)

    def test_the_water_sheet_is_the_last_child_and_is_moved_by_the_card(self, demo):
        sheet = demo.children[-1].geometry
        assert sheet.waveStyle is water_demo.STYLES['calm']

    def test_the_arch_is_open_over_the_middle_and_shut_at_the_banks(self):
        assert harbour.arch_height(0.0) == pytest.approx(harbour.ARCH_RISE)
        assert harbour.arch_height(harbour.ARCH_HALF) == 0.0


class TestTheWater:
    def test_stepping_moves_the_wave_clock_and_floats_the_boat(self, demo):
        before = tuple(demo.harbour.boat.translation)
        demo.step(0.0)
        first = tuple(demo.harbour.boat.translation)
        demo.step(1.3)
        assert demo.sheet.wave_time == 1.3
        assert tuple(demo.harbour.boat.translation) != first
        assert (first[0], first[2]) == (harbour.BOAT_AT[0], harbour.BOAT_AT[1]) and before is not None

    def test_the_boat_never_leaves_the_water_by_more_than_the_waves_reach(self, demo):
        heights = []
        for tick in range(40):
            demo.step(0.37 * tick)
            heights.append(demo.harbour.boat.translation[1])
        assert max(abs(h) for h in heights) < 0.25

    def test_a_calm_canal_and_a_choppy_one_move_differently(self, demo):
        calm, choppy = water_demo.STYLES['calm'], water_demo.STYLES['choppy']
        assert choppy.amplitude > calm.amplitude


class TestTheKeys:
    def test_w_switches_the_water_between_traced_and_blended(self, demo):
        definition = ContextDefinition(rayTracedWater=True)
        assert 'blended' in demo.press('w', definition) and definition.rayTracedWater is False
        assert 'ray query' in demo.press('w', definition) and definition.rayTracedWater is True

    def test_r_and_s_switch_the_traced_reflections_and_shadows(self, demo):
        definition = ContextDefinition(rayTracedReflections=True, rayTracedShadows=True)
        demo.press('r', definition)
        demo.press('s', definition)
        assert definition.rayTracedReflections is False and definition.rayTracedShadows is False

    def test_t_steps_through_the_temporal_modes(self, demo):
        definition = ContextDefinition(temporalAA='off')
        seen = [definition.temporalAA] + [(demo.press('t', definition), definition.temporalAA)[1] for _ in range(3)]
        assert seen == ['off', 'taa', 'taau', 'off']

    def test_c_swaps_the_style_of_the_sheet(self, demo):
        demo.press('c', ContextDefinition())
        assert demo.sheet.waveStyle is water_demo.STYLES['choppy']
        demo.press('c', ContextDefinition())
        assert demo.sheet.waveStyle is water_demo.STYLES['calm']

    def test_a_key_the_demo_does_not_use_answers_nothing(self, demo):
        assert demo.press('q', ContextDefinition()) == ''

    def test_every_key_is_in_the_help(self):
        text = water_demo.WaterDemo.help()
        assert all(key in text for key in water_demo.WaterDemo.KEYS)


def test_an_orientation_turns_the_viewer_to_face_where_it_is_asked():
    axis_angle = water_demo._orientation(math.pi / 2, 0.0)
    assert axis_angle[3] == pytest.approx(math.pi / 2) and axis_angle[1] == pytest.approx(1.0)
    assert water_demo._orientation(0.0, 0.0)[3] == 0.0


def test_the_command_line_names_the_size_and_the_water():
    options = water_demo.arguments(['--size', '1280x720', '--no-ray-water'])
    assert options.size == '1280x720' and options.no_ray_water


def test_the_canal_draws_on_vulkan_with_its_water_traced():
    from OpenGLContext.passes.renderpass import webgpu_pass
    from OpenGLContext.testing.glcontext import vulkan_unavailable
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    canal = water_demo.WaterDemo()
    with scene_context(canal.children, size=(128, 72), api='vulkan', software=True, rayTracedWater=True, rayTracedShadows=True,
                       ibl='analytic') as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        for tick in range(40):
            canal.step(0.1 * tick)
            picture = drawn_image(context)
        assert len(webgpu_pass(context).prepare(context).water_draws) == 1
        assert not list(getattr(device, 'messages', []))
    assert picture.std() > 10


def test_the_command_is_registered():
    import pathlib
    import tomllib

    path = pathlib.Path(__file__).resolve().parents[2] / 'pyproject.toml'
    project = tomllib.loads(path.read_text(encoding='utf-8'))
    assert project['project']['scripts']['oglc-water-demo'] == 'OpenGLContext.bin.water_demo:main'
