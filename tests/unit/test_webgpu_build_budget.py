"""A frame makes the statics of the shapes it has not drawn before for as long as the budget allows, and no shape costs it more than the one it was in."""
import pytest

from OpenGLContext.passes import webgpupass
from OpenGLContext.passes.webgpupass import STATIC_FREE, STATIC_FREE_SECONDS, STATIC_SECONDS, _BuildBudget


def made_in_a_frame(cost, remake=False, free=STATIC_FREE, seconds=STATIC_SECONDS):
    """How many shapes of ``cost`` seconds each a frame's budget lets be made."""
    budget = _BuildBudget(seconds, free)
    made = 0
    while made < 10_000 and budget.allows(remake):
        budget.spend(cost, remake)
        made += 1
    return made, budget


def test_shapes_that_are_cheap_to_make_are_made_to_the_free_count_in_a_frame():
    made, budget = made_in_a_frame(0.0002)
    assert made >= STATIC_FREE
    assert budget.spent[0] < STATIC_FREE_SECONDS


def test_a_frame_that_makes_shapes_of_twenty_five_milliseconds_makes_one():
    made, budget = made_in_a_frame(0.025)
    assert made == 1
    assert budget.deferred == 1 and budget.unbuilt == 1


def test_a_frame_stops_at_the_first_shape_that_takes_it_over_the_seconds_the_free_shapes_may_spend():
    cost = 1.5 * STATIC_SECONDS
    made, budget = made_in_a_frame(cost)
    assert 1 < made < STATIC_FREE
    assert budget.spent[0] < STATIC_FREE_SECONDS + cost


def test_shapes_that_are_remade_are_held_to_half_of_the_same():
    made, budget = made_in_a_frame(0.025, remake=True)
    assert made == 1


def test_a_loading_frame_builds_to_its_own_budget_as_before():
    made, _budget = made_in_a_frame(0.02, free=webgpupass.LOADING_FREE, seconds=webgpupass.LOADING_SECONDS)
    assert made == 13


@pytest.mark.parametrize('cost', [0.0001, 0.001, 0.005, 0.03])
def test_a_shape_is_made_in_every_frame(cost):
    _made, budget = made_in_a_frame(cost)
    assert budget.built[0] >= 1
