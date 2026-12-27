"""A WebGPU context in a window: the frames copied into a surface, with no window made.

The decisions (which format and present mode, when to configure again) and the copy are the
:class:`~OpenGLContext.windowsystem.webgpupresent.Presenter`'s, tested here against a surface made of an
offscreen texture.  The window system's own parts (its GLFW hints, its sizes, its callbacks and its swap) are tested against a
stand-in for the GLFW module.  Nothing here opens a window: the path through GLFW and wgpu's surface of a real window has not been
run on a display.
"""

import numpy as np
import pytest

from OpenGLContext.render.device import (
    Surface, SurfaceCapabilities, SurfaceLost, SurfaceOccluded, TextureFormat, TextureUsage,
)
from OpenGLContext.testing.glcontext import webgpu_unavailable
from OpenGLContext.windowsystem import webgpupresent as present


class TestChoosingAFormat:
    def test_the_format_the_frame_is_drawn_in_comes_first(self):
        assert present.choose_format([TextureFormat.BGRA8_UNORM, TextureFormat.RGBA8_UNORM, TextureFormat.BGRA8_SRGB], TextureFormat.RGBA8_UNORM) == TextureFormat.RGBA8_UNORM

    def test_bgra_is_next(self):
        assert present.choose_format([TextureFormat.BGRA8_SRGB, TextureFormat.BGRA8_UNORM], TextureFormat.RGBA8_UNORM) == TextureFormat.BGRA8_UNORM

    def test_a_format_that_is_not_srgb_comes_before_one_that_is(self):
        assert present.choose_format([TextureFormat.RGBA8_SRGB, TextureFormat.RGBA16_FLOAT], TextureFormat.RGBA8_UNORM) == TextureFormat.RGBA16_FLOAT

    def test_a_surface_with_only_srgb_formats_gets_the_first(self):
        assert present.choose_format([TextureFormat.BGRA8_SRGB, TextureFormat.RGBA8_SRGB]) == TextureFormat.BGRA8_SRGB

    def test_a_surface_with_no_format_is_an_error(self):
        with pytest.raises(ValueError, match='no format'):
            present.choose_format([])


class TestChoosingAPresentMode:
    ALL = ('fifo', 'mailbox', 'immediate')

    def test_waiting_for_the_refresh_is_fifo(self):
        assert present.choose_present_mode(True, self.ALL) == 'fifo'

    def test_not_waiting_is_immediate(self):
        assert present.choose_present_mode(False, self.ALL) == 'immediate'

    def test_not_waiting_takes_mailbox_where_there_is_no_immediate(self):
        assert present.choose_present_mode(False, ('fifo', 'mailbox')) == 'mailbox'

    def test_a_surface_with_only_fifo_waits_whatever_is_asked(self):
        assert present.choose_present_mode(False, ('fifo',)) == 'fifo'

    def test_a_surface_that_lists_none_is_given_fifo(self):
        assert present.choose_present_mode(True, ()) == 'fifo'


class FakeGLFW:
    """The parts of the GLFW module that read a window's native handles."""

    PLATFORM_WAYLAND = 1
    PLATFORM_X11 = 2

    def __init__(self, platform=2):
        self.platform = platform

    def get_platform(self):
        return self.platform

    def get_x11_window(self, window):
        return 4242

    def get_x11_display(self):
        return 77

    def get_wayland_window(self, window):
        return 5151

    def get_wayland_display(self):
        return 88

    def get_win32_window(self, window):
        return 99

    def get_cocoa_window(self, window):
        return 11


class TestPresentInfo:
    def test_an_x11_window_is_its_window_and_display(self):
        assert present.present_info(FakeGLFW(2), 'w', 'linux') == {'platform': 'x11', 'window': 4242, 'display': 77}

    def test_a_wayland_window_is_its_surface_and_display(self):
        assert present.present_info(FakeGLFW(1), 'w', 'linux') == {'platform': 'wayland', 'window': 5151, 'display': 88}

    def test_a_glfw_that_does_not_say_which_platform_is_x11(self):
        class Old(FakeGLFW):
            get_platform = None
            PLATFORM_WAYLAND = None

        assert present.present_info(Old(), 'w', 'linux')['platform'] == 'x11'

    def test_windows_and_macos_give_the_native_window_alone(self):
        assert present.present_info(FakeGLFW(), 'w', 'win32') == {'platform': 'windows', 'window': 99}
        assert present.present_info(FakeGLFW(), 'w', 'darwin') == {'platform': 'cocoa', 'window': 11}

    def test_another_platform_is_an_error(self):
        with pytest.raises(RuntimeError, match='freebsd'):
            present.present_info(FakeGLFW(), 'w', 'freebsd')


