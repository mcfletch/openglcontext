"""What more than one test module takes from ``tests/unit/context/test_viewpoint_transition.py``."""

import numpy as np

from OpenGLContext import quaternion


class Path(tuple):
    def transformMatrix(self):
        return np.identity(4)

    def quaternion(self):
        return quaternion.fromXYZR(0, 1, 0, 0)
