"""A point light's cube is the same map whether its instanced casters are drawn into the six faces at once or face by face (GL, PBR core).

A ring of boxes sharing one geometry stands around a point light with a radius, over a floor; the depth of the
cube map is read back after the light's map is drawn, once with ``shadowing.layeredCubes`` on and once off, and the
two are compared. Skips where the driver has no vertex-stage layer output.
"""
import os
import subprocess
import sys

import numpy as np
import pytest

from OpenGLContext.testing.plugin import skip_if_child_had_no_context

DRIVER = r"""
import os, sys
OUT, LAYERED = sys.argv[1], sys.argv[2]
os.environ['OPENGLCONTEXT_PROFILE'] = 'core'
os.environ['OPENGLCONTEXT_BACKEND'] = 'glfw'
os.environ['OPENGLCONTEXT_RENDERER'] = 'pbr'
os.environ['OPENGLCONTEXT_DISABLE_FPS_DISPLAY'] = '1'
os.environ['OPENGLCONTEXT_SHADOWS'] = '1'
os.environ['OPENGLCONTEXT_NO_VSYNC'] = '1'
os.environ['OPENGLCONTEXT_LAYERED_CUBE_SHADOWS'] = LAYERED
try:
    import glfw
    import numpy as np
    from OpenGL import GL as gl
    from OpenGLContext.passes import shadowmap
    from OpenGLContext.passes.shadowmixin import ShadowMapMixin

    seen = {'layered': 0, 'faces': None}
    _depth = ShadowMapMixin._renderDepth
    def counted(self, toRender, light_view, light_proj, grouping=None, layers=None):
        if layers is not None and grouping and grouping[0]:
            seen['layered'] += 1   # a draw of instanced groups into all six faces
        return _depth(self, toRender, light_view, light_proj, grouping, layers)
    ShadowMapMixin._renderDepth = counted

    _faces = ShadowMapMixin._renderCubeFaces
    def read(self, smap, *args, **named):
        done = _faces(self, smap, *args, **named)
        if isinstance(smap, shadowmap.ShadowMapCubeArray):
            gl.glBindTexture(gl.GL_TEXTURE_CUBE_MAP_ARRAY, smap.texture)
            depth = gl.glGetTexImage(gl.GL_TEXTURE_CUBE_MAP_ARRAY, 0, gl.GL_DEPTH_COMPONENT, gl.GL_FLOAT)
        else:
            gl.glBindTexture(gl.GL_TEXTURE_CUBE_MAP, smap.texture)
            depth = np.stack([gl.glGetTexImage(gl.GL_TEXTURE_CUBE_MAP_POSITIVE_X + face, 0, gl.GL_DEPTH_COMPONENT, gl.GL_FLOAT)
                              for face in range(6)])
        seen['faces'] = np.asarray(depth, dtype='f').copy()
        return done
    ShadowMapMixin._renderCubeFaces = read

    from OpenGLContext import testingcontext
    from OpenGLContext.scenegraph import basenodes
    Base = testingcontext.getInteractive()

    def ring():
        crate = basenodes.Box(size=(1.0, 1.0, 1.0))
        paint = basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.7, 0.3, 0.2)))
        for step in range(12):
            angle = step * np.pi / 6.0
            yield basenodes.Transform(
                translation=(5.0 * np.cos(angle), 1.0, 5.0 * np.sin(angle)),
                children=[basenodes.Shape(geometry=crate, appearance=paint)])

    class V(Base):
        def OnInit(self):
            floor = basenodes.Shape(
                geometry=basenodes.Box(size=(30.0, 0.2, 30.0)),
                appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.8, 0.8, 0.8))))
            self.sg = basenodes.sceneGraph(children=[
                basenodes.Transform(translation=(0.0, -0.1, 0.0), children=[floor]), *ring(),
                basenodes.PointLight(location=(0.0, 6.0, 0.0), radius=40.0, intensity=2.0, shadows=True)])

    v = V(); v.deferRedraw = True
    try:
        glfw.swap_interval(0)
    except Exception:
        pass
    for i in range(3):
        glfw.poll_events()
        v.OnDraw(force=1)
    if seen['faces'] is None:
        raise RuntimeError('no cube map was drawn')
    np.save(OUT, seen['faces'])
    sys.stderr.write('layered=%d\n' % seen['layered'])
    os._exit(0)
except SystemExit:
    raise
except BaseException as e:
    import traceback; traceback.print_exc()
    sys.stderr.write('NOGL %r\n' % (e,))
    from OpenGLContext.testing.plugin import NO_CONTEXT_STATUS
    os._exit(NO_CONTEXT_STATUS)
"""


def _draw(tmp_path, layered):
    out = tmp_path / ('layered-%s.npy' % layered)
    proc = subprocess.run([sys.executable, '-c', DRIVER, str(out), layered],
                          capture_output=True, text=True, timeout=180, env=dict(os.environ))
    skip_if_child_had_no_context(proc.returncode, proc.stderr)
    assert proc.returncode == 0, 'stdout:\n%s\nstderr:\n%s' % (proc.stdout, proc.stderr)
    drawn = int(proc.stderr.rsplit('layered=', 1)[1].split()[0])
    return np.load(out), drawn


def test_the_cube_is_the_same_drawn_in_one_pass_or_face_by_face(tmp_path, desktop_gl):
    import OpenGL.GL  # noqa: F401 the driver reads the cube back with glGetTexImage, which OpenGL ES lacks

    each, each_layered = _draw(tmp_path, '0')
    both, both_layered = _draw(tmp_path, '1')
    assert each_layered == 0
    if both_layered == 0:
        pytest.skip('the driver has no vertex-stage layer output')
    assert each.shape == both.shape
    assert (each < 1.0).any() and (each == 1.0).any(), 'the cube holds no casters, or nothing but them'
    assert np.array_equal(each, both)
