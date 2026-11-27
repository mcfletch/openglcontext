"""The ``Lightmap`` node: light baked into the surfaces of a static shape.

A lightmap is a picture of the light arriving on a surface, addressed by a second set of texture
coordinates that no two points of the surface share (glTF's ``TEXCOORD_1``). It is read in place
of the environment's diffuse light and of the light grid, so a baked room is lit by its own
solution and a character walking through it by the grid beside it
(:mod:`~OpenGLContext.scenegraph.lightgrid`).

::

    from OpenGLContext.scenegraph.lightmap import Lightmap

    material.lightmap = Lightmap(texture=ambient, directionTexture=direction)

``texture`` alone is irradiance per texel, 8-bit linear light scaled by ``intensity`` (a texel of 255
is 1): every normal at a texel receives the same light. With ``directionTexture`` as well the two images are a
directional lightmap (:mod:`OpenGLContext.passes.lightmapcoding`): the ambient light, and one
dominant light with its direction and colour. The light on a texel is then worked out for the
normal the shader shades with, so a normal map still changes what the baked light does to the
surface. The images are RGBA8 in linear light and are sampled without mip maps; their alpha
channels carry data, so they are not premultiplied or composited.

The node goes in a material's ``lightmap`` field and applies to every shape drawn with that
material. A shape with a lightmap of its own has a material of its own; :meth:`Lightmap.apply`
makes the copies. The images and ``uvSet`` are the baked surface's, so the node belongs to one
geometry.

Fields:

``texture``
    The ambient (or only) image, an ``ImageTexture`` or ``ImageDataTexture``.
``directionTexture``
    The image of the dominant direction, the same size as ``texture`` (it is resampled to
    ``texture``'s size where it is not). NULL for a lightmap of irradiance alone.
``uvSet``
    The texture coordinate set the images are addressed by: 1 (``TEXCOORD_1``, the default)
    or 0.
``intensity``
    A multiplier on the baked light, 1 by default; with the material's ``lightmapStrength``
    the light is scaled by the product.

The node is in X3D's ``OpenGLContext`` component (``<component name='OpenGLContext'
level='1'/>``) and is carried in glTF by ``OGLC_materials_lightmap``
(``docs/lightmaps.rst``). A directional lightmap is drawn by the GL pass; the WebGPU pass draws a
surface with one without it.
"""
from __future__ import annotations

import copy
from collections.abc import Iterable, Iterator
from typing import Any, Optional

import numpy as np
from PIL import Image
from vrml import field, node, protofunctions
from vrml.x3d import loadsensor
from vrml.x3d import nodes as x3d
from vrml.x3d.components import register

from OpenGLContext.passes import lightmapcoding
from OpenGLContext.scenegraph.imagedata import ImageDataTexture

__all__ = ['Lightmap', 'LightmapAtlas', 'lightmap_of', 'lightmap_strength', 'nested_nodes']

#: The coordinate sets a lightmap may be addressed by.
UV_SETS = (0, 1)

_SAMPLING: dict[str, Any] = dict(generateMipMaps=False, minificationFilter='AVG_PIXEL', magnificationFilter='AVG_PIXEL',
                                 boundaryModeS='CLAMP_TO_EDGE', boundaryModeT='CLAMP_TO_EDGE')


class LightmapAtlas(ImageDataTexture):
    """The two images of a directional lightmap as one texture, the direction image beside the ambient one.

    It is sampled with bilinear filtering and no mip maps, the clamp keeping it inside the images
    (:mod:`OpenGLContext.passes.lightmapcoding`). ``directional`` tells the PBR pass to decode it as
    a directional lightmap rather than read it as irradiance.
    """

    directional = True

    def __init__(self, **named: Any) -> None:
        named.setdefault('textureProperties', x3d.TextureProperties(**_SAMPLING))
        super().__init__(**named)


