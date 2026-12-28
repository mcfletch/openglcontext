"""Which shapes one draw can serve for several views, and how they are grouped.

``FlatPass.sharesDraw`` decides per record whether a single draw, sent to
every view that sees the shape, draws it as each view alone would;
``sharedRecords`` collects those records across the views and groups them by
the set of views each reaches. Both are Python over the frame's records, with
no GL.
"""
import numpy as np
import pytest

from OpenGLContext.multiview.strategy import ViewFrame
from OpenGLContext.multiview.views import View, ViewStyle
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.reflector import PlanarReflector
from OpenGLContext.scenegraph.text.text import Text


def _shape(appearance=None, geometry=None):
    return basenodes.Shape(geometry=geometry or basenodes.Sphere(radius=1.0),
                           appearance=appearance or basenodes.Appearance(
                               material=PhysicalMaterial()))


#: One path per shape, as a frame's walk hands every view the same one.
_PATHS: dict = {}


def _record(shape, transparent=False, x=0.0):
    world = np.identity(4, 'f')
    world[3, 0] = x
    path = _PATHS.setdefault(id(shape), [shape])
    return ((transparent, [], 0.0), world, world, None, path, shape)


@pytest.fixture
def passing():
    return FlatPass.__new__(FlatPass)


class TestOneDrawForEveryView:
    def test_an_opaque_shape_of_shared_geometry_shares(self, passing):
        assert passing.sharesDraw(_record(_shape()))

    def test_a_transparent_shape_is_sorted_per_view(self, passing):
        assert not passing.sharesDraw(_record(_shape(), transparent=True))

    def test_geometry_that_does_not_say_so_is_drawn_per_view(self, passing):
        assert not passing.sharesDraw(_record(_shape(geometry=Text(string=['a']))))

    def test_a_mirror_reads_a_reflection_per_view(self, passing):
        material = PhysicalMaterial(reflector=PlanarReflector())
        assert not passing.sharesDraw(_record(_shape(basenodes.Appearance(material=material))))

    def test_an_appearance_with_its_own_program_is_drawn_per_view(self, passing):
        shader = basenodes.Shader(objects=[])
        assert shader.bringsProgram
        assert not passing.sharesDraw(_record(_shape(shader)))

    @pytest.mark.parametrize('field, value', [('transmission', 0.5),
                                              ('octahedralViews', 8)])
    def test_glass_and_impostors_are_drawn_per_view(self, passing, field, value):
        material = PhysicalMaterial(**{field: value})
        assert not passing.sharesDraw(_record(_shape(basenodes.Appearance(material=material))))

    def test_a_set_that_culls_its_own_copies_is_drawn_per_view(self, passing):
        shape = _shape()
        shape.visiblePlacements = lambda *_args, **_named: None
        assert not passing.sharesDraw(_record(shape))


def _frame(x, wireframe=False):
    modelview = np.identity(4, 'f')
    modelview[3, 0] = -x
    view = View(name='at %s' % x, style=ViewStyle(wireframe=wireframe))
    return ViewFrame(view, None, (0, 0, 10, 10), modelview, np.identity(4, 'f'),
                     modelview, None)


class TestTheSharedRecords:
    def test_each_is_grouped_by_the_views_that_see_it(self, passing):
        both, left, right = _shape(), _shape(), _shape()
        first, second = _frame(0.0), _frame(5.0)
        first.toRender = [_record(both), _record(left)]
        second.toRender = [_record(both), _record(right)]
        groups = passing.sharedRecords([first, second], first)
        drawn = {mask: [record[5] for record in records]
                 for mask, records in groups.items()}
        assert drawn == {0b11: [both], 0b01: [left], 0b10: [right]}

    def test_each_is_placed_in_the_reference_views_eye_space(self, passing):
        shape = _shape()
        first, second = _frame(0.0), _frame(5.0)
        second.toRender = [_record(shape, x=2.0)]
        (record,) = passing.sharedRecords([first, second], second)[0b10]
        assert record[1][3, 0] == pytest.approx(-3.0)

    def test_a_wireframe_view_takes_no_part(self, passing):
        shape = _shape()
        solid, wire = _frame(0.0), _frame(5.0, wireframe=True)
        solid.toRender = wire.toRender = [_record(shape)]
        assert list(passing.sharedRecords([solid, wire], solid)) == [0b01]

    def test_whether_a_shape_shares_is_asked_once_however_many_views_see_it(self, passing, monkeypatch):
        shared, alone = _shape(), _shape()
        frames = [_frame(float(x)) for x in range(16)]
        for frame in frames:
            frame.toRender = [_record(shared), _record(alone, transparent=True)]
        asked = []
        answer = passing.sharesDraw
        monkeypatch.setattr(passing, 'sharesDraw', lambda record: asked.append(record[5]) or answer(record))
        groups = passing.sharedRecords(frames, frames[0])
        assert [record[5] for record in groups[(1 << 16) - 1]] == [shared]
        assert sorted(map(id, asked)) == sorted([id(shared), id(alone)])

    def test_nothing_that_shares_is_no_group(self, passing):
        frame = _frame(0.0)
        frame.toRender = [_record(_shape(), transparent=True)]
        assert passing.sharedRecords([frame], frame) == {}


class _GivenUp:
    """A program whose programs for shared views give up ``parts``"""

    def __init__(self, *parts):
        self.parts = frozenset(parts)

    def shares_needs(self, needs):
        return not needs & self.parts


def _layered_shape():
    texture = basenodes.MultiTexture(texture=[basenodes.ImageTexture(), basenodes.ImageTexture()])
    return _shape(basenodes.Appearance(material=PhysicalMaterial(), texture=texture))


class TestThePartsOfTheSharedPrograms:
    def test_a_shape_needing_a_part_they_give_up_is_drawn_per_view(self, passing):
        from OpenGLContext.passes import shaderfeatures  # noqa: PLC0415 beside its use
        shape = _layered_shape()
        assert 'texture-layers' in shaderfeatures.shape_needs(shape)
        passing.shader_program = _GivenUp('texture-layers')
        assert not passing.sharesDraw(_record(shape))
        assert passing.sharesDraw(_record(_shape()))

    def test_a_shape_needing_only_what_they_hold_shares(self, passing):
        passing.shader_program = _GivenUp('volume-scatter')
        assert passing.sharesDraw(_record(_layered_shape()))


@pytest.mark.parametrize('budget', [32, 64])
def test_the_programs_for_shared_views_hold_the_frames_parts_before_a_shapes(gl_context, budget):
    """The grid and the zones' probes light every shape of a frame; texture layers and volume scatter only those that have them."""
    from OpenGLContext.passes import probegridpass  # noqa: PLC0415 GL
    from OpenGLContext.passes.pbrpass import PBRShaderProgram  # noqa: PLC0415 GL
    program = PBRShaderProgram.__new__(PBRShaderProgram)
    program.automatic, program.texture_budget = True, budget
    program.shadow_cube_array, program._shared = True, None
    every = program._lit_parts(None)
    parts = program._shared_parts()
    if probegridpass.units_available():
        assert parts.probe_grid_supported and parts.zone_probes_supported
    if every.probe_grid_supported:
        assert parts == every and program._given_up == frozenset()
    else:
        assert program._given_up and program._given_up <= frozenset(PBRShaderProgram.SHAPE_PARTS)
        assert program.shares_needs(frozenset({'clearcoat'}))
        assert not program.shares_needs(program._given_up)
