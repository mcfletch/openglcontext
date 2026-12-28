"""A walk of the scene's shapes the pass kept, and what a walk that changed a few of them shares with it (no GL)."""
import operator
import random

import pytest

from OpenGLContext.passes.device import framedraws
from OpenGLContext.passes.device.framedraws import Settled, same_pairs


class Thing:
    """A shape, a path or an entry: held by identity."""

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name


class Entry(Thing):
    class static:   # noqa: N801 a stand-in for the entry's static
        bounded = True

        @staticmethod
        def current():
            return True


def settled(count=20, hidden=None, changed=3, loose=2):
    shapes = [(Thing('s%d' % n), Thing('p%d' % n)) for n in range(count)]
    held = shapes[:count - loose]
    known = {shape: Entry('e%d' % n) for n, (shape, _path) in enumerate(held)}
    return Settled(shapes, hidden, changed, (1, 1), list(known.values()), known, shapes[count - loose:], [Thing('m%d' % n) for n in range(count)], True, lambda: [])


def test_a_walk_that_swaps_a_few_shapes_keeps_the_entries_of_the_others():
    base = settled()
    gone, kept = base.shapes[3], base.shapes[4:]
    new = [(Thing('t0'), Thing('q0')), (Thing('t1'), Thing('q1'))]
    shapes = [*base.shapes[:3], *kept, *new]
    patch = base.patched(shapes, None, 3)
    assert patch is not None
    assert [shape for shape, _path in patch.walk] == [new[0][0], new[1][0]], 'only the shapes that arrived are asked'
    assert gone[0] not in patch.known and all(shape in patch.known for shape, _path in kept if shape in base.known)
    assert base.known[gone[0]] not in patch.stored and len(patch.stored) == len(base.stored) - 1
    assert len(patch.rest) == 2 and patch.bounded


def test_the_rest_the_walk_asks_each_frame_loses_the_shapes_that_left_it():
    base = settled()
    left = base.rest[0]
    patch = base.patched([each for each in base.shapes if each is not left], None, 3)
    assert patch is not None and patch.rest == [base.rest[1]] and patch.walk == []


def test_a_shape_under_another_path_is_one_that_left_and_one_that_arrived():
    base = settled()
    shape, _path = base.shapes[2]
    moved = [*base.shapes[:2], (shape, Thing('elsewhere')), *base.shapes[3:]]
    patch = base.patched(moved, None, 3)
    assert patch is not None and [found for found, _path in patch.walk] == [shape] and shape not in patch.known


def test_a_walk_that_is_mostly_new_is_not_patched():
    base = settled()
    assert base.patched([(Thing('t%d' % n), Thing('q%d' % n)) for n in range(20)], None, 3) is None


def test_what_is_not_the_same_scene_is_not_patched():
    base = settled(hidden=frozenset({1}))
    swapped = [*base.shapes[1:], (Thing('t'), Thing('q'))]
    assert base.patched(swapped, frozenset({1}), 4) is None, 'something the store was made from changed'
    assert base.patched(swapped, frozenset({2}), 3) is None, 'other shapes are hidden'
    assert base.patched(swapped, frozenset({1}), 3) is not None
    base.age = base.REASK
    assert base.patched(swapped, frozenset({1}), 3) is None, 'every REASK frames the shapes are asked again'


def test_the_matrices_kept_alive_do_not_pile_up_over_patches():
    base = settled()
    swapped = [*base.shapes[1:], (Thing('t'), Thing('q'))]
    base.worlds.extend(Thing('old') for _ in range(100))
    assert base.patched(swapped, None, 3) is None


