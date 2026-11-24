"""View frustum modeling as series of clipping planes

The Frustum object itself is only responsible for
extracting the clipping planes from an OpenGL model-view
matrix.  The bulk of the frustum-culling algorithm is
implemented in the bounding volume objects found in the
OpenGLContext.scenegraph.boundingvolume module.

Based on code from:
    http://www.markmorley.com/opengl/frustumculling.html
"""

from typing import Any

import numpy as np

from vrml import fieldtypes, node, protofunctions
from OpenGLContext.arrays import *
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render.compat import MatrixStack
import logging

log = logging.getLogger(__name__)


def viewingMatrix(projection: Any = None, model: Any = None) -> Any:
    """Calculate the total viewing matrix from given data

    projection -- the projection matrix, if not provided
        the current fixed-function projection matrix is used.
    model -- the model-view matrix, if not provided
        the current fixed-function model-view matrix is used.

    Note:
        Unless there is a valid projection and model-view
        matrix, the function will raise a RuntimeError
    """
    if projection is None:
        projection = render_compat.current().get_matrix(MatrixStack.PROJECTION, double=False)
    if model is None:
        model = render_compat.current().get_matrix(MatrixStack.MODELVIEW, double=False)
    # hmm, this will likely fail on 64-bit platforms :(
    if projection is None or model is None:
        log.warning(
            """A NULL matrix was returned for the current matrices: proj=%s modelView=%s""",
            projection,
            model,
        )
        if projection is not None:
            return projection
        if model is not None:
            return model
        return identity(4, "d")
    return dot(model, projection)


def boxes_outside(centres: Any, halves: Any, matrices: Any, planes: Any) -> Any:
    """Which boxes lie wholly behind one of ``planes``, as an ``(N,)`` bool array.

    Box ``i`` is ``centres[i]`` plus or minus ``halves[i]`` along each axis of
    its own space, placed by the row-vector ``matrices[i]`` (a point ``p``
    lands at ``p @ M``). ``centres`` and ``halves`` may be one ``(3,)`` box for
    every matrix. ``matrices`` of None says the boxes are already in the space
    of the planes. ``planes`` are ``(a, b, c, d)`` rows with the kept side where
    ``a*x + b*y + c*z + d >= 0``.

    The decision is the one testing the eight corners makes: a box is outside
    when every corner is behind some plane. Each plane is carried into each
    box's own space instead (``M @ plane``, one product of the stacked rows),
    where the corner furthest in front of it is the centre's distance plus
    the half-extents along the absolute normal.
    """
    if matrices is None:
        planes = np.asarray(planes, 'd')
        normals = planes[:, :3].T
        nearest = (np.reshape(centres, (-1, 3)) @ normals + planes[:, 3]
                   + np.reshape(halves, (-1, 3)) @ np.abs(normals))
        return (nearest < 0).any(axis=1)
    matrices = np.asarray(matrices)
    planes = np.asarray(planes, matrices.dtype)
    count = len(matrices)
    local = (matrices.reshape(-1, 4) @ planes.T).reshape(count, 4, -1)
    normals = local[:, :3, :]
    centres = np.asarray(centres).reshape(-1, 3, 1)
    halves = np.asarray(halves).reshape(-1, 3, 1)
    nearest = ((normals * centres).sum(axis=1) + local[:, 3, :]
               + (np.abs(normals) * halves).sum(axis=1))
    return (nearest < 0).any(axis=1)


def place_boxes(centres: Any, halves: Any, matrices: Any) -> tuple[Any, Any]:
    """Boxes carried into the space of ``matrices``, as ``(centres, axes)`` for :func:`placed_boxes_outside`

    The arguments are those of :func:`boxes_outside`. ``centres`` is ``(N, 3)``, the
    centre of each box where its matrix puts it; ``axes`` is ``(N, 3, 3)``, row ``k`` the
    half-extent along the box's ``k``-th axis as that matrix turns it. A scene's boxes are
    placed once and tested against each frame's planes.
    """
    matrices = np.asarray(matrices)
    upper = matrices[:, :3, :3]
    local = np.reshape(centres, (-1, 3))
    placed = np.einsum('ni,nij->nj', local, upper) + matrices[:, 3, :3]
    axes = np.reshape(halves, (-1, 3, 1)) * upper
    return placed, axes


