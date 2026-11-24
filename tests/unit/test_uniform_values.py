"""Packing values into a std140 block, and the registry of the engine's blocks.

The layout arithmetic and the byte image are plain Python, so no graphics context is opened.
"""

import numpy as np
import pytest

from OpenGLContext.render import uniforms
from OpenGLContext.render.device import UniformBlockLayout, UniformField, UniformStruct, UniformType

F = UniformType.FLOAT
V3 = UniformType.VEC3
V4 = UniformType.VEC4

LIGHT = UniformStruct((
    UniformField('position', V3),
    UniformField('range', F),
    UniformField('colour', V4),
))


def floats(values):
    return values.data.view(np.float32)


class TestStructLayout:
    def test_a_struct_aligns_to_16_and_rounds_its_size_up_to_16(self):
        layout = UniformBlockLayout.std140([
            UniformField('flag', F), UniformField('light', LIGHT), UniformField('after', F)])
        assert layout.offset('flag') == 0
        assert layout.offset('light') == 16
        assert layout.offset('after') == 48
        assert layout.size == 64

    def test_an_array_of_structs_has_the_struct_size_as_its_stride(self):
        layout = UniformBlockLayout.std140([UniformField('lights', LIGHT, count=4)])
        assert layout.stride('lights') == 32
        assert layout.size == 128

    def test_a_struct_of_a_vec3_and_a_float_packs_the_float_into_the_vec3_slot(self):
        small = UniformStruct((UniformField('a', V3), UniformField('b', F)))
        layout = UniformBlockLayout.std140([UniformField('s', small, count=2)])
        assert layout.stride('s') == 16
        assert layout.slot('s[1].b').offset == 28

    def test_a_struct_holds_a_struct(self):
        inner = UniformStruct((UniformField('v', UniformType.VEC2),))
        outer = UniformStruct((UniformField('x', F), UniformField('inner', inner, count=2)))
        layout = UniformBlockLayout.std140([UniformField('o', outer)])
        assert layout.slot('o.inner[1].v').offset == 16 + 16
        assert layout.size == 48

    def test_a_struct_with_no_members_is_refused(self):
        with pytest.raises(ValueError, match='no members'):
            UniformStruct(())


class TestAnArrayOfOneElement:
    """``count=1`` is a single value; ``array=True`` with ``count=1`` is a GLSL array of one element."""

    def test_an_array_of_one_scalar_has_the_array_stride(self):
        layout = UniformBlockLayout.std140([
            UniformField('one', F, count=1, array=True), UniformField('after', F)])
        assert layout.stride('one') == 16
        assert layout.offset('after') == 16
        assert layout.slot('one') == uniforms.UniformSlot(0, F, 1, 16)
        assert layout.slot('one[0]') == uniforms.UniformSlot(0, F, 0, 0)

    def test_a_single_scalar_keeps_the_scalar_layout(self):
        layout = UniformBlockLayout.std140([UniformField('one', F), UniformField('after', F)])
        assert layout.offset('after') == 4
        assert layout.slot('one') == uniforms.UniformSlot(0, F, 0, 0)
        with pytest.raises(KeyError, match='not an array'):
            layout.slot('one[0]')

    def test_the_one_element_of_an_array_of_structs_is_reached_by_its_path(self):
        layout = UniformBlockLayout.std140([UniformField('lights', LIGHT, count=1, array=True)])
        assert layout.slot('lights[0].colour').offset == 16
        with pytest.raises(KeyError, match='array of structs'):
            layout.slot('lights.position')
        with pytest.raises(IndexError):
            layout.slot('lights[1].position')

    def test_the_declaration_has_the_brackets(self):
        layout = UniformBlockLayout.std140([UniformField('one', F, count=1, array=True), UniformField('two', F)])
        assert uniforms.glsl_block('Probe', layout) == (
            'layout(std140) uniform Probe {\n    float one[1];\n    float two;\n};\n')

    def test_the_view_block_of_one_view_names_its_elements(self):
        from OpenGLContext.render import blocks

        layout = blocks.view_block_registry(1).get('ViewBlock').layout
        assert layout.slot('views[0].eye').offset == 64
        with pytest.raises(IndexError):
            layout.slot('views[1].eye')


