"""What a frame costs per object, measured on a scene of a stated size.

Invoked as a subprocess::

    _frame_cost_harness.py <objects> <frames> [still|moving]

Builds ``objects`` shadow-casting level-of-detail chains, renders ``frames``
frames of them, and emits one JSON line::

    {"objects": N, "median_ms": ..., "mean_ms": ...,
     "world_matrices": ..., "path_walks": ..., "caster_derivations": ...,
     "level_choices": ...}

The four counts are per frame, and they are what the timing is a consequence
of: how many times a path was asked where it is, how many times one was walked
to the node at its end, how many casters had their world geometry worked out,
and how many times the scene's levels were chosen. A machine's speed moves the
milliseconds; only a change in the engine moves those.

``moving`` walks the camera a little every frame, which is the case in which
nothing a frame worked out last time can be reused. ``still`` leaves it where
it is, which is the case a shortcut can answer.
"""
import json
import os
import sys
import time

os.environ.setdefault('OPENGLCONTEXT_PROFILE', 'core')
os.environ.setdefault('OPENGLCONTEXT_BACKEND', 'glfw')
os.environ['OPENGLCONTEXT_RENDERER'] = 'pbr'
os.environ.setdefault('OPENGLCONTEXT_DISABLE_FPS_DISPLAY', '1')
os.environ['OPENGLCONTEXT_SHADOWS'] = '1'
os.environ['OPENGLCONTEXT_SHADOW_CASCADES'] = '1'
# A frame time measured against the display's refresh would measure the display.
os.environ['OPENGLCONTEXT_NO_VSYNC'] = '1'

import numpy as np
from OpenGL.GL import glFinish
from vrml.nodepath import NodePath
from vrml.vrml97 import nodepath as vrml_nodepath

from OpenGLContext import testingcontext
from OpenGLContext.passes import levelchoice, shadowmixin
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph import lod as lod_module
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.testing.glcontext import gl_available
from OpenGLContext.testing.plugin import NO_CONTEXT_STATUS
from OpenGLContext.passes.shadowplan import ShadowPlanner

try:
    import glfw
except ImportError:                 # the harness drives GLFW's event loop itself
    glfw = None

OBJECTS = int(sys.argv[1]) if len(sys.argv) > 1 else 200
FRAMES = int(sys.argv[2]) if len(sys.argv) > 2 else 90
CAMERA = sys.argv[3] if len(sys.argv) > 3 else 'still'

#: Frames rendered before the clock is read, so a compiled shader, a warmed
#: driver and a settled cascade count are not what is being measured.
WARMUP = 20


def _tetra(scale):
    """A handful of triangles: the scene is about object count, not geometry."""
    corners = [(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)]
    faces = [(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)]
    pos, nrm, idx = [], [], []
    for face in faces:
        base = len(pos)
        points = [np.array(corners[c], 'f') * scale for c in face]
        normal = np.cross(points[1] - points[0], points[2] - points[0])
        normal = normal / (np.linalg.norm(normal) or 1.0)
        for point in points:
            pos.append(point)
            nrm.append(normal)
        idx += [base, base + 1, base + 2]
    return np.array(pos, 'f'), np.array(nrm, 'f'), np.array(idx, np.uint32)


