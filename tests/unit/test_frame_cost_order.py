"""What ordering a frame's opaque shapes asks of each shape and each appearance.

A scene shares a few appearances among many shapes, so what is asked of an
appearance is asked once for the shapes that share it, and what is asked of a
shape is asked once, however many times the order is made.
"""
import numpy as np
import pytest

from OpenGLContext.passes import renderpass
from OpenGLContext.passes._flat import opaqueDrawOrder
from OpenGLContext.passes.variantdraw import VariantSelection
from OpenGLContext.scenegraph import basenodes, rendermodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import scene_context
from tests.unit.test_depth_prepass import _quad

ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0',
               'OPENGLCONTEXT_SHADOW_CASCADES': '2'}


class _Node:
    def __init__(self, appearance):
        self.appearance = appearance


def _record(appearance, depth):
    modelview = np.zeros((4, 4), 'f')
    modelview[3, 2] = depth
    return ((False,), modelview, None, None, ('path',), _Node(appearance))


def _order(records, program=None):
    return [record for _index, record in opaqueDrawOrder(list(enumerate(records)), program)]


def _stone_and_grass():
    return Appearance(material=PhysicalMaterial()), Appearance(material=PhysicalMaterial())


# --- an appearance's modes ------------------------------------------------------

@pytest.mark.parametrize(('fields', 'expected'), [
    ({}, False), ({'blendMode': 'blend'}, True), ({'depthMode': 'depth'}, True),
    ({'blendMode': 'blend', 'depthMode': 'depth'}, True)])
def test_an_appearance_has_modes_where_it_names_a_blend_or_a_depth_mode(fields, expected):
    nodes = {'blend': rendermodes.BlendMode(), 'depth': rendermodes.DepthMode()}
    look = Appearance(**{name: nodes[kind] for name, kind in fields.items()})
    assert rendermodes.has_modes(look) is expected
    assert rendermodes.has_modes(None) is False


def test_has_modes_reads_the_two_fields_without_a_call_to_modes_of(monkeypatch):
    calls = []
    monkeypatch.setattr(rendermodes, 'modes_of', calls.append)
    rendermodes.has_modes(Appearance())
    assert not calls


def test_the_mode_memo_asks_each_appearance_once(monkeypatch):
    asked = []
    real = rendermodes.has_modes
    monkeypatch.setattr(rendermodes, 'has_modes', lambda look: asked.append(look) or real(look))
    stone, grass = _stone_and_grass()
    moded = rendermodes.mode_memo()
    assert [moded(look) for look in (stone, grass, stone, stone, grass)] == [False] * 5
    assert len(asked) == 2


# --- the order of a run of records ---------------------------------------------

def test_the_opaque_order_groups_by_appearance_nearest_first():
    stone, grass = _stone_and_grass()
    records = [_record(stone, -5), _record(grass, -2), _record(stone, -1), _record(grass, -9)]
    assert _order(records) == [records[2], records[0], records[1], records[3]]


def test_the_opaque_order_asks_each_record_its_program_once():
    stone = Appearance(material=PhysicalMaterial())
    records = [_record(stone, -depth) for depth in range(1, 9)]
    asked = []

    def program(record):
        asked.append(record)
        return 0

    _order(records, program)
    assert len(asked) == len(records)


def test_a_shape_with_a_blend_mode_is_drawn_after_the_others_in_the_order():
    plain = Appearance(material=PhysicalMaterial())
    blended = Appearance(material=PhysicalMaterial(), blendMode=rendermodes.BlendMode())
    records = [_record(blended, -1), _record(plain, -5), _record(blended, -2), _record(plain, -9)]
    assert [record[5].appearance for record in _order(records)] == [plain, plain, blended, blended]


def test_the_draw_order_asks_each_appearance_for_its_modes_once(monkeypatch):
    asked = []
    real = rendermodes.has_modes
    monkeypatch.setattr(rendermodes, 'has_modes', lambda look: asked.append(look) or real(look))
    stone, grass = _stone_and_grass()
    records = [_record(stone if depth % 2 else grass, -depth) for depth in range(1, 9)]
    _order(records)
    assert len(asked) == 2
    asked.clear()
    selection = VariantSelection.__new__(VariantSelection)
    selection.program_key = lambda record: 0
    selection.ordered(list(enumerate(records)))
    assert len(asked) == 2


