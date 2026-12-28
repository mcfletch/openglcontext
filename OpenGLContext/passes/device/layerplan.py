"""The texture layers and texture projectors of a device draw, worked out with no device.

A ``MultiTexture``, a cube map or a 3D texture in an appearance is drawn as the stage chain of
:mod:`~OpenGLContext.scenegraph.texturelayers`.  ``shaders/slang/pbr_lit.slang`` reads the chain from the end of its
``Mapping`` block (:func:`plan_layers`) with the arithmetic of ``_layers_inc.glsl``: each 2D layer is the texture
bound for its own place in the chain, the first cube map layer and the first 3D layer have a texture each, and a layer
with none of those is left out as the GL pass leaves it out.  The frame's texture projectors are the end of its
``Frame`` block (:func:`pack_projectors`), the arithmetic of ``_projectors_inc.glsl``.

See ``docs/renderapi.rst#webgpu-texture-layers``.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.scenegraph.texgen import TexGen
from OpenGLContext.scenegraph.texturelayers import KIND_3D, KIND_CUBE, MAX_LAYERS, LayerTable

log = logging.getLogger(__name__)

__all__ = [
    'LAYER_BYTES', 'LayerPlan', 'MAX_PROJECTORS', 'NO_LAYERS', 'NO_PROJECTORS', 'PICTURE_SIZE', 'PROJECTOR_BYTES',
    'bounds_of', 'pack_projectors', 'plan_layers',
]

#: The ``Mapping`` block's layer fields: the count, four words of info, twelve rows of transforms, eight vectors of
#: generator parameters, the factor, the low corner and size of the geometry's bounds, and the generator that makes the
#: first coordinate set (its mode, then its eight parameters).
LAYER_BYTES = 16 + MAX_LAYERS * 16 + 3 * MAX_LAYERS * 16 + 2 * MAX_LAYERS * 16 + 3 * 16 + 3 * 16
#: The layer fields of a draw with no chain.
NO_LAYERS = bytes(LAYER_BYTES)

#: How many projectors cast at once, and the side in texels their pictures are resampled to.
MAX_PROJECTORS = 4
PICTURE_SIZE = 512
#: The ``Frame`` block's projector fields: a matrix, colour, place and aim for each, then the count.
PROJECTOR_BYTES = MAX_PROJECTORS * (64 + 3 * 16) + 16
NO_PROJECTORS = bytes(PROJECTOR_BYTES)

_reported: set[str] = set()


def _report(message: str) -> None:
    if message not in _reported:
        _reported.add(message)
        log.warning(message)


class LayerPlan(NamedTuple):
    """One draw's chain as the shader reads it"""

    #: The layer fields of the ``Mapping`` block.
    block: bytes
    #: The kind each layer is read as (``KIND_2D``, ``KIND_CUBE``, ``KIND_3D``), 0 for a layer left out.
    kinds: tuple[int, ...]


