"""Unit tests for the testing infrastructure modules.

These tests verify the testing utilities work correctly without
requiring an OpenGL context.
"""

import json
import os
import pathlib
import socket
import subprocess
import tempfile
import threading
import sys

import numpy as np
import pytest

from OpenGLContext.testing import event_injector, report_generator, subprocess_runner
from OpenGLContext.testing.event_injector import EventInjectionMixin, EventSender
from OpenGLContext.testing.framebuffer_comparison import VisualRegressionTest
from OpenGLContext.testing.paths import tests_root
from OpenGLContext.testing.report_generator import _status_color
from OpenGLContext.testing.subprocess_runner import build_command, kill_process_tree


def _listening_server(path: str) -> socket.socket:
    """A listening socket an ``EventSender`` naming *path* can reach.

    Delegates to the module's own transport helpers rather than opening an
    AF_UNIX socket directly, so the stand-in server speaks whichever transport
    the sender will use on this platform.
    """
    server = event_injector._stream_socket()  # noqa: SLF001 the module's own transport helpers, so the stand-in server speaks the sender's transport
    event_injector._bind_listener(server, path)  # noqa: SLF001 the module's own transport helpers, so the stand-in server speaks the sender's transport
    server.listen(1)
    return server


class TestSubprocessRunner:
    """Tests for subprocess_runner module."""

    def test_test_result_success(self):
        """TestResult correctly identifies success."""
        result = subprocess_runner.TestResult(
            script='test.py',
            returncode=0,
            stdout='output',
            stderr='',
            duration=1.0,
        )
        assert result.success
        assert not result.failed
        assert not result.skipped
        assert not result.timed_out

    def test_test_result_failure(self):
        """TestResult correctly identifies failure."""
        result = subprocess_runner.TestResult(
            script='test.py',
            returncode=1,
            stdout='',
            stderr='error',
            duration=1.0,
        )
        assert not result.success
        assert result.failed
        assert not result.skipped

    def test_test_result_skip(self):
        """TestResult correctly identifies skip."""
        result = subprocess_runner.TestResult(
            script='test.py',
            returncode=2,
            stdout='',
            stderr='',
            duration=1.0,
        )
        assert not result.success
        assert not result.failed
        assert result.skipped

    def test_test_result_timeout(self):
        """TestResult correctly identifies timeout."""
        result = subprocess_runner.TestResult(
            script='test.py',
            returncode=124,
            stdout='',
            stderr='',
            duration=30.0,
            timed_out=True,
        )
        assert not result.success
        assert not result.failed
        assert result.timed_out

    def test_build_command_without_coverage(self):
        """build_command creates basic command without coverage."""

        cmd = build_command('/path/to/test.py', with_coverage=False)
        assert '/path/to/test.py' in cmd
        assert 'coverage' not in cmd

    def test_build_command_with_coverage(self, monkeypatch):
        """build_command includes coverage arguments."""
        monkeypatch.delenv('COVERAGE_PROCESS_START', raising=False)

        cmd = build_command('/path/to/test.py', with_coverage=True)
        assert 'coverage' in cmd
        assert 'run' in cmd
        assert '--parallel-mode' in cmd

    def test_build_command_with_args(self):
        """build_command appends additional arguments."""

        cmd = build_command('/path/to/test.py', args=['--arg1', '--arg2'], with_coverage=False)
        assert '--arg1' in cmd
        assert '--arg2' in cmd


class TestEventInjector:
    """Tests for event_injector module."""

    def test_event_sender_initialization(self):
        """EventSender initializes with socket path."""

        sender = EventSender('/tmp/test.sock')
        assert sender.socket_path == '/tmp/test.sock'
        assert sender._socket is None  # noqa: SLF001 a sender opens no listening socket, which has no public reader

    def test_event_sender_connect_nonexistent(self):
        """EventSender.connect returns False for nonexistent socket."""

        sender = EventSender('/tmp/nonexistent_socket_12345.sock')
        result = sender.connect(timeout=0.1)
        assert result is False

    def test_event_sender_socket_communication(self):
        """EventSender can send events over socket."""

        # Create a server socket
        socket_path = tempfile.mktemp(suffix='.sock')
        server = _listening_server(socket_path)

        received_data = []

        def accept_and_read():
            conn, _ = server.accept()
            data = conn.recv(4096)
            received_data.append(data.decode())
            conn.close()

        # Start server thread
        thread = threading.Thread(target=accept_and_read)
        thread.start()

        try:
            sender = EventSender(socket_path)
            assert sender.connect(timeout=1.0)
            sender.send_event({'type': 'test', 'value': 42})
            sender.close()

            thread.join(timeout=2.0)

            assert len(received_data) == 1
            event = json.loads(received_data[0].strip())
            assert event['type'] == 'test'
            assert event['value'] == 42
        finally:
            server.close()
            pathlib.Path(socket_path).unlink(missing_ok=True)

    def test_event_sender_send_mousebutton(self):
        """EventSender.send_mousebutton creates correct event."""

        socket_path = tempfile.mktemp(suffix='.sock')
        server = _listening_server(socket_path)

        received = []

        def accept():
            conn, _ = server.accept()
            received.append(conn.recv(4096).decode())
            conn.close()

        thread = threading.Thread(target=accept)
        thread.start()

        try:
            sender = EventSender(socket_path)
            sender.connect(timeout=1.0)
            sender.send_mousebutton(100, 200, button=0, state=1)
            sender.close()

            thread.join(timeout=2.0)

            event = json.loads(received[0].strip())
            assert event['type'] == 'mousebutton'
            assert event['x'] == 100
            assert event['y'] == 200
            assert event['button'] == 0
            assert event['state'] == 1
        finally:
            server.close()
            pathlib.Path(socket_path).unlink(missing_ok=True)


