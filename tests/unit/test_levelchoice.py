"""The level each LOD node of a frame draws, chosen from the frame's viewers with no GL."""
import logging

import numpy as np

from OpenGLContext.passes import levelchoice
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


class TestWarming:
    """With ``warm`` each level of a node is drawn once, for the pass to make what the level draws, before the node chooses by distance."""

    def test_every_level_is_shown_in_turn_as_the_pass_says_each_is_made(self):
        found, other = node(), node()
        choice = LevelChoice(warm=True)
        paths = [Path(found), Path(other, _moved(25.0))]
        shown = []
        for _frame in range(6):
            choice.choose(paths, [viewer(5.0)], 1, ready=True)
            shown.append((found.whichLevel, other.whichLevel))
        assert shown[:3] == [(0, 0), (1, 1), (2, 2)]
        assert shown[3:] == [(0, 2)] * 3, 'then each takes the level its distance names'

    def test_a_level_stays_until_the_pass_has_made_what_it_draws(self):
        found = node()
        choice = LevelChoice(warm=True)
        shown = []
        for ready in (True, False, False, True, True, True):
            choice.choose([Path(found)], [viewer(5.0)], 1, ready=ready)
            shown.append(found.whichLevel)
        assert shown == [0, 0, 0, 1, 2, 0]

    def test_a_level_that_is_never_made_is_left_after_a_while(self):
        found = node()
        choice = LevelChoice(warm=True)
        frames = 0
        while choice.warming != 0 or frames == 0:
            choice.choose([Path(found)], [viewer(5.0)], 1, ready=False)
            frames += 1
            assert frames < 10 * levelchoice.WARM_PATIENCE
        assert levelchoice.WARM_PATIENCE <= frames <= 3 * (levelchoice.WARM_PATIENCE + 1) + 1
        assert found.whichLevel == 0, 'it chooses by distance'

    def test_the_rounds_still_to_come_are_counted(self):
        a, b = node(), lod.LOD(level=[Transform(), Transform()], range=[10.0])
        choice = LevelChoice(warm=True)
        assert choice.warming == 0
        choice.choose([Path(a), Path(b)], [viewer(5.0)], 1)
        assert choice.warming == 3
        for _ in range(3):
            choice.choose([Path(a), Path(b)], [viewer(5.0)], 1)
        assert choice.warming == 0

    def test_a_node_that_arrives_after_the_first_choice_is_not_warmed(self):
        first, later = node(), node()
        choice = LevelChoice(warm=True)
        for _ in range(4):
            choice.choose([Path(first)], [viewer(5.0)], 1)
        assert choice.warming == 0
        choice.choose([Path(first), Path(later, _moved(25.0))], [viewer(5.0)], 2)
        assert choice.warming == 0 and first.whichLevel == 0 and later.whichLevel == 2, 'it chooses by distance from its first frame'

    def test_a_node_that_arrives_after_warm_is_switched_off_chooses_by_distance(self):
        first, later = node(), node()
        choice = LevelChoice(warm=True)
        for _ in range(4):
            choice.choose([Path(first)], [viewer(5.0)], 1)
        choice.warm = False
        choice.choose([Path(first), Path(later, _moved(25.0))], [viewer(5.0)], 2)
        assert later.whichLevel == 2 and choice.warming == 0

    def test_without_warm_the_first_frame_chooses_by_distance(self):
        found = node()
        choice = LevelChoice()
        choice.choose([Path(found, _moved(25.0))], [viewer(5.0)], 1)
        assert found.whichLevel == 2 and choice.warming == 0


def _moved(z):
    matrix = np.identity(4)
    matrix[3, 2] = -z
    return matrix
