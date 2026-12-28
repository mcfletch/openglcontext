"""Arrays kept on disk under a key are found again, and only by the key of what they were made from."""
import dataclasses
import os
import sys
import threading
import time

import numpy as np
import pytest

from OpenGLContext import diskcache
from OpenGLContext.diskcache import DiskCache, Entry


@pytest.fixture
def cache(tmp_path):
    return DiskCache(str(tmp_path / 'entries'))


def entry_of(value=1.0):
    return Entry({'colour': np.full((4, 3, 3), value, 'f4'), 'indices': np.arange(10, dtype=np.uint32)}, {'name': 'rock', 'size': (1.0, 2.0)})


class TestAnEntry:
    def test_arrays_and_meta_come_back_as_stored(self, cache):
        key = cache.key('rock')
        assert cache.store(key, entry_of(0.25))
        found = cache.load(key)
        assert found is not None
        assert found.arrays['colour'].dtype == np.dtype('f4')
        assert found.arrays['colour'].shape == (4, 3, 3)
        assert np.array_equal(found.arrays['colour'], np.full((4, 3, 3), 0.25, 'f4'))
        assert np.array_equal(found.arrays['indices'], np.arange(10))
        assert found.meta == {'name': 'rock', 'size': (1.0, 2.0)}

    def test_an_empty_array_and_a_scalar_array_come_back(self, cache):
        key = cache.key('edge')
        cache.store(key, Entry({'none': np.zeros((0, 3), 'f4'), 'one': np.array(7, 'i8')}))
        found = cache.load(key)
        assert found.arrays['none'].shape == (0, 3)
        assert found.arrays['one'].shape == () and int(found.arrays['one']) == 7

    def test_a_key_with_nothing_stored_finds_nothing(self, cache):
        assert cache.load(cache.key('absent')) is None
        assert cache.key('absent') not in cache

    def test_a_discarded_entry_is_gone_and_discarding_nothing_is_harmless(self, cache):
        key = cache.key('discarded')
        cache.store(key, Entry({'values': np.arange(3.0)}))
        cache.discard(key)
        assert key not in cache and cache.load(key) is None
        cache.discard(key)
        DiskCache(None).discard(key)

    def test_numpy_numbers_in_meta_are_stored_as_python_numbers(self, cache):
        key = cache.key('numbers')
        cache.store(key, Entry({}, {'width': np.int64(4), 'at': np.array([1.5, 2.5])}))
        assert cache.load(key).meta == {'width': 4, 'at': [1.5, 2.5]}

    def test_meta_that_is_not_plain_data_is_not_stored(self, cache):
        assert not cache.store(cache.key('object'), Entry({}, {'thing': object()}))
        assert os.listdir(cache.directory) == [] if os.path.isdir(cache.directory) else True

    def test_an_array_of_objects_is_not_stored(self, cache):
        assert not cache.store(cache.key('objects'), Entry({'a': np.array([object()], dtype=object)}))


class TestFetch:
    def test_what_is_made_is_made_once(self, cache):
        made = []

        def make():
            made.append(1)
            return entry_of()
        key = cache.key('once')
        first = cache.fetch(key, make)
        second = cache.fetch(key, make)
        assert len(made) == 1
        assert np.array_equal(first.arrays['colour'], second.arrays['colour'])

    def test_a_disabled_cache_makes_it_every_time(self):
        made = []
        off = DiskCache(None)
        for _ in range(2):
            off.fetch(off.key('x'), lambda: made.append(1) or entry_of())
        assert len(made) == 2
        assert not off.enabled
        assert off.path('x') is None


class TestKeys:
    """Each part a key is made of changes it, and nothing else does."""

    BASE = ('rock', 3, 0.5, True, None, (1, 2), [1, 2], {'a': 1}, np.arange(4, dtype='f4'), b'raw', frozenset({1, 2}))

    def edited(self, index, value):
        parts = list(self.BASE)
        parts[index] = value
        return parts

    @pytest.mark.parametrize('index, value', [
        (0, 'stone'), (1, 4), (2, 0.5000001), (3, False), (4, 0), (5, (1, 3)), (6, [1, 3]), (7, {'a': 2}), (7, {'b': 1}),
        (8, np.arange(4, dtype='f4') + 1), (8, np.arange(4, dtype='f8')), (8, np.arange(4, dtype='f4').reshape(2, 2)), (9, b'rau'), (10, frozenset({1, 3}))])
    def test_each_part_changes_the_key(self, index, value):
        assert diskcache.key_of(*self.BASE) != diskcache.key_of(*self.edited(index, value))

    def test_a_tuple_is_not_a_list(self):
        assert diskcache.key_of((1, 2)) != diskcache.key_of([1, 2])

    def test_the_same_parts_give_the_same_key(self):
        assert diskcache.key_of(*self.BASE) == diskcache.key_of(*self.BASE)
        assert diskcache.key_of({'a': 1, 'b': 2}) == diskcache.key_of({'b': 2, 'a': 1})

    def test_numpy_scalars_key_as_their_python_values(self):
        assert diskcache.key_of(np.float32(0.5), np.int64(3), np.bool_(True)) == diskcache.key_of(0.5, 3, True)

    def test_a_part_of_another_type_is_refused(self):
        with pytest.raises(TypeError):
            diskcache.key_of(object())


