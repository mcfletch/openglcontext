"""Destroying a GLFW window: under Wayland the messages waiting for it are delivered while it exists."""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip('glfw')

from OpenGLContext.windowsystem import glfwdestroy
from OpenGLContext.windowsystem.glfw import GLFWSharedContext, GLFWWindowSystem


class Library:
    """What :func:`glfwdestroy.destroy_window` asks of ``glfw``, recording the order of the calls."""

    PLATFORM_WAYLAND = 3

    def __init__(self, platform: int = 3) -> None:
        self.platform = platform
        self.calls: list[str] = []
        self.heard: list[Any] = []
        self.callback: Any = self.heard.append

    def get_platform(self) -> int:
        return self.platform

    def get_wayland_display(self) -> int:
        return 0x1000

    def set_framebuffer_size_callback(self, window: Any, callback: Any) -> None:
        self.callback = callback

    def hide_window(self, window: Any) -> None:
        self.calls.append('hide')

    def destroy_window(self, window: Any) -> None:
        self.calls.append('destroy')

    def roundtrip(self, display: int) -> int:
        """The compositor's queued messages, delivered: one of them a new size."""
        assert display == 0x1000
        self.calls.append('roundtrip')
        self.callback((956, 1053))
        return 1


@pytest.fixture
def library(monkeypatch: pytest.MonkeyPatch) -> Library:
    made = Library()
    monkeypatch.setattr(glfwdestroy, 'roundtrip', made.roundtrip)
    return made


def test_a_wayland_window_is_hidden_and_its_messages_delivered_before_it_is_destroyed(library: Library) -> None:
    glfwdestroy.destroy_window(library, 'window')
    assert library.calls == ['hide', 'roundtrip', 'destroy']


def test_the_program_does_not_hear_what_arrives_for_a_window_it_let_go(library: Library) -> None:
    glfwdestroy.destroy_window(library, 'window')
    assert library.heard == []


def test_another_platform_only_destroys_the_window(library: Library) -> None:
    library.platform = 1
    glfwdestroy.destroy_window(library, 'window')
    assert library.calls == ['destroy']


def test_a_glfw_that_names_no_platform_only_destroys_the_window() -> None:
    class Old:
        destroyed: list[Any] = []

        def destroy_window(self, window: Any) -> None:
            self.destroyed.append(window)

    old = Old()
    glfwdestroy.destroy_window(old, 'window')
    assert old.destroyed == ['window']


def test_the_window_system_and_its_shared_contexts_let_their_windows_go_this_way(
        monkeypatch: pytest.MonkeyPatch) -> None:
    gone: list[Any] = []
    monkeypatch.setattr('OpenGLContext.windowsystem.glfw.destroy_window', lambda glfw, window: gone.append(window))
    shared = GLFWSharedContext.__new__(GLFWSharedContext)
    shared.window = 'shared'
    system = GLFWWindowSystem.__new__(GLFWWindowSystem)
    system.window, system._cursors, system._sharedContexts = 'main', None, [shared]
    system.abandon()
    assert gone == ['shared', 'main']
    assert system.window is None
