"""The showcase's lattice mast and the geometry helpers it is built from."""
import numpy as np
import pytest

from OpenGLContext.bin.showcase import build, mast


def test_a_mast_has_four_legs_and_a_ring_at_each_level():
    m = mast.lattice_mast((0, 0, 0), 16.0, 1.6, 0.7, panels=8)
    assert len(m.legs) == 4
    assert len(m.levels) == 9 and m.levels[0] == 0.0 and m.levels[-1] == pytest.approx(16.0)
    assert len(m.rings) == 4 * 9
    assert len(m.braces) >= 4 * 8


def test_the_mast_narrows_from_base_to_head():
    m = mast.lattice_mast((0, 0, 0), 16.0, 1.6, 0.7)
    assert m.width_at(0.0) == pytest.approx(0.8) and m.width_at(16.0) == pytest.approx(0.35)
    assert m.width_at(8.0) < m.width_at(0.0)
    top = np.vstack([leg.positions for leg in m.legs])
    assert top[:, 1].max() == pytest.approx(16.0, abs=0.01)
    assert np.abs(top[top[:, 1] > 15.9, 0]).max() == pytest.approx(0.35 + 0.07, abs=0.02)


def test_the_mast_stands_where_asked_and_turns():
    m = mast.lattice_mast((10.0, 0.0, -4.0), 8.0, 1.0, 1.0, panels=2, yaw=0.5)
    points = np.vstack([g.positions for g in m.all()])
    assert points[:, 0].mean() == pytest.approx(10.0, abs=0.05)
    assert points[:, 2].mean() == pytest.approx(-4.0, abs=0.05)


def test_the_same_arguments_make_the_same_mast():
    one = mast.lattice_mast((0, 0, 0), 12.0, 1.4, 0.6)
    two = mast.lattice_mast((0, 0, 0), 12.0, 1.4, 0.6)
    assert all(np.array_equal(a.positions, b.positions) for a, b in zip(one.all(), two.all()))


def test_a_mast_needs_a_size():
    with pytest.raises(ValueError):
        mast.lattice_mast((0, 0, 0), 0.0, 1.0, 1.0)


def test_a_tube_runs_between_its_points_and_a_zero_length_one_is_refused():
    t = build.tube((0, 0, 0), (3, 4, 0), 0.1)
    ends = t.positions
    assert np.linalg.norm(ends.max(axis=0) - ends.min(axis=0)) == pytest.approx(5.0, abs=0.3)
    with pytest.raises(ValueError):
        build.tube((1, 1, 1), (1, 1, 1), 0.1)


def test_a_tyre_is_a_ring_about_z_with_outward_normals():
    g = build.torus_tread(2.0, 0.5, around=48, section=16)
    r = np.hypot(g.positions[:, 0], g.positions[:, 1])
    assert r.max() == pytest.approx(2.5, abs=0.06)
    assert abs(g.positions[:, 2]).max() < 0.5
    tri = g.indices.reshape(-1, 3)
    a, b, c = (g.positions[tri[:, k]] for k in range(3))
    face = np.cross(b - a, c - a)
    mid = (a + b + c) / 3.0
    ring_centre = np.column_stack([mid[:, 0], mid[:, 1], np.zeros(len(mid))]) / np.maximum(np.hypot(mid[:, 0], mid[:, 1]), 1e-9)[:, None] * 2.0
    assert np.mean(np.sum(face * (mid - ring_centre), axis=1) > 0) > 0.95


def test_a_profile_strip_rises_with_its_profile():
    g = build.profile_strip([(0.0, 0.0), (0.5, 0.1), (1.0, 0.0)], 0.0, 4.0, z=2.0)
    assert g.positions[:, 1].max() == pytest.approx(0.1)
    assert g.positions[:, 2].min() == pytest.approx(2.0) and g.positions[:, 2].max() == pytest.approx(3.0)
    assert (g.normals[:, 1] > 0).all()


def test_a_profile_grid_is_cut_in_squares_faces_up_and_wears_the_metre_over_its_repeat():
    g = build.profile_grid([(0.0, 0.0), (2.0, 0.0), (4.0, -2.0)], 0.0, 6.0, z=1.0, repeat=2.0, step=1.0, across=1.0)
    assert len(g.positions) == 7 * 6 and len(g.indices) == 6 * 5 * 6
    assert g.positions[:, 2].min() == pytest.approx(1.0) and g.positions[:, 2].max() == pytest.approx(5.0)
    assert g.texcoords[:, 0].max() == pytest.approx(3.0) and (g.normals[:, 1] > 0).all()
    tri = g.indices.reshape(-1, 3)
    a, b, c = (g.positions[tri[:, k]] for k in range(3))
    assert (np.cross(b - a, c - a)[:, 1] > 0).all()
    other = build.profile_grid([(0.0, 0.0), (2.0, 0.0)], 10.0, 12.0, origin=0.0, repeat=2.0)
    assert other.texcoords[:, 0].min() == pytest.approx(5.0)


def test_a_static_shape_carries_vertex_colours_and_both_sides_where_asked():
    from OpenGLContext.scenegraph import surfaces
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    geometry = surfaces.block((1, 1, 1))
    colours = np.tile(np.array([0.5, 0.25, 1.0, 1.0], 'f'), (len(geometry.positions), 1))
    shape = build.static_shape(geometry, PhysicalMaterial(), colors=colours, solid=False)
    assert not shape.geometry.solid and np.allclose(shape.geometry.colors, colours)
    assert build.static_shape(geometry, PhysicalMaterial()).geometry.colors is None


def test_a_kit_makes_one_shape_a_material():
    from OpenGLContext.scenegraph import surfaces
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    a, b = PhysicalMaterial(), PhysicalMaterial()
    kit = build.Kit()
    kit.add(a, surfaces.block((1, 1, 1)), surfaces.block((2, 1, 1)))
    kit.add(b, surfaces.block((1, 1, 1)))
    kit.add(a, surfaces.block((3, 1, 1)))
    shapes = kit.shapes()
    assert len(shapes) == 2 and kit.count() == 4
    assert all(s.geometry.static for s in shapes)
