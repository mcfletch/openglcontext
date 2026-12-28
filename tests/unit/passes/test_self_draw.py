"""Shapes whose geometry draws itself (point sets, line sets) are drawn from the record of what they set and draw.

The record (:mod:`OpenGLContext.passes.selfdraw`) is held while nothing it was made from changes and
replayed by the lit pass. These tests hold it to the picture ``Shape.Render`` draws, to every input it is
made from, to what a still frame asks of GL and to what a shape costs.
"""

import gc

import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.passes import shapedraw, shapestate
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.shape import Shape
from OpenGLContext.testing.memo import check_memo_inputs
from OpenGLContext.testing.scaling import check_scaling, python_calls
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.testing.stillframe import counting_gl
from tests.helpers.frame_costs import counting

pytestmark = pytest.mark.needs_api('gl')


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
    context.contextDefinition.drawing.shapeRecords = records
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
        context.contextDefinition.drawing.shapeRecords = False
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


@pytest.fixture(autouse=True)
def pinned_cascades(monkeypatch):
    """The number of shadow cascades follows the frame rate unless it is pinned, and each costs Python calls"""
    monkeypatch.setenv('OPENGLCONTEXT_SHADOW_CASCADES', '2')
    renderoptions.reset_env_cache()


def _steady_frame_calls(context):
    """How many Python functions a frame drawn after one that changed nothing calls

    Cache holders that drop or clear move :func:`~OpenGLContext.passes.shapestate.generation`, and the
    garbage collector drops them wherever an earlier test's objects happen to be collected, in the
    middle of this test among them. The next frame then makes the state of every shape again, which
    is a cost of that change and not of a shape in a still frame. The memos of the shadow plan also age out
    on frames of their own. The count is that of two frames one after the other that agree, with the
    generation unmoved.
    """
    last = None
    for _ in range(12):
        context.OnDraw(force=1)
        gc.collect()
        stamp = shapestate.generation()
        # A collection inside the counted frame runs weakref callbacks, which are calls too.
        gc.disable()
        try:
            calls = python_calls(lambda: context.OnDraw(force=1))
        finally:
            gc.enable()
        if shapestate.generation() != stamp:
            last = None
        elif calls == last:
            return calls
        else:
            last = calls
    raise AssertionError('no two of twelve still frames made the same calls')


def test_a_reading_of_a_frame_is_not_one_that_follows_a_change_to_the_shapes_state():
    with scene_context(_field(20), size=(96, 96), instancing=False) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        still = _steady_frame_calls(context)
        shapestate._moved()  # noqa: SLF001 what the collection of another holder does
        assert _steady_frame_calls(context) == still


def test_a_point_or_line_set_costs_a_bounded_number_of_python_calls_a_frame():
    sizes = {}

    def prepare(n):
        context_manager = scene_context(_field(n), size=(96, 96), instancing=False)
        context = context_manager.__enter__()
        prepare.managers.append(context_manager)
        for _ in range(3):
            context.OnDraw(force=1)

        def work():
            sizes[n] = _steady_frame_calls(context)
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


# -- text ------------------------------------------------------------------------------

def _text(strings, x, y, size=0.4, screen=False, **style):
    fonts = basenodes.ScreenFontStyle(pointSize=size, **style) if screen else basenodes.FontStyle(size=size, **style)
    return _placed(x, y, -3, basenodes.Shape(
        geometry=basenodes.Text(string=list(strings), fontStyle=fonts),
        appearance=_look((1.0, 0.9, 0.3), emissiveColor=(0.1, 0.1, 0.05))))


