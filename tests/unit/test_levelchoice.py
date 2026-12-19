"""The level each LOD node of a frame draws, chosen from the frame's viewers with no GL."""
import logging

import numpy as np
import pytest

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


class CountingPath(Path):
    """A path that says how many times it was asked for its matrix."""

    def __init__(self, node, matrix=None):
        super().__init__(node, matrix)
        self.asked = 0

    def transformMatrix(self):
        self.asked += 1
        return self.matrix


class TestAMotionStamp:
    """A frame that says nothing the choice is made from has changed asks no path for its matrix."""

    def test_a_frame_with_the_motion_of_the_last_asks_no_path_for_its_matrix(self):
        found = node()
        choice = LevelChoice()
        path = CountingPath(found)
        choice.choose([path], [viewer(15.0)], 1, motion=7)
        asked = path.asked
        assert choice.choose([path], [viewer(15.0)], 1, motion=7) is False
        assert path.asked == asked

    def test_a_frame_with_another_motion_asks_the_paths_and_finds_the_level_of_where_a_node_is(self):
        found = node()
        choice = LevelChoice()
        path = CountingPath(found)
        choice.choose([path], [viewer(15.0)], 1, motion=7)
        path.matrix = _moved(25.0)
        assert choice.choose([path], [viewer(15.0)], 1, motion=8) is True
        assert found.whichLevel == 2

    def test_a_camera_that_moved_chooses_again_whatever_the_motion(self):
        found = node()
        choice = LevelChoice()
        path = CountingPath(found)
        choice.choose([path], [viewer(15.0)], 1, motion=7)
        assert choice.choose([path], [viewer(25.0)], 1, motion=7) is True
        assert found.whichLevel == 2

    def test_other_paths_choose_again_whatever_the_motion(self):
        found = node()
        choice = LevelChoice()
        choice.choose([CountingPath(found)], [viewer(15.0)], 1, motion=7)
        far = CountingPath(found, _moved(25.0))
        assert choice.choose([far], [viewer(15.0)], 2, motion=7) is True
        assert far.asked

    def test_a_field_that_decides_a_level_chooses_again_whatever_the_motion(self):
        found = node()
        choice = LevelChoice()
        path = CountingPath(found)
        choice.choose([path], [viewer(15.0)], 1, motion=7)
        found.range = [20.0, 30.0]
        assert choice.choose([path], [viewer(15.0)], 1, motion=7) is True
        assert found.whichLevel == 0

    def test_without_a_motion_every_frame_asks_the_paths(self):
        found = node()
        choice = LevelChoice()
        path = CountingPath(found)
        choice.choose([path], [viewer(15.0)], 1)
        asked = path.asked
        choice.choose([path], [viewer(15.0)], 1)
        assert path.asked > asked

    def test_a_node_still_warming_chooses_again_whatever_the_motion(self):
        found = node()
        choice = LevelChoice(warm=True)
        path = CountingPath(found)
        choice.choose([path], [viewer(15.0)], 1, ready=False, motion=7)
        assert choice.warming
        asked = path.asked
        choice.choose([path], [viewer(15.0)], 1, ready=True, motion=7)
        assert path.asked > asked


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


