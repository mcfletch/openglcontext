"""The commands of a Vulkan frame (``backends/vulkan/commands.py``): each draw's place in its pass and each pass's place in the frame.

The validation layer watches every frame with its synchronization checks.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.render.device import (  # noqa: E402 the import skips above
    BindingKind, BindingLayout, BufferBinding, BufferUsage, ComputePipelineDescription, PipelineDescription,
    ProgramDescription, ShaderStage, ShaderStages, ShaderStageSource, SourceProgram, TextureFormat, TextureUsage,
)
from OpenGLContext.render.batcheddraws import MESH_ROW_WIDTH, MeshPlan  # noqa: E402 the import skips above
from OpenGLContext.render.framelist import FrameList  # noqa: E402 the import skips above
from OpenGLContext.testing.glcontext import glsl_compiler_unavailable, vulkan_unavailable  # noqa: E402 the import skips above
from tests.helpers.requirednative import native_core  # noqa: E402 the import skips above
from tests.helpers.vulkan_device import (  # noqa: E402 the import skips above
    DOUBLE, FLAT, GROUPS, INDICES, LAYOUT, pipeline_of, program, quad, tint, vertices,
)

SIZE = 8
RGBA = TextureFormat.RGBA8_UNORM
SHOWN = TextureUsage.RENDER | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
INDIRECT = BufferUsage.INDIRECT | BufferUsage.COPY_DST
RED, GREEN, WHITE, CLEAR = (255, 0, 0, 255), (0, 255, 0, 255), (255, 255, 255, 255), (0, 0, 255, 255)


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


class Scene:
    """What the passes of these tests draw with."""

    def __init__(self, device):
        self.device = device
        self.pipeline = pipeline_of(device)
        self.plain = device.create_pipeline(PipelineDescription(
            program=program(FLAT), vertex_layouts=(LAYOUT,), bind_groups=GROUPS[:1], color_formats=(RGBA,)))
        self.red = tint(device, self.pipeline, (1, 0, 0, 1))
        self.green = tint(device, self.pipeline, (0, 1, 0, 1))
        self.whole = device.create_buffer(BufferUsage.VERTEX, data=quad(0.5, (1, 1, 1, 1)))
        self.corner = device.create_buffer(BufferUsage.VERTEX, data=vertices(
            (-1, 0, 0.2, 1, 1, 1, 1, 0, 0), (0, 0, 0.2, 1, 1, 1, 1, 0, 0), (0, 1, 0.2, 1, 1, 1, 1, 0, 0), (-1, 1, 0.2, 1, 1, 1, 1, 0, 0)))
        self.indices = device.create_buffer(BufferUsage.INDEX, data=INDICES)
        self.indirect = device.create_buffer(INDIRECT, data=np.array([3, 1, 0, 0, 0, 3, 1, 3, 0, 0], np.uint32))
        self.depth = device.create_texture(SIZE, SIZE, TextureFormat.DEPTH24, TextureUsage.RENDER)

    def target(self):
        return self.device.create_texture(SIZE, SIZE, RGBA, SHOWN)

    def mesh(self, pass_, vertices_, group):
        pass_.set_pipeline(self.pipeline)
        pass_.set_bind_group(0, group)
        pass_.set_vertex_buffer(0, vertices_)
        pass_.set_index_buffer(self.indices)


@pytest.fixture
def scene(device):
    return Scene(device)


def play(device, *passes):
    """The frame of ``passes``, each a call given the frame, recorded through a list and submitted."""
    frame = FrameList(device.begin_frame())
    for each in passes:
        each(frame)
    frame.play()
    device.submit(frame.frame)


def whole(scene, target, group=None):
    def drawn(frame):
        with frame.render_pass(target, scene.depth) as pass_:
            scene.mesh(pass_, scene.whole, scene.red if group is None else group)
            pass_.draw_indexed(6)
    return drawn


def corner_picture(colour):
    """``colour`` in the upper left quarter of the picture and the clear colour in the rest."""
    found = np.empty((SIZE, SIZE, 4), np.uint8)
    found[:] = CLEAR
    found[:SIZE // 2, :SIZE // 2] = colour
    return found


def area_picture():
    """The scissor's columns 3 and 4 of the viewport's rows 1 to 4."""
    found = np.empty((SIZE, SIZE, 4), np.uint8)
    found[:] = CLEAR
    found[1:5, 3:5] = RED
    return found


def indexed(scene, pass_):
    scene.mesh(pass_, scene.corner, scene.red)
    pass_.draw_indexed(6)


def two_ranges(scene, pass_):
    scene.mesh(pass_, scene.corner, scene.red)
    pass_.draw_indexed(3)
    pass_.draw_indexed(3, first_index=3)


def negative_base(scene, pass_):
    """Indices 1 up of the buffer read from one vertex earlier."""
    scene.mesh(pass_, scene.corner, scene.red)
    pass_.set_index_buffer(scene.device.create_buffer(BufferUsage.INDEX, data=INDICES + 1))
    pass_.draw_indexed(6, base_vertex=-1)


def indirect(scene, pass_):
    scene.mesh(pass_, scene.corner, scene.red)
    pass_.draw_indirect(scene.indirect, indexed=True)
    pass_.draw_indirect(scene.indirect, 20, indexed=True)


def many_indirect(scene, pass_):
    scene.mesh(pass_, scene.corner, scene.red)
    pass_.draw_indexed_indirect_many(scene.indirect, 0, 2)


def areas(scene, pass_):
    scene.mesh(pass_, scene.whole, scene.red)
    pass_.set_viewport(2, 1, 5, 4)
    pass_.set_scissor(3, 0, 2, 8)
    pass_.set_shading_rate(1, 1)
    pass_.draw_indexed(6)


@pytest.mark.parametrize('body', [indexed, two_ranges, negative_base, indirect, many_indirect, areas], ids=lambda each: each.__name__)
def test_each_draw_covers_its_part_of_the_picture(device, scene, body):
    target = scene.target()

    def drawn(frame):
        with frame.render_pass(target, scene.depth, clear=(0.0, 0.0, 1.0, 1.0)) as pass_:
            body(scene, pass_)

    play(device, drawn)
    wanted = area_picture() if body is areas else corner_picture(RED)
    assert (device.read_texture(target) == wanted).all()


@pytest.mark.parametrize('native', [True, False], ids=['recorded natively', 'recorded by calls'])
def test_draws_through_plans_keep_their_place_among_the_others(device, scene, monkeypatch, native):
    """A list of draws comes after the draw made before it and ahead of the one after it, and what the pass had bound is bound again."""
    if native:
        native_core()
    else:
        monkeypatch.setattr(device, 'native', None)
    empty = device.create_pipeline(PipelineDescription(
        program=program(FLAT), vertex_layouts=(LAYOUT,), bind_groups=(GROUPS[0], GROUPS[0]), color_formats=(RGBA,)))
    white, blue = tint(device, empty), device.create_bind_group(
        empty, 1, [BufferBinding(0, device.create_buffer(BufferUsage.UNIFORM, data=np.array((0, 0, 1, 1), np.float32)))])
    plan = MeshPlan(empty, blue, (scene.whole,), scene.indices)
    rows = np.array([[0, 0, 0, 0, 0, 6, 1, 0, 0, 0]], np.int64)
    assert rows.shape[1] == MESH_ROW_WIDTH
    target = scene.target()

    def plain(pass_, vertices_, group):
        pass_.set_pipeline(scene.plain)
        pass_.set_bind_group(0, group)
        pass_.set_vertex_buffer(0, vertices_)
        pass_.set_index_buffer(scene.indices)
        pass_.draw_indexed(6)

    def drawn(frame):
        with frame.render_pass(target, None) as pass_:
            plain(pass_, scene.whole, scene.red)
            pass_.draw_mesh_rows([[(0, white, ())]], [plan], rows)
            plain(pass_, scene.corner, scene.green)

    play(device, drawn)
    picture = device.read_texture(target)
    assert tuple(picture[1, 1]) == GREEN and tuple(picture[6, 6]) == WHITE


def test_a_copy_between_passes_takes_what_the_first_drew(device, scene):
    """The copy is made after the pass before it and ahead of the pass after it, which draws over its source."""
    source, target = scene.target(), scene.target()
    play(device, whole(scene, source), lambda frame: frame.copy_texture(source, target, SIZE, SIZE), whole(scene, source, scene.green))
    assert (device.read_texture(target) == RED).all()


def test_the_dispatches_of_a_pass_run_one_after_another(device):
    """Three dispatches double the values three times, each seeing what the one before wrote."""
    pipeline = device.create_compute_pipeline(ComputePipelineDescription(
        SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, DOUBLE),))),
        bind_groups=((BindingLayout(0, BindingKind.STORAGE, ShaderStages.COMPUTE),),)))
    values = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, data=np.arange(4, dtype=np.uint32))
    group = device.create_bind_group(pipeline, 0, [BufferBinding(0, values)])

    def doubled(frame):
        with frame.compute_pass() as pass_:
            pass_.set_pipeline(pipeline)
            pass_.set_bind_group(0, group)
            for _ in range(3):
                pass_.dispatch(1)

    play(device, doubled)
    play(device, doubled)
    device.timeline.wait_all()
    assert np.frombuffer(values.read(16), np.uint32).tolist() == [0, 64, 128, 192]


def test_commands_recorded_by_the_caller_keep_their_place(device, scene):
    """What a caller records into the frame's command buffer is among the commands of the frame."""
    from OpenGL import vk  # noqa: PLC0415 the module skips where it is missing

    source, target = scene.target(), scene.target()
    frame = device.begin_frame()
    whole(scene, source)(frame)
    frame.copy_texture(source, target, SIZE, SIZE)
    values = device.create_buffer(BufferUsage.COPY_SRC, data=np.arange(4, dtype=np.uint32))
    copied = device.create_buffer(BufferUsage.COPY_DST, size=16)
    vk.vkCmdCopyBuffer(frame.recording(), values.handle, copied.handle, 1, [vk.VkBufferCopy(0, 0, 16)])
    whole(scene, target, scene.green)(frame)
    device.submit(frame)
    device.timeline.wait_all()
    assert np.frombuffer(copied.read(16), np.uint32).tolist() == [0, 1, 2, 3]
    assert (device.read_texture(target) == GREEN).all()
    with pytest.raises(ValueError, match='submitted'):
        frame.recording()


def test_a_frame_given_up_leaves_nothing_behind(device, scene):
    frame = device.begin_frame()
    whole(scene, scene.target())(frame)
    frame.abandon()
    target = scene.target()
    play(device, whole(scene, target))
    assert (device.read_texture(target) == RED).all()
