"""A sheet is meshed finely enough to carry its own swell
(:func:`OpenGLContext.scenegraph.water.surface.mesh_across`).

The density comes from the wavelength rather than from a count chosen once,
because a fixed count cannot be right for both a pond and a lake the size of a
valley: the lake samples its own ripple every few hundred metres, the wave
aliases away, and what is left is a flat plate.

How many samples a wavelength gets decides how much of the wave survives.  Two
is the Nyquist limit -- enough to represent a sine in principle, and in practice
whether the mesh lands on the crests or on the zero crossings is down to where
the sheet happens to start.  The rule counts samples of the swell's shortest
wave, and these cases measure how much of the swell a mesh of the chosen density
holds.
"""
import numpy as np
import pytest

from OpenGLContext.scenegraph.water import spectrum
from OpenGLContext.scenegraph.water.surface import (
    BREEZE,
    CHOPPY,
    FLOWING,
    LAKE,
    MESH_LIMIT,
    MESH_PER_WAVE,
    STILL,
    SWELL_SHORTEST,
    mesh_across,
    wave_height,
)

def _carried(style, side, per_wave=2.0):
    """The share of the swell's variance in waves the chosen mesh samples at ``per_wave`` vertices a wavelength or better."""
    swell = spectrum.components(style)
    across = mesh_across(side, style)
    spacing = side / (across - 1)
    held = (2.0 * np.pi / swell.number) >= per_wave * spacing
    return float(np.sum(swell.amplitude[held] ** 2) / np.sum(swell.amplitude ** 2))


class TestTheMeshCarriesTheSwell:
    @pytest.mark.parametrize('style', [FLOWING, CHOPPY, LAKE, BREEZE])
    @pytest.mark.parametrize('share', [0.1, 0.5, 1.0])
    def test_a_sheet_the_limit_does_not_cap_holds_every_wave_at_the_rule(self, style, share):
        """Up to the widest sheet the budget carries: ``MESH_LIMIT - 1`` intervals of a quarter of the swell's shortest wave."""
        side = share * (MESH_LIMIT - 1) / MESH_PER_WAVE * style.wavelength * SWELL_SHORTEST
        assert mesh_across(side, style) <= MESH_LIMIT
        assert _carried(style, side, MESH_PER_WAVE * 0.999) == 1.0

    @pytest.mark.parametrize('style', [FLOWING, CHOPPY, LAKE])
    def test_a_sheet_the_limit_caps_draws_only_the_waves_it_can_carry(self, style):
        """A mesh too coarse for a wave does not alias it into a longer one: the wave fades out and the sheet is as high as the rest says."""
        side = 400.0
        assert mesh_across(side, style) == MESH_LIMIT
        spacing = side / (MESH_LIMIT - 1)
        axis = np.linspace(0.0, 300.0 * style.wavelength, 400)
        x, z = np.meshgrid(axis, axis, indexing='ij')
        flat = style.varied(crest=0.0)
        swell = spectrum.components(flat, spacing)
        drawn = float(np.std(wave_height(flat, x, z, 0.0, spacing)))
        assert drawn == pytest.approx(float(np.sqrt(np.sum(swell.amplitude ** 2) / 2.0)), rel=0.15, abs=1e-6)

    def test_a_wave_is_drawn_whole_at_the_rule_and_not_at_all_below_two_samples(self):
        assert float(spectrum.carried(4.0, 1.0)) == 1.0
        assert float(spectrum.carried(2.0, 1.0)) == 0.0
        assert float(spectrum.carried(3.0, 1.0)) == pytest.approx(0.5)
        assert float(spectrum.carried(1.0, 0.0)) == 1.0

    def test_a_small_sheet_is_not_meshed_coarser_than_the_old_default(self):
        """The nine-across default was not wrong everywhere -- only on big sheets.

        A pool a few metres across was already carried by it, so a density
        rule that returns fewer vertices there is a regression dressed as a
        fix.
        """
        for side in (8.0, 12.0, 20.0):
            assert mesh_across(side, CHOPPY) >= 9, (
                '%g m sheet meshed at %d across' % (side, mesh_across(side, CHOPPY)))

    def test_the_rule_counts_samples_of_the_shortest_wave_of_the_swell(self):
        """Not of the peak: the shortest wave is the one the mesh has to hold."""
        side = 10.0
        shortest = CHOPPY.wavelength * SWELL_SHORTEST
        assert mesh_across(side, CHOPPY) == int(np.ceil(side / shortest * MESH_PER_WAVE + 1.0))


class TestTheBudgetHolds:
    def test_a_huge_sheet_stops_at_the_limit(self):
        assert mesh_across(100000.0, CHOPPY) == MESH_LIMIT

    def test_still_water_needs_no_swell_carried(self):
        """Still water has no displacement, so any density carries all of it."""
        assert not np.any(wave_height(STILL, np.linspace(0.0, 400.0, 50), np.linspace(0.0, 400.0, 50), 3.0))

    def test_it_never_returns_a_degenerate_mesh(self):
        for side in (0.0, 0.01, 1.0):
            assert mesh_across(side, CHOPPY) >= 2
