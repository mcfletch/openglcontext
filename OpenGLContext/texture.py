"""Resource-manager for textures (with PIL conversions)"""

import enum
import numpy as np
from collections.abc import Callable, Iterable, Sequence
from typing import Any, ClassVar, Optional

from OpenGLContext import contextresources
from OpenGLContext.arrays import ArrayType
from OpenGLContext.loaders import basisu
from OpenGLContext.render import resources
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, Swizzle, TextureFormat, TextureKind, WrapMode,
)
from PIL import Image
import weakref
import logging

log = logging.getLogger(__name__)


class ImageLayout(enum.IntEnum):
    """How an image stores a pixel: the channels of its source data.

    The values are the numbers graphics headers give ``GL_RGB``, ``GL_RGBA``, ``GL_LUMINANCE`` and
    ``GL_LUMINANCE_ALPHA``, so code written against those constants can pass them where a layout is
    asked for.  The luminance layouts name what a sample means (one channel standing for all three)
    and are stored as one and two channel textures with a swizzle.
    """

    RGB = 0x1907
    RGBA = 0x1908
    LUMINANCE = 0x1909
    LUMINANCE_ALPHA = 0x190A

    @property
    def channels(self) -> int:
        """The values in a pixel."""
        return _LAYOUT_CHANNELS[self]


_LAYOUT_CHANNELS = {
    ImageLayout.LUMINANCE: 1, ImageLayout.LUMINANCE_ALPHA: 2, ImageLayout.RGB: 3, ImageLayout.RGBA: 4,
}

#: The storage format of each layout, and the swizzle that gives a luminance texture its meaning: it
#: samples as (R, 0, 0, 1) without one, which annihilates the green and blue of a greyscale light map
#: that modulates a surface.
_LAYOUT_STORAGE: dict[ImageLayout, tuple[TextureFormat, Optional[tuple[Swizzle, Swizzle, Swizzle, Swizzle]]]] = {
    ImageLayout.RGB: (TextureFormat.RGB8_UNORM, None),
    ImageLayout.RGBA: (TextureFormat.RGBA8_UNORM, None),
    ImageLayout.LUMINANCE: (TextureFormat.R8_UNORM, (Swizzle.RED, Swizzle.RED, Swizzle.RED, Swizzle.ONE)),
    ImageLayout.LUMINANCE_ALPHA: (TextureFormat.RG8_UNORM, (Swizzle.RED, Swizzle.RED, Swizzle.RED, Swizzle.GREEN)),
}

_LINEAR_REPEAT = SamplerDescription(FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE)
_NEAREST_CLAMPED = SamplerDescription(
    FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
    WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE)
_LINEAR_CLAMPED = SamplerDescription(
    FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE,
    WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE)


def _texels(image: Any, width: int, height: int, channels: int) -> Optional[np.ndarray]:
    """``image``, a buffer of ``width`` by ``height`` pixels or an array, as a ``(height, width, channels)`` array; None for no image."""
    if image is None:
        return None
    array = np.asarray(image) if isinstance(image, np.ndarray) else np.frombuffer(image, dtype=np.uint8)
    return array.reshape(height, width, channels)


class NumpyAdapter(object):
    @classmethod
    def shapeToMode(cls, size: int) -> str:
        return {
            3: "RGB",
            4: "RGBA",
            2: "LA",
            1: "L",
        }[size]

    def __init__(self, array: Any) -> None:
        self.size = array.shape[:-1]
        self.mode = self.shapeToMode(array.shape[-1])
        self.info: dict[str, Any] = {}
        self.array = array

    def tostring(self, *args: Any, **named: Any) -> Any:
        return self.array

    tobytes = tostring

    def resize(self, *args: Any, **named: Any) -> Any:
        raise RuntimeError("""Don't support numpy image resizing""")

    def transpose(self, mode: Any = None) -> 'NumpyAdapter':
        """Null-operation for transpose to allow processing with PIL expecting code"""
        return self


def _delete(gpu: Any) -> None:
    gpu.delete()


#: Each texture's GL object, deleted in the context that made it once the texture is collected or the
#: context is lost.
_TEXTURES = contextresources.ContextNames('_texture_names', _delete)


