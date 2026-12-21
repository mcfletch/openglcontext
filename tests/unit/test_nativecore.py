"""The native core is taken only where it was built for this engine's interface, and only through :mod:`OpenGLContext.nativecore`."""
import ast
import logging
import pathlib
import sys
import types

import pytest

import OpenGLContext
from OpenGLContext import nativecore


def core(**named):
    module = types.ModuleType(nativecore.MODULE)
    module.__dict__.update(named)
    return module


@pytest.fixture
def fresh(monkeypatch):
    """:func:`nativecore.load` asked again, with the variable unset; asked again after the test too."""
    monkeypatch.delenv('OPENGLCONTEXT_NATIVE', raising=False)
    nativecore.load.cache_clear()
    yield monkeypatch
    nativecore.load.cache_clear()


def test_a_core_built_for_this_interface_is_taken():
    module = core(INTERFACE=nativecore.INTERFACE)
    assert nativecore.checked(module) is module


@pytest.mark.parametrize('declared', [{}, {'INTERFACE': nativecore.INTERFACE - 1}, {'INTERFACE': str(nativecore.INTERFACE)}])
def test_a_core_built_for_another_interface_is_refused_with_a_warning(declared, caplog):
    with caplog.at_level(logging.WARNING, logger=nativecore.__name__):
        assert nativecore.checked(core(**declared)) is None
    assert 'native/render_core' in caplog.text


def test_no_core_is_none():
    assert nativecore.checked(None) is None


def test_the_installed_core_is_loaded_once(fresh):
    module = core(INTERFACE=nativecore.INTERFACE)
    fresh.setitem(sys.modules, nativecore.MODULE, module)
    assert nativecore.load() is module
    fresh.setitem(sys.modules, nativecore.MODULE, core())
    assert nativecore.load() is module


def test_a_stale_installed_core_is_not_loaded(fresh):
    fresh.setitem(sys.modules, nativecore.MODULE, core(INTERFACE=nativecore.INTERFACE + 1))
    assert nativecore.load() is None


def test_an_uninstalled_core_is_none(fresh):
    fresh.setitem(sys.modules, nativecore.MODULE, None)
    assert nativecore.load() is None


def test_the_variable_switches_the_core_off(fresh):
    fresh.setitem(sys.modules, nativecore.MODULE, core(INTERFACE=nativecore.INTERFACE))
    fresh.setenv('OPENGLCONTEXT_NATIVE', 'off')
    assert nativecore.load() is None


def test_only_nativecore_imports_the_core():
    root = pathlib.Path(OpenGLContext.__file__).parent
    importers = []
    for path in root.rglob('*.py'):
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else \
                [node.module] if isinstance(node, ast.ImportFrom) else []
            if nativecore.MODULE in names:
                importers.append(path.relative_to(root).as_posix())
    assert importers == ['nativecore.py']