@dataclasses.dataclass(frozen=True)
class Style:
    wall: str
    height: float = 3.0
    colour: tuple = (1, 2, 3)


@dataclasses.dataclass(frozen=True)
class Other:
    wall: str
    height: float = 3.0
    colour: tuple = (1, 2, 3)


class TestADataclassKey:
    @pytest.mark.parametrize('changed', [Style('stone'), Style('brick', 3.5), Style('brick', 3.0, (1, 2, 4))])
    def test_each_field_changes_the_key(self, changed):
        assert diskcache.key_of(changed) != diskcache.key_of(Style('brick'))

    def test_equal_values_key_alike(self):
        assert diskcache.key_of(Style('brick')) == diskcache.key_of(Style('brick', 3.0, (1, 2, 3)))

    def test_another_class_of_the_same_fields_is_another_key(self):
        assert diskcache.key_of(Style('brick')) != diskcache.key_of(Other('brick'))


class TestFingerprint:
    def make_module(self, tmp_path, monkeypatch, text, name='cache_probe_module'):
        (tmp_path / (name + '.py')).write_text(text)
        monkeypatch.syspath_prepend(str(tmp_path))
        sys.modules.pop(name, None)
        return __import__(name)

    def test_editing_a_module_changes_its_fingerprint(self, tmp_path, monkeypatch):
        module = self.make_module(tmp_path, monkeypatch, 'A = 1\n')
        before = diskcache.fingerprint(module)
        assert diskcache.fingerprint(module) == before
        (tmp_path / 'cache_probe_module.py').write_text('A = 22\n')
        os.utime(tmp_path / 'cache_probe_module.py', ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
        assert diskcache.fingerprint(module) != before

    def test_a_package_is_every_file_under_it(self, tmp_path, monkeypatch):
        package = tmp_path / 'cache_probe_package'
        package.mkdir()
        (package / '__init__.py').write_text('')
        (package / 'inner.py').write_text('A = 1\n')
        monkeypatch.syspath_prepend(str(tmp_path))
        sys.modules.pop('cache_probe_package', None)
        before = diskcache.fingerprint('cache_probe_package')
        (package / 'inner.py').write_text('A = 2\n')
        os.utime(package / 'inner.py', ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
        assert diskcache.fingerprint('cache_probe_package') != before

    def test_two_modules_are_not_one(self, tmp_path, monkeypatch):
        one = self.make_module(tmp_path, monkeypatch, 'A = 1\n', 'cache_probe_one')
        two = self.make_module(tmp_path, monkeypatch, 'A = 1\n', 'cache_probe_two')
        assert diskcache.fingerprint(one) != diskcache.fingerprint(two)
        assert diskcache.fingerprint(one, two) != diskcache.fingerprint(one)


class TestADamagedEntry:
    def stored(self, cache):
        key = cache.key('rock')
        cache.store(key, entry_of())
        return key, cache.path(key)

    def test_a_truncated_file_is_a_miss_and_is_removed(self, cache):
        key, path = self.stored(cache)
        with open(path, 'r+b') as target:
            target.truncate(os.path.getsize(path) - 40)
        assert cache.load(key) is None
        assert not os.path.exists(path)

    def test_a_file_of_another_key_is_a_miss(self, cache):
        key, path = self.stored(cache)
        other = cache.path(cache.key('other'))
        os.replace(path, other)
        assert cache.load(cache.key('other')) is None

    def test_a_file_that_is_not_an_entry_is_a_miss(self, cache):
        key, path = self.stored(cache)
        with open(path, 'wb') as target:
            target.write(b'not an entry at all' * 20)
        assert cache.load(key) is None
        assert not os.path.exists(path)

    def test_a_damaged_entry_is_made_again_by_fetch(self, cache):
        key, path = self.stored(cache)
        with open(path, 'r+b') as target:
            target.truncate(10)
        found = cache.fetch(key, lambda: entry_of(0.75))
        assert float(found.arrays['colour'][0, 0, 0]) == 0.75
        assert cache.load(key) is not None

    def test_a_directory_that_cannot_be_made_is_not_an_error(self, tmp_path):
        blocker = tmp_path / 'file'
        blocker.write_text('x')
        broken = DiskCache(str(blocker / 'inside'))
        assert broken.store(broken.key('x'), entry_of()) is False
        assert broken.load(broken.key('x')) is None


class TestTheLimit:
    def test_the_entry_read_longest_ago_is_removed_first(self, tmp_path):
        small = DiskCache(str(tmp_path / 'c'), limit=10**9)
        keys = [small.key('entry', index) for index in range(3)]
        for index, key in enumerate(keys):
            small.store(key, Entry({'a': np.zeros(1000, 'u1')}))
            os.utime(small.path(key), (1000 + index, 1000 + index))
        small.load(keys[0])  # read last, so it is the one kept
        size = os.path.getsize(small.path(keys[1]))
        small.trim(limit=size * 2)
        assert keys[0] in small and keys[2] in small
        assert keys[1] not in small

    def test_the_first_store_of_a_run_trims_to_the_limit(self, tmp_path):
        directory = tmp_path / 'c'
        fill = DiskCache(str(directory))
        for index in range(4):
            fill.store(fill.key(index), Entry({'a': np.zeros(1000, 'u1')}))
        size = os.path.getsize(fill.path(fill.key(0)))
        capped = DiskCache(str(directory), limit=size * 2)
        capped.store(capped.key('new'), Entry({'a': np.zeros(1000, 'u1')}))
        assert len([name for name in os.listdir(directory) if name.endswith(diskcache._SUFFIX)]) <= 2


class TestTheSharedCache:
    def test_a_namespace_is_the_same_cache_each_time(self, tmp_path, monkeypatch):
        monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path))
        monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))  # where Windows keeps cached files
        monkeypatch.setattr(diskcache, '_DEFAULTS', {})
        first = diskcache.default('probe')
        assert first is diskcache.default('probe')
        assert first.directory == str(tmp_path / 'OpenGLContext' / 'generated' / 'probe')
        assert diskcache.default('other') is not first

    def test_disable_makes_every_cache_keep_nothing(self, tmp_path, monkeypatch):
        monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path))
        monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))  # where Windows keeps cached files
        monkeypatch.setattr(diskcache, '_DEFAULTS', {})
        diskcache.disable()
        try:
            assert not diskcache.default('probe').enabled
        finally:
            diskcache.enable()
        assert diskcache.default('probe').enabled