class TestTheWholeSetAtOnce:
    """A set of ordinary LOD and ScreenCoverageLOD nodes is chosen for in array expressions, to the levels each would choose alone."""

    @staticmethod
    def pair(random, index):
        """Two identical nodes: one for each way of choosing."""
        levels = int(random.integers(2, 5))
        hysteresis = float(random.choice([0.0, 0.1, 0.5]))
        made = []
        centre = tuple(random.uniform(-3, 3, 3))
        if index % 2:
            ranges = np.sort(random.uniform(2.0, 60.0, levels - 1)).tolist()
            for _ in range(2):
                found = lod.LOD(level=[Transform() for _ in range(levels)], range=ranges, center=centre)
                found.hysteresis = hysteresis
                made.append(found)
        else:
            coverage = np.sort(random.uniform(0.0, 0.6, levels))[::-1].tolist()
            if index % 4 == 0:
                coverage[-1] = 0.0
            radius = float(random.choice([0.0, 0.5, 2.0, 8.0]))
            for _ in range(2):
                found = lod.ScreenCoverageLOD(level=[Transform() for _ in range(levels)], screenCoverage=coverage, radius=radius,
                                              center=centre)
                found.hysteresis = hysteresis
                made.append(found)
        scale = float(random.choice([1.0, 1.0, 2.5]))
        place = np.identity(4)
        place[3, :3] = random.uniform(-40, 40, 3)
        place[:3, :3] *= scale
        return made, place

    @staticmethod
    def viewer_at(random, orthographic=False):
        matrix = np.identity(4)
        matrix[3, :3] = random.uniform(-60, 60, 3)
        return lod.Viewer(matrix, float(random.uniform(0.3, 1.2)), orthographic)

    def test_every_node_draws_the_level_it_chooses_alone_over_a_walk_of_cameras(self):
        random = np.random.default_rng(7)
        made = [self.pair(random, index) for index in range(48)]
        whole, alone = LevelChoice(), LevelChoice()
        alone.columns = False
        paths_whole = [Path(nodes[0], place) for nodes, place in made]
        paths_alone = [Path(nodes[1], place) for nodes, place in made]
        for step in range(60):
            viewers = [self.viewer_at(random, orthographic=step % 7 == 3)]
            if step % 5 == 0:
                viewers.append(self.viewer_at(random))
            assert whole.choose(paths_whole, viewers, 1) == alone.choose(paths_alone, viewers, 1), step
            assert [nodes[0].whichLevel for nodes, _place in made] == [nodes[1].whichLevel for nodes, _place in made], step

    def test_a_node_that_holds_its_level_is_asked_nothing_by_a_frame(self, monkeypatch):
        found = [lod.ScreenCoverageLOD(level=[Transform(), Transform()], screenCoverage=[0.5, 0.0], radius=1.0) for _ in range(6)]
        choice = LevelChoice()
        paths = [Path(each) for each in found]
        choice.choose(paths, [viewer(10.0)], 1)
        calls = []
        for each in found:
            monkeypatch.setattr(type(each), 'selectAt', lambda self, *a: calls.append(self) or False)
            monkeypatch.setattr(type(each), 'distanceCentre', lambda self: calls.append(self) or (0.0, 0.0, 0.0))
        choice.choose(paths, [viewer(10.5)], 1)
        assert not calls

    def test_a_field_of_a_node_set_between_frames_is_read_by_the_next(self):
        found = lod.ScreenCoverageLOD(level=[Transform(), Transform()], screenCoverage=[0.5, 0.0], radius=1.0)
        choice = LevelChoice()
        choice.choose([Path(found)], [viewer(10.0)], 1)
        assert found.whichLevel == 1
        found.screenCoverage = [0.01, 0.0]
        assert choice.choose([Path(found)], [viewer(10.1)], 1) is True
        assert found.whichLevel == 0
        found.radius = 0.001
        choice.choose([Path(found)], [viewer(10.2)], 1)
        assert found.whichLevel == 1

    def test_a_node_of_a_kind_of_its_own_is_chosen_for_where_it_is(self):
        class Own(lod.LOD):
            def levelAt(self, distance, scale, tangent):
                return 2

        mine, plain = Own(level=[Transform(), Transform(), Transform()], range=[1.0, 2.0]), node()
        LevelChoice().choose([Path(mine), Path(plain)], [viewer(1.5)], 1)
        assert (mine.whichLevel, plain.whichLevel) == (2, 0)


class TestNativeLevels:
    """``native/render_core``'s ``lod_levels`` is the arithmetic of ``LevelColumns.levels_for`` over a viewer."""

    @staticmethod
    def columns(random, count=200):
        made = [TestTheWholeSetAtOnce.pair(random, index) for index in range(count)]
        found = levelchoice.LevelColumns.of([nodes[0] for nodes, _place in made], lod.level_generation())
        return found, np.asarray([place for _nodes, place in made], 'd')

    @pytest.mark.parametrize('orthographic', [False, True])
    def test_the_native_levels_are_the_numpy_levels(self, monkeypatch, orthographic):
        native = pytest.importorskip('opengl_render_core')
        random = np.random.default_rng(11)
        columns, worlds = self.columns(random)
        # a node at the viewer's own place and one that is nowhere
        worlds[1, 3, :3] = 0.0
        worlds[2, 3, 0] = np.nan
        for step in range(40):
            viewer = TestTheWholeSetAtOnce.viewer_at(random, orthographic)
            current = random.integers(-1, 4, len(columns.nodes))
            current = np.where(current >= columns.levels, columns.levels - 1, current)
            shown = random.random(len(columns.nodes)) < 0.7
            monkeypatch.setattr(levelchoice, 'NATIVE', None)
            expected = columns.levels_seen(worlds, viewer, current, shown)
            monkeypatch.setattr(levelchoice, 'NATIVE', native)
            assert columns.levels_seen(worlds, viewer, current, shown).tolist() == expected.tolist(), step

    def test_the_native_core_chooses_where_it_is_there(self, monkeypatch):
        native = pytest.importorskip('opengl_render_core')
        asked = []

        class Native:
            @staticmethod
            def lod_levels(*arguments):
                asked.append(len(arguments[0]))
                return native.lod_levels(*arguments)

        monkeypatch.setattr(levelchoice, 'NATIVE', Native)
        found = node()
        LevelChoice().choose([Path(found)], [viewer(15.0)], 1)
        assert asked == [1]
        assert found.whichLevel == 1
