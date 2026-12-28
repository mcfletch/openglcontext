"""What more than one test module takes from ``tests/unit/world/test_octahedral_impostor_gl.py``."""

import json
import os
import pytest
import sys

from tests.helpers.viewcapture import PROJECT_ROOT, run_child


GRID = 8
ATLAS = 256


#: Object rotations to look at it through: (axis, radians). The camera does not
#: move -- turning the object is the same question and needs no navigation.
ANGLES = [
    ((0.0, 1.0, 0.0), 0.0),
    ((0.0, 1.0, 0.0), 0.8),
    ((0.0, 1.0, 0.0), 1.9),
    ((0.0, 1.0, 0.0), 3.6),
    ((1.0, 0.0, 0.0), 0.6),
    ((1.0, 0.0, 0.0), -0.5),
]

DRIVER = r'''
import json, os, sys
os.environ['OPENGLCONTEXT_PROFILE'] = 'core'
os.environ['OPENGLCONTEXT_BACKEND'] = 'glfw'
os.environ['OPENGLCONTEXT_DISABLE_FPS_DISPLAY'] = '1'
os.environ['OPENGLCONTEXT_SHADOWS'] = '0'
os.environ['OPENGLCONTEXT_RENDERER'] = 'pbr'
STATE = {'gl_ok': False, 'seen': []}
try:
    import numpy as np
    from PIL import Image
    from OpenGL.GL import glReadPixels, GL_RGB, GL_UNSIGNED_BYTE
    from OpenGLContext import testingcontext
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.scenegraph.imagedata import ImageDataTexture
    from OpenGLContext.scenegraph.unlitmaterial import UnlitMaterial
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh

    GRID, ATLAS = %(grid)d, %(atlas)d
    ANGLES = json.loads(%(angles)r)

    tile = ATLAS // GRID
    pixels = np.zeros((ATLAS, ATLAS, 4), dtype='uint8')
    pixels[:, :, 3] = 255
    for row in range(GRID):
        for column in range(GRID):
            pixels[row * tile:(row + 1) * tile,
                   column * tile:(column + 1) * tile, 0] = \
                int(round((column + 0.5) / GRID * 255.0))
            pixels[row * tile:(row + 1) * tile,
                   column * tile:(column + 1) * tile, 1] = \
                int(round((row + 0.5) / GRID * 255.0))
            pixels[row * tile:(row + 1) * tile,
                   column * tile:(column + 1) * tile, 2] = 128
    atlas = Image.fromarray(pixels, 'RGBA')

    # A unit quad in XY with a 0..1 unwrap; the shader turns it to the viewer
    # and moves this coordinate into the tile it picked.
    positions = np.array([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], 'f')
    texcoords = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f')
    normals = np.tile(np.array([0, 0, 1], 'f'), (4, 1))
    indices = np.array([0, 1, 2, 0, 2, 3], 'uint32')

    Base = testingcontext.getInteractive()

    class Probe(Base):
        def OnInit(self):
            material = UnlitMaterial(
                emissiveColor=(1, 1, 1),
                octahedralViews=GRID, octahedralHemi=True,
                emissiveTexture=ImageDataTexture(image=atlas),
            )
            mesh = PBRMesh(positions=positions, normals=normals,
                           texcoords=texcoords, indices=indices, solid=False)
            self.spin = basenodes.Transform(children=[
                basenodes.Shape(geometry=mesh,
                                appearance=basenodes.Appearance(
                                    material=material))])
            self.sg = basenodes.sceneGraph(children=[self.spin])
            return None

        def getSceneGraph(self):
            return self.sg

        def OnIdle(self, *arguments):
            self.triggerRedraw(1)
            return 1

        def presentFrame(self):
            width, height = self.getViewPort()
            raw = glReadPixels(width // 2, height // 2, 1, 1,
                               GL_RGB, GL_UNSIGNED_BYTE)
            STATE['seen'].append([int(v) for v in bytearray(raw)])
            if len(STATE['seen']) > len(ANGLES):
                # Said here rather than after the loop: the mainloop exits the
                # process, so anything printed below it is never printed.
                print('RESULT ' + json.dumps(STATE), flush=True)
                self.OnQuit()
            else:
                index = min(len(STATE['seen']), len(ANGLES) - 1)
                axis, angle = ANGLES[index]
                self.spin.rotation = (axis[0], axis[1], axis[2], angle)
            return super(Probe, self).presentFrame()

    axis, angle = ANGLES[0]
    STATE['gl_ok'] = True
    context = Probe
    context.ContextMainLoop(size=(160, 160))
except SystemExit:
    pass
except Exception as error:      # pragma: no cover - reported to the parent
    STATE['error'] = '%%s: %%s' %% (type(error).__name__, error)
    print('RESULT ' + json.dumps(STATE), flush=True)
'''


@pytest.fixture(scope='module')
def seen(tmp_path_factory):
    """The centre pixel at each angle, read out of a real GL context."""
    script = tmp_path_factory.mktemp('impostor') / 'driver.py'
    script.write_text(DRIVER % {  # noqa: OGC121 a file a test writes in its own temporary directory
        'grid': GRID, 'atlas': ATLAS,
        'angles': json.dumps([[list(axis), angle] for axis, angle in ANGLES]),
    })
    done = run_child([sys.executable, str(script)], timeout=300,
                     env=dict(os.environ, OPENGLCONTEXT_API='gl',
                              PYTHONPATH=os.pathsep.join(filter(None, (
                                  PROJECT_ROOT, os.environ.get('PYTHONPATH'))))))
    assert 'RESULT ' in done.stdout, done.stderr[-2000:]
    state = json.loads(done.stdout.split('RESULT ', 1)[1].splitlines()[0])
    assert not state.get('error'), state['error']
    assert state.get('gl_ok'), done.stderr[-2000:]
    return state['seen']
