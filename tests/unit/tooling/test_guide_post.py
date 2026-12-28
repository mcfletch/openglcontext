"""The examples of the rendering guide's post-processing chapter (``docs/guide/examples/post_*.py``) show what the page says they do."""
from __future__ import annotations

import math
import pathlib

import numpy as np
import pytest

from OpenGLContext.passes import bloom, bloomkernel, tonemapping
from OpenGLContext.testing.paths import tests_root
from tests.helpers.guide_examples import load

SHADERS = tests_root(__file__).parent / 'OpenGLContext' / 'shaders' / 'slang'


def test_five_applications_of_the_nine_tap_blur_are_one_kernel_reaching_20_texels() -> None:
    blur = load('post_blur')
    found = blur.report(bloom.BloomPass.BLUR_ITERATIONS)
    assert found['reach'] == 20 and found['rows'] == 11 and found['reads_one_pass'] == 21 and found['reads_chained'] == 45
    assert found['sum'] == pytest.approx(1.0, abs=1e-4)
    assert found['module_kernel_difference'] < 1e-12
    assert found['chained_against_kernel'] < 1e-12


def test_the_eleven_rows_read_with_the_linear_filter_make_the_same_blur() -> None:
    found = load('post_blur').report()
    assert found['chained_against_taps'] < 1e-6


def test_the_spread_of_five_applications_is_the_root_of_five_times_one() -> None:
    found = load('post_blur').report()
    assert found['sigma_one'] == pytest.approx(1.689, abs=0.001)
    assert found['sigma_all'] == pytest.approx(3.778, abs=0.001)
    assert found['sigma_all'] == pytest.approx(math.sqrt(5.0) * found['sigma_one'], rel=1e-3)


def test_the_clamp_of_each_application_shows_within_the_kernel_of_the_edge() -> None:
    blur = load('post_blur')
    assert blur.report()['edge_difference'] > 0.05
    assert bloomkernel.blur_plan((159, 159), 5) == (1, 10)
    assert bloomkernel.blur_plan((160, 160), 5) == (5, 2)


def test_the_weights_are_those_of_the_module() -> None:
    assert load('post_blur').NINE_TAPS == bloomkernel.WEIGHTS
    assert load('post_blur').LUMA == (0.2126, 0.7152, 0.0722)
    source = (SHADERS / 'bloom.slang').read_text()
    assert 'float l = dot(c, float3(0.2126, 0.7152, 0.0722));' in source
    assert 'float k = clamp((l - post.settings.x) / max(post.settings.x, 1e-3), 0.0, 1.0);' in source


def test_the_bright_pass_ramps_from_the_threshold_to_twice_it() -> None:
    blur = load('post_blur')
    grey = np.array([[0.9, 0.9, 0.9], [1.0, 1.0, 1.0], [1.5, 1.5, 1.5], [2.0, 2.0, 2.0], [8.0, 8.0, 8.0]])
    kept = blur.bright_pass(grey, bloom.BloomPass.THRESHOLD)
    assert kept[:2].max() == 0.0
    assert kept[2, 0] == pytest.approx(0.75)
    assert kept[3, 0] == pytest.approx(2.0) and kept[4, 0] == pytest.approx(8.0)


def test_the_half_size_read_is_the_mean_of_four_texels() -> None:
    blur = load('post_blur')
    image = np.zeros((4, 4, 3))
    image[0, 0] = 4.0
    half = blur.half_size(image)
    assert half.shape == (2, 2, 3) and half[0, 0, 0] == pytest.approx(1.0) and half[1, 1, 0] == 0.0


def test_the_shader_adds_the_glow_to_the_scene_before_the_curve() -> None:
    source = (SHADERS / 'bloom.slang').read_text()
    assert 'float3 hdr = image.SampleLevel(image_sampler, input.uv, 0.0).rgb + post.settings.y * tap(glow, input.uv);' in source
    assert 'float3 shown = tone_curve(hdr, int(post.settings.z + 0.5));' in source
    assert 'if (post.settings.w > 0.5) result = srgb_encode(shown);' in source


