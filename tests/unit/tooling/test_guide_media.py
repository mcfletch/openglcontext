"""The examples of the rendering guide's media chapter (``docs/guide/examples/media_*.py``) show what the page says they do."""
from __future__ import annotations

import itertools
import math
import pathlib
from typing import Any

import numpy as np
import pytest

from tests.helpers.guide_examples import load
from OpenGLContext.testing.paths import tests_root

SHADERS = tests_root(__file__).parent / 'OpenGLContext' / 'shaders' / 'slang'


# -- the fog grid's integration ---------------------------------------------------------------------------------------------------


def test_the_slices_are_the_depths_the_engines_grid_gives() -> None:
    from OpenGLContext.passes import fogvolume

    froxels = load('media_froxels')
    grid = fogvolume.FogGrid()
    depths = froxels.slice_depths(grid.slices, fogvolume.NEAR, grid.range)
    expected = [grid.depth_of(number) for number in range(grid.slices + 1)]
    assert np.allclose(depths, expected, rtol=1e-12)
    assert (froxels.NEAR, froxels.RANGE, froxels.SLICES) == (fogvolume.NEAR, fogvolume.DEFAULT_RANGE, fogvolume.DEFAULT_SLICES)


def test_every_slice_is_nine_and_a_half_per_cent_as_thick_as_the_depth_it_starts_at() -> None:
    froxels = load('media_froxels')
    depths = froxels.slice_depths()
    share = np.diff(depths) / depths[:-1]
    assert np.allclose(share, math.expm1(math.log(froxels.RANGE / froxels.NEAR) / froxels.SLICES))
    assert share[0] == pytest.approx(0.0943, abs=0.0001)


def test_the_example_integrates_as_the_shader_does() -> None:
    source = (SHADERS / 'fog_integrate.slang').read_text()
    assert 'float kept = exp(-cell.w * thickness);' in source
    assert 'float3 scattered = cell.w > 1e-7 ? (source - source * kept) / cell.w : source * thickness;' in source
    assert 'light += transmittance * scattered;' in source
    assert 'transmittance *= kept;' in source
    assert load('media_froxels').LEAST_EXTINCTION == 1e-7


def test_a_slab_is_integrated_exactly_whatever_the_number_of_slices() -> None:
    froxels = load('media_froxels')
    for count, (exact, rectangles) in froxels.homogeneous_errors(slices=(1, 4, 8, 16, 64)).items():
        assert exact < 1e-12, count
        assert rectangles > 0.04, count


def test_the_rectangle_sum_overshoots_the_light_the_slab_can_scatter_in_four_slices() -> None:
    froxels = load('media_froxels')
    errors = froxels.homogeneous_errors()
    assert errors[4][1] == pytest.approx(1.29, abs=0.01)
    assert errors[64][1] == pytest.approx(0.0475, abs=0.001)


def test_the_slab_closed_form_is_the_transmittance_and_the_light_that_is_left() -> None:
    froxels = load('media_froxels')
    light, kept = froxels.slab(0.05, 0.5, 20.0)
    assert kept == pytest.approx(math.exp(-1.0))
    assert light == pytest.approx(0.5 * (1.0 - math.exp(-1.0)))


def test_the_grids_scheme_converges_with_the_square_of_the_slice_thickness_and_the_rectangle_sum_with_the_thickness() -> None:
    froxels = load('media_froxels')
    errors = froxels.thinning_errors(slices=(16, 32, 64, 128))
    exact = [errors[count][0] for count in (16, 32, 64, 128)]
    rectangles = [errors[count][1] for count in (16, 32, 64, 128)]
    assert all(3.5 < before / after < 4.5 for before, after in zip(exact, exact[1:]))
    assert all(1.8 < before / after < 2.2 for before, after in zip(rectangles, rectangles[1:]))
    assert errors[64][0] < 2e-5 and errors[64][1] > 0.03


def test_a_column_of_no_medium_scatters_nothing_and_keeps_all_the_light() -> None:
    froxels = load('media_froxels')
    depths = froxels.slice_depths(8)
    light, kept = froxels.integrate_column(np.zeros(8), np.zeros(8), depths)
    assert not light.any() and np.all(kept == 1.0)


