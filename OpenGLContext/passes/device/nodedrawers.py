"""Nodes that draw through renderers of their own, on a render device.

Terrain, vegetation, particles and the other layers of ``scenegraph/`` do not draw through the lit surface shader:
each has its own program, buffers and instancing.  On desktop GL the node makes those objects itself (``GLLayer``).  On
WebGPU a :class:`NodeDrawer` makes them for one node on one device, and the frame asks it for the draws of each part
it draws (:meth:`NodeDrawer.draws`) and of each shadow map (:meth:`NodeDrawer.shadow_draws`).

A drawer is found by the class of the node (:func:`register`, :func:`drawer_class`).  The classes are named by
module path and imported when a node of that class is first drawn, so a scene without them loads none of their code.

What a drawer is given of the frame is a :class:`NodeFrame`: the camera, the projection in WebGPU's clip space, the
display (exposure and tone curve) and the fog, as the lit surfaces are drawn with.  What it gives back is
:class:`NodeDraw` objects, each of which records itself into a render pass for the :class:`NodeTarget` formats of that
pass.  A drawer writes its uniforms as it plans the draws, into a :class:`UniformRing` it keeps, so every draw of a
frame has a block of its own however many parts and maps the node is drawn in.
"""
from __future__ import annotations

import importlib
import weakref
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, field
from typing import Any, NamedTuple, Optional, TypeVar

import numpy as np

from OpenGLContext.passes.device import framescene, changewatch
from OpenGLContext.render.device import (
    Buffer, BufferUsage, ComputePassEncoder, Device, RenderPassEncoder, Texture, TextureFormat,
)

__all__ = [
    'DISPLAY_BYTES', 'NodeDraw', 'NodeDrawer', 'NodeFrame', 'NodeTarget', 'SharedResources', 'UniformRing',
    'VertexRing', 'clip_of',
    'display_block', 'drawer_class', 'drawer_class_of', 'front_face_of', 'register', 'RayProxies', 'write_pictures',
]

#: Node classes (by ``module.Class`` name, matched against the names in a node's method resolution order) and the drawer
#: each has, as ``module:Class``.
_DRAWERS: dict[str, str] = {}
_RESOLVED: dict[type, Optional[type]] = {}

#: What a :meth:`NodeFrame.shared` maker answers.
_Made = TypeVar('_Made')


def register(node_class: str, drawer: str) -> None:
    """Draw nodes of ``node_class`` (``package.module.Class``, and its subclasses) with ``drawer``
    (``package.module:Class``).
    """
    _DRAWERS[node_class] = drawer
    _RESOLVED.clear()


def drawer_class(node: Any) -> Optional[type]:
    """The :class:`NodeDrawer` class that draws ``node``, or None for a node that has none."""
    return drawer_class_of(type(node))


def drawer_class_of(cls: type) -> Optional[type]:
    """The :class:`NodeDrawer` class that draws nodes of ``cls``, or None.

    The answer for a class is kept, so a frame asks the registry once for each class it meets.
    """
    try:
        return _RESOLVED[cls]
    except KeyError:
        pass
    found: Optional[type] = None
    for each in cls.__mro__:
        path = _DRAWERS.get('%s.%s' % (each.__module__, each.__qualname__))
        if path is not None:
            module, _, name = path.partition(':')
            found = getattr(importlib.import_module(module), name)
            break
    _RESOLVED[cls] = found
    return found


def write_pictures(device: Device, texture: Texture, pictures: Sequence[np.ndarray], levels: int) -> None:
    """Write ``pictures`` into the layers of ``texture``, one a layer, and make its ``levels`` mip levels from them.

    The device makes the levels where it can (:attr:`~OpenGLContext.render.device.Device.generates_mipmaps`): a game's
    pictures take it milliseconds and the processor seconds.  Elsewhere
    :func:`~OpenGLContext.passes.device.framescene.mip_chain` makes them, a picture of an sRGB texture averaged as
    light.
    """
    on_device = levels > 1 and device.generates_mipmaps
    for layer, picture in enumerate(pictures):
        if levels > 1 and not on_device:
            for level, data in enumerate(framescene.mip_chain(picture, srgb=texture.format.is_srgb)):
                texture.write(data, level=level, layer=layer)
        else:
            texture.write(picture, layer=layer)
    if on_device:
        device.generate_mipmaps(texture)


