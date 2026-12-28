"""The examples of the guide's chapter on reflections and occlusion (``docs/guide/reflections.rst``) and the numbers the page quotes from them."""
import math

import numpy as np
import pytest

from tests.helpers.guide_examples import load

hiz = load('reflections_hiz_march')
lobe = load('reflections_lobe')
gtao = load('reflections_gtao')
floor = load('reflections_floor')


# -- the march through the pyramid -------------------------------------------------------------------------------------------------------

def test_a_level_of_the_traversal_holds_the_least_depth_of_each_block():
    depth = hiz.depth_field(64)
    levels = hiz.levels_of(depth)
    assert [each.shape[0] for each in levels] == [64, 32, 16, 8, 4, 2, 1]
    assert levels[3][2, 5] == depth[16:24, 40:48].min()
    assert levels[-1][0, 0] == depth.min()


def test_a_ray_over_flat_depth_hits_where_its_depth_reaches_the_surface():
    depth = np.full((128, 128), 0.5)
    found = hiz.march_pyramid(hiz.levels_of(depth), np.array([0.1, 0.5, 0.0]), np.array([0.9, 0.5, 1.0]))
    assert found.cell is not None
    assert abs(found.cell[0] - 64) <= 1 and found.cell[1] == 64


def test_a_ray_that_stays_in_front_of_every_surface_hits_nothing():
    depth = np.full((128, 128), 0.9)
    found = hiz.march_pyramid(hiz.levels_of(depth), np.array([0.1, 0.5, 0.0]), np.array([0.9, 0.5, 0.5]))
    assert found.cell is None


def test_the_pyramid_march_agrees_with_the_march_that_visits_every_cell():
    found = hiz.compare(rays=200, size=128)
    assert found['agree'] == 1.0
    assert 0.4 < found['hit'] < 0.7


def test_the_pyramid_march_takes_a_share_of_the_steps_that_falls_as_the_depth_grows():
    small = hiz.compare(rays=150, size=64)
    large = hiz.compare(rays=150, size=256)
    assert large['pyramid_steps'] < 0.4 * large['cell_steps']
    assert large['pyramid_steps'] / large['cell_steps'] < small['pyramid_steps'] / small['cell_steps']
    assert large['pyramid_steps'] < 2.0 * small['pyramid_steps']


def test_the_numbers_the_page_quotes_for_the_march_come_out():
    found = hiz.compare(rays=300, size=512)
    assert found['agree'] == 1.0
    assert round(found['pyramid_steps']) == 25
    assert round(found['cell_steps']) == 140


# -- the sampling of the lobe ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('degrees', [30.0, 75.0])
@pytest.mark.parametrize('roughness', [0.1, 0.3, 0.6])
def test_the_sampled_normals_follow_the_density_of_the_visible_normals(degrees, roughness):
    assert lobe.histogram_error(math.radians(degrees), roughness) < 0.004


def test_the_density_of_the_visible_normals_integrates_to_one():
    theta = (np.arange(1500) + 0.5) * (0.5 * math.pi / 1500)
    phi = (np.arange(720) + 0.5) * (2.0 * math.pi / 720)
    t, p = np.meshgrid(theta, phi, indexing='ij')
    for degrees in (0.0, 50.0, 85.0):
        weight = lobe.visible_density(t, p, math.radians(degrees), 0.36) * np.sin(t) * (0.5 * math.pi / 1500) * (2.0 * math.pi / 720)
        assert weight.sum() == pytest.approx(1.0, abs=2e-3)


def test_the_share_of_reflections_below_the_surface_is_the_densitys_share():
    for degrees, roughness in ((30.0, 0.6), (75.0, 0.6), (75.0, 0.3)):
        angle = math.radians(degrees)
        assert lobe.discarded_share(angle, roughness, 400_000) == pytest.approx(lobe.expected_discarded_share(angle, roughness), abs=2e-3)


def test_the_numbers_the_page_quotes_for_the_lobe_come_out():
    assert round(lobe.mirror_spread(math.radians(30.0), 0.1), 1) == 1.1
    assert round(lobe.mirror_spread(math.radians(30.0), 0.6), 1) == 37.1
    assert round(100.0 * lobe.discarded_share(math.radians(30.0), 0.6), 1) == 11.5
    assert round(100.0 * lobe.discarded_share(math.radians(75.0), 0.6), 1) == 8.0


def test_a_rougher_surface_spreads_its_reflection_wider():
    spreads = [lobe.mirror_spread(math.radians(45.0), roughness) for roughness in (0.05, 0.1, 0.3, 0.6)]
    assert spreads == sorted(spreads)
    assert spreads[-1] > 10 * spreads[1]


def test_the_ggx_distribution_has_a_projected_area_of_one():
    theta = (np.arange(200000) + 0.5) * (0.5 * math.pi / 200000)
    for alpha in (0.1, 0.36, 0.8):
        total = (lobe.ggx_d(np.cos(theta), alpha) * np.cos(theta) * np.sin(theta)).sum() * (0.5 * math.pi / 200000) * 2.0 * math.pi
        assert total == pytest.approx(1.0, abs=1e-3)


