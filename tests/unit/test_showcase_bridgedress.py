"""What is added to the bridge scene's concrete and its quay: decals on the columns, the underside's girders and trays, steps, boats and a wake.  No GL."""
import math

import numpy as np
import pytest

from OpenGLContext.bin.showcase import bridgedecals, bridgedress, bridgeplan, viaduct
from OpenGLContext.bin.showcase.materials import Materials

PLAN = bridgeplan.VIADUCT


class TestDecals:

    def test_a_decal_wraps_a_column_a_few_millimetres_off_it_and_faces_out(self):
        geometry = bridgedress.column_decal((3.0, -2.0), 0.85, math.pi / 2, 1.2, 0.8, 0.5)
        radial = np.hypot(geometry.positions[:, 0] - 3.0, geometry.positions[:, 2] + 2.0)
        assert np.allclose(radial, 0.85 + bridgedress.OFFSET, atol=1e-5)
        tri = geometry.indices.reshape(-1, 3)
        p = geometry.positions.astype('f8')
        wound = np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])
        assert (np.sum(wound * geometry.normals[tri[:, 0]], axis=1) > 0).all()
        assert geometry.positions[:, 1].min() == pytest.approx(0.5) and geometry.positions[:, 1].max() == pytest.approx(1.3)

    def test_a_decals_picture_reads_left_to_right_for_a_viewer_facing_the_column(self):
        geometry = bridgedress.column_decal((0.0, 0.0), 1.0, math.pi / 2, 1.0, 1.0, 0.0)
        viewer_right = np.array([math.sin(math.pi / 2), -math.cos(math.pi / 2)])
        along = geometry.positions[:, [0, 2]] @ viewer_right
        order = np.argsort(geometry.texcoords[:, 0])
        assert along[order[-1]] > along[order[0]]

    def test_a_decal_covers_the_width_asked_round_the_column(self):
        geometry = bridgedress.column_decal((0.0, 0.0), 0.85, 0.0, 1.7, 1.0, 0.0)
        angles = np.arctan2(geometry.positions[:, 2], geometry.positions[:, 0])
        assert angles.max() - angles.min() == pytest.approx(1.7 / 0.85, abs=0.01)

    def test_the_piers_wear_tags_and_posters_cut_out_by_alpha_that_cast_no_shadow(self):
        shapes = bridgedress.pier_decals(PLAN, 1, 0.5)
        assert len(shapes) == 2 * 2 * 5
        assert all(s.appearance.alphaMode == 'MASK' and s.castShadow is False and not s.geometry.solid for s in shapes)

    def test_a_tag_is_a_word_in_paint_with_a_transparent_ground(self):
        image = bridgedecals.graffiti(3, (256, 128), 'KLEO')
        alpha = np.asarray(image)[..., 3]
        assert 0.15 < (alpha > 127).mean() < 0.8

    def test_a_poster_is_paper_with_a_torn_edge(self):
        alpha = np.asarray(bridgedecals.poster(2, (128, 192)))[..., 3]
        assert alpha[:, 64].min() == 0 or alpha[-1].min() == 0
        assert alpha[96, 64] == 255

    def test_a_wake_is_foam_along_the_arms_that_fades_with_distance(self):
        alpha = np.asarray(bridgedecals.wake(1, (128, 256)))[..., 3].astype(float)
        assert alpha[:64].mean() > 1.5 * alpha[192:].mean()


@pytest.fixture(scope='module')
def under():
    return viaduct.underside(PLAN, *PLAN.carriageways[0], *PLAN.length)


