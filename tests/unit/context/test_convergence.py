"""How long a capture waits for a picture that is averaged over frames to stop changing."""

import pytest

from OpenGLContext.context import Context
from OpenGLContext.convergence import MARGIN, Convergence


def drawn_until_settled(counts, limit=5000):
    """The frames drawn before nothing more is wanted, ``counts(frame)`` being what the pass says after each."""
    waiting = Convergence()
    for frame in range(limit):
        waiting.note(counts(frame))
        if waiting.wanted == 0:
            return frame
    pytest.fail('still waiting after %d frames' % limit)


class TestAStillScene:
    def test_it_is_waited_for_until_it_has_converged(self):
        assert drawn_until_settled(lambda frame: max(0, 400 - frame)) == 400

    def test_a_count_that_starts_again_once_is_waited_for_in_full(self):
        """The histories start again when a scene has finished loading."""
        assert drawn_until_settled(lambda frame: max(0, 400 - frame if frame < 399 else 799 - frame)) == 799

    def test_a_count_that_falls_now_and_then_is_waited_for(self):
        assert drawn_until_settled(lambda frame: max(0, 20 - frame // 50)) == 1000

    def test_what_is_wanted_is_what_the_pass_said(self):
        waiting = Convergence()
        waiting.note(7)
        assert waiting.wanted == 7
        waiting.note(-1)
        assert waiting.wanted == 0


class TestAMovingScene:
    def test_the_wait_ends(self):
        """A morphing shape starts the bounce light's count again in every frame."""
        assert drawn_until_settled(lambda frame: 400) == 400 + MARGIN + 1

    def test_it_ends_where_the_scene_moves_in_some_frames_only(self):
        assert drawn_until_settled(lambda frame: 400 - frame % 3) == 402 + MARGIN + 1

    def test_a_scene_that_then_stops_is_waited_for_again(self):
        waiting = Convergence()
        for _ in range(1000):
            waiting.note(400)
        assert waiting.wanted == 0
        waiting.note(399)
        assert waiting.wanted == 399


def test_shapes_still_being_made_are_no_part_of_the_wait():
    waiting = Convergence()
    for _ in range(1000):
        waiting.note(400, preparing=True)
    assert waiting.wanted == 400


def test_a_context_stops_wanting_frames_of_a_scene_that_never_settles():
    context = Context.__new__(Context)
    for _ in range(400 + MARGIN + 1):
        context.noteConvergence(400)
        assert context.framesToConverge() == 400
    context.noteConvergence(400)
    assert context.framesToConverge() == 0
