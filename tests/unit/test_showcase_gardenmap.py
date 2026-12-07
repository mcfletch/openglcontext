"""The garden's plant pictures (``bin/showcase/gardenmap.py``): leaves with veins and variation, flowers, cut out by their alpha."""
import numpy as np
import pytest

from OpenGLContext.bin.showcase import gardenmap


@pytest.fixture(scope='module')
def leaves():
    return np.asarray(gardenmap.leaf_spray(256, 3, 20, (58, 118, 40)), np.float32)


def test_a_spray_is_a_cutout_of_part_of_its_picture(leaves):
    coverage = (leaves[..., 3] > 127).mean()
    assert leaves.shape == (256, 256, 4) and 0.15 < coverage < 0.7
    assert leaves[:5, :, 3].max() == 0 and leaves[-1, 0, 3] == 0, 'the edges of the picture are clear'


def test_the_leaves_are_green_and_each_of_its_own_tone(leaves):
    opaque = leaves[leaves[..., 3] > 250][:, :3]
    assert (opaque[:, 1] > opaque[:, 0]).mean() > 0.9 and (opaque[:, 1] > opaque[:, 2]).mean() > 0.9
    luminance = opaque.mean(axis=1)
    assert luminance.std() > 12, 'the tones vary between leaves and along them'


def test_a_leaf_has_veins_lighter_than_its_blade():
    picture = np.asarray(gardenmap.single_leaf(256, 1, (62, 118, 40)), np.float32)
    column = picture[:, 128, :3].mean(axis=1)[40:230]
    blade = picture[:, 100, :3].mean(axis=1)[40:230]
    assert column[picture[40:230, 128, 3] > 250].mean() > blade[picture[40:230, 100, 3] > 250].mean() * 1.15, 'the midrib is lighter than the blade beside it'


def test_the_colour_of_the_leaf_reaches_into_the_clear_texels_about_it(leaves):
    clear = leaves[leaves[..., 3] == 0][:, :3]
    assert clear.size and clear[:, 1].mean() > 25 and (clear[:, 1] > clear[:, 2]).mean() > 0.9, 'a filtered edge is leaf green with less alpha, not black'


def test_a_spray_is_the_same_for_the_same_seed_and_another_for_another():
    first = np.asarray(gardenmap.leaf_spray(128, 5), np.int16)
    assert np.array_equal(first, np.asarray(gardenmap.leaf_spray(128, 5), np.int16))
    assert not np.array_equal(first, np.asarray(gardenmap.leaf_spray(128, 6), np.int16))


@pytest.mark.parametrize('petals', [(236, 92, 132), (244, 200, 52)], ids=['pink', 'yellow'])
def test_a_flower_picture_has_petals_of_its_colour_over_green(petals):
    picture = np.asarray(gardenmap.flower_spray(256, 4, petals), np.float32)
    opaque = picture[picture[..., 3] > 250][:, :3]
    near = np.linalg.norm(opaque - np.array(petals, np.float32), axis=1) < 90
    green = (opaque[:, 1] > opaque[:, 0] + 15) & (opaque[:, 1] > opaque[:, 2] + 15)
    assert near.mean() > 0.04, 'petals'
    assert green.mean() > 0.2, 'leaves and stalks'
