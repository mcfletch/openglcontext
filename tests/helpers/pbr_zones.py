"""What more than one test module takes from ``tests/unit/passes/test_pbr_zones.py``."""

import numpy as np
from typing import ClassVar

from OpenGLContext.passes.zonepass import ZonesMixin
from OpenGLContext.scenegraph.basenodes import Zone, ZoneEnvironment


class FakePath(list):
    """A node path: the nodes from the root, and the world matrix at its end."""

    def __init__(self, nodes, matrix):
        super().__init__(nodes)
        self.matrix = matrix
        self.broken = False

    def transformMatrix(self):
        return self.matrix


class FakeShader:
    def __init__(self):
        self.zones, self.masks = [], []

    def set_zones(self, pack=None, program=None):  # noqa: ARG002 the signature of PBRShaderProgram.set_zones
        self.zones.append(pack)

    def set_lights_off(self, mask=0, program=None):  # noqa: ARG002 the signature of SceneShaderProgram.set_lights_off
        self.masks.append(mask)


class Box:
    """A bounding volume of eight corners about the origin.

    One object for each size, as a node's cached volume is one object until
    its bounds change.
    """

    _made: ClassVar[dict[float, 'Box']] = {}

    def __new__(cls, half):
        found = cls._made.get(half)
        if found is None:
            found = cls._made[half] = super().__new__(cls)
            found.half = half
        return found

    def getPoints(self):
        h = self.half
        return np.array([(x, y, z, 1.0) for x in (-h, h) for y in (-h, h)
                         for z in (-h, h)])


class ZonedPass(ZonesMixin):
    """The mixin on its own, with what it reads from a real pass stubbed in."""

    def __init__(self, zones):
        self.paths = {Zone: [FakePath([zone], matrix) for zone, matrix in zones]}
        self.shader_program = FakeShader()
        self.activeFrame = None
        self.boundLights = []


def at(x, y=0.0, z=0.0):
    matrix = np.identity(4)
    matrix[3, :3] = (x, y, z)
    return matrix


class ImageProbe:
    """A probe that takes an upload into any layer it has."""

    arrayed, ready, lost, prefilter = True, True, 0, None

    def __init__(self):
        self.layers, self.uploads = 1, []

    def grow(self, layers):
        self.layers = layers

    def upload_light(self, _light, layer):
        self.uploads.append(layer)
        return True


class CaptureProbe(ImageProbe):
    """A probe arrays of captures go into; ``takes`` says whether it takes one."""

    ENV_SIZE = 4

    def __init__(self, takes=True):
        super().__init__()
        self.takes, self.convolved = takes, []

    def convolve(self, _cube, layer, _size=None):
        self.convolved.append(layer)
        return self.takes


class CaptureTarget:
    """Where the faces go, and whether each stretch of them ended a whole cube."""

    size = 4
    #: A cube texture object, of which the pass reads the GL name.
    cube = type('Cube', (), {'id': 1})()

    def __init__(self):
        self.begun, self.ended = 0, []

    def begin(self):
        self.begun += 1

    def face(self, face):
        pass

    def end(self, whole):
        self.ended.append(whole)

    def release(self):
        self.released = True


class CapturingPass(ZonedPass):
    """A pass with one capturing room, drawing its captures into nothing."""

    def __init__(self, probe, draw=None):
        self.room = Zone(size=(10, 10, 10), settings=[ZoneEnvironment(capture=True)])
        super().__init__([(self.room, at(0))])
        self._ibl_probe = probe
        self.zoneStage.captureTarget = CaptureTarget()
        self.activeFrame = type('Frame', (), {'view': None, 'camera': None,
                                              'modelView': at(50)})()
        self.drawn = draw or (lambda _records: None)
        self.shader_program = type('Program', (), {
            'use': lambda _self, lit=True: None,  # noqa: ARG005 the signature of the shader program's use
            'set_hdr_output': lambda _self, _on: None})()

    def frameGather(self):
        return None

    def applyViewFrame(self, frame, gl=True):
        pass

    def renderSet(self, _matrix, gathered=None, among=None):  # noqa: ARG002 the signature of the pass's renderSet
        return []

    def layerMask(self, gathered, frame=None):  # noqa: ARG002 the signature of the pass's layerMask
        return None

    def currentBackground(self):
        return None

    def setupViewLighting(self, view, lighting, fitted=True):
        pass

    def shaderRenderOpaque(self, records, id_map=None):  # noqa: ARG002 the signature of the pass's shaderRenderOpaque
        self.drawn(records)

    def clearPlanarReflection(self):
        pass

    def frames(self, count):
        """Draw ``count`` frames' shares of the captures, asking for the room's layer."""
        lighting = ('full', self._ibl_probe)
        for _frame in range(count):
            self.renderZoneProbes([], lighting)
            self.zoneProbeLayer(self.placeZones()[0])
