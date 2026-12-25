"""The barriers a Vulkan frame records: one call ahead of each pass, which takes the targets of the passes before it to where they are read.

The device of these tests has the validation layer's synchronization checks on, so a barrier that is missing is a message of the layer.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 the import skips above
from OpenGLContext.backends.webgpu import pipelines  # noqa: E402 the import skips above
from OpenGLContext.render.device import (  # noqa: E402 the import skips above
    BindingKind, BindingLayout, ComputePipelineDescription, ProgramDescription, ShaderStage, ShaderStages, ShaderStageSource,
    SourceProgram, TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render.state import PipelineState  # noqa: E402 the import skips above
from OpenGLContext.testing.glcontext import glsl_compiler_unavailable, vulkan_unavailable  # noqa: E402 the import skips above

TARGET = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
RGBA = TextureFormat.RGBA8_UNORM
SIZE = 8

CORNER = """#version 450
void main() { gl_Position = vec4(float(gl_VertexIndex & 1) * 4.0 - 1.0, float(gl_VertexIndex >> 1) * 4.0 - 1.0, 0.0, 1.0); }
"""

COPIED = """#version 450
#extension GL_EXT_samplerless_texture_functions : require
layout(set = 0, binding = 0) uniform texture2D source;
layout(location = 0) out vec4 result;
void main() { result = texelFetch(source, ivec2(gl_FragCoord.xy), 0); }
"""

#: A compute shader that does nothing.
IDLE = """#version 450
layout(local_size_x = 1) in;
void main() {}
"""


def program(**stages):
    return SourceProgram(ProgramDescription(tuple(ShaderStageSource(ShaderStage(stage), text) for stage, text in stages.items())))


@pytest.fixture(scope='module')
def shared():
    reason = vulkan_unavailable(prefer='software') or glsl_compiler_unavailable()
    if reason:
        pytest.skip(reason)
    patch = pytest.MonkeyPatch()
    patch.setenv(vulkan_device.VALIDATION_FEATURES_VARIABLE, 'sync')
    try:
        made = vulkan_device.VulkanDevice.create(prefer='software', validation=True)
    finally:
        patch.undo()
    yield made
    made.close()


@pytest.fixture
def device(shared):
    before = len(shared.messages)
    yield shared
    shared.timeline.wait_all()
    assert not shared.messages[before:], 'the validation layer reported errors'


@pytest.fixture
def calls(shared, monkeypatch):
    """The arguments of each ``vkCmdPipelineBarrier`` made, by a device that makes each command as a call."""
    monkeypatch.setattr(shared, 'taped', False)
    made = []
    original = vulkan_device.vk.vkCmdPipelineBarrier
    monkeypatch.setattr(vulkan_device.vk, 'vkCmdPipelineBarrier', lambda *given: made.append(given) or original(*given))
    return made


def target(device, format=RGBA, usage=TARGET, **named):
    made = device.create_texture(SIZE, SIZE, format, usage, **named)
    device.timeline.uploads()
    return made


@pytest.fixture
def copier(device):
    """``copier(encoder, source)`` draws ``source`` over the pass's target."""
    layout = ((BindingLayout(0, BindingKind.TEXTURE_UNFILTERABLE, ShaderStages.FRAGMENT),),)
    pipeline = device.create_pipeline(pipelines.description(PipelineState(), program=program(vertex=CORNER, fragment=COPIED), bind_groups=layout, color_format=RGBA))

    def draw(encoder, source):
        encoder.set_pipeline(pipeline)
        encoder.set_bind_group(0, device.create_bind_group(pipeline, 0, [TextureBinding(0, source)]))
        encoder.draw(3)

    return draw


def test_a_chain_of_passes_makes_one_barrier_call_a_pass_and_one_at_the_end(device, calls, copier):
    chain = [target(device) for _ in range(4)]
    frame = device.begin_frame()
    calls.clear()
    with frame.render_pass(chain[0], None, clear=(1.0, 0.0, 0.0, 1.0)):
        pass
    for source, drawn in zip(chain, chain[1:]):
        with frame.render_pass(drawn, None) as encoder:
            copier(encoder, source)
    assert len(calls) == 4
    commands = frame.commands
    device.submit(frame)
    assert len([each for each in calls if each[0] is commands]) == 5
    assert np.allclose(device.read_texture(chain[-1])[:, :], (255, 0, 0, 255))


