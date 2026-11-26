"""How many Python function calls one more opaque shape adds to a frame.

A frame of hundreds of shapes pays its Python for each of them, so what a shape costs is held to a
number of calls, which is the same on every machine where a time is not. The number is the difference
between a frame of 160 shapes and one of 40, over the 120 shapes between them: the fixed cost of the
frame, the shadows and the overlay, cancels. Calls made by the import machinery are not counted: PySide6
answers each ``import`` statement with Python of its own, in a process that has imported it.

Three kinds of frame are held: a camera that stays where it was, one that has moved since the frame
before (the walk, the order and the records are made again), and one whose shapes are drawn through
``Shape.Render`` for want of a record. A grid or a particle emitter in the scene, which have no appearance and no
geometry, add nothing to the shapes' cost.
"""
import builtins
import sys

import pytest

from OpenGLContext.multiview.grid import Grid
from OpenGLContext.passes import renderpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.particles import ParticleEmitter
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import scene_context
from tests.unit.test_depth_prepass import _quad

ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0', 'OPENGLCONTEXT_INSTANCING': '0'}

#: Calls one more shape adds, by what the frame is. The counts are 25, 32 and 53; the budgets are about
#: a seventh above them, and a change that puts a per-shape question back into a frame is more than that.
STILL_BUDGET = 29
MOVING_BUDGET = 37
RENDER_BUDGET = 62

#: Where the import machinery runs Python: importlib's own frames, and PySide6's hook on ``import``
#: that every program holding it has. The calls made there are the machine's, not the frame's.
IMPORT_SYSTEM = ('<frozen importlib', 'shibokensupport')


@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _scene(count, extra, looks=3):
    appearances = [Appearance(material=PhysicalMaterial(baseColor=(0.2 + 0.3 * i, 0.6, 0.3))) for i in range(looks)]
    shapes = [basenodes.Shape(geometry=_quad(x=-2.4 + 4.8 * i / count, half=2.4 / count), appearance=appearances[i % looks])
              for i in range(count)]
    return [*(extra() if extra else []), *shapes]


def _grid():
    return [Grid()]


def _emitter():
    """An emitter that released its particles when it started and emits no more

    A frame makes particles in Python where the time since the frame before is long enough for one, so an
    emitter with a rate adds the calls of an emission to one of the two frames a count is the difference of.
    """
    return [ParticleEmitter(rate=0.0, burst=40, lifetime=30.0, speed=1.0, size=0.05)]


def _calls_in_a_frame(count, extra=None, moving=False, records=True):
    """The Python function calls of one frame of ``count`` shapes"""
    calls = 0

    def counting(frame, event, _argument):
        nonlocal calls
        if event == 'call' and not frame.f_code.co_filename.startswith(IMPORT_SYSTEM):
            calls += 1

    environment = {**ENVIRONMENT, 'OPENGLCONTEXT_SHAPE_RECORDS': '1' if records else '0'}
    with scene_context(_scene(count, extra), size=(96, 96), environment=environment, shadows=False) as context:
        for step in range(5):
            if moving:
                context.platform.setPosition((0.01 * step, 0.0, 4.0))
            context.OnDraw(force=1)
        if moving:
            context.platform.setPosition((0.07, 0.0, 4.0))
        sys.setprofile(counting)
        try:
            context.OnDraw(force=1)
        finally:
            sys.setprofile(None)
        assert renderpass.FLAT.stats.opaque >= count - 8
        return calls, renderpass.FLAT.stats.opaque


def _imports_in_a_frame(count, monkeypatch, extra=None, moving=False, records=True):
    """The ``import`` statements one frame of ``count`` shapes runs"""
    imports = 0
    real_import = builtins.__import__

    def counting(*arguments, **named):
        nonlocal imports
        imports += 1
        return real_import(*arguments, **named)

    environment = {**ENVIRONMENT, 'OPENGLCONTEXT_SHAPE_RECORDS': '1' if records else '0'}
    with scene_context(_scene(count, extra), size=(96, 96), environment=environment, shadows=False) as context:
        for step in range(5):
            if moving:
                context.platform.setPosition((0.01 * step, 0.0, 4.0))
            context.OnDraw(force=1)
        if moving:
            context.platform.setPosition((0.07, 0.0, 4.0))
        with monkeypatch.context() as patch:
            patch.setattr(builtins, '__import__', counting)
            context.OnDraw(force=1)
    return imports


def _per_shape(**kind):
    (few, shown_few), (many, shown_many) = _calls_in_a_frame(40, **kind), _calls_in_a_frame(160, **kind)
    return (many - few) / (shown_many - shown_few)


EXTRAS = [None, _grid, _emitter]


@pytest.mark.parametrize('extra', EXTRAS, ids=['alone', 'with a grid', 'with an emitter'])
def test_a_shape_adds_few_python_calls_to_a_frame_the_camera_did_not_move_in(core, extra):
    assert _per_shape(extra=extra) <= STILL_BUDGET


@pytest.mark.parametrize('extra', EXTRAS, ids=['alone', 'with a grid', 'with an emitter'])
def test_a_shape_adds_few_python_calls_to_a_frame_the_camera_moved_in(core, extra):
    assert _per_shape(moving=True, extra=extra) <= MOVING_BUDGET


def test_a_shape_drawn_through_shape_render_adds_few_python_calls_to_a_frame(core):
    assert _per_shape(records=False) <= RENDER_BUDGET


@pytest.mark.parametrize('kind', [{}, {'moving': True}, {'records': False}], ids=['still', 'moved', 'Shape.Render'])
def test_a_shape_runs_no_import_statement_in_a_frame(core, monkeypatch, kind):
    """A program that imports PySide6 has every ``import`` statement answered by Python code of PySide6's.

    An ``import`` in a function a shape runs costs 5 Python calls there, so each shape would add one
    for each such statement. A frame of the shapes the camera moved past makes a few shapes' records
    again, and those answer some imports, which are not one a shape.
    """
    few, many = _imports_in_a_frame(40, monkeypatch, **kind), _imports_in_a_frame(160, monkeypatch, **kind)
    assert (many - few) / 120 < 0.5
