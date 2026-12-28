"""KHR_materials_transmission support: backdrop capture + capability selection.

Transmission (glass) needs the opaque scene as a texture the transmissive shader
can sample at the refracted screen position. After the opaque geometry is drawn,
:class:`TransmissionBuffer` copies the view's rectangle of the colour buffer --
one view's tile where a window shows several -- into a mipmapped texture
(the mip chain gives roughness-blurred / frosted transmission), which the PBR
fragment shader reads on unit :data:`TransmissionBuffer.UNIT`.

Beside the backdrop is the depth of the transmissive shapes' back faces: the
glass is drawn once more before it is lit, with its front faces culled, into a
depth texture of the backdrop's size. A glass fragment reads the nearest back
face behind it there and is drawn with the smaller of its material's declared
KHR_materials_volume thickness and its distance to that face
(:func:`measured_thickness`): the wall of a closed thin shell, the depth of a
solid, and the declared thickness where nothing behind the fragment was recorded.

The full path costs a full-screen copy + mipmap generation per frame, so on a
software rasteriser (or by request) we fall back to a cheap alpha-blend
approximation instead -- see :func:`resolve_mode`.
"""
from __future__ import annotations

import numpy as np
import math
from collections.abc import Iterable, Sequence
from typing import Any, Optional

from OpenGLContext import renderoptions
from OpenGLContext.render import resources, targets
from OpenGLContext.render.device import (
    DepthOps, FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureTarget,
    TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.render.targets import RenderPass, RenderTarget
from OpenGLContext.strictfailures import release_or_log

# Transmission backdrop sampler unit, within the 16-unit budget;
# see the unit map in pbrpass.PBR_UNITS. Sits just above the material maps.
TRANSMISSION_UNIT = 12
#: The unit the back faces' depth is bound on. The PBR program reads it through the
#: lightmap's sampler, pointed here for a glass draw that samples no lightmap
#: (:func:`~OpenGLContext.passes.pbrpass.transmission_depth_slot_free`), so it adds no
#: sampler to a fragment stage the other parts fill.
TRANSMISSION_DEPTH_UNIT = 43

_SOFTWARE = ('llvmpipe', 'softpipe', 'swrast', 'software')

#: The formats of a backdrop that keeps light past 1: a frame drawn as linear HDR for the
#: bloom composite is copied into one of these, a frame drawn for the display into 8 bits.
FLOAT_FORMATS = frozenset({TextureFormat.RGB16_FLOAT, TextureFormat.RGBA16_FLOAT})


def resolve_mode(renderer: str = '', requested: str = '') -> str:
    """Choose the transmission path: 'full', 'blend', or 'off'.

    ``requested`` is ``ContextDefinition.transmission``; 'auto' or empty falls
    back to ``OPENGLCONTEXT_TRANSMISSION`` and then to the renderer, which is
    full on real GPUs and blend on a software rasteriser.
    """
    env = (requested or '').strip().lower()
    if env in ('', 'auto'):
        env = renderoptions.env_text_once('OPENGLCONTEXT_TRANSMISSION').lower()
    if env in ('off', 'none', '0'):
        return 'off'
    if env in ('blend', 'fake'):
        return 'blend'
    if env in ('full', 'on', '1'):
        return 'full'
    r = (renderer or '').lower()
    if any(s in r for s in _SOFTWARE):
        return 'blend'
    return 'full'


def eye_point_from_depth(projection: Any, uv: Sequence[float], depth: float) -> np.ndarray:
    """The eye-space point at ``uv`` (0 to 1 across the view) whose window depth is ``depth``

    ``projection`` is the row-vector projection the depth was drawn with, as the
    engine holds it, a perspective or orthographic one, jittered or not.
    ``pbr.frag``'s ``eyePointAtDepth`` is the same arithmetic.
    """
    p = np.asarray(projection, dtype=float)
    x, y = float(uv[0]) * 2.0 - 1.0, float(uv[1]) * 2.0 - 1.0
    zn = float(depth) * 2.0 - 1.0
    z = (p[3][2] - zn * p[3][3]) / (zn * p[2][3] - p[2][2])
    w = p[2][3] * z + p[3][3]
    return np.array([(x * w - p[2][0] * z - p[3][0]) / p[0][0],
                     (y * w - p[2][1] * z - p[3][1]) / p[1][1],
                     z])


def measured_thickness(declared: float, fragment: Sequence[float], back: Optional[Sequence[float]],
                       front_facing: bool = True) -> float:
    """The thickness a glass fragment at ``fragment`` (eye space) is drawn with

    ``back`` is the nearest back face recorded at the fragment's pixel, or None
    where none was. The distance to it where it is behind the fragment and less
    than ``declared``; else ``declared``. A back-facing fragment is a surface the
    pass recorded itself, and keeps ``declared``. ``pbr.frag``'s
    ``measuredThickness`` is the same rule.
    """
    if back is None or not front_facing or float(back[2]) >= float(fragment[2]):
        return float(declared)
    return float(min(float(declared), float(np.linalg.norm(np.subtract(back, fragment)))))


def back_face_geometry(shape: Any, shape_class: type) -> Optional[Any]:
    """The geometry of ``shape`` if the back-face pass can draw it, else None

    The pass draws a geometry's positions with the depth program
    (``depthDraw``), so a geometry that draws with a program of its own, or has
    no depth draw, leaves its glass at the declared thickness. ``shape_class``
    is :class:`~OpenGLContext.scenegraph.shape.Shape`, passed in because the
    scenegraph imports the passes.
    """
    if not isinstance(shape, shape_class):
        return None
    drawn: Any = shape
    if drawn.shadowOnly or not drawn.objectsReady:
        return None
    geometry = drawn.geometry
    if (not geometry or not callable(getattr(geometry, 'depthDraw', None))
            or getattr(geometry, 'drawsOwnProgram', False)):
        return None
    return geometry


class TransmissionBuffer(object):
    """The opaque backdrop for transmission, and the transmissive shapes' back faces

    ``tex`` is a mipmapped colour texture of the backdrop; ``depth`` the depth of
    the nearest back face at each texel, which ``measured`` says the frame drew.
    """

    UNIT = TRANSMISSION_UNIT
    DEPTH_UNIT = TRANSMISSION_DEPTH_UNIT

    def __init__(self) -> None:
        self.tex: Optional[TextureObject] = None
        self.depth: Optional[TextureObject] = None
        self.depth_target: Optional[RenderTarget] = None
        #: Whether ``depth`` holds the back faces of the glass drawn since the last capture.
        self.measured = False
        self.w = 0
        self.h = 0
        self.levels = 1
        self.hdr = False

    def ensure_size(self, w: int, h: int, hdr: bool = False) -> bool:
        """Allocate the texture at ``w`` by ``h``, of half floats where ``hdr`` (a frame drawn as linear HDR), else 8
        bits a channel.
        """
        w, h, hdr = max(1, int(w)), max(1, int(h)), bool(hdr)
        if self.tex is not None and (w, h, hdr) == (self.w, self.h, self.hdr):
            return True
        self.release()
        self.w, self.h, self.hdr = w, h, hdr
        self.levels = max(1, int(math.floor(math.log2(max(w, h)))) + 1)
        self.tex = resources.create_texture(TextureDescription(
            w, h, TextureFormat.RGB16_FLOAT if hdr else TextureFormat.RGB8_UNORM,
            TextureUsage.SAMPLED | TextureUsage.COPY_DST,
            mip_levels=self.levels))
        self.tex.set_sampling(SamplerDescription(
            FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.LINEAR,
            WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
        self.tex.unbind()
        self.depth = resources.create_texture(TextureDescription(
            w, h, TextureFormat.DEPTH32_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
        self.depth.set_sampling(SamplerDescription(
            FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
            WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
        self.depth.unbind()
        self.depth_target = targets.create_target([], TextureTarget(self.depth), 'transmission back faces')
        return True

    def capture(self, x: int = 0, y: int = 0) -> None:
        """Copy the read framebuffer's *colour* attachment into the texture + mips.

        The copy is the texture's size, with its lower-left corner at ``(x, y)``
        in the framebuffer: the rectangle of the view being drawn, since the
        shader addresses the backdrop by where a point falls in that view.

        Explicitly reads colour attachment 0, or the buffer holding the frame
        where the target is the window: under MRT the current read buffer may
        be the object-id attachment, and copying that would capture pick ids as the
        transmission backdrop. The caller's read buffer is saved and
        restored. The copy assumes a linear (non-sRGB) colour FBO, so the
        backdrop is sampled and refracted in the same space the shader shades in.
        """
        if self.tex is None:
            return                      # nothing sized yet, so nothing to copy into
        targets.current_target().copy_color(self.tex, int(x), int(y), self.w, self.h)
        self.tex.generate_mipmaps()
        self.tex.unbind()
        self.measured = False

    def begin_back_faces(self) -> RenderPass:
        """Begin a pass on the back faces' depth, cleared to the far plane, over the whole of it

        Ending the pass puts the caller's target and viewport back. What it draws is
        what :attr:`measured` then says the texture holds.
        """
        assert self.depth_target is not None, 'a backdrop is sized before its back faces are drawn'
        self.measured = True
        return self.depth_target.begin([], DepthOps(clear=1.0), viewport=(0, 0, self.w, self.h))

    def bind(self) -> None:
        """Put the backdrop on :attr:`UNIT` and the back faces' depth on :attr:`DEPTH_UNIT`"""
        if self.tex is None:
            return                      # nothing sized yet, so nothing to bind
        self.tex.bind(self.UNIT)
        if self.depth is not None:
            self.depth.bind(self.DEPTH_UNIT)
        resources.select_texture_unit(0)

    @property
    def max_lod(self) -> float:
        return float(self.levels - 1)

    def release(self) -> None:
        """Delete the backdrop, the back faces' depth and its target; a failure to delete one is not raised"""
        for owned in (self.depth_target, self.depth, self.tex):
            if owned is not None:
                release_or_log('a transmission backdrop object', owned.delete)
        self.tex = self.depth = self.depth_target = None
        self.measured = False


class TransmissionBackdrops(object):
    """A pass's backdrops, one for each size of view it draws glass in.

    A backdrop is exactly the size of the view it was captured from, and the
    views of one window can differ in size, so each size keeps its own texture
    rather than one being reallocated for every view of every frame. Views of
    one size share a backdrop, each capturing into it before its own glass is
    drawn.
    """

    def __init__(self) -> None:
        self.buffers: dict[tuple[int, int], TransmissionBuffer] = {}

    def for_view(self, width: int, height: int,
                 sizes: Iterable[tuple[int, int]] = (), hdr: bool = False) -> TransmissionBuffer:
        """The backdrop for a view ``width`` by ``height``, of half floats where ``hdr``, allocated if it is new.

        ``sizes`` are the sizes of every view in the frame; a backdrop of any
        other size belongs to a layout that is gone, and is released.
        """
        key = (max(1, int(width)), max(1, int(height)))
        keep = {(max(1, int(w)), max(1, int(h))) for w, h in sizes} | {key}
        for stale in [size for size in self.buffers if size not in keep]:
            self.buffers.pop(stale).release()
        buffer = self.buffers.get(key)
        if buffer is None:
            buffer = self.buffers[key] = TransmissionBuffer()
        buffer.ensure_size(*key, hdr=hdr)
        return buffer

    def release(self) -> None:
        """Release every backdrop."""
        buffers, self.buffers = self.buffers, {}
        for buffer in buffers.values():
            buffer.release()
