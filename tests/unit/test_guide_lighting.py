"""The examples of the rendering guide's lighting chapter (``docs/guide/examples/lighting_*.py``) show what the page says they do."""
from __future__ import annotations

import pathlib

import numpy as np
import pytest

from tests.unit.guide_examples import load

SHADERS = pathlib.Path(__file__).resolve().parents[2] / 'OpenGLContext' / 'shaders' / 'slang'


def test_the_ggx_distribution_integrates_to_one_over_the_projected_area() -> None:
    brdf = load('lighting_brdf')
    for roughness in (0.2, 0.5, 1.0):
        assert brdf.projected_area(roughness ** 2) == pytest.approx(1.0, abs=1e-3)


def test_the_visibility_term_is_the_correlated_smith_function_over_four_cosines() -> None:
    brdf = load('lighting_brdf')
    cosines = np.linspace(0.05, 1.0, 12)
    views, lights = np.meshgrid(cosines, cosines)
    for alpha in (0.04, 0.25, 1.0):
        shader = brdf.v_smith_ggx_correlated(views, lights, alpha)
        assert np.allclose(shader, brdf.smith_visibility(views, lights, alpha), rtol=1e-9)


def test_the_terms_are_those_the_shader_writes() -> None:
    source = (SHADERS / '_brdf_terms.slang').read_text()
    assert 'return a2 / max(PI * d * d, 1e-7);' in source
    assert 'float ggx_v = n_dot_l * sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2);' in source
    assert 'float ggx_l = n_dot_v * sqrt(n_dot_l * n_dot_l * (1.0 - a2) + a2);' in source
    assert 'return 0.5 / max(ggx_v + ggx_l, 1e-5);' in source
    assert 'return f0 + (float3(f90) - f0) * pow(clamp(1.0 - cos_theta, 0.0, 1.0), 5.0);' in source


def test_schlick_runs_from_f0_at_normal_incidence_to_f90_at_grazing() -> None:
    brdf = load('lighting_brdf')
    assert brdf.f_schlick(np.float64(1.0), 0.04) == pytest.approx(0.04)
    assert brdf.f_schlick(np.float64(0.0), 0.04) == pytest.approx(1.0)
    assert brdf.f_schlick(np.float64(0.0), 0.04, 0.5) == pytest.approx(0.5)


def test_a_rough_lobe_with_no_multiple_scattering_reflects_less_than_all_the_light() -> None:
    brdf = load('lighting_brdf')
    albedo = [brdf.directional_albedo(0.8, roughness ** 2) for roughness in (0.2, 0.5, 1.0)]
    assert albedo[0] > 0.99
    assert albedo[1] == pytest.approx(0.897, abs=0.003)
    assert albedo[2] == pytest.approx(0.351, abs=0.003)
    assert albedo[0] > albedo[1] > albedo[2]


def test_the_filter_lowers_the_noise_of_a_penumbra_and_keeps_a_hard_edge() -> None:
    filtering = load('lighting_filter')
    picture = filtering.make_picture()
    result = filtering.filtered(picture)
    floor = np.zeros(picture.share.shape, bool)
    floor[:filtering.SPLIT - 2] = True
    before = filtering.error(picture.share, picture.truth, floor)
    after = filtering.error(result, picture.truth, floor)
    assert before > 0.25 and after < 0.06 and after < before / 4.0
    row = filtering.SPLIT + 12
    middle = filtering.SIZE // 2
    assert result[row, middle] - result[row, middle - 1] == pytest.approx(0.75, abs=0.01)


def test_a_filter_of_the_kernel_alone_blurs_the_edge_the_weights_keep() -> None:
    filtering = load('lighting_filter')
    picture = filtering.make_picture()
    plain = filtering.filtered(picture, edge_stopping=False)
    row = filtering.SPLIT + 12
    middle = filtering.SIZE // 2
    assert plain[row, middle] - plain[row, middle - 1] < 0.1


def test_the_filter_does_not_mix_a_floor_with_the_wall_it_meets() -> None:
    filtering = load('lighting_filter')
    picture = filtering.make_picture()
    result = filtering.filtered(picture)
    column = 40
    true_floor = picture.truth[filtering.SPLIT - 1, column]
    assert abs(result[filtering.SPLIT - 1, column] - true_floor) < 0.1
    assert result[filtering.SPLIT, column] == pytest.approx(1.0, abs=1e-3)


