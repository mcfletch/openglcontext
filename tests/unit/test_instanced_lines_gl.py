"""Line sets drawn through the instanced path land where the shader reads them (GL regression).

``IndexedLineSet`` nodes that share one geometry are drawn as one instanced
call, through the same VAO machinery as meshes. The vertex arrays have to be
at the attribute locations ``scenegraph/vertexsemantics.py`` fixes, since a VAO
records locations: positions at any other location leave the shader reading a
zero position for every vertex, and every line collapses to a point.

Skips (not fails) when no usable GL context can be created.
"""
import os
import subprocess
import sys

import pytest

from OpenGLContext.testing.plugin import skip_if_child_had_no_context

DRIVER = r'''
import os, sys
os.environ['OPENGLCONTEXT_PROFILE'] = 'core'
os.environ['OPENGLCONTEXT_API'] = 'gl'
os.environ['OPENGLCONTEXT_BACKEND'] = 'glfw'
os.environ['OPENGLCONTEXT_DISABLE_FPS_DISPLAY'] = '1'
os.environ['OPENGLCONTEXT_NO_VSYNC'] = '1'
os.environ['OPENGLCONTEXT_INSTANCING'] = sys.argv[1]
try:
    import glfw
    from OpenGLContext.context import Context as Base
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.testing.framebuffer_comparison import read_back_buffer

    line = basenodes.Shape(
        geometry=basenodes.IndexedLineSet(
            coord=basenodes.Coordinate(point=[(-1, 0, 0), (1, 0, 0)]),
            coordIndex=[0, 1, -1]),
        appearance=basenodes.Appearance(material=basenodes.Material(
            diffuseColor=(0.05, 0.05, 0.05), emissiveColor=(0.9, 0.9, 0.1))))
    holder = basenodes.Transform(children=[line])

    class C(Base):
        def OnInit(self):
            self.sg = basenodes.sceneGraph(children=[
                basenodes.Transform(translation=(0, 0.1 * i - 0.4, 0), children=[holder])
                for i in range(8)
            ])

    ctx = C(); ctx.deferRedraw = True
    for i in range(4):
        glfw.poll_events()
        ctx.OnDraw(force=1)
    pixels, width, height = read_back_buffer(0)
    yellow = int(((pixels[..., 0] > 150) & (pixels[..., 2] < 100)).sum())
    sys.stderr.write('yellow=%d\n' % yellow)
    os._exit(0 if yellow > 100 else 2)
except SystemExit:
    raise
except BaseException as e:
    import traceback; traceback.print_exc()
    sys.stderr.write('NOGL %r\n' % (e,))
    from OpenGLContext.testing.plugin import NO_CONTEXT_STATUS
    os._exit(NO_CONTEXT_STATUS)
'''


@pytest.mark.parametrize('instancing', ['1', '0'], ids=['instanced', 'per-shape'])
def test_shared_line_sets_are_drawn(instancing):
    proc = subprocess.run([sys.executable, '-c', DRIVER, instancing],
                          capture_output=True, text=True, timeout=120,
                          env=dict(os.environ))
    skip_if_child_had_no_context(proc.returncode, proc.stderr)
    assert proc.returncode == 0, (
        'shared line sets were not drawn (instancing=%s)\n'
        'stdout:\n%s\nstderr:\n%s' % (instancing, proc.stdout, proc.stderr))


@pytest.mark.parametrize('colours, expected', [
    ([(0, 1, 0), (0, 1, 0)], (0, 255, 0)),
    (None, (255, 0, 0)),
], ids=['vertex-colours', 'emissive'])
def test_instanced_line_sets_are_unlit_in_their_own_colour(gl_context, colours, expected):
    """A group of one line set's shapes draws each as a shape alone is drawn:
    its Color node's colours, else the material's emissive colour, unlit"""
    from OpenGLContext.scenegraph.basenodes import (  # noqa: PLC0415 the scenegraph imports GL
        Appearance, Color, Coordinate, Group, IndexedLineSet, Material, Shape, Transform, Viewpoint,
    )
    from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: PLC0415 GL

    geometry = IndexedLineSet(coord=Coordinate(point=[(-1, 0, 0), (1, 0, 0)]), coordIndex=[0, 1, -1],
                              color=Color(color=colours) if colours else None)
    appearance = Appearance(material=Material(diffuseColor=(0, 0, 1), emissiveColor=(1, 0, 0)))
    lines = [Transform(translation=(0, 0.3 * i - 0.6, 0), children=[Shape(geometry=geometry, appearance=appearance)])
             for i in range(5)]
    with scene_context([Viewpoint(position=(0, 0, 3)), Group(children=lines)], size=(64, 64),
                       instancing=True) as context:
        column = drawn_image(context).astype(int)[:, 32, :3]
    drawn = column[column.sum(axis=1) > 20]
    assert len(drawn) == 5, drawn
    assert (abs(drawn - expected) <= 6).all(), drawn