class Texture(object):
    """Holder for an OpenGL compiled texture

    This object holds onto a texture until it
    is deleted.  Provides methods for storing
    raw data or PIL images (store and fromPIL
    respectively)

    Attributes:
        components -- number of components in the image,
            if 0, then there is no currently stored image
        texture -- OpenGL textureID as returned by a call
            to glGenTextures(1).  The texture is deleted in the context
            that made it, the next time a texture is made there after
            the Texture object is collected, or when that context is lost
        format -- the :class:`ImageLayout` the image was read as.  The
            luminance layouts describe what a sample means -- one channel
            standing for all three -- rather than what is uploaded: a core
            profile takes neither as a format, so the texture holds a one or
            two channel format and carries the swizzle that makes a sample of
            it (L, L, L, 1) or (L, L, L, A).  See :meth:`store`.
        topFirst -- whether a PIL image's top row is stored first, at t=0.
            VRML97 and X3D put texture coordinate (0, 0) at an image's lower
            left, so their textures store the bottom row first; glTF puts it
            at the upper left.
        kind -- what the texture is addressed as (a
            :class:`~OpenGLContext.render.device.TextureKind`).
        gpu -- the backend's texture object, which holds the GL name.
    """

    kind: TextureKind = TextureKind.TEXTURE_2D

    def __init__(self, image: Any = None, format: Optional[int] = None,
                 topFirst: bool = False) -> None:
        """Initialise the texture, if image is not None, store it

        image -- optional PIL image to store
        """
        self.components = 0
        self.format = None if format is None else ImageLayout(format)
        self.topFirst = topFirst
        self.gpu = resources.new_texture(self.kind)
        self.texture = self.gpu.id
        entries = _TEXTURES.entries(self)
        if entries is not None:
            entries['gpu'] = self.gpu
        if image is not None:
            self.fromPIL(image)

    def store(
        self,
        components: int,
        format: int,
        x: int,
        y: int,
        image: Any,
    ) -> None:
        """define the texture's parameters...
            components -- number of components (3 or 4 for
                RGB and RGBA respectively)
            format -- an :class:`ImageLayout`: RGB, RGBA, LUMINANCE
            x,y -- dimensions of the image
            image -- string, data in raw (unencoded) format

        A one or two channel image is stored as a luminance texture: a core
        profile takes neither luminance format, so the texture holds one or
        two channels and the swizzle that makes a sample of it
        (L, L, L, 1) or (L, L, L, A).  The filters are linear and the wrap
        is repeat: the default minification filter needs mipmaps, which
        leaves the texture black where they were not generated.
        """
        layout = ImageLayout(format)
        self.components = components
        self.format = layout
        stored, swizzle = _LAYOUT_STORAGE[layout]
        self.gpu.specify(x, y, stored, _texels(image, x, y, layout.channels))
        if swizzle is not None:
            self.gpu.set_swizzle(*swizzle)
        self.gpu.set_sampling(_LINEAR_REPEAT)

    def bind(self) -> 'Texture':
        """Make this the texture bound for its kind on the active unit, and return it.

        All a shader needs, and all that uploading into the texture needs.
        Switching texturing on for a fixed-function texture unit is another
        thing, which a core profile does not have; see :meth:`__call__`.
        """
        self.gpu.bind()
        return self

    def __call__(self) -> 'Texture':
        """Bind the texture and switch the fixed-function texture unit on.

        The compatibility-profile entry point: switching texturing on is what
        makes the fixed-function pipeline sample from the bound texture, and
        is a GL error in a core context.  Code that samples through a shader
        calls :meth:`bind` instead.
        """
        self.bind()
        resources.set_fixed_function_texturing(self.kind, True)
        return self

    __enter__ = __call__

    def __exit__(self, typ: Any, val: Any, tb: Any) -> None:
        """Disable for context-manager behaviour"""
        resources.set_fixed_function_texturing(self.kind, False)

    def update(self, lower_left: Sequence[int], size: Sequence[int],
               data: Any) -> Any:
        """Update the texture with new data

        The texture has to have been stored already: the format the update is
        read as is the one the stored image set.
        """
        if self.format is None:
            raise RuntimeError(
                """Cannot update a texture that has had no image stored"""
            )
        texels = _texels(data, size[0], size[1], self.format.channels)
        if texels is None:
            raise ValueError('an update needs pixels')
        self.gpu.write(texels, lower_left[0], lower_left[1])

    def fromPIL(self, image: Any) -> int:
        """Automated storage of image data from a PIL Image instance

        Uses the ensureRGB method to convert the image to RGB,
        then ensurePow2 to make the image a valid size for OpenGL,
        then calls self.store(...) with the appropriate arguments.

        Returns the number of components in the image. A Basis Universal
        image (:class:`~OpenGLContext.loaders.basisu.BasisImage`) is stored as
        its level 0 pixels; :class:`BasisTexture` uploads it compressed.
        """
        if isinstance(image, basisu.BasisImage):
            image = image.pil()
        if isinstance(image, ArrayType):
            image = NumpyAdapter(image)
        else:
            image = self.ensureRGB(image)
            image = self.ensurePow2(image)
        components, format = getLengthFormat(image)
        x, y, image = image.size[0], image.size[1], self.pilAsString(image, self.topFirst)
        self.store(
            components,
            format,
            x,
            y,
            image,
        )
        return components

    @staticmethod
    def pilAsString(image: Any, topFirst: bool = False) -> Any:
        """The image's pixels, its bottom row first, or its top row with `topFirst`

        An array is taken as it is.
        """
        return image.tobytes("raw", image.mode, 0, 1 if topFirst else -1)

    def ensureRGB(self, image: Any) -> Any:
        """The PIL image in a mode the texture stores: a palette image as RGB,
        and an image with a transparent colour (a PNG's tRNS chunk) with an
        alpha channel, LA for greyscale and RGBA otherwise

        Any other image is answered as it is.
        """
        if 'transparency' in image.info and image.mode in ("L", "RGB", "P"):
            return image.convert("LA" if image.mode == "L" else "RGBA")
        if image.mode == "P":
            log.info("Paletted image found, converting: %s", image.info)
            image = image.convert("RGB")
        return image

    def ensurePow2(self, image: Any) -> Any:
        """Ensure that the PIL image is pow2 x pow2 dimensions

        Note:
            This method will create a _new_ PIL image if
            the image is not a valid size (It will use BICUBIC
            filtering (from PIL) to do the resizing). Otherwise
            just returns the same image object. A context with
            non-power-of-two textures (every OpenGL 2.0 and ES 3.0
            context) gets the image as it is.
        """
        npot = RenderCapabilities.detect().has('npot_textures')
        if not npot:
            log.warning(
                "Implementation requires Power-of-Two textures (very old device?)"
            )
        if not npot:
            ### Now resize non-power-of-two images...
            # should check whether it needs it first!
            newSize = bestSize(image.size[0]), bestSize(image.size[1])
            if newSize != image.size:
                log.warning(
                    "Non-power-of-2 image %s found resizing: %s",
                    image.size,
                    image.info,
                )
                image = image.resize(newSize, Image.Resampling.BICUBIC)
        return image


