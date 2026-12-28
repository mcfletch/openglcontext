"""The guard that refuses desktop OpenGL imports in a process that is meant to be OpenGL ES only."""
import contextlib
import importlib
import os
import subprocess
import sys

import pytest

from OpenGLContext.testing import desktopgl
from OpenGLContext.testing.desktopgl import (
    DesktopGLGuard,
    DesktopGLImported,
    desktop_gl_forbidden,
    forbid_desktop_gl,
    is_forbidden,
    run_without_desktop_gl,
)


class TestWhichModulesAreDesktop:
    @pytest.mark.parametrize('name', [
        'OpenGL.GL', 'OpenGL.GL.shaders', 'OpenGL.GL.VERSION.GL_1_1', 'OpenGL.GLU', 'OpenGL.GLUT',
        'OpenGL.raw.GL.VERSION.GL_1_1', 'OpenGL.raw.GL._errors', 'OpenGL.raw.GLU', 'OpenGL.raw.GLUT.fonts',
    ])
    def test_the_desktop_api_modules_are_refused(self, name):
        assert is_forbidden(name)

    @pytest.mark.parametrize('name', [
        'OpenGL', 'OpenGL.GLES2', 'OpenGL.GLES3.images', 'OpenGL.raw.GLES2.VERSION.GLES2_2_0', 'OpenGL.EGL',
        'OpenGL.arrays', 'OpenGL.GLE', 'OpenGL.GLX', 'OpenGLContext.GL',
        'OpenGL.raw.GL', 'OpenGL.raw.GL._types', 'OpenGL.raw.GL._lookupint',
    ])
    def test_es_the_shared_types_and_other_libraries_are_allowed(self, name):
        assert not is_forbidden(name)


class TestTheFinder:
    def test_a_desktop_import_raises_an_import_error_and_is_recorded(self):
        guard = DesktopGLGuard()
        with pytest.raises(DesktopGLImported, match='OpenGL.GLU is desktop OpenGL'):
            guard.find_spec('OpenGL.GLU')
        assert [name for name, _ in guard.refused] == ['OpenGL.GLU']
        assert issubclass(DesktopGLImported, ImportError)

    def test_the_record_names_the_file_and_line_that_asked(self):
        guard = DesktopGLGuard()
        with pytest.raises(DesktopGLImported):
            guard.find_spec('OpenGL.GL')
        assert 'test_desktopgl_guard.py:' in guard.refused[0][1]

    def test_an_allowed_import_is_left_to_the_other_finders(self):
        guard = DesktopGLGuard()
        assert guard.find_spec('OpenGL.GLES3') is None
        assert guard.refused == []

    def test_check_names_every_refused_import(self):
        guard = DesktopGLGuard()
        for name in ('OpenGL.GL', 'OpenGL.GLUT'):
            with pytest.raises(DesktopGLImported):
                guard.find_spec(name)
        with pytest.raises(DesktopGLImported, match='(?s)OpenGL.GL from.*OpenGL.GLUT from'):
            guard.check()

    def test_install_and_remove_put_the_finder_on_the_path_and_take_it_off(self):
        guard = DesktopGLGuard()
        guard.install()
        try:
            assert sys.meta_path[0] is guard
        finally:
            guard.remove()
        assert guard not in sys.meta_path


class TestInAProcessThatImportedDesktopGL:
    @pytest.fixture
    def desktop_modules(self):
        return importlib.import_module('OpenGL.GL'), importlib.import_module('OpenGL.GLU')

    def test_forbid_refuses_to_start_where_desktop_gl_is_already_imported(self, desktop_modules):
        with pytest.raises(DesktopGLImported, match='already imported'):
            forbid_desktop_gl()

    def test_a_block_refuses_the_import_of_a_module_already_loaded(self, desktop_modules):
        with pytest.raises(DesktopGLImported), desktop_gl_forbidden() as guard:
            with contextlib.suppress(DesktopGLImported):      # the code under test swallows it
                importlib.import_module('OpenGL.GL')
            assert [name for name, _ in guard.refused] == ['OpenGL.GL']

    def test_from_import_of_the_package_attribute_is_refused_too(self, desktop_modules):
        with pytest.raises(DesktopGLImported), desktop_gl_forbidden():
            with contextlib.suppress(DesktopGLImported):
                from OpenGL import GLU  # noqa: F401, PLC0415 the import is what is under test

    def test_a_block_that_imports_nothing_desktop_leaves_no_complaint(self, desktop_modules):
        with desktop_gl_forbidden() as guard:
            importlib.import_module('OpenGL.GLES3')
        assert guard.refused == []

    def test_the_modules_are_back_when_the_block_ends(self, desktop_modules):
        gl, glu = desktop_modules
        import OpenGL
        with desktop_gl_forbidden():
            assert 'OpenGL.GL' not in sys.modules
        assert sys.modules['OpenGL.GL'] is gl and sys.modules['OpenGL.GLU'] is glu
        assert OpenGL.GL is gl and OpenGL.GLU is glu

    def test_the_modules_are_back_when_the_block_raises(self, desktop_modules):
        gl, _ = desktop_modules
        with pytest.raises(RuntimeError, match='boom'), desktop_gl_forbidden():
            raise RuntimeError('boom')
        assert sys.modules['OpenGL.GL'] is gl
        assert not any(isinstance(finder, DesktopGLGuard) for finder in sys.meta_path)