class TestTwoWritersOfOneKey:
    def test_threads_storing_the_same_key_leave_one_whole_entry(self, cache):
        key = cache.key('shared')
        threads = [threading.Thread(target=cache.store, args=(key, entry_of(0.5))) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        found = cache.load(key)
        assert found is not None and float(found.arrays['colour'].mean()) == 0.5
        assert os.listdir(cache.directory) == [key + diskcache._SUFFIX]


CALLS: list[tuple] = []


@diskcache.cached_array('probe-arrays', worth=lambda arguments: arguments['size'] >= 4)
def probe_array(size, *, scale=1.0, kind='a'):
    CALLS.append((size, scale, kind))
    return np.arange(size, dtype='f4') * scale


class TestAFunctionsArray:
    @pytest.fixture(autouse=True)
    def private_cache(self, tmp_path, monkeypatch):
        monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path))
        monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))  # where Windows keeps cached files
        monkeypatch.setattr(diskcache, '_DEFAULTS', {})
        CALLS.clear()

    def test_the_second_call_reads_the_array_and_does_not_make_it(self):
        first = probe_array(8, scale=2.0)
        second = probe_array(8, scale=2.0)
        assert len(CALLS) == 1
        assert np.array_equal(first, second) and second.dtype == np.dtype('f4')

    def test_a_default_given_by_name_is_the_same_call(self):
        probe_array(8)
        probe_array(8, scale=1.0, kind='a')
        probe_array(size=8)
        assert len(CALLS) == 1

    @pytest.mark.parametrize('changed', [{'size': 9}, {'scale': 2.0}, {'kind': 'b'}])
    def test_each_argument_is_part_of_the_key(self, changed):
        probe_array(8)
        probe_array(**{'size': 8, **changed})
        assert len(CALLS) == 2

    def test_an_array_not_worth_a_file_is_made_each_time(self):
        probe_array(2)
        probe_array(2)
        assert len(CALLS) == 2

    def test_the_array_that_comes_back_may_be_changed(self):
        probe_array(8)[:] = 0.0
        assert float(probe_array(8).sum()) == 28.0

    def test_a_cache_that_keeps_nothing_makes_the_array_each_time(self):
        diskcache.disable()
        try:
            probe_array(8)
            probe_array(8)
        finally:
            diskcache.enable()
        assert len(CALLS) == 2