class TestSlots:
    def test_a_slot_names_the_offset_type_and_count(self):
        layout = UniformBlockLayout.std140([
            UniformField('v', V3), UniformField('w', F, count=3), UniformField('m', UniformType.MAT3)])
        assert layout.slot('v') == uniforms.UniformSlot(0, V3, 0, 0)
        assert layout.slot('w') == uniforms.UniformSlot(16, F, 3, 16)
        assert layout.slot('w[2]').offset == 48
        assert layout.slot('m').offset == 64

    def test_an_unknown_name_or_an_index_past_the_array_is_refused(self):
        layout = UniformBlockLayout.std140([UniformField('w', F, count=3)])
        with pytest.raises(KeyError):
            layout.slot('nope')
        with pytest.raises(IndexError):
            layout.slot('w[3]')
        with pytest.raises(KeyError):
            layout.slot('w.x')

    def test_a_struct_is_not_a_slot_to_set_whole(self):
        layout = UniformBlockLayout.std140([UniformField('light', LIGHT)])
        with pytest.raises(KeyError, match='struct'):
            layout.slot('light')


class TestValues:
    def layout(self, *fields):
        return UniformBlockLayout.std140(fields)

    def test_a_new_record_is_zero_and_as_big_as_the_block(self):
        values = uniforms.UniformValues(self.layout(UniformField('a', V3), UniformField('b', F)))
        assert values.data.nbytes == 16
        assert not values.data.any()

    def test_a_float_follows_a_vec3_in_the_same_16_bytes(self):
        values = uniforms.UniformValues(self.layout(UniformField('a', V3), UniformField('b', F)))
        values.set('a', (1, 2, 3))
        values.set('b', 4)
        assert floats(values).tolist() == [1, 2, 3, 4]

    def test_ints_and_uints_are_stored_as_integers(self):
        values = uniforms.UniformValues(self.layout(
            UniformField('i', UniformType.INT), UniformField('u', UniformType.UINT)))
        values.set('i', -3)
        values.set('u', 4000000000)
        assert values.data.view(np.int32)[0] == -3
        assert values.data.view(np.uint32)[1] == 4000000000

    def test_a_bool_is_stored_as_a_32_bit_integer(self):
        values = uniforms.UniformValues(self.layout(
            UniformField('on', UniformType.BOOL), UniformField('after', F)))
        values.set('on', 1)
        values.set('after', 2)
        assert values.data.view(np.int32)[0] == 1
        assert floats(values)[1] == 2

    def test_an_ivec4_takes_four_integers(self):
        values = uniforms.UniformValues(self.layout(UniformField('i', UniformType.IVEC4)))
        values.set('i', (1, -2, 3, -4))
        assert values.data.view(np.int32).tolist() == [1, -2, 3, -4]

    def test_a_mat4_is_stored_in_the_order_a_gl_call_with_no_transpose_takes(self):
        values = uniforms.UniformValues(self.layout(UniformField('m', UniformType.MAT4)))
        matrix = np.arange(16, dtype=np.float32).reshape(4, 4)
        values.set('m', matrix)
        assert floats(values).tolist() == list(range(16))

    def test_a_flat_matrix_is_accepted(self):
        values = uniforms.UniformValues(self.layout(UniformField('m', UniformType.MAT4)))
        values.set('m', list(range(16)))
        assert floats(values).tolist() == list(range(16))

    def test_a_mat3_takes_three_columns_of_16_bytes(self):
        values = uniforms.UniformValues(self.layout(UniformField('m', UniformType.MAT3)))
        values.set('m', np.arange(9, dtype=np.float32))
        assert floats(values).tolist() == [0, 1, 2, 0, 3, 4, 5, 0, 6, 7, 8, 0]

    def test_a_transposed_mat3_is_read_as_rows(self):
        values = uniforms.UniformValues(self.layout(UniformField('m', UniformType.MAT3)))
        values.set('m', np.arange(9, dtype=np.float32), transpose=True)
        assert floats(values).tolist() == [0, 3, 6, 0, 1, 4, 7, 0, 2, 5, 8, 0]

    def test_a_mat2_takes_two_columns_of_16_bytes(self):
        values = uniforms.UniformValues(self.layout(UniformField('m', UniformType.MAT2)))
        values.set('m', [1, 2, 3, 4])
        assert floats(values).tolist() == [1, 2, 0, 0, 3, 4, 0, 0]

    def test_a_float_array_takes_16_bytes_an_element(self):
        values = uniforms.UniformValues(self.layout(UniformField('w', F, count=3)))
        values.set('w', [1, 2, 3])
        assert floats(values).tolist() == [1, 0, 0, 0, 2, 0, 0, 0, 3, 0, 0, 0]

    def test_a_shorter_list_fills_the_front_of_an_array_and_leaves_the_rest(self):
        values = uniforms.UniformValues(self.layout(UniformField('w', F, count=3)))
        values.set('w', [1, 2, 3])
        values.set('w', [9])
        assert floats(values)[::4].tolist() == [9, 2, 3]

    def test_a_longer_list_than_the_array_is_refused(self):
        values = uniforms.UniformValues(self.layout(UniformField('w', F, count=2)))
        with pytest.raises(ValueError):
            values.set('w', [1, 2, 3])

    def test_a_vec3_array_leaves_the_fourth_float_of_each_element_alone(self):
        values = uniforms.UniformValues(self.layout(UniformField('p', V3, count=2)))
        values.set('p', np.arange(6, dtype=np.float32).reshape(2, 3))
        assert floats(values).tolist() == [0, 1, 2, 0, 3, 4, 5, 0]

    def test_a_mat4_array_fills_each_element(self):
        values = uniforms.UniformValues(self.layout(UniformField('m', UniformType.MAT4, count=2)))
        values.set('m', np.arange(32, dtype=np.float32))
        assert floats(values).tolist() == list(range(32))

    def test_one_element_of_an_array_is_set_by_index(self):
        values = uniforms.UniformValues(self.layout(UniformField('p', V4, count=3)))
        values.set('p[1]', (1, 2, 3, 4))
        assert floats(values).tolist() == [0] * 4 + [1, 2, 3, 4] + [0] * 4

    def test_a_member_of_a_struct_in_an_array_is_set_by_path(self):
        values = uniforms.UniformValues(self.layout(UniformField('lights', LIGHT, count=2)))
        values.set('lights[1].position', (1, 2, 3))
        values.set('lights[1].range', 5)
        values.set('lights[1].colour', (6, 7, 8, 9))
        assert floats(values)[8:16].tolist() == [1, 2, 3, 5, 6, 7, 8, 9]
        assert not floats(values)[:8].any()

    def test_a_value_of_the_wrong_size_is_refused(self):
        values = uniforms.UniformValues(self.layout(UniformField('a', V3)))
        with pytest.raises(ValueError):
            values.set('a', (1, 2))

    def test_an_unknown_name_is_refused(self):
        values = uniforms.UniformValues(self.layout(UniformField('a', F)))
        with pytest.raises(KeyError):
            values.set('b', 1)

    def test_get_reads_back_what_was_set(self):
        values = uniforms.UniformValues(self.layout(UniformField('a', V3), UniformField('b', F, count=2)))
        values.set('a', (1, 2, 3))
        values.set('b', (4, 5))
        assert values.get('a').tolist() == [1, 2, 3]
        assert values.get('b').tolist() == [4, 5]

    def test_equal_records_compare_equal_and_a_copy_is_independent(self):
        layout = self.layout(UniformField('a', V3))
        first, second = uniforms.UniformValues(layout), uniforms.UniformValues(layout)
        first.set('a', (1, 2, 3))
        second.set('a', (1, 2, 3))
        assert first.same_as(second)
        held = first.copy()
        first.set('a', (0, 0, 0))
        assert not first.same_as(held)
        assert held.get('a').tolist() == [1, 2, 3]


