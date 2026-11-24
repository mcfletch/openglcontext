"""How a texture is sampled: X3D's boundary modes and filters as GL state

An X3D texture states its sampler with `repeatS`/`repeatT` (and a 3D
texture's `repeatR`), or with a `TextureProperties` node that names boundary
modes and filters in X3D's terms. `sampler_of` reads either into one
dictionary; `apply_sampler` sets it on a GL texture object of any target.

A document's texture with no `TextureProperties` whose image is smaller than
:data:`SMALL_IMAGE` texels on its longer side is sampled from its nearest
texel, magnified or minified, so a `PixelTexture`'s few texels are drawn as
crisp squares; X3D leaves the default filters to the browser, and this is
X_ITE's choice too. Any other filters a texture leaves to the browser
(`DEFAULT`, `FASTEST`, `NICEST`) are the texture quality's
(:mod:`OpenGLContext.passes.quality`).
"""
import enum
from dataclasses import replace
from typing import Any, Optional

from vrml.x3d import nodes as x3d

from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import FilterMode, MipmapMode, SamplerDescription, WrapMode

#: X3D boundary modes as wrap modes. X3D's CLAMP is clamping to the texture's edge, the only clamp a
#: core profile has besides the border's.
_WRAP_MODES = {
    'REPEAT': WrapMode.REPEAT, 'MIRRORED_REPEAT': WrapMode.MIRROR_REPEAT,
    'CLAMP': WrapMode.CLAMP_TO_EDGE, 'CLAMP_TO_EDGE': WrapMode.CLAMP_TO_EDGE,
    'CLAMP_TO_BOUNDARY': WrapMode.CLAMP_TO_BORDER,
}

#: X3D minification filters as the filter of a level and how the levels are read; the rest (DEFAULT,
#: FASTEST, NICEST) take the engine's choice, trilinear.
_MINIFICATION = {
    'AVG_PIXEL': (FilterMode.LINEAR, MipmapMode.NONE),
    'NEAREST_PIXEL': (FilterMode.NEAREST, MipmapMode.NONE),
    'AVG_PIXEL_AVG_MIPMAP': (FilterMode.LINEAR, MipmapMode.LINEAR),
    'AVG_PIXEL_NEAREST_MIPMAP': (FilterMode.LINEAR, MipmapMode.NEAREST),
    'NEAREST_PIXEL_AVG_MIPMAP': (FilterMode.NEAREST, MipmapMode.LINEAR),
    'NEAREST_PIXEL_NEAREST_MIPMAP': (FilterMode.NEAREST, MipmapMode.NEAREST),
}
_TRILINEAR = (FilterMode.LINEAR, MipmapMode.LINEAR)

#: X3D magnification filters; the rest take linear.
_MAGNIFICATION = {'AVG_PIXEL': FilterMode.LINEAR, 'NEAREST_PIXEL': FilterMode.NEAREST}


class LegacyFilter(enum.IntEnum):
    """The values of an image texture's ``minFilter`` and ``magFilter`` fields.

    The numbers are those graphics headers give ``GL_NEAREST`` and the rest, so a value written
    against those constants is one of these. :meth:`sampling` translates one to the interface's
    filter and mip level mode, so the node touches no GL name.
    """

    NEAREST = 0x2600
    LINEAR = 0x2601
    NEAREST_MIPMAP_NEAREST = 0x2700
    LINEAR_MIPMAP_NEAREST = 0x2701
    NEAREST_MIPMAP_LINEAR = 0x2702
    LINEAR_MIPMAP_LINEAR = 0x2703

    def sampling(self) -> tuple[FilterMode, MipmapMode]:
        """How a texel is read within a level, and how the levels are read."""
        return _LEGACY_FILTERS[self]


_LEGACY_FILTERS = {
    LegacyFilter.NEAREST: (FilterMode.NEAREST, MipmapMode.NONE),
    LegacyFilter.LINEAR: (FilterMode.LINEAR, MipmapMode.NONE),
    LegacyFilter.NEAREST_MIPMAP_NEAREST: (FilterMode.NEAREST, MipmapMode.NEAREST),
    LegacyFilter.LINEAR_MIPMAP_NEAREST: (FilterMode.LINEAR, MipmapMode.NEAREST),
    LegacyFilter.NEAREST_MIPMAP_LINEAR: (FilterMode.NEAREST, MipmapMode.LINEAR),
    LegacyFilter.LINEAR_MIPMAP_LINEAR: (FilterMode.LINEAR, MipmapMode.LINEAR),
}


def legacy_description(min_filter: int, mag_filter: int, repeat_s: bool, repeat_t: bool) -> SamplerDescription:
    """The sampler of an image texture's legacy fields: filters as :class:`LegacyFilter` values, clamped axes clamped to the edge.

    Raises ``ValueError`` for a filter value that is none of them.
    """
    pixel, mipmap = LegacyFilter(int(min_filter)).sampling()
    magnification = LegacyFilter(int(mag_filter)).sampling()[0]
    return SamplerDescription(
        magnification, pixel, mipmap,
        WrapMode.REPEAT if repeat_s else WrapMode.CLAMP_TO_EDGE,
        WrapMode.REPEAT if repeat_t else WrapMode.CLAMP_TO_EDGE)