def test_a_walk_with_crowds_is_kept_while_the_same_shapes_are_drawn_from_the_columns():
    base = settled()
    crowd = frozenset({base.shapes[0][0]})
    base.drawn = crowd
    assert base.holds(base.shapes, None, 3, (1, 1), crowd) is True
    assert base.holds(base.shapes, None, 3, (1, 1), frozenset()) is False, 'the crowd is not drawn from the columns now'
    assert base.holds(base.shapes, None, 3, (1, 1), frozenset({base.shapes[1][0]})) is False, 'another crowd is'
    assert base.patched([*base.shapes[1:], (Thing('t'), Thing('q'))], None, 3, crowd) is not None
    assert base.patched([*base.shapes[1:], (Thing('t'), Thing('q'))], None, 3, frozenset()) is None


def test_pairs_made_again_for_the_same_shapes_at_the_same_paths_are_no_change():
    base = settled()
    again = [(shape, path) for shape, path in base.shapes[:5]]
    patch = base.patched([*again, *base.shapes[5:], (Thing('t'), Thing('q'))], None, 3)
    assert patch is not None and [shape.name for shape, _path in patch.walk] == ['t']
    assert len(patch.stored) == len(base.stored) and len(patch.rest) == 2


@pytest.mark.parametrize('seed', range(8))
def test_what_arrived_and_what_left_are_what_comparing_every_shape_and_path_finds(seed):
    rng = random.Random(seed)
    base = settled(count=200, loose=20)
    shapes = list(base.shapes)
    for _ in range(rng.randrange(1, 12)):
        change = rng.choice(['gone', 'new', 'moved', 'made again', 'swapped', 'twice'])
        at = rng.randrange(len(shapes))
        if change == 'gone':
            del shapes[at]
        elif change == 'new':
            shapes.insert(at, (Thing('n'), Thing('np')))
        elif change == 'moved':
            shapes[at] = (shapes[at][0], Thing('elsewhere'))
        elif change == 'made again':
            shapes[at] = (shapes[at][0], shapes[at][1])
        elif change == 'swapped':
            other = rng.randrange(len(shapes))
            shapes[at], shapes[other] = shapes[other], shapes[at]
        else:
            shapes.append((shapes[at][0], shapes[at][1]))
    before = {(id(shape), id(path)) for shape, path in base.shapes}
    now = {(id(shape), id(path)) for shape, path in shapes}
    arrived = [each for each in shapes if (id(each[0]), id(each[1])) not in before]
    left = {each[0] for each in base.shapes if (id(each[0]), id(each[1])) not in now}
    patch = base.patched(shapes, None, 3)
    assert patch is not None
    assert len(patch.walk) == len(arrived) and all(a is b for a, b in zip(patch.walk, arrived, strict=True))
    assert patch.known == {shape: entry for shape, entry in base.known.items() if shape not in left}
    assert patch.stored == [entry for entry in base.stored if entry not in {base.known.get(shape) for shape in left}]
    assert patch.rest == [each for each in base.rest if each[0] not in left]


def test_a_patch_opens_the_shapes_that_changed_and_not_the_others(monkeypatch):
    opened = [0]
    original = framedraws._is_in
    monkeypatch.setattr(framedraws, '_is_in', lambda *a: opened.__setitem__(0, opened[0] + 1) or original(*a))
    base = settled(count=2000, loose=200)
    assert base.patched([*base.shapes[10:], *((Thing('t'), Thing('q')) for _ in range(10))], None, 3) is not None
    assert opened[0] <= 40


class Counted:
    """A static whose ``casts`` and ``rays`` count how often they are read."""

    def __init__(self, casts=True, rays=True):
        self._casts, self._rays, self.reads = casts, rays, 0
        self.bounded = True

    @property
    def casts(self):
        self.reads += 1
        return self._casts

    @property
    def rays(self):
        self.reads += 1
        return self._rays

    @staticmethod
    def current():
        return True


class Held(Thing):
    """An entry of the store: a column, a static and whether it moved lately."""

    placements = None

    def __init__(self, name, slot, casts=True, dynamic=False):
        super().__init__(name)
        self.slot, self.dynamic, self.static = slot, dynamic, Counted(casts)