class TestRegistry:
    def test_a_block_is_defined_once_with_a_name_a_binding_and_a_layout(self):
        registry = uniforms.BlockRegistry()
        block = registry.define('FogBlock', 3, [UniformField('density', F)])
        assert (block.name, block.binding, block.layout.size) == ('FogBlock', 3, 16)
        assert registry.get('FogBlock') is block
        assert registry.binding_of('FogBlock') == 3
        assert registry.binding_of('Unknown') is None

    def test_a_name_or_a_binding_used_twice_is_refused(self):
        registry = uniforms.BlockRegistry()
        registry.define('A', 1, [UniformField('x', F)])
        with pytest.raises(ValueError, match='name'):
            registry.define('A', 2, [UniformField('x', F)])
        with pytest.raises(ValueError, match='binding'):
            registry.define('B', 1, [UniformField('x', F)])

    def test_the_same_definition_twice_answers_the_first(self):
        registry = uniforms.BlockRegistry()
        first = registry.define('A', 1, [UniformField('x', F)])
        assert registry.define('A', 1, [UniformField('x', F)]) is first

    def test_a_binding_beyond_the_floor_every_api_has_is_refused(self):
        with pytest.raises(ValueError, match='binding'):
            uniforms.BlockRegistry().define('A', uniforms.MAX_BINDINGS, [UniformField('x', F)])

    def test_local_blocks_share_a_binding_point_and_shared_blocks_do_not(self):
        registry = uniforms.BlockRegistry()
        registry.define('A', uniforms.LOCAL_BINDINGS, [UniformField('x', F)])
        registry.define('B', uniforms.LOCAL_BINDINGS, [UniformField('x', F)])
        registry.define('C', 3, [UniformField('x', F)])
        with pytest.raises(ValueError, match='binding'):
            registry.define('D', 3, [UniformField('x', F)])

    def test_the_engine_blocks_have_distinct_names_and_bindings(self):
        from OpenGLContext.render import blocks
        shared = [b.binding for b in blocks.REGISTRY.blocks() if b.binding < uniforms.LOCAL_BINDINGS]
        assert len(set(shared)) == len(shared)


