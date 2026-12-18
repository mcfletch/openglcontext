"""Which placements of a ray scene are joined into one structure (``OpenGLContext.passes.rayjoin``), with no device."""
import numpy as np
import pytest

from OpenGLContext.passes import rayjoin
from OpenGLContext.render.device import JoinedRayGeometry, PosedRayGeometry, RayGeometry


def card(x=0.0, triangles=2):
    """A strip of ``triangles`` triangles one unit wide, centred about ``x`` on the x axis."""
    corners = np.array([(x - 0.5, 0, 0), (x + 0.5, 0, 0), (x, 1, 0)], np.float32)
    return RayGeometry(corners, np.tile(np.array([(0, 1, 2)], np.uint32), (triangles, 1)))


class Scene:
    """What the joins ask of a ray scene: which structures are made, and to make more, ``at_once`` of them a call."""

    def __init__(self, at_once=100):
        self.made = set()
        self.at_once = at_once

    def built(self, geometry):
        return geometry in self.made

    def prepare(self, geometries):
        wanted = [each for each in geometries if each not in self.made]
        self.made.update(wanted[:self.at_once])
        return len(wanted[self.at_once:])


def test_a_joined_geometry_holds_two_parts_or_more():
    parts = (card(), card(1))
    assert JoinedRayGeometry(parts).parts == parts
    with pytest.raises(ValueError, match='two'):
        JoinedRayGeometry([card()])


def test_a_posed_geometry_is_no_part_of_a_joined_one():
    posed = object.__new__(PosedRayGeometry)
    with pytest.raises(ValueError, match='posed'):
        JoinedRayGeometry([card(), posed])


def test_rows_with_one_key_are_joined_and_a_row_with_another_or_none_is_not():
    rows = [card(), card(), card(), card(), card()]
    assert rayjoin.groups_of(rows, ['a', 'b', 'a', None, None]) == [[0, 2]]


def test_a_geometry_of_many_rows_is_measured_once(monkeypatch):
    measured = []
    inner = rayjoin._shape
    monkeypatch.setattr(rayjoin, '_shape', lambda geometry: measured.append(geometry) or inner(geometry))
    first, second = card(), card(1)
    assert rayjoin.groups_of([first, second, first, second, first], ['a'] * 5) == [[0, 2, 4, 1, 3]]
    assert len(measured) == 2


def test_rows_centred_in_different_cells_are_not_joined():
    far = 3 * rayjoin.CELL
    rows = [card(), card(far), card(1), card(far + 1)]
    assert sorted(rayjoin.groups_of(rows, ['a'] * 4)) == [[0, 2], [1, 3]]


def test_rows_either_side_of_the_origin_are_in_one_cell():
    assert rayjoin.groups_of([card(-30), card(30)], ['a', 'a']) == [[0, 1]]


def test_a_group_holds_no_more_than_the_triangles_a_structure_is_given(monkeypatch):
    monkeypatch.setattr(rayjoin, 'TRIANGLES', 10)
    rows = [card(triangles=4) for _ in range(5)]
    assert rayjoin.groups_of(rows, ['a'] * 5) == [[0, 1], [2, 3]]


def test_a_part_as_large_as_a_structure_is_left_alone(monkeypatch):
    monkeypatch.setattr(rayjoin, 'TRIANGLES', 10)
    rows = [card(triangles=2), card(triangles=20), card(triangles=2)]
    assert rayjoin.groups_of(rows, ['a'] * 3) == [[0, 2]]


def test_the_parts_of_a_group_are_in_the_same_order_whatever_order_the_rows_come_in():
    one, other, third = card(), card(), card()
    first = rayjoin.groups_of([one, other, third], ['a'] * 3)
    again = rayjoin.groups_of([third, one, other], ['a'] * 3)
    assert [[one, other, third][row] for row in first[0]] == [[third, one, other][row] for row in again[0]]


def test_a_group_is_joined_once_its_structure_has_been_made():
    scene = Scene()
    joins = rayjoin.RayJoins(scene)
    rows = [card(), card()]
    assert joins.join('fixed', rows, ['a', 'a']) == []
    version = joins.version
    joins.prepare()
    assert joins.version > version
    [(members, joined)] = joins.join('fixed', rows, ['a', 'a'])
    assert [rows[row] for row in members] == list(joined.parts)