def _labels(screen=True):
    """Texts of several styles between meshes, in view, and a screen-space one the record leaves to ``Text.render``"""
    found = [
        basenodes.DirectionalLight(direction=(-0.4, -1, -0.5)),
        _placed(-1.2, -0.9, -3, basenodes.Shape(geometry=basenodes.Sphere(radius=0.3), appearance=_look((0.8, 0.2, 0.1)))),
        _text(['plain', 'two lines'], -1.5, 0.9),
        _text(['centred', 'and wider'], 0.0, 0.9, justify=['MIDDLE', 'MIDDLE']),
        _text(['right'], 1.5, 0.9, justify=['END']),
        _text(['spaced', 'lines'], -1.5, -0.2, spacing=1.6),
        _text(['large'], 0.2, -0.2, size=0.8),
        _text(['bold'], 1.4, -0.2, style='BOLD'),
        _text(['italic'], 1.4, -0.7, style='ITALIC'),
        _placed(0.8, -0.9, -3, basenodes.Shape(geometry=basenodes.Box(size=(0.4, 0.4, 0.4)), appearance=_look((0.1, 0.4, 0.9)))),
    ]
    if screen:
        found.append(_text(['screen'], -0.5, -0.9, size=12, screen=True))
    return found


def test_every_style_of_text_is_drawn_as_it_is_without_records():
    with scene_context(_labels(), size=(200, 150), instancing=False) as context:
        slow = _frame(context, False)
        fast = _frame(context, True)
    assert slow.std() > 5
    assert np.array_equal(slow, fast)


