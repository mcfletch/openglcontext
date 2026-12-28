"""The device pass holds the order of a frame and the planning of its views; its stages are in modules of their own."""
from pathlib import Path

#: The most lines ``passes/webgpupass.py`` has.  A stage that keeps its own state goes in a ``passes/device*.py`` module.
LIMIT = 2031

SOURCE = Path(__file__).resolve().parents[2] / 'OpenGLContext' / 'passes' / 'webgpupass.py'


def test_the_device_pass_stays_within_its_size():
    lines = len(SOURCE.read_text(encoding='utf-8').splitlines())
    assert lines <= LIMIT, '%s has %d lines of at most %d' % (SOURCE.name, lines, LIMIT)
