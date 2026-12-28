"""Linked programs kept as the driver's binaries and linked from them at the next start."""
import os

import numpy as np
import pytest

from OpenGLContext import diskcache
from OpenGLContext.backends.common import programbinaries
from OpenGLContext.backends.common.programbinaries import ProgramBinaries
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import ProgramDescription, ShaderStage, ShaderStageSource
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window

VERTEX = """#version 330 core
layout(location = 0) in vec2 aTexCoord;
uniform mat4 modelViewMatrix;
void main() { gl_Position = modelViewMatrix * vec4(aTexCoord, 0.0, 1.0); }
"""

FRAGMENT = """#version 330 core
out vec4 colour;
uniform vec4 tint;
void main() { colour = tint; }
"""

STAGES = [('vertex', VERTEX), ('fragment', FRAGMENT)]


def description(fragment=FRAGMENT):
    return ProgramDescription((
        ShaderStageSource(ShaderStage.VERTEX, VERTEX),
        ShaderStageSource(ShaderStage.FRAGMENT, fragment),
    ))


@pytest.fixture(params=['gl', 'gles'])
def backend(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with hidden_window('program binaries', size=(32, 32), api=request.param):
        yield render_backend.current_gl()


@pytest.fixture
def binaries(backend, tmp_path):
    found = ProgramBinaries.for_api(backend.resource_kit.api, backend.api_error, str(tmp_path / 'programs'))
    if found is None:
        pytest.skip('the binding has no program binaries')
    if not int(found.api.glGetIntegerv(found.api.GL_NUM_PROGRAM_BINARY_FORMATS)):
        pytest.skip('the driver gives no program binaries')
    return found


class TestTheDirectory:
    def test_a_named_directory_is_used(self, tmp_path):
        assert programbinaries.directory(str(tmp_path)) == str(tmp_path)

    @pytest.mark.parametrize('value', ['0', 'off', 'false', 'OFF'])
    def test_the_cache_is_turned_off(self, value):
        assert programbinaries.directory(value) is None

    def test_by_default_it_is_in_the_users_cache_directory(self, tmp_path, monkeypatch):
        monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path))
        monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
        assert programbinaries.directory('') == str(tmp_path / 'OpenGLContext' / 'programs')

    def test_the_variable_names_it(self, tmp_path, monkeypatch):
        monkeypatch.setenv(programbinaries.ENVIRONMENT, str(tmp_path))
        assert programbinaries.directory() == str(tmp_path)


class Driver:
    """A binding with the driver's three strings and the program-binary entry points."""

    GL_VENDOR, GL_RENDERER, GL_VERSION = 1, 2, 3

    def __init__(self, renderer=b'GPU'):
        self.strings = {1: b'Vendor', 2: renderer, 3: b'4.6'}

    def glGetString(self, name):
        return self.strings[name]

    def glGetProgramBinary(self, *args):
        raise AssertionError('not called')

    glProgramBinary = glProgramParameteri = glGetProgramBinary


class TestTheKey:
    def key(self, driver=None, stages=STAGES, attributes=None, outputs=()):
        binaries = ProgramBinaries(driver or Driver(), diskcache.DiskCache(None), RuntimeError)
        return binaries.key(stages, attributes or {}, outputs)

    def test_the_same_link_has_the_same_key(self):
        assert self.key() == self.key()

    @pytest.mark.parametrize('change', [
        {'driver': Driver(renderer=b'Another GPU')},
        {'stages': [('vertex', VERTEX), ('fragment', FRAGMENT.replace('tint', 'shade'))]},
        {'stages': [('vertex', VERTEX), ('geometry', FRAGMENT)]},
        {'attributes': {'aTexCoord': 1}},
        {'outputs': ('colour',)},
    ], ids=['driver', 'text', 'stage', 'attributes', 'outputs'])
    def test_every_input_of_the_link_changes_the_key(self, change):
        assert self.key(**change) != self.key()


class TestWhereThereAreNone:
    def test_a_cache_turned_off_keeps_nothing(self, monkeypatch):
        assert ProgramBinaries.for_api(Driver(), RuntimeError, 'off') is None
        monkeypatch.setenv(programbinaries.ENVIRONMENT, '0')
        assert ProgramBinaries.for_api(Driver(), RuntimeError) is None

    def test_a_cache_that_is_on_is_made_in_its_directory(self, tmp_path):
        found = ProgramBinaries.for_api(Driver(), RuntimeError, str(tmp_path))
        assert found is not None and found.cache.directory == str(tmp_path)

    def test_a_binding_without_the_entry_points_keeps_nothing(self, tmp_path):
        assert ProgramBinaries.for_api(object(), RuntimeError, str(tmp_path)) is None


class TestKeepingABinary:
    def test_a_program_linked_once_is_linked_from_its_binary(self, backend, binaries):
        api = binaries.api
        key = binaries.key(STAGES, {}, ())
        program = backend.create_program(description())
        assert binaries.store(program.id, key)
        fresh = api.glCreateProgram()
        try:
            assert binaries.load(fresh, key)
            assert api.glGetUniformLocation(fresh, 'tint') >= 0
        finally:
            api.glDeleteProgram(fresh)

    def test_a_link_with_nothing_kept_is_not_loaded(self, binaries):
        fresh = binaries.api.glCreateProgram()
        try:
            assert not binaries.load(fresh, binaries.key(STAGES, {}, ()))
        finally:
            binaries.api.glDeleteProgram(fresh)

    def test_a_binary_the_driver_refuses_is_removed(self, binaries):
        key = binaries.key(STAGES, {}, ())
        binaries.cache.store(key, diskcache.Entry({'binary': np.arange(64, dtype=np.uint8)}, {'format': 12345}))
        fresh = binaries.api.glCreateProgram()
        try:
            assert not binaries.load(fresh, key)
        finally:
            binaries.api.glDeleteProgram(fresh)
        assert key not in binaries.cache


@pytest.fixture
def kept(backend, binaries, monkeypatch):
    """The backend's programs kept in the directory of ``binaries``; the count of stages compiled, by the kit."""
    from OpenGLContext import renderoptions  # noqa: PLC0415 - the memo of the variable
    monkeypatch.setenv(programbinaries.ENVIRONMENT, binaries.cache.directory)
    renderoptions.reset_env_cache()
    kit = backend.create_program(description()).kit
    compiled = []
    compile_stage = kit._compile

    def counted(*args):
        compiled.append(args[0])
        return compile_stage(*args)

    monkeypatch.setattr(kit, '_compile', counted)
    return compiled


class TestCreatingAProgram:
    def test_a_program_made_again_is_linked_from_its_binary(self, backend, kept):
        program = backend.create_program(description())
        assert kept == []
        assert program.uniforms()['tint'].location >= 0

    def test_another_program_is_compiled(self, backend, kept):
        backend.create_program(description(FRAGMENT.replace('tint', 'shade')))
        assert len(kept) == 2

    def test_a_refused_binary_is_compiled_from_the_sources(self, backend, binaries, kept):
        for name in os.listdir(binaries.cache.directory):
            with open(os.path.join(binaries.cache.directory, name), 'r+b') as entry:
                entry.seek(64)
                entry.write(b'\0' * 64)
        program = backend.create_program(description())
        assert len(kept) == 2
        assert program.uniforms()['tint'].location >= 0
