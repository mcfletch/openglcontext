"""The shape code of the people spike, against the MakeHuman data it reads."""

import numpy as np
import pytest

from bodyshape import DETAILS, Detail, Macros, Shaper, normals_of
from controls import PAGES, PersonControls


def body_height(shaper: Shaper, macros: Macros, details=None) -> float:
    positions = shaper.shape(macros, details)
    return float(positions[shaper.base.groups['body'].source][:, 1].max())


def test_a_female_young_average_body_uses_only_the_neutral_target_and_the_three_ancestries(shaper):
    weights = shaper.macro_weights(Macros(gender=0.0, age=0.5))
    universal = {name: w for name, w in weights.items() if 'universal' in name}
    assert list(universal) == ['macrodetails/universal-female-young-averagemuscle-averageweight']
    assert universal['macrodetails/universal-female-young-averagemuscle-averageweight'] == pytest.approx(1.0, abs=1e-3)
    races = {name: w for name, w in weights.items() if 'universal' not in name}
    assert sorted(races) == ['macrodetails/african-female-young', 'macrodetails/asian-female-young',
                             'macrodetails/caucasian-female-young']
    assert all(abs(w - 1 / 3) < 1e-3 for w in races.values())


def test_a_slider_between_two_states_splits_its_weight_between_them(shaper):
    weights = shaper.macro_weights(Macros(gender=0.25, age=0.5))
    female = weights['macrodetails/universal-female-young-averagemuscle-averageweight']
    male = weights['macrodetails/universal-male-young-averagemuscle-averageweight']
    assert (female, male) == (0.75, 0.25) or (abs(female - 0.75) < 0.02 and abs(male - 0.25) < 0.02)


def test_every_macro_target_the_sliders_name_is_a_file(shaper):
    for macros in (Macros(), Macros(gender=0, age=0.1, muscle=0.9, weight=0.1, height=0.9, proportions=0.9),
                   Macros(gender=1, age=1, muscle=0.1, weight=0.9, height=0.1, proportions=0.1)):
        missing = [name for name in shaper.macro_weights(macros) if shaper.target(name) is None]
        # The data has no proportions targets for babies; the sliders still name them.
        assert all('proportions' in name and 'baby' in name for name in missing), missing


def test_height_follows_the_height_slider_and_the_age_slider(shaper):
    short = body_height(shaper, Macros(height=0.0))
    tall = body_height(shaper, Macros(height=1.0))
    child = body_height(shaper, Macros(age=0.2))
    adult = body_height(shaper, Macros())
    assert short < adult < tall
    assert child < adult - 0.2


def test_men_are_taller_than_women_at_the_defaults(shaper):
    assert body_height(shaper, Macros(gender=1.0)) > body_height(shaper, Macros(gender=0.0))


def test_the_feet_are_on_the_ground(shaper):
    for macros in (Macros(), Macros(height=1.0), Macros(age=0.2)):
        positions = shaper.shape(macros)
        assert abs(positions[shaper.base.groups['body'].source][:, 1].min()) < 1e-9


def test_an_unsided_detail_runs_through_opposite_targets(shaper):
    nose = Detail('nose', 'nose-width1-decr-incr', 'Nose width')
    assert shaper.detail_weights(nose, -0.5) == {'nose/nose-width1-decr': 0.5}
    assert shaper.detail_weights(nose, 0.5) == {'nose/nose-width1-incr': 0.5}
    assert shaper.detail_weights(nose, 0.0) == {}


def test_a_sided_detail_moves_both_sides(shaper):
    eye = Detail('eyes', 'eye-scale-decr-incr', 'Eye size')
    assert sorted(shaper.detail_weights(eye, 1.0)) == ['eyes/l-eye-scale-incr', 'eyes/r-eye-scale-incr']


def test_a_detail_slider_changes_the_mesh_where_it_says(shaper):
    ears = Detail('ears', 'ear-scale-decr-incr', 'Ear size')
    base = shaper.shape(Macros())
    big = shaper.shape(Macros(), {ears.category: 1.0})
    moved = np.flatnonzero(np.abs(big - base).max(axis=1) > 1e-9)
    assert 0 < len(moved) < 2000
    assert base[moved, 1].min() > 1.4


def test_every_detail_slider_names_a_known_category_with_files(shaper):
    for page in DETAILS.values():
        for detail in page:
            for value in (-1.0, 1.0):
                for name in shaper.detail_weights(detail, value):
                    assert shaper.target(name) is not None, (detail.category, name)


def test_vertex_normals_are_unit_length(shaper):
    positions = shaper.shape(Macros())
    group = shaper.base.groups['body']
    normals = normals_of(positions, group.base_triangles)
    used = np.unique(group.base_triangles)
    assert np.allclose(np.linalg.norm(normals[used], axis=1), 1.0)


def test_the_controls_node_has_a_field_for_every_slider_and_reads_back_the_shaper_arguments():
    controls = PersonControls()
    shown = {name for names in PAGES.values() for name in names}
    shaping = set(Macros.names()) | {d.key for page in DETAILS.values() for d in page}
    assert shown == shaping | {'hair', 'outfit', 'shoes', 'hat', 'clip', 'playing', 'speed'}
    controls.gender = 0.9
    controls.ear_scale_decr_incr = 0.4
    before = PersonControls().signature()
    assert controls.signature() != before
    assert controls.macros().gender == 0.9
    assert controls.details()['ear-scale-decr-incr'] == 0.4
    controls.reset()
    assert controls.signature() == before
