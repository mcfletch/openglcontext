"""The bound Background of a device pass: the colour a frame is cleared to, the draws of its sky, ground, sides or
panorama, and the environment its panorama registers.

:class:`DeviceBackground` keeps the meshes and textures made for each Background node.
"""

from __future__ import annotations

import contextlib
import time
import functools
import logging
import weakref
from collections.abc import Callable, Iterable, Sequence
from typing import Any, NamedTuple, Optional, cast

import numpy as np

from OpenGLContext import gcpacing, lighting, renderoptions
from OpenGLContext.passes import (
    clipscope, glowlights, levelchoice, lightscope, localfog, shading, shadowmath, shapestate, tonemapping,
        webgpuglass, webgpuibl, webgpulayers, webgpuoit, webgpupick,
    shadowcascades, webgpurays, webgpurayshadows, webgpurayreflections, webgpurayocclusion, webgpugenerated,
        webgpunodes, webgpuparts, webgpuscatter, webgpuscene, webgpushadow, webgpuskin, webgpustate, webgpuzones,
        webgpumirrors, webgputemporal, webgpugbuffer, webgpumotion, webgpuambientocclusion, webgpureflections,
        webgpuscreenapply, webgpugi, webgpuraygi, webgpuframehistory, webgpulights, webgpulightbin, webgpulightstore,
        webgpuemitters, webgpuweather)
from OpenGLContext.passes import webgpuquality
from OpenGLContext.passes import devicemirrors, devicerayscene
from OpenGLContext.passes.devicedraw import (lets_through, CasterRun, Draw, Mesh, Planned,
    Resources, Step, oit_enabled, emits, placed_worlds)
from OpenGLContext.passes.devicepipelines import (
    FRAME_GROUP, GROUP_FRAMES, HDR_FORMAT, DevicePipelines, DrawSources, layers_fit)
