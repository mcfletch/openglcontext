"""Shapes whose geometry draws itself (point sets, line sets) are drawn from the record of what they set and draw.

The record (:mod:`OpenGLContext.passes.selfdraw`) is held while nothing it was made from changes and
replayed by the lit pass. These tests hold it to the picture ``Shape.Render`` draws, to every input it is
made from, to what a still frame asks of GL and to what a shape costs.
"""
import sys

import numpy as np
import pytest

from OpenGLContext.passes import shapedraw
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.shape import Shape
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.testing.stillframe import counting_gl
from tests.unit.frame_costs import counting


@pytest.fixture(autouse=True)
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _look(colour, **fields):
    return basenodes.Appearance(material=basenodes.Material(diffuseColor=colour, **fields))


def _placed(x, y, z, shape):
    return basenodes.Transform(translation=(x, y, z), children=[shape])


def _point_set(seed, count=60, colours=True, size=5.0):
    rng = np.random.default_rng(seed)
    points = rng.uniform(-0.45, 0.45, (count, 3))
    color = basenodes.Color(color=rng.uniform(0.2, 1, (count, 3)).tolist()) if colours else None
    return basenodes.PointSet(coord=basenodes.Coordinate(point=points.tolist()), color=color, size=size)


def _line_set(seed, polylines=4, colours=False):
    rng = np.random.default_rng(seed)
    points = rng.uniform(-0.5, 0.5, (polylines * 3, 3))
    indices = []
    for line in range(polylines):
        indices += [line * 3, line * 3 + 1, line * 3 + 2, -1]
    color = basenodes.Color(color=rng.uniform(0.2, 1, (polylines * 3, 3)).tolist()) if colours else None
    return basenodes.IndexedLineSet(coord=basenodes.Coordinate(point=points.tolist()), coordIndex=indices,
                                    color=color)


def _mixed():
    """Every kind of point and line set the record takes among meshes it draws too, in view"""
    wide = _look((0.9, 0.9, 0.2), emissiveColor=(0.9, 0.9, 0.2))
    wide.lineProperties = basenodes.LineProperties(linewidthScaleFactor=4.0, applied=True)
    sized = _look((1, 1, 1), emissiveColor=(0.3, 1, 0.3))
    sized.pointProperties = basenodes.PointProperties(pointSizeScaleFactor=9.0)
    placed = [
        (basenodes.Sphere(radius=0.4), _look((0.9, 0.2, 0.1))),
        (_point_set(1), _look((1, 1, 1))),
        (_line_set(2, colours=True), _look((1, 1, 1))),
        (basenodes.Box(size=(0.7, 0.7, 0.7)), _look((0.2, 0.3, 0.9))),
        (_point_set(3, colours=False), _look((1, 0.5, 0.2), emissiveColor=(1, 0.5, 0.2))),
        (_line_set(4), _look((0.2, 0.9, 0.9), emissiveColor=(0.2, 0.9, 0.9))),
        (_point_set(5), sized),
        (_line_set(6), wide),
        (basenodes.Sphere(radius=0.4), _look((0.1, 0.8, 0.2))),
        (_line_set(7), _look((1, 1, 1), emissiveColor=(1, 1, 1), transparency=0.5)),
        (_point_set(8, colours=False), None),
        (_line_set(9, colours=True), None),
    ]
    kids = [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5), intensity=1.4)]
    for index, (geometry, appearance) in enumerate(placed):
        kids.append(_placed((index % 4) * 1.3 - 2.0, 1.2 - (index // 4) * 1.2, -6 - (index % 3), basenodes.Shape(
            geometry=geometry, appearance=appearance)))
    return kids


def _frame(context, records):
    context.contextDefinition.shapeRecords = records
    for _ in range(2):
        context.OnDraw(force=1)
    return drawn_image(context)


def test_every_kind_of_point_and_line_set_is_drawn_as_it_is_without_records():
    with scene_context(_mixed(), size=(160, 120), instancing=False) as context:
        slow = _frame(context, False)
        fast = _frame(context, True)
    assert slow.std() > 5
    assert np.array_equal(slow, fast)


