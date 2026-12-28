"""A frame recorded as a tape one native call plays (``backends/vulkan/commands.py``), and the passes kept from one frame to the next.

Each picture is compared with the one the calls of ``OpenGL.vk`` draw, and the validation layer watches both with its synchronization checks.
"""
import gc
import math
import sys
import weakref

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.deviceshapes import DeviceShapes  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import frame as vulkan_frame  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import commands, device as vulkan_device, quirks  # noqa: E402 the import skips above
from OpenGLContext.debug.passlog import PassLog  # noqa: E402 the import skips above
from OpenGLContext.passes import devicedraw, webgpupass  # noqa: E402 the import skips above
from OpenGLContext.render.device import (  # noqa: E402 the import skips above
    BindingKind, BindingLayout, BufferBinding, BufferUsage, ComputePipelineDescription, PipelineDescription, ProgramDescription, ShaderStage,
    ShaderStages, ShaderStageSource, SourceProgram, TextureFormat, TextureUsage,
)
from OpenGLContext.render.framelist import FrameList  # noqa: E402 the import skips above
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 the import skips above
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 the import skips above
from OpenGLContext.testing.glcontext import glsl_compiler_unavailable, vulkan_unavailable  # noqa: E402 the import skips above
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 the import skips above
from tests.unit.test_vulkan_device import (  # noqa: E402 the import skips above
    DOUBLE, FLAT, GROUPS, INDICES, LAYOUT, pipeline_of, program, quad, tint, vertices,
)
from tests.unit.requirednative import use_core

SIZE = 8
RGBA = TextureFormat.RGBA8_UNORM
SHOWN = TextureUsage.RENDER | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
INDIRECT = BufferUsage.INDIRECT | BufferUsage.COPY_DST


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
    if not shared.taped:
        pytest.skip('the native recorder is not installed')
    before = len(shared.messages)
    yield shared
    shared.taped = True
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
        self.indirect = device.create_buffer(INDIRECT, data=np.array([6, 1, 0, 0, 0, 3, 1, 0, 0, 0], np.uint32))
        self.strip = device.create_buffer(INDIRECT, data=np.array([3, 1, 0, 0], np.uint32))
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


def both(device, scene, body):
    """The pictures ``body(frame, target)`` draws by the tape and by the calls."""
    found = []
    for taped in (True, False):
        device.taped = taped
        target = scene.target()
        play(device, lambda frame, target=target: body(frame, target))
        found.append(device.read_texture(target))
    device.taped = True
    return found


def whole(scene, target, group=None, clear=(0.0, 0.0, 0.0, 1.0)):
    def drawn(frame):
        with frame.render_pass(target, scene.depth, clear=clear) as pass_:
            scene.mesh(pass_, scene.whole, scene.red if group is None else group)
            pass_.draw_indexed(6)
    return drawn


# -- the same picture -------------------------------------------------------------------------

def indexed(scene, pass_):
    scene.mesh(pass_, scene.corner, scene.red)
    pass_.draw_indexed(6)


def unindexed(scene, pass_):
    scene.mesh(pass_, scene.whole, scene.red)
    pass_.draw(3)


def offset_mesh(scene, pass_):
    scene.mesh(pass_, scene.whole, scene.red)
    pass_.draw_indexed(3, first_index=3, base_vertex=0)


def negative_base(scene, pass_):
    """Indices 1 up of the buffer read from one vertex earlier."""
    scene.mesh(pass_, scene.whole, scene.red)
    pass_.set_index_buffer(scene.device.create_buffer(BufferUsage.INDEX, data=INDICES + 1))
    pass_.draw_indexed(6, base_vertex=-1)


def indirect(scene, pass_):
    scene.mesh(pass_, scene.corner, scene.green)
    pass_.draw_indirect(scene.indirect, 20, indexed=True)
    pass_.draw_indirect(scene.strip)


def many_indirect(scene, pass_):
    scene.mesh(pass_, scene.corner, scene.green)
    pass_.draw_indexed_indirect_many(scene.indirect, 0, 2)


