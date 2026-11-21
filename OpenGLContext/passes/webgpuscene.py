"""What a WebGPU frame is made from, worked out with no device.

The scene's shapes and lights, the camera's matrices in WebGPU's clip space, the
interleaved vertices and the uniform blocks are plain arrays and bytes here, so
they can be checked against the GL pass's own rules without a device.  The pass
that draws them is :mod:`OpenGLContext.passes.webgpupass`.

Matrices follow the engine's row-vector convention.  A matrix is uploaded in C
order, which WGSL reads as its transpose, the column-vector matrix: ``m * v`` in
the shader is ``v @ M`` here.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np

from OpenGLContext.move import navigationinfo
from OpenGLContext.renderapi import rhi
from OpenGLContext.scenegraph.textureprojector import is_projector
from vrml.vrml97 import nodetypes
from vrml.x3d import nodes as x3dnodes

__all__ = [
    'BACKGROUND_LAYOUT', 'FRAME_BYTES', 'LightRecord', 'MAX_LIGHTS', 'OBJECT_BYTES', 'VERTEX_FLOATS',
    'VERTEX_LAYOUT', 'Walked', 'has_headlight', 'light_records', 'matrix_bytes',
    'normal_matrix_bytes', 'pack_frame', 'pack_object', 'scene_ambient', 'texture_texels',
    'vertex_data', 'walk', 'webgpu_clip', 'background_mesh', 'fog_parameters',
    'strip_triangles', 'without_translation', 'line_vertices', 'point_vertices',
    'point_size_of', 'point_block', 'solid_colour', 'pack_point_object', 'POINT_LAYOUT',
    'pack_depth_object', 'pack_layer_frame', 'object_tail', 'object_heads', 'point_tail',
]

#: Lights the shader holds; ``shaders/pbr_lit.wgsl`` declares the same.
MAX_LIGHTS = 8

#: Position, normal, texture coordinates and colour of a vertex, in floats.
VERTEX_FLOATS = 12

VERTEX_LAYOUT = rhi.VertexLayout(
    stride=VERTEX_FLOATS * 4,
    attributes=(
        rhi.VertexAttribute('float32x3', 0, 0),
        rhi.VertexAttribute('float32x3', 12, 1),
        rhi.VertexAttribute('float32x2', 24, 2),
        rhi.VertexAttribute('float32x4', 32, 3),
    ),
)

#: A background's vertex: position and colour.
BACKGROUND_LAYOUT = rhi.VertexLayout(
    stride=24,
    attributes=(rhi.VertexAttribute('float32x3', 0, 0), rhi.VertexAttribute('float32x3', 12, 1)),
)

#: A point's or line's vertex: position and colour, one per point for an instanced quad.
POINT_LAYOUT = rhi.VertexLayout(
    stride=24,
    attributes=(rhi.VertexAttribute('float32x3', 0, 0), rhi.VertexAttribute('float32x3', 12, 1)),
    step='instance',
)

#: Two matrices and four vectors: the shader's ``Object``.
OBJECT_BYTES = 2 * 64 + 4 * 16
#: The projection, the fill and display vectors, and the lights: ``Frame``.
_LIGHT_BYTES = 6 * 16
FRAME_BYTES = 64 + 5 * 16 + 64 + MAX_LIGHTS * _LIGHT_BYTES


def webgpu_clip(projection: Any) -> np.ndarray:
    """``projection`` with its depth range turned from OpenGL's -1..1 to WebGPU's 0..1.

    Both are row-vector matrices.  The result's clip z is ``(z + w) / 2``;
    x, y and w are the projection's own.
    """
    convert = np.eye(4)
    convert[2, 2] = 0.5
    convert[3, 2] = 0.5
    return np.asarray(projection, dtype=np.float64) @ convert


def matrix_bytes(matrix: Any) -> bytes:
    """A row-vector matrix as the float32 bytes WGSL reads as its column-vector transpose."""
    return np.ascontiguousarray(matrix, dtype=np.float32).tobytes()


def normal_matrix_bytes(model_view: Any) -> bytes:
    """The matrix that carries normals through ``model_view``, padded to 4x4, as upload bytes.

    The inverse of the upper-left 3x3 in the row-vector convention is the
    inverse-transpose a column-vector shader multiplies normals by.
    """
    linear = np.asarray(model_view, dtype=np.float64)[:3, :3]
    try:
        inverse = np.linalg.inv(linear)
    except np.linalg.LinAlgError:
        inverse = np.eye(3)
    padded = np.eye(4)
    padded[:3, :3] = inverse
    return np.ascontiguousarray(padded.T, dtype=np.float32).tobytes()


def vertex_data(arrays: Any) -> tuple[bytes, int, np.ndarray]:
    """``arrays`` (:class:`ComposedArrays`) as interleaved vertices and 32-bit corner indices.

    Each vertex is position, normal, texture coordinates (zero where there are
    none) and colour (opaque white where there is none; RGB gets alpha 1).
    Returns the vertex bytes, the vertex count and the indices.
    """
    positions = np.asarray(arrays.attributes['POSITION'], dtype=np.float32).reshape(-1, 3)
    count = len(positions)
    rows = np.zeros((count, VERTEX_FLOATS), dtype=np.float32)
    rows[:, 0:3] = positions
    rows[:, 3:6] = np.asarray(arrays.attributes['NORMAL'], dtype=np.float32).reshape(-1, 3)
    uv = arrays.attributes.get('TEXCOORD_0')
    if uv is not None:
        rows[:, 6:8] = np.asarray(uv, dtype=np.float32).reshape(count, 2)
    rows[:, 8:12] = 1.0
    colours = arrays.attributes.get('COLOR_0')
    if colours is not None:
        colours = np.asarray(colours, dtype=np.float32).reshape(count, -1)
        rows[:, 8:8 + colours.shape[1]] = colours
    if arrays.indices is None:
        indices = np.arange((count // 3) * 3, dtype=np.uint32)
    else:
        indices = np.ascontiguousarray(arrays.indices, dtype=np.uint32).ravel()
    return rows.tobytes(), count, indices


def object_tail(factors: dict, alpha: float, textured: bool, vertex_colours: bool) -> bytes:
    """The part of an ``Object`` block that is the material: colour, emissive, metallic, roughness, switches.

    ``factors`` is :func:`OpenGLContext.passes.pbrpass._material_factors`'s
    answer for the shape's material; ``alpha`` is its opacity.
    """
    base = tuple(float(v) for v in factors['base_color'][:3]) + (float(alpha),)
    strength = float(factors.get('emissive_strength', 1.0))
    emissive = tuple(float(v) * strength for v in factors['emissive'][:3]) + (0.0,)
    params = (float(factors['metallic']), float(factors['roughness']),
              1.0 if textured else 0.0, 1.0 if vertex_colours else 0.0)
    flags = (1.0 if factors.get('unlit') else 0.0, 0.0, 0.0, 0.0)
    return np.array([base, emissive, params, flags], dtype=np.float32).tobytes()


def object_heads(model_views: Any) -> list[bytes]:
    """The matrices of each ``(n, 4, 4)`` model-view in a stack: it and its normal matrix, as upload bytes.

    The same bytes :func:`matrix_bytes` and :func:`normal_matrix_bytes` make one
    at a time, worked out for the stack in a few NumPy calls.
    """
    stack = np.asarray(model_views, dtype=np.float64).reshape(-1, 4, 4)
    linear = stack[:, :3, :3]
    try:
        inverse = np.linalg.inv(linear)
    except np.linalg.LinAlgError:
        inverse = np.empty_like(linear)
        for index, each in enumerate(linear):
            try:
                inverse[index] = np.linalg.inv(each)
            except np.linalg.LinAlgError:
                inverse[index] = np.eye(3)
    padded = np.zeros((len(stack), 4, 4))
    padded[:, :3, :3] = inverse
    padded[:, 3, 3] = 1.0
    rows = np.concatenate([stack.reshape(-1, 16), padded.transpose(0, 2, 1).reshape(-1, 16)], axis=1)
    packed = np.ascontiguousarray(rows, dtype=np.float32)
    return [packed[index].tobytes() for index in range(len(packed))]


def pack_object(model_view: Any, factors: dict, alpha: float, textured: bool,
                vertex_colours: bool) -> bytes:
    """One draw's ``Object`` block: its matrices, material factors and switches."""
    block = (matrix_bytes(model_view) + normal_matrix_bytes(model_view)
             + object_tail(factors, alpha, textured, vertex_colours))
    assert len(block) == OBJECT_BYTES
    return block


