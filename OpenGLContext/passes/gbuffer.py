"""The G-buffer: what the lit pass leaves about each surface for the screen-space passes after it.

Three passes read it between the lit pass and the temporal resolve: ambient occlusion, screen-space
reflections and global illumination. The lit pass (``pbr.frag`` compiled with ``PBR_GBUFFER``)
writes it as it shades, in extra colour attachments of the scene target beside the colour (attachment 1 is
the object id of a frame that is not writing it, which the picking and weighted-blended transparency outputs use):

=====  =========  ====================================================================
index  format     holds
=====  =========  ====================================================================
1      RGBA8      the diffuse colour: the base colour less the metal share
2      RG16F      the view-space shading normal, octahedral (``passes/normalcoding.py``)
3      RGBA8      roughness, metallic, surface class / 255, base colour luminance
4      RGBA16F    the image-based diffuse light the surface reflects, before occlusion
5      RGBA16F    the image-based specular light it reflects, before occlusion
6      RGBA8      what the specular lobe multiplies the radiance arriving along the reflection by
7      RG16F      the surface point's motion since the frame before, in normalised device coordinates
=====  =========  ====================================================================

The two light attachments are the terms ambient occlusion and reflections scale: a pass that finds
the diffuse light is occluded by a factor takes ``(1 - factor)`` of attachment 4 out of the colour.
That is exact for the sum the lit pass makes, so the lit pass needs no occlusion texture before it
runs and the frame draws its opaque surfaces once.

An opaque draw with the PBR program writes them. Lines, points and vertex-coloured shapes write class 0
(``_gbuffer_none_inc.glsl``) over what is behind them. The attachments are masked for every other draw
(:func:`set_writing`), and cleared to zero at the start of the frame, so a pixel no PBR draw covers has
surface class 0 and the passes leave it alone.

See ``docs/lighting-pipeline.rst``.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from OpenGLContext.passes import normalcoding
from OpenGLContext.render import resources
from OpenGLContext.render.device import (
    ColorOps, FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.render.state import ColorMask, StateCache
from OpenGLContext.strictfailures import release_or_log

__all__ = ['DRAW_BUFFERS', 'OBJECT_ID', 'DIFFUSE_COLOUR', 'NORMAL', 'SURFACE', 'AMBIENT_DIFFUSE', 'AMBIENT_SPECULAR',
           'SPECULAR_WEIGHT', 'MOTION', 'LIGHT_ATTACHMENTS',
           'SURFACE_NONE', 'SURFACE_OPAQUE', 'SURFACE_REFLECTOR', 'GBufferTextures', 'set_writing',
           'decode_surface', 'decode_normal']

#: The draw buffers a scene target with the G-buffer has: colour, object id and the six attachments.
DRAW_BUFFERS = 8

#: Colour attachment indices of the scene target. Attachment 1 carries object ids where a draw writes them.
OBJECT_ID = 1
#: Attachment 1 holds the diffuse colour (base colour less the metal share) of an opaque PBR draw while the G-buffer is
#: written: picking uses the region render path then, so no draw writes an object id.
DIFFUSE_COLOUR = 1
NORMAL = 2
SURFACE = 3
AMBIENT_DIFFUSE = 4
AMBIENT_SPECULAR = 5
SPECULAR_WEIGHT = 6
MOTION = 7
#: The attachments the lit pass writes for the passes that follow.
LIGHT_ATTACHMENTS = (NORMAL, SURFACE, AMBIENT_DIFFUSE, AMBIENT_SPECULAR, SPECULAR_WEIGHT, MOTION)

#: ``surface class`` values: what kind of surface a pixel shows.
SURFACE_NONE = 0
SURFACE_OPAQUE = 1
SURFACE_REFLECTOR = 5


def _texture(width: int, height: int, format: TextureFormat) -> TextureObject:
    texture = resources.create_texture(TextureDescription(
        width, height, format, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


@dataclass(frozen=True)
class GBufferTextures:
    """The textures behind attachments 1 to 7 of a scene target of one size."""

    size: tuple[int, int]
    diffuse_colour: TextureObject
    normal: TextureObject
    surface: TextureObject
    ambient_diffuse: TextureObject
    ambient_specular: TextureObject
    specular_weight: TextureObject
    motion: TextureObject

    @classmethod
    def make(cls, width: int, height: int) -> GBufferTextures:
        """The textures of a ``width`` by ``height`` frame."""
        return cls(
            (width, height),
            _texture(width, height, TextureFormat.RGBA8_UNORM),
            _texture(width, height, TextureFormat.RG16_FLOAT),
            _texture(width, height, TextureFormat.RGBA8_UNORM),
            _texture(width, height, TextureFormat.RGBA16_FLOAT),
            _texture(width, height, TextureFormat.RGBA16_FLOAT),
            _texture(width, height, TextureFormat.RGBA8_UNORM),
            _texture(width, height, TextureFormat.RG16_FLOAT))

    @property
    def attachments(self) -> list[TextureObject]:
        """The textures in attachment order, from attachment 1."""
        return [self.diffuse_colour, self.normal, self.surface, self.ambient_diffuse, self.ambient_specular,
                self.specular_weight, self.motion]

    @staticmethod
    def clears() -> list[ColorOps]:
        """The ops that start a frame: attachments 1 to 7 cleared to zero, so every pixel is surface class 0."""
        return [ColorOps(clear=(0.0, 0.0, 0.0, 0.0)) for _ in range(7)]

    def delete(self) -> None:
        """Give the textures back; each is deleted whatever the driver says of the others."""
        for texture in self.attachments:
            release_or_log('a G-buffer texture', texture.delete)


def set_writing(pipeline: StateCache, writing: bool, attachments: Sequence[int] = LIGHT_ATTACHMENTS) -> None:
    """Let the draws that follow write the G-buffer attachments, or mask them off.

    ``pipeline`` is the pass's :class:`~OpenGLContext.render.state.StateCache`. Every draw but an opaque
    one with the PBR program leaves them alone.
    """
    mask = ColorMask.ALL if writing else ColorMask.NONE
    for attachment in attachments:
        pipeline.set_color_mask(mask, attachment)


def decode_normal(texels: np.ndarray) -> np.ndarray:
    """The unit view-space normals of attachment 2 texels (N by 2 or more)."""
    return normalcoding.decode(np.asarray(texels, dtype='d')[..., :2])


def decode_surface(texels: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(roughness, metallic, class)`` of attachment 3 texels read as 0 to 1 floats."""
    values = np.asarray(texels, dtype='d')
    return values[..., 0], values[..., 1], np.rint(values[..., 2] * 255.0)
