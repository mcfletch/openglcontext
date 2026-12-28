"""The captures a light-probe grid kept fresh asks of a WebGPU or Vulkan pass: the targets they are drawn into and read
from.

:class:`~OpenGLContext.passes.probegridstate.ProbeGridState` asks :meth:`ProbeCaptures.request` for a capture from a
point. Each frame the pass draws the faces :meth:`ProbeCaptures.due` names into the :class:`FaceTarget` of each, a cube
of six :data:`~OpenGLContext.passes.probegridbake.SIZE` square faces, as a device pass draws the cube of a generated
texture. After the sixth, the light and the depth of the faces are copied into one texture, which
:meth:`ProbeCaptures.collect` reads in the next frame and gives to the request, as
:func:`~OpenGLContext.passes.mirrorprobecapture.serve` gives the GL pass's. The pass draws the faces; this module holds
no scene.
"""
from __future__ import annotations

import time
from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.backends.common import pipelines
from OpenGLContext.backends.common.renderpasses import begin_pass
from OpenGLContext.passes import probegridbake
from OpenGLContext.passes.mirrorprobecapture import BRIGHTEST, ProbeRequest
from OpenGLContext.passes.device.shadowlayers import inside_frusta
from OpenGLContext.passes.zoneprobes import DepthCapture
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Device, Frame, Pipeline, ShaderStages, Texture, TextureBinding, TextureFormat,
    TextureUsage,
)
from OpenGLContext.render.state import PipelineState
from OpenGLContext.scenegraph import boundingvolume
from OpenGLContext.windowsystem.devicewindow import DEPTH_FORMAT

__all__ = ['COLOR_FORMAT', 'FaceTarget', 'ProbeCaptures', 'shapes_in_view', 'supported']

#: The linear light a face is drawn in.
COLOR_FORMAT = TextureFormat.RGBA16_FLOAT
#: The light and depth of the faces as they are read back.
_PACKED_FORMAT = TextureFormat.RGBA32_FLOAT
#: Which of a box's eight corners take its high end along x, y and z.
_CORNERS = np.array([(x, y, z) for x in (False, True) for y in (False, True) for z in (False, True)])
_PACK_GROUP = (BindingLayout(0, BindingKind.TEXTURE_ARRAY, ShaderStages.FRAGMENT),
               BindingLayout(2, BindingKind.DEPTH_TEXTURE, ShaderStages.FRAGMENT))


def supported(device: Device) -> bool:
    """Whether ``device`` reads a depth texture texel by texel, which a capture's distances are read by."""
    return bool(device.depth_texel_reads)


def shapes_in_view(shapes: Sequence[tuple[Any, Any]], mode: Any, views: Sequence[Any], projection: Any) -> np.ndarray:
    """Which of ``shapes``, ``(shape, path)`` pairs, each of ``views`` sees through ``projection``: ``(len(views),
    len(shapes))``.

    A shape with no bounding box (``mode`` is what its volume is asked with) is seen by every view.
    """
    corners = np.zeros((len(shapes), 8, 3))
    unbounded = np.zeros(len(shapes), dtype=bool)
    for index, (shape, path) in enumerate(shapes):
        try:
            points = np.asarray(shape.boundingVolume(mode).getPoints(), dtype=np.float64)
        except (AttributeError, boundingvolume.UnboundedObject):
            unbounded[index] = True
            continue
        placed = np.c_[points[:, :3], np.ones(len(points))] @ np.asarray(path.transformMatrix(), dtype=np.float64)
        low, high = placed[:, :3].min(axis=0), placed[:, :3].max(axis=0)
        corners[index] = np.where(_CORNERS, high, low)
    seen = inside_frusta(corners, views, [projection] * len(views))
    return np.asarray(seen | unbounded[None, :])


