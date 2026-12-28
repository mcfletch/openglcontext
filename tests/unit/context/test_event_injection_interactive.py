"""Genuine end-to-end exercise of the event-injection subsystem.

Drives a real OpenGLContext through the whole path -- socket IPC ->
EventInjector -> event manager -> a bound handler -- by injecting a mouse click
and asserting the handler ran, which is the claim the unit tests around
event_injector.py cannot make on their own.
"""


import pytest

from OpenGLContext.testing.display import display_available
from tests.helpers.interactive_clicks import assert_injected_click_reaches_handler


@pytest.mark.interactive
@pytest.mark.skipif(not display_available(), reason="no GL render target available")
def test_injected_click_reaches_handler(interactive_runner):
    """An injected mouse click is dispatched to the application handler."""
    assert_injected_click_reaches_handler(interactive_runner)
