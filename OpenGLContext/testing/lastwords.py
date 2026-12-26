"""What a pytest-xdist worker wrote to standard error in the test it died in.

A library that ends the process, as a Rust panic at a C boundary or an assertion in a driver does, writes the reason to
file descriptor 2 first.  pytest's capture sends that descriptor to a temporary file with no name, which goes with the
process.  Here the captured text of each worker goes to a file the controller named, and the controller prints the file
of a worker that died at the end of the run.  :mod:`OpenGLContext.testing.plugin` does this for every ``-n`` run.
"""
from __future__ import annotations

import os
import tempfile
from typing import Any, Optional

__all__ = ['LastWords', 'capture_to']

#: The key of a worker's input that holds the path of its file.
INPUT = 'openglcontext_last_words'
#: The most of a worker's text that is printed, in characters.  A library's own message comes first, before the Python stacks faulthandler adds.
MOST = 8000


def capture_to(config: Any, path: str) -> bool:
    """Send what pytest captures of file descriptor 2 in this process to the file at ``path``; False where pytest does not capture it by descriptor."""
    manager = config.pluginmanager.getplugin('capturemanager')
    captured = getattr(getattr(manager, '_global_capturing', None), 'err', None)
    held = getattr(captured, 'tmpfile', None)
    if held is None or getattr(captured, 'targetfd', None) != 2:
        return False
    named = os.open(path, os.O_RDWR | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        # pytest puts this file on descriptor 2 whenever it captures, and is capturing now.
        os.dup2(named, held.fileno())
        os.dup2(named, 2)
    finally:
        os.close(named)
    return True


class LastWords:
    """The controller's side: a file for each worker, and the text of those that died."""

    def __init__(self) -> None:
        self._folder: Optional[tempfile.TemporaryDirectory[str]] = None
        #: The text each dead worker left, by the worker's name.
        self.said: dict[str, str] = {}

    def path_of(self, worker: str) -> str:
        if self._folder is None:
            self._folder = tempfile.TemporaryDirectory(prefix='oglc-workers-', ignore_cleanup_errors=True)
        return os.path.join(self._folder.name, '%s.txt' % (worker,))

    def pytest_configure_node(self, node: Any) -> None:
        node.workerinput[INPUT] = self.path_of(node.gateway.id)

    def pytest_testnodedown(self, node: Any, error: Any) -> None:
        if not error:
            return
        try:
            with open(self.path_of(node.gateway.id), 'rb') as source:
                text = source.read().decode('utf-8', 'replace').strip()
        except OSError:
            return
        if text:
            self.said[node.gateway.id] = text[:MOST]

    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        for worker, text in self.said.items():
            terminalreporter.section('what %s wrote to standard error in the test it died in' % (worker,))
            terminalreporter.write_line(text)

    def pytest_unconfigure(self) -> None:
        if self._folder is not None:
            self._folder.cleanup()
            self._folder = None
