"""The engine's plug-in registry: names registered as dotted paths and imported when something matches."""
import subprocess
import sys
from typing import ClassVar

import pytest

from OpenGLContext import plugins


class Kind(plugins.Plugin):
    registry: ClassVar[list[plugins.Plugin]] = []


class OtherKind(plugins.Plugin):
    registry: ClassVar[list[plugins.Plugin]] = []


@pytest.fixture(autouse=True)
def empty_registries():
    saved = (Kind.registry[:], OtherKind.registry[:])
    Kind.registry.clear()
    OtherKind.registry.clear()
    yield
    Kind.registry[:] = saved[0]
    OtherKind.registry[:] = saved[1]


class TestRegistering:
    def test_a_plugin_joins_the_registry_of_its_class_and_no_other(self):
        entry = Kind('one', 'os.path.join', extra=7)
        assert Kind.all() == [entry] and OtherKind.all() == []
        assert entry.extra == 7

    def test_all_answers_a_copy(self):
        Kind('one', 'os.path.join')
        Kind.all().clear()
        assert len(Kind.all()) == 1

    def test_by_name_finds_the_entry_or_none(self):
        entry = Kind('one', 'os.path.join')
        assert Kind.by_name('one') is entry
        assert Kind.by_name('two') is None


class TestLoading:
    def test_load_imports_the_dotted_path(self):
        import os.path

        assert Kind('join', 'os.path.join').load() is os.path.join

    def test_load_of_a_missing_module_logs_and_answers_none(self, caplog):
        assert Kind('gone', 'no_such_module_here.thing').load() is None
        assert 'Unable to import no_such_module_here.thing' in caplog.text

    def test_import_by_name_raises_for_a_missing_name(self):
        with pytest.raises(AttributeError):
            plugins.importByName('os.path.no_such_name')


class TestRegisteredModules:
    def test_the_modules_of_every_registry_are_listed_sorted_and_once(self):
        Kind('a', 'pkg.mod.one')
        Kind('b', 'pkg.mod.two')
        OtherKind('c', 'other.mod.three')
        Kind('d', 'bare')
        found = plugins.registered_modules()
        assert [name for name in found if name in ('other.mod', 'pkg.mod')] == ['other.mod', 'pkg.mod']
        assert found == sorted(set(found))

    def test_a_prefix_selects_whole_dotted_components(self):
        Kind('a', 'pkg.mod.one')
        Kind('b', 'pkgextra.mod.two')
        assert plugins.registered_modules('pkg') == ['pkg.mod']

    def test_the_engine_registers_its_own_nodes_and_loaders(self):
        import OpenGLContext.scenegraph.basenodes  # noqa: F401  imported for its registrations

        modules = plugins.registered_modules('OpenGLContext')
        assert modules and all(name.startswith('OpenGLContext') for name in modules)


def test_the_registry_loads_no_graphics_binding():
    code = 'import sys; import OpenGLContext.plugins; sys.exit(1 if "OpenGL" in sys.modules else 0)'
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
