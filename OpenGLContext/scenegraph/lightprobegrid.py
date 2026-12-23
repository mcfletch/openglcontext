"""``LightProbeGrid``: baked or captured irradiance in a box of probes, for lighting what moves.

A lightmap lights the surfaces that were there when the world was baked. A character, a vehicle or a
door has no lightmap coordinates, and a :class:`LightProbeGrid` lights it: a regular grid of probes, each
holding the light that reaches its point as nine spherical-harmonic coefficients of RGB, and optionally
the distance to the nearest surface in every direction, so a probe on the far side of a wall is left out
of the blend. The lit pass reads the eight probes around a surface (four with ``interpolation``
``TETRAHEDRAL``) and weights them by position, by how far each faces the surface and by that visibility.
The arithmetic is :mod:`OpenGLContext.passes.probegrid`, the shader is ``shaders/_probegrid_inc.glsl``,
and ``docs/probegrid.rst`` is the guide.

``center`` and ``size`` are the box in metres; ``resolution`` is how many probes lie along each axis (whole
numbers of at least 1, the first and last on the box's faces). The data is named by URL: ``irradiance`` is
a file of coefficients and ``visibility`` a file of distance records
(:mod:`OpenGLContext.loaders.probegridfile`), a ``data:`` URL where the document carries its own. Both
are read in the background, relative to the document, and a grid with no irradiance yet lights nothing.
``bias`` is the distance in metres a surface is moved along its normal before its lookup, which keeps a
surface from reading the probes behind it; ``intensity`` scales the light; ``margin`` is how far in metres past
the outermost probes the grid lights fully before its light fades. ``probesPerFrame`` above 0 has that
many probes captured again each frame, the ones nearest the camera and the lights first, so the grid follows a
world that changes (see :mod:`OpenGLContext.passes.probegridbake`); each frame is then drawn, since a capture
is waiting. Where a zone with a probe of
its own covers a surface, the zone's capture lights it and the grid lights what the zone leaves.

The node is in the engine's ``OpenGLContext`` component, so X3D documents of every encoding name it. The
box is placed by the transforms above the node through its centre; rotation and scale of the parents do
not turn or resize it, because the lookup is made in an axis-aligned frame.
"""
from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any, Optional, Union, cast

import numpy as np
from vrml import field, fieldtypes, node, protofunctions
from vrml.vrml97 import nodetypes
from vrml.x3d import components, loadsensor

from OpenGLContext.loaders import probegridfile
from OpenGLContext.passes import probegrid

log = logging.getLogger(__name__)

__all__ = ['LightProbeGrid', 'bound_grid']

#: The ``interpolation`` values: eight probes with trilinear weights, or four with tetrahedral ones.
INTERPOLATIONS = ('TRILINEAR', 'TETRAHEDRAL')

#: How many :meth:`LightProbeGrid.update_probes` calls the node remembers the probes of.
_LOGGED = 64

#: The fields that name a data file, and the kind of file each reads.
_FILES = {'irradiance': probegridfile.IRRADIANCE, 'visibility': probegridfile.VISIBILITY}


def prepare_loading() -> None:
    """Make a background read's imports, here on the calling thread."""
    import OpenGLContext.loaders.loader  # noqa: F401 imported for the loader thread


class DataURLField(fieldtypes.MFString):
    """A data file's ``url``: setting it reads the file again."""

    fieldType = 'MFString'

    def fset(self, client: Any, value: Any, notify: int = 1) -> Any:
        value = super().fset(client, value, notify)
        client.reload(self.name)
        return value


