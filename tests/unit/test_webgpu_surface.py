"""The window's surface through wgpu, run against real wgpu objects with no window.

:class:`~OpenGLContext.renderapi.webgpu.surface.WgpuSurface` makes a window's swap chain from wgpu's canvas context (``configure``, ``get_current_texture``,
``present``, ``set_physical_size``) and :class:`~OpenGLContext.windowsystem.webgpupresent.Presenter` copies a frame into it.  The context of a native window needs a
display, so these tests give the surface the context of ``rendercanvas``'s offscreen canvas (:class:`OffscreenContext`), which has the same calls over a texture of
the device and a download of what was presented.  What a display adds is the native surface itself (``wgpu.gpu.get_canvas_context`` with a window's handles) and the
platform's own presentation, which these tests do not reach.
"""
import functools
import importlib
import os
from unittest import mock

import numpy as np
import pytest

from OpenGLContext.renderapi import rhi
from OpenGLContext.render.device import TextureFormat, TextureUsage
from OpenGLContext.testing.glcontext import webgpu_unavailable
from OpenGLContext.windowsystem import webgpupresent as present


@functools.cache
def rendercanvas_offscreen():
    """``rendercanvas.offscreen``, imported with the process's environment kept as it was.

    Importing ``rendercanvas`` sets ``PYGLFW_LIBRARY_VARIANT`` and ``GDK_BACKEND`` for its own windows, which would make a GLFW imported
    afterwards in the same process (the GL tests') use the X11 backend whatever the session is.
    """
    pytest.importorskip('rendercanvas')
    with mock.patch.dict(os.environ):
        return importlib.import_module('rendercanvas.offscreen')


class OffscreenContext:
    """The calls of wgpu's canvas context that the surface makes, over an offscreen ``rendercanvas`` canvas.

    ``present`` draws the canvas, which downloads the texture the surface acquired and keeps the picture in :attr:`last`; the size is the canvas's.
    """

    def __init__(self, size=(32, 24), formats=('rgba8unorm', 'rgba8unorm-srgb'), modes=('fifo',)):
        self.canvas = rendercanvas_offscreen().RenderCanvas(size=size, pixel_ratio=1.0)
        self.canvas.request_draw(lambda: None)
        self.context = self.canvas.get_wgpu_context()
        self._present_info = {'vsync': True}
        self._formats, self._modes = tuple(formats), tuple(modes)
        self.last = None
        self.configurations = []
        self.sizes = []
        self.unconfigured = 0
        self.fail_next = None

    def _get_capabilities(self, adapter):
        return {'formats': list(self._formats), 'present_modes': list(self._modes)}

    def set_physical_size(self, width, height):
        self.sizes.append((width, height))
        self.canvas.set_physical_size(width, height)

    def configure(self, *, device, format):
        self.configurations.append((format, dict(self._present_info)))
        self.context.configure(device=device, format=format)

    def get_current_texture(self):
        if self.fail_next is not None:
            error, self.fail_next = self.fail_next, None
            raise error
        return self.context.get_current_texture()

    def present(self):
        self.last = self.canvas.draw()

    def unconfigure(self):
        self.unconfigured += 1
        self.context.unconfigure()


@pytest.fixture(scope='module')
def device():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


def frame_of(device, size, texels=None, colour=(0.2, 0.4, 0.6, 1.0)):
    """A colour target of ``size``: ``texels`` (``(h, w, 4)`` uint8, top row first) where given, else cleared to ``colour``."""
    usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
    target = device.create_texture(size[0], size[1], TextureFormat.RGBA8_UNORM, usage)
    if texels is not None:
        target.write(texels)
        return target
    frame = device.begin_frame()
    with frame.render_pass(target, None, clear=colour):
        pass
    device.submit(frame)
    return target


def gradient(size):
    width, height = size
    texels = np.zeros((height, width, 4), np.uint8)
    texels[..., 0] = np.linspace(0, 255, width)[None, :]
    texels[..., 1] = np.linspace(0, 255, height)[:, None]
    texels[..., 2] = 77
    texels[..., 3] = 255
    return texels


def surface_over(device, **named):
    from OpenGLContext.renderapi.webgpu.surface import WgpuSurface

    context = OffscreenContext(**named)
    return WgpuSurface(device, {'platform': 'x11', 'window': 1, 'display': 2}, context=context), context


