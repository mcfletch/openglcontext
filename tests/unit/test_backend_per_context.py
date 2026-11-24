"""What a backend kit learns from a context is kept for that context and for no other.

A kit is one object for the process, over one binding.  Two contexts of the same API can differ
(ES 3.1 and ES 3.2, a second GPU, a software rasteriser), so an answer a kit read from the first
one it met is wrong for the second.  The binding here is a stand-in that answers as each context
is told to, with no graphics API.
"""
from OpenGLContext.backends.common.draws import DrawKit
from OpenGLContext.backends.common.uniforms import UniformBuffer, check_block_size
import pytest

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import UniformBlockLayout, UniformField, UniformType

from tests.unit.test_render_backend import FakeBackend, clean_activation  # noqa: F401 the fixture the cases here share


class Entry:
    """An entry point of the binding that exists for some contexts and not for others."""

    def __init__(self, binding, name):
        self.binding = binding
        self.name = name

    def __bool__(self):
        return self.name in self.binding.present

    def __call__(self, *args):
        self.binding.calls.append((self.name, args))
        return self.binding.answers.get(self.name, 1)


class Binding:
    """Answers every ``GL_`` name with a number, and every ``gl`` call by recording it."""

    def __init__(self):
        self.present = set()
        self.answers = {}
        self.calls = []
        self._numbers = {}

    def __getattr__(self, name):
        if name.startswith('GL_'):
            return self._numbers.setdefault(name, len(self._numbers) + 1)
        if name.startswith('gl'):
            return Entry(self, name)
        raise AttributeError(name)


def activation_of(api='gl'):
    return render_backend.activate(FakeBackend(api=api))


class TestTheDrawKitAsksEachContext:
    def test_a_call_one_context_lacks_is_present_for_the_next(self):
        binding = Binding()
        kit = DrawKit(binding, None)
        older = activation_of()
        assert not kit.has('glDrawElementsBaseVertex')
        binding.present.add('glDrawElementsBaseVertex')
        newer = activation_of()
        assert kit.has('glDrawElementsBaseVertex')
        older.enter()
        assert not kit.has('glDrawElementsBaseVertex'), 'the first context keeps its own answer'
        newer.enter()
        assert kit.has('glDrawElementsBaseVertex')

    def test_an_answer_is_read_from_the_binding_once_per_context(self):
        binding = Binding()
        binding.present.add('glMultiDrawArrays')
        kit = DrawKit(binding, None)
        activation_of()
        reads = []
        original = Entry.__bool__
        Entry.__bool__ = lambda self: reads.append(self.name) or original(self)
        try:
            for _ in range(5):
                assert kit.has('glMultiDrawArrays')
        finally:
            Entry.__bool__ = original
        assert reads == ['glMultiDrawArrays']

    def test_a_thread_with_no_activation_is_answered_and_nothing_is_kept_for_it(self):
        binding = Binding()
        kit = DrawKit(binding, None)
        render_backend._local.activation = None
        assert not kit.has('glDrawArraysIndirect')
        binding.present.add('glDrawArraysIndirect')
        assert kit.has('glDrawArraysIndirect')


def layout():
    return UniformBlockLayout.std140([UniformField('x', UniformType.FLOAT)])


class TestTheUniformBufferStrideIsThisContexts:
    def make(self, binding, alignment, records=4):
        binding.answers['glGetIntegerv'] = alignment
        return type('Buffer', (UniformBuffer,), {'api': binding})(layout(), records)

    def test_the_offset_alignment_is_read_for_each_context(self):
        binding = Binding()
        activation_of()
        small = self.make(binding, 16)
        activation_of()
        large = self.make(binding, 256)
        assert small.stride == 16
        assert large.stride == 256, 'a record must start at a multiple of this context\'s alignment'

    def test_a_context_is_asked_once(self):
        binding = Binding()
        activation_of()
        self.make(binding, 64)
        self.make(binding, 64)
        asked = [call for call in binding.calls if call[0] == 'glGetIntegerv']
        assert len(asked) == 1


def test_a_second_context_does_not_see_the_first_contexts_table():
    binding = Binding()
    first = activation_of()
    table = render_backend.memo(binding)
    table['x'] = 1
    second = activation_of()
    assert render_backend.memo(binding) == {}
    first.enter()
    assert render_backend.memo(binding) is table
    first.close()
    second.close()
    assert render_backend.memo(binding) is None


class TestTheDriversBlockSize:
    LAYOUT = UniformBlockLayout.std140([UniformField('a', UniformType.VEC4), UniformField('b', UniformType.FLOAT)])

    def test_the_layouts_size_is_accepted(self):
        assert self.LAYOUT.size == 32
        check_block_size('Block', 32, self.LAYOUT)

    def test_the_end_of_the_last_member_is_accepted(self):
        check_block_size('Block', 20, self.LAYOUT)

    @pytest.mark.parametrize('size', [16, 36, 48, 0])
    def test_a_size_that_is_a_different_declaration_is_refused(self, size):
        with pytest.raises(RuntimeError, match='Block'):
            check_block_size('Block', size, self.LAYOUT)


class TestDeleting:
    def test_a_deleted_buffer_holds_no_records(self):
        binding = Binding()
        binding.answers['glGetIntegerv'] = 16
        activation_of()
        buffer = type('Buffer', (UniformBuffer,), {'api': binding})(layout(), 4)
        from OpenGLContext.render.uniforms import UniformValues
        values = UniformValues(layout())
        buffer.push(values, 3)
        assert buffer._records  # noqa: SLF001 the record table is what the case is about
        buffer.delete()
        assert buffer.name == 0 and not buffer._records  # noqa: SLF001 as above


class OtherApiBackend(FakeBackend):
    """A backend whose state cache belongs to another binding than the kit's."""

    def make_state_cache(self):
        return type('Cache', (), {'api': object()})()


class TestTheTargetKitsFallbackCache:
    def test_each_thread_has_a_cache_of_its_own(self):
        import threading

        from OpenGLContext.backends.common.targets import TargetKit

        kit = TargetKit(Binding(), None)
        found = {}

        def ask(name):
            render_backend.activate(OtherApiBackend(api='gles'))
            found[name] = (kit.cache(), kit.cache())

        threads = [threading.Thread(target=ask, args=(name,)) for name in ('a', 'b')]
        for thread in threads:
            thread.start()
            thread.join()
        assert found['a'][0] is found['a'][1]
        assert found['a'][0] is not found['b'][0]


def test_a_backend_with_no_state_cache_says_so():
    from OpenGLContext.render.device import DeviceUnavailable

    activation = render_backend.activate(FakeBackend(api='webgpu'))
    with pytest.raises(DeviceUnavailable, match='webgpu'):
        activation.state()
    with pytest.raises(DeviceUnavailable):
        render_backend.current_state()
