"""The overlay UI on WebGPU: what its batches draw into a frame, with the clip, the blends and the text of the GL renderer."""
from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.render.device import TextureFormat, TextureUsage
from OpenGLContext.testing.glcontext import webgpu_unavailable
from OpenGLContext.ui.geometry import Rect

SIZE = (64, 48)


@pytest.fixture
def device():
    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    from OpenGLContext.backends.webgpu.device import WebGPUDevice

    made = WebGPUDevice.create()
    yield made
    made.close()


@pytest.fixture
def target(device):
    return device.create_texture(*SIZE, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC | TextureUsage.SAMPLED)


@pytest.fixture
def drawn(device, target):
    """Draw with a renderer over a target cleared to ``background``; the picture comes back top row first."""
    from OpenGLContext.passes.device.overlayrenderer import DeviceOverlayRenderer

    def draw(paint, background=(0.0, 0.0, 0.0, 1.0)):
        renderer = DeviceOverlayRenderer(16, device)
        frame = device.begin_frame()
        with frame.render_pass(target, None, clear=background):
            pass
        renderer.attach(SimpleNamespace(overlay_frame=frame, overlay_target=target))
        assert renderer.begin(SIZE)
        paint(renderer)
        renderer.end()
        device.submit(frame)
        return device.read_texture(target, 0, 0).astype(int)

    return draw


class TestTheBatches:
    def test_a_rectangle_fills_its_pixels_counted_from_the_lower_left(self, drawn):
        picture = drawn(lambda renderer: renderer.rect(Rect(8, 4, 10, 6), (1.0, 0.0, 0.0, 1.0)))
        lit = np.argwhere(picture[..., 0] == 255)
        assert (lit.min(axis=0).tolist(), lit.max(axis=0).tolist()) == ([SIZE[1] - 10, 8], [SIZE[1] - 5, 17])

    def test_a_translucent_rectangle_blends_over_what_is_there(self, drawn):
        picture = drawn(lambda renderer: renderer.rect(Rect(0, 0, 64, 48), (1.0, 1.0, 1.0, 0.5)), background=(0.0, 0.0, 1.0, 1.0))
        assert picture[10, 10].tolist()[:3] == pytest.approx([128, 128, 255], abs=1)

    def test_a_glow_adds_to_what_is_there(self, drawn):
        picture = drawn(lambda renderer: renderer.glow(Rect(0, 0, 64, 48), (1.0, 0.0, 0.0, 0.5)), background=(0.0, 0.5, 0.0, 1.0))
        assert picture[10, 10].tolist()[:3] == pytest.approx([128, 128, 0], abs=1)

    def test_a_scissor_clips_what_is_drawn_inside_it(self, drawn):
        def paint(renderer):
            previous = renderer.pushScissor(Rect(10, 10, 8, 8))
            renderer.rect(Rect(0, 0, 64, 48), (0.0, 1.0, 0.0, 1.0))
            renderer.popScissor(previous)

        lit = np.argwhere(drawn(paint)[..., 1] == 255)
        assert len(lit) == 64
        assert (lit.min(axis=0).tolist(), lit.max(axis=0).tolist()) == ([SIZE[1] - 18, 10], [SIZE[1] - 11, 17])

    def test_nested_scissors_intersect(self, drawn):
        def paint(renderer):
            outer = renderer.pushScissor(Rect(0, 0, 20, 20))
            inner = renderer.pushScissor(Rect(10, 10, 20, 20))
            renderer.rect(Rect(0, 0, 64, 48), (0.0, 0.0, 1.0, 1.0))
            renderer.popScissor(inner)
            renderer.popScissor(outer)

        assert int((drawn(paint)[..., 2] == 255).sum()) == 100

    def test_the_clip_is_taken_off_after_the_scope(self, drawn):
        def paint(renderer):
            previous = renderer.pushScissor(Rect(0, 0, 4, 4))
            renderer.popScissor(previous)
            renderer.rect(Rect(0, 0, 64, 48), (1.0, 1.0, 0.0, 1.0))

        assert int((drawn(paint)[..., 0] == 255).sum()) == 64 * 48

    def test_a_clip_outside_the_target_draws_nothing(self, drawn):
        def paint(renderer):
            previous = renderer.pushScissor(Rect(100, 100, 10, 10))
            renderer.rect(Rect(0, 0, 64, 48), (1.0, 1.0, 1.0, 1.0))
            renderer.popScissor(previous)

        assert not drawn(paint)[..., :3].any()

    def test_a_quad_with_no_alpha_draws_nothing(self, drawn):
        assert not drawn(lambda renderer: renderer.rect(Rect(0, 0, 64, 48), (1.0, 1.0, 1.0, 0.0)))[..., :3].any()

    def test_a_segment_is_a_turned_quad(self, drawn):
        picture = drawn(lambda renderer: renderer.segment((4, 4), (40, 40), 4, (1.0, 1.0, 1.0, 1.0)))
        lit = picture[..., 0] > 200
        assert 100 < int(lit.sum()) < 250

    def test_a_disc_is_round(self, drawn):
        picture = drawn(lambda renderer: renderer.disc(Rect(8, 8, 32, 32), (1.0, 1.0, 1.0, 1.0)))
        row = picture[SIZE[1] - 24, :, 0]
        corner = picture[SIZE[1] - 9, 9, 0]
        assert row[24] > 250 and corner < 60

    def test_text_is_drawn_from_the_atlas(self, drawn):
        picture = drawn(lambda renderer: renderer.text('WW', 4, 4, (1.0, 1.0, 1.0, 1.0)))
        lit = picture[..., 0] > 100
        assert lit.any() and not lit[:SIZE[1] - 4 - 40].any()


