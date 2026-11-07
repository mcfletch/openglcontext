"""Garments from the MakeHuman pack, fitted to shaped bodies."""

import numpy as np
import pytest

from bodyshape import Macros
from clothing import SLOTS, Garment


def every_garment():
    return [(slot, name) for slot, (_, names) in SLOTS.items() for name in names]


@pytest.mark.parametrize('slot,name', every_garment())
def test_every_garment_in_the_catalogue_loads_and_fits_the_default_body(shaper, pack, slot, name):
    garment = Garment.load(pack, slot, name)
    fitted = garment.fit(shaper.shape(Macros()))
    assert fitted.shape == (len(garment.anchors), 3)
    assert np.isfinite(fitted).all()
    assert garment.mesh.triangles.max() < len(garment.mesh.source)


def test_a_garment_follows_the_height_of_the_body(shaper, pack):
    garment = Garment.load(pack, 'outfit', 'male_casualsuit01')
    short, tall = shaper.shape(Macros(gender=1, height=0.0)), shaper.shape(Macros(gender=1, height=1.0))
    top_short, top_tall = garment.fit(short)[:, 1].max(), garment.fit(tall)[:, 1].max()
    body = shaper.base.groups['body'].source
    assert top_tall / top_short == pytest.approx(tall[body, 1].max() / short[body, 1].max(), rel=0.06)


def test_a_garment_follows_the_weight_of_the_body(shaper, pack):
    garment = Garment.load(pack, 'outfit', 'male_casualsuit01')
    thin = garment.fit(shaper.shape(Macros(gender=1, weight=0.0)))
    heavy = garment.fit(shaper.shape(Macros(gender=1, weight=1.0)))
    waist = (thin[:, 1] > 0.95) & (thin[:, 1] < 1.1) & (np.abs(thin[:, 0]) < 0.3)
    assert np.ptp(heavy[waist, 0]) > np.ptp(thin[waist, 0]) + 0.02


def test_suits_and_shoes_hide_the_body_under_them_and_hair_hides_nothing(shaper, pack):
    body = shaper.base.groups['body']
    hidden = {name: Garment.load(pack, slot, name).hidden_body_triangles(body).sum()
              for slot, name in (('outfit', 'male_worksuit01'), ('shoes', 'shoes01'), ('hair', 'short04'))}
    assert hidden['male_worksuit01'] > 3000
    assert hidden['shoes01'] > 100
    assert hidden['short04'] == 0


def test_garment_skin_weights_are_normalised_and_follow_the_bound_bones(figure, rig):
    garment = figure.garment('outfit', 'male_casualsuit01')
    bones, weights = garment.influences(figure.weights)
    assert np.allclose(weights.sum(axis=1), 1.0, atol=1e-5)
    # The collar binds to the head and neck, the hem to the hips and spine.
    names = np.asarray(rig.names)
    top = np.argmax(garment.fit(figure.positions)[:, 1])
    assert names[bones[top, 0]] in ('neck', 'head', 'upperChest', 'leftShoulder', 'rightShoulder')