@dataclass
class LightRecord:
    """One light as the shader's ``Light`` holds it, in eye space."""

    kind: int
    intensity: float = 1.0
    color: tuple[float, float, float] = (1.0, 1.0, 1.0)
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    direction: tuple[float, float, float] = (0.0, 0.0, -1.0)
    attenuation: tuple[float, float, float] = (1.0, 0.0, 0.0)
    radius: float = 0.0
    attenuation_floor: float = 1.0
    light_range: float = 0.0
    beam_width: float = 1.57
    cutoff_angle: float = 0.785

    def pack(self) -> bytes:
        rows = [
            (float(self.kind), self.intensity, self.radius, self.attenuation_floor),
            (*self.color, 0.0),
            (*self.position, 1.0),
            (*self.direction, 0.0),
            (*self.attenuation, self.light_range),
            (self.beam_width, self.cutoff_angle, 0.0, 0.0),
        ]
        return np.array(rows, dtype=np.float32).tobytes()


class _LightRecorder:
    """Stands where the GL program stands for ``configure_light_from_node``: it keeps what it is told."""

    def __init__(self) -> None:
        self.records: list[LightRecord] = []

    def set_light(self, index: int, light_type: str = 'directional', color: Any = (1.0, 1.0, 1.0),
                  position: Any = (0.0, 0.0, 1.0, 0.0), direction: Any = (0.0, 0.0, -1.0),
                  attenuation: Any = (1.0, 0.0, 0.0), intensity: float = 1.0,
                  beam_width: float = 1.57, cutoff_angle: float = 0.785, light_range: float = 0.0,
                  light_radius: float = 0.0, attenuation_floor: float = 1.0,
                  ambient_intensity: float = 0.0, program: Optional[int] = None) -> None:
        kind = {'off': 0, 'directional': 1, 'point': 2, 'spot': 3}.get(light_type, 0)
        if kind == 0:
            return
        self.records.append(LightRecord(
            kind=kind, intensity=float(intensity),
            color=tuple(float(v) for v in color[:3]),  # type: ignore[arg-type]  # three floats
            position=tuple(float(v) for v in position[:3]),  # type: ignore[arg-type]  # three floats
            direction=tuple(float(v) for v in direction[:3]),  # type: ignore[arg-type]  # three floats
            attenuation=tuple(float(v) for v in attenuation[:3]),  # type: ignore[arg-type]  # three floats
            radius=float(light_radius), attenuation_floor=float(attenuation_floor),
            light_range=float(light_range), beam_width=float(beam_width),
            cutoff_angle=float(cutoff_angle)))