class TestTheGlslBlock:
    def test_the_declaration_lists_each_member_in_order_with_its_array_length(self):
        layout = UniformBlockLayout.std140([
            UniformField('a', V3), UniformField('on', UniformType.BOOL),
            UniformField('w', F, count=3), UniformField('m', UniformType.MAT4)])
        assert uniforms.glsl_block('Probe', layout) == (
            'layout(std140) uniform Probe {\n    vec3 a;\n    bool on;\n    float w[3];\n'
            '    mat4 m;\n};\n')

    def test_a_struct_member_is_not_declared_for_the_caller(self):
        layout = UniformBlockLayout.std140([UniformField('light', LIGHT)])
        with pytest.raises(ValueError, match='struct'):
            uniforms.glsl_block('Probe', layout)


class TestTheEnginesBlocksAgreeWithTheirPrograms:
    def test_the_material_block_is_as_big_as_the_pbr_shaders_array(self):
        from OpenGLContext.passes import pbrpass
        from OpenGLContext.render import blocks
        assert blocks.MATERIAL_WORDS == pbrpass.MATERIAL_BLOCK_WORDS
        assert blocks.MATERIAL.layout.size == blocks.MAX_INSTANCE_MATERIALS * pbrpass.MATERIAL_BLOCK_WORDS * 4
        assert blocks.MATERIAL.binding == pbrpass.MATERIAL_UBO_BINDING

    def test_the_view_block_binding_is_the_multiview_strategys(self):
        from OpenGLContext.multiview import strategy
        from OpenGLContext.render import blocks
        assert blocks.VIEW_BINDING == strategy.VIEW_BLOCK_BINDING
        registry = blocks.view_block_registry(4)
        assert registry.get('ViewBlock').layout.size == 4 * strategy.VIEW_RECORD_BYTES
        assert blocks.view_block_registry(4) is registry
