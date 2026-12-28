"""A bounded run's frame count, its capture and its clock, with no window."""

import pytest

from OpenGLContext.capturerun import CaptureRun
from OpenGLContext.events import systemtime


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    for name in ('OPENGLCONTEXT_AUTO_EXIT_FRAMES', 'OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR',
                 'OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME', 'OPENGLCONTEXT_AUTO_EXIT_SETTLE', 'OPENGLCONTEXT_CAPTURE_FPS', 'OPENGLCONTEXT_CAPTURE_START'):
        monkeypatch.delenv(name, raising=False)


def run_of(monkeypatch, **environment):
    for name, value in environment.items():
        monkeypatch.setenv('OPENGLCONTEXT_' + name, value)
    run = CaptureRun()
    run.read_environment()
    return run


class TestTheBound:
    def test_an_interactive_run_has_none(self, monkeypatch):
        run = run_of(monkeypatch)
        assert run.frames is None and not run.capturing
        assert not run.frame(loads_pending=False)
        assert not run.wants_frames()

    def test_the_frame_that_reaches_the_bound_ends_the_run(self, monkeypatch):
        run = run_of(monkeypatch, AUTO_EXIT_FRAMES='3')
        assert run.capturing
        assert [run.frame(loads_pending=False) for _ in range(3)] == [False, False, True]

    def test_frames_drawn_while_a_load_arrives_are_not_counted(self, monkeypatch):
        run = run_of(monkeypatch, AUTO_EXIT_FRAMES='1')
        assert not run.frame(loads_pending=True)
        assert run.count == 0 and run.wants_frames()
        assert run.frame(loads_pending=False)
        assert not run.wants_frames()

    def test_settle_frames_are_drawn_with_the_clock_standing_still(self, monkeypatch):
        run = run_of(monkeypatch, AUTO_EXIT_FRAMES='2', AUTO_EXIT_SETTLE='3')
        clock = run.install_clock()
        try:
            ended = [run.frame(loads_pending=False) for _ in range(4)]
            assert run.wants_frames()
            ended.append(run.frame(loads_pending=False))
            assert ended == [False] * 4 + [True]
            assert clock.frames == 2
        finally:
            run.restore_clock()

    def test_a_count_that_is_not_a_number_is_ignored(self, monkeypatch):
        run = run_of(monkeypatch, AUTO_EXIT_FRAMES='soon')
        assert run.frames is None and not run.capturing

    def test_disarming_keeps_the_run_a_capture(self, monkeypatch):
        run = run_of(monkeypatch, AUTO_EXIT_FRAMES='2')
        run.disarm()
        assert run.capturing and not run.frame(loads_pending=False)


class TestTheCapturePath:
    def test_none_without_a_directory(self, monkeypatch):
        assert run_of(monkeypatch).capture_path('demo') is None

    def test_named_for_the_program_unless_the_environment_names_it(self, monkeypatch, tmp_path):
        run = run_of(monkeypatch, AUTO_EXIT_CAPTURE_DIR=str(tmp_path))
        assert run.capture_path('demo') == str(tmp_path / 'demo.png')
        monkeypatch.setenv('OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME', 'other')
        assert run.capture_path('demo') == str(tmp_path / 'other.png')


class TestTheClock:
    def test_each_counted_frame_advances_it_and_it_is_given_back(self, monkeypatch):
        wall = systemtime.timeSource()
        run = run_of(monkeypatch, AUTO_EXIT_FRAMES='10', CAPTURE_FPS='50')
        clock = run.install_clock()
        try:
            assert systemtime.timeSource() is clock
            start = clock()
            run.frame(loads_pending=True)
            assert clock() == start
            run.frame(loads_pending=False)
            assert clock() - start == pytest.approx(0.02)
        finally:
            run.restore_clock()
        assert run.clock is None and systemtime.timeSource() is wall
        run.restore_clock()

    def test_an_interactive_run_keeps_the_wall_clock(self, monkeypatch):
        assert run_of(monkeypatch).install_clock() is None