def areas(scene, pass_):
    scene.mesh(pass_, scene.whole, scene.red)
    pass_.set_viewport(2, 1, 5, 4)
    pass_.set_scissor(3, 0, 2, 8)
    pass_.set_shading_rate(1, 1)
    pass_.draw_indexed(6)


@pytest.mark.parametrize('body', [indexed, unindexed, offset_mesh, negative_base, indirect, many_indirect, areas], ids=lambda each: each.__name__)
def test_a_pass_draws_what_the_calls_draw(device, scene, body):
    def drawn(frame, target):
        with frame.render_pass(target, scene.depth, clear=(0.0, 0.25, 0.5, 1.0)) as pass_:
            body(scene, pass_)

    taped, called = both(device, scene, drawn)
    assert (taped == called).all()
    assert len(np.unique(taped.reshape(-1, 4), axis=0)) > 1 or body in (negative_base,)
    assert (taped == [255, 0, 0, 255]).all() or body is not negative_base


def test_draws_through_plans_keep_their_place_among_the_others(device, scene):
    """A native list of draws comes after the draws taped before it and ahead of those after it."""
    from OpenGLContext.render.device import MeshDraw, MeshPlan  # noqa: PLC0415 only this test draws plans

    empty = device.create_pipeline(PipelineDescription(
        program=program(FLAT), vertex_layouts=(LAYOUT,), bind_groups=(GROUPS[0], GROUPS[0]), color_formats=(RGBA,)))
    white, blue = tint(device, empty), device.create_bind_group(
        empty, 1, [BufferBinding(0, device.create_buffer(BufferUsage.UNIFORM, data=np.array((0, 0, 1, 1), np.float32)))])

    def drawn(frame, target):
        with frame.render_pass(target, None) as pass_:
            pass_.set_pipeline(scene.plain)
            pass_.set_bind_group(0, scene.red)
            pass_.set_vertex_buffer(0, scene.whole)
            pass_.set_index_buffer(scene.indices)
            pass_.draw_indexed(6)
            pass_.draw_meshes([[(0, white, ())]], [MeshDraw(MeshPlan(empty, blue, (scene.whole,), scene.indices), 0, (), 6, 1, 0, 0, 0)])
            pass_.set_pipeline(scene.plain)
            pass_.set_bind_group(0, scene.green)
            pass_.set_vertex_buffer(0, scene.corner)
            pass_.set_index_buffer(scene.indices)
            pass_.draw_indexed(6)

    taped, called = both(device, scene, drawn)
    assert (taped == called).all()
    assert tuple(taped[1, 1]) == (0, 255, 0, 255) and tuple(taped[6, 6]) == (255, 255, 255, 255)


def test_a_copy_between_passes_takes_what_the_first_drew(device, scene):
    """The copy is made after the pass before it and ahead of the pass after it, which draws over its source."""
    def drawn(frame, target):
        source = scene.target()
        whole(scene, source)(frame)
        frame.copy_texture(source, target, SIZE, SIZE)
        whole(scene, source, scene.green)(frame)

    taped, called = both(device, scene, drawn)
    assert (taped == called).all() and (taped == [255, 0, 0, 255]).all()


def test_the_dispatches_of_a_pass_run_one_after_another(device):
    """Three dispatches double the values three times, each seeing what the one before wrote."""
    pipeline = device.create_compute_pipeline(ComputePipelineDescription(
        SourceProgram(ProgramDescription((ShaderStageSource(ShaderStage.COMPUTE, DOUBLE),))),
        bind_groups=((BindingLayout(0, BindingKind.STORAGE, ShaderStages.COMPUTE),),)))
    for taped in (True, False):
        device.taped = taped
        values = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, data=np.arange(4, dtype=np.uint32))
        group = device.create_bind_group(pipeline, 0, [BufferBinding(0, values)])

        def doubled(frame, group=group):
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
    """The raw command buffer a caller asks for holds every command taped so far."""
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
    assert (device.read_texture(target) == [0, 255, 0, 255]).all()


def test_a_frame_given_up_leaves_nothing_behind(device, scene):
    frame = device.begin_frame()
    whole(scene, scene.target())(frame)
    frame.abandon()
    target = scene.target()
    play(device, whole(scene, target))
    assert (device.read_texture(target) == [255, 0, 0, 255]).all()