def test_a_target_drawn_into_again_is_left_in_the_layout_it_is_drawn_in(device, calls):
    drawn, depth = target(device), target(device, TextureFormat.DEPTH32_FLOAT)
    frame = device.begin_frame()
    with frame.render_pass(drawn, depth, clear=(0.0, 1.0, 0.0, 1.0)):
        pass
    calls.clear()
    with frame.render_pass(drawn, depth, clear=None, keep_depth=True):
        pass
    [call] = calls
    assert call[4] == 1, 'what the first pass wrote is made visible to the second'
    assert call[8] == 0, 'no image changes layout'
    device.submit(frame)
    assert np.allclose(device.read_texture(drawn), (0, 255, 0, 255))


def test_a_depth_target_is_read_only_in_the_pass_after_it_was_written(device):
    drawn, depth = target(device), target(device, TextureFormat.DEPTH32_FLOAT)
    frame = device.begin_frame()
    with frame.render_pass(None, depth, depth_clear=0.25):
        pass
    with frame.render_pass(drawn, depth, depth_read_only=True):
        pass
    with frame.render_pass(None, depth, keep_depth=True):
        pass
    device.submit(frame)
    assert np.allclose(device.read_texture(depth), 0.25)


def test_a_level_is_read_by_the_pass_that_draws_the_next(device, copier):
    levels = target(device, mip_levels=3)
    frame = device.begin_frame()
    for level in range(3):
        with frame.render_pass(levels, None, clear=(0.0, 0.0, 1.0, 1.0), color_level=level):
            pass
    shown = target(device)
    with frame.render_pass(shown, None) as encoder:
        copier(encoder, levels)
    device.submit(frame)
    assert np.allclose(device.read_texture(shown), (0, 0, 255, 255))


def test_a_target_is_copied_and_read_back_in_the_frame_that_drew_it(device):
    drawn, copied = target(device), target(device)
    frame = device.begin_frame()
    with frame.render_pass(drawn, None, clear=(1.0, 1.0, 0.0, 1.0)):
        pass
    frame.copy_texture(drawn, copied, SIZE, SIZE)
    with frame.render_pass(drawn, None, clear=(0.0, 0.0, 0.0, 1.0)):
        pass
    read = frame.read_texels([(copied, [(1, 1)]), (drawn, [(1, 1)])])
    device.submit(frame)
    yellow, black = read.result()
    assert tuple(yellow[0]) == (255, 255, 0, 255) and tuple(black[0]) == (0, 0, 0, 255)


def test_a_target_drawn_in_one_frame_is_read_in_the_next(device, copier):
    drawn, shown = target(device), target(device)
    first = device.begin_frame()
    with first.render_pass(drawn, None, clear=(0.0, 1.0, 1.0, 1.0)):
        pass
    device.submit(first)
    second = device.begin_frame()
    with second.render_pass(shown, None) as encoder:
        copier(encoder, drawn)
    device.submit(second)
    assert np.allclose(device.read_texture(shown), (0, 255, 255, 255))


def test_a_frame_that_is_given_up_leaves_its_targets_as_they_were(device, copier):
    drawn, shown = target(device), target(device)
    dropped = device.begin_frame()
    with dropped.render_pass(drawn, None, clear=(1.0, 1.0, 1.0, 1.0)):
        pass
    dropped.abandon()
    frame = device.begin_frame()
    with frame.render_pass(shown, None) as encoder:
        copier(encoder, drawn)
    device.submit(frame)
    assert np.allclose(device.read_texture(shown), 0)


def test_a_compute_pass_makes_one_barrier_call_and_one_between_two_dispatches(device, calls):
    pipeline = device.create_compute_pipeline(ComputePipelineDescription(program(compute=IDLE), ()))
    frame = device.begin_frame()
    calls.clear()
    with frame.compute_pass() as encoder:
        encoder.set_pipeline(pipeline)
        encoder.dispatch(1)
        assert len(calls) == 1
        encoder.dispatch(1)
    assert len(calls) == 2
    device.submit(frame)
    assert len(calls) == 3, 'what the pass wrote is made visible to what is submitted after the frame'
