"""An ``api='vulkan'`` context draws on a Python with no ``wgpu`` installed."""
import subprocess
import sys

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan.shaders import translator_found  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip

DRAWS = """
import sys
sys.modules['wgpu'] = None
from OpenGLContext.context import Context
from OpenGLContext.scenegraph.basenodes import Appearance, Box, Material, Shape, Viewpoint, sceneGraph
context = Context(api='vulkan', windowsystem='vulkan', size=(32, 32))
context.sg = sceneGraph(children=[
    Viewpoint(position=(0.0, 0.0, 5.0)),
    Shape(geometry=Box(), appearance=Appearance(material=Material(diffuseColor=(1.0, 0.0, 0.0))))])
context.OnDraw(force=1)
red, green, blue = context.windowsystem.readFrame()[16, 16]
assert red > 100 and green < 50, (red, green, blue)
context.releaseWindow()
print('drawn')
"""


def test_a_scene_is_drawn_with_wgpu_unimportable():
    if not translator_found():
        pytest.skip('no WGSL to SPIR-V translator (naga)')
    reason = vulkan_unavailable()
    if reason:
        pytest.skip(reason)
    done = subprocess.run([sys.executable, '-c', DRAWS], capture_output=True, text=True, timeout=300)
    assert done.stdout.strip().endswith('drawn'), done.stderr[-3000:]