class TestTheSurface:
    def test_it_offers_the_formats_and_present_modes_of_the_context(self, device):
        surface, _context = surface_over(device, modes=('fifo', 'immediate'))
        found = surface.capabilities()
        assert TextureFormat.RGBA8_UNORM in found.formats and found.present_modes == ('fifo', 'immediate')

    def test_a_format_the_interface_has_no_name_for_is_not_offered(self, device):
        surface, _context = surface_over(device, formats=('rgb10a2unorm', 'bgra8unorm'))
        assert surface.capabilities().formats == (TextureFormat.BGRA8_UNORM,)

    def test_a_context_that_will_not_say_gives_the_guaranteed_formats_and_fifo(self, device):
        surface, context = surface_over(device)

        def refuse(adapter):
            raise RuntimeError('no capabilities')

        context._get_capabilities = refuse
        found = surface.capabilities()
        assert found.formats == (TextureFormat.BGRA8_UNORM, TextureFormat.BGRA8_SRGB) and found.present_modes == ('fifo',)

    def test_it_is_configured_at_a_size_in_a_format(self, device):
        surface, context = surface_over(device)
        surface.configure(TextureFormat.RGBA8_UNORM, (40, 30), 'fifo')
        assert context.sizes == [(40, 30)] and context.configurations[0][0] == 'rgba8unorm'
        assert context.canvas.get_physical_size() == (40, 30)

    def test_the_present_mode_is_the_vsync_flag_the_context_reads_when_it_configures(self, device):
        surface, context = surface_over(device)
        surface.configure(TextureFormat.RGBA8_UNORM, (16, 16), 'immediate')
        surface.configure(TextureFormat.RGBA8_UNORM, (16, 16), 'mailbox')
        surface.configure(TextureFormat.RGBA8_UNORM, (16, 16), 'fifo')
        assert [found[1]['vsync'] for found in context.configurations] == [False, True, True]

    def test_the_flag_makes_wgpu_pick_the_mode_that_was_asked_for(self, device):
        surface, context = surface_over(device, modes=('fifo', 'mailbox'))
        surface.configure(TextureFormat.RGBA8_UNORM, (16, 16), 'mailbox')
        surface.configure(TextureFormat.RGBA8_UNORM, (16, 16), 'fifo')
        assert [found[1]['vsync'] for found in context.configurations] == [False, True]

    def test_immediate_is_picked_by_the_flag_that_does_not_wait(self, device):
        surface, context = surface_over(device, modes=('fifo', 'mailbox', 'immediate'))
        surface.configure(TextureFormat.RGBA8_UNORM, (16, 16), 'immediate')
        assert [found[1]['vsync'] for found in context.configurations] == [False]

    def test_the_texture_it_hands_out_is_the_size_and_format_configured(self, device):
        surface, _context = surface_over(device)
        surface.configure(TextureFormat.RGBA8_UNORM, (40, 30), 'fifo')
        texture = surface.acquire()
        assert (texture.width, texture.height, texture.format) == (40, 30, TextureFormat.RGBA8_UNORM)

    def test_what_is_drawn_into_the_texture_is_what_is_presented(self, device):
        surface, context = surface_over(device)
        surface.configure(TextureFormat.RGBA8_UNORM, (8, 6), 'fifo')
        target = surface.acquire()
        frame = device.begin_frame()
        with frame.render_pass(target, None, clear=(1.0, 0.0, 0.0, 1.0)):
            pass
        device.submit(frame)
        surface.present()
        assert context.last.shape == (6, 8, 4) and (context.last == [255, 0, 0, 255]).all()

    def test_a_context_without_the_names_wgpu_gives_the_surface_is_refused_naming_them(self, device):
        from OpenGLContext.renderapi.webgpu.surface import WgpuSurface

        class Bare:
            pass

        with pytest.raises(rhi.DeviceUnavailable, match='_get_capabilities.*_present_info'):
            WgpuSurface(device, {}, context=Bare())

    def test_a_context_that_cannot_give_a_texture_is_a_lost_surface(self, device):
        surface, context = surface_over(device)
        surface.configure(TextureFormat.RGBA8_UNORM, (8, 8), 'fifo')
        context.fail_next = RuntimeError('outdated')
        with pytest.raises(rhi.SurfaceLost, match='outdated') as caught:
            surface.acquire()
        assert type(caught.value.__cause__) is RuntimeError

    def test_a_window_that_shows_nothing_is_an_occluded_surface_and_not_a_lost_one(self, device):
        import wgpu

        surface, context = surface_over(device)
        surface.configure(TextureFormat.RGBA8_UNORM, (8, 8), 'fifo')
        context.fail_next = wgpu.DrawCancelled('Occluded')
        with pytest.raises(rhi.SurfaceOccluded):
            surface.acquire()

    def test_closing_unconfigures_the_context_and_survives_one_that_is_gone(self, device):
        surface, context = surface_over(device)
        surface.configure(TextureFormat.RGBA8_UNORM, (8, 8), 'fifo')
        surface.close()
        assert context.unconfigured == 1

        def gone():
            raise RuntimeError('the surface is gone')

        context.unconfigure = gone
        surface.close()


