"""A click is delivered to an application that renders only on demand.

An asynchronous pick is read back during a render later than the one that
queued it. An editor or a viewer has nothing to animate while that is in
flight, so unless the pass asks for the frame its own readback needs, the click
waits for whatever unrelated event happens to ask for one -- and the menu it
opened appears when the pointer next moves, seconds later.
"""

import pytest

from OpenGLContext.testing.display import display_available
from tests.helpers.interactive_clicks import assert_picked_click_reaches_application


@pytest.mark.interactive
@pytest.mark.skipif(not display_available(), reason="no GL render target available")
def test_picked_click_reaches_an_on_demand_application(interactive_runner):
    """One click, through the selection pass, with nothing else asking to draw."""
    assert_picked_click_reaches_application(interactive_runner)