def held_walk(count=50):
    shapes = [(Thing('s%d' % n), Thing('p%d' % n)) for n in range(count)]
    entries = [Held('e%d' % n, 10 + n, casts=n % 3 != 0, dynamic=n % 10 == 0) for n in range(count)]
    known = {shape: entry for (shape, _path), entry in zip(shapes, entries, strict=True)}
    return Settled(shapes, None, 1, (1, 1), list(entries), known, [], [], True, lambda: []), entries


def test_which_entries_cast_is_asked_of_each_entry_once_while_the_walk_is_kept():
    base, entries = held_walk()
    wanted = operator.attrgetter('static.casts')
    first = base.token('casts', 7, wanted)
    reads = sum(entry.static.reads for entry in entries)
    assert reads == len(entries)
    assert base.token('casts', 7, wanted) == first
    assert sum(entry.static.reads for entry in entries) == reads, 'a frame over the same walk asks nothing of the entries'
    assert first == tuple(id(entry) for entry in entries if entry.static._casts)


def test_the_entries_that_cast_are_asked_again_where_the_store_changed():
    base, entries = held_walk()
    wanted = operator.attrgetter('static.casts')
    base.token('casts', 7, wanted)
    before = sum(entry.static.reads for entry in entries)
    base.token('casts', 8, wanted)
    assert sum(entry.static.reads for entry in entries) == 2 * before


def test_two_questions_of_one_walk_are_kept_apart():
    base, entries = held_walk()
    casting = base.token('casts', 7, operator.attrgetter('static.casts'))
    entries[1].static._rays = False
    assert base.token('rays', 7, operator.attrgetter('static.rays')) != casting


def test_the_moving_entries_are_those_the_walk_holds_that_moved_lately():
    base, entries = held_walk()
    elsewhere = Held('elsewhere', 99, dynamic=True)
    moving = base.among('moving', 1, lambda: [elsewhere, *[entry for entry in entries if entry.dynamic]])
    assert moving == [entry for entry in entries if entry.dynamic], 'in the order the store gives them, without the one the walk does not hold'


def test_the_columns_of_the_entries_are_read_once_while_the_walk_is_kept():
    base, entries = held_walk()
    found = base.slots()
    assert list(found) == [entry.slot for entry in entries]
    assert base.slots() is found


class Pair(tuple):
    """A pair of a walk that counts how often it is opened."""

    opened = 0

    def __iter__(self):
        Pair.opened += 1
        return super().__iter__()


def test_a_frame_with_the_pairs_of_the_walk_is_told_so_without_opening_them():
    pairs = [Pair((object(), object())) for _ in range(20)]
    flat = tuple(each for pair in pairs for each in tuple.__iter__(pair))
    Pair.opened = 0
    assert same_pairs(list(pairs), pairs, flat) is True
    assert Pair.opened == 0


def test_pairs_made_again_of_the_same_objects_are_the_walks():
    pairs = [(object(), object()) for _ in range(5)]
    flat = tuple(each for pair in pairs for each in pair)
    assert same_pairs([(shape, path) for shape, path in pairs], pairs, flat) is True


@pytest.mark.parametrize('place', [0, 1])
def test_a_pair_with_another_shape_or_path_is_not_the_walks(place):
    pairs = [(object(), object()) for _ in range(5)]
    flat = tuple(each for pair in pairs for each in pair)
    other = list(pairs[3])
    other[place] = object()
    assert same_pairs([*pairs[:3], tuple(other), pairs[4]], pairs, flat) is False


def test_the_entries_of_a_kind_are_found_once_for_each_generation_of_the_store():
    base = settled()
    asked = []

    def moved():
        asked.append(True)
        return [base.stored[4], Entry('elsewhere'), base.stored[1]]

    first = base.among('moving', 7, moved)
    assert first == [base.stored[4], base.stored[1]], 'those of the walk, in the order they were given'
    assert base.among('moving', 7, moved) is first and len(asked) == 1
    assert base.among('posed', 7, lambda: [base.stored[2]]) == [base.stored[2]], 'each kind is its own'
    assert base.among('moving', 8, moved) == first and len(asked) == 2