@dataclass(frozen=True)
class NodeTarget:
    """The formats of the render pass a node draw is recorded into; ``color_format`` is None for a shadow map's depth
    pass.
    """

    color_format: Optional[TextureFormat]
    depth_format: TextureFormat
    shadow: bool = False
    #: The pass's depth texture where the pass binds it read-only (:attr:`NodeDraw.reads_depth`), else None.
    depth: Optional[Texture] = None
    #: Whether the pass is the pick's, which draws an id into ``color_format`` and a window depth into
    #: ``extra_formats``, tested against ``depth_format``; its ``depth`` is then the colour pass's depth buffer,
    #: sampled.
    pick: bool = False
    extra_formats: tuple[TextureFormat, ...] = ()
    #: Whether the pass is the G-buffer's (:mod:`~OpenGLContext.passes.device.gbuffertargets`): the draws that write it
    #: (:attr:`NodeDraw.gbuffer`) record a fragment entry that writes ``color_format`` and ``extra_formats``, depth
    #: tested for equality against the depth the colour passes left.
    gbuffer: bool = False


@dataclass
class NodeFrame:
    """The part of a frame a node is drawn in.

    ``model_view`` is the camera (world to eye) and ``projection`` the lens, both row-vector 4 by 4; ``clip`` is
    ``projection`` with its depth range turned to WebGPU's 0 to 1 and, for a cube face, its y turned over. ``exposure``,
    ``tone`` (the tone curve's code), ``linear`` (colours are written encoded to sRGB) and ``document`` are the display
    of :mod:`~OpenGLContext.passes.tonemapping`; ``fog`` is ``(mode, density, colour)`` as the lit surfaces are fogged.
    ``mirrored`` is whether the part turns the winding of what it draws.  ``serial`` counts the frames drawn, so a
    drawer's :class:`UniformRing` starts over once a frame.  ``origin`` is the lower left corner of the part in the
    window (``size`` is its width and height), ``scopes`` the masks of the lights each path is outside of and ``clips``
    the frame's :class:`~OpenGLContext.passes.clipscope.ClipPlanes`, ``view`` the
    :class:`~OpenGLContext.multiview.views.View` of a part drawn for one (None for the frame's whole window) and
    ``fog_bound`` whether the scene binds a Fog, which ``fog`` is where it is and the engine's haze where it is not.
    """

    device: Device
    model_view: np.ndarray
    projection: np.ndarray
    clip: np.ndarray
    exposure: float
    tone: int
    linear: bool
    document: bool
    fog: tuple[int, float, Sequence[float]]
    size: tuple[int, int]
    mirrored: bool = False
    serial: int = 0
    #: Whether the frame is drawn as linear HDR for the bloom composite to tone-map.
    hdr: bool = False
    #: The frame's lights in eye space (``framescene.LightRecord``), the headlight last, for a layer that is lit by
    #: X3D's rules.
    lights: Sequence[Any] = ()
    #: The height of the window the frame is drawn into, which a fragment's position is counted from the bottom of.
    window_height: int = 0
    origin: tuple[int, int] = (0, 0)
    scopes: Optional[Any] = None
    clips: Optional[Any] = None
    view: Optional[Any] = None
    fog_bound: bool = False
    #: Whether the context has the ``weather`` option on, which a ``Weather`` node draws its rain by.
    weather: bool = False
    #: The radiance of the environment averaged over the sphere, which the rain in the open is lit by; black where the
    #: frame has no panorama.
    sky_light: tuple[float, float, float] = (0.0, 0.0, 0.0)
    #: Answers ``(frame block, lights, tile lists)`` of the view as the lit surfaces read them, once the frame's lights
    #: are written (a drawer calls it as it records), or None where the frame has no light buffers.
    lighting: Optional[Callable[[], Optional[tuple[bytes, Buffer, Buffer]]]] = None
    _planes: Optional[np.ndarray] = None
    #: What the frame's drawers work out from the frame alone, by name; see :meth:`shared`.
    _shared: dict[Hashable, Any] = field(default_factory=dict, repr=False, compare=False)

    def shared(self, name: Hashable, make: Callable[[], _Made]) -> _Made:
        """The answer ``make`` gives for ``name``, made by the first drawer of this frame that asks and handed to the
        rest.

        ``make`` reads only the frame and what ``name`` holds, so every drawer asking gets the answer it would have made
        itself.
        """
        try:
            found: _Made = self._shared[name]
        except KeyError:
            found = self._shared[name] = make()
        return found

    def frustum_planes(self) -> np.ndarray:
        """The six planes of the view, ``(6, 4)`` float32 in world space, each keeping the points where ``dot(n, p) + d
        >= 0``.
        """
        if self._planes is None:
            from OpenGLContext import frustum

            held = frustum.Frustum.fromViewingMatrix(np.dot(self.model_view, self.projection).astype('f'), normalize=1)
            self._planes = np.asarray(held.planes, np.float32).reshape(-1, 4)
        return self._planes