def scene_ambient(context: Any, document: bool) -> tuple[float, float, float]:
    """The flat fill light a frame adds: the GL PBR pass's rule.

    None in a document, whose ambient light is each light's own, and none
    otherwise unless the context names one in ``gltf_scene_ambient``, a grey
    level or an RGB colour.  A value that is neither leaves the default.
    """
    none = (0.0, 0.0, 0.0)
    if document:
        return none
    named = getattr(context, 'gltf_scene_ambient', None)
    if named is None:
        return none
    try:
        values = np.asarray(named, dtype=np.float64).ravel()
    except (TypeError, ValueError):
        return none
    if len(values) == 1 or len(values) >= 3:
        colour = np.repeat(values[:1], 3) if len(values) == 1 else values[:3]
        if np.all(np.isfinite(colour)):
            return (float(colour[0]), float(colour[1]), float(colour[2]))
    return none


def has_headlight(lights: int, document: bool = False, navigation: Any = None) -> bool:
    """Whether a frame with ``lights`` scene lights adds the headlight: the GL pass's rule."""
    return navigationinfo.headlight(navigation, lights, document)


def light_records(lamps: Iterable[tuple[Any, Any, Any]], headlight: bool) -> list[LightRecord]:
    """The lights of a frame, in eye space, from ``(node, path, matrix)`` triples.

    ``matrix`` is the light's model-view under the camera.  The GL pass's own
    :func:`~OpenGLContext.passes.shaderpass.configure_light_from_node` makes
    each, so a light means the same here.  Lights that are off are left out, and
    the headlight, a white directional light along the view, follows the rest.
    """
    from OpenGLContext.passes.shaderpass import configure_light_from_node

    recorder = _LightRecorder()
    for index, (node, _path, matrix) in enumerate(lamps):
        configure_light_from_node(recorder, index, node, matrix)  # type: ignore[arg-type]  # the recorder stands in for the program
    records = recorder.records
    if headlight:
        records.append(LightRecord(kind=1, color=(1.0, 1.0, 1.0), direction=(0.0, 0.0, -1.0)))
    return records


