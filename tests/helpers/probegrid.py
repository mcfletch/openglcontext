"""What more than one test module takes from ``tests/unit/passes/test_probegrid.py``."""

import numpy as np

from OpenGLContext.passes import probegrid
from OpenGLContext.scenegraph import imagebasedlight


def sphere(count=400, seed=11):
    rng = np.random.default_rng(seed)
    points = rng.normal(size=(count, 3))
    return points / np.linalg.norm(points, axis=1, keepdims=True)


def wall_grid():
    """Two probes either side of a wall at x = 0: left sees red, right sees blue, each with a distance record."""
    grid = probegrid.ProbeLayout((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (2, 1, 1))
    stored = np.zeros((2, 9, 3))
    stored[0, 0] = probegrid.DC_SCALE * np.array([1.0, 0.0, 0.0])
    stored[1, 0] = probegrid.DC_SCALE * np.array([0.0, 0.0, 1.0])
    # probe 0 at x = -1 sees the wall 1 m toward +x; probe 1 at x = +1 sees it 1 m toward -x; open elsewhere.
    tiles = []
    for toward in ((1.0, 0.0, 0.0), (-1.0, 0.0, 0.0)):
        cube = np.empty((6, 24, 24))
        axis = np.asarray(toward)
        for face in range(6):
            d = imagebasedlight.face_directions(face, 24)
            facing = d @ axis
            cube[face] = np.where(facing > 0.2, 1.0 / np.maximum(facing, 1e-6), 40.0)
        tiles.append(probegrid.visibility_tile(probegrid.project_visibility(cube)))
    return grid, stored, np.stack(tiles)
