"""Which lit program an opaque run draws each shape with, and the switch between programs.

A selection is the pass's side of per-material programs and is made of plain objects: a
shader that answers the variant for a set of parts, and a pass that holds the memos of what
its draws have left set. The tests give it neither a context nor GL.
"""
import types

import numpy as np
import pytest

from OpenGLContext.passes._flat import FlatPass, opaqueDrawOrder
from OpenGLContext.passes.instancing import InstanceGroup
from OpenGLContext.passes.variantdraw import PASS_MEMOS, SHARED_MEMOS, STALE_MEMOS, VariantSelection
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from tests.unit.test_depth_prepass import _quad


class Variant:
    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return 'Variant(%s)' % self.name


class Shader:
    """A shader answering a variant for each set of parts, and recording what it is asked"""

    automatic = True
    program_set = 0

    def __init__(self):
        self.base = Variant('base')
        self.variant = self.base
        self.base_variant = self.base
        self.program = 1
        self.asked = []
        self.prepared = []
        self.selected = []
        self._made = {}

    def variant_for(self, needs):
        self.asked.append(needs)
        if 'clearcoat' in needs:
            return self._made.setdefault('clearcoat', Variant('clearcoat'))
        if 'sheen' in needs:
            return self._made.setdefault('sheen', Variant('sheen'))
        return self._made.setdefault('lean', Variant('lean'))

    def prepare_variants(self, variants):
        self.prepared.append(list(variants))

    def select_variant(self, variant):
        self.selected.append(variant)
        self.variant = variant
        self.program = id(variant) % 1000
        return self.program


class Owner:
    """What a pass holds of the draws it has made"""

    def __init__(self):
        for name in PASS_MEMOS + SHARED_MEMOS:
            setattr(self, name, None)
        self.castProjectors = []
        self.zonePlanner = types.SimpleNamespace(environmentZones=())


def _shape(**material):
    return basenodes.Shape(geometry=_quad(), appearance=Appearance(
        material=PhysicalMaterial(**material)))


def _record(shape, depth=0.0):
    matrix = np.identity(4)
    matrix[3, 2] = depth
    return ((False,), matrix, matrix, None, None, shape)


class TestWhenThereIsASelection:
    def test_an_automatic_program_has_one(self):
        assert VariantSelection.for_pass(Owner(), Shader(), picking=False) is not None

    def test_a_program_that_is_not_automatic_does_not(self):
        shader = Shader()
        shader.automatic = False
        assert VariantSelection.for_pass(Owner(), shader, picking=False) is None

    def test_picking_does_not(self):
        assert VariantSelection.for_pass(Owner(), Shader(), picking=True) is None

    def test_a_frame_with_projectors_does_not(self):
        owner = Owner()
        owner.castProjectors = [object()]
        assert VariantSelection.for_pass(owner, Shader(), picking=False) is None

    def test_a_frame_for_several_views_does_not(self):
        shader = Shader()
        shader.program_set = 4
        assert VariantSelection.for_pass(Owner(), shader, picking=False) is None

    def test_a_program_that_has_no_variants_does_not(self):
        assert VariantSelection.for_pass(Owner(), object(), picking=False) is None


class TestWhichVariantAShapeIsDrawnWith:
    def test_the_variant_for_what_its_material_needs(self):
        shader = Shader()
        selection = VariantSelection.for_pass(Owner(), shader, picking=False)
        plain, coated = selection.variant_of(_shape()), selection.variant_of(_shape(clearcoat=0.5))
        assert plain.name == 'lean'
        assert coated.name == 'clearcoat'

    def test_what_the_frame_adds_is_asked_with_it(self):
        owner, shader = Owner(), Shader()
        owner.zonePlanner.environmentZones = (object(),)
        VariantSelection.for_pass(owner, shader, picking=False).variant_of(_shape())
        assert shader.asked == [frozenset({'zone-probes', 'zone-loops'})]

    def test_a_set_of_parts_is_asked_once(self):
        shader = Shader()
        selection = VariantSelection.for_pass(Owner(), shader, picking=False)
        for _ in range(5):
            selection.variant_of(_shape())
        assert len(shader.asked) == 1

    def test_a_shape_drawn_with_its_own_program_has_none(self):
        class Own:
            drawsOwnProgram = True

        shape = type('Shape', (), {'geometry': Own()})()
        selection = VariantSelection.for_pass(Owner(), Shader(), picking=False)
        assert selection.variant_of(shape) is None

    def test_a_group_has_the_variant_for_every_part_any_member_needs(self):
        shader = Shader()
        selection = VariantSelection.for_pass(Owner(), shader, picking=False)
        group = InstanceGroup(None, None, None, [_record(_shape()), _record(_shape(clearcoat=0.7))])
        assert selection.variant_of_group(group).name == 'clearcoat'