@pytest.fixture(scope='module')
def device(webgpu_device_shared):
    return webgpu_device_shared


class FakeSurface(Surface):
    """A surface that is a texture of the configured size, with a count of what was asked of it."""

    def __init__(self, device, formats=(TextureFormat.RGBA8_UNORM,), modes=('fifo', 'immediate'), grant=None):
        self.device = device
        #: The extent the platform gives a surface whatever size it is configured at, or None for the size asked for.
        self.grant = grant
        self.extent = None
        self._capabilities = SurfaceCapabilities(tuple(formats), tuple(modes))
        self.configurations = []
        self.presented = 0
        self.closed = False
        self.texture = None
        self.lose_next = False
        #: An error every acquire raises while it is set.
        self.failure = None

    def capabilities(self):
        return self._capabilities

    def configure(self, format, size, present_mode):
        self.configurations.append((format, size, present_mode))
        self.extent = tuple(self.grant) if self.grant else tuple(size)
        self.texture = self.device.create_texture(
            self.extent[0], self.extent[1], format, TextureUsage.RENDER | TextureUsage.COPY_SRC)

    def acquire(self):
        if self.failure is not None:
            raise self.failure
        if self.lose_next:
            self.lose_next = False
            raise SurfaceLost('outdated')
        assert self.texture is not None, 'a surface is configured before a frame is acquired'
        return self.texture

    def present(self):
        self.presented += 1

    def close(self):
        self.closed = True


def frame_of(device, size, colour):
    """A colour target of ``size`` cleared to ``colour``."""
    target = device.create_texture(size[0], size[1], TextureFormat.RGBA8_UNORM,
                                   TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC)
    frame = device.begin_frame()
    with frame.render_pass(target, None, clear=colour):
        pass
    device.submit(frame)
    return target


class TestPresenting:
    def presenter(self, device, size=(16, 12), **surface):
        fake = FakeSurface(device, **surface)
        shown = present.Presenter(device, fake, TextureFormat.RGBA8_UNORM, vsync=True)
        shown.configure(size)
        return shown, fake

    def test_the_surface_is_configured_at_the_size_in_the_format_and_mode_chosen(self, device):
        _shown, fake = self.presenter(device)
        assert fake.configurations == [(TextureFormat.RGBA8_UNORM, (16, 12), 'fifo')]

    def test_a_frame_lands_in_the_surfaces_texture_and_is_presented(self, device):
        shown, fake = self.presenter(device)
        assert shown.present(frame_of(device, (16, 12), (0.2, 0.4, 0.6, 1.0)))
        texels = device.read_texture(fake.texture)
        assert texels.shape == (12, 16, 4)
        assert texels[5, 7].tolist() == pytest.approx([51, 102, 153, 255], abs=1)
        assert fake.presented == shown.presented == 1

    def test_a_bgra_surface_is_given_the_colours_in_its_own_order(self, device):
        shown, fake = self.presenter(device, formats=(TextureFormat.BGRA8_UNORM,))
        shown.present(frame_of(device, (16, 12), (0.2, 0.4, 0.6, 1.0)))
        blue, green, red, _alpha = device.read_texture(fake.texture)[5, 7].tolist()
        assert (red, green, blue) == pytest.approx((51, 102, 153), abs=1)

    def test_an_srgb_surface_is_given_linear_light_so_that_what_it_encodes_is_the_frame(self, device):
        shown, fake = self.presenter(device, formats=(TextureFormat.RGBA8_SRGB,))
        assert shown.decodes
        shown.present(frame_of(device, (16, 12), (0.5, 0.5, 0.5, 1.0)))
        assert device.read_texture(fake.texture)[5, 7, 0] == pytest.approx(128, abs=1)

    def test_the_frame_is_copied_texel_for_texel(self, device):
        shown, fake = self.presenter(device, size=(8, 8))
        frame = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.SAMPLED
                                      | TextureUsage.COPY_SRC | TextureUsage.COPY_DST)
        texels = np.zeros((8, 8, 4), np.uint8)
        texels[..., 0] = np.arange(8)[None, :] * 30
        texels[..., 1] = np.arange(8)[:, None] * 30
        texels[..., 3] = 255
        frame.write(texels)
        shown.present(frame)
        assert (device.read_texture(fake.texture) == texels).all()

    def test_a_frame_of_another_size_than_the_surface_is_refused(self, device):
        shown, _fake = self.presenter(device)
        with pytest.raises(ValueError, match='8x8.*16x12'):
            shown.present(frame_of(device, (8, 8), (0, 0, 0, 1)))


