"""The matrices of many paths worked out together (``passes/pathmatrices.py``) are those each path answers when asked alone; no device."""
import numpy as np
import pytest
from vrml.vrml97 import transformmatrix

from OpenGLContext.passes import pathmatrices
from OpenGLContext.passes.pathmatrices import path_matrices
from OpenGLContext.scenegraph.basenodes import Box, Group, Shape, Transform
from OpenGLContext.scenegraph.billboard import Billboard
from OpenGLContext.scenegraph.nodepath import NodePath
from OpenGLContext.scenegraph.transform import MatrixTransform


#: A path asked alone multiplies its float32 fields as they are; the sums here are of numbers up to 20.
FLOAT32 = 1e-5


@pytest.fixture(autouse=True)
def together(monkeypatch):
    """However few the paths, they are worked out together."""
    monkeypatch.setattr(pathmatrices, '_FEW', 0)


def scene():
    """The nodes and paths of a tree that mixes what a path may hold, the same each time."""
    nodes, paths = [], []
    root = Transform(translation=(10.0, 0.0, 0.0), rotation=(0, 1, 0, 0.3))
    for number in range(6):
        outer = Transform(translation=(number, 1.0, 0.0), rotation=(0.0, 0.6, 0.8, 0.2 * number))
        middle = Group()
        inner = Transform(center=(0.5, 0.0, number))
        fixed = MatrixTransform() if number == 4 else Transform()
        shape = Shape(geometry=Box())
        nodes.extend((outer, inner, fixed))
        path = NodePath([root])
        for node in (outer, middle, inner, fixed, shape):
            path = path + [node]
            paths.append(path)
    return root, nodes, paths


def held(paths):
    for path in paths:
        path.transformMatrix()


def move(root, nodes, step):
    root.rotation = (0, 1, 0, 0.3 + step)
    for number, node in enumerate(nodes):
        kind = (number + step) % 7
        if kind == 0:
            node.rotation = (0.0, 0.0, 0.0, 1.0)            # an axis of no length
        elif kind == 1:
            node.rotation = (3.0, 0.0, 4.0, 0.5 * step + 1)   # a long axis
        elif kind == 2:
            node.scale = (1.0, 2.0, 1.0)
            node.rotation = (1, 0, 0, 0.4)
        elif kind == 3:
            node.rotation = (0, 1, 0, 2.0 * np.pi)            # a whole turn
        elif kind == 4:
            node.translation = (step, 2.0, -1.0)
        elif kind == 5:
            node.scale = (1.0, 1.0, 1.0)
            node.scaleOrientation = (0, 0, 1, 0.7)
            node.rotation = (0, 0, 1, -0.4)


class TestManyPaths:
    @pytest.mark.parametrize('asked_before', [True, False])
    def test_the_matrices_are_those_each_path_answers(self, asked_before):
        root, nodes, paths = scene()
        other_root, other_nodes, others = scene()
        if asked_before:
            held(paths)
        for step in range(1, 9):
            move(root, nodes, step)
            move(other_root, other_nodes, step)
            for path, found, single in zip(paths, path_matrices(paths), others, strict=True):
                np.testing.assert_allclose(found, single.transformMatrix(), rtol=0, atol=FLOAT32)
                assert path.transformMatrix() is found
                np.testing.assert_allclose(path.transformMatrix(inverse=True), single.transformMatrix(inverse=True), rtol=0, atol=FLOAT32)

    def test_a_path_that_did_not_move_answers_the_array_it_had(self):
        _root, nodes, paths = scene()
        held(paths)
        before = path_matrices(paths)
        nodes[0].rotation = (0, 1, 0, 1.0)
        after = path_matrices(paths)
        assert after[0] is not before[0]
        assert all(now is then for now, then in zip(after[5:], before[5:], strict=True))

    def test_a_path_that_only_groups_answers_its_parents_array(self):
        _root, nodes, paths = scene()
        held(paths)
        nodes[0].rotation = (0, 1, 0, 1.0)
        found = path_matrices(paths)
        assert found[1] is found[0]

    def test_a_node_moved_again_is_worked_out_again(self):
        """The matrices filled here are let go of as those a path makes itself are."""
        _root, nodes, paths = scene()
        held(paths)
        for angle in (0.5, 1.0, 1.5):
            nodes[1].rotation = (0, 1, 0, angle)
            found = path_matrices(paths[2:3])[0]
            inner = transformmatrix.localMatrices(translation=nodes[1].translation, center=nodes[1].center, rotation=nodes[1].rotation)[0]
            np.testing.assert_allclose(found, inner @ paths[1].transformMatrix(), rtol=0, atol=1e-6)

    def test_a_node_with_a_matrix_of_its_own_kind_is_asked_for_it(self):
        node = Billboard()
        path = NodePath([Transform()]) + [node]
        held([path])
        node.localMatrices().clear()
        path[0].translation = (1.0, 0.0, 0.0)
        found = path_matrices([path])[0]
        np.testing.assert_allclose(found[3, :3], (1.0, 0.0, 0.0))

    def test_none_and_the_same_path_twice(self):
        _root, nodes, paths = scene()
        assert path_matrices([]) == []
        held(paths)
        nodes[0].rotation = (0, 1, 0, 1.0)
        first, second = path_matrices([paths[0], paths[0]])
        assert first is second

    def test_no_transform_is_asked_alone_where_all_of_them_only_turned(self, monkeypatch):
        _root, nodes, paths = scene()
        held(paths)
        for number, node in enumerate(nodes):
            if number % 3 != 2:
                node.rotation = (0, 1, 0, 1.0)
        asked = []
        monkeypatch.setattr(transformmatrix, 'localMatrices', lambda **fields: asked.append(fields))
        path_matrices(paths)
        assert not asked

    def test_a_few_paths_are_asked_one_by_one(self, monkeypatch):
        _root, nodes, paths = scene()
        held(paths)
        monkeypatch.setattr(pathmatrices, '_FEW', len(paths))
        monkeypatch.setattr(pathmatrices, '_place', None)
        nodes[0].rotation = (0, 1, 0, 1.0)
        assert path_matrices(paths)[0] is paths[0].transformMatrix()