def pack_frame(clip: Any, lights: Sequence[LightRecord], ambient: Sequence[float],
               exposure: float, tone_curve: int, linear: bool, document: bool = False,
               fog: Optional[tuple[int, float, Sequence[float]]] = None,
               viewport: Sequence[float] = (1.0, 1.0),
               ibl: tuple[int, float, float] = (0, 1.0, 1.0), eye_to_world: Any = None,
               hdr: bool = False) -> bytes:
    """The frame's ``Frame`` block: projection, fill light, display settings, fog and lights.

    ``document`` says the scene is drawn by X3D's rules, which tone-maps what a
    document gives as displayed colours (a background's).  ``fog`` is
    :func:`fog_parameters`'s answer; none is no fog.  ``viewport`` is the target's
    size in pixels, which a point's size in pixels is placed against.  ``ibl`` is the
    environment light's mode (0 off, 1 the analytic sky), its intensity and the
    studio fill of a non-metal, and ``eye_to_world`` the inverse of the camera's
    view, which turns an eye-space direction into the sky's.  ``hdr`` draws linear
    colour for the bloom composite to tone-map.
    """
    held = list(lights)[:MAX_LIGHTS]
    mode, density, colour = fog if fog is not None else (0, 0.0, (0.0, 0.0, 0.0))
    head = np.array([
        (float(ambient[0]), float(ambient[1]), float(ambient[2]), 1.0 if document else 0.0),
        (float(exposure), float(tone_curve), 1.0 if linear else 0.0, float(len(held))),
        (float(colour[0]), float(colour[1]), float(colour[2]), float(density)),
        (float(mode), float(viewport[0]), float(viewport[1]), 1.0 if hdr else 0.0),
        (float(ibl[0]), float(ibl[1]), float(ibl[2]), 0.0),
    ], dtype=np.float32).tobytes()
    head += matrix_bytes(np.eye(4) if eye_to_world is None else eye_to_world)
    packed = b''.join(light.pack() for light in held)
    packed += bytes(_LIGHT_BYTES * (MAX_LIGHTS - len(held)))
    block = matrix_bytes(clip) + head + packed
    assert len(block) == FRAME_BYTES
    return block


def solid_colour(shape: Any) -> tuple[float, float, float]:
    """The one colour a shape's lines or points are drawn in where they carry none: the GL pass's own."""
    from OpenGLContext import lighting
    from OpenGLContext.passes.shaderpass import appearance_solid_color

    colour = appearance_solid_color(getattr(shape, 'drawnAppearance', None) or shape.appearance or None,
                                    lighting.x3d_lit(shape.geometry))
    return (float(colour[0]), float(colour[1]), float(colour[2]))


def line_vertices(node: Any, solid: Sequence[float]) -> Optional[tuple[bytes, int]]:
    """An IndexedLineSet as line-list vertices, position then colour, and their count; None where it has none.

    Each polyline becomes a pair of vertices per segment, in the node's own
    colours or in ``solid`` where it has none.
    """
    positions, colours = node._expand_line_vertices()
    if not len(positions):
        return None
    if not (node.color and len(node.color.color)):
        colours = np.tile(np.asarray(solid, dtype=np.float32), (len(positions), 1))
    rows = np.concatenate([positions, colours], axis=1).astype(np.float32)
    return rows.tobytes(), len(rows)


def point_vertices(node: Any, solid: Sequence[float]) -> Optional[tuple[bytes, int]]:
    """A PointSet as one position and colour per point, and their count; None where it has none."""
    from OpenGLContext.scenegraph import coordinates

    if not node.coord:
        return None
    positions = np.asarray(coordinates.points(node.coord), dtype=np.float32).reshape(-1, 3)
    if not len(positions):
        return None
    colours = (np.asarray(node.pointColours(), dtype=np.float32).reshape(len(positions), -1)[:, :3]
               if node.hasPointColours()
               else np.tile(np.asarray(solid, dtype=np.float32), (len(positions), 1)))
    return np.concatenate([positions, colours], axis=1).astype(np.float32).tobytes(), len(positions)


