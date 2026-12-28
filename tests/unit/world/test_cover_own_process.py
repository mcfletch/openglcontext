"""A ground cover that starts its own scatter process, from a copy of its ground and rules."""
import functools
import logging
import os
import pickle

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.scenegraph.roadworks import BoreCut
from OpenGLContext.scenegraph.terrain.heightfield import HeightField
from OpenGLContext.scenegraph.terrain.splat import SplatTerrain
from OpenGLContext.scenegraph.vegetation.cover import CoverSpecies, GroundCover, control_weight

EXTENT = 512.0


def _hill(x, z):
    return 6.0 * np.sin(np.asarray(x) / 40.0) + 4.0 * np.cos(np.asarray(z) / 30.0)


def _striped(x, z, width):
    """Ground open in stripes ``width`` metres wide."""
    return (np.floor(np.asarray(x) / width) % 2 == 0) & (np.asarray(z) > -1e9)


@pytest.fixture
def grown(tmp_path):
    """A function that makes a cover on a hill, painted, shaded and with openings; each is shut down at the end."""
    Image.new('RGBA', (8, 16), (90, 160, 60, 255)).save(tmp_path / 'blade.png')
    ground = HeightField.from_function(_hill, res=65, extent=EXTENT)
    control = Image.fromarray(np.dstack([np.tile(np.linspace(0, 255, 32), (32, 1))] * 4).astype(np.uint8), 'RGBA')
    lit = SplatTerrain(ground, ['grass', 'dirt'], control)
    made = []

    def make(**named):
        rules = {'mask': control_weight(control, ['grass'], ['grass', 'dirt'], EXTENT), 'shade': lit.sunlight,
                 'holes': functools.partial(_striped, width=16.0), 'background': True, **named}
        species = [CoverSpecies(name=name, card=str(tmp_path / 'blade.png'), density=0.4, patchiness=patchy)
                   for name, patchy in (('grass', 0.0), ('fern', 0.5))]
        made.append(GroundCover(ground, species, card_radius=60.0, far_radius=60.0, **rules))
        return made[-1]

    yield make
    for each in made:
        each.shutdown()


def _started(cover):
    """``cover`` after its first update, with its child up; the child."""
    cover.scatter_in_process()
    cover.update((0.0, 0.0, 0.0))
    assert cover._remote is not None and cover._remote.wait_until_ready(60.0)  # noqa: SLF001 the child is what is asked about
    cover.wait(10.0)
    return cover._remote  # noqa: SLF001 the child is what is asked about


def _plants(cover, rung=1):
    return cover._scatter(cover.rungs[rung], 'cards', 10.0, -20.0, 50.0, 0.4, 1.0)  # noqa: SLF001 the scatter is the thing compared


def test_the_child_makes_what_the_cover_makes(grown):
    cover, alone = grown(), grown()
    remote = _started(cover)
    before = remote.requests
    for rung in (0, 1):
        for found, wanted in zip(_plants(cover, rung), _plants(alone, rung), strict=True):
            np.testing.assert_array_equal(found, wanted)
    assert remote.requests == before + 2
    assert remote.process_id() != os.getpid()
    assert len(_plants(alone)[0]) > 20


def test_a_rule_that_is_changed_is_the_rule_the_next_child_scatters_by(grown):
    cover, alone = grown(), grown(holes=None)
    first = _started(cover)
    cover.holes = None
    assert first.closed
    second = _started(cover)
    assert second is not first
    np.testing.assert_array_equal(_plants(cover)[0], _plants(alone)[0])


def test_one_child_serves_until_a_rule_changes(grown):
    cover = grown()
    first = _started(cover)
    cover.scatter_in_process()
    for x in (5.0, 40.0, 90.0):
        cover.update((x, 0.0, 0.0))
    assert cover._remote is first  # noqa: SLF001 the child is what is asked about


def test_a_rule_that_cannot_be_copied_leaves_the_scatter_on_the_threads(grown, caplog):
    cover = grown(holes=lambda x, _z: np.zeros(np.shape(x), bool))
    cover.scatter_in_process()
    with caplog.at_level(logging.INFO, 'OpenGLContext.scenegraph.vegetation.cover'):
        for x in (0.0, 50.0):
            cover.update((x, 0.0, 0.0))
    assert cover._remote is None  # noqa: SLF001 the child is what is asked about
    assert len([r for r in caplog.records if 'process' in r.message]) == 1
    assert cover.wait(20.0)
    cover.update((50.0, 0.0, 0.0))
    assert len(cover.rungs[0].cards.pos)


def test_a_cover_that_is_shut_down_starts_no_other_child(grown):
    cover = grown()
    remote = _started(cover)
    cover.shutdown()
    assert remote.closed
    cover.update((80.0, 0.0, 0.0))
    assert cover._remote is None  # noqa: SLF001 the child is what is asked about


def test_a_cover_moved_to_other_ground_scatters_that_ground_in_a_new_child(grown):
    cover = grown()
    first = _started(cover)
    flat = HeightField.from_function(lambda x, _z: np.full(np.shape(x), 3.0), res=33, extent=EXTENT)
    cover.relocate(flat)
    second = _started(cover)
    assert first.closed and second is not first
    assert np.allclose(_plants(cover)[0][:, 1], 3.0, atol=0.2)


def test_the_engines_own_rules_can_be_copied():
    ground = HeightField.from_function(_hill, res=65, extent=EXTENT)
    road = np.stack([np.linspace(-60, 60, 30), np.full(30, -4.0), np.zeros(30)], axis=-1)
    opened = BoreCut(approach=12.0).openings([road], ground.sample)
    x, z = np.random.default_rng(1).uniform(-80, 80, (2, 4000))
    found = opened(x, z)
    assert found.any() and not found.all()
    np.testing.assert_array_equal(pickle.loads(pickle.dumps(opened))(x, z), found)


def test_sunlight_reads_what_the_terrain_is_shaded_with():
    ground = HeightField.from_function(_hill, res=65, extent=EXTENT)
    lit = SplatTerrain(ground, ['grass'], None)
    x, z = np.random.default_rng(1).uniform(-300, 300, (2, 500))
    np.testing.assert_array_equal(lit.sunlight(x, z), lit.shade(x, z))
