"""The wave field is a spectrum of many waves, so it does not repeat.

Three crossing sine waves make a lattice: somewhere in a large enough patch the
three phases come back together and the surface is the one a few hundred metres
away.  A spectrum of many unrelated wavelengths and headings has no such place.
These cases measure the field itself -- its autocorrelation, how its energy is
spread over wavelength, and that its waves are the ones the style asks for.
"""
import numpy as np
import pytest

from OpenGLContext.scenegraph.water import BREEZE, CHOPPY, FLOWING, LAKE
from OpenGLContext.scenegraph.water import spectrum
from OpenGLContext.scenegraph.water.surface import wave_fold, wave_height, wave_normal, wave_point

#: Samples across the patch and per peak wavelength, so every style is looked at over the same number of its own waves.
ACROSS = 512
PER_WAVE = 10.0

#: Lags shorter than this many peak wavelengths are the one main lobe of the autocorrelation, which a field that is not noise has.
MAIN_LOBE = 4.0

#: The highest the autocorrelation may stand at any lag past the main lobe.  Three sines come back to 1.
SECONDARY = 0.6


def autocorrelation(style, when=0.0):
    """The normalised autocorrelation of the height over a patch ``ACROSS`` samples wide, and each lag's length in peak wavelengths.

    Unbiased: each lag is averaged over the pairs of samples that exist at that lag, so a lag near the patch's own size is not
    discounted for its overlap.
    """
    step = style.wavelength / PER_WAVE
    axis = (np.arange(ACROSS) - ACROSS / 2) * step
    x, z = np.meshgrid(axis, axis, indexing='ij')
    height = wave_height(style, x, z, when)
    height = height - height.mean()
    size = 2 * ACROSS
    spectrum = np.fft.rfft2(height, s=(size, size))
    raw = np.fft.irfft2(np.abs(spectrum) ** 2, s=(size, size))
    ones = np.fft.rfft2(np.ones_like(height), s=(size, size))
    overlap = np.fft.irfft2(np.abs(ones) ** 2, s=(size, size))
    correlation = raw / np.maximum(overlap, 1.0)
    correlation = correlation / correlation[0, 0]
    lags = np.fft.fftfreq(size, d=1.0 / size)
    lag_x, lag_z = np.meshgrid(lags, lags, indexing='ij')
    length = np.hypot(lag_x, lag_z) / PER_WAVE
    reach = np.maximum(np.abs(lag_x), np.abs(lag_z)) <= ACROSS / 2
    return correlation, length, reach


@pytest.mark.parametrize('style', [LAKE, CHOPPY, FLOWING, BREEZE], ids=lambda style: style.name)
def test_no_lag_brings_the_surface_back(style):
    """No lag inside the patch, past the main lobe, correlates with the field's own shape: it is not a repeating pattern."""
    correlation, length, reach = autocorrelation(style)
    secondary = np.abs(correlation[reach & (length > MAIN_LOBE)]).max()
    assert secondary < SECONDARY, (
        '%s: the surface correlates %.2f with itself at a lag of %.1f wavelengths'
        % (style.name, secondary, length[reach & (length > MAIN_LOBE)][np.abs(correlation[reach & (length > MAIN_LOBE)]).argmax()]))


class TestTheAmplitudesFollowTheSpectrum:
    """The swell's waves have the amplitudes a Pierson-Moskowitz-shaped spectrum gives: ``S(k) ~ k^-3 exp(-1.25 (kp/k)^2)`` spread over
    waves evenly spaced in the log of the wavelength, which makes a wave's height ``r exp(-0.625 r^2)`` for ``r`` its wavelength over
    the peak's."""

    def test_each_waves_height_is_the_spectrum_s(self):
        swell = spectrum.components(LAKE)
        ratio = (2.0 * np.pi / swell.number) / LAKE.wavelength
        expected = ratio * np.exp(-0.625 * ratio ** 2)
        scale = swell.amplitude / expected
        assert np.allclose(scale, scale[0], rtol=1e-9)

    def test_the_waves_longer_than_the_peak_fall_with_wavelength(self):
        swell = spectrum.components(LAKE)
        length = 2.0 * np.pi / swell.number
        longer = length > 1.2 * LAKE.wavelength
        order = np.argsort(length[longer])
        assert np.all(np.diff(swell.amplitude[longer][order]) < 0.0)

    def test_the_slope_each_wave_carries_stays_level_below_the_peak(self):
        """Height falling as the wavelength does is a slope that does not: what the detail's equal shares continue."""
        swell = spectrum.components(LAKE)
        length = 2.0 * np.pi / swell.number
        shorter = length < 0.85 * LAKE.wavelength
        slope = swell.amplitude[shorter] * swell.number[shorter]
        assert slope.max() / slope.min() < 1.35

    def test_the_height_has_the_spread_the_amplitude_says(self):
        """A standard deviation of half the amplitude, over a patch many waves across."""
        axis = np.linspace(0.0, 80.0 * LAKE.wavelength, 400)
        x, z = np.meshgrid(axis, axis, indexing='ij')
        flat = LAKE.varied(crest=0.0)
        assert float(np.std(wave_height(flat, x, z, 0.0))) == pytest.approx(LAKE.amplitude / 2.0, rel=0.08)

    def test_a_wave_is_in_the_field_with_the_amplitude_it_has(self):
        """Projecting the field on a wave of the swell finds that wave's amplitude: the field is the components and nothing else."""
        flat = LAKE.varied(crest=0.0)
        swell = spectrum.components(flat)
        rng = np.random.default_rng(3)
        side = 150.0 * flat.wavelength
        x = rng.uniform(0.0, side, 200_000)
        z = rng.uniform(0.0, side, 200_000)
        height = wave_height(flat, x, z, 0.0)
        for i in (3, 17, 31):
            phase = swell.number[i] * (x * swell.cos[i] + z * swell.sin[i]) + swell.phase[i]
            found = 2.0 * np.mean(height * np.sin(phase))
            assert found == pytest.approx(swell.amplitude[i], rel=0.15)

    def test_the_peak_is_where_the_style_puts_it(self):
        """Doubling the wavelength doubles every wave's length and so the field's own scale."""
        longer = LAKE.varied(wavelength=2.0 * LAKE.wavelength)
        assert np.allclose(2.0 * np.pi / spectrum.components(longer).number, 2.0 * 2.0 * np.pi / spectrum.components(LAKE).number)


