"""What more than one test module takes from ``tests/unit/passes/test_probegrid_frame.py``."""

import numpy as np

from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph.basenodes import Appearance
from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


SIZE = (64, 64)


def terracotta():
    """A fired-clay surface: a warm base colour, no metal, a rough finish."""
    return Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.45, 0.28), metallic=0.0, roughness=0.8))


def grid(colour, **named):
    """A 2 by 2 by 2 box of probes around the origin, every probe lit by ``colour`` from everywhere."""
    node = LightProbeGrid(center=(0, 0, 0), size=(8, 8, 8), resolution=(2, 2, 2), **named)
    stored = np.zeros((8, 9, 3), 'f4')
    stored[:, 0] = np.asarray(colour) * probegrid.DC_SCALE
    node.set_probes(stored)
    return node


def centre(image):
    return image[28:36, 28:36].reshape(-1, 3).mean(axis=0)


def copper():
    """Polished copper: it has no diffuse light, so what shows on it is the environment's reflection."""
    return Appearance(material=PhysicalMaterial(baseColor=(0.95, 0.64, 0.54), metallic=1.0, roughness=0.3))
