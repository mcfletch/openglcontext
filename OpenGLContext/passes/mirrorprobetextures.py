"""The pictures a mirror's probe is read from: textures, bound where the draw reads them.

A probe is one latitude-longitude picture (:func:`~OpenGLContext.passes.mirrorprobe.equirect`) that the
PBR program reads through the sampler that reads a frame's reflection atlas,
:data:`~OpenGLContext.passes.reflection.REFLECTION_UNIT`. A mirror with a probe draws no view of the scene,
so it has no use for the atlas on that unit; for the draws that read a probe the picture takes the unit's
place, and the draws after them get what was there back (:meth:`MirrorProbePictures.bind`,
:meth:`MirrorProbePictures.restore`). A probe takes no sampler of its own, which a program with every optional
part compiled in does not have to spare.

:class:`MirrorProbePictures` holds a texture for each probe a draw has asked for, by the key
:mod:`~OpenGLContext.passes.mirrorprobe` registered its picture under, and lets the least recently drawn
of :data:`KEPT` go. The picture is linear radiance without the camera's exposure, stored as ``RGBA16F`` with a
full chain of mip levels: a rough mirror reads a blurred level, where a probe's mips are the box filter of the
picture and not a prefiltered specular lobe. The textures are made and bound through
:mod:`OpenGLContext.render.resources`, so the pictures are the same on desktop OpenGL and OpenGL ES.
"""
from __future__ import annotations

import collections
import contextlib
import logging
import math
from collections.abc import Iterator
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import mirrorprobe
from OpenGLContext.passes.mirrorprobe import ProbeLookup
from OpenGLContext.passes.reflection import REFLECTION_UNIT
from OpenGLContext.render import resources
from OpenGLContext.render.device import (
    FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat, TextureKind, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.passes.layerguard import LayerGuard

__all__ = ['KEPT', 'MirrorProbePictures', 'set_mirror_probe']

log = logging.getLogger(__name__)

#: How many pictures a pass keeps on the GPU; the one least recently drawn with goes first.
KEPT = 16


class MirrorProbePictures:
    """A texture for each probe a draw has read, and what the reflection unit held before a probe took it"""

    def __init__(self) -> None:
        self._textures: 'collections.OrderedDict[str, tuple[TextureObject, int]]' = collections.OrderedDict()
        #: The key of the probe on the reflection unit, or None where the unit is the frame's.
        self.current: Optional[str] = None
        #: The texture the unit held when the first probe of a run of draws took it.
        self._displaced = 0
        #: Switches the probes off where the driver refuses a picture.
        self._guard = LayerGuard('mirror probes', logger=log)

    def __len__(self) -> int:
        return len(self._textures)

    @property
    def displacing(self) -> bool:
        """Whether a probe is on the reflection unit in place of what the frame bound there"""
        return self.current is not None

    def release(self) -> None:
        """Delete every texture"""
        held = [texture for texture, _levels in self._textures.values()]
        self._textures.clear()
        self.abandon()
        for texture in held:
            texture.delete()

    def abandon(self) -> None:
        """Forget that a probe is on the unit, for a caller that is about to bind what it wants there itself"""
        self.current = None
        self._displaced = 0

    def bind(self, key: str) -> Optional[int]:
        """Put the picture of probe ``key`` on the reflection unit, making its texture where it is not held.

        Returns its number of blurred levels, or None where no probe is registered under ``key``, or the
        driver refused its picture; the unit is left as it was then.
        """
        held = self._textures.get(key)
        if held is None:
            picture = mirrorprobe.image_for(key)
            if picture is None:
                return None
            held = self._guard.run(self._upload, picture)
            if held is None:
                return None
            self._textures[key] = held
            while len(self._textures) > KEPT:
                old, (texture, _levels) = self._textures.popitem(last=False)
                if old == self.current:
                    self.current = None
                texture.delete()
        else:
            self._textures.move_to_end(key)
        if self.current == key:
            return held[1]
        if self.current is None:
            resources.select_texture_unit(REFLECTION_UNIT)
            self._displaced = resources.bound_texture(TextureKind.TEXTURE_2D)
        held[0].bind(REFLECTION_UNIT)
        resources.select_texture_unit(0)
        self.current = key
        return held[1]

    def restore(self) -> None:
        """Put back on the reflection unit what the first probe displaced, where one has"""
        if self.current is None:
            return
        resources.bind_texture(TextureKind.TEXTURE_2D, self._displaced, REFLECTION_UNIT)
        resources.select_texture_unit(0)
        self.abandon()

    @staticmethod
    @contextlib.contextmanager
    def _on_unit() -> Iterator[None]:
        """The reflection unit active, and what it held and which unit was active put back after"""
        active = resources.active_texture_unit()
        resources.select_texture_unit(REFLECTION_UNIT)
        held = resources.bound_texture(TextureKind.TEXTURE_2D)
        try:
            yield
        finally:
            resources.bind_texture(TextureKind.TEXTURE_2D, held, REFLECTION_UNIT)
            resources.select_texture_unit(active)

    @classmethod
    def _upload(cls, picture: np.ndarray) -> tuple[TextureObject, int]:
        """The texture of ``picture``, an ``(H, W, 3)`` float16 array, and its blurred levels"""
        height, width = int(picture.shape[0]), int(picture.shape[1])
        levels = int(math.log2(min(width, height))) if min(width, height) > 1 else 0
        texels = np.ones((height, width, 4), np.float16)
        texels[..., :3] = picture
        with cls._on_unit():
            texture = resources.create_texture(TextureDescription(
                width, height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED,
                mip_levels=max(width, height).bit_length()))
            try:
                texture.write(texels)
                texture.set_sampling(SamplerDescription(
                    FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.LINEAR, WrapMode.REPEAT, WrapMode.CLAMP_TO_EDGE))
                texture.generate_mipmaps()
            except BaseException:
                texture.delete()
                raise
        return texture, levels


def set_mirror_probe(shader: Any, pictures: Optional[MirrorProbePictures], lookup: Optional[ProbeLookup],
                     program: Any = None) -> bool:
    """Have the next draws of ``program`` read ``lookup``'s probe, or none; whether one is read.

    ``shader`` is the PBR program, which declares ``planar_reflection_supported``; a program without the
    reflection sampler reads no probe. A ``lookup`` whose probe is not held, or given no ``pictures``, draws as a
    mirror with none, and the reflection unit is given back what it held.
    """
    if not getattr(shader, 'planar_reflection_supported', False):
        return False
    shader.flushDraws()
    levels = pictures.bind(lookup.key) if lookup is not None and pictures is not None else None
    if lookup is None or levels is None:
        if pictures is not None:
            pictures.restore()
        shader.set_mirror_probe(None, program=program)
        return False
    shader.set_mirror_probe(lookup, levels, program=program)
    return True