class TestTheOrderGroupsShapesByProgram:
    def test_shapes_of_one_program_come_together_in_the_order_their_first_came(self):
        selection = VariantSelection.for_pass(Owner(), Shader(), picking=False)
        shapes = [_shape(), _shape(clearcoat=0.5), _shape(), _shape(clearcoat=0.5), _shape()]
        pairs = [(index, _record(shape, depth=-index)) for index, shape in enumerate(shapes)]
        ordered = opaqueDrawOrder(pairs, selection.program_key)
        assert [selection.variant_of(record[5]).name for _i, record in ordered] == [
            'lean', 'lean', 'lean', 'clearcoat', 'clearcoat']

    def test_without_a_program_the_order_is_the_materials(self):
        plain, coated = _shape(), _shape(clearcoat=0.5)
        shapes = [plain, coated, plain, coated]
        pairs = [(index, _record(shape)) for index, shape in enumerate(shapes)]
        assert [index for index, _record_ in opaqueDrawOrder(pairs)] == [0, 2, 1, 3]

    def test_the_singles_left_by_batching_are_grouped_too(self):
        selection = VariantSelection.for_pass(Owner(), Shader(), picking=False)
        shapes = [_shape(), _shape(clearcoat=0.5), _shape()]
        singles = [(None, _record(shape)) for shape in shapes]
        assert [selection.variant_of(record[5]).name for _i, record in selection.ordered(singles)] == [
            'lean', 'lean', 'clearcoat']

    def test_instanced_groups_are_grouped_by_program(self):
        selection = VariantSelection.for_pass(Owner(), Shader(), picking=False)
        lean, coated = _record(_shape()), _record(_shape(clearcoat=0.5))
        groups = [InstanceGroup(None, None, None, [member]) for member in (lean, coated, lean)]
        found = selection.grouped(groups)
        assert [selection.variant_of_group(group).name for group in found] == ['lean', 'lean', 'clearcoat']


class TestTheSwitch:
    @staticmethod
    def begun():
        owner, shader = Owner(), Shader()
        selection = VariantSelection.for_pass(owner, shader, picking=False)
        lean = selection.variant_of(_shape())
        coated = selection.variant_of(_shape(clearcoat=0.5))
        selection.begin()
        return owner, shader, selection, lean, coated

    def test_the_variants_in_use_are_given_the_frames_state_once(self):
        _owner, shader, selection, lean, coated = self.begun()
        selection.begin()
        assert shader.prepared == [[lean, coated]]

    def test_selecting_the_program_in_use_changes_nothing(self):
        _owner, shader, selection, _lean, _coated = self.begun()
        selection.select(shader.base)
        assert shader.selected == []

    def test_a_shape_with_no_variant_leaves_the_program_in_use(self):
        _owner, shader, selection, lean, _coated = self.begun()
        selection.select(lean)
        assert selection.select(None) == shader.program
        assert shader.selected == [lean]

    def test_a_program_entered_for_the_first_time_starts_from_the_memos_the_run_started_with(self):
        owner, _shader, selection, lean, coated = self.begun()
        owner._zoneApplied = 'zone'
        selection.select(lean)
        owner._zoneApplied = 'inner'
        selection.select(coated)
        assert owner._zoneApplied is None

    def test_a_program_left_and_entered_again_has_its_own_memos_back(self):
        owner, _shader, selection, lean, coated = self.begun()
        selection.select(lean)
        owner._reflection_applied = 'mirror'
        selection.select(coated)
        assert owner._reflection_applied is None
        owner._zoneApplied = 'inner'
        selection.select(lean)
        assert (owner._reflection_applied, owner._zoneApplied) == ('mirror', None)

    def test_what_a_shared_block_holds_is_not_swapped_with_the_program(self):
        owner, _shader, selection, lean, coated = self.begun()
        selection.select(lean)
        owner._clipApplied = True
        owner._lightsOffApplied = 5
        owner._localFogApplied = 'fog'
        selection.select(coated)
        assert (owner._clipApplied, owner._lightsOffApplied, owner._localFogApplied) == (True, 5, 'fog')
        selection.select(lean)
        assert (owner._clipApplied, owner._lightsOffApplied, owner._localFogApplied) == (True, 5, 'fog')

    def test_finishing_puts_the_full_program_and_its_memos_back(self):
        owner, shader, selection, lean, _coated = self.begun()
        owner._reflection_applied = 'mirror'
        selection.select(lean)
        selection.finish()
        assert shader.variant is shader.base
        assert owner._reflection_applied == 'mirror'


