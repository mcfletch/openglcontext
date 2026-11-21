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
    'FRAME_BYTES', 'LightRecord', 'MAX_LIGHTS', 'OBJECT_BYTES', 'VERTEX_FLOATS',
    'VERTEX_LAYOUT', 'Walked', 'has_headlight', 'light_records', 'matrix_bytes',
    'normal_matrix_bytes', 'pack_frame', 'pack_object', 'scene_ambient', 'texture_texels',
    'vertex_data', 'walk', 'webgpu_clip',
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

#: Two matrices and four vectors: the shader's ``Object``.
OBJECT_BYTES = 2 * 64 + 4 * 16
#: The projection, the fill and display vectors, and the lights: ``Frame``.
_LIGHT_BYTES = 6 * 16
FRAME_BYTES = 64 + 2 * 16 + MAX_LIGHTS * _LIGHT_BYTES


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


def pack_object(model_view: Any, factors: dict, alpha: float, textured: bool,
                vertex_colours: bool) -> bytes:
    """One draw's ``Object`` block: its matrices, material factors and switches.

    ``factors`` is :func:`OpenGLContext.passes.pbrpass._material_factors`'s
    answer for the shape's material; ``alpha`` is its opacity.
    """
    base = tuple(float(v) for v in factors['base_color'][:3]) + (float(alpha),)
    emissive = tuple(float(v) for v in factors['emissive'][:3]) + (0.0,)
    params = (float(factors['metallic']), float(factors['roughness']),
              1.0 if textured else 0.0, 1.0 if vertex_colours else 0.0)
    flags = (1.0 if factors.get('unlit') else 0.0, 0.0, 0.0, 0.0)
    block = (matrix_bytes(model_view) + normal_matrix_bytes(model_view)
             + np.array([base, emissive, params, flags], dtype=np.float32).tobytes())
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
               exposure: float, tone_curve: int, linear: bool) -> bytes:
    """The frame's ``Frame`` block: projection, fill light, display settings and lights."""
    held = list(lights)[:MAX_LIGHTS]
    head = np.array([
        (float(ambient[0]), float(ambient[1]), float(ambient[2]), 0.0),
        (float(exposure), float(tone_curve), 1.0 if linear else 0.0, float(len(held))),
    ], dtype=np.float32).tobytes()
    packed = b''.join(light.pack() for light in held)
    packed += bytes(_LIGHT_BYTES * (MAX_LIGHTS - len(held)))
    block = matrix_bytes(clip) + head + packed
    assert len(block) == FRAME_BYTES
    return block


@dataclass
class Walked:
    """What a walk of the scene found: shapes and lights, each with its path."""

    shapes: list[tuple[Any, Any]] = field(default_factory=list)
    lights: list[tuple[Any, Any]] = field(default_factory=list)


def _children(nodes: Iterable[Any], parent: Any) -> Iterator[tuple[Any, Any]]:
    for node in nodes:
        path = parent + node
        yield node, path
        rendered = getattr(node, 'renderedChildren', None)
        if rendered is not None:
            yield from _children(rendered(), path)


def walk(nodes: Iterable[Any]) -> Walked:
    """The shapes with geometry and the lights under ``nodes``, walked as the render pass walks.

    A light that is not on, an environment light and a texture projector are
    left out, as the GL pass leaves them out of its lamps.
    """
    from OpenGLContext.scenegraph import nodepath

    found = Walked()
    for node, path in _children(nodes, nodepath.NodePath([])):
        if getattr(node, 'geometry', None):    # an empty field is NULL, which is false
            found.shapes.append((node, path))
        elif isinstance(node, nodetypes.Light):
            if isinstance(node, x3dnodes.EnvironmentLight) or is_projector(node):
                continue
            if getattr(node, 'on', False):
                found.lights.append((node, path))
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
