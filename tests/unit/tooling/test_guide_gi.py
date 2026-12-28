"""The examples of the guide's chapter on global illumination (``docs/guide/global-illumination.rst``) and the numbers the page quotes from them."""
import numpy as np
import pytest

from tests.helpers.guide_examples import load

estimate = load('gi_bounce_estimate')
blend = load('gi_cache_blend')
filtering = load('gi_filter')
room = load('gi_room')


# -- the Monte Carlo estimate of a bounce --------------------------------------------------------------------------------------------------

def quadrature_form_factor(distance: float = 1.0, width: float = 2.0, height: float = 2.0, steps: int = 1500) -> float:
    """The form factor from the origin to the wall by midpoint quadrature of cos(point) cos(wall) / (pi r^2) over the wall."""
    y = (np.arange(steps) + 0.5) / steps * width - width / 2.0
    z = (np.arange(steps) + 0.5) / steps * height
    yy, zz = np.meshgrid(y, z)
    r2 = distance ** 2 + yy ** 2 + zz ** 2
    return float((zz * distance / (np.pi * r2 ** 2)).sum() * (width / steps) * (height / steps))


def test_the_analytic_form_factor_is_the_integral_over_the_wall() -> None:
    assert estimate.form_factor() == pytest.approx(quadrature_form_factor(), rel=1e-3)
    assert estimate.form_factor() == pytest.approx(0.1901, abs=5e-4)


def test_a_farther_wall_covers_less_of_the_hemisphere() -> None:
    assert estimate.form_factor(distance=2.0) < estimate.form_factor(distance=1.0)


def test_cosine_directions_are_unit_vectors_above_the_surface_with_a_mean_cosine_of_two_thirds() -> None:
    directions = estimate.cosine_directions(200000, np.random.default_rng(5))
    assert np.allclose(np.linalg.norm(directions, axis=1), 1.0)
    assert directions[:, 2].min() >= 0.0
    assert directions[:, 2].mean() == pytest.approx(2.0 / 3.0, abs=3e-3)


def test_the_fraction_of_cosine_weighted_rays_that_meet_the_wall_is_its_form_factor() -> None:
    found = estimate.hits_wall(estimate.cosine_directions(400000, np.random.default_rng(7)))
    assert found.mean() == pytest.approx(estimate.form_factor(), abs=3e-3)


def test_one_ray_brings_all_of_the_wall_or_none_of_it() -> None:
    values = estimate.estimates(1, 2000, np.random.default_rng(2))
    assert set(np.unique(values).tolist()) == {0.0, 1.0}


@pytest.mark.parametrize('rays', [1, 4, 16])
def test_the_mean_of_the_estimates_is_the_form_factor_and_their_spread_is_that_of_a_coin(rays: int) -> None:
    exact = estimate.form_factor()
    mean, std = estimate.spread(rays, trials=20000)
    error = np.sqrt(exact * (1.0 - exact) / rays)
    assert mean == pytest.approx(exact, abs=4.0 * error / np.sqrt(20000))
    assert std == pytest.approx(error, rel=0.03)


def test_four_times_the_rays_halve_the_spread() -> None:
    one, four, sixteen = (estimate.spread(rays)[1] for rays in (1, 4, 16))
    assert one / four == pytest.approx(2.0, rel=0.06)
    assert four / sixteen == pytest.approx(2.0, rel=0.06)
    assert sixteen / estimate.form_factor() > 0.5


# -- the cache's blend -----------------------------------------------------------------------------------------------------------------------

def test_the_weight_matches_the_one_the_engine_writes_into_the_block_of_the_pass() -> None:
    from OpenGLContext.passes.device import raybounce
    for age in (0, 1, 2, 5, 8, 9, 10, 40):
        packed = np.frombuffer(raybounce.gi_block(1, 1.0, blend=blend.blend_weight(age)), np.float32).reshape(6, 4)
        assert packed[2, 3] == pytest.approx(max(raybounce.CACHE_BLEND, 1.0 / (age + 1)))


def test_the_first_frames_are_an_even_average_and_the_floor_is_the_constant() -> None:
    assert [blend.blend_weight(age) for age in range(4)] == [1.0, 0.5, pytest.approx(1.0 / 3.0), 0.25]
    assert blend.blend_weight(9) == pytest.approx(0.1)
    assert blend.blend_weight(500) == blend.CACHE_BLEND == 0.1


def test_the_texel_holds_the_mean_of_the_samples_for_as_long_as_the_weight_is_one_over_the_age() -> None:
    samples = blend.noisy_samples(40)
    held = blend.accumulate(samples)
    mean = np.cumsum(samples) / np.arange(1, 41)
    assert held[:10] == pytest.approx(mean[:10])
    assert held[30] != pytest.approx(mean[30])


def test_a_fixed_light_is_held_from_the_first_frame_where_a_constant_weight_from_zero_takes_20_frames_to_reach_most_of_it() -> None:
    fixed = np.full(30, 0.19)
    assert blend.accumulate(fixed)[0] == 0.19 and blend.accumulate(fixed)[4] == pytest.approx(0.19)
    from_zero = blend.accumulate(fixed, lambda age: blend.CACHE_BLEND, initial=0.0)
    assert from_zero[4] == pytest.approx(0.19 * (1.0 - 0.9 ** 5))
    assert from_zero[19] / 0.19 < 0.9


