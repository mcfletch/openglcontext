"""Where reflections go in the atlas, and which are drawn each frame; no GL.

:class:`TilePacker` holds each reflection's rectangle in the one atlas, and
:class:`ReflectionSchedule` chooses which mirror views a frame draws and at
what size, within a budget of views, separate views and texels.
"""
import itertools

import pytest

from OpenGLContext.passes.reflectiontiles import (
    CAPTURE_VIEWS, Budget, Candidate, ReflectionSchedule, TilePacker, default_views,
)

# --- the packer ---------------------------------------------------------------


def _overlap(a, b, gutter):
    return not (a.x + a.width + gutter <= b.x - gutter
                or b.x + b.width + gutter <= a.x - gutter
                or a.y + a.height + gutter <= b.y - gutter
                or b.y + b.height + gutter <= a.y - gutter)


def _assert_disjoint_and_inside(packer, tiles):
    for tile in tiles.values():
        assert tile.x >= packer.gutter and tile.y >= packer.gutter
        assert tile.x + tile.width + packer.gutter <= packer.width
        assert tile.y + tile.height + packer.gutter <= packer.height
    for a, b in itertools.combinations(tiles.values(), 2):
        assert not _overlap(a, b, packer.gutter)


def test_tiles_are_placed_apart_by_their_gutters():
    packer = TilePacker(512, 256)
    placed = packer.place({'a': (100, 60), 'b': (80, 60), 'c': (200, 30),
                           'd': (40, 120)})
    assert set(placed.tiles) == {'a', 'b', 'c', 'd'}
    assert placed.tiles['a'].width == 100 and placed.tiles['a'].height == 60
    _assert_disjoint_and_inside(packer, placed.tiles)
    assert not placed.moved and not placed.unplaced


def test_a_tile_that_keeps_its_size_keeps_its_place():
    packer = TilePacker(512, 256)
    first = packer.place({'a': (100, 60), 'b': (80, 60)})
    second = packer.place({'a': (100, 60), 'b': (120, 60), 'c': (64, 64)})
    assert second.tiles['a'] == first.tiles['a']
    assert 'a' not in second.moved


def test_a_tile_no_longer_asked_for_is_released():
    packer = TilePacker(256, 128)
    packer.place({'a': (200, 100)})
    placed = packer.place({'b': (200, 100)})
    assert set(placed.tiles) == {'b'} and not placed.unplaced


def test_when_nothing_fits_the_packer_repacks_and_says_what_moved():
    packer = TilePacker(256, 256)
    packer.place({'small': (20, 20), 'wide': (200, 100)})
    packer.place({'wide': (200, 100)})         # the small one is released...
    placed = packer.place({'wide': (200, 100), 'tall': (100, 120),
                           'other': (100, 120)})
    _assert_disjoint_and_inside(packer, placed.tiles)
    assert set(placed.tiles) == {'wide', 'tall', 'other'}
    assert placed.moved <= {'wide'}


def test_shorter_tiles_use_the_room_beside_a_tall_one():
    """A hall's floor tile takes most of the atlas's height; the wall mirrors'
    tiles go in the width left beside it."""
    packer = TilePacker(1328, 752)
    sizes = {'floor': (560, 320), 'wall': (224, 112), 'tall': (112, 248),
             'strip': (288, 32), 'a': (16, 48), 'b': (24, 56), 'c': (24, 64)}
    placed = packer.place(sizes)
    assert not placed.unplaced
    assert set(placed.tiles) == set(sizes)
    _assert_disjoint_and_inside(packer, placed.tiles)


def test_a_tile_that_changes_shelf_class_still_finds_room():
    packer = TilePacker(1328, 752)
    sizes = {'floor': (560, 320), 'wall': (224, 112), 'tall': (96, 256),
             'strip': (296, 32), 'a': (16, 48), 'b': (24, 56), 'c': (32, 64)}
    packer.place(sizes)
    placed = packer.place({**sizes, 'tall': (112, 248)})
    assert not placed.unplaced
    assert placed.tiles['floor'] == packer.tiles['floor']
    _assert_disjoint_and_inside(packer, placed.tiles)


def test_a_tile_larger_than_the_atlas_is_left_out():
    packer = TilePacker(128, 128)
    placed = packer.place({'huge': (400, 20), 'fits': (32, 32)})
    assert placed.unplaced == {'huge'}
    assert set(placed.tiles) == {'fits'}