from OpenGLContext.passes.devicereport import PassReport
from OpenGLContext.passes.devicestate import FrameState
from OpenGLContext.passes.deviceshadows import DeviceShadows
from OpenGLContext.passes.devicecrowds import DeviceCrowds
from OpenGLContext.passes.deviceshapes import DeviceShapes
from OpenGLContext.passes.deviceview import ShapeView, TextMode, ViewRequest, ViewShapes
from OpenGLContext.passes.devicestored import DeviceStored
from OpenGLContext.passes.devicenodes import DeviceNodes
from OpenGLContext.passes.deviceskin import DeviceSkin
from OpenGLContext.passes.devicetextures import DeviceTextures, Map
from OpenGLContext.passes.devicestatics import DeviceStatics
from OpenGLContext.passes import _flat
from OpenGLContext.passes import zonelayers
from OpenGLContext.passes import webgpufog
from OpenGLContext.passes import webgpugridlight
from OpenGLContext.passes import firstload
from OpenGLContext.passes import bloomkernel
from OpenGLContext.scenegraph.zone import ENVIRONMENT
from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.backends.webgpu.targets import begin_pass
from OpenGLContext.render.device import (
    BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, Device, Frame, Pipeline, RenderPassEncoder,
        Sampler, SamplerBinding, ShaderStages, Texture, TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render import slang
from OpenGLContext.render.framelist import FrameList
from OpenGLContext.render.state import PipelineState
from OpenGLContext.passes import quality
from OpenGLContext.passes import (priming, temporalaa, webgpuprepare, webgpuprobecapture, webgpuprobegrid, webgpustore,
                                  webgpuwatch, webgpuwater)
from OpenGLContext.passes.renderstats import RenderStats
from OpenGLContext.passes.webgpupassstate import PassReads, PassState
from OpenGLContext.scenegraph import billboard, instancedgl, texturemapping
from OpenGLContext.scenegraph.textureprojector import projector_matrix
from vrml.vrml97 import nodetypes
from vrml.x3d import binding
from vrml.x3d import nodes as x3dnodes
from vrml.x3d.scene import X3DScene

log = logging.getLogger(__name__)


#: A draw that has no material of its own (a background) reads white factors.
_PLAIN_FACTORS = {'base_color': (1.0, 1.0, 1.0), 'emissive': (0.0, 0.0, 0.0), 'metallic': 0.0, 'roughness': 1.0}


class DeviceBackground:
    """The backgrounds of a pass's frames, with what is made for each on one device."""

    def __init__(self, state: FrameState, textures: DeviceTextures) -> None:
        self.state = state
        self._textures = textures
        self._skies: 'weakref.WeakKeyDictionary[Any, tuple[np.ndarray, Mesh]]' = (
            weakref.WeakKeyDictionary())
        #: A Background's image sides (layout, the picture of each side, and a mesh and maps for each that has one),
        #: and an HDRBackground's panorama (the radiance it was made from, its cube and its map).
        self._faces: 'weakref.WeakKeyDictionary[Any, tuple[str, tuple, list[tuple[Mesh, Resources]]]]' = (
            weakref.WeakKeyDictionary())
        self._panoramas: 'weakref.WeakKeyDictionary[Any, tuple[np.ndarray, Mesh, Resources]]' = (
            weakref.WeakKeyDictionary())

    @staticmethod
    def follow_background(walked: Any, x3d_lit: bool) -> None:
        """Register the bound background's panorama as the environment, as the GL pass does.

        With ``x3d_lit``, a Background's sky and ground colours are an environment too
        (:func:`~OpenGLContext.passes.ibl.follow_background`).
        """
        from OpenGLContext.passes import ibl

        bound = binding.current_path([p for _n, p in walked.backgrounds])
        ibl.follow_background(None if bound is None else bound[-1], gradients=x3d_lit)

    def background_draws(self, device: Device, walked: Any, model_view: np.ndarray,
                         exposure: float) -> list[Draw]:
        """The draws of the bound Background: its sky and ground gradient, its image sides, or its panorama.

        A Background and a TextureBackground draw the gradient, then each side that has an image over
        it; a CubeBackground draws its sides alone and an HDRBackground its panorama.  Each is drawn
        at the far plane around the camera, whatever the camera's position.  ``exposure`` is the frame's.
        """
        path = binding.current_path([p for _n, p in walked.backgrounds])
        if path is None:
            return []
        node = path[-1]
        # Turned as the Transforms the background is in turn it; moved with the camera, wherever they put it.
        placed = _flat.background_matrix(webgpuscene.without_translation(model_view), path)
        draws: list[Draw] = []
        if hasattr(node, 'buildSphere'):
            gradient = self.gradient_draw(device, node, placed)
            if gradient is not None:
                draws.append(gradient)
        if hasattr(node, 'hasImages'):
            draws.extend(self.face_draws(device, node, placed))
        if hasattr(node, '_equirect'):
            panorama = self.panorama_draw(device, node, placed, exposure)
            if panorama is not None:
                draws.append(panorama)
        if not draws and not hasattr(node, 'buildSphere') and not hasattr(node, 'hasImages') \
                and not hasattr(node, '_equirect'):
            self.state.note('background:%s' % type(node).__name__, '%s is not drawn on WebGPU' % type(node).__name__)
        return draws

    @staticmethod
    def background_rotation(path: Any) -> np.ndarray:
        """The 4x4 rotation (row vectors) of the Transforms the background at the end of ``path`` is in."""
        turned = np.identity(4)
        turned[:3, :3] = np.asarray(path.transformMatrix(translate=0, scale=0, rotate=1), dtype=np.float64)[:3, :3]
        return turned

    @staticmethod
    def solid_background(walked: Any, default: tuple[float, float, float, float],
        shown: Optional[tonemapping.Display] = None,
                         hdr: bool = False) -> tuple[float, float, float, float]:
        """The colour the frame is cleared to: a bound SimpleBackground's ``color``, else ``default``.

        A frame drawn as linear HDR (``hdr``) is cleared to the linear colour that ``shown``'s curve and encoding turn
        into ``color``.
        """
        path = binding.current_path([p for _n, p in walked.backgrounds])
        node = None if path is None else path[-1]
        colour = getattr(node, 'color', None)
        if colour is None or hasattr(node, 'buildSphere') or hasattr(node, 'hasImages') or hasattr(node, '_equirect'):
            return default
        if hdr and shown is not None:
            colour = tonemapping.displayed_to_hdr(colour, shown)
        return (float(colour[0]), float(colour[1]), float(colour[2]), 1.0)

    @staticmethod
    def background_opacity(node: Any) -> float:
        """How opaque a Background's sky and ground are: 1 less its ``transparency``, in 0 to 1."""
        return float(min(max(1.0 - float(getattr(node, 'transparency', 0.0) or 0.0), 0.0), 1.0))

    def gradient_draw(self, device: Device, node: Any, placed: np.ndarray) -> Optional[Draw]:
        """The draw of a Background's sky and ground colours, blended at its opacity; None where it has none or is
        clear."""
        opacity = self.background_opacity(node)
        if opacity <= 0.0:
            return None
        colours = np.asarray(node.colorSet(), dtype=np.float64)
        held = self._skies.get(node)
        if held is None or not np.array_equal(held[0], colours):
            built = webgpuscene.background_mesh(node)
            if built is None:
                return None
            positions, shades, corners = built
            data = np.concatenate([positions, shades], axis=1).astype(np.float32).tobytes()
            held = self._skies[node] = (colours.copy(), Mesh(device, None, (data, len(positions), corners)))
        block = webgpuscene.pack_object(placed, _PLAIN_FACTORS, opacity, 0, False)
        return Draw(held[1], block, None, 'none', 'ccw', opacity < 1.0, 0.0, background=True)

    def face_draws(self, device: Device, node: Any, placed: np.ndarray) -> list[Draw]:
        """A draw for each side of a Background that has an image, blended over what is drawn before it."""
        from OpenGLContext.scenegraph import cubebackground  # noqa: PLC0415 the background module imports GL

        layout = str(getattr(node, 'faceLayout', 'X3D'))
        sides = [getattr(node, name) for name in cubebackground.FACES]
        pictures = tuple(getattr(side, 'image', None) if cubebackground.has_image(side) else None for side in sides)
        held = self._faces.get(node)
        if held is None or held[0] != layout or any(a is not b for a, b in zip(held[1], pictures)):
            made: list[tuple[Mesh, Resources]] = []
            state = webgpuscene.SamplerState('linear', 'linear', 'linear', 'clamp', 'clamp', True)
            sampler = self._textures.sampler_for(device, state)
            for name, side, picture in zip(cubebackground.FACES, sides, pictures):
                texels = webgpuscene.texture_texels(side) if picture is not None else None
                if texels is None:
                    continue
                mesh = Mesh(device, None, (webgpuscene.face_vertices(name, layout), 4, webgpuscene.FACE_INDICES))
                texture = self._textures.upload_texture(device, texels, True)
                made.append((mesh, self._textures.resources_for(device, {'baseColor': Map(texture, sampler)})))
            held = self._faces[node] = (layout, pictures, made)
        block = webgpuscene.pack_object(placed, _PLAIN_FACTORS, 1.0, webgpuscene.MAP_BITS['baseColor'], False)
        mapping = webgpuscene.mapping_bytes(texturemapping.IDENTITY)
        return [Draw(mesh, block, resources, 'none', 'ccw', True, 0.0, kind='face', mapping=mapping)
                for mesh, resources in held[2]]

    def panorama_draw(self, device: Device, node: Any, placed: np.ndarray, exposure: float) -> Optional[Draw]:
        """The draw of an HDRBackground's panorama, at the exposure the node, the context and the frame give; None until
        it loads."""
        radiance = node._equirect
        if radiance is None:
            return None
        held = self._panoramas.get(node)
        if held is None or held[0] is not radiance:
            prepared = webgpuibl.prepared_panorama(radiance)
            texels = webgpuscene.half_panorama(radiance) if prepared is None else prepared.levels[0]
            height, width = texels.shape[:2]
            texture = device.create_texture(
                width, height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
            texture.write(texels)
            sampler = self._textures.sampler_for(device, webgpuscene.SamplerState('linear', 'linear', 'linear',
                'repeat', 'clamp', False))
            mesh = Mesh(device, None, (webgpuscene.SKYBOX_POSITIONS.tobytes(), 8, webgpuscene.SKYBOX_INDICES))
            held = self._panoramas[node] = (
                radiance, mesh, self._textures.resources_for(device, {'baseColor': Map(texture, sampler)}))
        scale = float(node._effective_exposure(TextMode(self.state.context))) * exposure
        block = (webgpuscene.matrix_bytes(placed) + webgpuscene.normal_matrix_bytes(placed)
                 + webgpuscene.panorama_tail(scale))
        mapping = webgpuscene.mapping_bytes(texturemapping.IDENTITY)
        return Draw(held[1], block, held[2], 'none', 'ccw', False, 0.0, kind='panorama', mapping=mapping)
