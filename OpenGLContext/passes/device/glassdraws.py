"""Transmissive surfaces on a render device: which draws are glass, and the backdrop they refract.

``KHR_materials_transmission`` and ``KHR_materials_volume`` draw a surface from the opaque picture
of the frame read at the refracted point.  The GL pass copies the colour buffer after its opaque
shapes into a mip-mapped texture (:class:`~OpenGLContext.passes.transmission.TransmissionBuffer`)
and draws the glass over it, back to front.  This module works out which draws are glass under each
of the GL pass's three modes (:func:`route`) and makes the backdrop on a device (:class:`Backdrop`).
The shading is in ``shaders/slang/pbr_lit.slang``.

Beside the backdrop are the back faces of the glass (:class:`BackFaces`): the glass draws of the frame
(:func:`back_face_draws`) are drawn once more with their front faces culled, writing the eye-space point
of the nearest back face at each pixel.  A glass draw that reads them (:func:`measures`) is drawn with the
smaller of its declared ``KHR_materials_volume`` thickness and the distance from its fragment to that point
(:func:`measured_thickness`), as the GL pass measures it against its depth texture
(:mod:`~OpenGLContext.passes.transmission`).  A frame with no glass, or with glass in the ``blend`` mode,
draws no back faces.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from typing import Any, NamedTuple, Optional

from OpenGLContext.passes.device import scattertargets, framescene
from OpenGLContext.backends.common import pipelines
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Device, Frame, Pipeline, SamplerBinding, ShaderStages, Texture, TextureBinding,
    TextureFormat, TextureUsage,
)

__all__ = ['BACKDROP_FORMAT', 'HDR_BACKDROP_FORMAT', 'BackFaces', 'Backdrop', 'Routing', 'back_face_draws',
           'back_face_point',
           'backdrop_format', 'glass_bytes', 'levels_of', 'measured_thickness', 'measures', 'route']

#: The backdrop of a frame drawn for the display is 8 bits a channel, as the GL pass's is.
BACKDROP_FORMAT = TextureFormat.RGBA8_UNORM
#: The backdrop of a frame drawn as linear HDR for the bloom composite, which holds light past 1.
HDR_BACKDROP_FORMAT = TextureFormat.RGBA16_FLOAT
#: The opacity under which the blended stand-in for glass does not go.
GLASS_MIN_OPACITY = 0.08


class Routing(NamedTuple):
    """How a draw is drawn under a transmission mode.

    ``glass`` is whether it is drawn in the glass step, after the opaque draws and, in ``full``, over
    the backdrop; ``blended`` whether it blends; ``opacity`` the opacity that replaces the material's
    (None to keep it); ``transmission`` the factor the shader refracts by.
    """

    glass: bool
    blended: bool
    opacity: Optional[float]
    transmission: float


def route(transmission: float, mode: str, blended: bool) -> Routing:
    """Where a draw of a ``transmission`` factor goes under ``mode`` (``full``, ``blend`` or ``off``).

    A draw that blends already is drawn with the blended ones and transmits nothing, whatever the
    mode.  With the mode ``off`` a transmissive draw is solid.  In ``blend``, which stands in where the
    copy of the frame costs too much, it is a blended surface of opacity ``1 - transmission``, not
    under 0.08 so that its highlights stay.
    """
    if transmission <= 0.0 or mode == 'off' or blended:
        return Routing(False, blended, None, 0.0)
    if mode == 'blend':
        return Routing(True, True, max(1.0 - transmission, GLASS_MIN_OPACITY), 0.0)
    return Routing(True, False, None, transmission)


def glass_bytes(factors: dict, transmission: float) -> bytes:
    """The glass half of a ``Mapping`` block, from a material's factors (``pbrpass._material_factors``) and its
    transmission.
    """
    return framescene.pack_glass(
        transmission, factors['ior'], factors['thickness'], factors['dispersion'],
        factors['attenuation_color'], factors['attenuation_distance'])


def backdrop_format(picture: TextureFormat) -> TextureFormat:
    """The format of the backdrop copied from a picture of the format ``picture``: half floats where it is."""
    return HDR_BACKDROP_FORMAT if picture in (TextureFormat.RGBA16_FLOAT,
                                              TextureFormat.RGBA32_FLOAT) else BACKDROP_FORMAT


def levels_of(width: int, height: int) -> int:
    """The mip levels of a backdrop of ``width`` by ``height``, as the GL buffer counts them: down to one texel on the
    longer side.
    """
    return max(1, int(math.floor(math.log2(max(width, height, 1)))) + 1)


def back_face_draws(draws: Iterable[Any]) -> list[Any]:
    """The draws of ``draws`` whose back faces the glass measures its thickness against: the triangles of glass.

    Lines, points and a polygon drawn as its edges have no volume, and a draw that ``ClipPlanes`` clip is clipped in its
    fragment stage, which the back-face pipeline does not run; its glass is measured against what is behind it, or
    keeps its declared thickness.
    """
    return [draw for draw in draws
            if draw.glass and draw.kind == 'mesh' and draw.wire is None and not draw.clipped]


def measures(draw: Any) -> bool:
    """Whether ``draw`` reads the back faces of the frame's glass and is drawn with its measured thickness.

    Glass does, where it is drawn in a colour pass.  The back faces take the binding of the scatter buffer
    (``_lit_frame.slang``'s ``scatter_buffer``), so glass whose material scatters light beneath its surface reads that
    buffer there and keeps its declared thickness.
    """
    return bool(draw.glass and not draw.scatters and not draw.blended and not draw.pick)


def back_face_point(texel: Sequence[float]) -> Optional[tuple[float, float, float]]:
    """The eye-space point a texel of :class:`BackFaces` records, None for one no back face was drawn over."""
    if float(texel[3]) <= 0.0:
        return None
    return float(texel[0]), float(texel[1]), float(texel[2])


def measured_thickness(declared: float, fragment: Sequence[float], texel: Sequence[float],
                       front_facing: bool = True) -> float:
    """The thickness a glass fragment at ``fragment`` (eye space) over the texel ``texel`` of :class:`BackFaces` is
    drawn with.

    :func:`~OpenGLContext.passes.transmission.measured_thickness`'s rule, which ``_lit_environment.slang``'s
    ``measured_thickness`` repeats.
    """
    from OpenGLContext.passes import transmission  # noqa: PLC0415 the GL pass's module imports GL

    return transmission.measured_thickness(declared, fragment, back_face_point(texel), front_facing)


class BackFaces(scattertargets.ScatterTargets):
    """The eye-space point of the nearest back face of the frame's glass at each pixel, 1 in alpha where one was drawn.

    The target is the scatter buffer's format and has a depth buffer of its own, which keeps the nearest face; the lit
    shader reads it in the scatter buffer's binding (:func:`measures`).
    """

    #: What the target is cleared to: no back face.
    CLEAR = (0.0, 0.0, 0.0, 0.0)


class Backdrop:
    """The opaque picture of a frame as a mip-mapped texture, one for each size and format of target.

    ``format`` is :data:`BACKDROP_FORMAT` for a frame drawn for the display and :data:`HDR_BACKDROP_FORMAT` for one
    drawn as linear HDR (:func:`backdrop_format`).
    """

    #: The picture read, and for a level the sampler that reads it.
    GROUP = (BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT),
             BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT))

    def __init__(self, device: Device, width: int, height: int, format: TextureFormat = BACKDROP_FORMAT) -> None:
        self.device = device
        self.size = (width, height)
        self.format = format
        self.sampler = device.create_sampler(filter='linear', wrap='clamp')
        self.texture = device.create_texture(
            width, height, format,
            TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
            mip_levels=levels_of(width, height))
        #: Whether the device makes the levels under the picture; each is a draw where it does not.
        self.generates = device.generates_mipmaps
        self._pipelines: dict[str, Pipeline] = {}
        self._groups: dict[tuple, Any] = {}

    def pipeline(self, entry: str) -> Pipeline:
        if entry not in self._pipelines:
            self._pipelines[entry] = self.device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(self.device, 'transmission', vertex='screen_vertex',
                                                              fragment=entry),
                bind_groups=(self.GROUP[:1] if entry == 'copy_fragment' else self.GROUP,), color_format=self.format))
        return self._pipelines[entry]

    def copy_to(self, frame: Frame, source: Texture, target: Texture) -> None:
        """Write ``source`` over ``target``, which is of this backdrop's size and format."""
        pipeline = self.pipeline('copy_fragment')
        key = ('copy_to', source)
        group = self._groups.get(key)
        if group is None:
            group = self._groups[key] = self.device.create_bind_group(pipeline, 0, [TextureBinding(0, source)])
        with frame.render_pass(target, None) as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, group)
            encoder.draw(3)

    def record(self, frame: Frame, scene: Texture) -> None:
        """Copy ``scene``, which is this backdrop's size, into level 0 and make the levels under it.

        A level is one bilinear read of the level above at the middle of each of its texels, as a GPU blit makes it: the
        2 by 2 average where the level above has even sides.  The blits of a device that makes mip levels are one step
        of the frame, and the draws that make the same levels on one that does not a pass each.
        """
        for level in range(1 if self.generates else self.texture.mip_levels):
            entry = 'copy_fragment' if level == 0 else 'downsample_fragment'
            pipeline = self.pipeline(entry)
            key = (entry, level, scene)
            group = self._groups.get(key)
            if group is None:
                bindings = ([TextureBinding(0, scene)] if level == 0
                            else [TextureBinding(0, self.texture, levels=(level - 1, 1)),
                                  SamplerBinding(1, self.sampler)])
                group = self._groups[key] = self.device.create_bind_group(pipeline, 0, bindings)
            with frame.render_pass(self.texture, None, color_level=level) as encoder:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, group)
                encoder.draw(3)
        if self.generates:
            frame.generate_mipmaps(self.texture)