class TestARendererWithNothingToDrawInto:
    def test_it_does_not_begin(self, device):
        from OpenGLContext.passes.device.overlayrenderer import DeviceOverlayRenderer

        assert not DeviceOverlayRenderer(16, device).begin(SIZE)

    def test_a_zero_viewport_does_not_begin(self, device, target):
        from OpenGLContext.passes.device.overlayrenderer import DeviceOverlayRenderer

        renderer = DeviceOverlayRenderer(16, device)
        renderer.attach(SimpleNamespace(overlay_frame=device.begin_frame(), overlay_target=target))
        assert not renderer.begin((0, 0))


class TestAContextOnWebGPU:
    def test_it_makes_the_webgpu_renderer_and_measures_the_font(self):
        from OpenGLContext.context import Context
        from OpenGLContext.passes.device.overlayrenderer import DeviceOverlayRenderer
        from OpenGLContext.ui.draw import OverlayRenderer

        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        context = Context(api='webgpu', windowsystem='webgpu', size=(64, 48))
        try:
            metrics = context.overlayMetrics()
            assert metrics is not None and metrics.char_width > 0
            assert isinstance(OverlayRenderer.forContext(context, context.overlayFontSize()), DeviceOverlayRenderer)
        finally:
            context.releaseWindow()

    def test_after_a_device_loss_the_renderer_is_made_again_on_the_new_device(self):
        from OpenGLContext.context import Context
        from OpenGLContext.ui.draw import OverlayRenderer
        from tests.helpers.webgpu_device_loss import lose

        reason = webgpu_unavailable()
        if reason:
            pytest.skip(reason)
        context = Context(api='webgpu', windowsystem='webgpu', size=(64, 48))
        try:
            first = OverlayRenderer.forContext(context, context.overlayFontSize())
            assert first is OverlayRenderer.forContext(context, context.overlayFontSize())
            lose(context.windowsystem.device)
            context.windowsystem.liveDevice()
            second = OverlayRenderer.forContext(context, context.overlayFontSize())
            assert second is not first
            assert second.device is context.windowsystem.device
        finally:
            context.releaseWindow()