def test_the_same_parts_are_the_same_joined_geometry_wherever_they_are_placed():
    scene = Scene()
    joins = rayjoin.RayJoins(scene)
    one, other = card(), card()
    joins.join('moving', [one, other, one, other], ['here', 'here', 'there', 'there'])
    joins.prepare()
    found = joins.join('moving', [one, other, one, other], ['here', 'here', 'there', 'there'])
    assert len(found) == 2 and found[0][1] is found[1][1]
    assert len(scene.made) == 1


def test_nothing_changes_where_there_is_nothing_to_make():
    joins = rayjoin.RayJoins(Scene())
    joins.join('fixed', [card()], ['a'])
    version = joins.version
    joins.prepare()
    assert joins.version == version


def test_structures_made_a_few_a_frame_are_placed_together_when_the_last_is_made():
    """A set of placements is made again once, whatever the number of frames its structures take: making it costs a frame some milliseconds."""
    joins = rayjoin.RayJoins(Scene(at_once=1))
    rows = [card(), card(), card(), card(), card(), card()]
    keys = ['a', 'a', 'b', 'b', 'c', 'c']
    joins.join('fixed', rows, keys)
    version = joins.version
    joins.prepare()
    joins.prepare()
    assert joins.version == version
    joins.prepare()
    assert joins.version == version + 1
    assert len(joins.join('fixed', rows, keys)) == 3
    joins.prepare()
    assert joins.version == version + 1


def test_a_set_made_again_while_structures_are_wanted_places_those_that_are_made():
    joins = rayjoin.RayJoins(Scene(at_once=1))
    rows = [card(), card(), card(), card()]
    keys = ['a', 'a', 'b', 'b']
    joins.join('fixed', rows, keys)
    joins.prepare()
    assert len(joins.join('fixed', rows, keys)) == 1


def test_what_is_made_is_placed_when_the_set_that_wanted_the_rest_is_dropped():
    joins = rayjoin.RayJoins(Scene(at_once=1))
    joins.join('fixed', [card(), card()], ['a', 'a'])
    joins.join('moving', [card(), card()], ['b', 'b'])
    version = joins.version
    joins.prepare()
    assert joins.version == version
    joins.drop('moving')
    joins.prepare()
    assert joins.version == version + 1


def test_a_joined_geometry_no_set_of_placements_uses_any_longer_is_dropped():
    import gc
    import weakref

    joins = rayjoin.RayJoins(Scene(at_once=0))
    rows = [card(), card()]
    joins.join('fixed', rows, ['a', 'a'])
    held = weakref.ref(joins.wanted()[0])
    joins.join('fixed', rows[:1], ['a'])
    gc.collect()
    assert held() is None and joins.wanted() == []


def test_parts_that_went_their_own_ways_are_not_joined_again():
    joins = rayjoin.RayJoins(Scene())
    one, other, third = card(), card(), card()
    joins.part_ways([other])
    joins.join('moving', [one, other, third], ['a'] * 3)
    assert [joined.parts for joined in joins.wanted()] == [(one, third)]
    # what is still is joined all the same: its places do not part
    joins.join('fixed', [one, other], ['a'] * 2)
    assert (one, other) in [joined.parts for joined in joins.wanted()]


def test_a_set_is_waiting_while_a_group_of_it_has_no_structure():
    joins = rayjoin.RayJoins(Scene())
    rows = [card(), card()]
    assert not joins.waiting('fixed')
    joins.join('fixed', rows, ['a', 'a'])
    assert joins.waiting('fixed')
    joins.prepare()
    joins.join('fixed', rows, ['a', 'a'])
    assert not joins.waiting('fixed')


def test_a_joined_geometry_released_is_neither_wanted_nor_found_again():
    joins = rayjoin.RayJoins(Scene(at_once=0))
    rows = [card(), card()]
    joins.join('fixed', rows, ['a', 'a'])
    [joined] = joins.wanted()
    joins.release('fixed', joined)
    assert joins.wanted() == [] and not joins.waiting('fixed')
    joins.join('other', rows, ['a', 'a'])
    assert joins.wanted()[0] is not joined
    joins.release('nothing', joined)
