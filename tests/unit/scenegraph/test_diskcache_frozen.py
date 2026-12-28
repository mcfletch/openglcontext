"""Cache keys for code that is not in files of its own: a zipped or frozen application."""
import importlib
import sys
import zipfile

import numpy as np
import pytest

from OpenGLContext import diskcache

SOURCE = '''
from OpenGLContext import diskcache

CALLS = []

@diskcache.cached_array('frozen-test')
def ramp(length=4):
    CALLS.append(length)
    import numpy as np
    return np.arange(length)
'''


@pytest.fixture
def zipped(tmp_path, monkeypatch):
    """Import a module, or a package, from a zip archive: ``zipped(name, {path: source})``"""
    made = []

    def import_from_zip(name, files):
        archive = tmp_path / ('%s.zip' % len(made))
        with zipfile.ZipFile(archive, 'w') as target:
            for path, source in files.items():
                target.writestr(path, source)
        monkeypatch.syspath_prepend(str(archive))
        importlib.invalidate_caches()
        for loaded in [n for n in sys.modules if n.split('.')[0] == name]:
            monkeypatch.delitem(sys.modules, loaded)
        made.append(name)
        return importlib.import_module(name)

    yield import_from_zip
    for name in [n for n in sys.modules if n.split('.')[0] in made]:
        del sys.modules[name]


@pytest.fixture
def cache_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(diskcache, '_DEFAULTS', {'frozen-test': diskcache.DiskCache(str(tmp_path / 'cache'))})
    diskcache.enable()


def test_a_zipped_module_is_fingerprinted_by_its_loaders_source(zipped):
    first = diskcache.fingerprint(zipped('frozen_mod', {'frozen_mod.py': 'A = 1\n'}))
    second = diskcache.fingerprint(zipped('frozen_mod', {'frozen_mod.py': 'A = 2\n'}))
    assert first != second


def test_a_zipped_package_is_fingerprinted_by_every_module_in_it(zipped):
    first = diskcache.fingerprint(zipped('frozen_pkg', {'frozen_pkg/__init__.py': '', 'frozen_pkg/part.py': 'A = 1\n'}))
    second = diskcache.fingerprint(zipped('frozen_pkg', {'frozen_pkg/__init__.py': '', 'frozen_pkg/part.py': 'A = 2\n'}))
    assert first != second


def test_an_array_made_by_zipped_code_is_cached(zipped, cache_directory):
    module = zipped('frozen_ramp', {'frozen_ramp.py': SOURCE})
    assert np.array_equal(module.ramp(), np.arange(4))
    assert np.array_equal(module.ramp(), np.arange(4))
    assert module.CALLS == [4]


class _NoSource:
    """A loader that has no source to give, as a frozen application's compiled modules have none"""

    def get_source(self, name):
        return None


def _frozen(monkeypatch, name):
    module = importlib.import_module(name)
    monkeypatch.setattr(module, '__file__', '/nowhere/in/the/application.pyc')
    monkeypatch.setattr(module, '__loader__', _NoSource())
    return module


def test_a_module_with_no_source_is_fingerprinted_by_its_distributions_version(monkeypatch):
    module = _frozen(monkeypatch, 'OpenGLContext.noise')
    monkeypatch.setattr(diskcache, '_distribution_version', lambda name: '1.0')
    first = diskcache.fingerprint(module)
    monkeypatch.setattr(diskcache, '_distribution_version', lambda name: '1.1')
    assert diskcache.fingerprint(module) != first


def test_the_version_of_an_installed_distribution_is_found():
    assert diskcache._distribution_version('numpy') == np.__version__


def test_code_that_nothing_identifies_is_not_cached(monkeypatch, zipped, cache_directory):
    module = zipped('frozen_unknown', {'frozen_unknown.py': SOURCE})
    monkeypatch.setattr(module, '__file__', '/nowhere/in/the/application.pyc')
    monkeypatch.setattr(module, '__loader__', _NoSource())
    module.ramp()
    module.ramp()
    assert module.CALLS == [4, 4]


def test_no_key_is_made_while_the_cache_is_disabled(monkeypatch, zipped):
    module = zipped('frozen_off', {'frozen_off.py': SOURCE})
    monkeypatch.setattr(diskcache, 'fingerprint', lambda *sources: pytest.fail('a fingerprint was made'))
    monkeypatch.setattr(diskcache, '_DISABLED', True)
    assert np.array_equal(module.ramp(), np.arange(4))


def test_no_key_is_made_for_surface_images_while_the_cache_is_disabled(monkeypatch):
    from OpenGLContext.scenegraph import surfaces

    monkeypatch.setattr(diskcache, '_DISABLED', True)
    monkeypatch.setattr(diskcache, 'fingerprint', lambda *sources: pytest.fail('a fingerprint was made'))
    monkeypatch.setattr(surfaces, 'images', lambda maps, relief: (np.zeros(1), np.ones(1), np.zeros(1)))
    recipe = surfaces.MapRecipe(dict)
    assert len(recipe.images()) == 3
    recipe.store()
