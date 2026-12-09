"""The quirk table selects a driver from what it says it is, and a depth-only pass is given the colour attachment the quirk asks for."""
import pytest

from OpenGLContext.backends.vulkan import quirks
from OpenGLContext.backends.vulkan.quirks import COLOUR_AFTER_COLOURLESS, INTEL_PROPRIETARY_WINDOWS, Identity, Quirk, quirks_for

INTEL_WINDOWS = Identity(INTEL_PROPRIETARY_WINDOWS, quirks.intel_windows_version(101, 2114))


class TestTheTable:
    def test_the_intel_windows_driver_that_faulted_has_the_quirk(self):
        assert quirks_for(INTEL_WINDOWS) == {COLOUR_AFTER_COLOURLESS}

    def test_the_driver_version_is_the_build_above_fourteen_bits_and_the_revision_below(self):
        assert INTEL_WINDOWS.driver_version == 101 * 16384 + 2114

    @pytest.mark.parametrize('driver_id', [1, 2, 3, 4, 6, 7], ids=['amd', 'amd open', 'radv', 'nvidia', 'intel mesa', 'imagination'])
    def test_another_driver_has_none(self, driver_id):
        assert quirks_for(Identity(driver_id, INTEL_WINDOWS.driver_version)) == frozenset()

    def test_a_driver_that_fixes_it_is_retired_by_the_version_of_the_fix(self):
        fixed = quirks.intel_windows_version(101, 5000)
        table = (Quirk('q', INTEL_PROPRIETARY_WINDOWS, 'a reason', fixed_in=fixed),)
        assert quirks_for(Identity(INTEL_PROPRIETARY_WINDOWS, fixed - 1), table) == {'q'}
        assert quirks_for(Identity(INTEL_PROPRIETARY_WINDOWS, fixed), table) == frozenset()

    def test_every_row_says_why(self):
        assert all(len(each.reason) > 40 for each in quirks.QUIRKS)


class TestTheOverride:
    def test_a_name_forces_a_quirk_on(self):
        assert quirks.override(frozenset(), COLOUR_AFTER_COLOURLESS) == {COLOUR_AFTER_COLOURLESS}

    def test_a_name_with_a_minus_forces_it_off(self):
        assert quirks.override(frozenset({COLOUR_AFTER_COLOURLESS}), '-' + COLOUR_AFTER_COLOURLESS) == frozenset()

    def test_nothing_asked_leaves_the_table_as_it_is(self):
        assert quirks.override(frozenset({COLOUR_AFTER_COLOURLESS}), ' ') == {COLOUR_AFTER_COLOURLESS}

    def test_a_name_no_row_has_is_refused_with_the_names_there_are(self):
        with pytest.raises(ValueError, match=COLOUR_AFTER_COLOURLESS):
            quirks.override(frozenset(), 'colour-after-colourles')


class TestTheDecision:
    def test_a_depth_only_pass_is_given_a_colour_attachment_under_the_quirk(self):
        assert quirks.needs_dummy_colour({COLOUR_AFTER_COLOURLESS}, 0)

    def test_a_pass_with_colour_is_not(self):
        assert not quirks.needs_dummy_colour({COLOUR_AFTER_COLOURLESS}, 1)

    def test_a_depth_only_pass_is_given_none_without_the_quirk(self):
        assert not quirks.needs_dummy_colour(frozenset(), 0)

    def test_the_dummy_image_is_kept_while_it_covers_the_area(self):
        assert quirks.grown_extent((256, 256), (200, 100)) == (256, 256)

    def test_the_dummy_image_is_the_area_where_there_is_none(self):
        assert quirks.grown_extent(None, (200, 100)) == (200, 100)

    def test_the_dummy_image_grows_by_doubling_and_to_the_area(self):
        assert quirks.grown_extent((64, 64), (65, 10)) == (128, 128)
        assert quirks.grown_extent((64, 64), (500, 10)) == (500, 128)
