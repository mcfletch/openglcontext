"""The highway viaduct of ``oglc-bridge``: the plan of the street, the canal and the deck, and the geometry of the deck and its piers.  No GL."""
import math

import numpy as np
import pytest

from OpenGLContext.bin.showcase import bridgeplan, viaduct


def _edges(geometry):
    """How many triangles use each undirected edge of the mesh, positions joined by value."""
    keys = {}
    ids = np.array([keys.setdefault(tuple(np.round(p, 4)), len(keys)) for p in geometry.positions])
    count = {}
    for a, b, c in ids[geometry.indices.reshape(-1, 3)]:
        for edge in ((a, b), (b, c), (c, a)):
            key = tuple(sorted(edge))
            count[key] = count.get(key, 0) + 1
    return count


class TestAPrismAlongZ:

    SECTION = [(-2.0, 0.0), (2.0, 0.0), (3.0, 1.0), (3.0, 1.5), (-3.0, 1.5), (-3.0, 1.0)]

    def test_it_spans_the_z_range_and_the_section(self):
        found = viaduct.prism_along_z(self.SECTION, -5.0, 7.0)
        assert found.positions[:, 2].min() == pytest.approx(-5.0) and found.positions[:, 2].max() == pytest.approx(7.0)
        assert found.positions[:, 0].min() == pytest.approx(-3.0) and found.positions[:, 1].max() == pytest.approx(1.5)

    def test_it_is_closed_every_edge_is_shared_by_two_triangles(self):
        count = _edges(viaduct.prism_along_z(self.SECTION, 0.0, 4.0))
        assert set(count.values()) == {2}

    def test_the_section_may_run_either_way_round(self):
        clockwise = viaduct.prism_along_z(self.SECTION[::-1], 0.0, 4.0)
        counter = viaduct.prism_along_z(self.SECTION, 0.0, 4.0)
        for found in (clockwise, counter):
            centre = found.positions.mean(axis=0)
            out = np.einsum('ij,ij->i', found.normals, found.positions - centre)
            assert (out > 0.0).all()

    def test_each_triangle_winds_the_way_its_normal_faces(self):
        found = viaduct.prism_along_z(self.SECTION, 0.0, 4.0)
        tri = found.indices.reshape(-1, 3)
        a, b, c = (found.positions[tri[:, k]] for k in range(3))
        facing = np.cross(b - a, c - a)
        assert (np.einsum('ij,ij->i', facing, found.normals[tri[:, 0]]) > 0.0).all()

    def test_texture_runs_by_the_metre_along_z_and_round_the_section(self):
        found = viaduct.prism_along_z(self.SECTION, 0.0, 12.0, uv=3.0)
        assert found.texcoords[:, 0].max() == pytest.approx(4.0) or found.texcoords[:, 1].max() == pytest.approx(4.0)
        assert found.tangents.shape == (len(found.positions), 4)


class TestTheDeckSection:

    def test_it_is_convex_with_a_thin_wing_at_each_edge(self):
        outline = viaduct.deck_outline(-12.0, -1.0, soffit=6.2, top=8.2)
        points = np.asarray(outline)
        assert points[:, 1].min() == pytest.approx(6.2) and points[:, 1].max() == pytest.approx(8.2)
        assert points[:, 0].min() == pytest.approx(-12.0) and points[:, 0].max() == pytest.approx(-1.0)
        turns = []
        for i in range(len(points)):
            a, b, c = points[i], points[(i + 1) % len(points)], points[(i + 2) % len(points)]
            u, w = b - a, c - b
            turns.append(u[0] * w[1] - u[1] * w[0])
        assert all(t >= -1e-9 for t in turns) or all(t <= 1e-9 for t in turns)
        tip = points[np.isclose(points[:, 0], -12.0)][:, 1]
        assert 0.4 <= tip.max() - tip.min() <= 1.0

    def test_the_soffit_rises_toward_each_wing(self):
        points = np.asarray(viaduct.deck_outline(0.0, 11.0, soffit=6.0, top=8.0, wing=2.5))
        edge = points[np.isclose(points[:, 0], 0.0)][:, 1].min()
        assert edge > 6.0 + 0.5


class TestThePlan:

    def test_the_two_carriageways_leave_a_slot(self):
        plan = bridgeplan.VIADUCT
        first, second = plan.carriageways
        assert first[1] < second[0]
        assert second[0] - first[1] == pytest.approx(plan.slot)

    def test_bents_stand_off_the_street_and_the_water(self):
        for z in bridgeplan.VIADUCT.bents:
            assert not bridgeplan.STREET[0] - 0.5 < z < bridgeplan.STREET[1] + 0.5
            assert not bridgeplan.BANK_TOP[1] < z < bridgeplan.QUAY_EDGE + 0.5

    def test_the_underside_clears_a_lorry(self):
        assert bridgeplan.VIADUCT.soffit - bridgeplan.ground_height(-18.0) >= 5.0

    def test_the_ground_falls_from_the_promenade_to_the_water_and_rises_to_the_quay(self):
        heights = [bridgeplan.ground_height(z) for z in np.linspace(bridgeplan.BANK_TOP[0], 0.0, 12)]
        assert all(a >= b for a, b in zip(heights, heights[1:]))
        assert bridgeplan.bed_height() < bridgeplan.WATER_LEVEL < bridgeplan.ground_height(bridgeplan.PROMENADE[0] + 1.0)
        assert bridgeplan.ground_height(bridgeplan.QUAY_EDGE + 0.5) > bridgeplan.WATER_LEVEL + 2.0

    def test_the_street_is_lower_than_the_walks_either_side_of_it(self):
        assert bridgeplan.ground_height(-18.0) < bridgeplan.ground_height(-26.0)
        assert bridgeplan.ground_height(-18.0) < bridgeplan.ground_height(-10.0)


