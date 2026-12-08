"""A walk of the scene's shapes the pass kept, and what a walk that changed a few of them shares with it (no GL)."""
from OpenGLContext.passes.webgpupass import _Settled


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
    return _Settled(shapes, hidden, changed, (1, 1), list(known.values()), known, shapes[count - loose:], [Thing('m%d' % n) for n in range(count)], True, lambda: [])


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
