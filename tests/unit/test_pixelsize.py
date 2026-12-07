"""A window asked for in pixels is made the size that has that many pixels in its framebuffer"""
import pytest

from OpenGLContext.windowsystem import pixelsize


class ScaledGLFW:
    """A glfw module whose windows have a framebuffer ``scale`` times their size, once the window has been told to settle."""

    def __init__(self, scale, monitor_scale=None):
        self.scale = scale
        self.monitor_scale = scale if monitor_scale is None else monitor_scale
        self.size = (1, 1)
        self.resizes = []
        self.polled = 0

    def get_primary_monitor(self):
        return 'monitor'

    def get_monitor_content_scale(self, monitor):
        return (self.monitor_scale, self.monitor_scale)

    def get_window_size(self, window):
        return self.size

    def get_framebuffer_size(self, window):
        return (round(self.size[0] * self.scale), round(self.size[1] * self.scale))

    def set_window_size(self, window, width, height):
        self.resizes.append((width, height))
        self.size = (width, height)

    def poll_events(self):
        self.polled += 1


def test_the_toolkit_size_of_pixels_on_a_display_scaled_by_two_is_half_of_them():
    assert pixelsize.toolkit_size((3840, 2160), (2.0, 2.0)) == (1920, 1080)


def test_the_toolkit_size_of_pixels_on_a_display_that_is_not_scaled_is_the_pixels():
    assert pixelsize.toolkit_size((1280, 720), (1.0, 1.0)) == (1280, 720)


def test_the_toolkit_size_is_never_below_one_and_a_scale_that_is_not_a_number_is_none():
    assert pixelsize.toolkit_size((1, 1), (4.0, 4.0)) == (1, 1)
    assert pixelsize.toolkit_size((640, 480), (0.0, 0.0)) == (640, 480)
    assert pixelsize.toolkit_size((640, 480), (float('nan'), 1.0)) == (640, 480)


def test_a_window_whose_framebuffer_has_the_pixels_asked_for_needs_no_correction():
    assert pixelsize.correction((3840, 2160), (1920, 1080), (3840, 2160)) is None


def test_a_window_on_a_scale_of_two_whose_size_was_taken_as_pixels_is_corrected_to_half():
    assert pixelsize.correction((3840, 2160), (3840, 2160), (7680, 4320)) == (1920, 1080)


def test_a_window_on_a_display_that_is_not_scaled_is_corrected_to_the_pixels():
    assert pixelsize.correction((3840, 2160), (1920, 1080), (1920, 1080)) == (3840, 2160)


@pytest.mark.parametrize('window,framebuffer', [((0, 0), (0, 0)), ((1920, 1080), (0, 0)), ((0, 5), (9, 9))])
def test_a_window_that_has_no_size_yet_is_not_corrected(window, framebuffer):
    assert pixelsize.correction((3840, 2160), window, framebuffer) is None


def test_a_window_is_fitted_to_the_pixels_asked_for_through_the_scale_it_reports():
    glfw = ScaledGLFW(2.0)
    glfw.size = (3840, 2160)
    reached = pixelsize.fit(glfw, 'window', (3840, 2160))
    assert glfw.resizes == [(1920, 1080)]
    assert reached == (3840, 2160)
    assert glfw.polled >= 1


def test_a_window_that_already_has_the_pixels_asked_for_is_left_alone():
    glfw = ScaledGLFW(2.0)
    glfw.size = (1920, 1080)
    assert pixelsize.fit(glfw, 'window', (3840, 2160)) == (3840, 2160)
    assert glfw.resizes == []


def test_the_scale_of_the_primary_monitor_is_read_and_a_display_with_no_monitor_is_not_scaled():
    assert pixelsize.monitor_scale(ScaledGLFW(1.5)) == (1.5, 1.5)

    class NoMonitor(ScaledGLFW):
        def get_primary_monitor(self):
            return None

    assert pixelsize.monitor_scale(NoMonitor(2.0)) == (1.0, 1.0)


def test_a_fractional_scale_is_fitted_to_the_nearest_whole_toolkit_size():
    glfw = ScaledGLFW(1.45)
    glfw.size = (3840, 2160)
    reached = pixelsize.fit(glfw, 'window', (3840, 2160))
    assert glfw.resizes == [(2648, 1490)]
    assert abs(reached[0] - 3840) <= 2 and abs(reached[1] - 2160) <= 2