#: What each GL context offers for Basis Universal textures, keyed by the
#: context (:func:`~OpenGLContext.contextresources.context_key`) and dropped as
#: it dies.
_CAPABILITIES: dict[contextresources.ContextKey, basisu.Capabilities] = {}


@contextresources.on_context_lost
def _forget_capabilities() -> None:
    """Drop the answer for the context being torn down."""
    _CAPABILITIES.pop(contextresources.context_key(), None)  # type: ignore[arg-type]  # None is never a key and pops nothing


def compressed_capabilities() -> basisu.Capabilities:
    """The current context's extensions, version and kind, asked once per context

    With no context current the answer is a context offering no compressed
    format, and it is not remembered.
    """
    key = contextresources.context_key()
    if key is None:
        return basisu.Capabilities()
    found = _CAPABILITIES.get(key)
    if found is None:
        found = _CAPABILITIES[key] = _query_capabilities()
    return found


def _query_capabilities() -> basisu.Capabilities:
    device = RenderCapabilities.detect()
    return basisu.Capabilities(device.extensions, device.version, es=device.api == 'gles')


class BasisTexture(Texture):
    """A 2D texture holding a Basis Universal image in a format the context samples

    The image (:class:`~OpenGLContext.loaders.basisu.BasisImage`) is
    transcoded to the best block format the context's extensions and version
    offer (:func:`compressed_capabilities`), or to RGBA8 where it offers none,
    and every mip level the file holds is uploaded: compressed ones with
    uploaded as compressed data. ``mip_levels`` is how many, which tells
    :func:`~OpenGLContext.scenegraph.sampler.apply_sampler` not to generate
    them; ``target_format`` is the format's name (``'bc7'``, ``'rgba8'``).

    ``topFirst`` false, a VRML97 or X3D texture, puts the image's bottom row at
    t=0; a block format's rows cannot be turned over, so that texture is RGBA8.
    The texture is written whole by :meth:`store_basis`; :meth:`update` does
    not apply to it.
    """

    def __init__(self, image: basisu.BasisImage, topFirst: bool = False) -> None:
        super().__init__(topFirst=topFirst)
        self.mip_levels = 0
        self.target_format = ''
        self.store_basis(image)

    def store_basis(self, image: basisu.BasisImage) -> None:
        """Transcode and upload ``image``, replacing whatever the texture held"""
        target, levels = basisu.plan(image, compressed_capabilities(), top_first=self.topFirst)
        for level in levels:
            if level.compressed:
                self.gpu.specify_compressed(
                    level.width, level.height, level.internal_format, level.data, level=level.level)
            else:
                self.gpu.specify(level.width, level.height, TextureFormat.RGBA8_UNORM, level.data,
                                 level=level.level)
        self.gpu.set_mip_range(0, len(levels) - 1)
        self.gpu.set_sampling(SamplerDescription(
            FilterMode.LINEAR, FilterMode.LINEAR,
            MipmapMode.LINEAR if len(levels) > 1 else MipmapMode.NONE))
        self.mip_levels = len(levels)
        self.target_format = target
        self.components = 4 if image.has_alpha else 3
        # No format to update with: a block format takes no sub-image of pixels.
        self.format = None