def point_size_of(node: Any, properties: Any) -> Any:
    """The :class:`~OpenGLContext.scenegraph.drawproperties.PointSize` a point set draws at."""
    return node.pointSize(properties)


def point_block(size: Any) -> bytes:
    """A point draw's size rows for the object block: scale, minimum, maximum; then attenuation."""
    a, b, c = size.attenuation
    return np.array([(size.scale, size.minimum, size.maximum, 0.0), (a, b, c, 0.0)],
                    dtype=np.float32).tobytes()


def pack_depth_object(model_view: Any) -> bytes:
    """A shadow caster's ``Object`` block: its placement in the light's view and nothing else."""
    return matrix_bytes(model_view) + bytes(OBJECT_BYTES - 64)


def pack_layer_frame(clip: Any) -> bytes:
    """The ``Frame`` block of a shadow map's pass: the light's projection, which is all a depth pass reads."""
    return matrix_bytes(clip) + bytes(FRAME_BYTES - 64)


def point_tail(size: Any) -> bytes:
    """The material half of a point draw's ``Object`` block: the size rows where the shader reads them."""
    return bytes(16) + point_block(size) + bytes(16)


def pack_point_object(model_view: Any, size: Any) -> bytes:
    """A point draw's ``Object`` block: the matrices, with the size rows where the shader reads them."""
    block = matrix_bytes(model_view) + normal_matrix_bytes(model_view) + point_tail(size)
    assert len(block) == OBJECT_BYTES
    return block


def fog_parameters(path: Any) -> tuple[int, float, tuple[float, float, float]]:
    """``(mode, density, colour)`` of the Fog at the end of ``path``; mode 0 is no fog.

    The GL pass's own numbers: ``density`` is the reciprocal of the visibility
    range, scaled by the path's matrix.
    """
    from OpenGLContext.scenegraph import fog as fognode

    if path is None:
        return (fognode.FOG_NONE, 0.0, (0.6, 0.7, 0.85))
    return path[-1].fogParameters(path.transformMatrix())  # type: ignore[no-any-return]  # the node's own answer


def strip_triangles(count: int, offset: int = 0) -> np.ndarray:
    """Corner indices of the triangles of a strip of ``count`` vertices starting at ``offset``."""
    if count < 3:
        return np.zeros(0, dtype=np.uint32)
    first = np.arange(count - 2, dtype=np.uint32)
    odd = (first % 2).astype(bool)
    corners = np.stack([first, first + 1, first + 2], axis=1)
    corners[odd] = corners[odd][:, [1, 0, 2]]
    return (corners.ravel() + offset).astype(np.uint32)


def without_translation(matrix: Any) -> np.ndarray:
    """``matrix`` with its move removed, so what it places follows the camera's turn and not its position."""
    stripped = np.array(matrix, dtype=np.float64, copy=True)
    stripped[3, :3] = 0.0
    stripped[:3, 3] = 0.0
    return stripped


