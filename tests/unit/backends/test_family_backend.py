"""``FamilyBackend``: the shared half of the gl and gles backend objects, built over modules that need no graphics API."""
import pytest

from OpenGLContext.backends.common.family import FamilyBackend
from OpenGLContext.testing import conformance


class Anything:
    """A module that has every name asked of it, each one an object of its own that stays the same and reads as 0 where a number is wanted."""

    def __init__(self, label):
        self.label = label

    def __int__(self):
        return 0

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)
        found = object.__new__(Anything)
        found.label = '%s.%s' % (self.label, name)
        setattr(self, name, found)
        return found


class Platform:
    def __init__(self, handle=0):
        self.handle = handle

    def GetCurrentContext(self):
        if isinstance(self.handle, Exception):
            raise self.handle
        return self.handle


class Fake(FamilyBackend):
    api = 'fake'

    def __init__(self, platform=None):
        self.modules = {name: Anything(name) for name in (
            'immediate', 'extensions', 'shaders', 'resources', 'draws', 'programs', 'targets', 'uniforms', 'depthprobe')}
        super().__init__(binding=Anything('binding'), platform=platform or Platform(), report_kind='XX', api_error=KeyError,
                         **self.modules)


@pytest.fixture
def backend():
    return Fake()


class TestDelegation:
    def test_every_method_of_the_protocols_is_there_but_the_two_that_differ_between_apis(self, backend):
        missing = [(protocol.__name__, name) for protocol in conformance.FAMILY_PROTOCOLS
                   for name in conformance.protocol_methods(protocol)
                   if not hasattr(backend, name) and name not in ('translate_shader', 'read_state')]
        assert missing == []

    def test_a_resource_verb_is_the_kits(self, backend):
        assert backend.create_buffer is backend.modules['resources'].KIT.create_buffer
        assert backend.resource_kit is backend.modules['resources'].KIT

    def test_a_context_verb_is_the_modules_function_and_not_the_kits(self, backend):
        assert backend.bind_context is backend.modules['resources'].bind_context
        assert backend.share_context is backend.modules['resources'].share_context

    def test_the_draw_program_and_target_verbs_are_their_kits(self, backend):
        assert backend.draw_arrays is backend.modules['draws'].KIT.draw_arrays
        assert backend.create_program is backend.modules['programs'].KIT.create_program
        assert backend.create_target is backend.modules['targets'].KIT.create_target
        assert (backend.draw_kit, backend.program_kit, backend.target_kit) == (
            backend.modules['draws'].KIT, backend.modules['programs'].KIT, backend.modules['targets'].KIT)

    def test_an_immediate_call_is_the_modules_function(self, backend):
        assert backend.depth_range is backend.modules['immediate'].depth_range
        assert backend.set_srgb_framebuffer is backend.modules['immediate'].set_srgb_framebuffer

    def test_the_uniform_calls_are_named_as_the_protocol_names_them(self, backend):
        uniforms = backend.modules['uniforms']
        assert backend.make_uniform_buffer is uniforms.UniformBuffer
        assert backend.bind_uniform_blocks is uniforms.bind_blocks
        assert backend.set_foreign is uniforms.set_foreign

    def test_the_shader_extension_and_probe_calls_are_the_modules(self, backend):
        assert backend.compile_program is backend.modules['shaders'].compile_program
        assert backend.list_extensions is backend.modules['extensions'].list_extensions
        assert backend.depth_probe is backend.modules['depthprobe'].DepthProbe

    def test_the_api_error_is_the_class_given(self, backend):
        assert backend.api_error is KeyError


class TestWhatTheContextAnswers:
    def test_the_context_key_is_the_platforms_handle(self):
        assert Fake(Platform(1234)).context_key() == 1234

    def test_no_context_is_none(self):
        assert Fake(Platform(0)).context_key() is None

    def test_a_platform_that_cannot_say_is_no_context(self):
        assert Fake(Platform(RuntimeError('no platform yet'))).context_key() is None

    def test_a_state_cache_is_made_over_the_binding(self, backend):
        assert backend.make_state_cache().api is backend._binding

    def test_the_driver_report_names_the_api_where_no_context_is_current(self):
        class Bare:
            GL_VERSION = 1

            @staticmethod
            def glGetString(name):
                return None

        class Empty(Fake):
            def __init__(self):
                super().__init__()
                self._binding = Bare

        with pytest.raises(ValueError, match='no XX context is current'):
            Empty().read_driver()
