"""What more than one test module takes from ``tests/unit/passes/test_zone_layers.py``."""

import numpy as np

from OpenGLContext.scenegraph.basenodes import Zone
from OpenGLContext.scenegraph.zone import placed_zones


def translated(x, y=0.0, z=0.0):
    matrix = np.identity(4)
    matrix[3, :3] = (x, y, z)
    return matrix


def place(*pairs):
    """Zones placed from ``(zone, (x, y, z))`` pairs."""
    return placed_zones([(zone, translated(*where)) for zone, where in pairs])


def room(size=10.0, blend=0.0, priority=0, **settings):
    return Zone(size=(size, size, size), blend=blend, priority=priority,
                settings=list(settings.values()))