class TestPresentingIntoIt:
    def shown(self, device, size=(32, 24), **named):
        surface, context = surface_over(device, size=size, **named)
        presenter = present.Presenter(device, surface, TextureFormat.RGBA8_UNORM, vsync=True)
        assert presenter.configure(size)
        return presenter, context

    def test_a_frame_arrives_texel_for_texel(self, device):
        presenter, context = self.shown(device)
        texels = gradient((32, 24))
        assert presenter.present(frame_of(device, (32, 24), texels))
        assert (context.last == texels).all() and presenter.presented == 1

    def test_a_frame_is_presented_each_time_it_is_asked(self, device):
        presenter, context = self.shown(device)
        for colour in ((1, 0, 0, 1), (0, 1, 0, 1), (0, 0, 1, 1)):
            assert presenter.present(frame_of(device, (32, 24), colour=colour))
            assert context.last[3, 3].tolist() == [round(each * 255) for each in colour]
        assert presenter.presented == 3

    def test_a_resized_window_is_configured_again_and_presents_at_its_new_size(self, device):
        presenter, context = self.shown(device)
        assert presenter.resize((48, 36)) and presenter.configured == 2
        texels = gradient((48, 36))
        assert presenter.present(frame_of(device, (48, 36), texels))
        assert context.last.shape == (36, 48, 4) and (context.last == texels).all()
        assert context.sizes[-1] == (48, 36)

    def test_a_window_made_smaller_presents_at_the_smaller_size(self, device):
        presenter, context = self.shown(device, size=(48, 36))
        assert presenter.resize((20, 14))
        texels = gradient((20, 14))
        presenter.present(frame_of(device, (20, 14), texels))
        assert context.last.shape == (14, 20, 4) and (context.last == texels).all()

    def test_a_minimised_window_presents_nothing_and_the_next_size_presents_again(self, device):
        presenter, context = self.shown(device)
        assert not presenter.resize((0, 0))
        assert not presenter.present(frame_of(device, (32, 24)))
        assert context.last is None
        assert presenter.resize((32, 24)) and presenter.present(frame_of(device, (32, 24)))
        assert context.last is not None

    def test_a_lost_surface_is_configured_again_and_the_next_frame_is_presented(self, device):
        presenter, context = self.shown(device)
        context.fail_next = RuntimeError('lost')
        assert not presenter.present(frame_of(device, (32, 24)))
        assert presenter.configured == 2 and context.last is None
        assert presenter.present(frame_of(device, (32, 24))) and context.last is not None

    def test_an_occluded_window_skips_the_frame_and_keeps_the_surface_configured(self, device):
        import wgpu

        presenter, context = self.shown(device)
        context.fail_next = wgpu.DrawCancelled('Occluded')
        assert not presenter.present(frame_of(device, (32, 24)))
        assert presenter.configured == 1 and context.last is None
        assert presenter.present(frame_of(device, (32, 24))) and presenter.presented == 1

    def test_turning_vsync_off_configures_again_in_the_free_mode(self, device):
        presenter, context = self.shown(device, modes=('fifo', 'immediate'))
        assert presenter.set_vsync(False) and presenter.mode == 'immediate'
        assert presenter.configured == 2 and context.configurations[-1][1]['vsync'] is False
        assert presenter.present(frame_of(device, (32, 24)))

    def test_a_surface_of_only_srgb_formats_is_given_linear_light_and_shows_the_frame(self, device):
        presenter, context = self.shown(device, formats=('rgba8unorm-srgb',))
        assert presenter.decodes and presenter.format == TextureFormat.RGBA8_SRGB
        texels = gradient((32, 24))
        presenter.present(frame_of(device, (32, 24), texels))
        assert np.abs(context.last.astype(int) - texels.astype(int)).max() <= 1

    def test_closing_lets_the_context_go(self, device):
        presenter, context = self.shown(device)
        presenter.close()
        assert context.unconfigured == 1


class TestTheFlagForAMode:
    """The rule wgpu-py applies, as :func:`~OpenGLContext.renderapi.webgpu.surface.vsync_for` mirrors it."""

    @staticmethod
    def picked(vsync, supported):
        preferred = ('fifo', 'mailbox') if vsync else ('immediate', 'mailbox', 'fifo')
        return next((mode for mode in preferred if mode in supported), supported[0])

    @pytest.mark.parametrize('supported', [
        ('fifo',), ('fifo', 'mailbox'), ('fifo', 'immediate'), ('fifo', 'mailbox', 'immediate'), ('mailbox', 'immediate'), ('mailbox',)])
    def test_every_supported_mode_wgpu_can_pick_is_picked_by_its_flag(self, supported):
        from OpenGLContext.renderapi.webgpu.surface import vsync_for

        reachable = {self.picked(True, supported), self.picked(False, supported)}
        for mode in reachable:
            assert self.picked(vsync_for(mode, supported), supported) == mode

    def test_a_mode_that_is_not_supported_is_the_flag_for_its_behaviour(self):
        from OpenGLContext.renderapi.webgpu.surface import vsync_for

        assert vsync_for('immediate', ('fifo',)) is False
        assert vsync_for('mailbox', ('fifo',)) is True
        assert vsync_for('fifo', ()) is True

