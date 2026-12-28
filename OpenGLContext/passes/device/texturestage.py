"""The textures and samplers of a device pass: the pictures of texture nodes and movies, the generated textures, and the
sets a lit draw binds.

:class:`DeviceTextures` keeps each for as long as the node it was made from is held, and the one-texel stand-ins a draw
binds where it has no picture.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import weakref
from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.passes.device import rayrecords, generatedtargets, nodedrawers, framescene
from OpenGLContext.passes.device.framedraws import (Layers, Resources, Static)
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.render.device import (
    Device, Sampler, Texture, TextureFormat, TextureUsage,
)
from OpenGLContext.passes.device import readahead
from OpenGLContext.scenegraph.texturelayers import MAX_LAYERS
from vrml.x3d import nodes as x3dnodes

log = logging.getLogger(__name__)


def picture_texture(device: Device, pictures: Sequence[np.ndarray], mips: bool, layers: int = 0, cube: bool = False,
                    counted: Optional[rayrecords.AlphaCounts] = None) -> Texture:
    """A device texture holding ``pictures``, one a layer and all of one size, with every mip level where ``mips``.

    The levels are made as :func:`~OpenGLContext.passes.device.nodedrawers.write_pictures` makes them.  ``counted`` is the
    alpha of the first picture where it was counted ahead (:func:`~OpenGLContext.passes.device.rayrecords.count_alpha`).
    """
    height, width = pictures[0].shape[:2]
    levels = max(width, height).bit_length() if mips else 1
    made = device.create_texture(width, height, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                 layers=layers, cube=cube, mip_levels=levels)
    nodedrawers.write_pictures(device, made, pictures, levels)
    if not layers and not cube:
        rayrecords.note_alpha(made, pictures[0], counted)
    return made


class Map(NamedTuple):
    """One material map on the device: its texture and sampler, and the width of the picture it was made from (0 for a
    texture drawn by the device)."""

    texture: Texture
    sampler: Sampler
    width: int = 0


#: Where a context's cache keeps what was uploaded of a texture node's picture, until its image is set.
_PICTURE_KEY = 'webgpu.picture'


class _Picture(NamedTuple):
    """The texture made of a node's picture: the device it is on, the picture's ``(width, height)``, and whether it has
    mips."""

    device: Device
    size: tuple[int, int]
    mips: bool
    texture: Texture


class DeviceTextures:
    """The textures and samplers of a pass, kept from frame to frame on one device."""

    def __init__(self, state: FrameState) -> None:
        self.state = state
        self.context = state.context
        #: Each movie's texture: the device, the picture's size, the number of the frame in it and its mip levels.
        self._movies: 'weakref.WeakKeyDictionary[Any, tuple[Device, tuple[int, int], int, int, Texture]]' = (
            weakref.WeakKeyDictionary())
        self.uploads: 'weakref.WeakKeyDictionary[Any, tuple[tuple, bool, Texture]]' = (
            weakref.WeakKeyDictionary())
        #: The texture and sampler sets of lit draws, held for as long as a shape holds one.
        self.resources: 'weakref.WeakValueDictionary[tuple, Resources]' = weakref.WeakValueDictionary()
        #: Line and point vertices on the device, with the bytes they were made from.
        self.samplers: dict[Any, Sampler] = {}
        self._white: Optional[Texture] = None
        self._white_array: Optional[Texture] = None
        #: The one-texel textures of a draw with no texture layers, and the cubes and volumes of the layers that have
        #: them.
        self._no_layers: Optional[Layers] = None
        self._layer_textures: 'weakref.WeakKeyDictionary[Any, tuple[tuple, Texture]]' = weakref.WeakKeyDictionary()
        #: The target each generated texture is drawn into, the schedule that says which are drawn this frame, and
        #: whether
        #: the plan being made is a face of a cube, whose rows run as GL's do and whose triangles wind the other way.
        self.generated: 'weakref.WeakKeyDictionary[Any, Any]' = weakref.WeakKeyDictionary()
        self.schedule: Optional[Any] = None

    def resources_for(self, device: Device, maps: dict[str, Optional[Map]],
                      extension: Optional[tuple[Texture, Sampler]] = None,
                      layers: Optional[Layers] = None) -> Resources:
        """The textures and samplers of a draw's maps, a white texture where it has none, shared with draws that read
        the same.

        ``extension`` is the array of extension maps and its sampler (:meth:`extension_maps`); a one-texel
        array where the draw has none.  ``layers`` are the textures of its texture layers (:meth:`layer_resources`);
        one-texel ones where it has none.
        """
        white, plain = self.white(device), self.sampler_for(device, None)
        wanted = [maps.get(channel) for channel in framescene.MAP_CHANNELS]
        textures = tuple(found.texture if found is not None else white for found in wanted)
        samplers = tuple(found.sampler if found is not None else plain for found in wanted)
        if extension is None:
            extension = (self.white_array(device), plain)
        if layers is None:
            layers = self.no_layers(device)
        key = textures + samplers + extension + layers.textures + layers.samplers + (layers.cube, layers.volume)
        held = self.resources.get(key)
        if held is None:
            held = self.resources[key] = Resources(textures, samplers, extension, layers)
        return held

    def no_layers(self, device: Device) -> Layers:
        """The textures of a draw with no texture layers: one white texel of each kind."""
        if self._no_layers is None:
            white, plain = self.white(device), self.sampler_for(device, None)
            cube = device.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST,
                                         layers=6, cube=True)
            volume = device.create_texture(1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED
                | TextureUsage.COPY_DST, depth=1)
            for layer in range(6):
                cube.write(np.full((1, 1, 4), 255, dtype=np.uint8), layer=layer)
            volume.write(np.full((1, 1, 4), 255, dtype=np.uint8))
            self._no_layers = Layers((white,) * MAX_LAYERS, (plain,) * MAX_LAYERS, cube, volume)
        return self._no_layers

    def generated_schedule(self) -> Any:
        """The schedule of this pass's generated textures: which are due and where their wearers stand."""
        if self.schedule is None:
            from OpenGLContext.passes.generatedtextures import (  # noqa: PLC0415 the GL module reads GL's names
                GeneratedSchedule,
            )

            self.schedule = GeneratedSchedule()
        return self.schedule

    def generated_target(self, device: Device, node: Any, static: Optional[Static]) -> Any:
        """The target ``node`` (a ``GeneratedCubeMapTexture`` or a ``RenderedTexture``) is drawn into, made when it is
        first asked for.

        A cube is a :class:`~OpenGLContext.passes.device.generatedtargets.CubeTarget`, a picture a
        :class:`~OpenGLContext.passes.device.generatedtargets.PictureTarget`.  It is made again when the node's size changes,
        and
        ``static`` is made again with it.  The shape wearing the node asks for it to be drawn
        (:meth:`generated_schedule`).
        """
        from OpenGLContext.windowsystem.devicewindow import DEPTH_FORMAT

        cube = isinstance(node, x3dnodes.GeneratedCubeMapTexture)
        size: Any = max(1, int(node.size)) if cube else (max(1, int(node.width)), max(1, int(node.height)))
        held = self.generated.get(node)
        if held is None or held.size != size:
            held = self.generated[node] = (generatedtargets.CubeTarget(device, size, DEPTH_FORMAT) if cube
                                            else generatedtargets.PictureTarget(device, size[0], size[1], DEPTH_FORMAT))
        if isinstance(held, generatedtargets.PictureTarget):
            # The picture that is read is the depth's where the node says so; a shape is made again when the field is
            # set.
            held.depth_map = bool(getattr(node, 'depthMap', False))
        if static is not None:
            static.generated.append(node)
            static.sources.append((functools.partial(self.generated.get, node), held))
        return held

    @staticmethod
    def depth_sampler(state: framescene.SamplerState) -> framescene.SamplerState:
        """``state`` for a depth picture: filtered between its texels, with no mip levels and its edge texels held, as
        GL's depth texture is."""
        return state._replace(mips=False, wrap_s='clamp', wrap_t='clamp')

    def cube_texture(self, device: Device, node: Any, faces: list[np.ndarray], mips: bool) -> Texture:
        """A cube map's six faces (top row first, in GL's order) as one cube on the device, with its mip levels where
        ``mips``."""
        rgba = [framescene.rgba_of(face) for face in faces]
        key = (mips, tuple(hashlib.blake2b(face.tobytes(), digest_size=16).digest() for face in rgba))
        held = self._layer_textures.get(node)
        if held is not None and held[0] == key:
            return held[1]
        made = picture_texture(device, rgba, mips, layers=6, cube=True)
        self._layer_textures[node] = (key, made)
        return made

    def volume_texture(self, device: Device, node: Any, data: np.ndarray) -> Texture:
        """A ``(depth, height, width, channels)`` volume as a 3D texture on the device, with the one mip level it is
        read at."""
        rgba = np.stack([framescene.rgba_of(each) for each in data])
        key = (False, hashlib.blake2b(rgba.tobytes(), digest_size=16).digest())
        held = self._layer_textures.get(node)
        if held is not None and held[0] == key:
            return held[1]
        depth, height, width = rgba.shape[:3]
        made = device.create_texture(width, height, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED
            | TextureUsage.COPY_DST, depth=depth)
        for index in range(depth):
            made.write(rgba[index], layer=index)
        self._layer_textures[node] = (key, made)
        return made

    def white_array(self, device: Device) -> Texture:
        """The one-layer array of one white texel an extension-less draw binds."""
        if self._white_array is None:
            self._white_array = device.create_texture(
                1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST, layers=1)
            self._white_array.write(np.full((1, 1, 4), 255, dtype=np.uint8))
        return self._white_array

    def white(self, device: Device) -> Texture:
        """The 1x1 white texture an untextured draw binds."""
        if self._white is None:
            self._white = device.create_texture(
                1, 1, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
            self._white.write(np.full((1, 1, 4), 255, dtype=np.uint8))
        return self._white

    def picture_of(self, device: Device, node: Any) -> Optional[tuple[Texture, framescene.SamplerState, int]]:
        """The device texture of ``node``'s picture, how it is sampled and the picture's width; None where the node has
        no pixels.

        The pixels are read when the node's picture is first drawn, when its ``image`` is set, and when its
        sampling comes to want mips or to want none.
        """
        cache = self.state.context.cache
        held = cache.getData(node, _PICTURE_KEY)
        if held is not None and held.device is device:
            state = framescene.sampler_state(node, held.size)
            if state.mips == held.mips:
                return held.texture, state, held.size[0]
        ready = readahead.take_picture(node)
        texels = framescene.texture_texels(node) if ready is None else ready.texels
        if texels is None:
            return None
        size = (texels.shape[1], texels.shape[0])
        state = framescene.sampler_state(node, size)
        texture = self.texture_for(device, node, texels, state.mips, None if ready is None else ready.digest, None
            if ready is None else ready.alpha)
        cache.holder(node, _Picture(device, size, state.mips, texture), _PICTURE_KEY).depend(node, 'image')
        readahead.read(node)
        return texture, state, size[0]

    def movie_of(self, device: Device, node: Any, static: Static) -> Optional[tuple[Texture, framescene.SamplerState,
        int]]:
        """:meth:`picture_of` for a ``MovieTexture``.

        ``static`` asks for the texture again each frame it is drawn, which is when a new frame is written into it, and
        is
        made again when the texture is another one.
        """
        read = functools.partial(self.movie_texture, device, node)
        texture = read()
        static.sources.append((read, texture))
        if texture is None:
            return None
        width = self._movies[node][1][0]
        return texture, framescene.sampler_state(node, self._movies[node][1]), width

    def movie_texture(self, device: Device, node: Any) -> Optional[Texture]:
        """The device texture holding ``node``'s movie at this moment; None where no frame of it is drawn."""
        frame = node.hostFrame(self.state.context)
        if frame is None:
            return None
        serial, pixels = frame
        size = (pixels.shape[1], pixels.shape[0])
        mips = framescene.sampler_state(node, size).mips
        levels = max(size).bit_length() if mips else 1
        held = self._movies.get(node)
        if held is None or held[0] is not device or held[1] != size or held[3] != levels:
            texture = picture_texture(device, [pixels], mips)
        else:
            texture = held[4]
            if held[2] != serial:
                nodedrawers.write_pictures(device, texture, [pixels], levels)
        self._movies[node] = (device, size, serial, levels, texture)
        return texture

    def texture_for(self, device: Device, node: Any, texels: np.ndarray, mips: bool = True,
                    digest: Optional[bytes] = None, counted: Optional[rayrecords.AlphaCounts] = None) -> Texture:
        """``node``'s texture on the device, made again when its texels change.

        With ``mips`` the texture has every mip level (:func:`picture_texture`).  The texels are known
        by their shape and a digest, so the pass holds no copy of the picture; ``digest`` is
        :func:`~OpenGLContext.passes.device.readahead.digest_of` the texels where it has been worked out, and ``counted``
        their alpha where that was.
        """
        key = (texels.shape, digest or readahead.digest_of(texels))
        held = self.uploads.get(node)
        if held is not None and held[1] == mips and held[0] == key:
            return held[2]
        made = self.upload_texture(device, texels, mips, counted)
        self.uploads[node] = (key, mips, made)
        return made

    @staticmethod
    def upload_texture(device: Device, texels: np.ndarray, mips: bool,
        counted: Optional[rayrecords.AlphaCounts] = None) -> Texture:
        """A device texture of ``texels``, with its mip levels where ``mips``."""
        return picture_texture(device, [texels], mips, counted=counted)

    def sampler_for(self, device: Device, state: Optional[framescene.SamplerState]) -> Sampler:
        """The sampler of ``state`` (see :func:`~OpenGLContext.passes.device.framescene.sampler_state`); repeating and linear
        for None."""
        if state is None:
            state = framescene.sampler_state(None)
        if state not in self.samplers:
            self.samplers[state] = device.create_sampler(
                filter=state.filter, wrap=state.wrap_s, wrap_t=state.wrap_t, min_filter=state.min_filter,
                mipmap=state.mipmap, mip_levels=None if state.mips else 1)
        return self.samplers[state]
