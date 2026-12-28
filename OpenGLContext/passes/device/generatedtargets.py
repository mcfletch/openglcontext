"""GeneratedCubeMapTexture and RenderedTexture on a render device: the scene drawn into a cube or a picture on the
device.

:mod:`OpenGLContext.passes.generatedtextures` describes the textures for GL.  A ``GeneratedCubeMapTexture`` is the scene
drawn into the six faces of a cube from the local origin of the shape wearing it; a ``RenderedTexture`` the scene, or
its own ``scene``, drawn into a picture from its ``viewpoint`` or the camera's.  A shape that wears one asks for it each
frame it is drawn (:class:`~OpenGLContext.passes.generatedtextures.GeneratedSchedule`), and the frame after draws it
before anything else, leaving out the shapes that wear it.  The pass plans each drawing as the plan of a part
(:mod:`~OpenGLContext.passes.device.frameparts`) through a :class:`FixedCamera` and encodes it into the targets made
here.
"""
from __future__ import annotations

import logging
import math
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.device import glassdraws, oittargets
from OpenGLContext.backends.common import pipelines
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Device, Frame, Pipeline, SamplerBinding, ShaderStages, Texture, TextureBinding,
    TextureFormat, TextureUsage,
)

log = logging.getLogger(__name__)

__all__ = ['CubeTarget', 'FixedCamera', 'PictureTarget', 'capture_cameras', 'depth_range', 'wears']

_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC

#: The depth of a picture is read as a grey picture of 16-bit floats, which a sampler filters.
DEPTH_PICTURE_FORMAT = TextureFormat.RGBA16_FLOAT


class FixedCamera:
    """A camera that is a pair of matrices: ``view`` (world to eye) and ``projection``, both row-vector as the engine
    keeps them.
    """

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
    """The cube a ``GeneratedCubeMapTexture`` is drawn into, a face at a time, and the depth buffer they share.

    The cube has a mip chain down to one texel, made after the six faces are drawn (:meth:`record`): each level of a
    face is the bilinear read of the one above it, as ``glGenerateMipmap`` makes the GL cube's.
    """

    #: The level above, as the layers of a 2D array, and the sampler that reads it.
    GROUP = (BindingLayout(0, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT),
             BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT))

    def __init__(self, device: Device, size: int, depth_format: TextureFormat,
                 color_format: TextureFormat = TextureFormat.RGBA8_UNORM) -> None:
        self.size = size
        self.device = device
        self.color = device.create_texture(size, size, color_format, _USAGE, layers=6, cube=True,
                                           mip_levels=glassdraws.levels_of(size, size))
        self.depth = device.create_texture(size, size, depth_format, TextureUsage.RENDER)
        self._sampler = device.create_sampler(filter='linear', wrap='clamp')
        self._pipeline: Optional[Pipeline] = None
        self._groups: dict[int, Any] = {}
        self._oit: Optional[oittargets.Targets] = None

    def oit_targets(self) -> oittargets.Targets:
        """The targets the weighted surfaces of a face are drawn into, of the face's size, made when first asked for."""
        if self._oit is None:
            self._oit = oittargets.Targets(self.device, self.size, self.size)
        return self._oit

    def record(self, frame: Frame) -> None:
        """Make the levels under level 0 of every face, after the six faces have been drawn."""
        if self.color.mip_levels < 2:
            return
        if self._pipeline is None:
            self._pipeline = self.device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(self.device, 'generated', vertex='face_vertex',
                                                              fragment='face_downsample_fragment'),
                bind_groups=(self.GROUP,), color_format=self.color.format))
        for level in range(1, self.color.mip_levels):
            group = self._groups.get(level)
            if group is None:
                group = self._groups[level] = self.device.create_bind_group(self._pipeline, 0, [
                    TextureBinding(0, self.color, levels=(level - 1, 1)), SamplerBinding(1, self._sampler)])
            for face in range(6):
                with frame.render_pass(self.color, None, color_level=level, color_layer=face) as encoder:
                    encoder.set_pipeline(self._pipeline)
                    encoder.set_bind_group(0, group)
                    encoder.draw(3, 1, face)