class TestTheSameWaterEveryRun:
    def test_a_style_is_the_same_water_each_time(self):
        x = np.linspace(0.0, 90.0, 31)
        assert np.array_equal(wave_height(LAKE, x, x, 1.7), wave_height(LAKE, x, x, 1.7))

    def test_another_seed_is_other_water_of_the_same_size(self):
        other = LAKE.varied(seed=LAKE.seed + 1)
        axis = np.linspace(0.0, 200.0, 301)
        x, z = np.meshgrid(axis, axis)
        first = wave_height(LAKE, x, z, 0.0)
        second = wave_height(other, x, z, 0.0)
        assert not np.allclose(first, second, atol=1e-3)
        assert float(np.std(second)) == pytest.approx(float(np.std(first)), rel=0.2)


class TestTheCrestsAreGerstner:
    """A style with a ``crest`` moves the surface toward its crests, so crests are narrow and troughs wide."""

    def _field(self, style):
        axis = np.linspace(0.0, 120.0, 241)
        x, z = np.meshgrid(axis, axis, indexing='ij')
        return x, z

    def test_the_answer_for_a_point_of_the_world_is_the_height_of_the_surface_there(self):
        """``wave_height`` at the place a sheet's point is drawn is that point's height: what floats on the water is where it is drawn."""
        x, z = self._field(CHOPPY)
        drawn = wave_point(CHOPPY, x, z, 2.5)
        assert not np.allclose(drawn[..., 0], x, atol=0.05), 'a crest should move the point'
        assert np.allclose(wave_height(CHOPPY, drawn[..., 0], drawn[..., 2], 2.5), drawn[..., 1], atol=1e-5)

    def test_crests_are_narrower_than_troughs(self):
        """Skewness of the height, which sine waves have none of."""
        x, z = self._field(CHOPPY)
        height = wave_height(CHOPPY, x, z, 0.0)
        skew = np.mean((height - height.mean()) ** 3) / np.std(height) ** 3
        flat = wave_height(CHOPPY.varied(crest=0.0), x, z, 0.0)
        flat_skew = np.mean((flat - flat.mean()) ** 3) / np.std(flat) ** 3
        assert abs(flat_skew) < 0.15
        assert skew > 0.0 and skew > 3.0 * abs(flat_skew)

    def test_the_surface_does_not_fold_through_itself(self):
        x, z = self._field(CHOPPY)
        assert float(np.max(wave_fold(CHOPPY, x, z, 4.0))) < 1.0

    def test_a_crest_that_is_about_to_break_is_pinched(self):
        x, z = self._field(CHOPPY)
        pinch = wave_fold(CHOPPY, x, z, 4.0)
        assert float(np.max(pinch)) > 0.3 > float(np.median(pinch))

    def test_without_a_crest_nothing_moves_sideways(self):
        x, z = self._field(LAKE)
        plain = LAKE.varied(crest=0.0)
        assert np.allclose(wave_point(plain, x, z, 1.0)[..., 0], x)
        assert float(np.max(wave_fold(plain, x, z, 1.0))) == 0.0

    def test_the_normal_is_the_surfaces_slope(self):
        """The normal of the drawn surface against the slope of its height, by differences."""
        step = 1e-3
        for x, z in ((3.1, 7.7), (41.0, 9.5), (88.8, 60.2)):
            spot = wave_height
            around = [float(spot(CHOPPY, x + dx, z + dz, 1.5)) for dx, dz in ((step, 0), (-step, 0), (0, step), (0, -step))]
            slope_x = (around[0] - around[1]) / (2 * step)
            slope_z = (around[2] - around[3]) / (2 * step)
            wanted = np.array([-slope_x, 1.0, -slope_z])
            wanted /= np.linalg.norm(wanted)
            rough = CHOPPY.varied(steepness=0.0)
            assert np.allclose(wave_normal(rough, x, z, 1.5), wanted, atol=2e-3)