class LightProbeGrid(nodetypes.Children, node.Node):
    """A box of light probes; see the module docstring."""

    PROTO = 'LightProbeGrid'
    COMPONENT = ('OpenGLContext', 1)
    SINCE = '4.0'

    center = field.newField('center', 'SFVec3f', 1, [0.0, 0.0, 0.0])
    size = field.newField('size', 'SFVec3f', 1, [8.0, 4.0, 8.0])
    resolution = field.newField('resolution', 'SFVec3f', 1, [5.0, 3.0, 5.0])
    irradiance = DataURLField('irradiance', 1, list)
    visibility = DataURLField('visibility', 1, list)
    bias = field.newField('bias', 'SFFloat', 1, probegrid.DEFAULT_BIAS)
    intensity = field.newField('intensity', 'SFFloat', 1, 1.0)
    interpolation = field.newField('interpolation', 'SFString', 1, 'TRILINEAR')
    margin = field.newField('margin', 'SFFloat', 1, 0.0)
    probesPerFrame = field.newField('probesPerFrame', 'SFInt32', 1, 0)
    enabled = field.newField('enabled', 'SFBool', 1, True)

    def __init__(self, **named: Any) -> None:
        self.__dict__['_version'] = 0
        self.__dict__['_coefficients'] = None
        self.__dict__['_tiles'] = None
        self.__dict__['_held'] = {}
        self.__dict__['_log'] = []
        self.__dict__['_floor'] = 0
        super().__init__(**named)

    # -- the layout ------------------------------------------------------------
    @property
    def counts(self) -> tuple[int, int, int]:
        """``resolution`` as whole probe counts, each at least 1."""
        found = [1, 1, 1]
        for axis, value in enumerate(self.resolution[:3]):
            number = float(value)
            found[axis] = max(1, int(round(number))) if np.isfinite(number) else 1
        return found[0], found[1], found[2]

    @property
    def layout(self) -> probegrid.ProbeLayout:
        """The probes' places: ``center``, ``size`` (made positive) and :attr:`counts`, lighting fully ``margin`` metres past them (none where it is negative or not finite)."""
        size = [abs(float(v)) if np.isfinite(float(v)) else 0.0 for v in self.size]
        margin = float(self.margin)
        return probegrid.ProbeLayout([float(v) for v in self.center], size, self.counts,
                                     margin if np.isfinite(margin) and margin > 0.0 else 0.0)

    @property
    def tetrahedral(self) -> bool:
        """Whether four probes are blended in place of eight."""
        return str(self.interpolation).upper() == 'TETRAHEDRAL'

    # -- the data --------------------------------------------------------------
    @property
    def version(self) -> int:
        """A count that moves each time the probes' data changes: what a context compares to upload it again."""
        return int(self.__dict__['_version'])

    def _bump(self, indices: Optional[np.ndarray] = None) -> None:
        """Count a change of the data; ``indices`` are the probes that changed, None where any may have."""
        version = self.__dict__['_version'] = self.__dict__['_version'] + 1
        changes = self.__dict__['_log']
        if indices is None:
            changes.clear()
            self.__dict__['_floor'] = version
            return
        changes.append((version, indices))
        if len(changes) > _LOGGED:
            self.__dict__['_floor'] = changes.pop(0)[0]

    def changes_since(self, version: int) -> Optional[np.ndarray]:
        """The probes changed after ``version``, or None where the node cannot say and every probe is to be read again.

        A node remembers the probes of its last few :meth:`update_probes` calls, so a context that has
        uploaded the data once writes only those.
        """
        if version < self.__dict__['_floor']:
            return None
        found = [rows for number, rows in self.__dict__['_log'] if number > version]
        return np.unique(np.concatenate(found)) if found else np.zeros(0, dtype=np.intp)

    @property
    def coefficients(self) -> Optional[np.ndarray]:
        """The stored irradiance of every probe, ``(count, 9, 3)`` float32, or None before it is read."""
        found: Optional[np.ndarray] = self.__dict__['_coefficients']
        return found

    @property
    def tiles(self) -> Optional[np.ndarray]:
        """The visibility record of every probe, ``(count, 8, 8, 2)`` float32, or None where there is none."""
        found: Optional[np.ndarray] = self.__dict__['_tiles']
        return found

    @property
    def filled(self) -> bool:
        """Whether the node is enabled and holds irradiance for every probe of its layout."""
        return bool(self.enabled) and self._holds('irradiance')

    def _holds(self, which: str) -> bool:
        """Whether the data of ``which`` was made for the counts the node has now."""
        values = self.coefficients if which == 'irradiance' else self.tiles
        return values is not None and self.__dict__['_held'].get(which) == self.counts

    @property
    def visibility_tiles(self) -> Optional[np.ndarray]:
        """The visibility records if there is one for every probe, else None."""
        return self.tiles if self._holds('visibility') else None

    def set_probes(self, coefficients: Optional[np.ndarray], tiles: Optional[np.ndarray] = None) -> None:
        """Hold ``coefficients`` ``(count, 9, 3)`` and ``tiles`` ``(count, 8, 8, 2)`` as the probes' data.

        ``count`` is the number of probes in :attr:`layout`; ``tiles`` None keeps no visibility records. The node
        holds copies of the arrays.
        ``ValueError`` where a shape is not that. A grid baked in memory is set this way; :meth:`embed` writes it
        into the url fields for a document to carry.
        """
        count = self.layout.count
        counts = self.counts
        found: list[Optional[np.ndarray]] = []
        for name, array, shape in (('coefficients', coefficients, (count, 9, 3)),
                                   ('tiles', tiles, (count, 8, 8, 2))):
            if array is None:
                found.append(None)
                continue
            values = np.array(array, dtype='f4', order='C')     # a copy: update_probes writes into what the node holds
            if values.shape != shape:
                raise ValueError('%s of %d probes are shaped %r, not %r' % (name, count, shape, values.shape))
            found.append(values)
        self.__dict__['_coefficients'], self.__dict__['_tiles'] = found
        self.__dict__['_held'] = {name: counts for name, array in
                                  (('irradiance', found[0]), ('visibility', found[1])) if array is not None}
        self._bump()

    def update_probes(self, indices: Union[Sequence[int], np.ndarray], coefficients: np.ndarray,
                      tiles: Optional[np.ndarray] = None) -> None:
        """Replace the data of the probes ``indices``, as a runtime update does a few probes a frame.

        ``ValueError`` where the node holds no data yet or the arrays do not have a row for each index.
        """
        held = self.coefficients
        if held is None or not self._holds('irradiance'):
            raise ValueError('there is no data to update: the grid holds none for its %d probes' % (self.layout.count,))
        rows = np.asarray(indices, dtype=np.intp)
        values = np.asarray(coefficients, dtype='f4')
        if values.shape != (len(rows), 9, 3):
            raise ValueError('%d probes need coefficients of shape %r, not %r' % (len(rows), (len(rows), 9, 3), values.shape))
        held[rows] = values
        if tiles is not None:
            records = self.visibility_tiles
            if records is None:
                records = np.zeros((self.layout.count, 8, 8, 2), dtype='f4')
                records[..., 0] = 1e4
                records[..., 1] = 1e8
                self.__dict__['_tiles'] = records
                self.__dict__['_held']['visibility'] = self.counts
                self._bump()
            records[rows] = np.asarray(tiles, dtype='f4').reshape(len(rows), 8, 8, 2)
        self._bump(rows)

    def embed(self) -> None:
        """Write the held data into ``irradiance`` and ``visibility`` as ``data:`` URLs, so a document carries it.

        A node reading them again gets the data at half-float precision; this node keeps the data it holds.
        """
        held, records = self.coefficients, self.visibility_tiles
        if held is None or not self._holds('irradiance'):
            raise ValueError('there is no data to embed')
        counts = self.counts
        self.__dict__['_embedding'] = True
        try:
            self.irradiance = [probegridfile.data_uri(probegridfile.encode_irradiance(counts, held))]
            if records is not None:
                self.visibility = [probegridfile.data_uri(probegridfile.encode_visibility(counts, records))]
        finally:
            self.__dict__['_embedding'] = False

    def sample(self, points: np.ndarray, normals: np.ndarray) -> np.ndarray:
        """The grid's irradiance over pi at each point for a surface facing each normal, ``(P, 3)``.

        What the shader computes, scaled by ``intensity``. A grid that holds no data answers black.
        """
        p = np.atleast_2d(np.asarray(points, dtype='d'))
        stored = self.coefficients
        if stored is None or not self.filled:
            return np.zeros((len(p), 3))
        found: np.ndarray = probegrid.sample_irradiance(
            self.layout, stored, self.visibility_tiles, p, normals,
            'tetrahedral' if self.tetrahedral else 'trilinear', float(self.bias))
        return cast('np.ndarray', found * float(self.intensity))

    # -- reading the urls ------------------------------------------------------
    def reload(self, which: str) -> None:
        """Read the file ``which`` ('irradiance' or 'visibility') names, on the loader pool.

        An empty url drops what that file gave; a url that has not been read yet leaves the data as it is.
        """
        if self.__dict__.get('_embedding'):
            return
        generations = self.__dict__.setdefault('_generations', {})
        generation = generations[which] = generations.get(which, 0) + 1
        urls = [str(entry) for entry in self.__dict__.get(which, ())]
        if not urls:
            self.__dict__['_coefficients' if which == 'irradiance' else '_tiles'] = None
            self.__dict__['_held'].pop(which, None)
            self._bump()
            return
        from OpenGLContext import context  # noqa: PLC0415 the context module imports the passes
        from OpenGLContext.loaders import background  # noqa: PLC0415 beside the pool's use
        loadsensor.set_load_state(self, loadsensor.LOADING)
        background.load_in_background(
            ' '.join(urls), self.loadBackground, which, urls, generation, context.Context.allContexts,
            prepare=prepare_loading)

    def loadBackground(self, which: str, urls: Sequence[str], generation: int, contexts: Sequence[Any] = ()) -> None:
        """Fetch the first of ``urls`` that holds a file of the right kind; runs on the loader pool.

        The file's probe counts are kept with its data, so a node whose ``resolution`` differs is not filled.
        """
        from OpenGLContext.loaders.loader import Loader  # noqa: PLC0415 imported by prepare
        from OpenGLContext.loaders.resolver import decode_data_uri  # noqa: PLC0415 imported by prepare
        root = protofunctions.root(self)
        base = getattr(root, 'baseURI', None) if root else None
        for entry in urls:
            try:
                if entry.startswith('data:'):
                    data = decode_data_uri(entry, probegridfile.MAXIMUM_PROBES * 256 + 64)
                else:
                    _resolved, _name, file, _headers = Loader(entry, baseURL=base)
                    with file:
                        data = file.read()
                found = probegridfile.decode(data)
                if found.kind != _FILES[which]:
                    raise ValueError('it is not a %s file' % (which,))
            except (OSError, ValueError) as err:
                log.warning('%s: the %s url %s was not read: %s', self, which, entry[:64], err)
                continue
            if generation != self.__dict__.get('_generations', {}).get(which):
                return
            self.__dict__['_coefficients' if which == 'irradiance' else '_tiles'] = found.values
            self.__dict__['_held'][which] = found.counts
            self._bump()
            loadsensor.set_load_state(self, loadsensor.LOADED)
            for reference in contexts:
                alive = reference()
                if alive is not None:
                    alive.triggerRedraw(1)
            return
        loadsensor.set_load_state(self, loadsensor.FAILED)


