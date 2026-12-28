"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_crowd_rows.py``."""

from OpenGLContext.character.crowd import Crowd
from tests.helpers import _crowd_api_perf_harness as harness


def a_crowd(figures, compute, joints=9, vertices=64):
    models, roots = harness._children(figures, {'skeleton': 'gpu' if compute else 'cpu', 'joints': joints, 'vertices': vertices})
    crowd = Crowd(compute=compute)
    for model in models:
        crowd.add(model)
    return crowd, roots
