"""What a frame with a camera that moves makes again, and what it reads from the walk.

A moving camera changes the modelviews, the depths and, rarely, which shapes the frustum keeps. These
tests hold the arithmetic that follows from it to arrays: the boxes are tested against the planes from
their world-space placement, the windings and the instance matrices are read from the modelviews of the
record set stacked once, and none of them stacks a list of rows.
"""
import numpy as np
import pytest

from OpenGLContext import frustum
from OpenGLContext.passes import _flat, instancing
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling


# -- the box test from world space --------------------------------------------------------

def _boxes(count, seed=0):
    rng = np.random.default_rng(seed)
    centres = rng.uniform(-1, 1, (count, 3))
    halves = rng.uniform(0.1, 1.5, (count, 3))
    matrices = np.tile(np.eye(4), (count, 1, 1))
    for matrix in matrices:
        angle = rng.uniform(0, 6.28)
        c, s = np.cos(angle), np.sin(angle)
        matrix[:3, :3] = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) * rng.uniform(0.3, 2.0, 3)[:, None]
        matrix[3, :3] = rng.uniform(-12, 12, 3)
    return centres, halves, matrices


def _planes(seed=1):
    rng = np.random.default_rng(seed)
    normals = rng.normal(size=(6, 3))
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    return np.concatenate([normals, rng.uniform(-4, 4, (6, 1))], axis=1)


def _corners_outside(centres, halves, matrices, planes):
    """The eight-corner test, one box at a time"""
    found = []
    for centre, half, matrix in zip(centres, halves, matrices, strict=True):
        corners = np.array([[x, y, z, 1.0] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])
        corners[:, :3] = centre + corners[:, :3] * half
        world = corners @ matrix
        found.append(any(bool(np.all(world @ plane < 0)) for plane in planes))
    return np.array(found)


@pytest.mark.parametrize('seed', range(6))
def test_boxes_placed_once_are_outside_where_their_corners_are(seed):
    centres, halves, matrices = _boxes(80, seed)
    planes = _planes(seed + 10)
    placed = frustum.place_boxes(centres, halves, matrices)
    assert np.array_equal(frustum.placed_boxes_outside(placed, planes), _corners_outside(centres, halves, matrices, planes))
    assert np.array_equal(frustum.placed_boxes_outside(placed, planes), frustum.boxes_outside(centres, halves, matrices, planes))


def test_the_placed_test_follows_the_planes_and_the_matrices():
    centres, halves, matrices = _boxes(30)
    planes = np.array([[1, 0, 0, 12], [-1, 0, 0, 12], [0, 1, 0, 12], [0, -1, 0, 12], [0, 0, 1, 12], [0, 0, -1, 12]], 'd')
    state = {'planes': planes, 'matrices': matrices}

    def ask():
        return tuple(frustum.placed_boxes_outside(frustum.place_boxes(centres, halves, state['matrices']), state['planes']))

    def moved():
        state['matrices'] = matrices.copy()
        state['matrices'][:, 3, 0] += 9.0

    def shifted():
        state['planes'] = planes.copy()
        state['planes'][:, 3] -= 6.0

    check_memo_inputs(ask, [('planes', shifted), ('matrices', moved)],
                      fresh=lambda: tuple(_corners_outside(centres, halves, state['matrices'], state['planes'])))


# -- the record set's stack ---------------------------------------------------------------