class TestASurfaceThatGrantsAnotherExtent:
    """A compositor that fixes a window's extent gives a swapchain of that, whatever size it was configured at."""

    def presenter(self, device, asked=(16, 12), granted=(12, 9)):
        fake = FakeSurface(device, grant=granted)
        shown = present.Presenter(device, fake, TextureFormat.RGBA8_UNORM, vsync=True)
        shown.configure(asked)
        return shown, fake

    def test_the_size_it_presents_at_is_the_extent_it_was_granted(self, device):
        shown, _fake = self.presenter(device)
        assert shown.size == (12, 9)

    def test_a_frame_of_the_granted_extent_is_presented(self, device):
        shown, fake = self.presenter(device)
        assert shown.present(frame_of(device, (12, 9), (0.2, 0.4, 0.6, 1.0)))
        assert fake.presented == 1

    def test_a_frame_of_the_size_asked_for_is_refused_and_not_cropped_onto_the_surface(self, device):
        shown, _fake = self.presenter(device)
        with pytest.raises(ValueError, match='16x12.*12x9'):
            shown.present(frame_of(device, (16, 12), (0, 0, 0, 1)))

    def test_the_same_size_asked_for_again_does_not_configure_again(self, device):
        shown, fake = self.presenter(device)
        assert shown.resize((16, 12))
        assert len(fake.configurations) == 1

    def test_the_difference_is_logged_once_with_both_sizes(self, device, caplog):
        with caplog.at_level('WARNING', logger='OpenGLContext.windowsystem.webgpupresent'):
            shown, _fake = self.presenter(device)
            shown.resize((16, 12))
            shown.configure((16, 12))
        messages = [record.getMessage() for record in caplog.records if record.levelname == 'WARNING']
        assert len(messages) == 1 and '16x12' in messages[0] and '12x9' in messages[0]

    def test_a_surface_that_gives_the_size_asked_for_logs_nothing(self, device, caplog):
        fake = FakeSurface(device)
        shown = present.Presenter(device, fake, TextureFormat.RGBA8_UNORM, vsync=True)
        with caplog.at_level('WARNING', logger='OpenGLContext.windowsystem.webgpupresent'):
            shown.configure((16, 12))
        assert not caplog.records


class TestKeepingTheSurfaceInStep:
    def presenter(self, device, size=(16, 12)):
        fake = FakeSurface(device)
        shown = present.Presenter(device, fake, TextureFormat.RGBA8_UNORM, vsync=True)
        shown.configure(size)
        return shown, fake

    def test_the_same_size_does_not_configure_again(self, device):
        shown, fake = self.presenter(device)
        assert shown.resize((16, 12))
        assert len(fake.configurations) == 1

    def test_a_new_size_configures_again_at_it(self, device):
        shown, fake = self.presenter(device)
        assert shown.resize((20, 10))
        assert fake.configurations[-1] == (TextureFormat.RGBA8_UNORM, (20, 10), 'fifo')
        assert shown.size == (20, 10)

    def test_a_minimised_window_configures_nothing_and_presents_nothing(self, device):
        shown, fake = self.presenter(device)
        assert not shown.resize((0, 0))
        assert len(fake.configurations) == 1
        assert not shown.present(frame_of(device, (16, 12), (1, 0, 0, 1)))
        assert fake.presented == 0
        assert shown.resize((16, 12)) and len(fake.configurations) == 2

    def test_a_lost_surface_is_configured_again_and_the_next_frame_is_presented(self, device):
        shown, fake = self.presenter(device)
        fake.lose_next = True
        assert not shown.present(frame_of(device, (16, 12), (1, 0, 0, 1)))
        assert len(fake.configurations) == 2 and fake.presented == 0
        assert shown.present(frame_of(device, (16, 12), (1, 0, 0, 1)))
        assert fake.presented == 1

    @pytest.mark.parametrize('call', ['acquire', 'present', 'configure'])
    def test_a_device_lost_while_a_frame_is_presented_presents_nothing(self, device, monkeypatch, call):
        shown, fake = self.presenter(device)
        frame = frame_of(device, (16, 12), (1, 0, 0, 1))
        fake.lose_next = call == 'configure'

        def lose(*_args):
            monkeypatch.setattr(type(device), 'lost', 'the driver took it away')
            raise RuntimeError('device lost')

        monkeypatch.setattr(fake, call, lose)
        assert shown.present(frame) is False
        assert shown.presented == 0

    def test_an_error_of_a_device_that_is_there_is_raised(self, device):
        shown, fake = self.presenter(device)
        fake.failure = RuntimeError('no memory')
        with pytest.raises(RuntimeError, match='no memory'):
            shown.present(frame_of(device, (16, 12), (1, 0, 0, 1)))

    def test_turning_vsync_off_changes_the_mode_and_configures_again(self, device):
        shown, fake = self.presenter(device)
        assert shown.set_vsync(False)
        assert shown.mode == 'immediate'
        assert fake.configurations[-1] == (TextureFormat.RGBA8_UNORM, (16, 12), 'immediate')

    def test_a_vsync_that_changes_no_mode_configures_nothing(self, device):
        shown, fake = self.presenter(device)
        assert not shown.set_vsync(True)
        assert len(fake.configurations) == 1

    def test_a_surface_with_no_immediate_mode_stays_on_fifo(self, device):
        fake = FakeSurface(device, modes=('fifo',))
        shown = present.Presenter(device, fake, TextureFormat.RGBA8_UNORM, vsync=True)
        shown.configure((8, 8))
        assert not shown.set_vsync(False)
        assert shown.mode == 'fifo'

    def test_closing_lets_the_surface_go(self, device):
        shown, fake = self.presenter(device)
        shown.close()
        assert fake.closed