class NodeDraw:
    """One draw of a node: ``record(encoder, target)`` puts it in a render pass.

    ``depth`` is the eye-space z of the node's origin, which orders ``blended`` draws farthest first.  The frame calls
    ``compute`` with the encoder of one compute pass that precedes every render pass of the frame.  A draw with
    ``reads_depth`` samples the frame's depth buffer: it is recorded into a pass that holds the depth read-only and
    :attr:`NodeTarget.depth` is that texture; it is blended and writes no depth.  ``pick``, where a draw can be picked,
    records it into the pick pass (``pick(encoder, target, ident)``), writing the id ``ident`` where the node is hit.  A
    draw with ``gbuffer`` is opaque and can record itself into the G-buffer pass (a target with
    :attr:`NodeTarget.gbuffer`), where it writes the surface the screen-space passes read.
    """

    def __init__(self, record: Callable[[RenderPassEncoder, NodeTarget], None], depth: float = 0.0,
                 blended: bool = False, compute: Optional[Callable[[ComputePassEncoder], None]] = None,
                 reads_depth: bool = False,
                 pick: Optional[Callable[[RenderPassEncoder, NodeTarget, int], None]] = None,
                 gbuffer: bool = False) -> None:
        self.record = record
        self.pick = pick
        self.gbuffer = gbuffer
        self.depth = depth
        self.blended = blended
        self.reads_depth = reads_depth
        #: Work that has to be recorded before the frame's render passes, in a compute pass: a cull that writes what
        #: ``record`` draws from.
        self.compute = compute
        #: The renderer that made the draw, which the frame sets: a draw that raises as it is recorded has this
        #: renderer's node left out.
        self.drawer: Optional[NodeDrawer] = None


class SharedResources:
    """Resources that nodes of one device share, kept for as long as the object they are made for is.

    Terrain tiles share the textures of one ground shading, so the first tile to draw makes them and the others find
    them: ``found(key, make)`` answers what was made for ``key`` (an object, held weakly), calling ``make()`` where
    there is nothing.  ``changes``, where the pass has one, counts the signals of the nodes a drawer watches
    (:meth:`~OpenGLContext.passes.device.changewatch.Changes.stamp`).
    """

    def __init__(self, changes: Optional[changewatch.Changes] = None) -> None:
        self.changes = changes
        self._held: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()

    def found(self, key: Any, make: Callable[[], Any]) -> Any:
        """What ``make()`` made for ``key``, made again only when ``key`` has no resource."""
        try:
            return self._held[key]
        except KeyError:
            made = self._held[key] = make()
            return made


class RayProxies(NamedTuple):
    """What a node that is drawn from its own buffers puts in the ray scene: ``items`` is ``(mesh, world, material)``
    for each placement of a proxy mesh, a :class:`~OpenGLContext.passes.device.rayrecords.HitMaterial` for the material,
    and ``token`` is equal while the same are placed."""

    token: tuple
    items: Callable[[], Sequence[tuple[Any, np.ndarray, Any]]]


