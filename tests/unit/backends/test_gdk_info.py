"""The native handles read from GDK for a wx window's Vulkan surface, with the GDK and GObject libraries replaced."""
import pytest

from OpenGLContext.windowsystem import gdkinfo


class Library:
    """A loaded library whose functions answer what they are given here."""

    def __init__(self, **answers):
        for name, answer in answers.items():
            setattr(self, name, self._function(answer))

    @staticmethod
    def _function(answer):
        def called(*_arguments):
            return answer
        return called


def gdk(display=7):
    return Library(gdk_display_get_default=display, gdk_x11_display_get_xdisplay=0x11, gdk_wayland_display_get_wl_display=0x22)


def gobject(name):
    return Library(g_type_name_from_instance=name)


@pytest.mark.parametrize('name, found', [(b'GdkX11Display', ('x11', 0x11)), (b'GdkWaylandDisplay', ('wayland', 0x22))])
def test_the_display_is_the_connection_of_its_platform(name, found):
    assert gdkinfo.display_info(gdk(), gobject(name)) == found


@pytest.mark.parametrize('display, name, said', [(None, b'', 'no default display'), (7, b'GdkBroadwayDisplay', 'GdkBroadwayDisplay')])
def test_a_display_that_makes_no_surface_is_refused(display, name, said):
    with pytest.raises(RuntimeError, match=said):
        gdkinfo.display_info(gdk(display), gobject(name))


@pytest.mark.parametrize('platform, handles', [
    ('linux', {'platform': 'x11', 'window': 5, 'display': 0x11}), ('win32', {'platform': 'windows', 'window': 5})])
def test_a_window_has_the_handles_of_its_platform(monkeypatch, platform, handles):
    monkeypatch.setattr(gdkinfo.sys, 'platform', platform)
    assert gdkinfo.window_info(5, gdk(), gobject(b'GdkX11Display')) == handles


@pytest.mark.parametrize('platform, handle, said', [('linux', 0, 'no native window yet'), ('darwin', 5, 'macOS')])
def test_a_window_with_none_is_refused(monkeypatch, platform, handle, said):
    monkeypatch.setattr(gdkinfo.sys, 'platform', platform)
    with pytest.raises(RuntimeError, match=said):
        gdkinfo.window_info(handle, gdk(), gobject(b'GdkX11Display'))