components.register(LightProbeGrid)


def _box_distance(grid: LightProbeGrid, path: Any, eye: Any) -> tuple[float, float]:
    """How far ``eye`` is from the world box of ``grid`` (0 inside it), and the box's volume."""
    layout = grid.layout
    matrix = getattr(path, 'transformMatrix', None)
    shift = np.zeros(3)
    if matrix is not None:
        shift = (np.append(layout.center, 1.0) @ np.asarray(matrix(), dtype='d'))[:3] - layout.center
    low, high = np.asarray(layout.box_minimum) + shift, np.asarray(layout.box_maximum) + shift
    outside = np.maximum(np.maximum(low - np.asarray(eye, dtype='d')[:3], np.asarray(eye, dtype='d')[:3] - high), 0.0)
    return float(np.linalg.norm(outside)), float(np.prod(high - low))


def bound_grid(paths: Any, eye: Any = None) -> Optional[tuple[Any, LightProbeGrid]]:
    """The filled grid among ``paths`` that lights a frame seen from ``eye``, with its path, or None.

    One grid lights a frame; an empty or disabled node is passed over, so it does not darken a scene
    that has a filled one further down. Given the camera's place in the world, it is the grid whose box holds
    the camera (the smallest where several do) or, with none holding it, the nearest box, so a world with a grid
    for each tile is lit by the tile the camera is in. Without ``eye`` it is the first filled one.
    """
    best: Optional[tuple[tuple[float, float], Any, LightProbeGrid]] = None
    for path in paths or ():
        if getattr(path, 'broken', False):
            continue
        grid = path[-1]
        if not grid.filled:
            continue
        if eye is None:
            return path, grid
        score = _box_distance(grid, path, eye)
        if best is None or score < best[0]:
            best = (score, path, grid)
    return None if best is None else (best[1], best[2])