class TestVisualRegressionTest:
    """Tests for VisualRegressionTest class."""

    def test_initialization(self, tmp_path):
        """VisualRegressionTest initializes correctly."""

        test = VisualRegressionTest('my_test', str(tmp_path))
        assert test.test_name == 'my_test'
        assert test.reference_dir == str(tmp_path)
        assert not test.has_reference

    def test_save_and_load_reference(self, tmp_path):
        """VisualRegressionTest can save and load reference images."""

        test = VisualRegressionTest('my_test', str(tmp_path))

        # Create test image
        pixels = np.random.randint(0, 256, (100, 100, 3), dtype=np.uint8)

        # Save reference
        assert test.save_reference(pixels)
        assert test.has_reference

        # Load reference, into a test that has not seen it: it compares
        # identical to what was saved.
        loaded = VisualRegressionTest('my_test', str(tmp_path))
        assert loaded.load_reference()
        assert loaded.compare(pixels).max_diff == 0.0

    def test_compare_identical_images(self, tmp_path):
        """VisualRegressionTest detects identical images."""

        test = VisualRegressionTest('my_test', str(tmp_path))

        pixels = np.ones((100, 100, 3), dtype=np.uint8) * 128
        test.save_reference(pixels)

        result = test.compare(pixels)
        assert result is not None
        assert result.max_diff == 0.0
        assert test.generate_report_data()['status'] == 'pass'

    def test_compare_different_images(self, tmp_path):
        """VisualRegressionTest detects different images."""

        test = VisualRegressionTest('my_test', str(tmp_path), max_diff_threshold=10)

        ref_pixels = np.zeros((100, 100, 3), dtype=np.uint8)
        result_pixels = np.ones((100, 100, 3), dtype=np.uint8) * 255

        test.save_reference(ref_pixels)
        result = test.compare(result_pixels)

        assert result is not None
        assert result.max_diff == 255.0
        assert test.generate_report_data()['status'] == 'fail'

    def test_generate_report_data(self, tmp_path):
        """VisualRegressionTest generates report data."""

        test = VisualRegressionTest('my_test', str(tmp_path))

        pixels = np.ones((100, 100, 3), dtype=np.uint8) * 128
        test.save_reference(pixels)
        test.compare(pixels)
        test.set_output('stdout text', 'stderr text', 1.5)

        data = test.generate_report_data()

        assert data['test_name'] == 'my_test'
        assert data['status'] == 'pass'
        assert data['stdout'] == 'stdout text'
        assert data['stderr'] == 'stderr text'
        assert data['duration'] == 1.5
        assert 'comparison_stats' in data


class TestTestReportGenerator:
    """Tests for TestReportGenerator class."""

    def test_empty_report(self):
        """TestReportGenerator creates valid HTML for empty report."""

        gen = report_generator.TestReportGenerator("Empty Report")
        html = gen.generate_html()

        assert "Empty Report" in html
        assert "<!DOCTYPE html>" in html
        assert "<html" in html
        assert "</html>" in html

    def test_add_test(self):
        """TestReportGenerator adds tests correctly."""
        gen = report_generator.TestReportGenerator()
        gen.add_test({'test_name': 'test1', 'status': 'pass'})
        gen.add_test({'test_name': 'test2', 'status': 'fail'})

        assert len(gen.tests) == 2

    def test_status_colors(self):
        """Status colors are assigned correctly."""

        assert _status_color('pass') == '#28a745'  # Green
        assert _status_color('fail') == '#dc3545'  # Red
        assert _status_color('skip') == '#ffc107'  # Yellow

    def test_save_to_file(self, tmp_path):
        """TestReportGenerator saves to file correctly."""
        gen = report_generator.TestReportGenerator("Test Report")
        gen.add_test({'test_name': 'test', 'status': 'pass'})

        output_path = tmp_path / "report.html"
        gen.save(str(output_path))

        assert output_path.exists()
        content = output_path.read_text()
        assert "Test Report" in content
        assert "test" in content