def test_a_medium_too_thin_to_divide_by_scatters_its_source_times_its_thickness() -> None:
    froxels = load('media_froxels')
    depths = froxels.slice_depths(4)
    light, _kept = froxels.integrate_column(np.full(4, 1e-9), np.full(4, 1e-3), depths)
    assert light[-1] == pytest.approx(1e-3 * (depths[-1] - depths[0]), rel=1e-6)


def test_the_jitter_the_example_blends_is_the_engines_sequence_and_weight() -> None:
    from OpenGLContext.passes import fogvolume

    froxels = load('media_froxels')
    for frame in range(40):
        assert froxels.halton(frame % 16 + 1, 2) == fogvolume.jitter(frame)[0]
    assert froxels.HISTORY_WEIGHT == fogvolume.HISTORY_WEIGHT


def test_a_jittered_sample_settles_a_cell_that_changes_across_it_at_its_average() -> None:
    froxels = load('media_froxels')
    middle = froxels.settled_error(jittered=False)
    jittered = froxels.settled_error(jittered=True)
    assert middle == pytest.approx(0.3, abs=1e-9)
    assert jittered == pytest.approx(0.09, abs=0.01)


def test_the_script_prints_the_three_comparisons(capsys: Any) -> None:
    load('media_froxels').main()
    out = capsys.readouterr().out
    assert '64 slices from 0.5 m to 160.0 m: each is 9.4% as thick as the depth it starts at' in out
    assert 'homogeneous slab' in out and 'medium that thins with height' in out and 'jittered: 0.09' in out


# -- weighted blended transparency -------------------------------------------------------------------------------------------------


def test_the_example_weighs_as_the_shader_does() -> None:
    source = (SHADERS / 'pbr_lit.slang').read_text()
    assert 'float w = clamp(pow(min(1.0, a * 10.0) + 0.01, 3.0) * 1e8 * pow(1.0 - input.clip.z * 0.9, 3.0), 1e-2, 3e3);' in source
    assert 'result.accumulated = float4(shaded.rgb * a * w, a);' in source
    assert 'result.weight = float4(a * w, 0.0, 0.0, 0.0);' in source
    compose = (SHADERS / 'oit.slang').read_text()
    assert 'return float4(covered * accum.rgb / clamp(total, 0.001, 50000.0), covered);' in compose


def test_the_weight_is_the_one_the_gl_pass_computes() -> None:
    from OpenGLContext.passes import oit

    transparency = load('media_oit')
    for alpha, depth in itertools.product((0.005, 0.02, 0.3, 1.0), (0.0, 0.5, 0.95, 1.0)):
        assert transparency.weight(alpha, depth) == pytest.approx(oit.weight(alpha, depth), rel=1e-12)


def test_the_weight_is_the_cap_at_every_depth_from_an_opacity_of_a_thirtieth_up() -> None:
    transparency = load('media_oit')
    table = transparency.weight_table(alphas=(0.031, 0.1, 0.5, 1.0), depths=np.linspace(0.0, 1.0, 101))
    assert np.all(table == transparency.WEIGHT_CAP)


def test_a_thin_layer_far_off_weighs_less_than_one_near() -> None:
    transparency = load('media_oit')
    table = transparency.weight_table(alphas=(0.005, 0.01, 0.02), depths=(0.5, 0.9, 1.0))
    assert table[1, 1] == pytest.approx(912.9, abs=0.1)
    assert table[1, 2] == pytest.approx(133.1, abs=0.1)
    assert table[0, 2] == pytest.approx(21.6, abs=0.1)
    assert table[1, 0] == 3000.0 and table[1, 1] > table[1, 2]


def test_one_layer_is_laid_over_the_background_as_a_plain_blend_is() -> None:
    transparency = load('media_oit')
    layer = transparency.Layer((0.9, 0.4, 0.1), 0.3, 0.7)
    background = (0.2, 0.2, 0.8)
    assert np.allclose(transparency.weighted_blended([layer], background), transparency.sorted_blend([layer], background), atol=1e-12)


