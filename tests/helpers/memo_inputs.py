"""What more than one test module takes from ``tests/unit/scenegraph/test_memo_inputs.py``."""

import numpy as np

from OpenGLContext.scenegraph.pbrmesh import PBRMesh


def _mesh(offset=0.0):
    return PBRMesh(
        positions=np.array([(0, 0, 0), (1, 0, 0), (1, 1, 0)], 'f') + offset,
        normals=np.array([(0, 0, 1)] * 3, 'f'),
        texcoords=np.array([(0, 0), (1, 0), (1, 1)], 'f'),
        indices=np.array([0, 1, 2], np.uint32))