class TestKillProcessTree:
    """Tests for process tree killing functionality."""

    def test_kill_nonexistent_process(self):
        """kill_process_tree handles nonexistent processes gracefully."""

        psutil = pytest.importorskip('psutil')
        absent = 999999999
        assert not psutil.pid_exists(absent)
        assert kill_process_tree(absent) is None


class TestEventInjectionMixin:
    """Tests for EventInjectionMixin functionality."""

    def test_mixin_attributes(self):
        """EventInjectionMixin has expected attributes."""

        assert hasattr(EventInjectionMixin, 'setup_event_injection')
        assert hasattr(EventInjectionMixin, 'poll_injected_events')
        assert hasattr(EventInjectionMixin, '_dispatch_injected_event')

    def _fake_context(self):
        """A minimal EventInjectionMixin host with recording event managers."""

        class FakeManager:
            def __init__(self):
                self.events = []

            def ProcessEvent(self, event):
                self.events.append(event)

        class FakeContext(EventInjectionMixin):
            def __init__(self):
                self.managers = {
                    t: FakeManager()
                    for t in ('mousebutton', 'mousemove', 'keyboard', 'keypress')
                }

            def getEventManager(self, event_type):
                return self.managers.get(event_type)

            def ProcessEvent(self, event):
                # What the real EventHandlerMixin does: look the manager up by
                # the event's own type and hand it over.
                manager = self.managers.get(event.type)
                if manager is not None:
                    manager.ProcessEvent(event)

        return FakeContext()

    def test_inject_mousebutton_builds_valid_event(self):
        """Regression for 3.28: injectors must build real Event objects.

        The original code passed constructor kwargs the Event API rejects, so no
        injected event ever reached a handler. This checks the dispatched event
        is well-formed and keyed correctly, with no GL context required.
        """
        ctx = self._fake_context()
        ctx._dispatch_injected_event(  # noqa: SLF001 the dispatch poll_injected_events feeds, reached without a socket
            {'type': 'mousebutton', 'x': 100, 'y': 120, 'button': 0, 'state': 1}
        )

        events = ctx.managers['mousebutton'].events
        assert len(events) == 1
        evt = events[0]
        assert evt.button == 0
        assert evt.state == 1
        assert evt.getKey() == (0, 1, (0, 0, 0))
        assert evt.getObjectPaths() == []  # anonymous dispatch, no pick pass

    def test_inject_keyboard_also_emits_keypress(self):
        """A pressed key drives both keyboard and keypress managers (3.28)."""
        ctx = self._fake_context()
        ctx._dispatch_injected_event({'type': 'keyboard', 'key': 'a', 'state': 1})  # noqa: SLF001 the dispatch poll_injected_events feeds, reached without a socket

        assert len(ctx.managers['keyboard'].events) == 1
        press = ctx.managers['keypress'].events
        assert len(press) == 1
        assert press[0].name == 'a'


class TestConftest:
    """Tests for conftest.py fixtures."""

    def test_subprocess_result_properties(self):
        """conftest re-exports the package TestResult as its result type (3.27)."""
        # Import from conftest
        sys.path.insert(0, str(tests_root(__file__)))   # conftest lives in the tests root
        from conftest import SubprocessResult  # noqa: PLC0415 importable once the line above puts the tests root on sys.path

        # conftest no longer keeps its own copy; it is the package's TestResult.
        assert SubprocessResult is subprocess_runner.TestResult

        result = SubprocessResult(
            script='demo.py',
            returncode=0,
            stdout='out',
            stderr='err',
            timed_out=False,
            duration=1.0,
        )
        assert result.success
        assert not result.skipped

        result2 = SubprocessResult(
            script='demo.py',
            returncode=2,
            stdout='',
            stderr='',
            timed_out=False,
            duration=1.0,
        )
        assert result2.skipped


class TestTheShippedClassesAreNotCollected:
    """A test module that imports the runner's classes at its top gets tests
    of its own collected, and nothing from the classes whose names start with
    ``Test``."""

    def test_importing_them_collects_only_the_modules_own_tests(self, tmp_path):
        (tmp_path / 'pytest.ini').write_text('[pytest]\n')
        (tmp_path / 'test_imports_the_runner.py').write_text(
            'from OpenGLContext.testing.report_generator import TestReportGenerator\n'
            'from OpenGLContext.testing.subprocess_runner import TestResult, TestRunner\n'
            '\n'
            'def test_its_own():\n'
            '    pass\n')
        done = subprocess.run(
            [sys.executable, '-m', 'pytest', '--collect-only', '-q',
             '-p', 'no:cacheprovider', '-W', 'error::pytest.PytestCollectionWarning',
             str(tmp_path / 'test_imports_the_runner.py')],
            cwd=tmp_path, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stdout + done.stderr
        collected = [line for line in done.stdout.splitlines() if '::' in line]
        assert collected == ['test_imports_the_runner.py::test_its_own']