def test_two_layers_of_equal_opacity_are_mixed_evenly_where_the_sorted_blend_puts_the_near_one_on_top() -> None:
    transparency = load('media_oit')
    layers, background = transparency.two_layers()
    assert np.allclose(transparency.sorted_blend(layers, background), (0.5, 0.0, 0.25))
    assert np.allclose(transparency.weighted_blended(layers, background), (0.375, 0.0, 0.375))


def test_the_error_against_the_sorted_blend_is_the_figure_the_page_quotes() -> None:
    transparency = load('media_oit')
    assert transparency.sorted_error(*transparency.three_layers(0.5)) == pytest.approx(0.167, abs=0.001)
    assert transparency.sorted_error(*transparency.three_layers(0.37)) == pytest.approx(0.096, abs=0.001)


def test_the_result_does_not_depend_on_the_order_the_layers_are_drawn_in() -> None:
    transparency = load('media_oit')
    for alpha in (0.37, 0.5):
        layers, background = transparency.three_layers(alpha)
        assert transparency.order_spread(layers, background) < 1e-12
        assert transparency.order_spread(layers, background, half=True) < 1e-3


def test_the_sorted_blend_does_depend_on_the_order_of_depth_and_the_weighted_blend_ignores_it() -> None:
    transparency = load('media_oit')
    layers, background = transparency.two_layers()
    swapped = [transparency.Layer(layers[0].colour, layers[0].alpha, layers[1].depth), transparency.Layer(layers[1].colour, layers[1].alpha, layers[0].depth)]
    assert not np.allclose(transparency.sorted_blend(layers, background), transparency.sorted_blend(swapped, background))
    assert np.allclose(transparency.weighted_blended(layers, background), transparency.weighted_blended(swapped, background))


def test_twenty_two_opaque_layers_overflow_the_sum_of_weights_of_a_16_bit_target() -> None:
    transparency = load('media_oit')
    assert transparency.layers_to_overflow() == 22
    assert 21 * 3000.0 < float(np.finfo(np.float16).max) < 22 * 3000.0


def test_the_script_prints_the_numbers_the_page_quotes(capsys: Any) -> None:
    load('media_oit').main()
    out = capsys.readouterr().out
    assert '[0.375 0.    0.375]' in out and 'overflow a 16-bit sum of weights: 22' in out and 'largest channel error 0.096' in out


# -- the engine script ------------------------------------------------------------------------------------------------------------


def _seen(**options: Any) -> Any:
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    found = load('media_fog').seen(**options)
    if found.skipped:
        pytest.skip(found.skipped)
    return found


@pytest.mark.parametrize('distance', [5.0, 10.0, 20.0])
def test_a_wall_in_the_fog_keeps_the_share_of_its_light_the_transmittance_gives(distance: float) -> None:
    found = _seen(distance=distance, lit_wall=True)
    assert found.expected == pytest.approx(math.exp(-0.05 * (distance - 0.1)))
    assert found.measured == pytest.approx(found.expected, rel=0.04)


@pytest.mark.parametrize('distance', [5.0, 10.0, 20.0])
def test_a_black_wall_in_the_fog_shows_the_light_the_medium_scatters_toward_the_eye(distance: float) -> None:
    found = _seen(distance=distance, lit_wall=False)
    assert found.expected == pytest.approx(0.5 * (1.0 - math.exp(-0.05 * (distance - 0.1))))
    assert abs(found.measured - found.expected) < 0.012


def test_the_frame_has_the_fog_target_and_three_compute_passes_before_its_apply_pass() -> None:
    found = _seen()
    assert 'fog.corrected' in found.targets
    computes = [number for number, each in enumerate(found.passes) if each == 'compute fogpasses.apply']
    applies = [number for number, each in enumerate(found.passes) if each == 'render fullscreenpass.run rgba16float']
    assert len(computes) == 3
    assert applies and applies[-1] > computes[-1]


def test_the_engine_script_prints_the_comparison(capsys: Any) -> None:
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    load('media_fog').main(['--frames', '12'])
    out = capsys.readouterr().out
    if 'skipped' in out:
        pytest.skip(out)
    assert 'closed form' in out and 'compute fogpasses.apply' in out