def test_resizing_the_atlas_places_everything_again():
    packer = TilePacker(128, 128)
    packer.place({'a': (32, 32)})
    packer.resize(256, 256)
    placed = packer.place({'a': (32, 32)})
    assert set(placed.tiles) == {'a'} and not placed.moved


# --- the schedule -------------------------------------------------------------

def _candidate(key, area=10000.0, priority=1.0, interval=3, texels=4096,
               age=None, valid=None, drift=0.0, separate=False, rest=0):
    return Candidate(key=key, area=area, priority=priority, interval=interval,
                     texels=texels, age=age,
                     valid=(age is not None) if valid is None else valid,
                     drift=drift, separate=separate, rest=rest)


BIG = Budget(views=16, separate_views=4, texels=10 ** 9)


def test_a_mirror_without_a_tile_is_drawn():
    chosen = ReflectionSchedule().choose([_candidate('a')], BIG)
    assert [(d.key, d.scale) for d in chosen.decisions] == [('a', 1.0)]


def test_a_fresh_tile_is_not_drawn_again_before_its_interval_when_the_budget_is_spent():
    budget = Budget(views=1, separate_views=1, texels=10 ** 9)
    chosen = ReflectionSchedule().choose(
        [_candidate('fresh', age=1, area=10 ** 6), _candidate('new')], budget)
    assert [d.key for d in chosen.decisions] == ['new']


def test_a_tile_at_its_interval_must_be_drawn():
    budget = Budget(views=1, separate_views=1, texels=10 ** 9)
    chosen = ReflectionSchedule().choose(
        [_candidate('due', age=3, area=1.0), _candidate('optional', age=1,
                                                        area=10 ** 6)], budget)
    assert [d.key for d in chosen.decisions] == ['due']


def test_a_camera_that_moved_too_far_forces_a_draw():
    budget = Budget(views=1, separate_views=1, texels=10 ** 9)
    chosen = ReflectionSchedule().choose(
        [_candidate('moved', age=1, drift=3.0, area=1.0),
         _candidate('optional', age=1, area=10 ** 6)], budget)
    assert [d.key for d in chosen.decisions] == ['moved']


def test_a_tile_at_rest_is_left_alone_while_the_budget_has_room():
    """``rest`` is the fewest frames between draws of a reflection that is still good: spare budget does not draw it sooner."""
    resting = ReflectionSchedule().choose([_candidate('fresh', age=1, interval=6, rest=3)], BIG)
    assert resting.decisions == []
    rested = ReflectionSchedule().choose([_candidate('fresh', age=3, interval=6, rest=3)], BIG)
    assert [d.key for d in rested.decisions] == ['fresh']


def test_rest_does_not_hold_back_a_reflection_that_is_wrong_or_due():
    for case in (_candidate('moved', age=1, drift=3.0, interval=6, rest=5), _candidate('stale', age=6, interval=6, rest=9),
                 _candidate('other', age=1, valid=False, interval=6, rest=5), _candidate('new', interval=6, rest=5)):
        assert [d.key for d in ReflectionSchedule().choose([case], BIG).decisions] == [case.key]


def test_a_rest_of_nothing_draws_as_before():
    assert [d.key for d in ReflectionSchedule().choose([_candidate('fresh', age=1)], BIG).decisions] == ['fresh']


def test_with_room_to_spare_optional_tiles_are_drawn_too():
    chosen = ReflectionSchedule().choose(
        [_candidate('a', age=1), _candidate('b', age=2)], BIG)
    assert {d.key for d in chosen.decisions} == {'a', 'b'}


def test_the_view_budget_is_never_exceeded():
    candidates = [_candidate(n) for n in range(30)]
    chosen = ReflectionSchedule().choose(
        candidates, Budget(views=16, separate_views=16, texels=10 ** 9))
    assert len(chosen.decisions) == 16


def test_the_separate_view_budget_is_never_exceeded():
    candidates = ([_candidate(('s', n), separate=True) for n in range(6)]
                  + [_candidate(('p', n)) for n in range(6)])
    chosen = ReflectionSchedule().choose(
        candidates, Budget(views=16, separate_views=4, texels=10 ** 9))
    assert sum(1 for d in chosen.decisions if d.key[0] == 's') == 4
    assert sum(1 for d in chosen.decisions if d.key[0] == 'p') == 6


