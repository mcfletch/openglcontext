"""The bloom's blur on the device passes: the reads of one pass along an axis stand for the nine tap blur applied five times."""
import numpy as np
import pytest

from OpenGLContext.passes import bloom, bloomkernel, devicebloom

LENGTH = 129


def nine_taps(signal):
    """One application of the nine tap blur along a row, the edges clamped as the shader clamps its reads."""
    weights = bloomkernel.WEIGHTS
    padded = np.pad(signal, 4, mode='edge')
    out = padded[4:-4] * weights[0]
    for tap in range(1, 5):
        out = out + weights[tap] * (padded[4 + tap:len(padded) - 4 + tap] + padded[4 - tap:len(padded) - 4 - tap])
    return out


def linear_read(signal, at):
    """The linearly filtered read of ``signal`` between its texels at ``at`` texels, clamped to the row."""
    at = np.clip(at, 0.0, len(signal) - 1.0)
    low = np.floor(at).astype(int)
    high = np.minimum(low + 1, len(signal) - 1)
    share = at - low
    return signal[low] * (1.0 - share) + signal[high] * share


def one_pass(signal, rows):
    positions = np.arange(len(signal), dtype=np.float64)
    out = signal * rows[0, 1]
    for offset, weight in rows[1:]:
        out = out + weight * (linear_read(signal, positions + offset) + linear_read(signal, positions - offset))
    return out


@pytest.fixture
def pulses():
    signal = np.zeros(LENGTH)
    signal[40] = 1.0
    signal[41] = 0.5
    signal[90] = 3.0
    return signal


def test_one_pass_matches_the_blur_applied_the_times_the_bloom_asks_for(pulses):
    expected = pulses
    for _ in range(bloom.BloomPass.BLUR_ITERATIONS):
        expected = nine_taps(expected)
    found = one_pass(pulses, bloomkernel.taps(bloom.BloomPass.BLUR_ITERATIONS).astype(np.float64))
    assert np.abs(found - expected).max() < 1e-4


def test_a_pass_reads_the_glow_in_far_fewer_taps_than_the_blur_it_stands_for():
    reads = len(bloomkernel.taps(bloom.BloomPass.BLUR_ITERATIONS))
    assert reads * 2 - 1 <= 21
    assert reads * 2 - 1 < 9 * bloom.BloomPass.BLUR_ITERATIONS


def test_the_weights_of_the_reads_sum_to_what_the_nine_taps_sum_to():
    rows = bloomkernel.taps(5).astype(np.float64)
    nine = bloomkernel.WEIGHTS[0] + 2 * sum(bloomkernel.WEIGHTS[1:])
    assert rows[0, 1] + 2 * rows[1:, 1].sum() == pytest.approx(nine ** 5, abs=1e-5)


@pytest.mark.parametrize('iterations', [1, 2, 3, 6])
def test_other_iteration_counts_are_one_pass_too(iterations, pulses):
    expected = pulses
    for _ in range(iterations):
        expected = nine_taps(expected)
    found = one_pass(pulses, bloomkernel.taps(iterations).astype(np.float64))
    assert np.abs(found - expected).max() < 1e-4


def test_a_blur_with_more_reads_than_a_block_holds_is_refused():
    with pytest.raises(ValueError, match='room'):
        bloomkernel.taps(9)


def test_a_blur_applied_no_times_is_refused():
    with pytest.raises(ValueError):
        bloomkernel.kernel(0)


def test_the_post_block_holds_the_taps_after_settings_direction_and_bounds():
    rows = bloomkernel.taps(5)
    reads = np.zeros((bloomkernel.MAX_ROWS, 4), dtype=np.float32)
    reads[:len(rows), :2] = rows
    block = devicebloom.post_block((1, 2, 3, 4), (5, 6, 7, 8), (9, 10, 11, 12), reads)
    assert block.shape == (3 + bloomkernel.MAX_ROWS, 4)
    assert block.nbytes == devicebloom.POST_BYTES
    assert block[3, 1] == pytest.approx(rows[0, 1])
    assert devicebloom.post_block((0,) * 4, (0,) * 4, (0,) * 4)[3:].sum() == 0.0


def test_a_wide_glow_target_is_blurred_in_two_passes_that_make_every_application():
    assert bloomkernel.blur_plan((960, 540), 5) == (5, 2)
    assert bloomkernel.blur_plan((bloomkernel.FUSED_FROM, bloomkernel.FUSED_FROM), 5) == (5, 2)


def test_a_narrow_glow_target_is_blurred_one_application_a_pass():
    assert bloomkernel.blur_plan((bloomkernel.FUSED_FROM - 1, 4000), 5) == (1, 10)
    assert bloomkernel.blur_plan((24, 24), 5) == (1, 10)


class TestOnADevice:
    """A frame blurred in two passes is the frame blurred in ten, away from the edge the ten clamp at in turn."""

    SIZE = (400, 400)
    #: The output pixels from the edge the iterated blur's clamps reach: the blur's radius in half size texels, doubled.
    EDGE = 2 * 4 * 5

    def frame(self, fused, monkeypatch):
        from OpenGLContext.testing.glcontext import vulkan_unavailable
        from OpenGLContext.testing.scenes import drawn_image, scene_context
        from tests.unit import webgpu_scenes as scenes

        reason = vulkan_unavailable(prefer='software')
        if reason:
            pytest.skip(reason)
        monkeypatch.setattr(bloomkernel, 'FUSED_FROM', 1 if fused else 10 ** 6)
        with scene_context(scenes.glowing(), size=self.SIZE, api='vulkan', software=True, ibl='off', bloom=True) as context:
            for _ in range(2):
                image = drawn_image(context)
        return image.astype(int)

    def test_one_pass_a_side_matches_the_iterations_in_the_middle_of_the_frame(self, monkeypatch):
        fused = self.frame(True, monkeypatch)
        iterated = self.frame(False, monkeypatch)
        middle = (slice(self.EDGE, -self.EDGE), slice(self.EDGE, -self.EDGE))
        assert np.abs(fused[middle] - iterated[middle]).max() <= 2
        assert (fused.sum(axis=2) > 0).sum() > 1000
