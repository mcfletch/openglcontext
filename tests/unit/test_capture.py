"""Unit tests for the shared framebuffer-capture helpers (no GL context needed).

``read_back_buffer`` is exercised against a stand-in window target and state cache so the
reshape/flip logic is verified without a live context; ``save_png``/``SettleCapture``
run for real. Which buffer of the window holds the frame is the window target's, and its
tests are in test_render_targets.py and test_transmission_capture.py.
"""
import time as _time

import numpy as np
from OpenGLContext import capture


def test_save_png_round_trip(tmp_path):
    arr = np.zeros((4, 6, 3), dtype=np.uint8)
    arr[1, 2] = (10, 20, 30)
    out = tmp_path / 'sub' / 'frame.png'          # nested dir is created
    assert capture.save_png(str(out), arr) is True
    Image = capture.ensure_pillow()
    back = np.array(Image.open(str(out)).convert('RGB'))
    assert np.array_equal(back, arr)


def test_save_png_none_pixels_returns_false(tmp_path):
    assert capture.save_png(str(tmp_path / 'x.png'), None) is False


class _Window:
    """A window target whose texels are ``fill(x, y)``, in the bottom-up order a target reads in."""

    def __init__(self, fill):
        self.fill = fill
        self.reads = []

    def read_color(self, x, y, width, height, attachment=0, floats=False):
        self.reads.append((x, y, width, height))
        rows = [[tuple(self.fill(px, y + py)) + (255,) for px in range(x, x + width)] for py in range(height)]
        return np.array(rows, dtype=np.uint8)


class _Cache:
    """What the state cache answers capture: a viewport, once its kept bindings are dropped."""

    def __init__(self, width, height):
        self.size = (0, 0, width, height)
        self.forgotten = 0

    def forget_framebuffers(self):
        self.forgotten += 1

    def viewport(self):
        return self.size


def _patch_gl(monkeypatch, width, height, fill):
    """Make capture's window report a `width`x`height` viewport whose bytes are
    `fill(x, y)` in OpenGL's bottom-up order."""
    window = _Window(fill)
    cache = _Cache(width, height)
    monkeypatch.setattr(capture.targets, 'window_target', lambda: window)
    monkeypatch.setattr(capture.render_state, 'cache', lambda: cache)
    return window, cache


def test_read_back_buffer_flips_to_top_down(monkeypatch):
    # bottom row (y=0) is red, next row green -> after flip, row 0 must be the top
    def fill(_x, y):
        return (255, 0, 0) if y == 0 else (0, 255, 0)
    _patch_gl(monkeypatch, 3, 2, fill)
    pixels, w, h = capture.read_back_buffer()
    assert (w, h) == (3, 2)
    assert tuple(pixels[0, 0]) == (0, 255, 0)      # top row = GL's upper row
    assert tuple(pixels[-1, 0]) == (255, 0, 0)     # bottom row = GL's y=0
    assert pixels.shape == (2, 3, 3)


def test_read_back_buffer_excludes_hud(monkeypatch):
    def fill(_x, y):
        return (y, 0, 0)
    window, _cache = _patch_gl(monkeypatch, 2, 5, fill)
    pixels, w, h = capture.read_back_buffer(hud_height=2)
    assert h == 3                                   # bottom 2 rows dropped
    assert window.reads == [(0, 2, 2, 3)]
    # rows captured are GL y in [2..4]; flipped so top is y=4
    assert tuple(pixels[0, 0]) == (4, 0, 0)
    assert tuple(pixels[-1, 0]) == (2, 0, 0)


def test_the_viewport_is_asked_of_the_context(monkeypatch):
    """The window system sets the viewport on its own, so what the cache keeps is dropped first."""
    _window, cache = _patch_gl(monkeypatch, 2, 2, lambda _x, _y: (1, 2, 3))
    capture.read_back_buffer()
    assert cache.forgotten == 1


def test_capture_to_png_skips_blank(monkeypatch, tmp_path):
    _patch_gl(monkeypatch, 2, 2, lambda _x, _y: (0, 0, 0))
    out = tmp_path / 'blank.png'
    assert capture.capture_to_png(str(out)) is False
    assert not out.exists()


def test_capture_to_png_writes_content(monkeypatch, tmp_path):
    _patch_gl(monkeypatch, 2, 2, lambda _x, _y: (5, 5, 5))
    out = tmp_path / 'content.png'
    assert capture.capture_to_png(str(out)) is True
    assert out.exists()


