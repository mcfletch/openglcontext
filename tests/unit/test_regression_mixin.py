"""``AutomatedRegressionContext`` captures the frame it is run to record or test."""
import argparse


from OpenGLContext.testing import framebuffer_comparison as fbc


class _Host:
    """What the mix-in asks of the context beside it"""

    def __init__(self):
        self.done = []

    def presentFrame(self):
        self.done.append('swap')

    def OnQuit(self, event=None):
        self.done.append('quit')

    def redrawAt(self, when):
        self.done.append('redraw')

    def wantsMoreFrames(self):
        return False


class _Context(fbc.AutomatedRegressionContext, _Host):
    test_name = 'wired'


class _Capture:
    def __init__(self, **named):
        self.saved = []

    def capture(self, exclude_hud=True):
        self.host.done.append('read')

    def save_image(self, path):
        self.saved.append(path)
        return True


def _run(monkeypatch, tmp_path, **named):
    monkeypatch.setattr(fbc, 'FramebufferCapture', _Capture)
    context = _Context()
    settings = dict(record=True, test=False, exit_after=True, capture_delay=0.0, output_dir=str(tmp_path), hud_height=0)
    settings.update(named)
    context.setup_regression_test(argparse.Namespace(**settings))
    context._regression_capture.host = context  # noqa: SLF001 the stand-in capture records into its context
    return context


def test_the_frame_is_read_before_it_is_presented_then_the_run_ends(monkeypatch, tmp_path):
    context = _run(monkeypatch, tmp_path)
    for _ in range(3):
        context.presentFrame()
    assert context.done[-3:] == ['read', 'swap', 'quit']
    assert context._regression_capture.saved == [str(tmp_path / 'wired.png')]  # noqa: SLF001 as above


def test_it_asks_for_frames_until_it_has_captured(monkeypatch, tmp_path):
    context = _run(monkeypatch, tmp_path, exit_after=False)
    context.presentFrame()
    assert context.wantsMoreFrames() and 'redraw' in context.done
    context.presentFrame()
    context.presentFrame()
    assert not context.wantsMoreFrames()
    del context.done[:]
    context.presentFrame()
    assert context.done == ['swap']


def test_a_run_that_neither_records_nor_tests_only_presents(monkeypatch, tmp_path):
    context = _run(monkeypatch, tmp_path, record=False)
    context.presentFrame()
    assert context.done == ['swap'] and not context.wantsMoreFrames()