def test_the_shapes_batching_leaves_are_ordered_asking_each_its_program_once():
    stone = Appearance(material=PhysicalMaterial())
    records = [_record(stone, -depth) for depth in range(1, 9)]
    asked = []
    selection = VariantSelection.__new__(VariantSelection)

    def program_key(record):
        asked.append(record)
        return len(asked) % 2

    selection.program_key = program_key
    ordered = selection.ordered(list(enumerate(records)))
    assert len(asked) == len(records)
    assert [index for index, _record in ordered] == [0, 2, 4, 6, 1, 3, 5, 7]


# --- in a frame ----------------------------------------------------------------

@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _scene(count, looks=4):
    appearances = [Appearance(material=PhysicalMaterial(baseColor=(0.2 + 0.2 * i, 0.6, 0.3))) for i in range(looks)]
    return [basenodes.Shape(geometry=_quad(x=-2.4 + 4.8 * i / count, half=2.4 / count), appearance=appearances[i % looks])
            for i in range(count)]


def _asked_in_a_moving_frame(monkeypatch, count):
    asked = []
    real = rendermodes.has_modes
    monkeypatch.setattr(rendermodes, 'has_modes', lambda look: asked.append(look) or real(look))
    with scene_context(_scene(count), size=(96, 96), environment=ENVIRONMENT, shadows=False) as context:
        for step in range(5):
            context.platform.setPosition((0.01 * step, 0.0, 4.0))
            context.OnDraw(force=1)
        asked.clear()
        context.platform.setPosition((0.07, 0.0, 4.0))
        context.OnDraw(force=1)
        assert renderpass.FLAT.stats.opaque >= count - 8
    return len(asked)


def test_a_moving_frame_asks_no_appearance_for_its_modes_again_for_each_shape(core, monkeypatch):
    few, many = _asked_in_a_moving_frame(monkeypatch, 40), _asked_in_a_moving_frame(monkeypatch, 160)
    # The scene has four looks, each asked once by each of the three stages that order the shapes, whatever the number of shapes.
    assert max(few, many) <= 12, (few, many)


# --- the order of a frame's draws, kept while the shapes are the same ----------------

def _ordered_in_frames(monkeypatch, moves):
    """How many times each of the frames after the first few asked for the opaque shapes to be ordered by program"""
    ordered = []
    real = VariantSelection.ordered
    monkeypatch.setattr(VariantSelection, 'ordered', lambda self, singles: ordered.append(len(singles)) or real(self, singles))
    counts = []
    with scene_context(_scene(24), size=(96, 96), environment=ENVIRONMENT, shadows=False) as context:
        for step in range(4):
            context.platform.setPosition((0.01 * step, 0.0, 4.0))
            context.OnDraw(force=1)
        for step in range(4, 4 + moves):
            ordered.clear()
            context.platform.setPosition((0.01 * step, 0.0, 4.0))
            context.OnDraw(force=1)
            counts.append(len(ordered))
        assert renderpass.FLAT.stats.opaque >= 16
    return counts


def test_frames_of_the_same_shapes_order_them_by_program_once(core, monkeypatch):
    assert _ordered_in_frames(monkeypatch, 3) == [0, 0, 0]


def test_a_shape_edited_between_frames_has_the_order_made_again(core, monkeypatch):
    ordered = []
    real = VariantSelection.ordered
    monkeypatch.setattr(VariantSelection, 'ordered', lambda self, singles: ordered.append(len(singles)) or real(self, singles))
    scene = _scene(24)
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT, shadows=False) as context:
        for _step in range(4):
            context.OnDraw(force=1)
        ordered.clear()
        context.OnDraw(force=1)
        assert not ordered
        scene[5].appearance.material.clearcoat = 1.0
        context.OnDraw(force=1)
        assert len(ordered) == 1
