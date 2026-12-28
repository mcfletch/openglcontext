"""What more than one test module takes from ``tests/unit/tooling/test_plugin_unavailable_skip.py``."""

import subprocess
import sys
import textwrap


def run_pytest(tmp_path, body):
    test = tmp_path / 'test_inner.py'
    test.write_text(textwrap.dedent(body))  # noqa: OGC121 a file a test writes in its own temporary directory
    return subprocess.run(
        [sys.executable, '-m', 'pytest', str(test), '-p', 'OpenGLContext.testing.plugin',
         '-q', '-p', 'no:cacheprovider', '-rs', '--rootdir', str(tmp_path)],
        capture_output=True, text=True, cwd=str(tmp_path), check=False)
