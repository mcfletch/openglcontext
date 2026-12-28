"""A frame as a list of its passes (``render/framelist.py``): what each pass draws into and reads, and the commands it plays into a device's frame."""
import dataclasses

import numpy as np
import pytest

from OpenGLContext.render.device import BindGroup, ComputePassEncoder, Frame, Readback, RenderPassEncoder
from OpenGLContext.render.framelist import FrameList


class Texture:
    """A texture of 4 bytes a texel, by name."""

    def __init__(self, name, width=4, height=4):
        self.name, self.width, self.height = name, width, height

    def __repr__(self):
        return self.name


class Group(BindGroup):
    def __init__(self, *textures):
        self.shown = textures

    def textures(self):
        return self.shown


class Encoder:
    def __init__(self, log):
        self.log = log

    def __getattr__(self, name):
        return lambda *given, **named: self.log.append((name, given, named))


class Pass(Encoder):
    def __init__(self, log, kind, given, named):
        super().__init__(log)
        self.kind = kind
        log.append((kind, given, named))

    def __enter__(self):
        return self

    def __exit__(self, *exception):
        self.log.append(('end', (), {}))


class Read(Readback):
    def ready(self):
        return True

    def result(self):
        return ['texels']

    def release(self):
        self.released = True


class Recording(Frame):
    """A frame that lists the calls made of it."""

    def __init__(self):
        self.log, self.held, self.read = [], [], Read()

    def hold(self, group):
        self.held.append(group)

    def render_pass(self, *given, **named):
        return Pass(self.log, 'render', given, named)

    def compute_pass(self, *given, **named):
        return Pass(self.log, 'compute', given, named)

    def read_texels(self, reads):
        self.log.append(('read_texels', (reads,), {}))
        return self.read

    def _logged(name):
        return lambda self, *given, **named: self.log.append((name, given, named))

    stamp, resolve, copy_buffer, copy_texture = map(_logged, ('stamp', 'resolve', 'copy_buffer', 'copy_texture'))
    reset_occlusion, resolve_occlusion = map(_logged, ('reset_occlusion', 'resolve_occlusion'))


@pytest.fixture
def recording():
    return Recording()


def test_nothing_is_recorded_until_the_list_is_played_and_then_in_order(recording):
    frame, colour, depth = FrameList(recording), Texture('colour'), Texture('depth')
    frame.stamp('timer', 0)
    with frame.render_pass(colour, depth, clear=None) as encoder:
        encoder.set_pipeline('lit')
        encoder.draw(3)
    with frame.compute_pass(writes=(colour,)) as encoder:
        encoder.set_pipeline('blur')
        encoder.dispatch(2, 2)
    frame.copy_texture(colour, depth, 4, 4)
    assert recording.log == []
    frame.play()
    assert [name for name, _given, _named in recording.log] == [
        'stamp', 'render', 'set_pipeline', 'draw', 'end', 'compute', 'set_pipeline', 'dispatch', 'end', 'copy_texture']
    assert recording.log[1] == ('render', (colour, depth), {'clear': None})


def test_the_body_of_a_pass_runs_where_it_is_written(recording):
    frame, order = FrameList(recording), []
    with frame.render_pass(Texture('colour')) as encoder:
        order.append('body')
        encoder.draw(3)
    order.append('after')
    frame.play()
    assert order == ['body', 'after']


def test_a_pass_whose_body_raises_is_not_in_the_list(recording):
    frame = FrameList(recording)
    with pytest.raises(ZeroDivisionError), frame.render_pass(Texture('colour')):
        raise ZeroDivisionError
    assert frame.passes == []


def test_a_group_is_held_as_it_is_bound(recording):
    """A device writes a group in place where no frame holds it, so one that is bound is held before the list is played."""
    first, shared = Group(), Group()
    frame = FrameList(recording)
    with frame.render_pass(Texture('colour')) as encoder:
        encoder.set_bind_group(0, first)
        encoder.draw_mesh_rows([[(0, shared, ())]], [], np.zeros((0, 10)))
    assert recording.held == [first, shared]


def test_lists_changed_after_the_call_are_played_as_they_were_given(recording):
    shared, plans = [[(0, Group(), ())]], ['plan']
    given = list(shared), list(plans)
    frame = FrameList(recording)
    with frame.render_pass(Texture('colour')) as encoder:
        encoder.draw_run_rows(shared, plans, 'rows', 'indirect')
    shared.clear()
    plans.clear()
    frame.play()
    [drawn] = [each for each in recording.log if each[0] == 'draw_run_rows']
    assert drawn[1][:2] == given


def test_lists_a_pass_is_opened_with_are_played_as_they_were_given(recording):
    """A pass keeps its own copy of the targets and clear values, as numbers and tuples whatever they were given as."""
    frame = FrameList(recording)
    first, second = Texture('first'), Texture('second')
    extra, clears, clear, writes = [second], [[0.0, 0.5]], np.array([1.0, 0.25]), [first]
    with frame.render_pass(first, None, clear=clear, extra_colors=extra, extra_clears=clears):
        pass
    with frame.compute_pass(writes):
        pass
    clear[0] = 0.0
    clears[0][0] = 9.0
    for each in (extra, clears, writes):
        each.clear()
    frame.play()
    assert recording.log[0] == ('render', (first, None), {'clear': (1.0, 0.25), 'extra_colors': (second,), 'extra_clears': ((0.0, 0.5),)})
    assert recording.log[2] == ('compute', (), {'writes': (first,)})


def test_a_read_back_is_answered_once_the_list_is_played(recording):
    frame = FrameList(recording)
    read = frame.read_texels([('picture', [(0, 0)])])
    assert not read.ready()
    with pytest.raises(RuntimeError, match='not been played'):
        read.result()
    frame.play()
    assert read.ready() and read.result() == ['texels']
    read.release()
    assert recording.read.released