def test_point_and_line_sets_are_not_drawn_through_shape_render(monkeypatch):
    shapes = [_placed(index * 1.2 - 3, 0, -6, basenodes.Shape(
        geometry=(_point_set(index) if index % 2 else _line_set(index)),
        appearance=_look((1, 1, 1), emissiveColor=(0.9, 0.9, 0.2)))) for index in range(6)]
    with scene_context(shapes, size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        asked = counting(monkeypatch, Shape, 'Render')
        context.OnDraw(force=1)
        assert not asked
        context.contextDefinition.shapeRecords = False
        context.OnDraw(force=1)
        assert len(asked) == 6


def test_the_record_follows_every_input_it_is_made_from():
    points = _point_set(1, colours=True)
    lines = _line_set(2, colours=True)
    look = _look((1, 1, 1), emissiveColor=(0.9, 0.9, 0.2))
    plain = _look((1, 1, 1), emissiveColor=(0.2, 0.9, 0.9))
    shape = basenodes.Shape(geometry=points, appearance=look)
    line_shape = basenodes.Shape(geometry=lines, appearance=plain)
    scene = [_placed(-0.6, 0, -3, shape), _placed(0.6, 0, -3, line_shape)]
    with scene_context(scene, size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        edits = {
            'points.coord': lambda: setattr(points.coord, 'point', (points.coord.point * 0.5).tolist()),
            'points.color': lambda: setattr(points.color, 'color', [(0.0, 0.0, 1.0)] * len(points.coord.point)),
            'points.size': lambda: setattr(points, 'size', 12.0),
            'points.color removed': lambda: setattr(points, 'color', None),
            'appearance.pointProperties': lambda: setattr(look, 'pointProperties', basenodes.PointProperties(
                pointSizeScaleFactor=2.0)),
            'material.emissiveColor': lambda: setattr(look.material, 'emissiveColor', (0.1, 0.1, 1.0)),
            'lines.coord': lambda: setattr(lines.coord, 'point', (lines.coord.point[::-1] * 0.5).tolist()),
            'lines.coordIndex': lambda: setattr(lines, 'coordIndex', [0, 1, 2, -1]),
            'lines.color': lambda: setattr(lines.color, 'color', [(1.0, 0.0, 0.0)] * len(lines.coord.point)),
            'lines.color removed': lambda: setattr(lines, 'color', None),
            'line material': lambda: setattr(plain.material, 'emissiveColor', (1.0, 0.1, 0.1)),
            'appearance.lineProperties': lambda: setattr(plain, 'lineProperties', basenodes.LineProperties(
                linewidthScaleFactor=5.0, applied=True)),
            'shape.geometry': lambda: setattr(shape, 'geometry', _point_set(7, colours=False)),
            'shape.appearance': lambda: setattr(shape, 'appearance', _look((1, 1, 1), emissiveColor=(1, 1, 1))),
        }

        def answer(records):
            def ask():
                return _frame(context, records)
            return ask

        check_memo_inputs(answer(True), edits, fresh=answer(False), same=np.array_equal)


def _field(count):
    shapes = []
    for index in range(count):
        geometry = _point_set(index, 30) if index % 2 else _line_set(index, 3, colours=bool(index % 4 == 0))
        shapes.append(_placed((index % 10) * 1.1 - 5, 2 - (index // 10) * 1.1, -14, basenodes.Shape(
            geometry=geometry, appearance=_look((1, 1, 1), emissiveColor=(index % 7 / 7.0, 0.7, 0.5)))))
    return [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5))] + shapes


def test_a_still_frame_makes_nothing_and_draws_each_shape_once():
    count = 40
    with scene_context(_field(count), size=(96, 96), instancing=False) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        names = ('glDrawArrays', 'glMultiDrawArrays', 'glBufferData', 'glGenBuffers', 'glGenVertexArrays',
                 'glCompileShader')
        with counting_gl(names) as work:
            context.OnDraw(force=1)
    calls = work.calls
    assert not (calls['glBufferData'] or calls['glGenBuffers'] or calls['glGenVertexArrays']
                or calls['glCompileShader'])
    # a draw each, and a range of each line set where the API has no multi-draw
    assert calls['glDrawArrays'] + calls['glMultiDrawArrays'] >= count


def _python_calls(work):
    """How many Python functions ``work`` calls"""
    count = [0]

    def profile(_frame, event, _argument):
        if event == 'call':
            count[0] += 1

    sys.setprofile(profile)
    try:
        work()
    finally:
        sys.setprofile(None)
    return count[0]


def test_a_point_or_line_set_costs_a_bounded_number_of_python_calls_a_frame():
    sizes = {}

    def prepare(n):
        context_manager = scene_context(_field(n), size=(96, 96), instancing=False)
        context = context_manager.__enter__()
        prepare.managers.append(context_manager)
        for _ in range(3):
            context.OnDraw(force=1)

        def work():
            sizes[n] = _python_calls(lambda: context.OnDraw(force=1))
            return sizes[n]
        return work

    prepare.managers = []
    try:
        check_scaling(prepare, n=20, most=4.4, measure='count')
    finally:
        for manager in reversed(prepare.managers):
            manager.__exit__(None, None, None)
    per_shape = (sizes[80] - sizes[20]) / 60.0
    assert per_shape <= 55, 'a shape costs %.1f Python calls a frame' % per_shape


def test_the_buffers_of_a_point_set_belong_to_the_context_that_drew_it():
    points, lines = _point_set(1), _line_set(2, colours=True)
    scene = [_placed(-0.6, 0, -3, basenodes.Shape(geometry=points, appearance=_look((1, 1, 1)))),
             _placed(0.6, 0, -3, basenodes.Shape(geometry=lines, appearance=_look((1, 1, 1))))]
    with scene_context(scene, size=(96, 96), instancing=False) as first:
        picture = _frame(first, True)
    with scene_context(scene, size=(96, 96), instancing=False) as second:
        assert np.array_equal(picture, _frame(second, True))
        assert shapedraw.draw_of(second, scene[0].children[0], lambda shape: None) is not None

