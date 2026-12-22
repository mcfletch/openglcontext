"""A wheel of the checkout, built in a directory of the caller's own.

setuptools writes ``build/`` and the egg-info beside ``pyproject.toml`` unless its options name
somewhere else. Two builds sharing them, as two tests run side by side do, delete files from under
each other, and a module removed from the checkout stays in ``build/lib`` and goes into the next
wheel.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from OpenGLContext.atomicfiles import staged_file


def build_wheel(root: Path, work: Path) -> Path:
    """The path of a wheel of the project at ``root``, built in ``work``; the test skips where the interpreter lacks pip, setuptools or wheel."""
    missing = [name for name in ('pip', 'setuptools', 'wheel') if importlib.util.find_spec(name) is None]
    if missing:
        pytest.skip('%s not installed in this environment, so there is no wheel to look inside' % ', '.join(missing))
    config = work / 'build.cfg'
    with staged_file(str(config), 'w', encoding='utf-8') as target:
        target.write('[build]\nbuild_base = %s\n[egg_info]\negg_base = %s\n' % (work / 'build', work))
    wheels = work / 'wheels'
    result = subprocess.run(
        [sys.executable, '-m', 'pip', 'wheel', '--no-deps', '--no-build-isolation', '-q', '-w', str(wheels), str(root)],
        capture_output=True, text=True, env=dict(os.environ, DIST_EXTRA_CONFIG=str(config)))
    assert result.returncode == 0, result.stderr[-4000:]
    (wheel,) = wheels.glob('*.whl')
    return wheel
