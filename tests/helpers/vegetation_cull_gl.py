"""What more than one test module takes from ``tests/unit/world/test_vegetation_cull_gl.py``."""

import numpy as np
import types
from OpenGL import GL as gl
from PIL import Image

from OpenGLContext.frustum import Frustum
from OpenGLContext.loaders.tiles3d.frustum import look_at, perspective
from OpenGLContext.passes.instancing import morton_order
from OpenGLContext.scenegraph.vegetation.billboards import InstancedBillboards
from OpenGLContext.scenegraph.vegetation.clumps import InstancedClumps


SIZE = (160, 100)


def _mode(toward=(0.0, 1.7, -1.0)):
    """A pass's mode for a camera at head height: its matrices and the frustum it holds."""
    view = look_at((0.0, 1.7, 0.0), toward, (0.0, 1.0, 0.0))
    lens = perspective(0.9, SIZE[0] / SIZE[1], 0.1, 200.0)
    matrix, projection = view.T.astype('f4'), lens.T.astype('f4')
    held = Frustum.fromViewingMatrix(np.asarray(matrix, 'd') @ np.asarray(projection, 'd'),
                                     normalize=1)
    return types.SimpleNamespace(matrix=matrix, projection=projection, frustum=held,
                                 shadow_pass=False, visible=True)


def field(count=3000, radius=45.0, seed=3):
    rng = np.random.default_rng(seed)
    angle = rng.uniform(0.0, 2.0 * np.pi, count)
    away = radius * np.sqrt(rng.uniform(0.04, 1.0, count))
    points = np.stack([away * np.cos(angle), np.zeros(count), away * np.sin(angle)], 1).astype('f4')
    order = np.asarray(morton_order(points))
    return (points[order], rng.uniform(0.0, 6.28, count).astype('f4')[order],
            rng.uniform(0.8, 1.6, count).astype('f4')[order])


def _clumps(cull):
    blade = np.array([[-0.2, 0, 0], [0.2, 0, 0], [0.0, 1, 0]], 'f4')
    normals = np.tile(np.array([0, 0, 1], 'f4'), (3, 1))
    node = InstancedClumps(blade, normals, np.array([[0, 0], [1, 0], [0.5, 1]], 'f4'),
                           np.array([0, 1, 2], np.uint32),
                           Image.new('RGBA', (4, 4), (40, 160, 40, 255)), cull=cull)
    node.update_instances(*field())
    return node


def cards(cull, tmp_path):
    picture = tmp_path / 'card.png'
    Image.new('RGBA', (4, 4), (40, 160, 40, 255)).save(picture)
    return InstancedBillboards(*field(), str(picture), cull=cull)


def _picture(node, mode):
    gl.glViewport(0, 0, *SIZE)
    gl.glClearColor(0.1, 0.1, 0.2, 1.0)
    gl.glClear(gl.GL_COLOR_BUFFER_BIT | gl.GL_DEPTH_BUFFER_BIT)
    node.render(mode)
    gl.glFinish()
    assert gl.glGetError() == gl.GL_NO_ERROR
    data = gl.glReadPixels(0, 0, *SIZE, gl.GL_RGBA, gl.GL_UNSIGNED_BYTE)
    return np.frombuffer(data, np.uint8).reshape(SIZE[1], SIZE[0], 4)