class CubeTexture(Texture):
    """Texture class for use with Cube samplers"""

    kind = TextureKind.CUBE

    #: Each face's number, in the order a cube map is laid out: +x, -x, +y, -y, +z, -z.
    CUBE_NAME_MAP: ClassVar[dict[str, int]] = {
        "+x": 0,
        "-x": 1,
        "+y": 2,
        "-y": 3,
        "+z": 4,
        "-z": 5,
    }

    def __init__(self, images: Any = None, format: Optional[int] = None) -> None:
        """Initialise the texture, if image is not None, store it

        images -- optional name:image mapping with keys from
            -x,+y,-y,+y,-z,+z
        """
        super(CubeTexture, self).__init__(format=format)
        if images:
            self.fromPIL(images)

    def fromPIL(self, images: Any) -> int:
        """Construct the texture from PIL/Numpy arrays

        GL takes only square faces of one size, so each PIL image is resampled
        to a square as wide as the largest side among the six. Faces given as
        arrays are taken as they are, and must already be square and one size
        (ValueError otherwise).
        """
        if isinstance(images, dict):
            images = images.items()
        our_images = [
            (k, v) for k, v in images if (k in self.CUBE_NAME_MAP and v is not None)
        ]
        if not len(our_images) == 6:
            raise ValueError("Need six non-null images")
        prepared = []
        for key, image in our_images:
            if isinstance(image, basisu.BasisImage):
                image = image.pil()
            if isinstance(image, ArrayType):
                prepared.append((key, NumpyAdapter(image)))
            else:
                prepared.append((key, self.ensurePow2(self.ensureRGB(image))))
        side = max(max(image.size[0], image.size[1]) for _key, image in prepared)
        components = format = x = y = 0
        final_images = []
        for key, image in prepared:
            if (image.size[0], image.size[1]) != (side, side):
                if isinstance(image, NumpyAdapter):
                    raise ValueError(
                        "Cube map faces given as arrays must be square and one size; "
                        "face %s is %sx%s where another is %sx%s"
                        % (key, image.size[0], image.size[1], side, side))
                image = image.resize((side, side), Image.Resampling.BICUBIC)
            components, format = getLengthFormat(image)
            (
                x,
                y,
            ) = image.size[0], image.size[1]
            # GL lays out a cube map face from its top row
            final_images.append((key, self.pilAsString(image, topFirst=True)))
        self.store(components, format, x, y, final_images)
        return components

    def store(
        self,
        components: int,
        format: int,
        x: int,
        y: int,
        images: Any,
    ) -> None:
        """Store our images in the appropriate format"""
        layout = {3: ImageLayout.RGB, 4: ImageLayout.RGBA}.get(int(format), ImageLayout(format))
        self.components = components
        self.format = layout
        stored, _swizzle = _LAYOUT_STORAGE[layout]
        if isinstance(images, dict):
            images = images.items()
        for key, image in images:
            self.gpu.specify(x, y, stored, _texels(image, x, y, layout.channels), layer=self.CUBE_NAME_MAP[key])
        self.gpu.set_sampling(_NEAREST_CLAMPED)

    def bind(self) -> 'CubeTexture':
        """Make this the texture bound as a cube map, and return it."""
        self.gpu.bind()
        return self

    def __call__(self) -> 'CubeTexture':
        """Bind the cube map.

        A cube map is sampled through a shader's sampler, so there is no
        fixed-function unit to enable: binding is the whole operation.

        """
        return self.bind()

    __enter__ = __call__

    def __exit__(self, typ: Any, val: Any, tb: Any) -> None:
        """Disable for context-manager behaviour"""
        self.gpu.unbind()


