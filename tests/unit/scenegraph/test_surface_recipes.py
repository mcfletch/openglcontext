"""A surface made by a recipe is made once and read back from the cache after that, with the images it would have had."""
import os
import sys
import time

import numpy as np
import pytest

from OpenGLContext import diskcache
from OpenGLContext.scenegraph import surfaces

CALLS: list[tuple] = []


def probe_maps(size=8, seed=1, tint=0.5):
    """Maps that depend on every argument, and note that they were made."""
    CALLS.append((size, seed, tint))
    rng = np.random.default_rng(seed)
    height = rng.random((size, size))
    return surfaces.Maps(np.full((size, size, 3), tint), np.full((size, size), 0.5), np.zeros((size, size)), height)


@pytest.fixture(autouse=True)
def private_cache(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path))
    monkeypatch.setattr(diskcache, '_DEFAULTS', {})
    CALLS.clear()
    yield
    diskcache.enable()


def same(left, right):
    return all(np.array_equal(a, b) for a, b in zip(left, right, strict=True))


class TestARecipe:
    def test_its_images_are_the_images_of_its_maps(self):
        recipe = surfaces.recipe(probe_maps, 8, 3, tint=0.25)
        assert same(recipe.images(2.5), surfaces.images(probe_maps(8, 3, tint=0.25), 2.5))

    def test_the_second_run_reads_the_cache_and_does_not_make_the_maps(self):
        surfaces.recipe(probe_maps, 8, 3).images()
        assert len(CALLS) == 1
        found = surfaces.recipe(probe_maps, 8, 3).images()
        assert len(CALLS) == 1
        assert found[0].shape == (8, 8, 3) and found[0].dtype == np.uint8

    def test_a_material_wears_the_same_images_from_a_recipe_as_from_maps(self):
        direct = surfaces.pbr_material(probe_maps(8, 2), relief=3.0, roughness=1.0)
        from_recipe = surfaces.pbr_material(surfaces.recipe(probe_maps, 8, 2), relief=3.0, roughness=1.0)
        for field in ('baseTexture', 'metallicRoughnessTexture', 'normalTexture'):
            assert np.array_equal(np.asarray(getattr(direct, field).image), np.asarray(getattr(from_recipe, field).image))
        assert from_recipe.roughness == 1.0

    @pytest.mark.parametrize('changed', [
        surfaces.recipe(probe_maps, 9, 1), surfaces.recipe(probe_maps, 8, 2), surfaces.recipe(probe_maps, 8, 1, tint=0.6),
        surfaces.recipe(probe_maps, 8, 1, 0.4), surfaces.recipe(probe_maps, size=8, seed=1, tint=0.5)])
    def test_each_argument_is_part_of_the_key(self, changed):
        assert changed.key() != surfaces.recipe(probe_maps, 8, 1).key()

    def test_the_relief_is_part_of_the_key(self):
        recipe = surfaces.recipe(probe_maps, 8, 1)
        assert recipe.key(2.0) != recipe.key(2.5)

    def test_the_images_follow_the_arguments(self):
        first = surfaces.recipe(probe_maps, 8, 1).images()
        second = surfaces.recipe(probe_maps, 8, 2).images()
        assert not np.array_equal(first[2], second[2])
        assert len(CALLS) == 2

    def test_an_argument_that_cannot_be_keyed_is_refused(self):
        with pytest.raises(TypeError):
            surfaces.recipe(probe_maps, object()).key()

    def test_a_cache_that_keeps_nothing_makes_the_maps_each_time(self):
        diskcache.disable()
        surfaces.recipe(probe_maps, 8, 1).images()
        surfaces.recipe(probe_maps, 8, 1).images()
        assert len(CALLS) == 2


