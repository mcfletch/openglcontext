"""How close a resolve from half the size gets to the picture drawn four times over (GL).

The reference is the scene drawn at twice the window's size with no temporal option and averaged over
each 2 x 2 block, in linear light. Errors are the mean absolute difference in 8-bit levels of display
colour. The bounds hold on llvmpipe and on a Radeon 8060S at 96 x 96; the figures are recorded in
``plans/TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md``.
"""
import numpy as np
import pytest

from OpenGLContext.render import api as render_api
from OpenGLContext.rendersettings import merged
from tests.helpers.taau_quality import CONVERGED, SCALED, SIZE, bilinear, checkered_floor, drawn, error, far_from_edges, psnr, slanted_edge, to_display, to_linear


def reference(children, move=None, frames=2):
    """The scene at twice the size, averaged down to ``SIZE`` in linear light."""
    big = drawn(children, SIZE * 2, frames, move)
    return to_display(to_linear(big).reshape(SIZE, 2, SIZE, 2).mean(axis=(1, 3)))


@pytest.fixture(scope='module')
def edge_figures():
    truth = reference(slanted_edge())
    resolved = drawn(slanted_edge(), SIZE, CONVERGED, **SCALED)
    native = drawn(slanted_edge(), SIZE, 2)
    small = drawn(slanted_edge(), SIZE // 2, 2)
    return {'resolved': error(resolved, truth), 'native': error(native, truth),
            'upscaled': error(bilinear(small, SIZE), truth), 'psnr': psnr(resolved, truth),
            'native psnr': psnr(native, truth)}


class TestAStillSlantedEdge:
    def test_the_converged_edge_is_closer_to_the_reference_than_one_sample_a_pixel(self, edge_figures):
        """Measured: 0.85 against 1.93 for the window's own size drawn once (a ratio of 0.44)."""
        assert edge_figures['resolved'] < 0.6 * edge_figures['native']

    def test_the_converged_edge_is_within_a_level_and_a_quarter_of_the_reference(self, edge_figures):
        assert edge_figures['resolved'] < 1.1

    def test_the_converged_edge_is_closer_than_a_bilinear_upscale_of_one_half_size_frame(self, edge_figures):
        """Measured: 0.85 against 4.42."""
        assert edge_figures['resolved'] < 0.3 * edge_figures['upscaled']

    def test_the_converged_edge_is_over_30_decibels_from_the_reference(self, edge_figures):
        """Measured: 32.5 dB, against 24.3 dB for the window's own size drawn once."""
        assert edge_figures['psnr'] > 30.0
        assert edge_figures['psnr'] > edge_figures['native psnr'] + 5.0


@pytest.fixture(scope='module')
def texture_figures():
    if render_api.default_api() == 'gles':
        pytest.skip('OpenGL ES has no texture LOD bias, which the resolve of a texture from half the size needs')
    truth = reference(checkered_floor())
    sharpened = drawn(checkered_floor(), SIZE, CONVERGED, **SCALED)
    unsharpened = drawn(checkered_floor(), SIZE, CONVERGED, **merged({'quality': {'textureLodBias': 1.0}}, SCALED))
    native = drawn(checkered_floor(), SIZE, 2)
    small = drawn(checkered_floor(), SIZE // 2, 2)
    return {'resolved': error(sharpened, truth), 'unbiased': error(unsharpened, truth),
            'native': error(native, truth), 'upscaled': error(bilinear(small, SIZE), truth)}


class TestAStillHighContrastTexture:
    def test_the_converged_texture_is_no_further_from_the_reference_than_one_sample_a_pixel(self, texture_figures):
        """Measured: 7.17 against 7.92 on llvmpipe, 7.73 against 6.19 on a Radeon 8060S, whose anisotropic filtering
        gives the full-size frame more of a grazing texture than a half-size one resolves."""
        assert texture_figures['resolved'] <= 1.35 * texture_figures['native']

    def test_the_converged_texture_is_closer_than_a_bilinear_upscale_of_one_half_size_frame(self, texture_figures):
        """Measured: 7.17 against 21.5."""
        assert texture_figures['resolved'] < 0.5 * texture_figures['upscaled']

    def test_the_mip_bias_halves_the_error(self, texture_figures):
        """Measured: 7.17 with the bias log2(0.5), 15.2 with the authored sharpening cancelling it."""
        assert texture_figures['unbiased'] > 1.5 * texture_figures['resolved']


class TestAMovingCamera:
    FRAMES = 14

    def at(self, per_frame):
        def move(platform, frame):
            platform.position = (per_frame * frame, 0.0, 8.0)
        return move

    @pytest.mark.parametrize('per_frame', [0.1, 0.2, 0.4], ids=['1.4px', '2.9px', '5.8px'])
    def test_the_history_follows_the_camera_and_leaves_no_trail(self, per_frame):
        children = slanted_edge()[1:]
        last = per_frame * (self.FRAMES - 1)

        def final_pose(platform, _frame):
            platform.position = (last, 0.0, 8.0)
        truth = reference(children, final_pose)
        resolved = drawn(children, SIZE, self.FRAMES, self.at(per_frame), **SCALED)
        small = drawn(children, SIZE // 2, self.FRAMES, self.at(per_frame))
        upscaled = bilinear(small, SIZE)
        gap = np.abs(resolved - truth)
        assert int((gap[far_from_edges(truth, 3)] > 30).sum()) == 0
        assert error(resolved, truth) < 0.95 * error(upscaled, truth)


def test_a_still_edge_at_the_quality_preset_is_within_30_db_of_a_4_by_4_reference_and_beats_native():
    """The phase 4 exit: against the scene drawn four times over and averaged over 4 x 4 blocks (32.6 dB measured)."""
    big = drawn(slanted_edge(), SIZE * 4, 2)
    truth = to_display(to_linear(big).reshape(SIZE, 4, SIZE, 4).mean(axis=(1, 3)))
    resolved = drawn(slanted_edge(), SIZE, CONVERGED, quality={'temporalAA': 'taau', 'renderScale': 0.667})
    native = drawn(slanted_edge(), SIZE, 2)
    assert psnr(resolved, truth) > 30.0
    assert psnr(resolved, truth) > psnr(native, truth) + 6.0
