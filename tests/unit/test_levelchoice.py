"""The level each LOD node of a frame draws, chosen from the frame's viewers with no GL."""
import logging

import numpy as np

from OpenGLContext.passes.levelchoice import LevelChoice
from OpenGLContext.scenegraph import lod
from OpenGLContext.scenegraph.transform import Transform


class Path(list):
    def __init__(self, node, matrix=None):
        super().__init__([node])
        self.matrix = np.identity(4) if matrix is None else matrix

    def transformMatrix(self):
        return self.matrix


def viewer(distance, tangent=1.0):
    matrix = np.identity(4)
    matrix[3, 2] = -distance
    return lod.Viewer(matrix, tangent)


def node():
    return lod.LOD(level=[Transform(), Transform(), Transform()], range=[10.0, 20.0])


class TestChoosing:
    def test_a_node_takes_the_level_its_distance_names_and_the_choice_says_it_changed(self):
        near, far = node(), node()
        choice = LevelChoice()
        assert choice.choose([Path(near), Path(far, _moved(25.0))], [viewer(5.0)], 1) is True
        assert (near.whichLevel, far.whichLevel) == (0, 2)

    def test_the_finest_level_any_viewer_asks_for_is_drawn(self):
        found = node()
        LevelChoice().choose([Path(found)], [viewer(30.0), viewer(15.0)], 1)
        assert found.whichLevel == 1

    def test_nothing_changing_is_not_a_change(self):
        found = node()
        choice = LevelChoice()
        paths = [Path(found)]
        choice.choose(paths, [viewer(15.0)], 1)
        assert choice.choose(paths, [viewer(15.0)], 1) is False
        assert choice.choose(paths, [viewer(15.0)], 2) is False, 'a new generation chooses again and finds the same level'
        assert choice.choose(paths, [viewer(25.0)], 2) is True

    def test_a_node_that_cannot_be_placed_is_reported_once_and_the_rest_chosen(self, caplog):
        class Broken(Path):
            def transformMatrix(self):
                raise RuntimeError('no matrix')

        other, broken = node(), node()
        choice = LevelChoice()
        with caplog.at_level(logging.WARNING):
            for generation in (1, 2):
                choice.choose([Broken(broken), Path(other)], [viewer(15.0)], generation)
        assert other.whichLevel == 1
        assert len([r for r in caplog.records if 'could not place' in r.getMessage()]) == 1

    def test_no_paths_or_no_viewers_choose_nothing(self):
        found = node()
        assert LevelChoice().choose([], [viewer(5.0)], 1) is False
        assert LevelChoice().choose([Path(found)], [], 1) is False


def _moved(z):
    matrix = np.identity(4)
    matrix[3, 2] = -z
    return matrix