class TestTheCodeItIsMadeOf:
    def write(self, directory, name, text):
        path = directory / (name + '.py')
        path.write_text(text)
        stamp = time.time_ns() + 10**9 * len(text)
        os.utime(path, ns=(stamp, stamp))

    def test_editing_the_generators_module_makes_another_key(self, tmp_path, monkeypatch):
        monkeypatch.syspath_prepend(str(tmp_path))
        self.write(tmp_path, 'recipe_probe_generators', 'def make(size):\n    return size\n')
        module = __import__('recipe_probe_generators')
        before = surfaces.recipe(module.make, 4).key()
        self.write(tmp_path, 'recipe_probe_generators', 'def make(size):\n    return size * 2\n')
        assert surfaces.recipe(module.make, 4).key() != before
        sys.modules.pop('recipe_probe_generators', None)

    def test_editing_a_module_it_depends_on_makes_another_key(self, tmp_path, monkeypatch):
        monkeypatch.syspath_prepend(str(tmp_path))
        self.write(tmp_path, 'recipe_probe_helper', 'NOISE = 1\n')
        helper = __import__('recipe_probe_helper')
        depending = surfaces.MapRecipe(probe_maps, (8,), depends=(helper,))
        before = depending.key()
        assert before != surfaces.recipe(probe_maps, 8).key()
        self.write(tmp_path, 'recipe_probe_helper', 'NOISE = 2\n')
        assert depending.key() != before
        sys.modules.pop('recipe_probe_helper', None)


class TestPrefetch:
    def test_every_recipe_is_stored_and_the_material_makes_nothing(self):
        recipes = [surfaces.recipe(probe_maps, 8, seed) for seed in range(6)]
        surfaces.prefetch(recipes, relief=2.5, workers=3)
        assert sorted(call[1] for call in CALLS) == list(range(6))
        CALLS.clear()
        for each in recipes:
            surfaces.pbr_material(each, relief=2.5)
        assert CALLS == []

    def test_a_recipe_already_stored_is_not_made_again(self):
        recipes = [surfaces.recipe(probe_maps, 8, seed) for seed in range(3)]
        surfaces.prefetch(recipes, relief=2.0, workers=2)
        CALLS.clear()
        surfaces.prefetch(recipes, relief=2.0, workers=2)
        assert CALLS == []

    def test_a_cache_that_keeps_nothing_makes_nothing_ahead(self):
        diskcache.disable()
        surfaces.prefetch([surfaces.recipe(probe_maps, 8, 1)])
        assert CALLS == []

    def test_a_generator_that_fails_raises_in_the_caller(self):
        def broken():
            raise RuntimeError('the generator failed')
        with pytest.raises(RuntimeError, match='generator failed'):
            surfaces.prefetch([surfaces.MapRecipe(broken)])


class TestGeometryAsArrays:
    """A mesh kept in a disk cache entry's arrays and made again from them."""

    @staticmethod
    def geometry():
        return surfaces.moved(surfaces.sphere(1.0, 6), (1.0, 2.0, 3.0))

    def test_a_geometry_is_made_again_from_its_arrays(self):
        geometry = self.geometry()
        arrays = surfaces.geometry_arrays('part', geometry)
        back = surfaces.geometry_from(arrays, 'part')
        for name in surfaces.Geometry._fields:
            assert np.array_equal(getattr(back, name), getattr(geometry, name)), name
            assert getattr(back, name).dtype == getattr(geometry, name).dtype, name

    def test_two_geometries_keep_their_own_arrays_under_their_names(self):
        a, b = self.geometry(), surfaces.block((1, 2, 3))
        arrays = {**surfaces.geometry_arrays('a', a), **surfaces.geometry_arrays('b', b)}
        assert np.array_equal(surfaces.geometry_from(arrays, 'a').positions, a.positions)
        assert np.array_equal(surfaces.geometry_from(arrays, 'b').positions, b.positions)

    def test_the_arrays_survive_the_disk_cache(self, tmp_path):
        cache = diskcache.DiskCache(str(tmp_path))
        geometry = self.geometry()
        key = cache.key('geometry')
        cache.store(key, diskcache.Entry(surfaces.geometry_arrays('g', geometry)))
        back = surfaces.geometry_from(cache.load(key).arrays, 'g')
        assert np.array_equal(back.indices, geometry.indices)


class TestWhatElseTheMapsDependOn:
    def test_another_extra_part_is_another_key(self):
        a = surfaces.MapRecipe(surfaces.brick, (16,), {}, (), extra=('font', 'a.ttf', 100))
        b = surfaces.MapRecipe(surfaces.brick, (16,), {}, (), extra=('font', 'a.ttf', 101))
        none = surfaces.MapRecipe(surfaces.brick, (16,), {}, ())
        assert len({a.key(), b.key(), none.key()}) == 3

    def test_the_same_extra_part_is_the_same_key(self):
        a = surfaces.MapRecipe(surfaces.brick, (16,), {}, (), extra=('font', 'a.ttf', 100))
        assert a.key() == surfaces.MapRecipe(surfaces.brick, (16,), {}, (), extra=('font', 'a.ttf', 100)).key()