class _Cube:
    """The six faces of one capture: their light in an array, a depth buffer each, and the texture both are read back
    from.
    """

    def __init__(self, device: Device, size: int) -> None:
        self.size = size
        self.color = device.create_texture(size, size, COLOR_FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED,
                                           layers=6)
        self.depths = [device.create_texture(size, size, DEPTH_FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED)
                       for _face in range(6)]
        self.packed = device.create_texture(size, 6 * size, _PACKED_FORMAT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        self.groups: list[Any] = []


class FaceTarget(NamedTuple):
    """One face of a capture, as the target of a plan: :attr:`color` is drawn at the face's layer and :attr:`depth` is
    its own.
    """

    captures: 'ProbeCaptures'
    held: '_Pending'
    color: Texture
    depth: Texture

    def record(self, frame: Frame) -> None:
        """After the sixth face: copy the faces' light and depth to where they are read back from."""
        self.captures._pack(frame, self.held)  # noqa: SLF001 a face of the holder's own capture


class _Pending:
    """One request on its way: the faces it has been given, and the targets it is drawn into."""

    def __init__(self, request: ProbeRequest, cube: _Cube) -> None:
        self.request = request
        self.cube = cube
        #: The planes of the projection the faces are drawn with, which its depths are read by.
        self.planes = (0.1, 1000.0)
        self.exposure = 1.0
        #: Whether the frame that draws its sixth face has been recorded.
        self.packed = False


class ProbeCaptures:
    """The captures asked of one device's pass and not yet answered."""

    def __init__(self, device: Device) -> None:
        self.device = device
        self._pending: list[_Pending] = []
        self._free: list[_Cube] = []
        self._pipeline: Optional[Pipeline] = None

    @property
    def waiting(self) -> int:
        """How many captures have been asked for and not answered."""
        return len(self._pending)

    def request(self, centre: Any, faces_per_serve: int = 6, glow_cutoff: float = 0.0) -> ProbeRequest:
        """A capture from ``centre``, drawn ``faces_per_serve`` faces a frame; its faces and depth are set when it has
        been read.
        """
        made = ProbeRequest((float(centre[0]), float(centre[1]), float(centre[2])), probegridbake.SIZE,
                            wants_depth=True,
                            faces_per_serve=max(1, int(faces_per_serve)), glow_cutoff=glow_cutoff)
        cube = self._free.pop() if self._free else _Cube(self.device, probegridbake.SIZE)
        self._pending.append(_Pending(made, cube))
        return made

    def due(self, limit: int) -> list[tuple[ProbeRequest, list[tuple[int, FaceTarget]]]]:
        """The first ``limit`` requests with faces still to draw, each with this frame's ``(face, target)``."""
        found = []
        for held in [each for each in self._pending if each.request.drawn < 6][:max(1, limit)]:
            start = held.request.drawn
            stop = min(6, start + held.request.faces_per_serve)
            found.append((held.request, [(face, FaceTarget(self, held, held.cube.color, held.cube.depths[face]))
                                         for face in range(start, stop)]))
        return found

    def drawn(self, request: ProbeRequest, faces: int, planes: tuple[float, float], exposure: float,
              seconds: float) -> None:
        """Say the pass has planned ``faces`` more of ``request``, in ``seconds``, with the near and far ``planes`` and
        the ``exposure`` its light is written with."""
        held = next(each for each in self._pending if each.request is request)
        held.planes, held.exposure = planes, max(exposure, 1e-6)
        request.drawn += faces
        request.seconds += seconds

    def collect(self) -> list[ProbeRequest]:
        """Answer the requests whose faces a frame since submitted has copied; those answered."""
        done = [held for held in self._pending if held.packed]
        for held in done:
            began = time.perf_counter()
            size = held.cube.size
            read = np.asarray(self.device.read_texture(held.cube.packed), dtype=np.float32).reshape(6, size, size, 4)
            request = held.request
            radiance = read[..., :3] / held.exposure
            request.faces = np.clip(np.nan_to_num(radiance, nan=0.0, posinf=BRIGHTEST, neginf=0.0), 0.0, BRIGHTEST)
            request.depth = DepthCapture(held.planes[0], held.planes[1], list(read[..., 3]))
            request.seconds += time.perf_counter() - began
            self._pending.remove(held)
            self._free.append(held.cube)
        return [held.request for held in done]

    def _pack(self, frame: Frame, held: _Pending) -> None:
        cube = held.cube
        if self._pipeline is None:
            self._pipeline = self.device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(self.device, 'generated', vertex='face_vertex',
                                                              fragment='probe_pack_fragment'),
                bind_groups=(_PACK_GROUP,), color_format=_PACKED_FORMAT))
        if not cube.groups:
            cube.groups = [
                self.device.create_bind_group(
                    self._pipeline, 0, [TextureBinding(0, cube.color), TextureBinding(2, depth)]
                )
                for depth in cube.depths
            ]
        size = cube.size
        for face, group in enumerate(cube.groups):
            # The rectangle is counted from the target's lower left, and face 0 is at the top.
            with begin_pass(frame, cube.packed, None, clear=None, rect=(0, (5 - face) * size, size, size)) as encoder:
                encoder.set_pipeline(self._pipeline)
                encoder.set_bind_group(0, group)
                encoder.draw(3, 1, face)
        held.packed = True
