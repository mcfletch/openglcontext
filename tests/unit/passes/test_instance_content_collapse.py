"""Headless tests for Stage 3 opportunistic collapse: distinct geometry NODES
that carry identical vertex content batch together (glTF repeated meshes, or the
same primitive authored several times), keyed by content rather than identity.
"""
import pytest
import numpy as np

from OpenGLContext.passes.instancing import (
    geometry_content_key, build_instance_groups,
    geometry_instance_key,
)
from OpenGLContext.scenegraph.pbrmesh import PBRMesh


class FakeShape:
    def __init__(self, geometry, material=None):
        self.geometry = geometry
        self.appearance = type('A', (), {'material': material, 'texture': None})()


def mesh(seed=0):
    tri = np.array([(0, 0, 0), (1, 0, 0), (seed, 1, 0)], 'f')
    return PBRMesh(positions=tri, normals=[(0, 0, 1)] * 3, indices=[0, 1, 2])


def rec(shape):
    return ((False, [], 0.0), np.eye(4), np.eye(4), None, [shape], shape)


class TestContentKey:
    def test_distinct_nodes_same_content_same_key(self):
        # Two separate PBRMesh objects, identical arrays -> identical content key.
        a, b = mesh(0), mesh(0)
        assert a is not b
        assert geometry_content_key(FakeShape(a)) == geometry_content_key(FakeShape(b))

    def test_different_content_different_key(self):
        assert (geometry_content_key(FakeShape(mesh(0)))
                != geometry_content_key(FakeShape(mesh(9))))

    def test_key_is_cached_on_node(self):
        m = mesh(0)
        geometry_content_key(FakeShape(m))
        assert getattr(m, '_instance_content_id', None) is not None


class TestContentKeyFollowsTheMesh:
    """The content id is kept on the mesh and made again when the arrays it was hashed from are replaced or moved"""

    def test_the_key_follows_every_input_it_is_made_from(self):
        from OpenGLContext.testing.memo import check_memo_inputs
        held = mesh(0)

        def clone():
            return PBRMesh(positions=held.positions.copy(), normals=held.normals.copy(),
                           indices=held.indices.copy())

        check_memo_inputs(lambda: geometry_content_key(FakeShape(held)), [
            ('positions replaced', lambda: setattr(held, 'positions', np.array(
                [(0, 0, 0), (2, 0, 0), (0, 3, 0)], 'f'))),
            ('indices replaced', lambda: setattr(held, 'indices', np.array([2, 1, 0], 'u4'))),
            ('normals replaced', lambda: setattr(held, 'normals', np.array([(0, 1, 0)] * 3, 'f'))),
            ('positions written in place', lambda: held.set_vertices(
                np.array([(0, 0, 0), (5, 0, 0), (0, 5, 0)], 'f'))),
        ], fresh=lambda: geometry_content_key(FakeShape(clone())))

    def test_a_key_that_nothing_changed_is_not_hashed_again(self, monkeypatch):
        import hashlib
        held = mesh(0)
        geometry_content_key(FakeShape(held))
        made = []
        real = hashlib.blake2b
        monkeypatch.setattr(hashlib, 'blake2b', lambda *a, **k: made.append(1) or real(*a, **k))
        geometry_content_key(FakeShape(held))
        assert not made


class TestAContentKeyThatRaises:
    @pytest.mark.tolerates_failures
    def test_the_failure_is_logged_once_for_the_kind_of_geometry(self, caplog):
        import logging

        class Broken:
            positions = None

            def instanceContentKey(self):
                raise RuntimeError('no signature today')

        with caplog.at_level(logging.WARNING, logger='OpenGLContext.passes.instancing'):
            for _ in range(3):
                geometry_content_key(FakeShape(Broken()))
        assert [record.getMessage() for record in caplog.records].count(
            'Broken.instanceContentKey raised RuntimeError: no signature today') == 1


class TestCollapseGrouping:
    def test_identical_distinct_nodes_collapse(self):
        m1, m2, m3 = mesh(0), mesh(0), mesh(0)   # distinct nodes, same content
        recs = [rec(FakeShape(m1)), rec(FakeShape(m2)), rec(FakeShape(m3))]
        groups, singles = build_instance_groups(
            recs, min_instances=2, key=geometry_content_key,
            instanceable=lambda _p: True)
        assert len(groups) == 1
        assert len(groups[0].members) == 3
        assert singles == []

    def test_identity_key_would_not_collapse(self):
        # Contrast: the identity key keeps distinct nodes separate (why Stage 3
        # needs a content key).
        recs = [rec(FakeShape(mesh(0))) for _ in range(3)]
        groups, singles = build_instance_groups(
            recs, min_instances=2, key=geometry_instance_key,
            instanceable=lambda _p: True)
        assert groups == []
        assert len(singles) == 3


class TestUniqueMesh:
    """A mesh no other node repeats is not hashed to look for a copy: terrain and tiles are
    large, are built as the camera nears them and match nothing."""

    def test_a_unique_mesh_is_keyed_by_its_node_and_its_arrays_are_not_hashed(self):
        m = PBRMesh(positions=[(0, 0, 0), (1, 0, 0), (0, 1, 0)], normals=[(0, 0, 1)] * 3,
                    indices=[0, 1, 2], unique=True)
        key = geometry_content_key(FakeShape(m))
        assert key[0] == id(m)
        assert getattr(m, '_instance_content_id', None) is None

    def test_two_unique_meshes_with_one_content_stay_apart(self):
        recs = [rec(FakeShape(PBRMesh(positions=mesh(0).positions, normals=mesh(0).normals,
                                      indices=[0, 1, 2], unique=True))) for _ in range(3)]
        groups, singles = build_instance_groups(
            recs, min_instances=2, key=geometry_content_key, instanceable=lambda _p: True)
        assert groups == []
        assert len(singles) == 3

    def test_a_mesh_is_not_unique_unless_it_says_so(self):
        assert PBRMesh().unique is False
        assert PBRMesh(unique=True).unique is True
