"""The native recorder does not hold its table of plans while it waits for the interpreter.

A plan is let go from whichever thread drops it (``weakref.finalize``), and that thread holds the GIL while it takes the table's lock.
A recording that kept the lock across the release of the GIL waited for the GIL with the lock held, and the two threads waited for each other.
The case runs in a child process so that a deadlock fails the test after a timeout instead of stopping the run.
"""
import os
import shutil
import subprocess
import sys

import pytest
from tests.unit.requirednative import native_core

pytest.importorskip('OpenGL.vk')
native_core()

from OpenGLContext.backends.vulkan.encoders import NATIVE  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

RECORDING = """
import threading
import time

import numpy as np

from OpenGLContext.backends.vulkan import encoders as vulkan_encoders  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import device as vulkan_device
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, BufferBinding, BufferUsage, ShaderStages, TextureFormat, TextureUsage)
import test_vulkan_device as cases

native = vulkan_encoders.NATIVE
assert native is not None and hasattr(native, 'record_mesh_set')
device = vulkan_device.VulkanDevice.create(prefer='software')
groups = (cases.GROUPS[0], (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),))
pipeline = cases.pipeline_of(device, groups=groups)
frame_group = cases.tint(device, pipeline)
object_group = device.create_bind_group(pipeline, 1, [BufferBinding(0, device.create_buffer(BufferUsage.UNIFORM, 256))])
vertices = device.create_buffer(BufferUsage.VERTEX, data=cases.quad(0.5, (1, 0, 0, 1)))
indices = device.create_buffer(BufferUsage.INDEX, data=cases.INDICES)
color = device.create_texture(8, 8, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
depth = device.create_texture(8, 8, TextureFormat.DEPTH24, TextureUsage.RENDER)
number = native.register_plan(int(pipeline.handle), int(pipeline.layout), int(object_group.set), [int(vertices.handle)], int(indices.handle))
members = np.zeros(200000, dtype=np.uint32)
stop = threading.Event()
turns = []


def let_go():
    while not stop.is_set():
        native.release_plans([])
        turns.append(1)


frame = device.begin_frame()
with frame.render_pass(color, depth) as encoder:
    worker = threading.Thread(target=let_go)
    worker.start()
    time.sleep(0.05)
    for _ in range(5):
        native.record_mesh_set(
            int(device.instance), int(device.handle), int(encoder.commands), [[(0, int(frame_group.set), [])]],
            np.array([number], dtype=np.uint32), np.zeros(1, dtype=np.uint32), np.array([[6, 0, 0]], dtype=np.int32), members, 0, 0)
    stop.set()
    worker.join()
native.release_plans([number])
assert turns
print('recorded')
"""


def test_a_plan_let_go_on_another_thread_does_not_wait_for_a_recording_that_waits_for_the_interpreter():
    if NATIVE is None:
        pytest.skip("no native core for this engine's interface is in use (native/render_core)")
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    if not (shutil.which('glslangValidator') or shutil.which('glslang')):
        pytest.skip('no GLSL to SPIR-V compiler')
    here = os.path.dirname(__file__)
    environment = dict(os.environ, PYTHONPATH=os.pathsep.join([here, *filter(None, [os.environ.get('PYTHONPATH')])]))
    try:
        done = subprocess.run([sys.executable, '-c', RECORDING], capture_output=True, text=True, timeout=60, env=environment)
    except subprocess.TimeoutExpired as err:
        pytest.fail('the recording and the release of a plan waited for each other: %s' % (err.stderr or b'')[-2000:])
    assert done.stdout.strip().endswith('recorded'), done.stderr[-3000:]