def _sphere_field(count=24, mirrored=False):
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=0.3), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0, 1, 0))))
    glass = basenodes.Shape(geometry=basenodes.Box(size=(0.5, 0.5, 0.5)), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0, 0, 1), transparency=0.5)))
    kids = [basenodes.DirectionalLight(direction=(-1, -1, -1))]
    for index in range(count):
        scale = (-1, 1, 1) if mirrored and index % 5 == 0 else (1, 1, 1)
        kids.append(basenodes.Transform(translation=(index % 6 - 2.5, index // 6 - 1.5, -8 - index % 3), scale=scale,
                                        children=[ball]))
    kids.append(basenodes.Transform(translation=(0, 0, -6), children=[glass]))
    return kids


class _Made(list):
    """The record sets made, and the pass that made the last"""

    owner = None
    nodes: list = []


@pytest.fixture
def seen(scene_context, monkeypatch):
    """The record sets the passes make, newest last, over a field of spheres some of them mirrored"""
    made = _Made()
    real = _flat.FlatPass.renderSet

    def recording(self, *args, **named):
        records = real(self, *args, **named)
        made.append(records)
        made.owner = self
        return records
    monkeypatch.setattr(_flat.FlatPass, 'renderSet', recording)
    made.nodes = _sphere_field(mirrored=True)
    with scene_context(made.nodes, size=(96, 96), ibl='off', shadows=False) as context:
        for _ in range(2):
            context.OnDraw(force=1)
        yield context, made


def _move(context, x):
    context.getViewPlatform().position = (x, 0.3, 4)
    context.OnDraw(force=1)


def test_the_stack_is_the_modelview_of_every_record(seen):
    context, made = seen
    for x in (0.1, 0.4, 0.9):
        _move(context, x)
        records = made[-1]
        assert records.stack.dtype == np.float32
        assert np.array_equal(records.stack, np.array([record[1] for record in records], dtype='f'))


def test_the_depth_of_every_record_is_read_from_the_stack(seen):
    context, made = seen
    _move(context, 0.3)
    records = made[-1]
    assert np.array_equal(records.depths, records.stack[:, 3, 2])


def test_a_moving_camera_asks_for_the_windings_of_an_array(seen, monkeypatch):
    context, made = seen
    asked = []
    real = instancing.winding_signs

    def recording(modelviews):
        asked.append(type(modelviews))
        return real(modelviews)
    monkeypatch.setattr(_flat, 'winding_signs', recording)
    monkeypatch.setattr(instancing, 'winding_signs', recording)
    for x in (0.2, 0.5, 0.8):
        _move(context, x)
    assert asked and all(kind is np.ndarray for kind in asked)


def test_the_windings_are_those_of_the_modelviews_of_the_records(seen):
    context, made = seen
    for x in (0.0, 0.7):
        _move(context, x)
        records = made[-1]
        assert instancing.winding_signs(records.stack) == instancing.winding_signs([record[1] for record in records])
    assert -1 in instancing.winding_signs(records.stack), 'the field has mirrored shapes'


def test_a_moving_camera_hands_each_group_the_rows_of_its_members(seen, monkeypatch):
    context, made = seen
    handed = []
    real = instancing.instance_matrices

    def recording(records, *args, **named):
        handed.append((records, named.get('stack')))
        return real(records, *args, **named)
    monkeypatch.setattr(instancing, 'instance_matrices', recording)
    for x in (0.2, 0.6):
        _move(context, x)
    assert handed
    for records, stack in handed:
        assert stack is not None
        assert np.array_equal(stack, np.array([record[1] for record in records], dtype='f'))


def test_a_group_read_from_the_stack_draws_as_the_stacked_list_does(scene_context, monkeypatch):
    def frame(use_stack):
        real = instancing.instance_matrices

        def dropping(records, *args, **named):
            named.pop('stack', None)
            return real(records, *args, **named)
        if not use_stack:
            monkeypatch.setattr(instancing, 'instance_matrices', dropping)
        try:
            with scene_context(_sphere_field(mirrored=True), size=(96, 96), ibl='off', shadows=False) as context:
                for x in (0.0, 0.3, 0.6):
                    _move(context, x)
                from OpenGLContext.testing.scenes import drawn_image
                return drawn_image(context)
        finally:
            monkeypatch.undo()
    assert np.array_equal(frame(True), frame(False))


def test_the_stack_costs_no_python_call_for_each_shape(scene_context):
    """The records' matrices are read as one array: a frame's Python calls do not follow the shape count"""
    def prepare(n):
        manager = scene_context(_sphere_field(n), size=(64, 64), ibl='off', shadows=False)
        context = manager.__enter__()
        prepare.managers.append(manager)
        for _ in range(3):
            _move(context, 0.1)
        ticks = [0]

        def work():
            import sys
            calls = [0]

            def profile(_frame, event, _argument):
                if event == 'call':
                    calls[0] += 1
            ticks[0] += 1
            context.getViewPlatform().position = (0.1 + 0.01 * ticks[0], 0.3, 4)
            sys.setprofile(profile)
            try:
                context.OnDraw(force=1)
            finally:
                sys.setprofile(None)
            return calls[0]
        return work
    prepare.managers = []
    try:
        check_scaling(prepare, n=20, most=2.0, measure='count')
    finally:
        for manager in reversed(prepare.managers):
            manager.__exit__(None, None, None)


# -- what a frame that keeps the same shapes makes again ---------------------------------------

def _fingerprint(records):
    """What a record set holds other than its modelviews"""
    return (tuple(records.rows.tolist()), tuple(records.blended.tolist()), tuple(id(record[5]) for record in records),
            tuple(record[0][0] for record in records))


def test_a_frame_that_keeps_the_same_shapes_reads_their_layout_from_the_frame_before(seen):
    context, made = seen
    _move(context, 0.10)
    _move(context, 0.15)
    owner = made.owner
    held = list(owner._layoutMemo.values())  # noqa: SLF001 the memo is what is held
    assert len(held) == 1
    _move(context, 0.20)
    assert all(one is other for one, other in zip(owner._layoutMemo.values(), held))  # noqa: SLF001 as above
    held = held[0]
    assert made[-1].rows is held.rows


def test_the_layout_follows_every_input_it_is_made_from(seen):
    context, made = seen
    scene = made
    glass = [node for node in scene.nodes if isinstance(node, basenodes.Transform)
             and type(node.children[0].geometry).__name__ == 'Box'][0].children[0]
    balls = [node for node in scene.nodes if isinstance(node, basenodes.Transform)
             and type(node.children[0].geometry).__name__ == 'Sphere']
    owner = made.owner

    where = {'x': 0.2}

    def ask():
        _move(context, where['x'])
        return _fingerprint(made[-1])

    def fresh():
        owner._layoutMemo = None  # noqa: SLF001 a frame made without the memo
        owner._recordMemo = None  # noqa: SLF001 as above
        _move(context, where['x'])
        return _fingerprint(made[-1])

    check_memo_inputs(ask, [
        ('transparency', lambda: setattr(glass.appearance.material, 'transparency', 0.0)),
        ('a shape moved out of the view', lambda: setattr(balls[0], 'translation', (400, 0, -8))),
        ('a shape moved into the view', lambda: setattr(balls[0], 'translation', (0, 0, -8))),
        ('the camera moved so the frustum keeps fewer', lambda: where.update(x=7.0)),
    ], fresh=fresh)


def test_the_opaque_order_follows_the_depths_as_the_camera_passes_shapes(seen):
    context, made = seen
    owner = made.owner
    from OpenGLContext.passes._flat import opaqueDrawOrder

    def order():
        records = made[-1]
        found = owner._orderedByColumns(records, None)  # noqa: SLF001 the order is what is compared
        return tuple(at for at, _record in found)

    def fresh():
        records = made[-1]
        return tuple(at for at, _record in opaqueDrawOrder(
            [(at, record) for at, record in enumerate(records) if not record[0][0]], None))

    positions = [(0.0, 0.3, 4), (0.0, 0.3, -5), (3.0, 0.3, -8.5), (-3.0, 2.0, -6)]
    for position in positions:
        context.getViewPlatform().position = position
        context.OnDraw(force=1)
        assert order() == fresh()


def test_the_opaque_order_follows_the_records_it_is_asked_to_leave_out(seen):
    context, made = seen
    owner = made.owner
    from OpenGLContext.passes._flat import opaqueDrawOrder
    _move(context, 0.2)
    records = made[-1]
    for skip in (None, {0, 3}, None, {1}):
        found = owner._orderedByColumns(records, skip)  # noqa: SLF001 the order is what is compared
        wanted = opaqueDrawOrder([(at, record) for at, record in enumerate(records)
                                  if not record[0][0] and not (skip and at in skip)], None)
        assert [at for at, _record in found] == [at for at, _record in wanted]
