"""The quirk table selects a driver from what it says it is, and a depth-only pass is given the colour attachment the quirk asks for."""
import pytest

from OpenGLContext.backends.vulkan import quirks
from OpenGLContext.backends.vulkan.quirks import COLOUR_ONLY_AFTER_DEPTH, INTEL_PROPRIETARY_WINDOWS, Identity, Quirk, quirks_for

INTEL_WINDOWS = Identity(INTEL_PROPRIETARY_WINDOWS, quirks.intel_windows_version(101, 2114))


class TestTheTable:
    def test_the_intel_windows_driver_that_faulted_has_the_quirk(self):
        assert quirks_for(INTEL_WINDOWS) == {COLOUR_ONLY_AFTER_DEPTH}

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
        assert quirks.override(frozenset(), COLOUR_ONLY_AFTER_DEPTH) == {COLOUR_ONLY_AFTER_DEPTH}

    def test_a_name_with_a_minus_forces_it_off(self):
        assert quirks.override(frozenset({COLOUR_ONLY_AFTER_DEPTH}), '-' + COLOUR_ONLY_AFTER_DEPTH) == frozenset()

    def test_nothing_asked_leaves_the_table_as_it_is(self):
        assert quirks.override(frozenset({COLOUR_ONLY_AFTER_DEPTH}), ' ') == {COLOUR_ONLY_AFTER_DEPTH}

    def test_a_name_no_row_has_is_refused_with_the_names_there_are(self):
        with pytest.raises(ValueError, match=COLOUR_ONLY_AFTER_DEPTH):
            quirks.override(frozenset(), 'colour-only-after-dept')


class TestTheExtent:
    def test_the_image_is_kept_while_it_covers_the_area(self):
        assert quirks.grown_extent((256, 256), (200, 100)) == (256, 256)

    def test_the_image_is_the_area_where_there_is_none(self):
        assert quirks.grown_extent(None, (200, 100)) == (200, 100)

    def test_the_image_grows_by_doubling_and_to_the_area(self):
        assert quirks.grown_extent((64, 64), (65, 10)) == (128, 128)
        assert quirks.grown_extent((64, 64), (500, 10)) == (500, 128)


class TestThePassTracker:
    """The sequences are the signatures ``(colours, depth)`` of the passes of one command buffer, in the order they begin."""

    @staticmethod
    def resets(sequence, active=True):
        tracker = quirks.PassTracker(active)
        return [tracker.begin(quirks.PassSignature(*each)) for each in sequence]

    @pytest.mark.parametrize('sequence', [
        [(2, True), (1, False)], [(0, True), (1, False)], [(3, True), (1, False)],
        [(2, True), (2, False), (1, False)], [(2, True), (2, True), (1, False)], [(1, True), (0, True), (1, False)],
    ], ids=['two colours and depth', 'depth only', 'three colours and depth', 'two colours without depth between', 'two such passes', 'a cure before'])
    def test_a_colour_only_pass_after_a_pass_that_taints_is_preceded_by_a_reset(self, sequence):
        assert self.resets(sequence)[-1] is True
        assert not any(self.resets(sequence)[:-1])

    @pytest.mark.parametrize('sequence', [
        [(1, True), (1, False)], [(2, False), (1, False)], [(1, False), (1, False)], [(2, True), (2, False)], [(2, True), (1, True)],
        [(2, True), (1, True), (1, False)], [(2, True), (0, False)], [(2, True), (1, True), (1, True), (1, False)],
    ], ids=['one colour and depth', 'two colours without depth', 'colour-only twice', 'followed by two colours', 'followed by a cure',
            'cured by one colour and depth', 'followed by neither colour nor depth', 'cured twice'])
    def test_the_other_sequences_are_left_alone(self, sequence):
        assert not any(self.resets(sequence))

    def test_the_reset_cures_the_buffer_so_the_next_colour_only_pass_is_left_alone(self):
        assert self.resets([(2, True), (1, False), (1, False)]) == [False, True, False]

    def test_a_pass_that_taints_again_after_a_reset_is_reset_for_again(self):
        assert self.resets([(2, True), (1, False), (2, True), (1, False)]) == [False, True, False, True]

    def test_a_passes_that_neither_taint_nor_cure_leave_the_buffer_tainted(self):
        assert self.resets([(2, True), (2, False), (0, False), (1, False)]) == [False, False, False, True]

    def test_a_submit_ends_the_buffer_and_the_next_has_a_tracker_of_its_own(self):
        first, second = quirks.PassTracker(True), quirks.PassTracker(True)
        first.begin(quirks.PassSignature(2, True))
        assert second.begin(quirks.PassSignature(1, False)) is False

    def test_nothing_is_reset_where_the_quirk_is_off(self):
        assert not any(self.resets([(2, True), (1, False)], active=False))

    def test_the_rule_and_the_size_are_the_constants_that_change_it(self):
        assert quirks.RESET_SIZE is None
        assert quirks.RESET_RULE == quirks.ResetRule(colours=1, cured_by_colours=1)
        tracker = quirks.PassTracker(True, quirks.ResetRule(colours=2, cured_by_colours=2))
        tracker.begin(quirks.PassSignature(1, True))
        assert tracker.begin(quirks.PassSignature(2, False))
