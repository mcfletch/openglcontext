"""Radiance cubes drawn straight from the lightmaps of the bounce before, many to a draw.

A bounce of :func:`~OpenGLContext.passes.lightmapcapture.bake_lightmaps` needs the scene as seen from a
cube at every sample texel. :func:`~OpenGLContext.passes.lightmapcapture.capture_cubes` has the render
pass draw the whole scene for it, sixteen faces to a submission. This module draws the faces with a
program of its own instead: every face of every cube in a batch is one instance of one indexed draw of each
shape, and lands in its own layer of an array texture (``gl_Layer``, written by the vertex stage where the
driver allows it and by a geometry stage where it does not). A shape's surface sends back its albedo times the
baked irradiance of its lightmap, plus what it emits; the sky is the scene's background, captured once
(:meth:`~OpenGLContext.passes.glzones.Zones.captureSky`) and put in wherever a face drew nothing.

The scene's shapes are gathered once, in the world, into one vertex buffer and one index buffer
(:class:`CaptureScene`, no GL); each bounce hands the draw its lightmaps and a batch of cube centres
(:meth:`GpuCubeCapture.capture`).

What a face shows is the diffuse light a surface sends back. A shape without a lightmap sends back what
it emits and occludes the rest; the maps read are the base colour, metallic/roughness, occlusion and
emissive maps, with the texture coordinate sets and transforms of the shape's appearance, and a blended
surface is not drawn.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import shadowmath
from OpenGLContext.passes.shadersource import preprocess_shader
from OpenGLContext.render import draws, programs, resources, targets, uniforms
from OpenGLContext.render import state as render_state
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import (
    ALL_LAYERS, BufferUsage, ColorOps, CullMode, DepthOps, DepthState, FilterMode, IndexFormat, LoadOp,
    MipmapMode, PrimitiveTopology, SamplerDescription, TextureDescription, TextureFormat, TextureKind,
    TextureTarget, TextureUsage, VertexFormat, WrapMode,
)
from OpenGLContext.scenegraph.lightmap import Lightmap

__all__ = ['CaptureDraw', 'CaptureScene', 'GpuCubeCapture', 'layer_stage_available', 'tiles', 'view_matrices']

log = logging.getLogger(__name__)

#: The bits of a draw's flags word, which ``shaders/lightmap_capture.frag`` reads.
MAP_BASE_COLOR = 1
MAP_METALLIC_ROUGHNESS = 2
MAP_OCCLUSION = 4
MAP_EMISSIVE = 8
MAP_LIGHTMAP = 16
LIGHTMAP_DIRECTIONAL = 32
ALPHA_MASK = 64
VERTEX_TINT = 128
VERTEX_LIGHT = 256

#: The channels whose maps a face draws, in the order ``shaders/lightmap_capture.frag`` numbers them.
CHANNELS = ('baseColor', 'metallicRoughness', 'occlusion', 'emissive', 'lightmap')
_MAP_BITS = (MAP_BASE_COLOR, MAP_METALLIC_ROUGHNESS, MAP_OCCLUSION, MAP_EMISSIVE, MAP_LIGHTMAP)

#: The cubes one draw is given at most; the layers they take are bounded by the driver's array layers.
CUBES_PER_DRAW = 128

#: Floats a vertex holds in the merged buffer: position, normal, two texture coordinates and a colour.
_VERTEX_FLOATS = 14
_STRIDE = _VERTEX_FLOATS * 4

#: The texture units the maps are bound on, in :data:`CHANNELS` order, then the table of views.
_MAP_UNITS = (0, 1, 2, 3, 4)
_VIEWS_UNIT = 5
_FACES_UNIT = 0

#: The brightest radiance a face holds; what a bake of a scene lit by the sun reaches stays well below.
BRIGHTEST = 60000.0

_IDENTITY_ROWS = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32)


def layer_stage_available() -> Optional[str]:
    """Which stage writes a face's layer on this driver: ``'vertex'``, ``'geometry'``, or None where a layered draw is
    not possible.

    A context must be current.
    """
    device = RenderCapabilities.detect()
    # ES 3.2 is the first with a geometry stage and texture buffers in the core; desktop GL needs the shaders' own 3.3.
    if not device.detected or device.version < ((3, 2) if device.api == 'gles' else (3, 3)):
        return None
    if 'GL_ARB_shader_viewport_layer_array' in device.extensions:
        return 'vertex'
    return 'geometry'


@dataclass
class CaptureDraw:
    """One shape of the scene: its indices in the merged buffer, and what its surface sends back."""

    shape: Any
    first: int
    count: int
    #: Whether back faces are culled (a solid shape) or drawn, with their normals turned (one that is not).
    solid: bool
    #: ``(r, g, b, alpha)`` of the base colour in linear light.
    base_color: tuple[float, float, float, float]
    #: The emissive colour at its strength.
    emissive: tuple[float, float, float]
    metallic: float
    occlusion_strength: float
    #: The material's ``lightmapStrength``, which the lightmap's own intensity multiplies.
    lightmap_strength: float
    alpha_cutoff: float
    #: ``ALPHA_MASK``, ``VERTEX_TINT`` and ``VERTEX_LIGHT`` bits that hold for the draw whatever its maps.
    flags: int
    #: The material's texture holders by channel name.
    textures: Mapping[str, Any] = field(default_factory=dict)
    #: For each of :data:`CHANNELS`, the coordinate set it reads (0 or 1).
    sets: tuple[int, ...] = (0, 0, 0, 0, 0)
    #: For each of :data:`CHANNELS`, its transform as two rows of three.
    rows: tuple[np.ndarray, ...] = (_IDENTITY_ROWS,) * 5


class CaptureScene:
    """The shapes of a scene gathered into one vertex array and one index array, in the world.

    ``vertices`` is ``(N, 14)`` float32: position, normal, ``TEXCOORD_0``, ``TEXCOORD_1`` and colour. ``indices`` are
    ``uint32`` into ``vertices``. :attr:`draws` holds a :class:`CaptureDraw` for each shape that is drawn.
    """

    def __init__(self, vertices: np.ndarray, indices: np.ndarray, draws_: list[CaptureDraw]) -> None:
        self.vertices = vertices
        self.indices = indices
        self.draws = draws_

    @classmethod
    def gather(cls, shapes: Sequence[tuple[Any, np.ndarray, Any]]) -> CaptureScene:
        """The scene of ``shapes``, each ``(shape, matrix, geometry)``: ``matrix`` places the shape in the world
        (row-vector, 4x4), ``geometry`` is the node whose arrays are drawn.

        A shape whose material blends, or whose geometry draws no triangles, is left out: a capture draws opaque
        surfaces.
        """
        from OpenGLContext.scenegraph.meshdata import geometry_arrays
        vertices: list[np.ndarray] = []
        indices: list[np.ndarray] = []
        found: list[CaptureDraw] = []
        base = 0
        first = 0
        for shape, matrix, geometry in shapes:
            arrays = geometry_arrays(geometry)
            if arrays is None:
                continue
            draw = _draw_for(shape, geometry)
            if draw is None:
                continue
            block, corners = _world_vertices(arrays, np.asarray(matrix, dtype=np.float64))
            if not len(corners):
                continue
            draw.first, draw.count = first, len(corners)
            vertices.append(block)
            indices.append((corners + base).astype(np.uint32))
            base += len(block)
            first += len(corners)
            found.append(draw)
        merged = np.concatenate(vertices) if vertices else np.zeros((0, _VERTEX_FLOATS), np.float32)
        order = np.concatenate(indices) if indices else np.zeros(0, np.uint32)
        return cls(merged, order, found)

    def pending_textures(self, mode: Any) -> int:
        """How many of the draws' maps have no texture in ``mode`` yet, a map still loading being one."""
        return sum(1 for draw in self.draws for channel, holder in draw.textures.items()
                   if channel in CHANNELS[:4] and not _texture_name(holder, mode))

    @property
    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        """The lowest and highest corner of the scene's vertices."""
        positions = self.vertices[:, :3]
        if not len(positions):
            return np.zeros(3), np.zeros(3)
        return positions.min(axis=0), positions.max(axis=0)