def test_four_steps_of_one_two_four_and_eight_pixels_reach_fifteen_pixels() -> None:
    filtering = load('lighting_filter')
    assert filtering.STEPS == (1, 2, 4, 8) and filtering.reach() == 15
    size = filtering.SIZE
    picture = filtering.make_picture(size=size)
    impulse = np.zeros((size, size))
    impulse[size // 2, size // 2] = 1.0
    for step in filtering.STEPS:
        impulse = filtering.atrous_step(picture, impulse, step, edge_stopping=False)
    columns = np.nonzero(impulse[size // 2] > 0.0)[0]
    assert columns.min() == size // 2 - 15 and columns.max() == size // 2 + 15
    assert len(columns) == 31


def test_the_steps_the_example_names_are_the_engines() -> None:
    from OpenGLContext.passes import webgpurayshadows

    assert load('lighting_filter').STEPS == webgpurayshadows.FILTER_STEPS


def test_choosing_by_weight_and_dividing_by_the_chance_gives_the_sum_of_all_the_lights() -> None:
    selection = load('lighting_selection')
    lights = selection.make_lights()
    values = selection.estimate(lights)
    exact = float(lights.contribution.sum())
    assert abs(values.mean() - exact) < 4.0 * values.std() / np.sqrt(len(values))


def test_choosing_by_weight_has_a_smaller_spread_than_choosing_with_equal_chance() -> None:
    selection = load('lighting_selection')
    lights = selection.make_lights()
    by_weight = selection.estimate(lights)
    equal = selection.estimate(lights, uniform=True)
    exact = float(lights.contribution.sum())
    assert abs(equal.mean() - exact) < 4.0 * equal.std() / np.sqrt(len(equal))
    assert equal.std() > 3.0 * by_weight.std()


def test_a_pick_that_is_not_divided_by_its_chance_leaves_the_sum_short() -> None:
    selection = load('lighting_selection')
    lights = selection.make_lights()
    values = selection.estimate(lights, weighted=False)
    assert values.mean() < 0.7 * float(lights.contribution.sum())


def test_the_reservoir_holds_each_light_with_the_chance_of_its_share_of_the_weights() -> None:
    selection = load('lighting_selection')
    weight = np.array([1.0, 2.0, 3.0, 4.0])
    held = selection.reservoir_picks(weight, 4, 40000, np.random.default_rng(5))
    frequency = np.bincount(held.ravel(), minlength=4) / held.size
    assert np.allclose(frequency, weight / weight.sum(), atol=0.01)


def test_the_example_keeps_the_engines_counts_of_top_lights_and_picks() -> None:
    from OpenGLContext.passes import webgpulightselect

    selection = load('lighting_selection')
    assert (selection.SELECT_TOP, selection.SELECT_PICKS) == (webgpulightselect.SELECT_TOP, webgpulightselect.SELECT_PICKS)


def test_the_traced_mask_holds_the_plates_shadow_on_the_floor() -> None:
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    mask_example = load('lighting_shadow_mask')
    found = mask_example.trace_mask(64, software=True)
    if found is None:
        pytest.skip('the device offers no ray queries')
    mask, picture = found
    assert mask.shape == (64, 64, 4) and picture.shape[:2] == (64, 64)
    shadowed = mask[..., 0] < 128
    assert 0.05 < mask_example.shadowed_share(mask) < 0.12
    columns = np.nonzero(shadowed.any(axis=0))[0]
    assert columns.max() < 32
    assert (mask[:, 32:, 0] > 200).all()
    assert (mask[..., 3] == 255).all()


def test_a_frame_with_many_casting_lights_records_the_lighting_passes_in_the_order_the_page_gives() -> None:
    pytest.importorskip('opengl_render_core', reason='the page lists the frame as the native recorder makes it (native/render_core)')
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    names = load('lighting_shadow_mask').frame_passes(64, software=True, lamps=12)
    if names is None:
        pytest.skip('the device offers no ray queries')
    # The tile lists of a view that draws a prepass are made after it, from its depth.
    wanted = [names[0], 'light_bin:tile_depths', 'rt_shadow_mask:mask_compute', 'light_select:select_lights', 'rt_shadow_sampled:sample_compute']
    # With more than four lights of a ray of their own the prepass writes the vertex normals beside the depth.
    assert names[0].startswith('render rg16float')
    positions = [names.index(each) for each in wanted]
    assert positions == sorted(positions)
    assert names.count('rt_shadow_filter:filter_fragment') == 4
    assert sum(each.startswith('light_bin:') for each in names) == 3
    last_filter = max(index for index, each in enumerate(names) if each == 'rt_shadow_filter:filter_fragment')
    assert names.index('rt_shadow_sampled:sample_compute') < names.index('rt_shadow_filter:filter_fragment') <= last_filter < len(names) - 1
    assert names[-1].endswith('6 extra colour attachments')