# -- the horizon integral ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize(('horizon', 'tilt'), [(1.0, 0.0), (-0.8, 0.5), (1.2, -0.7), (0.4, 1.0), (-1.5, 0.0)])
def test_the_closed_form_of_a_slice_is_its_integral(horizon, tilt):
    assert gtao.arc(horizon, tilt) == pytest.approx(gtao.arc_numeric(horizon, tilt), abs=1e-7)


@pytest.mark.parametrize('ratio', [0.25, 0.5, 1.0, 4.0, 1000.0])
def test_the_slices_integrate_to_the_visibility_beside_a_wall(ratio):
    assert gtao.slice_visibility_of_wall(ratio) == pytest.approx(gtao.exact_visibility_of_wall(ratio), abs=1e-4)


@pytest.mark.parametrize('ratio', [0.5, 1.0, 4.0])
def test_the_rays_estimate_the_same_visibility_as_the_slices(ratio):
    assert gtao.ray_visibility_of_wall(ratio) == pytest.approx(gtao.slice_visibility_of_wall(ratio), abs=2e-3)


def test_a_wall_as_high_as_it_is_near_leaves_85_per_cent_of_the_light_and_a_tall_one_half():
    assert round(gtao.exact_visibility_of_wall(1.0), 4) == 0.8536
    assert gtao.slice_visibility_of_wall(1000.0) == pytest.approx(0.5, abs=1e-3)
    assert gtao.slice_visibility_of_wall(0.0) == pytest.approx(1.0, abs=1e-4)


def test_the_grain_of_a_few_rays_falls_with_the_root_of_their_number():
    one, four, many = (gtao.ray_spread(1.0, rays) for rays in (1, 4, 49))
    visibility = gtao.exact_visibility_of_wall(1.0)
    assert one == pytest.approx(math.sqrt(visibility * (1.0 - visibility)), rel=0.03)
    assert four == pytest.approx(one / 2.0, rel=0.05)
    assert many == pytest.approx(one / 7.0, rel=0.08)


# -- the engine script -------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def software_vulkan():
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def test_the_floor_shows_the_lamp_once_there_is_a_frame_to_trace_in(software_vulkan):
    plain = floor.drawn_targets(('output',))
    traced = floor.drawn_targets(('output', 'reflections.corrected', 'reflections.traced'), reflections={'method': 'screen'})
    assert floor.redness(traced['output']) > floor.redness(plain['output']) + 3.0
    assert traced['reflections.corrected'].shape == (64, 64, 4)
    assert traced['reflections.traced'].shape == (32, 32, 4)
    assert 0.01 < (traced['reflections.traced'][..., 3] > 0.5).mean() < 0.2
    assert np.isfinite(traced['reflections.corrected']).all()


def test_a_floor_rougher_than_the_limit_traces_no_ray(software_vulkan):
    rough = floor.drawn_targets(('reflections.traced',), roughness=0.9, reflections={'method': 'screen'})
    assert float(rough['reflections.traced'].max()) == 0.0


def test_the_box_takes_the_light_from_the_floor_beside_it(software_vulkan):
    # 128 pixels: at 64 the occlusion radius is about a pixel of the floor beside the box.
    found = floor.drawn_targets(('occlusion.occlusion',), size=(128, 128), occlusion={'method': 'screen'})['occlusion.occlusion'][..., 3]
    assert found.max() == pytest.approx(1.0)
    assert 0.7 < found.min() < 0.9


def test_traced_rays_see_the_lamp_too(software_vulkan):
    from OpenGLContext.testing.scenes import scene_context
    with scene_context(floor.scene(), size=(64, 64), api='vulkan', software=True) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('the device has no ray queries')
    plain = floor.drawn_targets(('output',), frames=6)
    traced = floor.drawn_targets(('output', 'reflections.traced'), frames=6, reflections={'method': 'rays'})
    assert floor.redness(traced['output']) > floor.redness(plain['output']) + 3.0
    assert (traced['reflections.traced'][..., 3] > 0.5).mean() > 0.01


def test_the_traced_rays_leave_no_probe_light_where_they_cover_a_surface(software_vulkan):
    names = ('reflections.specular', 'gbuffer.ambient-specular')
    traced = floor.drawn_targets(names, frames=6, reflections={'method': 'rays'})
    screen = floor.drawn_targets(names, frames=6, reflections={'method': 'screen'})
    drawn = traced['gbuffer.ambient-specular'][..., :3].sum(axis=-1) > 0.01
    probe = float(traced['gbuffer.ambient-specular'][..., :3][drawn].mean())
    assert float(traced['reflections.specular'][..., :3][drawn].mean()) < 0.01 * probe
    assert float(screen['reflections.specular'][..., :3][drawn].mean()) > 0.8 * probe