# -- the passes kept ----------------------------------------------------------------------------

def test_a_pass_like_one_before_it_is_played_from_the_words_kept(device, scene):
    target = scene.target()
    play(device, whole(scene, target))
    for _ in range(3):
        before = device.kept_passes.reused
        play(device, whole(scene, target))
        assert device.kept_passes.reused == before + 1
        assert (device.read_texture(target) == [255, 0, 0, 255]).all()


@pytest.mark.parametrize('changed', ['group', 'clear', 'target', 'count', 'buffer', 'depth clear'])
def test_a_pass_that_differs_in_one_thing_is_recorded_for_itself(device, scene, changed):
    """Each input of a pass, changed alone after the pass was kept, is in the picture."""
    target = scene.target()
    state = {'group': scene.red, 'clear': (0.0, 0.0, 1.0, 1.0), 'count': 6, 'buffer': scene.corner, 'depth': 1.0}

    def drawn(frame):
        with frame.render_pass(target, scene.depth, clear=state['clear'], depth_clear=state['depth']) as pass_:
            scene.mesh(pass_, state['buffer'], state['group'])
            pass_.draw_indexed(state['count'])

    play(device, drawn)
    play(device, drawn)
    first = device.read_texture(target)
    if changed == 'target':
        target = scene.target()
    else:
        name = 'depth' if changed == 'depth clear' else changed
        state[name] = {'group': scene.green, 'clear': (1.0, 1.0, 1.0, 1.0), 'count': 3, 'buffer': scene.whole, 'depth': 0.5}[name]
    before = device.kept_passes.reused
    play(device, drawn)
    assert device.kept_passes.reused == before
    picture = device.read_texture(target)
    device.taped = False
    play(device, drawn)
    assert (picture == device.read_texture(target)).all()
    assert (picture == first).all() == (changed in ('target', 'depth clear'))


def test_a_pass_opened_with_lists_is_kept(device, scene):
    first, second = scene.target(), scene.target()

    def cleared(frame):
        with frame.render_pass(first, None, clear=[1.0, 0.0, 0.0, 1.0], extra_colors=[second], extra_clears=[[0.0, 1.0, 0.0, 1.0]]):
            pass

    play(device, cleared)
    before = device.kept_passes.reused
    play(device, cleared)
    assert device.kept_passes.reused == before + 1
    assert (device.read_texture(first) == [255, 0, 0, 255]).all() and (device.read_texture(second) == [0, 255, 0, 255]).all()


def test_a_pass_that_nothing_can_be_found_by_is_recorded_each_time(device, scene):
    """A count given as an array of one number draws, and has no hash."""
    target = scene.target()

    def drawn(frame):
        with frame.render_pass(target, scene.depth) as pass_:
            scene.mesh(pass_, scene.whole, scene.red)
            pass_.draw_indexed(np.array(6))

    before = device.kept_passes.reused
    for _ in range(2):
        play(device, drawn)
    assert device.kept_passes.reused == before
    assert (device.read_texture(target) == [255, 0, 0, 255]).all()


def test_a_kept_pass_is_played_wherever_the_frame_has_it(device, scene):
    """The barrier ahead of a kept pass is made for the frame it is played in, not the one it was recorded in."""
    first, second, shown = scene.target(), scene.target(), scene.target()
    one, two = whole(scene, first), whole(scene, second, scene.green)

    def copied(source):
        return lambda frame: frame.copy_texture(source, shown, SIZE, SIZE)

    play(device, one, two, copied(first))
    assert tuple(device.read_texture(shown)[0, 0]) == (255, 0, 0, 255)
    play(device, two, copied(second), one)
    assert tuple(device.read_texture(shown)[0, 0]) == (0, 255, 0, 255)
    play(device, one, one, copied(first), two)
    assert tuple(device.read_texture(shown)[0, 0]) == (255, 0, 0, 255)