class PictureTarget:
    """The picture a ``RenderedTexture`` is drawn into, its depth buffer, and the mip-mapped copy that is read.

    The copy is made after the drawing, level 0 from the picture and each level the bilinear read of the one above it
    (:class:`~OpenGLContext.passes.device.glassdraws.Backdrop`).  With ``depth_map`` the texture that is read is the
    depth buffer as a grey picture (near is dark, far is white) with no mip levels, which is what GL's depth texture is.
    """

    def __init__(self, device: Device, width: int, height: int, depth_format: TextureFormat,
                 color_format: TextureFormat = TextureFormat.RGBA8_UNORM) -> None:
        self.size = (width, height)
        self.device = device
        self.color = device.create_texture(width, height, color_format, _USAGE)
        self.depth = device.create_texture(width, height, depth_format, TextureUsage.RENDER | TextureUsage.SAMPLED)
        self.copy = glassdraws.Backdrop(device, width, height)
        #: Whether the picture that is read is the depth's, which the node's ``depthMap`` says.
        self.depth_map = False
        #: Whether the picture has been drawn, so that its depth buffer holds a drawing's depth, and whether the grey
        #: picture is made from it.
        self.drawn = False
        self._grey_made = False
        self._grey: Optional[Texture] = None
        self._pipeline: Optional[Pipeline] = None
        self._group: Any = None
        self._oit: Optional[oittargets.Targets] = None

    def oit_targets(self) -> oittargets.Targets:
        """The targets the weighted surfaces of the picture are drawn into, of its size, made when first asked for."""
        if self._oit is None:
            self._oit = oittargets.Targets(self.device, *self.size)
        return self._oit

    def grey(self) -> Texture:
        """The depth as a picture, made when it is first read."""
        if self._grey is None:
            self._grey = self.device.create_texture(self.size[0], self.size[1], DEPTH_PICTURE_FORMAT, _USAGE)
        return self._grey

    @property
    def texture(self) -> Texture:
        """The picture as shaders read it: the colour with its mip levels, or the depth's grey picture."""
        return self.grey() if self.depth_map else self.copy.texture

    def record(self, frame: Frame) -> None:
        """Make the readable copy and its levels from the picture, and the depth's picture where it is read, after the
        picture has been drawn.
        """
        self.copy.record(frame, self.color)
        self.drawn = True
        self._grey_made = False
        self.refresh(frame)

    def refresh(self, frame: Frame) -> None:
        """Make the depth's grey picture from the depth buffer, where the picture is read as the depth and the picture
        has not got it.

        A picture that is not drawn again (``update`` of ``NONE``) keeps its depth buffer, so a ``depthMap`` set after
        its last drawing is read as the depth that drawing made.
        """
        if not self.depth_map or not self.drawn or self._grey_made:
            return
        self._grey_made = True
        if not self.device.depth_texel_reads:
            # The depth cannot be read texel by texel here, so the picture is all far.
            log.warning('%s cannot read a depth texture: a RenderedTexture with depthMap reads as all far',
                        self.device.description)
            with frame.render_pass(self.grey(), None, clear=(1.0, 1.0, 1.0, 1.0)):
                pass
            return
        if self._pipeline is None:
            self._pipeline = self.device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(self.device, 'generated', vertex='screen_vertex',
                                                              fragment='depth_fragment'),
                bind_groups=((BindingLayout(2, BindingKind.DEPTH_TEXTURE, ShaderStages.FRAGMENT),),),
                color_format=DEPTH_PICTURE_FORMAT))
            self._group = self.device.create_bind_group(self._pipeline, 0, [TextureBinding(2, self.depth)])
        with frame.render_pass(self.grey(), None) as encoder:
            encoder.set_pipeline(self._pipeline)
            encoder.set_bind_group(0, self._group)
            encoder.draw(3)


def wears(shape: Any, texture: Any) -> bool:
    """Whether ``shape``'s appearance wears ``texture``, itself or as a layer of its ``MultiTexture``."""
    from OpenGLContext.passes.generatedtextures import wears as gl_wears  # noqa: PLC0415 the GL module reads GL's names

    return bool(gl_wears(shape, texture))


class CaptureCamera(NamedTuple):
    """One drawing of a generated texture: its camera, the size of its target and which face of a cube it fills (None
    for a picture).
    """

    camera: FixedCamera
    size: tuple[int, int]
    face: Optional[int]


def depth_range(platform: Any) -> tuple[float, float]:
    """The near and far planes a generated texture is drawn with: the camera's, held to a near of 0.05 and a far of
    twice the near.
    """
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
    is made with the first row of its target at the bottom of the picture (``Part.clip`` of ``flipped``), as GL's
    targets are, so that the texture is read as the GL one is.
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