#: Texels on the longer side below which a document's image with no
#: TextureProperties is sampled from its nearest texel.
SMALL_IMAGE = 16


def sampler_of(texture: Any, size: Optional[tuple[int, ...]] = None) -> "dict[str, str]":
    """The X3D boundary modes and filters an X3D texture is sampled with

    From its `textureProperties` node where there is one, else from
    `repeatS`/`repeatT` with the default filters, or with NEAREST_PIXEL for a
    document's image `size` (width, height, and a volume's depth) smaller
    than :data:`SMALL_IMAGE`. A 3D texture's or a cube map's also has
    `wrap_r`: its `repeatR`, or a cube map's faces clamped to their edges.
    """
    from OpenGLContext.lighting import in_document  # noqa: PLC0415 lighting reads the scene classes
    from OpenGLContext.passes import quality  # noqa: PLC0415 kept with its use
    document = in_document(texture)
    level = quality.texture_quality(document)
    properties = getattr(texture, 'textureProperties', None)
    deep = hasattr(texture, 'repeatR') or isinstance(texture, x3d.X3DEnvironmentTextureNode)
    if properties:
        minification, magnification = quality.texture_filters(
            str(properties.minificationFilter), str(properties.magnificationFilter), level)
        found = {
            'wrap_s': str(properties.boundaryModeS),
            'wrap_t': str(properties.boundaryModeT),
            'minification': minification,
            'magnification': magnification,
        }
        if deep:
            found['wrap_r'] = str(properties.boundaryModeR)
        return found
    small = size is not None and max(size) < SMALL_IMAGE and document
    minification, magnification = (('NEAREST_PIXEL', 'NEAREST_PIXEL') if small
                                   else quality.texture_filters('DEFAULT', 'DEFAULT', level))

    def wrap(name: str) -> str:
        return 'REPEAT' if getattr(texture, name, True) else 'CLAMP_TO_EDGE'
    found = {
        'wrap_s': wrap('repeatS'), 'wrap_t': wrap('repeatT'),
        'minification': minification,
        'magnification': magnification,
    }
    if deep:
        # A cube map has no repeat fields, and its faces meet at their edges.
        found['wrap_r'] = wrap('repeatR') if hasattr(texture, 'repeatR') else 'CLAMP_TO_EDGE'
        if not hasattr(texture, 'repeatR'):
            found['wrap_s'] = found['wrap_t'] = 'CLAMP_TO_EDGE'
    return found


def texture_properties(wrap_s: str = 'REPEAT', wrap_t: str = 'REPEAT',
                       minification: str = 'DEFAULT',
                       magnification: str = 'DEFAULT') -> Any:
    """A TextureProperties node for a sampler given in X3D's terms"""
    return x3d.TextureProperties(
        boundaryModeS=wrap_s, boundaryModeT=wrap_t,
        minificationFilter=minification, magnificationFilter=magnification,
        generateMipMaps=minification not in ('AVG_PIXEL', 'NEAREST_PIXEL'),
    )


def description_of(sampler: "dict[str, str]", border_clamp: bool = True) -> SamplerDescription:
    """The sampler description of a sampler as `sampler_of` gives it, whatever API reads it

    A 3D texture's or a cube map's sampler also gives `wrap_r`; where it is absent the axis repeats.
    A boundary mode of CLAMP_TO_BOUNDARY clamps to the edge where ``border_clamp``, which says
    whether the device has a border colour, is False.
    """
    def wrap(name: str) -> WrapMode:
        mode = _WRAP_MODES.get(sampler.get(name, 'REPEAT'), WrapMode.REPEAT)
        return WrapMode.CLAMP_TO_EDGE if mode is WrapMode.CLAMP_TO_BORDER and not border_clamp else mode

    pixel, mipmap = _MINIFICATION.get(sampler['minification'], _TRILINEAR)
    magnification = _MAGNIFICATION.get(sampler['magnification'], FilterMode.LINEAR)
    return SamplerDescription(magnification, pixel, mipmap, wrap('wrap_s'), wrap('wrap_t'), wrap('wrap_r'))


def apply_sampler(texture: Any, sampler: "dict[str, str]") -> None:
    """Set a sampler (as `sampler_of` gives it) on a texture object, with mipmaps

    The texture is any object with a backend texture as its ``gpu``.  A 3D
    texture's or a cube map's sampler also gives `wrap_r`.  A boundary mode of
    CLAMP_TO_BOUNDARY clamps to the edge on a context with no border colour.
    A texture that brought its own mip levels (a Basis Universal file's, perhaps
    block-compressed, which GL cannot generate from) keeps them, and one level
    is sampled without mipmaps.
    """
    gpu = texture.gpu
    description = description_of(sampler, RenderCapabilities.detect().has('border_clamp'))
    levels = getattr(texture, 'mip_levels', 0)
    if levels == 1:
        description = replace(description, mipmap=MipmapMode.NONE)
    elif not levels and not gpu.try_generate_mipmaps():
        description = replace(description, min_filter=FilterMode.LINEAR, mipmap=MipmapMode.NONE)
    gpu.set_sampling(description)