def main():
    counts = {'matrices': 0, 'walks': 0, 'derivations': 0, 'choices': 0}

    _matrix = vrml_nodepath._NodePath.transformMatrix  # noqa: SLF001 counts world-matrix queries; pyvrml97 keeps no count of them

    def counted_matrix(self, *args, **named):
        counts['matrices'] += 1
        return _matrix(self, *args, **named)

    vrml_nodepath._NodePath.transformMatrix = counted_matrix  # noqa: SLF001 counts world-matrix queries; pyvrml97 keeps no count of them

    _walk = NodePath.__getitem__

    def counted_walk(self, index):
        counts['walks'] += 1
        return _walk(self, index)

    NodePath.__getitem__ = counted_walk

    _derive = ShadowPlanner._casterGeometryBatch  # noqa: SLF001 counts caster derivations; the shadow pass keeps no count of them

    def counted_derive(records):
        counts['derivations'] += len(records)
        return _derive(records)

    ShadowPlanner._casterGeometryBatch = staticmethod(counted_derive)  # noqa: SLF001 counts caster derivations; the shadow pass keeps no count of them

    _seen = levelchoice.LevelColumns.levels_seen

    def counted_seen(self, *args, **named):
        # one call per viewer a frame, whether the native loop or array expressions answer it
        counts['choices'] += 1
        return _seen(self, *args, **named)

    levelchoice.LevelColumns.levels_seen = counted_seen

    material = PhysicalMaterial(baseColor=(0.6, 0.55, 0.5), metallic=0.0,
                           roughness=0.6)
    # One chain of levels, shared by every object: what is being measured is
    # what a frame costs per *object*, and geometry shared between them is how
    # a real world of repeated content is built.
    levels = [basenodes.Shape(
        geometry=PBRMesh(positions=p, normals=n, indices=i),
        appearance=basenodes.Appearance(material=material))
        for p, n, i in (_tetra(0.30), _tetra(0.29), _tetra(0.28))]

    Base = testingcontext.getInteractive()
    drawn = []
    columns = int(np.ceil(np.sqrt(OBJECTS)))

    class Harness(Base):
        def SwapBuffers(self):
            """Stop the clock before the swap, with the GPU caught up.

            A swap blocks until the compositor wants another frame, so timing
            across it measures the wait rather than the work.
            """
            glFinish()
            drawn.append(time.perf_counter())
            return super(Harness, self).SwapBuffers()

        def OnInit(self):
            kids = []
            for index in range(OBJECTS):
                across = (index % columns) - columns / 2.0
                down = (index // columns) - columns / 2.0
                kids.append(basenodes.Transform(
                    translation=(across * 0.9, down * 0.9, -columns * 0.7),
                    children=[lod_module.ScreenCoverageLOD(
                        level=list(levels), radius=0.5,
                        screenCoverage=[0.02, 0.005, 0.0])]))
            self.sg = basenodes.sceneGraph(children=[
                basenodes.Transform(children=kids),
                basenodes.DirectionalLight(direction=(-.3, -.4, -1.),
                                           intensity=1.4)])

    context = Harness()
    context.deferRedraw = True

    platform = context.getViewPlatform()
    timings = []
    measured = 0
    for frame in range(FRAMES):
        glfw.poll_events()
        if CAMERA == 'moving':
            platform.setPosition((0.0, 0.0, frame * 0.01))
        del drawn[:]
        if frame == WARMUP:
            counts.update(matrices=0, walks=0, derivations=0, choices=0)
            measured = 0
        start = time.perf_counter()
        context.OnDraw(force=1)
        if not drawn:
            continue                # nothing swapped, so nothing was drawn
        if frame >= WARMUP:
            timings.append((drawn[-1] - start) * 1000.0)
            measured += 1

    ordered = sorted(timings)
    median = ordered[len(ordered) // 2] if ordered else 0.0
    mean = sum(ordered) / len(ordered) if ordered else 0.0
    per = float(max(measured, 1))
    print(json.dumps({
        'objects': OBJECTS, 'camera': CAMERA, 'frames': measured,
        'median_ms': round(median, 4), 'mean_ms': round(mean, 4),
        'world_matrices': round(counts['matrices'] / per, 2),
        'path_walks': round(counts['walks'] / per, 2),
        'caster_derivations': round(counts['derivations'] / per, 2),
        'level_choices': round(counts['choices'] / per, 3),
    }))
    sys.stdout.flush()              # os._exit skips buffer flushing
    os._exit(0)


if __name__ == '__main__':
    # Exit 3 is "this machine cannot render", which the test skips on. Any
    # other failure is the harness's, and ends with its traceback.
    if glfw is None or not gl_available():
        sys.stderr.write('NOGL no GLFW window with a GL context can be made here\n')
        os._exit(NO_CONTEXT_STATUS)
    main()