class TestUnderside:

    def test_there_are_three_girders_each_the_length_of_the_deck_hanging_from_the_soffit(self, under):
        assert len(under.girders) == viaduct.GIRDERS
        for girder in under.girders:
            assert girder.positions[:, 1].max() == pytest.approx(PLAN.soffit)
            assert girder.positions[:, 1].min() == pytest.approx(PLAN.soffit - viaduct.GIRDER_DEPTH)
            assert girder.positions[:, 2].min() == pytest.approx(PLAN.length[0]) and girder.positions[:, 2].max() == pytest.approx(PLAN.length[1])

    def test_the_cross_beams_stay_clear_of_the_cap_beams(self, under):
        for beam in under.diaphragms:
            z = float(beam.positions[:, 2].mean())
            assert all(abs(z - bent) > 2.0 for bent in PLAN.bents)
        assert len(under.diaphragms) > 10

    def test_the_trays_and_cables_run_in_stretches_that_stop_short_of_the_cap_beams(self, under):
        for cable in under.cables:
            low, high = cable.positions[:, 2].min(), cable.positions[:, 2].max()
            assert all(not (low < bent + 1.1 and high > bent - 1.1) for bent in PLAN.bents)

    def test_shapes_are_made_for_every_part_and_are_static_meshes(self):
        shapes = bridgedress.underside_shapes(Materials_with_girders(), PLAN, *PLAN.length)
        assert len(shapes) >= 5 and all(s.geometry.static for s in shapes)


def Materials_with_girders():
    m = Materials()
    for name in ('girder', 'soffit_b', 'cable', 'lamp_lens'):
        m.add(name, m['kerb'])
    return m


class TestQuay:

    def test_steps_descend_to_below_the_water_and_each_is_a_block_against_the_wall(self):
        shapes = bridgedress.quay_shapes(_quay_materials(), np.random.default_rng(1))
        assert len(shapes) >= 5
        low = min(float(s.geometry.positions[:, 1].min()) for s in shapes)
        assert low < bridgeplan.WATER_LEVEL

    def test_a_skiff_floats_with_its_keel_at_the_point_given_and_is_longer_than_wide(self):
        shapes = bridgedress.skiff(_quay_materials(), (4.0, -3.0, 5.0), 0.0, 4.6)
        points = np.concatenate([s.geometry.positions for s in shapes])
        assert points[:, 1].min() == pytest.approx(-3.0, abs=0.02)
        size = points.max(axis=0) - points.min(axis=0)
        assert size[0] > 4.0 and size[2] < size[0]
        assert points[:, 0].mean() == pytest.approx(4.0, abs=0.6)

    def test_turning_a_skiff_turns_its_length_toward_z(self):
        shapes = bridgedress.skiff(_quay_materials(), (0.0, 0.0, 0.0), math.pi / 2, 4.6)
        points = np.concatenate([s.geometry.positions for s in shapes])
        size = points.max(axis=0) - points.min(axis=0)
        assert size[2] > size[0]

    def test_a_barge_floats_with_its_waterline_at_the_height_given(self):
        shapes = bridgedress.barge(_quay_materials(), (0.0, -2.8, 13.0))
        points = np.concatenate([s.geometry.positions for s in shapes])
        assert points[:, 1].min() < -2.8 < points[:, 1].max()
        assert points[:, 0].max() - points[:, 0].min() == pytest.approx(11.0, abs=1.0)

    def test_a_wake_lies_flat_behind_its_point_and_faces_up(self):
        strip = bridgedress.wake_strip(10.0, 3.0, 0.2)
        assert strip.positions[:, 0].max() == pytest.approx(0.0) and strip.positions[:, 0].min() == pytest.approx(-10.0)
        assert np.allclose(strip.positions[:, 1], 0.2)
        tri = strip.indices.reshape(-1, 3)
        p = strip.positions.astype('f8')
        assert (np.cross(p[tri[:, 1]] - p[tri[:, 0]], p[tri[:, 2]] - p[tri[:, 0]])[:, 1] > 0).all()
        assert np.abs(strip.positions[:, 2]).max() > 2.5


def _quay_materials():
    m = Materials()
    for name in ('ashlar', 'ashlar_wet', 'steel_dark', 'wood', 'wood_boat', 'boat_blue', 'barge_hull', 'barge_cabin', 'barge_roof', 'barge_glass', 'barge_trim', 'planter'):
        m.add(name, m['kerb'])
    return m