class NodeDrawer:
    """The WebGPU renderer of one node: its resources and its draws."""

    #: Whether the node casts shadows, as ``shadow_draws`` answers.
    casts = False

    def __init__(self, device: Device, node: Any, shared: SharedResources) -> None:
        self.device = device
        self._node = weakref.ref(node)
        self.shared = shared

    @property
    def node(self) -> Any:
        """The node this drawer draws, held weakly: the pass keeps a drawer under its node as a weak key, and a drawer
        that held its key would keep the node alive.
        """
        node = self._node()
        if node is None:
            raise ReferenceError('the node of this drawer has been freed')
        return node

    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        """The draws of the node, reached by ``path``, in the part ``frame`` describes; none where it is not drawn."""
        return []

    def shadow_draws(self, frame: NodeFrame, path: Any, view: np.ndarray, clip: np.ndarray,
                     size: int) -> list[NodeDraw]:
        """The draws of the node into one shadow map of ``size`` texels a side: ``view`` is world to light, ``clip`` the
        map's projection in WebGPU's clip space.
        """
        return []

    def ray_proxies(self, path: Any) -> Optional[RayProxies]:
        """The meshes the node stands for in the ray scene, placed where the node is reached by ``path``, or None for a
        node that has none.

        The node's own draws are made on the device from buffers a ray query cannot read; a proxy is what rays meet in
        their place.
        """
        return None

    def shadow_key(self, path: Any) -> Optional[tuple[tuple, tuple]]:
        """What :meth:`shadow_draws` of ``path`` is made from, as ``(objects, values)``, or None where that is not
        known.

        A shadow map drawn from the same objects (compared by identity: a matrix, a mesh) and values (compared by value)
        as the frame before holds what the draws would draw.  None, the answer of a node that moves by something no
        field says, has its maps drawn every frame.
        """
        return None

    def release(self) -> None:
        """Let go of the resources the drawer holds."""