def placed_boxes_outside(placed: Any, planes: Any) -> Any:
    """Which boxes of :func:`place_boxes` lie wholly behind one of ``planes``, as an ``(N,)`` bool array

    The answer :func:`boxes_outside` gives for the same boxes and planes. The corner of a
    box furthest in front of a plane is the centre's distance plus the reach of its three
    axes along the plane's normal, which is one product of the stacked axes with the normals.
    """
    centres, axes = placed
    planes = np.asarray(planes, centres.dtype)
    normals = planes[:, :3].T
    reach = np.abs(axes.reshape(-1, 3) @ normals).reshape(len(centres), 3, -1).sum(axis=1)
    return ((centres @ normals + planes[:, 3] + reach) < 0).any(axis=1)


class Frustum(node.Node):
    """Holder for frustum specification for intersection tests

    Note:
        the Frustum can include an arbitrary number of
        clipping planes, though the most common usage
        is to define 6 clipping planes from the OpenGL
        model-view matrices.
    """

    ARRAY_TYPE = "f"
    planes = fieldtypes.MFVec4f("planes", 1, [])
    normalized = fieldtypes.SFBool("normalized", 0, 1)

    @classmethod
    def fromViewingMatrix(cls, matrix: Any = None,
                          normalize: int = 1) -> 'Frustum':
        """Extract and calculate frustum clipping planes from OpenGL

        The default initializer allows you to create
        Frustum objects with arbitrary clipping planes,
        while this alternate initializer provides
        automatic clipping-plane extraction from the
        model-view matrix.

        matrix -- the combined model-view matrix
        normalize -- whether to normalize the plane equations
            to allow for sphere bounding-volumes and use of
            distance equations for LOD-style operations.
        """
        if matrix is None:
            matrix = viewingMatrix()
        clip = ravel(matrix)
        frustum = zeros((6, 4), cls.ARRAY_TYPE)
        # right
        frustum[0][0] = clip[3] - clip[0]
        frustum[0][1] = clip[7] - clip[4]
        frustum[0][2] = clip[11] - clip[8]
        frustum[0][3] = clip[15] - clip[12]
        # left
        frustum[1][0] = clip[3] + clip[0]
        frustum[1][1] = clip[7] + clip[4]
        frustum[1][2] = clip[11] + clip[8]
        frustum[1][3] = clip[15] + clip[12]
        # bottom
        frustum[2][0] = clip[3] + clip[1]
        frustum[2][1] = clip[7] + clip[5]
        frustum[2][2] = clip[11] + clip[9]
        frustum[2][3] = clip[15] + clip[13]
        # top
        frustum[3][0] = clip[3] - clip[1]
        frustum[3][1] = clip[7] - clip[5]
        frustum[3][2] = clip[11] - clip[9]
        frustum[3][3] = clip[15] - clip[13]
        # far
        frustum[4][0] = clip[3] - clip[2]
        frustum[4][1] = clip[7] - clip[6]
        frustum[4][2] = clip[11] - clip[10]
        frustum[4][3] = clip[15] - clip[14]
        # near
        frustum[5][0] = clip[3] + clip[2]
        frustum[5][1] = clip[7] + clip[6]
        frustum[5][2] = clip[11] + clip[10]
        frustum[5][3] = clip[15] + clip[14]
        if normalize:
            frustum = cls.normalize(frustum)
        return cls(planes=frustum, normalized=normalize)

    @classmethod
    def normalize(cls, frustum: Any) -> Any:
        """Normalize clipping plane equations"""
        magnitude = sqrt(
            frustum[:, 0] * frustum[:, 0]
            + frustum[:, 1] * frustum[:, 1]
            + frustum[:, 2] * frustum[:, 2]
        )
        # eliminate any planes which have 0-length vectors,
        # those planes can't be used for excluding anything anyway...
        frustum = compress(magnitude, frustum, 0)
        magnitude = compress(magnitude, magnitude, 0)
        magnitude = reshape(magnitude.astype(cls.ARRAY_TYPE), (len(frustum), 1))
        return frustum / magnitude