def test_a_kept_pass_is_given_the_reset_pass_the_driver_needs_ahead_of_it(monkeypatch):
    """On a driver with the quirk, a colour-only pass after one with depth has the reset pass before it in the frame that keeps it and in the next."""
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
    monkeypatch.setenv(quirks.QUIRKS_VARIABLE, quirks.COLOUR_ONLY_AFTER_DEPTH)
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = vulkan_device.VulkanDevice.create(validation=True)
    resets = []
    original = vulkan_frame._VulkanFrame._reset_pass
    monkeypatch.setattr(vulkan_frame._VulkanFrame, '_reset_pass', lambda self, *area: resets.append(area) or original(self, *area))
    try:
        if not made.taped:
            pytest.skip('the native recorder is not installed')
        colours = [made.create_texture(SIZE, SIZE, RGBA, SHOWN) for _ in range(3)]
        depth = made.create_texture(SIZE, SIZE, TextureFormat.DEPTH32_FLOAT, TextureUsage.RENDER)

        def deep(frame):
            with frame.render_pass(colours[0], depth, extra_colors=(colours[1],)):
                pass

        def flat(frame):
            with frame.render_pass(colours[2], None, clear=(1.0, 0.0, 0.0, 1.0)):
                pass

        for count in (1, 2, 3):
            play(made, deep, flat)
            assert resets == [(SIZE, SIZE)] * count
        assert made.kept_passes.reused == 4
        assert (made.read_texture(colours[2]) == [255, 0, 0, 255]).all()
    finally:
        made.close()
    assert not made.messages


def test_what_a_kept_pass_names_is_in_use_by_the_frame_that_plays_it(device, scene):
    """A write to a buffer the pass reads goes behind the frame, and the group counts as in use."""
    target = scene.target()
    play(device, whole(scene, target))
    device.timeline.wait_all()
    play(device, whole(scene, target))
    number = device.timeline.next_number - 1
    assert scene.whole.used == scene.indices.used == number
    assert scene.red.used >= number


def test_a_kept_pass_keeps_nothing_alive(device, scene):
    """The target of a window made larger is freed when its frame has run, as it is where nothing is kept."""
    old = scene.target()
    seen = weakref.ref(old)
    play(device, whole(scene, old))
    del old
    device.timeline.wait_all()
    device.begin_frame().abandon()
    gc.collect()
    assert seen() is None


def played(kept, *keys):
    """The keys of ``keys`` a frame that plays them all finds kept; the others are kept from here on."""
    kept.begin_frame()
    found = [key for key in keys if kept.get(key) is not None]
    for key in keys:
        if key not in found:
            kept.put(key, 'pass %s' % (key,))
    return found


def test_a_pass_played_every_few_frames_stays_kept():
    kept = commands.KeptPasses()
    played(kept, 'one')
    for _ in range(5):
        for _ in range(5):
            played(kept)
        assert played(kept, 'one') == ['one']


def test_a_pass_no_frame_plays_is_let_go_of():
    kept = commands.KeptPasses()
    played(kept, 'one')
    for _ in range(2 * kept.FRAMES):
        played(kept)
    assert not len(kept)


class Resource:
    """An object a key names."""


def test_a_key_is_found_by_the_same_resources_and_not_by_others_like_them():
    kept = commands.KeptPasses()
    one, other = Resource(), Resource()
    kept.put(('render', (one, None), ((0, one),)), 'pass')
    assert kept.get(('render', (one, None), ((0, one),))) == 'pass'
    assert kept.get(('render', (one, None), ((0, other),))) is None


def test_a_key_whose_resource_is_gone_is_found_by_nothing():
    """A resource made where the last one was, with its address and so its hash, is another."""
    kept = commands.KeptPasses()
    for _ in range(50):
        made = Resource()
        assert kept.get(('render', made)) is None
        kept.put(('render', made), 'pass')
        del made


def test_closing_the_device_lets_the_kept_passes_go(device):
    kept = commands.KeptPasses()
    kept.put('key', 'pass')
    assert kept.get('key') == 'pass'
    kept.clear()
    assert kept.get('key') is None and not len(kept)


def test_a_logged_frame_lists_the_passes_it_would_have_kept(device, scene):
    """A pass log sees every pass, those played before among them."""
    target = scene.target()
    play(device, whole(scene, target))
    log = PassLog.attach(device)
    try:
        play(device, whole(scene, target), whole(scene, target))
    finally:
        log.detach()
    assert [each.kind for each in log.last_frame()] == ['render', 'render']


