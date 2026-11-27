"""Light-probe grids authored in a model: the ``probegrid`` kind.

A glTF node tagged ``OGLC_hook = {"kind": "probegrid", ...}`` is a
:class:`~OpenGLContext.scenegraph.lightprobegrid.LightProbeGrid` whose centre is the node's origin, so the
node's own translation places the box (rotation and scale of the node and its parents do not turn or resize
it). What the node holds is kept: its children are drawn as before. ``OGLC_hook = "probegrid"`` is the
shorthand, an empty grid with every default. The parameters are the grid's fields, all optional:

``size``
    The box in metres along x, y and z. Default 8, 4, 8.
``resolution``
    Probes along each axis, whole numbers of at least 1. Default 5, 3, 5.
``bias``
    Metres a surface is moved along its normal before its lookup. Default 0.2.
``intensity``
    A multiplier on the light. Default 1.
``interpolation``
    ``TRILINEAR`` (eight probes) or ``TETRAHEDRAL`` (four). Default ``TRILINEAR``.
``irradiance``, ``visibility``
    A ``data:`` URI, or a file beside the document, of the baked coefficients and distance records
    (:mod:`OpenGLContext.loaders.probegridfile`). The files are read as the document loads and must
    hold the counts ``resolution`` names; a grid with no irradiance lights nothing.

:func:`hook_for` writes the block a grid loads back from, with its data as ``data:`` URIs, for a tool that
writes the document (``SceneNode(extras={'OGLC_hook': hook_for(grid)})``). The 3D Tiles baker writes
files and names them instead.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from OpenGLContext.loaders import probegridfile
from OpenGLContext.loaders.documentvalues import DocumentValues
from OpenGLContext.loaders.gltf import hooks
from OpenGLContext.loaders.resolver import decode_data_uri
from OpenGLContext.scenegraph.group import Group
from OpenGLContext.scenegraph.lightprobegrid import INTERPOLATIONS, LightProbeGrid

log = logging.getLogger(__name__)

__all__ = ['KIND', 'grid_for', 'hook_for', 'probegrid_hook']

#: What a document names this hook.
KIND = 'probegrid'


def _read(source: str, kind: int, counts: tuple[int, int, int], what: str, ctx: Any) -> Optional[Any]:
    """The values of the probe file ``source`` names, or None where it cannot be read as ``what`` for ``counts``."""
    try:
        if source.startswith('data:'):
            data = decode_data_uri(source, probegridfile.MAXIMUM_PROBES * 256 + 64)
        else:
            data = ctx.resolver.fetch(source)
        found = probegridfile.decode(data)
        if found.kind != kind:
            raise ValueError('it is not a %s file' % (what,))
        if found.counts != counts:
            raise ValueError('it holds %dx%dx%d probes and the grid has %dx%dx%d' % (found.counts + counts))
    except (OSError, ValueError) as err:
        ctx.values.warn('the probe grid %s %s was not read: %s' % (what, source[:48], err))
        return None
    return found.values


def grid_for(params: Any, ctx: Any) -> LightProbeGrid:
    """The grid a tag's parameters describe, with its data where ``ctx`` can read the files.

    A value that cannot be read as its parameter's type is reported and left at the default.
    """
    values: DocumentValues = ctx.values
    default = LightProbeGrid()
    found: dict[str, Any] = {}
    for name in ('size', 'resolution'):
        if name in params:
            found[name] = values.vector(params[name], tuple(float(v) for v in getattr(default, name)), 'probegrid ' + name)
    if 'bias' in params:
        found['bias'] = values.number(params['bias'], float(default.bias), 'probegrid bias', minimum=0.0)
    if 'intensity' in params:
        found['intensity'] = values.number(params['intensity'], 1.0, 'probegrid intensity', minimum=0.0)
    if 'interpolation' in params:
        found['interpolation'] = values.choice(
            params['interpolation'], 'trilinear', 'probegrid interpolation', [name.lower() for name in INTERPOLATIONS]).upper()
    grid = LightProbeGrid(**found)
    counts = grid.counts
    stored = tiles = None
    if isinstance(params.get('irradiance'), str):
        stored = _read(params['irradiance'], probegridfile.IRRADIANCE, counts, 'irradiance', ctx)
    if stored is not None and isinstance(params.get('visibility'), str):
        tiles = _read(params['visibility'], probegridfile.VISIBILITY, counts, 'visibility', ctx)
    if stored is not None:
        grid.set_probes(stored, tiles)
    return grid


def hook_for(grid: LightProbeGrid) -> dict[str, Any]:
    """The ``OGLC_hook`` block that loads back as ``grid``, with its data in ``data:`` URIs.

    The box's centre is the node the block is written on, so ``center`` is not written.
    """
    default = LightProbeGrid()
    written: dict[str, Any] = {'kind': KIND, 'size': [float(v) for v in grid.size], 'resolution': list(grid.counts)}
    for name in ('bias', 'intensity'):
        if getattr(grid, name) != getattr(default, name):
            written[name] = float(getattr(grid, name))
    if grid.tetrahedral:
        written['interpolation'] = 'TETRAHEDRAL'
    stored = grid.coefficients
    if grid.filled and stored is not None:
        written['irradiance'] = probegridfile.data_uri(probegridfile.encode_irradiance(grid.counts, stored))
        tiles = grid.visibility_tiles
        if tiles is not None:
            written['visibility'] = probegridfile.data_uri(probegridfile.encode_visibility(grid.counts, tiles))
    return written


def probegrid_hook(ctx: Any) -> Any:
    """Make a tagged node a probe grid, leaving what is under it where it is; a tag on a material is not read."""
    if ctx.at != 'node':
        return None
    grid = grid_for(ctx.params, ctx)
    return Group(children=[*ctx.children, grid]), False


hooks.register(KIND, probegrid_hook, shareable=False)