class Lightmap(node.Node):
    """Light baked into the surfaces of a static shape; see the module docstring."""

    PROTO = 'Lightmap'
    COMPONENT = ('OpenGLContext', 1)
    SINCE = '3.0'

    texture = field.newField('texture', 'SFNode', 1, node.NULL, requiredTypes=(x3d.X3DSingleTextureNode,))
    directionTexture = field.newField('directionTexture', 'SFNode', 1, node.NULL,
                                      requiredTypes=(x3d.X3DSingleTextureNode,))
    uvSet = field.newField('uvSet', 'SFInt32', 1, 1, minimum=0, maximum=1)
    intensity = field.newField('intensity', 'SFFloat', 1, 1.0, minimum=0.0)

    @property
    def directional(self) -> bool:
        """Whether the node holds a directional lightmap: a direction image beside the ambient one."""
        return bool(self.texture) and bool(self.directionTexture)

    @property
    def coordinate_set(self) -> int:
        """:attr:`uvSet` as a set the shader reads: 0 or 1."""
        return min(max(int(self.uvSet), UV_SETS[0]), UV_SETS[-1])

    @property
    def strength(self) -> float:
        """:attr:`intensity`, not below zero."""
        return max(float(self.intensity), 0.0)

    def sources(self) -> tuple[Any, ...]:
        """The texture nodes the node reads, the ones that are set."""
        return tuple(item for item in (self.texture, self.directionTexture) if item)

    def texture_for_pass(self) -> Optional[Any]:
        """The texture the PBR pass binds for this lightmap, or None until its images have loaded.

        The ambient texture itself for an irradiance lightmap, and the :class:`LightmapAtlas`
        of the two images for a directional one. The atlas is one node for the life of the
        lightmap, its image set again when either source's image changes.
        """
        if not self.texture:
            return None
        if not self.directional:
            return self.texture
        found = [_top_first(source) for source in (self.texture, self.directionTexture)]
        images = [image for image in found if image is not None]
        if len(images) != 2:
            return None
        held: Optional[LightmapAtlas] = self.__dict__.get('_atlas')
        if held is None:
            held = self.__dict__['_atlas'] = LightmapAtlas()
        made: Optional[list[Image.Image]] = self.__dict__.get('_atlas_images')
        if made is None or any(a is not b for a, b in zip(made, images)):
            held.image = _packed(images[0], images[1])
            self.__dict__['_atlas_images'] = images
        return held

    def watch(self, holder: Any) -> None:
        """Make ``holder`` clear when the node, or an image it reads, is set."""
        for declared in protofunctions.getFields(self):
            if not declared.name.startswith(' '):
                holder.depend(self, declared)
        for source in self.sources():
            if isinstance(source, node.Node):
                # a texture of pixels has an `image`, one of a url has its url: depend on whatever fields it has
                for declared in protofunctions.getFields(source):
                    if not declared.name.startswith(' '):
                        holder.depend(source, declared)

    def apply(self, shape: Any) -> Any:
        """``shape`` drawn with this lightmap, on a copy of its appearance and material of its own.

        Materials are shared between shapes and a lightmap belongs to one geometry, so the shape's
        material is copied and the copy given the lightmap. Returns the shape, whose
        appearance is the copy.
        """
        appearance = shape.appearance
        if not appearance:
            raise ValueError('a shape needs an appearance and a material to carry a lightmap')
        material = appearance.material
        if not material or not hasattr(material, 'lightmap'):
            raise ValueError('a lightmap is carried by a PhysicalMaterial, not %s' % (type(material).__name__,))
        appearance = copy.copy(appearance)
        material = copy.copy(material)
        material.lightmap = self
        appearance.material = material
        shape.appearance = appearance
        return shape


def _top_first(source: Any) -> Optional[Image.Image]:
    """``source``'s image with its first row at texture coordinate 0, or None while it has none.

    An ``ImageTexture`` read from a file is flipped as X3D puts texture coordinate (0, 0) at an
    image's lower left; an image held in memory (``ImageDataTexture``) is not.
    """
    image: Optional[Image.Image] = getattr(source, 'image', None)
    if image is None:
        return None
    if getattr(source, 'url', None) and loadsensor.load_state(source) != loadsensor.LOADED:
        return None
    if not getattr(source, 'TOP_FIRST', False):
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return image


def _packed(first: Image.Image, second: Image.Image) -> Image.Image:
    """The two images as one RGBA image, the second beside the first and resampled to its size."""
    first = first.convert('RGBA')
    if second.size != first.size:
        second = second.resize(first.size, Image.Resampling.BILINEAR)
    second = second.convert('RGBA')
    return Image.fromarray(lightmapcoding.pack(np.asarray(first), np.asarray(second)), 'RGBA')


def nested_nodes(material: Any) -> Iterator[Any]:
    """The nodes a material is drawn from that are not its own fields: its lightmap."""
    found = getattr(material, 'lightmap', None)
    if found:
        yield found


def lightmap_of(material: Any) -> Optional[Lightmap]:
    """``material``'s :class:`Lightmap`, or None where it has none or is not a material that carries one."""
    found = getattr(material, 'lightmap', None)
    return found if isinstance(found, Lightmap) else None


def lightmap_strength(material: Any) -> float:
    """The factor a material's lightmap is read with: its ``lightmapStrength`` times its node's ``intensity``."""
    strength = float(getattr(material, 'lightmapStrength', 1.0) or 0.0)
    found = lightmap_of(material)
    return strength if found is None else strength * found.strength


def watch_all(holder: Any, nodes: Iterable[Any]) -> None:
    """Make ``holder`` clear when any of the lightmap ``nodes`` changes."""
    for item in nodes:
        item.watch(holder)


register(Lightmap)
