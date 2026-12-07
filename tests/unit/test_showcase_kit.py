"""The geometry builders the showcase assets are made of."""
from __future__ import annotations

import math

import numpy as np
import pytest

from OpenGLContext.bin.showcase.assets import kit


def finite(geometry):
    for array in (geometry.positions, geometry.normals, geometry.texcoords, geometry.tangents):
        assert np.isfinite(array).all()
    assert geometry.indices.max() < len(geometry.positions)


def outward(geometry, centre=(0.0, 0.0, 0.0)):
    """The share of triangles whose geometric normal points away from ``centre``."""
    triangles = geometry.indices.reshape(-1, 3)
    corners = geometry.positions[triangles].astype('d')
    faces = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    away = np.sum(faces * (corners.mean(axis=1) - np.asarray(centre)), axis=1) > 0
    return float(away.mean())


def test_a_box_has_the_size_asked_and_faces_out():
    box = kit.box((2.0, 1.0, 0.5), 0.1)
    finite(box)
    low, high = kit.bounds_of(box)
    assert np.allclose(high - low, (2.0, 1.0, 0.5), atol=1e-5)
    assert outward(box) == 1.0


def test_a_box_leaves_out_the_faces_not_asked_for():
    open_top = kit.box((1, 1, 1), 0.0, faces='xXyzZ')
    assert len(open_top.indices) // 3 == 5 * 2


def test_a_rounded_edge_has_normals_between_its_faces():
    box = kit.box((1, 1, 1), 0.2, segments=3)
    corner = box.positions[np.argmax(box.positions.sum(axis=1))]
    assert corner.sum() < 1.5 - 0.05          # the corner is cut back
    unit = np.asarray(box.normals, 'd')
    assert np.allclose(np.linalg.norm(unit, axis=1), 1.0, atol=1e-4)


def test_a_mirror_reverses_the_winding_so_the_faces_still_face_out():
    wedge = kit.cylinder(0.5, 1.0, 12)
    moved = kit.turned(wedge, (3.0, 0.0, 0.0))
    mirrored = kit.mirror_x(moved)
    assert outward(mirrored, (-3.0, 0.5, 0.0)) == 1.0
    low, high = kit.bounds_of(mirrored)
    assert (low[0] + high[0]) / 2.0 == pytest.approx(-3.0, abs=0.01)


def test_a_revolve_of_a_profile_is_closed_and_faces_out():
    column = kit.revolve([(0.0, 0.0), (1.0, 0.0), (1.0, 2.0), (0.0, 2.0)], 16, 1.0, sharp=[1, 2])
    finite(column)
    assert outward(column, (0.0, 1.0, 0.0)) == 1.0
    low, high = kit.bounds_of(column)
    assert high[1] == pytest.approx(2.0)


def test_a_tube_follows_its_path_and_tapers():
    path = [(0, 0, 0), (0, 1, 0), (0, 2, 0.5)]
    tube = kit.tube(path, [0.2, 0.1, 0.05], 8, 0.5)
    finite(tube)
    low, high = kit.bounds_of(tube)
    assert high[1] >= 1.99 and high[2] >= 0.5


def test_a_grid_cuts_a_skin_into_pieces_that_share_normals():
    rings = np.array([[(math.cos(a) * (1 + 0.1 * s), s, math.sin(a)) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)] for s in range(6)])
    grid = kit.Grid(rings, closed=True)
    mask = np.zeros((5, 12), bool)
    mask[1:3, 2:5] = True
    window = grid.select(mask)
    rest = grid.select(~mask)
    finite(window)
    assert len(window.indices) // 3 == 6 * 2 and len(rest.indices) // 3 == (60 - 6) * 2
    assert len(grid.edge_between(mask)) == 2 * 3 + 2 * 2


def test_quad_shows_the_whole_picture_facing_minus_z():
    quad = kit.quad(2.0, 1.0)
    assert np.allclose(quad.normals, (0, 0, -1))
    assert quad.texcoords.min() == 0.0 and quad.texcoords.max() == 1.0
    top = quad.positions[:, 1] > 0
    assert (quad.texcoords[top, 1] == 0.0).all()         # the top edge shows the picture's top row


def test_a_catenary_hangs_its_sag_at_the_middle():
    wire = kit.catenary((0, 5, 0), (10, 5, 0), 0.6, 21)
    assert wire[10, 1] == pytest.approx(5.0 - 0.6)
    assert wire[0, 1] == wire[-1, 1] == 5.0


def test_a_bezier_passes_through_its_ends():
    curve = kit.bezier([(0, 0, 0), (1, 2, 0), (3, 0, 0)], 9)
    assert np.allclose(curve[0], (0, 0, 0)) and np.allclose(curve[-1], (3, 0, 0))


def test_tangents_run_along_u_with_the_bitangent_toward_the_top_of_the_map():
    quad = kit.quad(1.0, 1.0)
    tangent = quad.tangents[:, :3]
    # u grows toward -x for a viewer at -z, so the tangent points along -x
    assert np.allclose(tangent, (-1, 0, 0), atol=1e-5)
    bitangent = np.cross(quad.normals, tangent) * quad.tangents[:, 3:]
    assert (bitangent[:, 1] > 0).all()


def test_a_builder_makes_one_mesh_for_each_material_and_a_part_for_each_child():
    builder = kit.Builder('t')
    builder.add('chrome', kit.box((1, 1, 1)), kit.box((1, 1, 1)), matrix=kit.trs((0, 1, 0)))
    builder.add('rubber', kit.box((1, 1, 1)))
    child = builder.child('wheel', (2, 0, 0))
    child.add('rubber', kit.box((1, 1, 1)))
    builder.light('PointLight', 'bulb', location=(0, 1, 0), intensity=3.0)
    template = builder.template()
    first = template.instance(light_scale=2.0)
    assert len(first.children) == 4          # two shapes, a light, one child transform
    assert first.lights[0].intensity == 6.0
    assert first.named['wheel'].translation[0] == 2.0
    assert template.triangles == 48
    assert template.bounds[1][0] == pytest.approx(2.5)