@pytest.mark.parametrize('operator', tonemapping.OPERATORS)
def test_every_curve_maps_black_to_black_and_never_darkens_a_brighter_grey(operator: str) -> None:
    curves = load('post_tone_curves')
    assert curves.maps_black_to_black(operator)
    assert curves.is_monotonic(operator)


def test_the_curves_keep_different_numbers_of_levels_above_white() -> None:
    curves = load('post_tone_curves')
    table = curves.curve_table()
    levels = {name: int(row['levels']) for name, row in table.items()}
    assert levels == {'none': 1, 'aces_narkowicz': 24, 'aces_hill': 39, 'aces_hill_exposure_boost': 28, 'khr_pbr_neutral': 15}
    assert table['none']['one'] == 1.0 and table['aces_narkowicz']['one'] == pytest.approx(0.8038, abs=1e-3)
    assert table['aces_narkowicz']['grey'] == pytest.approx(0.2669, abs=1e-3)
    assert table['khr_pbr_neutral']['grey'] == pytest.approx(0.14, abs=1e-3)
    assert table['aces_hill']['sixteen'] < 1.0


def test_srgb_codes_are_those_of_the_standard() -> None:
    curves = load('post_tone_curves')
    assert list(curves.code(np.array([0.0, 0.18, 1.0]))) == [0, 118, 255]


def test_the_mean_of_black_and_white_depends_on_the_space_it_is_taken_in() -> None:
    in_light, on_codes = load('post_tone_curves').blend_of_black_and_white()
    assert in_light == 188.0
    assert on_codes == pytest.approx(0.214, abs=0.001)


def test_the_shader_has_the_curves_in_the_order_of_their_codes() -> None:
    source = (SHADERS / '_display.slang').read_text()
    order = ['tone_aces_narkowicz(x)', 'tone_aces_hill(x)', 'tone_aces_hill(x / 0.6)', 'tone_khronos_neutral(x)']
    lines = [f'if (code == {number}) return {call};' for number, call in enumerate(order, start=1)]
    assert all(line in source for line in lines)
    assert tonemapping.OPERATORS[1:] == ('aces_narkowicz', 'aces_hill', 'aces_hill_exposure_boost', 'khr_pbr_neutral')
    assert 'const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;' in source


def test_a_bright_emissive_glows_past_its_edge_only_with_bloom_on() -> None:
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    example = load('post_bloom')
    off = example.drawn(64, software=True, bloom=False)
    on = example.drawn(64, software=True, bloom=True)
    assert 'bloom.glow' not in off and on['bloom.glow'].shape[:2] == (32, 32)
    assert example.spill(off['output']) == 0.0
    assert example.spill(on['output']) > 0.3
    row = on['output'][32, :32, 0].astype(int)
    assert (np.diff(row) >= 0).all()
    assert [row[0], row[8], row[18]] == pytest.approx([3, 100, 242], abs=3)
    assert example.spill(on['output']) == pytest.approx(0.664, abs=0.03)
    glow = on['bloom.glow'][..., :3].max(axis=-1)
    assert glow.max() == pytest.approx(9.6, abs=0.5)
    peak = np.unravel_index(int(glow.argmax()), glow.shape)
    assert abs(peak[0] - 16) <= 1 and abs(peak[1] - 16) <= 1
    inside = example.box_mask(64)
    assert (on['output'][inside][..., :3] == 255).all() and (off['output'][inside][..., :3] == 255).all()


def test_a_small_bloom_frame_records_a_bright_pass_ten_blurs_and_a_composite() -> None:
    pytest.importorskip('OpenGL.vk')
    from OpenGLContext.testing.glcontext import vulkan_unavailable

    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    example = load('post_bloom')
    names = example.frame_passes(64, software=True, bloom=True)
    assert names[1:] == ['bloom:bright_fragment'] + ['bloom:blur_fragment'] * 10 + ['bloom:composite_fragment']
    assert example.frame_passes(64, software=True, bloom=False) == names[:1]