class TestTheSun:

    def test_the_direction_toward_the_sun_is_a_unit_vector_above_the_horizon(self):
        toward = bridgeplan.sun_toward(250.0, 52.0)
        assert np.linalg.norm(toward) == pytest.approx(1.0)
        assert toward[1] == pytest.approx(math.sin(math.radians(52.0)))

    def test_azimuth_counts_from_minus_z_toward_plus_x_as_the_sky_does(self):
        east = bridgeplan.sun_toward(90.0, 0.0)
        north = bridgeplan.sun_toward(0.0, 0.0)
        assert east[0] == pytest.approx(1.0) and north[2] == pytest.approx(-1.0)

    def test_the_deck_shades_the_street_beneath_it_and_not_the_street_far_from_it(self):
        toward = bridgeplan.sun_toward(270.0, 50.0)
        plan = bridgeplan.VIADUCT
        assert viaduct.in_deck_shadow((2.0, 0.0, -18.0), toward, plan)
        assert not viaduct.in_deck_shadow((-30.0, 0.0, -18.0), toward, plan)
        assert not viaduct.in_deck_shadow((30.0, 0.0, -18.0), toward, plan)

    def test_with_the_sun_in_the_west_the_shade_is_shifted_east_of_the_deck(self):
        toward = bridgeplan.sun_toward(270.0, 50.0)
        plan = bridgeplan.VIADUCT
        first, second = plan.carriageways
        assert viaduct.in_deck_shadow((second[1] + 3.0, 0.0, -18.0), toward, plan)
        assert not viaduct.in_deck_shadow((first[0] - 3.0, 0.0, -18.0), toward, plan)

    def test_a_strip_of_sun_comes_through_the_slot(self):
        toward = bridgeplan.sun_toward(270.0, 52.0)
        plan = bridgeplan.VIADUCT
        lit = [x for x in np.arange(-10.0, 20.0, 0.1) if not viaduct.in_deck_shadow((x, 0.0, -18.0), toward, plan)]
        under = [x for x in lit if -5.0 < x < plan.carriageways[1][1]]
        assert under, 'sun reaches the street under the deck'
        assert max(under) - min(under) < 3.0, 'a strip, and not the whole street'


class TestThePiers:

    def test_a_bent_has_a_column_under_each_carriageway_and_a_cap_beam_across_them(self):
        plan = bridgeplan.VIADUCT
        parts = viaduct.pier_bent(plan, z=plan.bents[1])
        assert len(parts.columns) == 2
        for (x0, x1), column in zip(plan.carriageways, parts.columns):
            centre = column.positions[:, 0].mean()
            assert x0 < centre < x1
        beam = parts.cap
        assert beam.positions[:, 1].max() == pytest.approx(plan.soffit - viaduct.BEARING_HEIGHT, abs=0.01)
        assert beam.positions[:, 0].min() < plan.carriageways[0][0] + 3.0 and beam.positions[:, 0].max() > plan.carriageways[1][1] - 3.0

    def test_a_column_stands_on_the_ground_where_it_is(self):
        plan = bridgeplan.VIADUCT
        z = plan.bents[1]
        parts = viaduct.pier_bent(plan, z=z)
        base = min(float(c.positions[:, 1].min()) for c in parts.columns)
        assert base == pytest.approx(bridgeplan.ground_height(z), abs=0.2)

    def test_a_bearing_pad_sits_between_the_cap_and_the_deck_for_each_column(self):
        plan = bridgeplan.VIADUCT
        parts = viaduct.pier_bent(plan, z=plan.bents[0])
        assert len(parts.bearings) >= 2
        for pad in parts.bearings:
            assert pad.positions[:, 1].max() == pytest.approx(plan.soffit, abs=0.01)


class TestTheFittings:

    def test_a_guard_rail_has_posts_at_the_spacing_and_two_rails(self):
        posts, rails = viaduct.guard_rail(2.0, 8.4, 0.0, 12.0, spacing=2.0)
        assert len(posts) == 7
        assert len(rails) == 2
        assert all(r.positions[:, 2].min() == pytest.approx(0.0) and r.positions[:, 2].max() == pytest.approx(12.0) for r in rails)

    def test_an_expansion_joint_runs_across_the_soffit_between_its_two_edges(self):
        strip = viaduct.expansion_joint(-12.0, 12.0, 6.1, 5.0)
        assert strip.positions[:, 0].min() == pytest.approx(-12.0) and strip.positions[:, 0].max() == pytest.approx(12.0)
        assert strip.positions[:, 2].max() - strip.positions[:, 2].min() == pytest.approx(viaduct.JOINT_WIDTH, abs=0.01)

    def test_a_down_pipe_is_a_tube_between_the_two_heights(self):
        pipe = viaduct.down_pipe(3.0, 1.0, 7.5, -4.0, radius=0.08)
        assert pipe.positions[:, 1].min() == pytest.approx(1.0, abs=1e-3) and pipe.positions[:, 1].max() == pytest.approx(7.5, abs=1e-3)
