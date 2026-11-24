"""Pipeline descriptions made from the shared pipeline state, with no device."""
import pytest

from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.render.device import (
    BlendFactor, BlendOperation, BlendState, CompareFunction, CullMode, DepthState, DeviceUnavailable, FrontFace,
    PrimitiveTopology,
)
from OpenGLContext.render.state import ColorMask, PipelineState, StencilState

SOURCE = dict(shader='', vertex_entry='v', fragment_entry='f')


class TestDescription:
    def test_a_state_is_the_description_it_names(self):
        state = PipelineState(
            topology=PrimitiveTopology.LINE_LIST, cull=CullMode.BACK, front_face=FrontFace.CW,
            depth=DepthState(False, CompareFunction.LESS_EQUAL), blend=BlendState.alpha_over())
        made = pipelines.description(state, depth_format='depth32float', **SOURCE)
        assert (made.topology, made.cull, made.front_face) == ('line-list', 'back', 'cw')
        assert (made.depth.write, made.depth.compare) == (False, CompareFunction.LESS_EQUAL)
        assert (made.blend.source, made.blend.destination) == (BlendFactor.SRC_ALPHA, BlendFactor.ONE_MINUS_SRC_ALPHA)
        assert (made.blend.alpha_source, made.blend.alpha_destination) == (BlendFactor.ONE, BlendFactor.ONE_MINUS_SRC_ALPHA)

    def test_no_blend_is_no_blend(self):
        assert pipelines.description(PipelineState(), **SOURCE).blend is None

    def test_the_depth_bias_and_slope_pass_through(self):
        made = pipelines.description(PipelineState(depth=DepthState(True, CompareFunction.LESS, 4.0, 2.0)), **SOURCE)
        assert (made.depth.bias, made.depth.slope_bias) == (4.0, 2.0)

    def test_no_depth_state_is_none_for_the_device_to_turn_into_no_test_and_no_writes(self):
        assert pipelines.description(PipelineState(), **SOURCE).depth is None

    def test_the_formats_and_constants_pass_through(self):
        made = pipelines.description(
            PipelineState(), color_format=None, depth_format='depth32float', extra_color_formats=('r16float',),
            constants={'FEATURES': 3.0}, **SOURCE)
        assert (made.color_format, made.depth_format, tuple(made.extra_color_formats)) == (None, 'depth32float', ('r16float',))
        assert dict(made.constants) == {'FEATURES': 3.0}

    @pytest.mark.parametrize('topology', [PrimitiveTopology.LINE_LOOP, PrimitiveTopology.TRIANGLE_FAN, PrimitiveTopology.PATCH_LIST])
    def test_a_topology_webgpu_does_not_have_is_unavailable(self, topology):
        with pytest.raises(DeviceUnavailable):
            pipelines.description(PipelineState(topology=topology), **SOURCE)

    def test_a_colour_mask_is_unavailable(self):
        with pytest.raises(DeviceUnavailable):
            pipelines.description(PipelineState(color_mask=ColorMask.RED), **SOURCE)
        with pytest.raises(DeviceUnavailable):
            pipelines.description(PipelineState(attachment_masks=((1, ColorMask.NONE),)), **SOURCE)

    def test_stencil_is_unavailable(self):
        with pytest.raises(DeviceUnavailable):
            pipelines.description(PipelineState(stencil=StencilState()), **SOURCE)

    def test_a_blend_keeps_the_operation_of_each_channel(self):
        blend = BlendState(BlendFactor.ONE, BlendFactor.ONE, BlendOperation.ADD, alpha_operation=BlendOperation.SUBTRACT)
        made = pipelines.description(PipelineState(blend=blend), **SOURCE)
        assert (made.blend.operation, made.blend.alpha_operation) == (BlendOperation.ADD, BlendOperation.SUBTRACT)

    def test_the_overwrite_state_writes_depth_wherever_it_covers(self):
        made = pipelines.description(pipelines.OVERWRITE_DEPTH, depth_format='depth32float', **SOURCE)
        assert (made.depth.write, made.depth.compare) == (True, CompareFunction.ALWAYS)