class TestASurfaceThatKeepsFailing:
    def shown(self, device):
        fake = FakeSurface(device)
        presenter = present.Presenter(device, fake, TextureFormat.RGBA8_UNORM, vsync=True)
        presenter.configure((16, 12))
        return presenter, fake

    def failing(self, message='the format is not supported'):
        error = SurfaceLost('RuntimeError: ' + message)
        error.__cause__ = RuntimeError(message)
        return error

    def test_the_first_failure_is_logged_at_warning_with_the_error(self, device, caplog):
        import logging

        presenter, fake = self.shown(device)
        fake.failure = self.failing()
        with caplog.at_level(logging.DEBUG, logger=present.log.name):
            assert not presenter.present(frame_of(device, (16, 12), (0, 0, 0, 1)))
        warned = [record for record in caplog.records if record.levelno == logging.WARNING]
        assert len(warned) == 1
        assert 'the format is not supported' in warned[0].getMessage() and 'RuntimeError' in warned[0].getMessage()

    def test_the_rest_of_a_streak_is_logged_below_warning(self, device, caplog):
        import logging

        presenter, fake = self.shown(device)
        fake.failure = self.failing()
        with caplog.at_level(logging.DEBUG, logger=present.log.name):
            for _ in range(present.Presenter.GIVE_UP - 1):
                presenter.present(frame_of(device, (16, 12), (0, 0, 0, 1)))
        assert len([record for record in caplog.records if record.levelno == logging.WARNING]) == 1

    def test_a_surface_that_fails_every_frame_is_given_up_with_the_error(self, device):
        presenter, fake = self.shown(device)
        fake.failure = self.failing()
        for _ in range(present.Presenter.GIVE_UP - 1):
            assert not presenter.present(frame_of(device, (16, 12), (0, 0, 0, 1)))
        with pytest.raises(RuntimeError, match='the format is not supported') as caught:
            presenter.present(frame_of(device, (16, 12), (0, 0, 0, 1)))
        assert str(present.Presenter.GIVE_UP) in str(caught.value)

    def test_a_frame_that_gets_a_texture_ends_the_streak(self, device, caplog):
        import logging

        presenter, fake = self.shown(device)
        for _ in range(3):
            fake.failure = self.failing()
            for _ in range(present.Presenter.GIVE_UP - 1):
                assert not presenter.present(frame_of(device, (16, 12), (0, 0, 0, 1)))
            fake.failure = None
            assert presenter.present(frame_of(device, (16, 12), (0, 0, 0, 1)))
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger=present.log.name):
            fake.failure = self.failing()
            presenter.present(frame_of(device, (16, 12), (0, 0, 0, 1)))
        assert len(caplog.records) == 1

    def test_an_occluded_window_is_not_a_failure_and_says_nothing(self, device, caplog):
        import logging

        presenter, fake = self.shown(device)
        fake.failure = SurfaceOccluded('Occluded')
        with caplog.at_level(logging.DEBUG, logger=present.log.name):
            for _ in range(present.Presenter.GIVE_UP * 3):
                assert not presenter.present(frame_of(device, (16, 12), (0, 0, 0, 1)))
        assert not [record for record in caplog.records if record.levelno >= logging.INFO]