class UniformRing:
    """The uniform blocks of a frame's draws of one node, in one buffer, a block to each ``uniform_alignment`` step.

    :meth:`begin` starts the ring over for a new frame.  :meth:`add` writes a block and answers the buffer and the byte
    offset the draw reads it at.  A ring that fills makes a larger buffer and leaves the draws already planned with
    the one they hold, so nothing already recorded changes.
    """

    def __init__(self, device: Device, block_bytes: int, blocks: int = 8) -> None:
        self.device = device
        self.block_bytes = block_bytes
        align = device.uniform_alignment
        self.stride = -(-block_bytes // align) * align
        self._blocks = blocks
        self.buffer = device.create_buffer(BufferUsage.UNIFORM, size=self.stride * blocks)
        self._used = 0
        self._serial = -1

    def begin(self, serial: int) -> None:
        """Start over where ``serial`` is a frame this ring has not drawn."""
        if serial != self._serial:
            self._serial = serial
            self._used = 0

    def add(self, block: bytes) -> tuple[Buffer, int]:
        """Write ``block`` (at most ``block_bytes`` long) and answer ``(buffer, offset)`` of it."""
        if len(block) > self.block_bytes:
            raise ValueError('a %d byte block does not fit a ring of %d byte blocks' % (len(block), self.block_bytes))
        if self._used == self._blocks:
            self._blocks *= 2
            self.buffer = self.device.create_buffer(BufferUsage.UNIFORM, size=self.stride * self._blocks)
            self._used = 0
        offset = self._used * self.stride
        self._used += 1
        self.buffer.write(block, offset)
        return self.buffer, offset


class VertexRing:
    """The vertices of a frame's draws of one kind, in one buffer: each draw is a range of vertices, drawn with
    ``first_vertex``.

    :meth:`add` writes ``(n, floats)`` rows for the frame ``serial`` and answers the buffer and the vertex the rows
    start at.  A buffer that fills is replaced by a larger one, and the draws already staged keep the one they were
    written to.  A new frame starts over.
    """

    def __init__(self, device: Device) -> None:
        self.device = device
        self._buffer: Optional[Buffer] = None
        self._capacity = 0
        self._used = 0
        self._serial = -1

    def add(self, serial: int, rows: np.ndarray) -> tuple[Buffer, int]:
        if serial != self._serial:
            self._serial, self._used = serial, 0
        rows = np.ascontiguousarray(rows, np.float32)
        stride = rows.shape[1] * 4
        if self._buffer is None or self._used + len(rows) > self._capacity:
            self._capacity = max(2 * self._capacity, self._used + len(rows), 512)
            self._buffer = self.device.create_buffer(BufferUsage.VERTEX, size=self._capacity * stride)
            self._used = 0
        first = self._used
        self._buffer.write(rows, first * stride)
        self._used += len(rows)
        return self._buffer, first


#: The bytes of :func:`display_block`.
DISPLAY_BYTES = 48


def display_block(frame: NodeFrame, scene_fog_only: bool = False) -> bytes:
    """The display and fog of ``frame`` as the three ``float4`` of ``_layer_display.slang``'s ``LayerDisplay``.

    The rows are ``(exposure, tone curve code, 1 where colours are written encoded to sRGB, 1 for a document)``, the fog
    colour with its density, and the fog mode in x with 1 in y where the frame is linear HDR.  With ``scene_fog_only``
    the fog is the scene's own Fog and none where the scene binds none, which is how a volume and a grid are fogged; a
    layer is fogged by the engine's haze where there is no Fog.
    """
    mode, density, colour = frame.fog if frame.fog_bound or not scene_fog_only else (0, 0.0, (0.0, 0.0, 0.0))
    return np.array([
        frame.exposure, frame.tone, 1.0 if frame.linear else 0.0, 1.0 if frame.document else 0.0,
        colour[0], colour[1], colour[2], density,
        mode, 1.0 if frame.hdr else 0.0, 0.0, 0.0], dtype=np.float32).tobytes()


def clip_of(projection: Any) -> np.ndarray:
    """``projection`` in WebGPU's clip space."""
    return framescene.device_clip(projection)


def front_face_of(model_view: Any, frame: NodeFrame) -> str:
    """The winding of front faces for a mesh of counter-clockwise triangles placed by ``model_view`` in ``frame``.

    A placement that mirrors the mesh turns the winding over, and so does a part that draws with the y of its clip space
    turned.
    """
    mirrors = bool(np.linalg.det(np.asarray(model_view, dtype=np.float64)[:3, :3]) < 0.0)
    return framescene.turned_front_face('ccw', mirrors != frame.mirrored)


register('OpenGLContext.scenegraph.terrain.splat.SplatTerrain',
         'OpenGLContext.passes.device.terraindrawer:TerrainDrawer')
register('OpenGLContext.scenegraph.terrain.ground.GroundPatch',
         'OpenGLContext.passes.device.terraindrawer:TerrainDrawer')
register('OpenGLContext.scenegraph.vegetation.billboards.InstancedBillboards',
         'OpenGLContext.passes.device.vegetationdrawer:BillboardDrawer')
register('OpenGLContext.scenegraph.vegetation.clumps.InstancedClumps',
         'OpenGLContext.passes.device.vegetationdrawer:ClumpDrawer')
register('OpenGLContext.scenegraph.vegetation.nearmesh.InstancedMeshLOD',
         'OpenGLContext.passes.device.vegetationdrawer:MeshDrawer')
register('OpenGLContext.scenegraph.particles.ParticleEmitter',
         'OpenGLContext.passes.device.particledrawer:ParticleDrawer')
register('OpenGLContext.scenegraph.x3dparticles.ParticleSystem',
         'OpenGLContext.passes.device.particledrawer:ParticleDrawer')
register('OpenGLContext.scenegraph.gaussiansplats.GaussianSplats',
         'OpenGLContext.passes.device.splatdrawer:SplatDrawer')
register('OpenGLContext.scenegraph.volumedata._VolumeData', 'OpenGLContext.passes.device.volumedrawer:VolumeDrawer')
register('OpenGLContext.multiview.grid.Grid', 'OpenGLContext.passes.device.griddrawer:GridDrawer')
register('OpenGLContext.scenegraph.weather.Weather', 'OpenGLContext.passes.device.raindrawer:RainDrawer')