def test_the_texel_budget_is_never_exceeded():
    candidates = [_candidate(n, texels=1000, age=5) for n in range(20)]
    chosen = ReflectionSchedule().choose(
        candidates, Budget(views=16, separate_views=16, texels=5000))
    assert sum(1000 * d.scale ** 2 for d in chosen.decisions) <= 5000


def test_a_short_budget_halves_scale_before_leaving_a_tile_stale():
    candidates = [_candidate('large', texels=4000, area=4.0),
                  _candidate('small', texels=4000, area=1.0)]
    chosen = ReflectionSchedule().choose(
        candidates, Budget(views=16, separate_views=16, texels=5000))
    assert {(d.key, d.scale) for d in chosen.decisions} == {('large', 1.0), ('small', 0.5)}


def test_a_candidate_passed_over_rises_until_it_is_drawn():
    """Six mirrors, a budget of two a frame, and intervals none of them force."""
    schedule = ReflectionSchedule()
    budget = Budget(views=2, separate_views=2, texels=10 ** 9)
    ages = {n: 1 for n in range(6)}
    drawn_at = {n: [] for n in ages}
    for frame in range(30):
        chosen = schedule.choose(
            [_candidate(n, area=100.0 * (n + 1), interval=1000, age=age)
             for n, age in ages.items()], budget)
        for n in ages:
            ages[n] += 1
        for decision in chosen.decisions:
            ages[decision.key] = 1
            drawn_at[decision.key].append(frame)
    assert all(drawn_at[n] for n in ages)
    assert len(drawn_at[5]) > len(drawn_at[0])


def test_every_mirror_is_drawn_within_its_interval_while_the_budget_allows():
    schedule = ReflectionSchedule()
    budget = Budget(views=4, separate_views=4, texels=10 ** 9)
    intervals = {n: 2 + n % 3 for n in range(8)}   # three views a frame
    ages = {n: None for n in intervals}
    fitted = 0
    for _frame in range(40):
        due = {n for n in intervals
               if ages[n] is None or ages[n] >= intervals[n]}
        chosen = schedule.choose(
            [_candidate(n, interval=intervals[n], age=ages[n]) for n in intervals],
            budget)
        drawn = {d.key for d in chosen.decisions}
        if len(due) <= budget.views:
            fitted += 1
            assert due <= drawn
        for n in intervals:
            ages[n] = 1 if n in drawn else (None if ages[n] is None else ages[n] + 1)
    assert fitted > 30


def test_the_time_target_scales_the_texels_between_a_quarter_and_all():
    schedule = ReflectionSchedule()
    for _ in range(100):
        schedule.measured(milliseconds=20.0, target=1.0)
    assert schedule.time_scale == pytest.approx(0.25)
    for _ in range(100):
        schedule.measured(milliseconds=0.1, target=1.0)
    assert schedule.time_scale == pytest.approx(1.0)


def test_the_time_scale_shrinks_the_texels_a_frame_draws():
    schedule = ReflectionSchedule()
    for _ in range(100):
        schedule.measured(milliseconds=20.0, target=1.0)
    candidates = [_candidate(n, texels=1000, age=5) for n in range(8)]
    chosen = schedule.choose(candidates, Budget(views=16, separate_views=16,
                                                texels=8000))
    assert sum(1000 * d.scale ** 2 for d in chosen.decisions) <= 2000


def test_a_mirror_with_no_reflection_outranks_one_merely_due():
    """Showing nothing is worse than showing a reflection a frame or two old."""
    budget = Budget(views=1, separate_views=1, texels=10 ** 9)
    chosen = ReflectionSchedule().choose(
        [_candidate('due', age=5, area=10 ** 6), _candidate('empty', area=1.0)], budget)
    assert [d.key for d in chosen.decisions] == ['empty']


def test_a_mirror_too_large_for_the_budget_is_halved_in_its_turn():
    """Not set aside while smaller mirrors behind it take every view."""
    budget = Budget(views=2, separate_views=2, texels=5000)
    chosen = ReflectionSchedule().choose(
        [_candidate('floor', texels=8000, area=10 ** 6),
         _candidate('a', texels=100, area=10.0), _candidate('b', texels=100, area=5.0)],
        budget)
    assert [(d.key, d.scale) for d in chosen.decisions] == [('floor', 0.5), ('a', 1.0)]