def background_mesh(node: Any) -> Optional[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """A gradient Background's sphere as ``(positions, colours, triangle indices)``; None where it has no colours.

    Built as the GL pass builds it: the node's own ``buildSphere`` for one
    segment, turned about the vertical to make the ring, each segment a triangle
    strip.
    """
    from OpenGLContext.scenegraph.spherebackground import SEGMENTS

    build = getattr(node, 'buildSphere', None)
    if build is None:
        return None
    colour_set = node.colorSet()
    if not len(colour_set):
        return None
    vertices, colours = build(colour_set)
    segments = int(SEGMENTS)
    positions, shades, corners = [], [], []
    for index in range(segments):
        angle = index * 2.0 * np.pi / segments
        cos_a, sin_a = np.cos(angle), np.sin(angle)
        turned = np.array(vertices, dtype=np.float32, copy=True)
        turned[:, 0] = vertices[:, 0] * cos_a - vertices[:, 2] * sin_a
        turned[:, 2] = vertices[:, 0] * sin_a + vertices[:, 2] * cos_a
        corners.append(strip_triangles(len(vertices), index * len(vertices)))
        positions.append(turned)
        shades.append(np.asarray(colours, dtype=np.float32))
    return (np.concatenate(positions).astype(np.float32),
            np.concatenate(shades).astype(np.float32),
            np.concatenate(corners).astype(np.uint32))


@dataclass
class Walked:
    """What a walk of the scene found: shapes, lights, backgrounds and fogs with their paths, and the cameras' paths."""

    shapes: list[tuple[Any, Any]] = field(default_factory=list)
    lights: list[tuple[Any, Any]] = field(default_factory=list)
    backgrounds: list[tuple[Any, Any]] = field(default_factory=list)
    fogs: list[tuple[Any, Any]] = field(default_factory=list)
    #: The paths of the Viewpoints and NavigationInfos, which bind as the GL pass binds them.
    viewpoints: list[Any] = field(default_factory=list)
    navigations: list[Any] = field(default_factory=list)


def _children(nodes: Iterable[Any], parent: Any, kept: dict, fresh: dict) -> Iterator[tuple[Any, Any]]:
    for node in nodes:
        key = (id(parent), id(node))
        found = kept.get(key)
        # The entry holds its parent and node, so a key that is now another object's address is not taken for this one's
        if found is not None and found[0] is parent and found[1] is node:
            path = found[2]
        else:
            path = parent + node
        fresh[key] = (parent, node, path)
        yield node, path
        rendered = getattr(node, 'renderedChildren', None)
        if rendered is not None:
            yield from _children(rendered(), path, kept, fresh)


def walk(nodes: Iterable[Any], paths: Optional[dict] = None) -> Walked:
    """The shapes with geometry and the lights under ``nodes``, walked as the render pass walks.

    ``paths`` is the table of the last walk's paths, which this one reuses where a node is
    under the same parent and leaves holding this walk's: a path that is kept answers its
    transform from the scenegraph's cache, where a new one works it out.

    A light that is not on, an environment light and a texture projector are
    left out, as the GL pass leaves them out of its lamps.
    """
    from OpenGLContext.scenegraph import fog as fognode
    from OpenGLContext.scenegraph import nodepath

    found = Walked()
    kept = paths if paths is not None else {}
    root = kept.get('root')
    if root is None:    # an empty path is false, so not `or`
        root = nodepath.NodePath([])
    fresh: dict = {'root': root}
    for node, path in _children(nodes, root, kept, fresh):
        if getattr(node, 'geometry', None):    # an empty field is NULL, which is false
            found.shapes.append((node, path))
        elif isinstance(node, nodetypes.Background):
            found.backgrounds.append((node, path))
        elif isinstance(node, fognode.Fog):
            found.fogs.append((node, path))
        elif isinstance(node, nodetypes.Viewpoint):
            found.viewpoints.append(path)
        elif isinstance(node, nodetypes.NavigationInfo):
            found.navigations.append(path)
        elif isinstance(node, nodetypes.Light):
            if isinstance(node, x3dnodes.EnvironmentLight) or is_projector(node):
                continue
            if getattr(node, 'on', False):
                found.lights.append((node, path))
    kept.clear()
    kept.update(fresh)
    return found


def texture_texels(node: Any) -> Optional[np.ndarray]:
    """A texture node's image as ``(height, width, 4)`` uint8, bottom row first unless the node stores the top first.

    An ImageTexture holds a PIL picture once it has loaded, and a PixelTexture
    an SFImage.  None where the node has no pixels yet.
    """
    if node is None:
        return None
    image = getattr(node, 'image', None)
    if image is not None and hasattr(image, 'convert'):
        texels = np.asarray(image.convert('RGBA'), dtype=np.uint8)
        if not getattr(node, 'TOP_FIRST', False):
            texels = texels[::-1]
        return np.ascontiguousarray(texels)
    from OpenGLContext.scenegraph.imagetexture import sfimage_pixels

    if image is None or not len(image):
        return None
    decoded = sfimage_pixels(image, node)
    if decoded is None:
        return None
    components, width, height, data = decoded
    channels = np.frombuffer(data, dtype=np.uint8).reshape(height, width, components)
    out = np.empty((height, width, 4), dtype=np.uint8)
    if components in (1, 2):
        out[..., 0:3] = channels[..., 0:1]
    else:
        out[..., 0:3] = channels[..., 0:3]
    out[..., 3] = channels[..., components - 1] if components in (2, 4) else 255
    return out