#: The layout of 1 to 4 channels of unsigned bytes: one channel is luminance and two are
#: luminance with alpha, as :meth:`Texture.store` reads them.
_CHANNEL_LAYOUTS = {
    1: ImageLayout.LUMINANCE, 2: ImageLayout.LUMINANCE_ALPHA, 3: ImageLayout.RGB, 4: ImageLayout.RGBA,
}


class VolumeTexture(Texture):
    """A 3D texture holding a ``(depth, height, width, channels)`` uint8 volume

    The first slice is r=0 and the first row of a slice t=0. One channel is
    luminance and two luminance with alpha, as for a 2D texture. Sampled
    through a shader's ``sampler3D``, or the fixed-function 3D texture unit.
    """

    kind = TextureKind.TEXTURE_3D

    def __init__(self, volume: Any = None) -> None:
        super().__init__()
        self.size: tuple[int, int, int] = (0, 0, 0)
        if volume is not None:
            self.store_volume(volume)

    def store_volume(self, volume: Any) -> None:
        """Upload ``volume``, replacing whatever the texture held"""
        volume = np.ascontiguousarray(volume, dtype=np.uint8)
        if volume.ndim == 3:
            volume = volume[..., None]
        depth, height, width, channels = volume.shape
        layout = _CHANNEL_LAYOUTS[channels]
        stored, swizzle = _LAYOUT_STORAGE[layout]
        self.components = channels
        self.format = layout
        self.size = (width, height, depth)
        self.gpu.specify(width, height, stored, volume, depth=depth)
        if swizzle is not None:
            self.gpu.set_swizzle(*swizzle)
        self.gpu.set_sampling(_LINEAR_CLAMPED)

    def bind(self) -> 'VolumeTexture':
        """Make this the texture bound as a 3D texture, and return it."""
        self.gpu.bind()
        return self

    def __call__(self) -> 'VolumeTexture':
        """Bind the volume and switch the fixed-function 3D texture unit on."""
        self.bind()
        resources.set_fixed_function_texturing(self.kind, True)
        return self

    __enter__ = __call__

    def __exit__(self, typ: Any, val: Any, tb: Any) -> None:
        resources.set_fixed_function_texturing(self.kind, False)


class MMTexture(Texture):
    """Mip-mapped texture object

    Note: a minification filter that reads the mip levels is what shows any
    effect from using a MMTexture.
    """

    def store(
        self,
        components: int,
        format: int,
        x: int,
        y: int,
        image: Any,
    ) -> None:
        """Store the image as :meth:`Texture.store` does, and its mipmap chain"""
        super().store(components, format, x, y, image)
        self.gpu.generate_mipmaps()

    def ensurePow2(self, image: Any) -> Any:
        """Return the image unchanged: a texture of any size has mipmaps."""
        return image


def getLengthFormat(image: Any) -> tuple[int, int]:
    """Return PIL image component-length and format

    This returns the number of components, and the
    :class:`ImageLayout` describing the PIL image's format
    (RGBA, RGBX, RGB, L and LA), the Texture
    object's ensureRGB converts Paletted images to RGB
    before they reach this function.
    """
    if image.mode == "RGB":
        length = 3
        format = ImageLayout.RGB
    elif image.mode in ("RGBA", "RGBX"):
        length = 4
        format = ImageLayout.RGBA
    elif image.mode == "L":
        length = 1
        format = ImageLayout.LUMINANCE
    elif image.mode == "LA":
        length = 2
        format = ImageLayout.LUMINANCE_ALPHA
    else:
        raise TypeError(
            "Currently only support Luminance, RGB and RGBA images. Image is type %s"
            % image.mode
        )
    return length, format


def bestSize(dim: int) -> int:
    """Try to figure out the best power-of-2 size for the given dimension

    At the moment, this is the next-largest power-of-two
    which is also <= the context's largest texture.
    """
    boundary = min((int(RenderCapabilities.detect().limit('max_texture_size', dim) or dim), dim))
    test = 1
    while test < boundary:
        test = test * 2
    return test
