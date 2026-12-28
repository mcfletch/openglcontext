"""What making a frame's records costs for shapes whose sort key never changes.

The records of a frame are the walk culled to the frustum and sorted. An opaque
shape that draws no texture of its own has the same key every frame, which the
walk holds, so a run of them makes no query of the node and no sort.
"""
import numpy as np

from OpenGLContext import frustum
from OpenGLContext.passes import shapestate
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.scenegraph import basenodes, rendermodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.shape import Shape
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling
from tests.helpers.frame_costs import counting as _counting
from tests.helpers.frame_costs import sphere_field


def _pass(children):
    passing = FlatPass(basenodes.sceneGraph(children=children), [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
    passing.projection = np.eye(4, dtype='f')
    passing.viewport = (0, 0, 64, 64)
    return passing


def _box(x, **look):
    appearance = basenodes.Appearance(material=PhysicalMaterial(**look))
    return basenodes.Transform(translation=(x, 0, 0), children=[
        basenodes.Shape(geometry=basenodes.Box(), appearance=appearance)])


def test_plain_shapes_are_keyed_without_asking_the_node_at_any_size(monkeypatch):
    asked = _counting(monkeypatch, Shape, 'sortKey')

    def prepare(n):
        passing = _pass([_box(index * 3.0) for index in range(n)])
        walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled

        def work():
            asked.clear()
            records = passing.renderSet(np.eye(4), walk)
            assert len(records) == n
            return len(asked)
        return work
    check_scaling(prepare, n=20, most=1.0, measure='count')


def test_plain_shapes_share_the_one_key_and_are_left_in_the_walk_order():
    passing = _pass([_box(index * 3.0) for index in range(6)])
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 as above
    assert [record[0] for record in records] == [shapestate.PLAIN_SORT_KEY] * 6
    assert all(record[0] is shapestate.PLAIN_SORT_KEY for record in records)
    assert [float(record[2][3][0]) for record in records] == [index * 3.0 for index in range(6)]


def test_a_blended_shape_among_plain_ones_is_sorted_after_them_by_its_own_key():
    passing = _pass([_box(0.0, transparency=0.5), _box(3.0), _box(6.0), _box(9.0, transparency=0.5)])
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 as above
    assert [bool(record[0][0]) for record in records] == [False, False, True, True]
    assert [float(record[2][3][0]) for record in records] == [3.0, 6.0, 0.0, 9.0]
    for record in records:
        assert record[0] == record[5].sortKey(passing, record[2])


def test_the_key_follows_the_appearance_between_frames():
    passing = _pass([_box(0.0), _box(3.0)])
    walk = passing._walkPaths  # noqa: SLF001 as above
    before = passing.renderSet(np.eye(4), walk())
    assert not any(record[0][0] for record in before)
    appearance = passing.scene.children[1].children[0].appearance
    appearance.material.transparency = 0.5
    after = passing.renderSet(np.eye(4), walk())
    assert [bool(record[0][0]) for record in after] == [False, True]


# --- records kept while the walk, the view and the frustum are --------------------------

def _eye_at(z):
    """A view matrix that puts the origin ``z`` along the view"""
    matrix = np.eye(4)
    matrix[3, 2] = z
    return matrix


def _described(records):
    return tuple((id(record[5]), tuple(np.round(np.asarray(record[1]).ravel(), 5)), record[0][0],
                 round(float(record[0][2]), 5)) for record in records)


def _fresh(passing, matrix, walk=None, among=None):
    passing.recordSets.memo = None  # noqa: SLF001 the answer with no memo to read
    return _described(passing.renderSet(matrix, walk if walk is not None else passing._walkPaths(), among))  # noqa: SLF001 as above


def test_the_same_records_are_answered_while_the_walk_view_and_frustum_are_the_same():
    passing = _pass([_box(index * 3.0) for index in range(6)])
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    first = passing.renderSet(np.eye(4), walk)
    assert passing.renderSet(np.eye(4), walk) is first
    assert passing.renderSet(np.eye(4, dtype='f'), walk) is first
    assert passing.renderSet(np.eye(4) * 2, walk) is not first


def test_blended_shapes_are_held_with_the_records_while_the_view_is():
    passing = _pass([_box(index * 3.0, transparency=0.5 if index % 2 else 0.0) for index in range(6)])
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    first = passing.renderSet(np.eye(4), walk)
    assert [bool(record[0][0]) for record in first] == [False] * 3 + [True] * 3
    assert passing.renderSet(np.eye(4), walk) is first


def test_the_records_follow_every_input_they_are_made_from():
    boxes = [_box(index * 3.0) for index in range(6)]
    passing = _pass(boxes)
    passing.frustum = frustum.Frustum.fromViewingMatrix(np.eye(4, dtype='f'), normalize=1)
    view = [np.eye(4)]
    nowhere = np.array([False] * 6)

    def mask():
        return None if not view[1:] else view[1]

    def asked():
        return _described(passing.renderSet(view[0], passing._walkPaths(), mask()))  # noqa: SLF001 as above

    def fresh():
        return _fresh(passing, view[0], among=mask())
    check_memo_inputs(asked, [
        ('the view', lambda: view.__setitem__(0, np.diag([2.0, 2.0, 2.0, 1.0]))),
        ('the frustum', lambda: setattr(passing, 'frustum', frustum.Frustum.fromViewingMatrix(
            np.diag([0.05, 1.0, 1.0, 1.0]).astype('f'), normalize=1))),
        ('a shape moved', lambda: setattr(boxes[1], 'translation', (40, 0, 0))),
        ('a shape blended', lambda: setattr(boxes[2].children[0].appearance.material, 'transparency', 0.5)),
        ('a blended shape moved', lambda: setattr(boxes[2], 'translation', (6, 0, -2))),
        ('a mask', lambda: view.append(np.array([True, True, True, False, False, False]))),
        ('a shape removed', lambda: setattr(boxes[0].children[0], 'geometry', None)),
        ('nothing', lambda: view.__setitem__(slice(1, None), [nowhere])),
    ], fresh=fresh)


def test_the_key_of_a_blended_shape_follows_the_projection():
    boxes = [_box(0.0, transparency=0.5), _box(3.0)]
    boxes[0].translation = (0, 0, -3)
    passing = _pass(boxes)
    keys = lambda: [round(float(record[0][2]), 5) for record in passing.renderSet(np.eye(4), passing._walkPaths())]  # noqa: E731, SLF001 the walk is what is culled
    check_memo_inputs(keys, [
        ('the projection', lambda: setattr(passing, 'projection', np.diag([1.0, 1.0, 2.0, 1.0]).astype('f'))),
        ('the projection again', lambda: setattr(passing, 'projection', np.diag([1.0, 1.0, 3.0, 1.0]).astype('f'))),
    ], fresh=lambda: (setattr(passing, '_recordMemo', None), keys())[1])


def test_a_records_derived_answers_are_made_once_and_last_with_the_records():
    passing = _pass([_box(index * 3.0) for index in range(6)])
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 as above
    made = []
    assert records.derive('answer', lambda: made.append(1) or 'once') == 'once'
    assert records.derive('answer', lambda: made.append(1) or 'twice') == 'once'
    assert made == [1]
    assert passing.renderSet(np.eye(4), passing._walkPaths()).derive('answer', lambda: 'other') == 'once'  # noqa: SLF001 as above
    assert passing.renderSet(np.eye(4) * 2, passing._walkPaths()).derive('answer', lambda: 'other') == 'other'  # noqa: SLF001 as above


def test_a_still_frame_orders_groups_and_classifies_nothing(scene_context, monkeypatch):
    from OpenGLContext.passes import _flat, flateffects
    asked = [_counting(monkeypatch, _flat, 'opaqueDrawOrder'), _counting(monkeypatch, _flat, 'winding_signs'),
             _counting(monkeypatch, flateffects._FlatEffectsMixin, '_transmissiveRecords'),  # noqa: SLF001 counts the work a frame makes
             _counting(monkeypatch, flateffects._FlatEffectsMixin, '_scatterRecords')]  # noqa: SLF001 as above
    scene = sphere_field()
    with scene_context(scene, size=(64, 64), ibl='off', shadows=False) as context:
        for _ in range(4):
            context.OnDraw(force=1)
        assert asked[1]       # the windings of the first frame's records
        for calls in asked:
            calls.clear()
        context.OnDraw(force=1)
        assert not any(asked)
        scene[3].children[0].appearance.material.transmission = 0.5     # the one sphere every transform shares
        context.OnDraw(force=1)
        assert asked[2]


# --- the order the opaque records are drawn in, from the walk's columns ----------------------

def _scattered(seed, count=40):
    """Shapes of a few appearances, some of them naming a depth mode, scattered in depth"""
    rng = np.random.default_rng(seed)
    looks = [basenodes.Appearance(material=PhysicalMaterial(baseColor=(index / 4, 0, 0))) for index in range(4)]
    looks.append(basenodes.Appearance(material=PhysicalMaterial(), depthMode=rendermodes.DepthMode(depthTest=False)))
    children = []
    for _ in range(count):
        look = looks[int(rng.integers(len(looks)))]
        shape = basenodes.Shape(geometry=basenodes.Box(), appearance=look)
        children.append(basenodes.Transform(translation=tuple(rng.uniform(-6, 6, 3).round(1)), children=[shape]))
    return children


def test_the_order_from_the_walks_columns_is_the_order_opaqueDrawOrder_makes():
    from OpenGLContext.passes._flat import opaqueDrawOrder  # noqa: PLC0415 kept with its use
    for seed in range(6):
        passing = _pass(_scattered(seed))
        passing.frustum = frustum.Frustum.fromViewingMatrix(np.diag([0.2, 0.2, 0.2, 1.0]).astype('f'), normalize=1)
        view = np.eye(4)
        view[3, 2] = -float(seed)
        records = passing.renderSet(view, passing._walkPaths())  # noqa: SLF001 the walk is what is culled
        assert 6 < len(records) <= 40
        for skip in (None, {0}, {1, 2, len(records) - 1}):
            found = passing._orderedByColumns(records, skip)  # noqa: SLF001 the order is what is compared
            wanted = opaqueDrawOrder([(i, rec) for i, rec in enumerate(records)
                                      if not rec[0][0] and not (skip and i in skip)])
            assert [(i, id(rec)) for i, rec in found] == [(i, id(rec)) for i, rec in wanted]


class _Programs:
    """A selection that draws transmissive shapes with one program and every other shape with another"""

    def variant_for_needs(self, needs):
        return 'glass' if 'transmission' in needs else 'plain'

    def program_key(self, record):
        from OpenGLContext.passes.shaderfeatures import shape_needs  # noqa: PLC0415 kept with its use
        return self.variant_for_needs(shape_needs(record[5]))


def test_the_order_by_program_from_the_walks_columns_is_the_order_opaqueDrawOrder_makes():
    from OpenGLContext.passes._flat import opaqueDrawOrder  # noqa: PLC0415 kept with its use
    selection = _Programs()
    for seed in range(6):
        rng = np.random.default_rng(seed)
        looks = [basenodes.Appearance(material=PhysicalMaterial(baseColor=(index / 4, 0, 0),
                                                                transmission=0.5 if index % 2 else 0.0))
                 for index in range(4)]
        children = [basenodes.Transform(translation=tuple(rng.uniform(-6, 6, 3).round(1)), children=[
            basenodes.Shape(geometry=basenodes.Box(), appearance=looks[int(rng.integers(4))])]) for _ in range(40)]
        passing = _pass(children)
        passing.frustum = frustum.Frustum.fromViewingMatrix(np.diag([0.2, 0.2, 0.2, 1.0]).astype('f'), normalize=1)
        view = np.eye(4)
        view[3, 2] = -float(seed)
        records = passing.renderSet(view, passing._walkPaths())  # noqa: SLF001 the walk is what is culled
        found = passing._orderedByColumns(records, None, selection)  # noqa: SLF001 the order is what is compared
        wanted = opaqueDrawOrder([(i, rec) for i, rec in enumerate(records) if not rec[0][0]], selection.program_key)
        assert [(i, id(rec)) for i, rec in found] == [(i, id(rec)) for i, rec in wanted]
        assert {selection.program_key(rec) for _i, rec in found} == {'glass', 'plain'}


def test_a_node_that_is_not_a_shape_leaves_the_order_to_the_records():
    passing = _pass([_box(0.0), basenodes.Transform(children=[basenodes.Group()])])
    records = passing.renderSet(np.eye(4), passing._walkPaths())  # noqa: SLF001 the walk is what is culled
    assert passing._orderedByColumns([], None) is None  # noqa: SLF001 a list that is not a record set has no columns
    assert records.walked is not None


def test_a_moving_view_orders_and_classifies_from_the_walk(scene_context, monkeypatch):
    from OpenGLContext.passes import _flat, flateffects  # noqa: PLC0415 kept with its use
    asked = [_counting(monkeypatch, _flat, 'opaqueDrawOrder'),
             _counting(monkeypatch, flateffects._FlatEffectsMixin, '_transmissiveRecords'),  # noqa: SLF001 counts the work a frame makes
             _counting(monkeypatch, flateffects._FlatEffectsMixin, '_scatterRecords')]  # noqa: SLF001 as above
    with scene_context(sphere_field(), size=(64, 64), ibl='off', shadows=False) as context:
        platform = context.getViewPlatform()
        for step in range(5):
            platform.position = (0.1 * step, 0, 10)
            context.OnDraw(force=1)
        assert not any(asked)


def test_shapes_drawn_alone_are_ordered_by_program_from_the_walk_and_kept_while_the_view_is(scene_context, monkeypatch):
    from OpenGLContext.passes import _flat  # noqa: PLC0415 kept with its use
    asked = _counting(monkeypatch, _flat, 'opaqueDrawOrder')
    scene = sphere_field()
    with scene_context(scene, size=(64, 64), ibl='off', shadows=False, instancing=False) as context:
        platform = context.getViewPlatform()
        for step in range(5):
            platform.position = (0.1 * step, 0, 10)
            context.OnDraw(force=1)
        assert not asked
        order = _counting(monkeypatch, _flat.FlatPass, '_orderedByColumns')
        context.OnDraw(force=1)
        context.OnDraw(force=1)
        assert not order            # the view did not move: the same records and the same order
        platform.position = (1.0, 0, 10)
        context.OnDraw(force=1)
        assert len(order) == 1
        scene[3].children[0].appearance.material.transmission = 0.5     # the one sphere every transform shares
        context.OnDraw(force=1)
        assert len(order) == 2


def test_the_records_of_several_views_are_each_answered_again_while_the_views_alternate():
    passing = _pass([_box(index * 3.0) for index in range(6)])
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    views = [_eye_at(-1.0), _eye_at(-2.0), _eye_at(-3.0)]
    first = [passing.renderSet(view, walk) for view in views]
    again = [passing.renderSet(view, walk) for view in views]
    assert all(one is other for one, other in zip(first, again))
    assert [_described(records) for records in first] == [_fresh(passing, view, walk) for view in views]


def test_records_made_for_another_walk_are_not_answered_for_this_one():
    passing = _pass([_box(index * 3.0) for index in range(6)])
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    records = passing.renderSet(_eye_at(-1.0), walk)
    passing.sceneWalk.memo = None  # noqa: SLF001 a walk made from nothing is another table
    other = passing._walkPaths()  # noqa: SLF001 as above
    assert other is not walk
    assert passing.renderSet(_eye_at(-1.0), other) is not records


def test_the_record_sets_kept_hold_no_more_than_a_bounded_number_of_records(monkeypatch):
    from OpenGLContext.passes import renderset

    monkeypatch.setattr(renderset, 'RECORD_MEMO_ROWS', 100)
    passing = _pass([_box(index * 3.0) for index in range(40)])
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    for step in range(12):
        passing.renderSet(_eye_at(-1.0 - step * 0.01), walk)
    held = [len(entry[1]) for entry in passing.recordSets.memo.values()]  # noqa: SLF001 what is kept is what is measured
    assert held and sum(held) <= 100


def test_each_of_several_moving_views_reads_its_layout_from_the_frame_before():
    passing = _pass([_box(index * 3.0) for index in range(6)])
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    views = [(0, 0, 64, 64), (64, 0, 64, 64)]

    def frame(step):
        made = []
        for viewport in views:
            passing.viewport = viewport
            made.append(passing.renderSet(_eye_at(-1.0 - step * 0.01), walk))
        return made

    frame(0)
    first = frame(1)
    layouts = dict(passing.recordSets.layouts)  # noqa: SLF001 what is kept is what is read
    assert len(layouts) == 2
    later = frame(2)
    assert all(held is kept for held, kept in zip(layouts.values(), passing.recordSets.layouts.values()))  # noqa: SLF001 as above
    assert all(one.rows is other.rows for one, other in zip(later, first))
    alone = _pass([_box(index * 3.0) for index in range(6)])
    expected = alone.renderSet(_eye_at(-1.0 - 2 * 0.01), alone._walkPaths())  # noqa: SLF001 as above
    for records in later:
        assert np.array_equal(records.stack, expected.stack)
        assert [record[0] for record in records] == [record[0] for record in expected]


def test_a_view_drawn_every_frame_keeps_its_layout_beside_a_view_whose_projection_changes_every_frame():
    passing = _pass([_box(index * 3.0) for index in range(6)])
    walk = passing._walkPaths()  # noqa: SLF001 the walk is what is culled
    passing.renderSet(_eye_at(-1.0), walk)
    steady = list(passing.recordSets.layouts.values())  # noqa: SLF001 what is kept is what is read
    assert len(steady) == 1
    for step in range(1, 12):
        passing.viewport = (64, 0, 64, 64)
        passing.projection = np.diag([1.0 + step * 0.01, 1.0, 1.0, 1.0]).astype('f')
        passing.renderSet(_eye_at(-1.0 - step * 0.01), walk)
        passing.viewport = (0, 0, 64, 64)
        passing.projection = np.eye(4, dtype='f')
        passing.renderSet(_eye_at(-1.0 - step * 0.01), walk)
        assert any(held is steady[0] for held in passing.recordSets.layouts.values())  # noqa: SLF001 as above
