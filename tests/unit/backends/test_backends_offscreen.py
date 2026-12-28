"""Every backend can render without putting a window on the screen.

``OPENGLCONTEXT_HIDDEN`` was read by exactly one of them. The rest opened,
mapped and destroyed a window per context regardless -- which, over a suite with
a hundred and forty scripts in it, is a hundred and forty windows flashing over
whatever the person running it is doing, and taking the keyboard focus while
they type.

What each platform *can* do differs, so this checks the arrangement rather than
the pixels: that the flag is read, that it reaches the platform call, and that
turning it off still opens a window.
"""

from unittest import mock

import pytest

from OpenGLContext import renderoptions
from OpenGLContext.contextdefinition import ContextDefinition


def test_the_flag_is_one_the_renderer_knows_about():
    assert 'OPENGLCONTEXT_HIDDEN' in renderoptions.ENVIRONMENT


class TestPygame:
    """SDL takes it as a window flag at creation."""

    def _flags(self, monkeypatch, hidden):
        pygame = pytest.importorskip('pygame')
        monkeypatch.setenv('OPENGLCONTEXT_HIDDEN', '1' if hidden else '0')
        from OpenGLContext.windowsystem import pygame as pygamesystem  # noqa: PLC0415 follows the pygame importorskip
        return pygamesystem.windowFlags(ContextDefinition()), pygame

    def test_it_asks_for_a_hidden_window(self, monkeypatch):
        flags, pygame = self._flags(monkeypatch, True)
        assert flags & pygame.HIDDEN

    def test_it_opens_one_when_nobody_asked_to_hide_it(self, monkeypatch):
        flags, pygame = self._flags(monkeypatch, False)
        assert not (flags & pygame.HIDDEN)

    def test_the_rest_of_the_flags_are_untouched(self, monkeypatch):
        flags, pygame = self._flags(monkeypatch, True)
        assert flags & pygame.RESIZABLE


class TestGLUT:
    """GLUT has no creation hint, so the window is hidden immediately after."""

    @pytest.mark.parametrize('hidden', [True, False])
    def test_it_hides_the_window_it_just_made(self, monkeypatch, hidden):
        pytest.importorskip('OpenGL.GLUT')
        from OpenGLContext.windowsystem import glut as glutsystem  # noqa: PLC0415 follows the GLUT importorskip
        monkeypatch.setenv('OPENGLCONTEXT_HIDDEN', '1' if hidden else '0')
        made = {}
        for name in [name for name in vars(glutsystem) if name.startswith('glut')]:
            monkeypatch.setattr(glutsystem, name, lambda *args, name=name: made.setdefault(name, []).append(args) or 1)
        monkeypatch.setattr(glutsystem, 'ensureGlutInitialised', lambda: False)
        monkeypatch.setattr(glutsystem, 'available', lambda function: True)
        system = glutsystem.GLUTWindowSystem.__new__(glutsystem.GLUTWindowSystem)
        system.context = mock.MagicMock()
        system.applyVSync = lambda definition: None
        system.open(ContextDefinition())
        assert ('glutHideWindow' in made) is hidden


class TestWX:
    """wx shows its frame explicitly, so hiding is not doing that -- except on
    GTK, where a canvas that was never shown has no native window to make a GL
    context current on."""

    @pytest.fixture
    def wxsystem(self):
        pytest.importorskip('wx')
        from OpenGLContext.windowsystem import wx as wxsystem  # noqa: PLC0415 follows the wx importorskip
        return wxsystem

    @pytest.mark.parametrize('platform, hidden, shown', [
        ('__WXMSW__', True, False), ('__WXMSW__', False, True),
        ('__WXGTK__', True, True), ('__WXGTK__', False, True),
    ])
    def test_whether_the_window_is_shown(self, wxsystem, monkeypatch, platform, hidden, shown):
        monkeypatch.setattr(wxsystem.wx, 'Platform', platform)
        monkeypatch.setenv('OPENGLCONTEXT_HIDDEN', '1' if hidden else '0')
        assert wxsystem.showsWindow() is shown


class TestTheSharedReader:
    """One reader, so the backends cannot disagree about what the value means."""

    @pytest.mark.parametrize('value, hidden', [
        ('1', True), ('true', True), ('TRUE', True), ('yes', True),
        ('on', True), ('0', False), ('', False), ('no', False),
    ])
    def test_what_counts_as_hidden(self, monkeypatch, value, hidden):
        monkeypatch.setenv('OPENGLCONTEXT_HIDDEN', value)
        assert renderoptions.hidden_window() is hidden

    def test_unset_means_a_window_on_the_screen(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_HIDDEN', raising=False)
        assert renderoptions.hidden_window() is False