def _vertex_colors(arrays: Any, count: int) -> Optional[np.ndarray]:
    values = arrays.attributes.get('COLOR_0')
    if values is None:
        return None
    values = np.asarray(values)
    scale = 1.0
    if values.dtype.kind in 'iu':
        scale = float(np.iinfo(values.dtype).max)
    out = np.ones((count, 4), dtype=np.float32)
    out[:, :values.shape[1]] = values.astype(np.float32) / scale
    return out


def _world_vertices(arrays: Any, matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(vertices, corners)`` of ``arrays`` placed by ``matrix``; the corners wound to face as they do after a
    reflection.
    """
    positions = arrays.attributes['POSITION'].astype(np.float64) @ matrix[:3, :3] + matrix[3, :3]
    normals = arrays.attributes['NORMAL'].astype(np.float64) @ np.linalg.inv(matrix[:3, :3]).T
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    count = len(positions)
    corners = (np.arange((count // 3) * 3) if arrays.indices is None
               else np.asarray(arrays.indices, dtype=np.int64).ravel())
    corners = corners[:(len(corners) // 3) * 3]
    if np.linalg.det(matrix[:3, :3]) < 0:
        corners = corners.reshape(-1, 3)[:, [0, 2, 1]].ravel()
    block = np.zeros((count, _VERTEX_FLOATS), dtype=np.float32)
    block[:, 0:3] = positions
    block[:, 3:6] = normals
    for column, name in ((6, 'TEXCOORD_0'), (8, 'TEXCOORD_1')):
        found = arrays.attributes.get(name)
        if found is not None:
            block[:, column:column + 2] = np.asarray(found, dtype=np.float32)[:, :2]
    block[:, 10:14] = 1.0
    colors = _vertex_colors(arrays, count)
    if colors is not None:
        block[:, 10:14] = colors
    return block, corners


def _channel_codes(mapping: Any, channel: str) -> tuple[int, np.ndarray]:
    """The coordinate set and the 2x3 transform ``mapping`` gives ``channel``."""
    from OpenGLContext.scenegraph.texturemapping import CHANNELS as MAPPED, PER_WORD
    index = MAPPED.index(channel)
    code = (int(mapping.codes[index // PER_WORD]) >> (5 * (index % PER_WORD))) & 31
    slot = code >> 2
    rows = np.asarray(mapping.transforms[slot - 1], dtype=np.float32) if slot > 0 else _IDENTITY_ROWS
    return (1 if (code & 3) == 1 else 0), rows


def _draw_for(shape: Any, geometry: Any) -> Optional[CaptureDraw]:
    """The draw of ``shape`` with ``geometry``, or None for a surface that is blended."""
    from OpenGLContext.passes import pbrpass
    from OpenGLContext.scenegraph import physicalmaterial, texturemapping
    appearance = getattr(shape, 'appearance', None)
    alpha_mode, cutoff = physicalmaterial.appearance_alpha(appearance) if appearance else ('OPAQUE', 0.5)
    if alpha_mode == 'BLEND':
        return None
    material = pbrpass.drawn_material(appearance, geometry)
    factors = pbrpass._material_factors(material)
    source = physicalmaterial.source_of(material)
    emissive = np.asarray(factors['emissive'], dtype=np.float64) * float(factors.get('emissive_strength', 1.0))
    color = tuple(float(value) for value in factors['base_color'])
    alpha = 1.0 - float(getattr(material, 'transparency', 0.0) or 0.0)
    flags = ALPHA_MASK if alpha_mode == 'MASK' else 0
    if bool(getattr(source, 'bakedLight', False)):
        flags |= VERTEX_LIGHT
    elif _has_colors(geometry):
        flags |= VERTEX_TINT
    textures = dict(getattr(material, 'textures', None) or {})
    mapping = texturemapping.texture_mapping(appearance, geometry) if appearance else texturemapping.IDENTITY
    sets, rows = [], []
    for channel in CHANNELS:
        if channel == 'lightmap':
            sets.append(1)
            rows.append(_IDENTITY_ROWS)
            continue
        coordinate, transform = _channel_codes(mapping, channel)
        sets.append(coordinate)
        rows.append(transform)
    return CaptureDraw(
        shape=shape, first=0, count=0, solid=bool(getattr(geometry, 'solid', True)),
        base_color=(color[0], color[1], color[2], alpha),
        emissive=(float(emissive[0]), float(emissive[1]), float(emissive[2])),
        metallic=min(max(float(factors.get('metallic', 0.0)), 0.0), 1.0),
        occlusion_strength=float(factors.get('occlusion', 1.0)),
        lightmap_strength=float(getattr(material, 'lightmapStrength', 1.0) or 0.0),
        alpha_cutoff=float(cutoff), flags=flags, textures=textures, sets=tuple(sets), rows=tuple(rows))


def _texture_name(holder: Any, mode: Any) -> int:
    """The GL name of the texture ``holder`` draws with in ``mode``, uploading it if it is not yet; 0 while it has none.
    """
    if holder is None or not hasattr(holder, 'cached'):
        return 0
    found = holder.cached(mode)
    return int(getattr(found, 'texture', 0) or 0)


def _has_colors(geometry: Any) -> bool:
    from OpenGLContext.scenegraph.meshdata import geometry_arrays
    arrays = geometry_arrays(geometry)
    return arrays is not None and 'COLOR_0' in arrays.attributes


def view_matrices(centres: np.ndarray, near: float, far: float) -> np.ndarray:
    """``(N * 6, 4, 4)`` float32 view-projections, the faces of each cube in :mod:`~OpenGLContext.passes.mirrorprobe`'s
    order, as the engine multiplies row vectors.
    """
    projection = shadowmath.cube_projection(near, far)
    out = np.empty((len(centres) * 6, 4, 4), dtype=np.float32)
    for cube, centre in enumerate(centres):
        for face in range(6):
            out[cube * 6 + face] = np.dot(shadowmath.cube_face_view(tuple(float(c) for c in centre), face), projection)
    return out


def tiles(image: np.ndarray, size: int, columns: int, count: int) -> np.ndarray:
    """The first ``count`` tiles of ``image``, ``size`` texels square and ``columns`` to a row, as ``(count, size, size,
    C)``.
    """
    rows = math.ceil(count / columns)
    cut = image[:rows * size, :columns * size]
    channels = cut.shape[-1]
    laid = cut.reshape(rows, size, columns, size, channels).transpose(0, 2, 1, 3, 4)
    return laid.reshape(rows * columns, size, size, channels)[:count]


class GpuCubeCapture:
    """The draw that captures radiance cubes of a :class:`CaptureScene`, and the GL objects it keeps.

    Made with a current context; :meth:`close` frees what it made, and the capture is also a context manager.
    ``layer_stage`` forces the stage that writes a face's layer (``'vertex'`` or ``'geometry'``); by default the
    driver's best.
    """

    def __init__(self, scene: CaptureScene, layer_stage: Optional[str] = None) -> None:
        stage = layer_stage or layer_stage_available()
        if stage not in ('vertex', 'geometry'):
            raise RuntimeError('the driver cannot draw into the layers of an array texture')
        self.scene = scene
        self.layer_stage = stage
        self._program: Optional[programs.ProgramObject] = None
        self._pack: Optional[programs.ProgramObject] = None
        self._vao: Any = None
        self._vertex_buffer: Any = None
        self._index_buffer: Any = None
        self._views_buffer: Any = None
        self._views_texture: Any = None
        self._views_layers = 0
        self._faces: Any = None
        self._depth: Any = None
        self._target: Any = None
        self._shape: Optional[tuple[int, int]] = None
        self._atlas: Any = None
        self._atlas_target: Any = None
        self._atlas_size: Optional[tuple[int, int]] = None
        self._setters: dict[str, Any] = {}
        self._locations: dict[str, int] = {}

    def __enter__(self) -> GpuCubeCapture:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @property
    def cubes_per_draw(self) -> int:
        """How many cubes one draw takes: the driver's array layers over six, at most :data:`CUBES_PER_DRAW`."""
        layers = int(RenderCapabilities.detect().limit('max_array_texture_layers', 256) or 256)
        return max(1, min(CUBES_PER_DRAW, layers // 6))

    # -- the objects

    def _ensure_program(self) -> None:
        if self._program is not None:
            return
        defines = (['#extension GL_ARB_shader_viewport_layer_array : require', '#define LAYER_FROM_VERTEX']
                   if self.layer_stage == 'vertex' else [])
        geometry = None if self.layer_stage == 'vertex' else preprocess_shader('lightmap_capture.geom')
        self._program = programs.build_program(
            vertex=preprocess_shader('lightmap_capture.vert', defines),
            fragment=preprocess_shader('lightmap_capture.frag', defines), geometry=geometry,
            label='lightmap radiance capture')
        uniforms.set_sampler_units(int(self._program), {
            'baseColorTexture': 0, 'metallicRoughnessTexture': 1, 'occlusionTexture': 2, 'emissiveTexture': 3,
            'lightmapTexture': 4, 'views': _VIEWS_UNIT})
        self._pack = programs.build_program(
            vertex=preprocess_shader('fullscreen.vert'), fragment=preprocess_shader('lightmap_capture_pack.frag'),
            label='lightmap radiance capture tiles')
        uniforms.set_sampler_units(int(self._pack), {'faces': _FACES_UNIT})
        self._vao = resources.create_vertex_array()
        self._vertex_buffer = resources.create_buffer(
            BufferUsage.VERTEX, data=np.ascontiguousarray(self.scene.vertices)
        )
        self._index_buffer = resources.create_buffer(BufferUsage.INDEX, data=np.ascontiguousarray(self.scene.indices))
        self._vao.bind()
        for location, fmt, offset in ((0, VertexFormat.FLOAT32X3, 0), (1, VertexFormat.FLOAT32X3, 12),
                                      (2, VertexFormat.FLOAT32X2, 24), (3, VertexFormat.FLOAT32X2, 32),
                                      (4, VertexFormat.FLOAT32X4, 40)):
            self._vao.attribute(location, self._vertex_buffer, fmt, _STRIDE, offset)
        self._vao.set_index_buffer(self._index_buffer)
        self._vao.unbind()

    def _ensure_views(self, layers: int) -> None:
        if self._views_buffer is not None and self._views_layers >= layers:
            return
        self._release_views()
        self._views_buffer = resources.create_buffer(BufferUsage.TEXEL, size=layers * 64)
        self._views_texture = resources.new_texture(TextureKind.TEXEL_BUFFER)
        self._views_texture.attach_buffer(self._views_buffer, TextureFormat.RGBA32_FLOAT)
        self._views_layers = layers

    def _ensure_faces(self, size: int, layers: int) -> None:
        if self._shape == (size, layers):
            return
        self._release_faces()
        usage = TextureUsage.SAMPLED | TextureUsage.RENDER
        self._faces = resources.create_texture(TextureDescription(size, size, TextureFormat.RGBA16_FLOAT, usage,
                                                                  layers=layers))
        self._faces.set_sampling(SamplerDescription(FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
                                                    WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
        self._depth = resources.create_texture(TextureDescription(size, size, TextureFormat.DEPTH24,
                                                                  TextureUsage.RENDER, layers=layers))
        self._target = targets.create_target([TextureTarget(self._faces, 0, ALL_LAYERS)],
                                             TextureTarget(self._depth, 0, ALL_LAYERS), 'lightmap radiance capture')
        self._shape = (size, layers)

    def _ensure_atlas(self, width: int, height: int) -> None:
        if self._atlas_size == (width, height):
            return
        self._release_atlas()
        self._atlas = resources.create_texture(TextureDescription(
            width, height, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
        self._atlas_target = targets.create_target([TextureTarget(self._atlas)], None,
                                                   'lightmap radiance capture tiles')
        self._atlas_size = (width, height)

    # -- uniforms

    def _set(self, program: programs.ProgramObject, name: str, kind: str, value: Any) -> None:
        key = '%d:%s' % (int(program), name)
        location = self._locations.get(key)
        if location is None:
            location = self._locations[key] = programs.uniform_location(int(program), name)
        if location < 0:
            return
        setter = self._setters.get(kind)
        if setter is None:
            setter = self._setters[kind] = uniforms.foreign_setter(kind)
        setter(location, value)

    def _bind_draw(self, program: programs.ProgramObject, draw: CaptureDraw, lightmap: Optional[Lightmap],
                   mode: Any) -> bool:
        """Bind the maps of ``draw`` and set its uniforms; False where it cannot be drawn yet."""
        flags = draw.flags
        # Every map is found before any is bound: the first use of a map uploads it, and an upload
        # binds the new texture on the active unit, which would be the unit of the map bound before it.
        found = []
        for channel, bit, unit in zip(CHANNELS, _MAP_BITS, _MAP_UNITS):
            if channel == 'lightmap':
                holder = lightmap.texture_for_pass() if lightmap is not None else None
            else:
                holder = draw.textures.get(channel)
            name = _texture_name(holder, mode)
            if name:
                found.append((unit, int(name)))
                flags |= bit
                if channel == 'lightmap' and getattr(holder, 'directional', False):
                    flags |= LIGHTMAP_DIRECTIONAL
        for unit, name in found:
            resources.bind_texture(TextureKind.TEXTURE_2D, name, unit)
        resources.select_texture_unit(0)
        strength = draw.lightmap_strength * (lightmap.strength if lightmap is not None else 0.0)
        self._set(program, 'drawFlags', 'int', flags)
        self._set(program, 'baseColorFactor', 'vec4', draw.base_color)
        self._set(program, 'emissiveFactor', 'vec3', draw.emissive)
        self._set(program, 'metallicFactor', 'float', draw.metallic)
        self._set(program, 'occlusionStrength', 'float', draw.occlusion_strength)
        self._set(program, 'lightStrength', 'float', strength)
        self._set(program, 'alphaCutoff', 'float', draw.alpha_cutoff)
        self._set(program, 'uvSets', 'int', list(draw.sets))
        self._set(program, 'uvRows', 'vec4', np.array(
            [np.append(row, 0.0) for rows in draw.rows for row in rows], dtype=np.float32))
        return True

    # -- the capture

    def capture(self, centres: Any, size: int, lightmaps: Sequence[Optional[Lightmap]], *, mode: Any,
                sky: Optional[np.ndarray] = None, near: float = 0.05, far: Optional[float] = None,
                progress: Any = None) -> np.ndarray:
        """The scene seen from each of ``centres``: ``(N, 6, size, size, 3)`` linear radiance, in
        :mod:`~OpenGLContext.passes.mirrorprobe`'s face order.

        ``lightmaps`` holds the lightmap each of :attr:`CaptureScene.draws` is lit by, None for a shape that sends back
        only what it emits. ``mode`` is the render pass the shapes' textures are cached for. A face texel no surface
        covers is the matching texel of ``sky``, ``(6, size, size, 3)``, or black without one. ``far`` is the farthest a
        surface is seen, the scene's diagonal by default. ``progress(done, total)`` is called after each draw.
        """
        centres = np.asarray(centres, dtype=np.float64).reshape(-1, 3)
        if len(lightmaps) != len(self.scene.draws):
            raise ValueError('%d lightmaps for %d draws' % (len(lightmaps), len(self.scene.draws)))
        out = np.zeros((len(centres), 6, size, size, 3), dtype=np.float32)
        if not len(centres):
            return out
        if not self.scene.draws:
            if sky is not None:
                out[:] = sky
            return out
        if far is None:
            low, high = self.scene.bounds
            far = max(float(np.linalg.norm(high - low)) * 1.05, near * 10.0)
        per = self.cubes_per_draw
        self._ensure_program()
        for first in range(0, len(centres), per):
            chunk = centres[first:first + per]
            out[first:first + len(chunk)] = self._capture_chunk(chunk, size, lightmaps, mode, sky, near, far, per)
            if progress is not None:
                progress(first + len(chunk), len(centres))
        return out

    def _capture_chunk(self, centres: np.ndarray, size: int, lightmaps: Sequence[Optional[Lightmap]], mode: Any,
                       sky: Optional[np.ndarray], near: float, far: float, per: int) -> np.ndarray:
        assert self._program is not None and self._pack is not None and self._vao is not None
        layers = len(centres) * 6
        views = view_matrices(centres, near, far)
        self._ensure_views(per * 6)
        self._views_buffer.write(np.ascontiguousarray(views))
        self._ensure_faces(size, per * 6)
        columns = math.ceil(math.sqrt(layers))
        rows = math.ceil(layers / columns)
        self._ensure_atlas(columns * size, rows * size)
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        base = before.but(depth=DepthState(), blend=None, cull=CullMode.BACK)
        render_state.set_scissor(None)
        try:
            self._vao.bind()
            programs.use_program(int(self._program))
            resources.bind_texture(TextureKind.TEXEL_BUFFER, self._views_texture.id, _VIEWS_UNIT)
            with self._target.begin([ColorOps(clear=(0.0, 0.0, 0.0, 0.0))], DepthOps(clear=1.0),
                                    viewport=(0, 0, size, size)):
                for draw, lightmap in zip(self.scene.draws, lightmaps):
                    self._bind_draw(self._program, draw, lightmap, mode)
                    pipeline.apply(base if draw.solid else base.but(cull=CullMode.NONE))
                    draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, draw.count, IndexFormat.UINT32,
                                        first_index=draw.first, instances=layers)
            programs.use_program(int(self._pack))
            self._set(self._pack, 'tileSize', 'int', size)
            self._set(self._pack, 'columns', 'int', columns)
            self._set(self._pack, 'layers', 'int', layers)
            pipeline.apply(before.but(depth=None, blend=None, cull=CullMode.NONE))
            with self._atlas_target.begin([ColorOps(load=LoadOp.DONT_CARE)],
                                          viewport=(0, 0, columns * size, rows * size)):
                self._faces.bind(_FACES_UNIT)
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
            image = np.asarray(self._atlas.read(0, floats=True), dtype=np.float32)
        finally:
            resources.unbind_vertex_array()
            programs.use_program(0)
            resources.select_texture_unit(0)
            pipeline.apply(before)
        laid = tiles(image, size, columns, layers).reshape(len(centres), 6, size, size, 4)
        radiance = laid[..., :3]
        if sky is not None:
            radiance = np.where(laid[..., 3:4] > 0.5, radiance, sky[None].astype(np.float32))
        else:
            radiance = np.where(laid[..., 3:4] > 0.5, radiance, 0.0)
        clean: np.ndarray = np.clip(np.nan_to_num(radiance, nan=0.0, posinf=BRIGHTEST, neginf=0.0), 0.0, BRIGHTEST)
        return clean.astype(np.float32)

    # -- release

    def _release_views(self) -> None:
        for held in (self._views_texture, self._views_buffer):
            if held is not None:
                held.delete()
        self._views_texture = self._views_buffer = None
        self._views_layers = 0

    def _release_faces(self) -> None:
        for held in (self._target, self._depth, self._faces):
            if held is not None:
                held.delete()
        self._target = self._depth = self._faces = None
        self._shape = None

    def _release_atlas(self) -> None:
        for held in (self._atlas_target, self._atlas):
            if held is not None:
                held.delete()
        self._atlas_target = self._atlas = None
        self._atlas_size = None

    def close(self) -> None:
        """Free every GL object the capture made; the next :meth:`capture` makes them again."""
        self._release_views()
        self._release_faces()
        self._release_atlas()
        for held in (self._vao, self._vertex_buffer, self._index_buffer):
            if held is not None:
                held.delete()
        self._vao = self._vertex_buffer = self._index_buffer = None
        for program in (self._program, self._pack):
            if program is not None:
                programs.delete_program(int(program))
        self._program = self._pack = None
        self._locations.clear()
