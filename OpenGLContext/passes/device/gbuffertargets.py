"""The G-buffer on a render device: the targets of a pass that draws the frame's opaque lit surfaces again and keeps
what they are made of.

The GL lit pass writes the G-buffer of :mod:`OpenGLContext.passes.gbuffer` as it shades. A WebGPU colour pass is the
pass of every pipeline of a frame (terrain, vegetation, particles, text, lines), and a pipeline's targets must match its
pass, so the lit pass is left as it is and :class:`DevicePass` draws the opaque ``mesh`` draws a second time into the
targets of :class:`GBufferTextures`, through the entries ``fragment_gbuffer`` and ``fragment_instanced_gbuffer`` of
``shaders/slang/pbr_lit.slang``. The pass tests depth for equality against the depth the colour passes left, held
read-only, so a pixel no opaque lit draw owns keeps surface class 0.

A frame whose shadows are traced (Vulkan, ``shadowing.method='rays'``) draws no such pass: its depth prepass writes
depth alone, and the lit pass writes these attachments beside the frame's colour, through ``fragment_lit_gbuffer`` and
``fragment_instanced_lit_gbuffer`` (:data:`LIT_ENTRY`), in a render pass of :data:`LIT_ATTACHMENTS` colour attachments.

Terrain and the vegetation meshes and clumps, which draw with shaders of their own, are drawn in the pass too, through
the ``*_gbuffer`` fragment entries of ``shaders/slang/terrain.slang`` and ``vegetation.slang`` (``NodeDraw.gbuffer``),
which write what ``_layer_gbuffer.slang`` holds: class 1, the normal, roughness 0.9, no metal and the ambient light
times the exposure, as the GL layers' ``_layer_gbuffer_inc.glsl`` does. Vegetation cards write none.

The attachments are those of the GL G-buffer without the motion (a device frame has none of its own): 32 bytes a sample,
the 32 a device guarantees. The object id, which the GL attachment 1 holds where no G-buffer is written, is the pick
pass's own here.

=====  =========  ====================================================================================================
index  format     holds
=====  =========  ====================================================================================================
0      RGBA8      the diffuse colour: the factor that multiplies the irradiance in front of the surface in its ambient
                  light (base colour, less the metal share, occlusion, coat attenuation, less translucency)
1      RG16F      the view-space shading normal, octahedral (``passes/normalcoding.py``)
2      RGBA8      roughness, metallic, surface class / 255, base colour luminance
3      RGBA16F    the image-based diffuse light the surface reflects and passes, before ambient occlusion, and in
                  alpha that light over the part of it from in front, or, below 0, the share of it stored in the scene
                  (a lightmap, a light grid, a probe grid), which traced bounce light leaves
4      RGBA16F    the image-based specular light it reflects, before occlusion, and in alpha the luminance of the
                  environment's irradiance on the surface
5      RGBA8      what the specular lobe multiplies the radiance arriving along the reflection by
=====  =========  ====================================================================================================
"""
from __future__ import annotations

from typing import Optional

from OpenGLContext.render.device import CompareFunction, DepthState, Device, Texture, TextureFormat, TextureUsage

__all__ = ['FORMATS', 'BYTES_PER_SAMPLE', 'ENTRY', 'INSTANCED_ENTRY', 'CONSTANTS', 'TRACED_CONSTANTS', 'DEPTH',
           'LIT_ENTRY', 'LIT_INSTANCED_ENTRY',
           'LIT_TRACED_CONSTANTS', 'CUTOUT_ENTRY', 'CUTOUT_INSTANCED_ENTRY', 'LIT_ATTACHMENTS', 'GBufferTextures',
           'unsupported_reason', 'lit_unsupported_reason']

#: The formats of the six attachments, in the order of the fragment entries' locations.
FORMATS = (TextureFormat.RGBA8_UNORM, TextureFormat.RG16_FLOAT, TextureFormat.RGBA8_UNORM, TextureFormat.RGBA16_FLOAT,
           TextureFormat.RGBA16_FLOAT, TextureFormat.RGBA8_UNORM)

#: The bytes the attachments take a sample (4 + 4 + 4 + 8 + 8 + 4); a device guarantees 32.
BYTES_PER_SAMPLE = 32

