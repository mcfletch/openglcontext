"""Transmissive surfaces on WebGPU: which draws are glass, and the backdrop they refract.

``KHR_materials_transmission`` and ``KHR_materials_volume`` draw a surface from the opaque picture
of the frame read at the refracted point.  The GL pass copies the colour buffer after its opaque
shapes into a mip-mapped texture (:class:`~OpenGLContext.passes.transmission.TransmissionBuffer`)
and draws the glass over it, back to front.  This module works out which draws are glass under each
of the GL pass's three modes (:func:`route`) and makes the backdrop on a device (:class:`Backdrop`).
The shading is in ``shaders/slang/pbr_lit.slang``.
"""
from __future__ import annotations

import math
from typing import Any, NamedTuple, Optional

from OpenGLContext.passes import webgpuscene
from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.render import slang
from OpenGLContext.render.state import PipelineState
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Device, Frame, Pipeline, SamplerBinding, ShaderStages, Texture, TextureBinding,
    TextureFormat, TextureUsage,
)

__all__ = ['BACKDROP_FORMAT', 'HDR_BACKDROP_FORMAT', 'Backdrop', 'Routing', 'backdrop_format', 'glass_bytes', 'levels_of',
           'route']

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
    """The glass half of a ``Mapping`` block, from a material's factors (``pbrpass._material_factors``) and its transmission."""
    return webgpuscene.pack_glass(
        transmission, factors['ior'], factors['thickness'], factors['dispersion'],
        factors['attenuation_color'], factors['attenuation_distance'])


def backdrop_format(picture: TextureFormat) -> TextureFormat:
    """The format of the backdrop copied from a picture of the format ``picture``: half floats where it is."""
    return HDR_BACKDROP_FORMAT if picture in (TextureFormat.RGBA16_FLOAT, TextureFormat.RGBA32_FLOAT) else BACKDROP_FORMAT


def levels_of(width: int, height: int) -> int:
    """The mip levels of a backdrop of ``width`` by ``height``, as the GL buffer counts them: down to one texel on the longer side."""
    return max(1, int(math.floor(math.log2(max(width, height, 1)))) + 1)


class Backdrop:
    """The opaque picture of a frame as a mip-mapped texture, one for each size and format of target.

    ``format`` is :data:`BACKDROP_FORMAT` for a frame drawn for the display and :data:`HDR_BACKDROP_FORMAT` for one
    drawn as linear HDR (:func:`backdrop_format`).
    """

    #: The picture read, and for a level the sampler that reads it.
    GROUP = (BindingLayout(0, BindingKind.TEXTURE, ShaderStages.FRAGMENT), BindingLayout(1, BindingKind.SAMPLER, ShaderStages.FRAGMENT))

    def __init__(self, device: Device, width: int, height: int, format: TextureFormat = BACKDROP_FORMAT) -> None:
        self.device = device
        self.size = (width, height)
        self.format = format
        self.sampler = device.create_sampler(filter='linear', wrap='clamp')
        self.texture = device.create_texture(
            width, height, format,
            TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC,
            mip_levels=levels_of(width, height))
        self._pipelines: dict[str, Pipeline] = {}
        self._groups: dict[tuple, Any] = {}

    def pipeline(self, entry: str) -> Pipeline:
        if entry not in self._pipelines:
            self._pipelines[entry] = self.device.create_pipeline(pipelines.description(
                PipelineState(), program=slang.module_program(self.device, 'transmission', vertex='screen_vertex', fragment=entry),
                bind_groups=(self.GROUP[:1] if entry == 'copy_fragment' else self.GROUP,), color_format=self.format))
        return self._pipelines[entry]

    def record(self, frame: Frame, scene: Texture) -> None:
        """Copy ``scene``, which is this backdrop's size, into level 0 and make the levels under it.

        A level is one bilinear read of the level above at the middle of each of its texels, as a GPU
        blit makes it: the 2 by 2 average where the level above has even sides.
        """
        for level in range(self.texture.mip_levels):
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