def test_an_audited_device_records_by_the_calls_the_audit_watches():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    made = vulkan_device.VulkanDevice.create(prefer='software', audit='on')
    try:
        assert not made.taped
    finally:
        made.close()


def test_a_device_with_no_native_recorder_makes_the_calls(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    use_core(monkeypatch, None)
    made = vulkan_device.VulkanDevice.create(prefer='software')
    try:
        assert not made.taped
        assert isinstance(made.begin_frame().record, commands.DirectCommands)
    finally:
        made.close()


@pytest.mark.parametrize('words', [[99], [commands.BIND_PIPELINE, 0], [commands.BARRIER, 1, 3, 5]],
                         ids=['an unknown command', 'a command cut short', 'more barriers than the tape has'])
def test_a_tape_the_recorder_cannot_read_is_an_error(device, words):
    frame = device.begin_frame()
    frame.record.words.extend(words)
    with pytest.raises(ValueError, match='tape'):
        frame.recording()
    frame.abandon()


# -- whole frames -------------------------------------------------------------------------------

LIGHTING = {
    'plain': {'shadowing': {'method': 'maps'}},
    'screen space': {'bloom': True, 'reflections': {'method': 'screen'}, 'gi': {'method': 'screen'}, 'occlusion': {'method': 'screen'}, 'shadowing': {'method': 'maps'}, 'quality': {'temporalAA': 'taa'}, 'fog': {'enabled': True}},
    'traced': {'bloom': True, 'reflections': {'method': 'rays'}, 'gi': {'method': 'rays'}, 'occlusion': {'method': 'rays'}, 'shadowing': {'method': 'rays'}, 'quality': {'temporalAA': 'taau', 'renderScale': 0.5}, 'fog': {'enabled': True}},
}


def moving_scene():
    """Boxes that are solid, glass and blended on a metal floor, and the transform of the solid one."""
    def looks(**named):
        return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.6, 0.4), roughness=0.4, **named))

    def box(at, size, **named):
        return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=looks(**named))])

    moved = box((0, 1, 0), (2, 2, 2))
    return moved, [
        Viewpoint(position=(0, 4, 8), orientation=(1, 0, 0, -0.35)), NavigationInfo(headlight=False),
        DirectionalLight(direction=(-1, -1, -0.5), intensity=2.0),
        box((0, -0.1, 0), (12, 0.2, 12), metallic=1.0), moved,
        box((2, 1, 1), (1, 1, 1), transmission=0.9), box((-2, 1, 1), (1, 1, 1), transparency=0.5)]


def frames_of(options, taped, monkeypatch, count=8):
    """The pictures of ``count`` frames in which a box moves, and how many passes were played from their words."""
    # Every shape is made in the frame that asks for it, whatever the time.
    monkeypatch.setattr(DeviceShapes, 'build_budget', lambda self, loading: devicedraw.BuildBudget(math.inf, sys.maxsize))
    moved, children = moving_scene()
    pictures = []
    with scene_context(children, size=(64, 64), api='vulkan', software=True, **options) as context:
        device = context.windowsystem.device
        if taped and not device.taped:
            pytest.skip('the native recorder is not installed')
        device.taped = taped
        for number in range(count):
            moved.translation = (0.05 * number, 1, 0)
            pictures.append(np.asarray(drawn_image(context)).copy())
        return np.array(pictures), device.kept_passes.reused


@pytest.mark.parametrize('lighting', sorted(LIGHTING))
def test_the_frames_of_a_scene_are_the_ones_the_calls_draw(lighting, monkeypatch):
    """Every frame, those that play kept passes among them, is the picture the calls of ``OpenGL.vk`` draw."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    taped, reused = frames_of(LIGHTING[lighting], True, monkeypatch)
    called, none = frames_of(LIGHTING[lighting], False, monkeypatch)
    assert none == 0 and (reused > 0 or lighting == 'plain')
    assert [int(each) for each in np.abs(taped.astype(int) - called.astype(int)).max(axis=(1, 2, 3))] == [0] * len(taped)
    assert taped[0].std() > 5
