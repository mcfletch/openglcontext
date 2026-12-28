"""What more than one test module takes from ``tests/unit/tooling/test_mirrors_demo.py``."""

import numpy as np

from OpenGLContext.scenegraph.shape import Shape


def placed(node, matrix=None, out=None):
    """Every shape under ``node`` with its world matrix, as draw records."""
    out = [] if out is None else out
    matrix = np.identity(4) if matrix is None else matrix
    local = getattr(node, 'localMatrices', None)
    if local is not None:
        forward = local().data[0]
        if forward is not None:
            matrix = np.asarray(forward, 'd') @ matrix
    if isinstance(node, Shape):
        out.append(((False,), None, matrix, None, (), node))
    for child in getattr(node, 'children', None) or []:
        placed(child, matrix, out)
    return out
