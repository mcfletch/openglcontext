"""GeneratedCubeMapTexture and RenderedTexture on WebGPU: the scene drawn into a cube or a picture on the device.

:mod:`OpenGLContext.passes.generatedtextures` describes the textures for GL.  A ``GeneratedCubeMapTexture`` is the scene
drawn into the six faces of a cube from the local origin of the shape wearing it; a ``RenderedTexture`` the scene, or its own
``scene``, drawn into a picture from its ``viewpoint`` or the camera's.  A shape that wears one asks for it each frame it is
drawn (:class:`~OpenGLContext.passes.generatedtextures.GeneratedSchedule`), and the frame after draws it before anything
else, leaving out the shapes that wear it.  The pass plans each drawing as the plan of a part
(:mod:`~OpenGLContext.passes.webgpuparts`) through a :class:`FixedCamera` and encodes it into the targets made here.
"""
from __future__ import annotations

import math
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import shadowmath, webgpuglass
from OpenGLContext.renderapi import rhi

__all__ = ['CubeTarget', 'FixedCamera', 'PictureTarget', 'capture_cameras', 'depth_range', 'wears']

_USAGE = rhi.TextureUsage.RENDER | rhi.TextureUsage.SAMPLED


class FixedCamera:
    """A camera that is a pair of matrices: ``view`` (world to eye) and ``projection``, both row-vector as the engine keeps them."""

    def __init__(self, view: Any, projection: Any) -> None:
        self.view = np.asarray(view, dtype=np.float64)
        self.projection = np.asarray(projection, dtype=np.float64)

    def viewMatrix(self, trim: Optional[float] = None) -> np.ndarray:  # noqa: N802 the view platform's interface
        """The projection."""
        return self.projection

    def modelMatrix(self) -> np.ndarray:  # noqa: N802 the view platform's interface
        """World to eye."""
        return self.view


class CubeTarget:
    """The cube a ``GeneratedCubeMapTexture`` is drawn into, a face at a time, and the depth buffer they share."""

    def __init__(self, device: rhi.Device, size: int, depth_format: str, color_format: str = 'rgba8unorm') -> None:
        self.size = size
        self.color = device.create_texture(size, size, color_format, _USAGE, layers=6, cube=True)
        self.depth = device.create_texture(size, size, depth_format, rhi.TextureUsage.RENDER)


class PictureTarget:
    """The picture a ``RenderedTexture`` is drawn into, its depth buffer, and the mip-mapped copy that is read.

    The copy is made after the drawing, level 0 from the picture and each level the bilinear read of the one above it
    (:class:`~OpenGLContext.passes.webgpuglass.Backdrop`).
    """

    def __init__(self, device: rhi.Device, width: int, height: int, depth_format: str, color_format: str = 'rgba8unorm') -> None:
        self.size = (width, height)
        self.color = device.create_texture(width, height, color_format, _USAGE)
        self.depth = device.create_texture(width, height, depth_format, rhi.TextureUsage.RENDER)
        self.copy = webgpuglass.Backdrop(device, width, height)

    @property
    def texture(self) -> rhi.Texture:
        """The picture as shaders read it, with its mip levels."""
        return self.copy.texture

    def record(self, frame: rhi.Frame) -> None:
        """Make the readable copy and its levels from the picture, after the picture has been drawn."""
        self.copy.record(frame, self.color)


def wears(shape: Any, texture: Any) -> bool:
    """Whether ``shape``'s appearance wears ``texture``, itself or as a layer of its ``MultiTexture``."""
    from OpenGLContext.passes.generatedtextures import wears as gl_wears  # noqa: PLC0415 the GL module reads GL's names

    return bool(gl_wears(shape, texture))


class CaptureCamera(NamedTuple):
    """One drawing of a generated texture: its camera, the size of its target and which face of a cube it fills (None for a picture)."""

    camera: FixedCamera
    size: tuple[int, int]
    face: Optional[int]


def depth_range(platform: Any) -> tuple[float, float]:
    """The near and far planes a generated texture is drawn with: the camera's, held to a near of 0.05 and a far of twice the near."""
    try:
        _fovy, _aspect, near, far = platform.frustum
        return max(float(near), 0.05), max(float(far), float(near) * 2.0)
    except (AttributeError, TypeError, ValueError):
        return 0.1, 1000.0


def capture_cameras(node: Any, paths: list[Any], platform: Any, viewpoint_matrix: Any = None) -> list[CaptureCamera]:
    """The drawings ``node`` is made of: six faces of a cube from where its shape stands, or one picture.

    ``paths`` are the paths of the shapes that wear it, the first of which is where a cube is drawn from.  A picture is
    drawn from ``viewpoint_matrix``, the camera of the node's ``viewpoint`` as a
    :class:`~OpenGLContext.multiview.viewpoints.SceneCamera`, or where that is None through ``platform``.  Each drawing
    is made with the first row of its target at the bottom of the picture (``Part.clip`` of ``flipped``), as GL's targets
    are, so that the texture is read as the GL one is.
    """
    from OpenGLContext.passes.generatedtextures import capture_centre  # noqa: PLC0415 the GL module reads GL's names
    from vrml.x3d import nodes as x3d  # noqa: PLC0415 kept with its use

    near, far = depth_range(platform)
    if isinstance(node, x3d.GeneratedCubeMapTexture):
        size = max(1, int(node.size))
        centre = capture_centre(paths[0])
        projection = shadowmath.cube_projection(near, far)
        return [CaptureCamera(FixedCamera(shadowmath.cube_face_view(centre, face), projection), (size, size), face)
                for face in range(6)]
    width, height = max(1, int(node.width)), max(1, int(node.height))
    aspect = width / height
    if viewpoint_matrix is not None:
        camera = viewpoint_matrix
        view = shadowmath.look_at_matrix(camera.position, camera.forward, camera.up)
        projection = shadowmath.perspective_matrix(camera.fov, aspect, near, far)
        return [CaptureCamera(FixedCamera(view, projection), (width, height), None)]
    try:
        fovy = math.radians(float(platform.frustum[0]))
    except (AttributeError, TypeError, ValueError, IndexError):
        fovy = math.pi / 4
    return [CaptureCamera(FixedCamera(platform.modelMatrix(), shadowmath.perspective_matrix(fovy, aspect, near, far)),
                          (width, height), None)]