def test_the_blend_is_worth_19_samples_and_cuts_the_noise_to_a_quarter() -> None:
    assert blend.equivalent_samples(0.1) == pytest.approx(19.0)
    assert blend.equivalent_samples(0.08) == pytest.approx(24.0)
    assert blend.steady_ratio() == pytest.approx(np.sqrt(0.1 / 1.9), rel=0.1)


def test_a_step_in_the_light_is_90_per_cent_followed_in_22_frames_by_the_cache_and_28_by_the_filter() -> None:
    assert blend.frames_to_reach(0.1) == 22
    assert blend.frames_to_reach(0.08) == 28
    step = blend.accumulate(np.concatenate([np.zeros(300), np.ones(60)]))
    assert step[300 + 21] > 0.9 > step[300 + 20]


@pytest.mark.parametrize('albedo', [0.3, 0.5, 0.6])
def test_bounces_that_feed_back_settle_to_the_geometric_sum(albedo: float) -> None:
    series = blend.bounce_series(albedo, 1.0, 600)
    assert series[-1] == pytest.approx(1.0 / (1.0 - albedo), rel=1e-3)
    assert series[0] == 1.0
    assert (np.diff(series) >= -1e-12).all()


def test_the_bounces_of_albedo_06_are_less_than_95_per_cent_gathered_after_50_frames_and_all_gathered_after_the_frames_the_engine_waits() -> None:
    from OpenGLContext.passes.device.raybounce import BOUNCE_FRAMES
    series = blend.bounce_series(0.6, 1.0, BOUNCE_FRAMES)
    assert series[BOUNCE_FRAMES - 1] / 2.5 > 0.99
    assert series[49] / 2.5 < 0.95


# -- the filter ------------------------------------------------------------------------------------------------------------------------------

def test_the_filter_takes_the_strides_and_the_weights_of_the_engine() -> None:
    from OpenGLContext.passes.device import raybounce
    assert filtering.STRIDES == raybounce.STRIDES == (1, 3, 7)
    weights = filtering.spatial_weights()
    assert weights.shape == (5, 5) and weights[2, 2] == 1.0
    assert weights[2, 3] == pytest.approx(np.exp(-1.0 / 3.0))
    assert weights.sum() ** 2 / (weights ** 2).sum() == pytest.approx(16.4, abs=0.05)


def test_half_the_pixels_are_traced_each_frame_and_the_other_half_the_next() -> None:
    first, second = filtering.traced_mask((8, 8), 0), filtering.traced_mask((8, 8), 1)
    assert first.sum() == second.sum() == 32
    assert not (first & second).any()


def test_a_flat_field_is_left_as_it_is_by_a_draw_of_the_filter() -> None:
    values = np.full((32, 32), 0.3)
    valid = filtering.traced_mask((32, 32), 0)
    for stride in filtering.STRIDES:
        filtered, found = filtering.filter_pass(values, valid, stride)
        assert found.all()
        assert filtered == pytest.approx(0.3)


def test_a_pixel_none_of_whose_neighbours_was_traced_stays_invalid() -> None:
    valid = np.zeros((16, 16), bool)
    valid[0, 0] = True
    _filtered, found = filtering.filter_pass(np.ones((16, 16)), valid, 1)
    assert found[8, 8] == False  # noqa: E712 numpy booleans compared by value
    assert found[1, 1]


def test_each_draw_and_the_accumulation_take_the_grain_of_one_ray_down_without_moving_the_mean() -> None:
    found = filtering.noise_by_stage()
    assert found['traced'] > 0.35
    assert found['first draw'] < 0.4 * found['traced']
    assert found['second draw'] < 0.3 * found['first draw']
    assert found['accumulated'] < 0.3 * found['second draw']
    assert found['traced'] / found['accumulated'] > 30.0
    for name in ('traced', 'first draw', 'second draw', 'accumulated'):
        assert found['mean-' + name] == pytest.approx(0.19, abs=0.02)


# -- the engine script ---------------------------------------------------------------------------------------------------------------------

def test_the_room_takes_red_from_its_lit_wall_through_the_bounce_light_and_the_pass_writes_its_targets() -> None:
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    traced = room.draw(64, 6, True, gi={'method': 'rays', 'far': 0.0})
    if traced.skipped:
        pytest.skip(traced.skipped)
    plain = room.draw(64, 6, True, gi={'method': 'off'})
    assert traced.converging > 300
    assert plain.converging == 0
    wanted = {'ray-gi.' + each for each in ('traced', 'guide', 'filtered', 'corrected', 'diffuse', 'cache', 'cache-links', 'cache-lights')}
    assert wanted <= set(traced.targets)
    assert not any(name.startswith('ray-gi.') for name in plain.targets)
    off, on = room.back_wall(plain.picture), room.back_wall(traced.picture)
    assert off.max() < 3.0, off
    assert on[0] > 1.3 * on[1] > 20.0, on