def test_text_is_not_drawn_through_shape_render_transparent(monkeypatch):
    with scene_context(_labels(), size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
        asked = counting(monkeypatch, Shape, 'RenderTransparent')
        context.OnDraw(force=1)
        assert len(asked) == 1       # the screen-space text
        context.contextDefinition.drawing.shapeRecords = False
        context.OnDraw(force=1)
        assert len(asked) == 1 + 8


def test_the_layout_of_a_text_is_kept_while_nothing_it_was_made_from_changes(monkeypatch):
    from OpenGLContext.scenegraph.text import pillowfont
    with scene_context(_labels(screen=False), size=(256, 256), instancing=False) as context:
        platform = context.getViewPlatform()
        platform.position = (0.0, 0.0, 4.0)
        for _ in range(3):
            context.OnDraw(force=1)
        laid = counting(monkeypatch, pillowfont.PillowTextFont, 'layout')
        placed = counting(monkeypatch, pillowfont.TextAtlas, 'snippet')
        context.OnDraw(force=1)
        assert not laid and not placed
        platform.position = (0.0, 0.0, 12.0)         # far enough that the pixel em steps down
        context.OnDraw(force=1)
        assert laid and placed
        laid.clear()
        context.OnDraw(force=1)
        assert not laid


def test_the_record_follows_every_input_of_a_text():
    fonts = basenodes.FontStyle(size=0.4)
    text = basenodes.Text(string=['one', 'two'], fontStyle=fonts)
    look = _look((1.0, 0.9, 0.3))
    shape = basenodes.Shape(geometry=text, appearance=look)
    with scene_context([_placed(-1.0, 0, -3, shape)], size=(120, 96), instancing=False) as context:
        context.OnDraw(force=1)
        edits = {
            'text.string': lambda: setattr(text, 'string', ['three', 'four', 'five']),
            'fontStyle.size': lambda: setattr(fonts, 'size', 0.7),
            'fontStyle.justify': lambda: setattr(fonts, 'justify', ['MIDDLE', 'MIDDLE']),
            'fontStyle.spacing': lambda: setattr(fonts, 'spacing', 2.0),
            'fontStyle.topToBottom': lambda: setattr(fonts, 'topToBottom', False),
            'fontStyle.style': lambda: setattr(fonts, 'style', 'BOLD'),
            'material.diffuseColor': lambda: setattr(look.material, 'diffuseColor', (0.1, 0.2, 1.0)),
            'material.transparency': lambda: setattr(look.material, 'transparency', 0.5),
            'text.fontStyle': lambda: setattr(text, 'fontStyle', basenodes.FontStyle(size=0.3, style='ITALIC')),
            'shape.geometry': lambda: setattr(shape, 'geometry', basenodes.Text(string=['new'])),
        }

        def answer(records):
            def ask():
                return _frame(context, records)
            return ask

        check_memo_inputs(answer(True), edits, fresh=answer(False), same=np.array_equal)


def _legends(count):
    shapes = []
    for index in range(count):
        shapes.append(_text(['text %d' % index, 'second'], (index % 10) * 1.0 - 4.5, 2.0 - (index // 10) * 0.6, size=0.3))
    return [basenodes.DirectionalLight(direction=(-0.4, -1, -0.5))] + shapes


def test_a_text_costs_a_bounded_number_of_python_calls_a_frame():
    sizes = {}

    def prepare(n):
        context_manager = scene_context(_legends(n), size=(96, 96), instancing=False)
        context = context_manager.__enter__()
        prepare.managers.append(context_manager)
        for _ in range(3):
            context.OnDraw(force=1)

        def work():
            sizes[n] = _steady_frame_calls(context)
            return sizes[n]
        return work

    prepare.managers = []
    try:
        check_scaling(prepare, n=20, most=4.4, measure='count')
    finally:
        for manager in reversed(prepare.managers):
            manager.__exit__(None, None, None)
    per_text = (sizes[80] - sizes[20]) / 60.0
    assert per_text <= 80, 'a text costs %.1f Python calls a frame' % per_text


def test_a_still_frame_of_texts_makes_and_uploads_nothing():
    with scene_context(_legends(30), size=(96, 96), instancing=False) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        names = ('glDrawArrays', 'glBufferData', 'glGenBuffers', 'glGenVertexArrays', 'glTexSubImage2D', 'glTexImage2D')
        with counting_gl(names) as work:
            context.OnDraw(force=1)
    calls = work.calls
    assert not (calls['glBufferData'] or calls['glGenBuffers'] or calls['glGenVertexArrays']
                or calls['glTexSubImage2D'] or calls['glTexImage2D'])
    assert calls['glDrawArrays'] >= 30


# -- lifetime ----------------------------------------------------------------------------

def _streamed(kind):
    """A shape of ``kind`` under a transform of its own: what a streamed world drops when it unloads a tile"""
    if kind == 'mesh':
        return basenodes.Shape(geometry=basenodes.Sphere(radius=0.4), appearance=_look((1, 1, 1)))
    if kind == 'points':
        return basenodes.Shape(geometry=_point_set(1), appearance=_look((1, 1, 1)))
    if kind == 'lines':
        return basenodes.Shape(geometry=_line_set(2, colours=True), appearance=_look((1, 1, 1)))
    return basenodes.Shape(geometry=basenodes.Text(string=['tile'], fontStyle=basenodes.FontStyle(size=0.4)),
                           appearance=_look((1, 1, 1)))


@pytest.mark.parametrize('kind', ['mesh', 'points', 'lines', 'text'])
def test_a_shape_that_draws_itself_is_freed_when_its_tile_leaves_the_scene(kind):
    """The draw is data of a holder in the context's cache, which holds it for as long as its shape lives

    A tile's shapes are not told they were removed: the tile is taken out of the scene and the cache entries of
    everything under it have to go with the shapes.
    """
    import gc
    import weakref

    from vrml import cache

    tile = _placed(0, 0, -3, _streamed(kind))
    stays = _placed(1, 0, -3, _streamed('mesh'))
    children = [tile, stays]
    with scene_context(children, size=(96, 96), instancing=False) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        shape = tile.children[0]
        held = shapedraw.draw_of(context, shape, lambda _shape: pytest.fail('the draw was not kept'))
        assert (held.own_maker is not None) == (kind != 'mesh')
        gone, key = weakref.ref(shape), id(shape)
        context.sg.children.remove(tile)
        children.clear()
        del shape, held, tile
        for _ in range(2):
            context.OnDraw(force=1)
        gc.collect()
        assert gone() is None
        assert key not in context.cache
        assert key not in cache.CACHE


def test_the_own_states_that_are_kept_hold_numbers_and_no_node_of_the_scene():
    """The table of states outlives every scene, so a state's uniforms are values read from the nodes"""
    from OpenGLContext.passes import selfdraw

    def plain(value):
        if isinstance(value, tuple):
            return all(plain(each) for each in value)
        return isinstance(value, (int, float, str))

    with scene_context(_mixed(), size=(96, 96), instancing=False) as context:
        context.OnDraw(force=1)
    assert selfdraw._STATES  # noqa: SLF001 the table under test
    assert all(plain(state.uniforms) for state in selfdraw._STATES.values())  # noqa: SLF001 as above
