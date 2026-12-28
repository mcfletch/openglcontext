"""Occlusion queries of the Vulkan device: what was drawn inside a query counts, and a query that was never begun counts nothing.

The device runs in a child process so that a read that waits for a query that is never answered fails the test after a timeout.
"""
import os
import shutil
import subprocess
import sys

import pytest
from OpenGLContext.testing.paths import tests_root

pytest.importorskip('OpenGL.vk')

from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

QUERIES = """
import numpy as np

from OpenGLContext.backends.vulkan.device import VulkanDevice
from OpenGLContext.render.device import BufferUsage, TextureFormat, TextureUsage
from tests.helpers import vulkan_device as cases

device = VulkanDevice.create(prefer='software', validation=True)
pipeline = cases.pipeline_of(device)
group = cases.tint(device, pipeline)
queries = device.create_occlusion_queries(3)
color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
vertices = device.create_buffer(BufferUsage.VERTEX, data=cases.quad(0.5, (1, 0, 0, 1)))
indices = device.create_buffer(BufferUsage.INDEX, data=cases.INDICES)
frame = device.begin_frame()
frame.reset_occlusion(queries)
with frame.render_pass(color, depth, clear=(0.0, 0.0, 0.0, 1.0)) as pass_:
    pass_.set_pipeline(pipeline)
    pass_.set_bind_group(0, group)
    pass_.set_vertex_buffer(0, vertices)
    pass_.set_index_buffer(indices)
    pass_.begin_occlusion(queries, 0)
    pass_.draw_indexed(6)
    pass_.end_occlusion(queries, 0)
    pass_.begin_occlusion(queries, 2)
    pass_.end_occlusion(queries, 2)
frame.resolve_occlusion(queries, 3, 'tag')
device.submit(frame)
queries.wait()
assert queries.seen == (True, False, False), queries.seen
assert queries.tag == 'tag'
assert not device.messages, device.messages[:2]
device.close()
print('answered')
"""


def test_a_query_that_was_never_begun_is_not_waited_for_and_counts_nothing():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    if not (shutil.which('glslangValidator') or shutil.which('glslang')):
        pytest.skip('no GLSL to SPIR-V compiler')
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join([str(tests_root(__file__).parent), *filter(None, [os.environ.get('PYTHONPATH')])]))
    try:
        done = subprocess.run([sys.executable, '-c', QUERIES], capture_output=True, text=True, timeout=60, env=environment)
    except subprocess.TimeoutExpired:
        pytest.fail('the read of the queries waited for one that was never begun')
    assert done.stdout.strip().endswith('answered'), done.stderr[-3000:]