class TestSettleCapture:
    def test_waits_for_min_frames(self, monkeypatch, tmp_path):
        saved = []
        monkeypatch.setattr(capture, 'read_back_buffer',
                            lambda _hud=0: (np.ones((1, 1, 3), np.uint8), 1, 1))
        monkeypatch.setattr(capture, 'save_png', lambda p, _px: saved.append(p) or True)
        s = capture.SettleCapture(str(tmp_path / 'o.png'), delay=0.0, min_frames=3)
        assert s.tick() is False and s.tick() is False   # frames 1, 2
        assert s.tick() is True                          # frame 3 fires
        assert s.done is True and len(saved) == 1
        assert s.tick() is False                         # no double capture

    def test_waits_for_delay(self, monkeypatch, tmp_path):
        # SettleCapture.tick does `from time import perf_counter` each call, so
        # patching the stdlib clock controls it.
        clock = {'t': 100.0}
        monkeypatch.setattr(_time, 'perf_counter', lambda: clock['t'])
        monkeypatch.setattr(capture, 'read_back_buffer',
                            lambda _hud=0: (np.ones((1, 1, 3), np.uint8), 1, 1))
        monkeypatch.setattr(capture, 'save_png', lambda _p, _px: True)
        s = capture.SettleCapture(str(tmp_path / 'o.png'), delay=0.5, min_frames=1)
        assert s.tick() is False       # min_frames met but delay not elapsed
        clock['t'] = 100.6
        assert s.tick() is True        # delay elapsed


class TestSettleCaptureWaitsForTheResolve:
    """A context drawing with temporalAA is captured once its history has converged."""

    class Context:
        def __init__(self, counts):
            self.counts = list(counts)

        def framesToConverge(self):
            return self.counts.pop(0) if len(self.counts) > 1 else self.counts[0]

    def capturing(self, monkeypatch, tmp_path, context, **named):
        saved = []
        monkeypatch.setattr(capture, 'read_back_buffer', lambda _hud=0, _context=None: (np.ones((1, 1, 3), np.uint8), 1, 1))
        monkeypatch.setattr(capture, 'save_png', lambda p, _px: saved.append(p) or True)
        return capture.SettleCapture(str(tmp_path / 'o.png'), context=context, **named), saved

    def test_it_takes_the_frame_when_no_more_frames_are_wanted(self, monkeypatch, tmp_path):
        shot, saved = self.capturing(monkeypatch, tmp_path, self.Context([3, 2, 1, 0]))
        assert [shot.tick() for _ in range(3)] == [False, False, False]
        assert shot.tick() is True
        assert len(saved) == 1

    def test_the_frames_it_waits_for_count_after_the_floor_and_the_delay_are_met(self, monkeypatch, tmp_path):
        shot, saved = self.capturing(monkeypatch, tmp_path, self.Context([0]), min_frames=4)
        assert [shot.tick() for _ in range(3)] == [False, False, False]
        assert shot.tick() is True

    def test_it_waits_for_the_shapes_the_pass_is_still_preparing(self, monkeypatch, tmp_path):
        class Preparing(self.Context):
            def __init__(self, shapes):
                super().__init__([0])
                self.shapes = list(shapes)

            def shapesPreparing(self):
                return self.shapes.pop(0) if len(self.shapes) > 1 else self.shapes[0]

        shot, saved = self.capturing(monkeypatch, tmp_path, Preparing([200, 40, 0]))
        assert [shot.tick() for _ in range(2)] == [False, False]
        assert shot.tick() is True
        assert len(saved) == 1

    def test_the_context_is_marked_as_waiting_on_a_settled_capture_until_it_is_taken(self, monkeypatch, tmp_path):
        context = self.Context([2, 1, 0])
        shot, _saved = self.capturing(monkeypatch, tmp_path, context)
        assert context.settlingCapture is True
        marks = []
        while not shot.tick():
            marks.append(context.settlingCapture)
        assert marks == [True, True]
        assert context.settlingCapture is False

    def test_a_context_that_has_no_count_is_not_waited_on(self, monkeypatch, tmp_path):
        shot, saved = self.capturing(monkeypatch, tmp_path, object())
        assert shot.tick() is True

    def test_a_capture_with_no_context_is_not_waited_on(self, monkeypatch, tmp_path):
        saved = []
        monkeypatch.setattr(capture, 'read_back_buffer', lambda _hud=0: (np.ones((1, 1, 3), np.uint8), 1, 1))
        monkeypatch.setattr(capture, 'save_png', lambda p, _px: saved.append(p) or True)
        assert capture.SettleCapture(str(tmp_path / 'o.png')).tick() is True