class TestTheFixtureAndTheMarker:
    def test_the_fixture_refuses_imports_and_reports_them(self, no_desktop_gl):
        with pytest.raises(DesktopGLImported):
            importlib.import_module('OpenGL.GLUT')
        assert [name for name, _ in no_desktop_gl.refused] == ['OpenGL.GLUT']
        no_desktop_gl.refused.clear()             # so that the fixture's own check passes

    @pytest.mark.no_desktop_gl
    def test_the_marker_installs_the_guard_before_the_test_runs(self):
        assert any(isinstance(finder, DesktopGLGuard) for finder in sys.meta_path)

    def test_a_test_with_neither_has_no_guard(self, request):
        whole_run = getattr(request.config, '_desktop_gl_guard', None)
        assert not any(isinstance(finder, DesktopGLGuard) and finder is not whole_run for finder in sys.meta_path)

    def test_a_marked_test_that_swallowed_a_refusal_fails_at_its_end(self, tmp_path):
        (tmp_path / 'test_swallow.py').write_text(
            'import importlib, pytest\n'
            '@pytest.mark.no_desktop_gl\n'
            'def test_it():\n'
            '    try:\n'
            "        importlib.import_module('OpenGL.GLU')\n"
            '    except ImportError:\n'
            '        pass\n')
        (tmp_path / 'none.ini').write_text('[pytest]\n')
        completed = subprocess.run(
            [sys.executable, '-m', 'pytest', '-p', 'OpenGLContext.testing.plugin', '-p', 'no:cacheprovider',
             '-c', str(tmp_path / 'none.ini'), '--rootdir', str(tmp_path), '-q', str(tmp_path / 'test_swallow.py')],
            capture_output=True, text=True, cwd=str(tmp_path), timeout=300, check=False)
        assert completed.returncode != 0, completed.stdout
        assert 'OpenGL.GLU' in completed.stdout


class TestAWholeRun:
    """``--forbid-desktop-gl`` refuses desktop imports from the first test module on.

    A test that imports desktop OpenGL itself is about desktop OpenGL and is skipped; one that
    reaches it through a library fails.
    """

    def _run(self, tmp_path, *arguments, environment=None):
        (tmp_path / 'none.ini').write_text('[pytest]\n')
        (tmp_path / 'test_module_level.py').write_text('import OpenGL.GLU\n\ndef test_never_reached():\n    pass\n')
        (tmp_path / 'test_at_a_call.py').write_text('def test_imports_when_called():\n    import OpenGL.GLU\n')
        (tmp_path / 'test_es_only.py').write_text('def test_imports_only_es():\n    import OpenGL.GLES3\n')
        (tmp_path / 'lib').mkdir(exist_ok=True)
        (tmp_path / 'lib' / '__init__.py').write_text('')
        (tmp_path / 'lib' / 'engine_part.py').write_text('def reach():\n    import OpenGL.GLU\n')
        (tmp_path / 'test_through_a_library.py').write_text(
            'from lib import engine_part\n\ndef test_reaches_it_through_a_library():\n    engine_part.reach()\n')
        env = dict(os.environ, **(environment or {}))
        return subprocess.run(
            [sys.executable, '-m', 'pytest', '-p', 'OpenGLContext.testing.plugin', '-p', 'no:cacheprovider',
             '-c', str(tmp_path / 'none.ini'), '--rootdir', str(tmp_path), '-q', '-rsf', str(tmp_path), *arguments],
            capture_output=True, text=True, cwd=str(tmp_path), env=env, timeout=300, check=False)

    def test_a_test_about_desktop_gl_is_skipped_and_one_that_reaches_it_through_a_library_fails(self, tmp_path):
        done = self._run(tmp_path, '--forbid-desktop-gl')
        assert '1 failed, 1 passed, 2 skipped' in done.stdout, done.stdout
        assert 'imports desktop OpenGL' in done.stdout
        assert 'FAILED test_through_a_library.py' in done.stdout, done.stdout

    def test_the_environment_asks_for_the_same(self, tmp_path):
        done = self._run(tmp_path, environment={'OPENGLCONTEXT_FORBID_DESKTOP_GL': '1'})
        assert '1 failed, 1 passed, 2 skipped' in done.stdout, done.stdout

    def test_a_run_that_does_not_ask_imports_what_it_likes(self, tmp_path):
        done = self._run(tmp_path)
        assert '4 passed' in done.stdout, done.stdout


