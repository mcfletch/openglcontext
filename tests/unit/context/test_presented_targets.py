"""``PresentedTargets.swap``: a frame is presented only to a surface of its own size."""
from types import SimpleNamespace

from OpenGLContext.windowsystem.presented import PresentedTargets


class Presenter:
    def __init__(self, size):
        self.size = size
        self.presented = []

    def present(self, color):
        self.presented.append(color)
        return True


def make_system(frame_size, surface_size):
    """A window system with a colour target and a presenter, and a context that records what it is told of a resize."""
    system = object.__new__(PresentedTargets)
    system.color = SimpleNamespace(width=frame_size[0], height=frame_size[1])
    system.presenter = Presenter(surface_size)
    system.resized = []
    system.context = SimpleNamespace(OnResize=lambda width, height: system.resized.append((width, height)))
    return system


def test_a_frame_the_size_of_the_surface_is_presented():
    system = make_system((160, 120), (160, 120))
    system.swap()
    assert system.presenter.presented == [system.color]
    assert system.resized == []


def test_a_surface_the_platform_resized_ahead_of_the_toolkit_is_followed():
    # The platform resizes a window's swapchain when the window is resized; the toolkit's size event comes later.
    system = make_system((160, 120), (220, 150))
    system.swap()
    assert system.presenter.presented == []
    assert system.resized == [(220, 150)]


def test_a_surface_with_no_size_is_left_to_the_presenter():
    system = make_system((160, 120), (0, 0))
    system.swap()
    assert system.presenter.presented == [system.color]
    assert system.resized == []