# --- what a mirror too large for the budget is drawn at ------------------------------

def test_a_mirror_too_large_at_half_scale_is_drawn_at_the_scale_that_fits():
    """A mirror filling the view close up is drawn smaller, not left out."""
    chosen = ReflectionSchedule().choose(
        [_candidate('window', texels=167040)],
        Budget(views=16, separate_views=16, texels=5000))
    decision, = chosen.decisions
    assert ReflectionSchedule.SMALLEST_SCALE <= decision.scale < 0.5
    assert 167040 * decision.scale ** 2 == pytest.approx(5000)
    assert not chosen.unaffordable


def test_a_mirror_no_scale_can_afford_is_said_to_be_unaffordable():
    chosen = ReflectionSchedule().choose(
        [_candidate('huge', texels=10 ** 6), _candidate('small', texels=100)],
        Budget(views=16, separate_views=16, texels=5000))
    assert [d.key for d in chosen.decisions] == ['small']
    assert chosen.unaffordable == {'huge'}


def test_a_mirror_the_other_mirrors_left_no_room_for_waits_its_turn():
    """Not unaffordable: the whole budget would draw it, this frame's does not."""
    chosen = ReflectionSchedule().choose(
        [_candidate('first', texels=5000, area=10.0 ** 6), _candidate('second', texels=5000)],
        Budget(views=16, separate_views=16, texels=5000))
    assert [d.key for d in chosen.decisions] == ['first']
    assert not chosen.unaffordable


def test_the_budget_left_is_what_the_chosen_mirror_views_did_not_spend():
    chosen = ReflectionSchedule().choose(
        [_candidate('a', texels=1000, separate=True), _candidate('b', texels=500)],
        Budget(views=5, separate_views=2, texels=4000))
    assert (chosen.views, chosen.separate_views, chosen.texels) == (3, 1, 2500)


def test_a_mirror_view_is_afforded_only_within_what_is_left():
    chosen = ReflectionSchedule().choose(
        [_candidate('a', texels=3000)], Budget(views=2, separate_views=0, texels=4000))
    assert not chosen.afford(_candidate('moved', texels=2000), 1.0)
    assert not chosen.afford(_candidate('separate', texels=10, separate=True), 1.0)
    assert chosen.afford(_candidate('halved', texels=2000), 0.5)
    assert [d.key for d in chosen.decisions] == ['a', 'halved']
    assert (chosen.views, chosen.texels) == (0, 500)
    assert not chosen.afford(_candidate('more', texels=1), 1.0)


# --- the time target -------------------------------------------------------------

def test_one_reading_applied_again_leaves_the_scale_where_it_was():
    """A timer's newest reading stays until another arrives; the frames
    between it and the next are not new measurements."""
    schedule = ReflectionSchedule()
    schedule.measured(6.0, 5.0, scale=1.0, reading=1)
    once = schedule.time_scale
    for _ in range(20):
        schedule.measured(6.0, 5.0, scale=1.0, reading=1)
    assert schedule.time_scale == once


def test_the_time_target_settles_where_the_reflections_cost_it():
    """Reflections costing 6 ms at full scale against a 5 ms target settle near
    5/6 of the budget, read two frames late as a GPU timer reads them."""
    schedule = ReflectionSchedule()
    drawn_at = [1.0, 1.0]
    for reading in range(1, 80):
        scale_then = drawn_at[-2]
        schedule.measured(6.0 * scale_then, 5.0, scale=scale_then, reading=reading)
        drawn_at.append(schedule.time_scale)
    assert schedule.time_scale == pytest.approx(5.0 / 6.0, abs=0.01)


class TestDefaultViews:
    """The mirror views a frame draws where ``reflectionViews`` is unset."""

    def test_a_shared_draw_has_its_views(self):
        assert default_views(16, capturing=False) == 16
        assert default_views(4, capturing=False) == 4

    def test_a_draw_a_view_has_two(self):
        assert default_views(None, capturing=False) == 2

    def test_a_captured_run_draws_every_mirror_view_it_can_hold(self):
        # A frame that is read back shows what the scene reflects, however the machine draws the views.
        assert default_views(None, capturing=True) == CAPTURE_VIEWS == 16
        assert default_views(4, capturing=True) == 16
