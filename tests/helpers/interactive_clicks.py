"""The two end-to-end clicks, delivered to a real application in a child process."""
import pytest

from OpenGLContext.testing import glcontext
from OpenGLContext.testing.paths import tests_root

TESTS_DIR = tests_root(__file__)
INJECTED_TARGET = TESTS_DIR / "helpers" / "interactive_click_target.py"
INJECTED_MARKER = "INJECTED_CLICK_DISPATCHED"
PICKED_TARGET = TESTS_DIR / "helpers" / "ondemand_click_target.py"
PICKED_MARKER = "PICKED_CLICK_DISPATCHED"


def assert_injected_click_reaches_handler(interactive_runner):
    """Assert that an injected mouse click reaches the application's handler."""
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
        INJECTED_TARGET,
        events=events,
        env={'OPENGLCONTEXT_PROFILE': 'compatibility'},
        timeout=90,
    )

    assert INJECTED_MARKER in result.stdout, (
        "injected click never reached the handler.\n"
        f"returncode={result.returncode} timed_out={result.timed_out}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def assert_picked_click_reaches_application(interactive_runner):
    """Assert that a picked click reaches an application that renders only on demand."""
    refusal = glcontext.profile_unavailable('core')
    if refusal:
        pytest.skip(refusal)
    events = [
        # The first frame compiles the programs, which takes several seconds with no shader cache.
        {'type': 'wait', 'duration': 8.0},
        {'type': 'mousebutton', 'x': 200, 'y': 200, 'button': 0, 'state': 1,
         'pick': True},
        # Until the handler has run: a click that waits for an unrelated redraw never
        # comes, and a slow machine (a run under coverage tracing) is given the time.
        {'type': 'wait_for_output', 'text': PICKED_MARKER, 'timeout': 40.0},
    ]

    result = interactive_runner(
        PICKED_TARGET,
        events=events,
        env={'OPENGLCONTEXT_PROFILE': 'core', 'OPENGLCONTEXT_BACKEND': 'glfw'},
        timeout=90,
    )

    assert PICKED_MARKER in result.stdout, (
        "a picked click never reached the handler of an application that "
        "renders only on demand.\n"
        f"returncode={result.returncode} timed_out={result.timed_out}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
