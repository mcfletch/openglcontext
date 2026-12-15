"""Keeping ground cover off a road."""
import pickle

import numpy as np
import pytest

from OpenGLContext.scenegraph.vegetation.roadside import RoadClearance, either

LINE = np.array([[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [100.0, 0.0, 100.0]])


class TestWhatIsOnTheRoad:
    def test_within_reach_of_the_line_is_on_it(self) -> None:
        road = RoadClearance([(LINE, 6.0)])
        x = np.array([50.0, 50.0, 50.0, 100.0, 94.5, 200.0])
        z = np.array([0.0, 5.9, 6.1, 50.0, 50.0, 200.0])
        assert road(x, z).tolist() == [True, True, False, True, True, False]

    def test_a_road_may_be_wider_in_places(self) -> None:
        road = RoadClearance([(LINE, np.array([6.0, 10.0, 6.0]))])
        assert road(50.0, 9.0) and not road(50.0, 11.0)

    def test_it_answers_in_the_shape_asked(self) -> None:
        assert RoadClearance([(LINE, 6.0)])(np.zeros((3, 4)), np.zeros((3, 4))).shape == (3, 4)

    def test_a_stretch_left_off_the_ground_clears_nothing(self) -> None:
        road = RoadClearance([(LINE, 6.0, np.array([False, True, True]))])
        assert not road(np.array([50.0]), np.array([0.0])).any()
        assert road(np.array([100.0]), np.array([50.0])).all()

    def test_a_closed_road_joins_its_ends(self) -> None:
        assert not RoadClearance([(LINE, 6.0)])(50.0, 50.0)
        assert RoadClearance([(LINE, 6.0)], closed=True)(50.0, 50.0)

    def test_it_travels_to_a_worker(self) -> None:
        road = pickle.loads(pickle.dumps(RoadClearance([(LINE, 6.0)])))
        assert road(50.0, 0.0)

    def test_a_reach_is_a_distance(self) -> None:
        with pytest.raises(ValueError):
            RoadClearance([(LINE, 0.0)])


class TestTwoReasonsForNoPlant:
    def test_either_one_is_enough(self) -> None:
        both = either(None, RoadClearance([(LINE, 6.0)]), lambda x, z: np.asarray(x) > 150.0)
        assert both(np.array([50.0, 160.0, 50.0]), np.array([0.0, 80.0, 80.0])).tolist() == [True, True, False]
