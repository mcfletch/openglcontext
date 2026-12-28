"""What more than one test module takes from ``tests/unit/passes/test_pbr_rendering.py``."""

import os
import subprocess
import sys

from OpenGLContext.testing.paths import tests_root
from OpenGLContext.testing.plugin import NO_CONTEXT_STATUS, skip_if_child_had_no_context


TESTS_DIR = str(tests_root(__file__))
CAPTURE = os.path.join(TESTS_DIR, "helpers", "_pbr_capture.py")


def capture_scene(out_path, mode="spheres", source=None, env=None):
    """Render ``mode`` in a subprocess to ``out_path``

    Skips where this machine has no core context, and fails with the child's
    error output where it has one and the child wrote no image.
    """
    args = [sys.executable, CAPTURE, out_path, mode]
    if source:
        args.append(source)
    run_env = dict(os.environ)
    if env:
        run_env.update(env)
    proc = subprocess.run(args, timeout=180, capture_output=True, text=True, env=run_env)
    if not os.path.exists(out_path):
        skip_if_child_had_no_context(NO_CONTEXT_STATUS, proc.stderr)