#: The fragment entries of ``pbr_lit.slang`` the pass draws with, for a draw of one and an instanced group.
ENTRY = 'fragment_gbuffer'
INSTANCED_ENTRY = 'fragment_instanced_gbuffer'

#: The pipeline constant that skips the lights in those entries' pipelines.
CONSTANTS = {'GBUFFER_ONLY': 1.0}
#: The same for a frame whose reflections are traced: a surface is also given its reflection's weight where it has no
#: environment, since what a traced ray meets is there to be reflected without one.
TRACED_CONSTANTS = {'GBUFFER_ONLY': 2.0}

#: The fragment entries of the colour pass of a frame whose prepass drew depth alone: the lit surface and the six
#: attachments above, for a draw of one and an instanced group.  The attachments are 7 where the colour is the first.
LIT_ENTRY = 'fragment_lit_gbuffer'
LIT_INSTANCED_ENTRY = 'fragment_instanced_lit_gbuffer'
#: The pipeline constant of that pass in a frame whose reflections are traced, which keeps the lights and weighs a
#: surface's reflection where no environment lights it.
LIT_TRACED_CONSTANTS = {'TRACED_TERMS': 1.0}
#: The entries of the depth prepass for a draw that may discard: it shades, with no lights and no colour, so as to
#: discard where the lit draw does.
CUTOUT_ENTRY = 'fragment_depth_cutout'
CUTOUT_INSTANCED_ENTRY = 'fragment_instanced_depth_cutout'
#: The colour attachments of that colour pass: the frame's colour and the six of the G-buffer.
LIT_ATTACHMENTS = 1 + len(FORMATS)

#: The depth state of every pipeline of the pass: equal to what the colour passes left, which the pass holds read-only.
DEPTH = DepthState(write=False, compare=CompareFunction.EQUAL)


def unsupported_reason(device: Device) -> Optional[str]:
    """Why ``device`` cannot write the G-buffer or have it read, or None where it can.

    The screen-space passes read the depth texel by texel, and the attachments are colour targets of three formats.
    """
    if not getattr(device, 'depth_texel_reads', True):
        return 'the device cannot read a depth texture texel by texel'
    for format in FORMATS:
        if not device.can_render_to(format):
            return 'the device cannot render to %s' % (format.value,)
    return None


def lit_unsupported_reason(device: Device) -> Optional[str]:
    """Why ``device`` cannot draw the colour pass into the frame's colour and the G-buffer at once, or None where it
    can.
    """
    found = unsupported_reason(device)
    if found is not None:
        return found
    if getattr(device, 'max_color_attachments', LIT_ATTACHMENTS) < LIT_ATTACHMENTS:
        return 'the device draws into fewer than %d colour attachments' % (LIT_ATTACHMENTS,)
    return None


class GBufferTextures:
    """The textures behind the six attachments of a frame ``size`` pixels across and high.

    They can be read back; with ``writable`` they can be written from the host too, for a pass given a G-buffer worked
    out on the CPU.
    """

    def __init__(self, device: Device, size: tuple[int, int], writable: bool = False) -> None:
        width, height = size
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
        if writable:
            usage |= TextureUsage.COPY_DST
        self.size = size
        #: How many times a pass has written the attachments: what is derived from them
        #: (:class:`~OpenGLContext.passes.device.rayfilter.RayGuide`) is current while this is the number it was derived
        #: at.
        self.written = 0
        textures = [device.create_texture(width, height, format, usage) for format in FORMATS]
        (self.diffuse_colour, self.normal, self.surface, self.ambient_diffuse, self.ambient_specular,
         self.specular_weight) = textures

    def debug_textures(self) -> dict[str, Texture]:
        """The six attachments by name, for :mod:`~OpenGLContext.passes.device.debugtargets`."""
        names = ('diffuse', 'normal', 'surface', 'ambient-diffuse', 'ambient-specular', 'specular-weight')
        return dict(zip(names, self.attachments, strict=True))

    @property
    def attachments(self) -> tuple[Texture, ...]:
        """The textures in attachment order."""
        return (self.diffuse_colour, self.normal, self.surface, self.ambient_diffuse, self.ambient_specular,
                self.specular_weight)