class TestUnderTheFlagAGenuineFailureStillFails:
    """Only a test the refused import itself stopped is skipped; a failure of any other kind is a failure."""

    def _run(self, tmp_path, files):
        (tmp_path / 'none.ini').write_text('[pytest]\n')
        for name, text in files.items():
            (tmp_path / name).write_text(text)
        return subprocess.run(
            [sys.executable, '-m', 'pytest', '-p', 'OpenGLContext.testing.plugin', '-p', 'no:cacheprovider',
             '-c', str(tmp_path / 'none.ini'), '--rootdir', str(tmp_path), '-q', '-rsf', '--forbid-desktop-gl',
             str(tmp_path)],
            capture_output=True, text=True, cwd=str(tmp_path), timeout=300, check=False)

    def test_an_assertion_after_a_caught_refusal_fails(self, tmp_path):
        done = self._run(tmp_path, {'test_caught.py': (
            'def test_a_real_defect_after_a_refusal():\n'
            '    try:\n'
            '        import OpenGL.GLU\n'
            '    except ImportError:\n'
            '        pass\n'
            '    assert 1 == 2\n')})
        assert '1 failed' in done.stdout, done.stdout
        assert 'skipped' not in done.stdout.split('\n')[-2], done.stdout

    def test_a_failure_that_names_the_refusal_without_being_one_fails_at_collection(self, tmp_path):
        done = self._run(tmp_path, {'test_named.py': (
            "raise RuntimeError('a message that says DesktopGLImported and is not one')\n")})
        assert 'error' in done.stdout.split('\n')[-2], done.stdout
        assert 'skipped' not in done.stdout.split('\n')[-2], done.stdout

    def test_a_refusal_in_a_test_is_skipped_and_counted(self, tmp_path):
        done = self._run(tmp_path, {
            'test_imports.py': 'def test_it():\n    import OpenGL.GLU\n',
            'test_module.py': 'import OpenGL.GLU\n\ndef test_never():\n    pass\n'})
        assert '2 skipped' in done.stdout, done.stdout
        assert '2 skipped because they import desktop OpenGL' in done.stdout, done.stdout


class TestAnEsOnlyChildProcess:
    def test_code_that_imports_only_es_modules_succeeds(self):
        pytest.importorskip('OpenGL.EGL', reason='PyOpenGL has no EGL library to bind to on this platform', exc_type=ImportError)
        done = run_without_desktop_gl('import OpenGL.GLES3, OpenGL.EGL\nprint("ok")')
        assert done.returncode == 0, done.stderr
        assert 'ok' in done.stdout

    def test_a_desktop_import_fails_the_child_naming_the_module(self):
        done = run_without_desktop_gl('import OpenGL.GL')
        assert done.returncode != 0
        assert 'OpenGL.GL is desktop OpenGL' in done.stderr

    def test_an_import_the_code_swallowed_fails_the_child_all_the_same(self):
        done = run_without_desktop_gl('try:\n    import OpenGL.GLU\nexcept ImportError:\n    pass\n')
        assert done.returncode != 0
        assert 'desktop OpenGL was imported by' in done.stderr

    def test_the_child_is_offscreen_es_with_no_display(self):
        done = run_without_desktop_gl(
            'import os\nprint(os.environ["OPENGLCONTEXT_API"], os.environ.get("DISPLAY"), os.environ.get("WAYLAND_DISPLAY"))',
            environment={'DISPLAY': 'x'})
        assert done.stdout.split() == ['gles', 'x', 'None']

    def test_the_environment_is_the_documented_one(self):
        assert desktopgl.OFFSCREEN_ES_ENVIRONMENT['OPENGLCONTEXT_API'] == 'gles'


def test_the_es_child_opens_no_toolkit_window(monkeypatch):
    """The run's window toolkit does not reach a child that draws offscreen"""
    monkeypatch.setenv('OPENGLCONTEXT_BACKEND', 'glfw')
    result = run_without_desktop_gl('import os\nprint("BACKEND", os.environ.get("OPENGLCONTEXT_BACKEND"))')
    assert 'BACKEND egl' in result.stdout, result.stderr[-4000:]