def plan_layers(table: Optional[LayerTable], present: Sequence[bool],
                bounds: tuple[Sequence[float], Sequence[float]] = ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0)),
                generator: Optional[TexGen] = None) -> LayerPlan:
    """The layer fields for ``table``, given which of its layers have a texture to read; none for a draw with no chain

    ``present[i]`` is true where layer ``i``'s texture has pixels.  A cube map layer after the first and a 3D layer
    after the first are left out, and so is a layer with no pixels and no ``source``.  ``bounds`` is the low corner and
    size of the geometry, which a 3D layer with no coordinates is read across.  ``generator`` is the
    :class:`~OpenGLContext.scenegraph.texgen.TexGen` that makes the geometry's first coordinate set, or None where it
    reads them from its vertices.
    """
    layers = () if table is None else table.layers[:MAX_LAYERS]
    info = np.zeros((MAX_LAYERS, 4), np.uint32)
    rows = np.zeros((3 * MAX_LAYERS, 4), np.float32)
    rows[0::3, 0] = rows[1::3, 1] = rows[2::3, 2] = 1.0
    parameters = np.zeros((2 * MAX_LAYERS, 4), np.float32)
    kinds = []
    cube = volume = False
    for index, layer in enumerate(layers):
        usable = True
        if layer.kind == KIND_CUBE:
            usable = not cube
            cube = cube or usable
            if not usable:
                _report('A cube map layer is left out: the renderer reads one cube map a draw')
        elif layer.kind == KIND_3D:
            usable = not volume
            volume = volume or usable
            if not usable:
                _report('A 3D texture layer is left out: the renderer reads one 3D texture a draw')
        found = layer.kind if layer.source != 0 or (usable and present[index]) else 0
        kinds.append(found)
        info[index] = (
            found | (layer.coordinate << 2) | ((layer.set & 1) << 5) | ((layer.generator & 15) << 6),
            layer.mode | (layer.alpha_mode << 5),
            layer.source | (layer.function << 2),
            index)
        rows[3 * index:3 * index + 3] = layer.transform
        values = (tuple(layer.parameters) + (0.0,) * 8)[:8]
        parameters[2 * index] = values[:4]
        parameters[2 * index + 1] = values[4:]
    low, size = bounds if table is not None and table.needs_box else ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
    factor = (1.0, 1.0, 1.0, 1.0) if table is None else table.factor
    mode, values = (0, ()) if generator is None else (generator.mode, tuple(generator.parameters))
    block = b''.join((
        np.array([len(kinds), 0, 0, 0], np.uint32).tobytes(), info.tobytes(), rows.tobytes(), parameters.tobytes(),
        np.array(factor, np.float32).tobytes(),
        np.array([*low, 0.0], np.float32).tobytes(), np.array([*size, 0.0], np.float32).tobytes(),
        np.array([mode, 0, 0, 0], np.uint32).tobytes(),
        np.array((tuple(values) + (0.0,) * 8)[:8], np.float32).tobytes()))
    assert len(block) == LAYER_BYTES
    return LayerPlan(block, tuple(kinds))


def bounds_of(positions: Any) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """The low corner and size of the box that holds ``positions``, the unit cube for none"""
    points = np.asarray(positions, np.float64).reshape(-1, 3)
    if not len(points) or not np.all(np.isfinite(points)):
        return (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
    low, high = points.min(axis=0), points.max(axis=0)
    return tuple(float(v) for v in low), tuple(float(v) for v in high - low)


def pack_projectors(cast: Sequence[tuple[Any, Any]]) -> bytes:
    """The projector fields of the ``Frame`` block for ``cast``, ``(node, projection)`` of each projector that casts

    A projection is :func:`~OpenGLContext.scenegraph.textureprojector.projector_matrix`'s answer.  Each projector is
    its world-to-clip matrix, its colour with its intensity, its place with 1 for a perspective, and its direction with
    the bits for a near and a far bound.
    """
    matrices = np.zeros((MAX_PROJECTORS, 4, 4), np.float32)
    colours = np.zeros((MAX_PROJECTORS, 4), np.float32)
    places = np.zeros((MAX_PROJECTORS, 4), np.float32)
    aims = np.zeros((MAX_PROJECTORS, 4), np.float32)
    for slot, (node, found) in enumerate(cast[:MAX_PROJECTORS]):
        matrices[slot] = found.matrix
        colours[slot] = tuple(node.color)[:3] + (float(node.intensity),)
        places[slot] = (*found.location, 1.0 if found.perspective else 0.0)
        aims[slot] = (*found.direction, float(found.bounded[0] | (found.bounded[1] << 1)))
    block = b''.join((matrices.tobytes(), colours.tobytes(), places.tobytes(), aims.tobytes(),
                      np.array([min(len(cast), MAX_PROJECTORS), 0, 0, 0], np.uint32).tobytes()))
    assert len(block) == PROJECTOR_BYTES
    return block