class TestAVariantFirstAskedForAfterTheRunBegan:
    """A shape left out of batching asks for its program as it is drawn, after the run has begun."""

    @staticmethod
    def begun():
        owner, shader = Owner(), Shader()
        selection = VariantSelection.for_pass(owner, shader, picking=False)
        lean = selection.variant_of(_shape())
        selection.begin()
        return owner, shader, selection, lean

    def test_it_is_given_the_frames_state(self):
        _owner, shader, selection, lean = self.begun()
        coated = selection.variant_of(_shape(clearcoat=0.5))
        assert shader.prepared == [[lean], [coated]]

    def test_asking_again_prepares_nothing_more(self):
        _owner, shader, selection, _lean = self.begun()
        selection.variant_of(_shape(clearcoat=0.5))
        selection.variant_of(_shape(clearcoat=0.7))
        assert len(shader.prepared) == 2

    def test_its_first_draw_sets_what_the_pass_leaves_applied(self):
        """The copy holds what the full program's last draw was handed, which is not what the run started with."""
        owner, _shader, selection, lean = self.begun()
        selection.select(lean)
        coated = selection.variant_of(_shape(clearcoat=0.5))
        selection.select(coated)
        for name in PASS_MEMOS:
            assert getattr(owner, name) is STALE_MEMOS[name]

    def test_the_full_program_keeps_its_memos(self):
        owner, shader, selection, _lean = self.begun()
        selection.select(selection.variant_of(_shape(clearcoat=0.5)))
        selection.select(shader.base)
        assert owner._zoneApplied is None


class TestEveryMemoOfThePassIsKept:
    def test_the_names_are_the_ones_the_pass_sets_for_what_it_leaves_applied(self):
        kept = {name for name in dir(FlatPass)
                if name.endswith('Applied') or name.endswith('_applied')}
        assert kept == set(PASS_MEMOS) | set(SHARED_MEMOS)

    @pytest.mark.parametrize('name', PASS_MEMOS)
    def test_each_is_swapped_with_the_program(self, name):
        owner, _shader, selection, lean, coated = TestTheSwitch.begun()
        selection.select(lean)
        setattr(owner, name, 'held')
        selection.select(coated)
        assert getattr(owner, name) is None
        selection.select(lean)
        assert getattr(owner, name) == 'held'


class TestAProgramLeftDirtyMakesTheNextDrawSetItsState:
    @pytest.mark.parametrize('name', PASS_MEMOS)
    def test_the_full_programs_memo_no_longer_claims_the_state_it_did_not_set(self, name):
        owner, _shader, selection, lean, _coated = TestTheSwitch.begun()
        selection.select(lean)
        setattr(owner, name, 'applied')
        selection.finish()
        assert getattr(owner, name) is not None and getattr(owner, name) not in (False, 0)