def test_a_read_back_let_go_before_the_list_is_played_is_let_go_of_the_device_too(recording):
    frame = FrameList(recording)
    frame.read_texels([]).release()
    frame.play()
    assert recording.read.released


def test_a_list_is_played_once(recording):
    frame = FrameList(recording)
    frame.play()
    with pytest.raises(ValueError, match='played already'):
        frame.play()
    with pytest.raises(ValueError, match='played already'):
        frame.render_pass(Texture('colour'))


def test_what_a_pass_reads_and_writes(recording):
    colour, extra, depth, picture, history, storage = map(Texture, ('colour', 'extra', 'depth', 'picture', 'history', 'storage'))
    frame = FrameList(recording)
    with frame.render_pass(colour, depth, clear=None, extra_colors=(extra,), extra_clears=((0, 0, 0, 0),), depth_read_only=True) as encoder:
        encoder.set_bind_group(0, Group(picture, depth))
        encoder.set_bind_group(1, Group(picture))
        encoder.draw_runs([(2, Group(history), ())], [])
    with frame.compute_pass(writes=(storage,)) as encoder:
        encoder.set_bind_group(0, Group(storage, colour))
    drawn, computed = frame.passes
    assert drawn.kind == 'render' and drawn.recorder == 'test_frame_list.test_what_a_pass_reads_and_writes'
    assert drawn.writes() == (colour, extra)
    assert set(drawn.reads()) == {colour, depth, picture, history} and len(drawn.reads()) == 4
    assert computed.kind == 'compute' and computed.writes() == (storage,) and computed.reads() == (colour,)


@pytest.mark.parametrize('named, written, read', [
    ({}, True, False), ({'keep_depth': True}, True, True), ({'depth_read_only': True}, False, True)])
def test_the_depth_a_pass_clears_keeps_or_only_tests(recording, named, written, read):
    depth = Texture('depth')
    frame = FrameList(recording)
    with frame.render_pass(None, depth, **named):
        pass
    [each] = frame.passes
    assert (depth in each.writes(), depth in each.reads()) == (written, read)


def test_a_texture_is_carried_where_the_frame_reads_it_before_it_writes_it(recording):
    history, lit, output = map(Texture, ('history', 'lit', 'output'))
    frame = FrameList(recording)
    with frame.render_pass(lit):
        pass
    with frame.render_pass(output) as encoder:
        encoder.set_bind_group(0, Group(history, lit))
    frame.copy_texture(output, history, 4, 4)
    assert frame.carried() == {history}


def test_the_life_of_a_target_is_from_its_first_pass_to_the_last_that_reads_it(recording):
    first, second, third, history = map(Texture, ('first', 'second', 'third', 'history'))
    frame = FrameList(recording)
    with frame.render_pass(first):
        pass
    with frame.render_pass(second) as encoder:
        encoder.set_bind_group(0, Group(first, history))
    with frame.render_pass(third) as encoder:
        encoder.set_bind_group(0, Group(second))
    with frame.render_pass(history) as encoder:
        encoder.set_bind_group(0, Group(third))
    assert frame.lives() == {first: (0, 1), second: (1, 2), third: (2, 3)}


def test_every_command_of_an_encoder_is_captured():
    """A command the interface gains is one the list would otherwise run through the interface's fallback, or refuse."""
    from OpenGLContext.render import framelist

    for encoder, capture in ((RenderPassEncoder, framelist.RenderCapture), (ComputePassEncoder, framelist.ComputeCapture)):
        for name in vars(encoder):
            if not name.startswith('_'):
                assert name in vars(capture), name


def test_every_command_of_a_frame_is_listed():
    """``replay`` records a pass through the commands, and is no command of its own."""
    for name in (name for name, value in vars(Frame).items() if callable(value)):
        if not name.startswith('_') and name != 'replay':
            assert name in vars(FrameList), name


def test_giving_up_the_list_gives_up_the_frame(recording):
    given_up = []
    recording.abandon = lambda: given_up.append(True)
    FrameList(recording).abandon()
    assert given_up == [True]


@pytest.mark.parametrize('api', ['webgpu', 'vulkan'])
def test_a_group_answers_the_textures_it_shows(api):
    from OpenGLContext.testing.glcontext import api_unavailable
    from OpenGLContext.testing.scenes import drawn_image, scene_context
    from OpenGLContext.render import framelist
    from tests.helpers import scenes as webgpu_scenes

    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    lists, play = [], framelist.FrameList.play
    patch = pytest.MonkeyPatch()
    patch.setattr(framelist.FrameList, 'play', lambda self: lists.append(self) or play(self))
    try:
        with scene_context(webgpu_scenes.box(), size=(32, 32), api=api, ibl='off', bloom=True) as context:
            drawn_image(context)
    finally:
        patch.undo()
    frame = max(lists, key=lambda each: len(each.passes))
    drawn = {each for one in frame.passes for each in one.writes()}
    assert len(drawn) >= 2 and any(drawn & set(each.reads()) for each in frame.passes[1:])
    assert dataclasses.is_dataclass(frame.passes[0])


def test_a_group_is_held_once_however_many_passes_bind_it():
    class Held(Frame):
        def __init__(self):
            self.groups = []

        def hold(self, group):
            self.groups.append(group)

    Held.__abstractmethods__ = frozenset()
    device, group, other = Held(), BindGroup(), BindGroup()
    frame = FrameList(device)
    for _ in range(3):
        with frame.render_pass(Texture('colour')) as encoder:
            encoder.set_bind_group(0, group)
        with frame.compute_pass() as encoder:
            encoder.set_bind_group(0, other)
    assert device.groups == [group, other]
