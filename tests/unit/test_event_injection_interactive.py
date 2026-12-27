"""Genuine end-to-end exercise of the event-injection subsystem.

Drives a real OpenGLContext through the whole path -- socket IPC ->
EventInjector -> event manager -> a bound handler -- by injecting a mouse click
and asserting the handler ran, which is the claim the unit tests around
event_injector.py cannot make on their own.
"""


import pytest

from OpenGLContext.testing import glcontext
from OpenGLContext.testing.display import display_available
from OpenGLContext.testing.paths import tests_root
TESTS_DIR = tests_root(__file__)
TARGET = TESTS_DIR / "helpers" / "interactive_click_target.py"
CLICK_MARKER = "INJECTED_CLICK_DISPATCHED"


@pytest.mark.interactive
@pytest.mark.skipif(not display_available(), reason="no GL render target available")
def test_injected_click_reaches_handler(interactive_runner):
    """An injected mouse click is dispatched to the application handler."""
    refusal = glcontext.profile_unavailable('compatibility')
    if refusal:
        pytest.skip(refusal)
    # GLFW/context startup time varies a lot under parallel CI load, so rather
    # than bet on one fixed instant, inject the click several times spread over
    # a few seconds; the handler is idempotent and the marker only has to appear
    # once. This keeps the test from being wall-clock-fragile.
    click = {'type': 'mousebutton', 'x': 100, 'y': 100, 'button': 0, 'state': 1}
    events = [{'type': 'wait', 'duration': 1.0}]
    for _ in range(6):
        events.append(click)
        events.append({'type': 'wait', 'duration': 0.5})

    result = interactive_runner(
        TARGET,
        events=events,
        env={'OPENGLCONTEXT_PROFILE': 'compatibility'},
        timeout=90,
    )

    assert CLICK_MARKER in result.stdout, (
        "injected click never reached the handler.\n"
        f"returncode={result.returncode} timed_out={result.timed_out}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
