"""What the lit pass sets and draws for one opaque shape, resolved once and replayed while nothing it was made from
changes

Drawing a shape through :meth:`Shape.Render <OpenGLContext.scenegraph.shape.Shape.Render>`
asks the appearance, the material, its textures, the geometry and the program
the same questions every frame: which material block, which maps on which
units, which texture mapping, which alpha mode, which mesh at which level of
detail. A :class:`ShapeDraw` holds the answers for one shape, in the
context's cache beside the shape's other state (:mod:`~OpenGLContext.passes.shapestate`),
and is made again when a field of a node it was made from is set.

A draw from it is a comparison with what the program holds from the draw
before and a call for each difference: the program switch, the uniforms that
differ (:class:`DrawState`), the material block, the maps on their units, the
vertex array, the cull state, the two matrices and the draw. A run of shapes
that differ only in their material block costs one block bind each.

The shapes drawn this way are the opaque ones that are one mesh drawn by the lit program, in a frame that has nothing to
say for each shape (no picking, scoped lights, local fog, clip planes or baked light grid). The zones reaching a shape
and the planar reflections it reads are set by the pass before its draw. Every other shape goes through
``Shape.Render``, which sets all of that for itself. :func:`plan_run` says which shapes of a run are drawn from their
records, and :meth:`ShapeDrawMixin.draw_planned` draws one.
"""
from __future__ import annotations

import functools
import weakref
from collections.abc import Callable, Hashable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, NamedTuple, Optional

import numpy as np
from vrml.x3d import loadsensor

from OpenGLContext import renderoptions
from OpenGLContext.passes import drawruns, materialpool, shapestate
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import CullMode, FrontFace, IndexFormat, PrimitiveTopology, TextureKind
from OpenGLContext.strictfailures import reraise_if_strict

__all__ = ['DEFER', 'DRAW_KEY', 'DrawState', 'Fit', 'Look', 'Piece', 'Planned', 'ShapeDraw', 'ShapeDrawMixin',
           'draw_of', 'frame_allows', 'levels_of', 'plan_run', 'records_enabled', 'state_of']

#: The key a shape's draw is held under in the context's cache.
DRAW_KEY = 'shape.draw'

#: What a maker answers for a draw that must wait for another frame (the frame's time for making GL objects is spent),
#: and is not kept.
DEFER: Any = object()

#: The topology of each primitive mode a mesh is drawn in.
_TOPOLOGIES = {4: PrimitiveTopology.TRIANGLE_LIST, 5: PrimitiveTopology.TRIANGLE_STRIP,
               6: PrimitiveTopology.TRIANGLE_FAN, 1: PrimitiveTopology.LINE_LIST,
               3: PrimitiveTopology.LINE_STRIP, 2: PrimitiveTopology.LINE_LOOP}

#: Shape methods a shape class must leave as ``Shape`` has them for its draw to be the one of a plain shape.
_SHAPE_METHODS = ('Render', '_render_shader', '_render_shader_drawn', '_render_pbr', 'waitsForObjects',
                  'publishProperties', 'repeatsDrawState', 'fillStyle', '_rememberDrawState')

#: Where a program's location cache keeps the locations of its two matrices.
_MATRICES = '\0matrices'

#: A draw not yet made.
_UNMADE: Any = object()

#: Marks ``_boundTextures`` while the units hold what :meth:`ShapeDrawMixin.bind_look` put on them.
_REPLAY = object()


def records_enabled(source: Any) -> bool:
    """Whether shapes are drawn from their records: the definition's ``drawing.shapeRecords``, else
    ``OPENGLCONTEXT_SHAPE_RECORDS``
    """
    return renderoptions.option_flag(source, 'drawing.shapeRecords')


class Look(NamedTuple):
    """What a shape's appearance says about how it is drawn"""

    material: Any
    appearance: Any
    mapping: Any
    impostor: tuple[int, bool]
    alpha: float
    alpha_code: int
    cutoff: float
    #: Whether the material is a channel material, which has a transmission factor and a lightmap strength.
    channel: bool
    transmission: float
    lightmap: float
    fill: Any
    #: The material's texture nodes by channel.
    maps: dict[str, Any]
    #: A value equal for two looks that set the same uniforms.
    key: Hashable

    def with_alpha_code(self, code: int) -> 'Look':
        """This look drawn in the alpha mode ``code``"""
        key: Any = self.key      # the tuple make_shape_draw builds, whose fourth value is the alpha code
        return self._replace(alpha_code=code, key=(*key[:3], code, *key[4:]))


class Fit(NamedTuple):
    """What a look binds in one lit program: its maps on their units, and what the shader is told of them"""

    #: ``(unit, texture)`` for each map; the texture's name is read when it is bound.
    binds: tuple[tuple[int, Any], ...]
    #: The ``materialTextures`` bits of the maps.
    sampled: int
    #: The slots the draw's extra 2D textures are read through (:class:`~OpenGLContext.passes.pbrpass.DrawSlots`).
    slots: Any
    #: Whether the split-sum table's sampler is pointed at the borrowed unit.
    borrowing: bool


class DrawState:
    """The uniforms a draw leaves set that are neither its material block nor its maps

    One is made for each distinct set of values, so two draws that leave the program
    alike hold the same object and a pass compares them with ``is``. The values are
    copied from the :class:`Look`, which holds the scene's material, appearance and maps:
    the states are kept in a table that outlives every scene.
    """

    __slots__ = ('alpha', 'alpha_code', 'borrowing', 'channel', 'cutoff', 'fill', 'impostor', 'lightmap', 'mapping',
                 'sampled', 'transmission', 'vertex_colors')

    def __init__(self, look: Look, sampled: int, borrowing: bool, vertex_colors: bool) -> None:
        self.mapping = look.mapping
        self.impostor = look.impostor
        self.alpha = look.alpha
        self.alpha_code = look.alpha_code
        self.cutoff = look.cutoff
        self.channel = look.channel
        self.transmission = look.transmission
        self.lightmap = look.lightmap
        self.fill = look.fill
        self.sampled = sampled
        self.borrowing = borrowing
        self.vertex_colors = vertex_colors


#: The states made, by what they set. A state not found here is made again, so a table that is
#: emptied costs one application of the uniforms and is never wrong.
_STATES: dict[Hashable, DrawState] = {}
_MOST_STATES = 4096


def state_of(look: Look, fit: Fit, vertex_colors: bool) -> DrawState:
    """The :class:`DrawState` of a draw of ``look`` fitted as ``fit``, of a mesh with or without vertex colours"""
    key = (look.key, fit.sampled, fit.borrowing, vertex_colors)
    found = _STATES.get(key)
    if found is None:
        if len(_STATES) >= _MOST_STATES:
            _STATES.clear()
        found = _STATES[key] = DrawState(look, fit.sampled, fit.borrowing, vertex_colors)
    return found


class Piece:
    """One mesh of a shape at one level of detail, ready to draw

    ``vertex_array`` is bound before the draw and ``draw()`` issues it. ``solid`` says whether
    faces that wind away are culled, and ``checked`` holds the programs the mesh's inputs
    have been compared with.
    """

    __slots__ = ('checked', 'draw', 'gpu', 'mesh', 'slot', 'solid', 'vertex_array', 'vertex_colors')

    def __init__(self, mesh: Any, gpu: Any, draw: Callable[[], None], slot: Any = None) -> None:
        self.mesh = mesh
        self.gpu = gpu
        #: Where the mesh is in a pool, whose vertex array every mesh of the pool is drawn through; None for a mesh with
        #: its own.
        self.slot = slot
        self.vertex_array = gpu.vertex_array if slot is None else slot.pool.vao
        self.draw = draw
        self.solid = bool(mesh.solid)
        self.vertex_colors = mesh.colors is not None
        self.checked: set[Any] = set()


class ShapeDraw:
    """A shape's draw in the lit pass: its :class:`Look`, and for each level of detail the piece it draws

    ``look`` is None for a shape the pass draws through ``Shape.Render``. ``settled`` is False
    while something the draw needs has not arrived (a texture whose image is loading), which makes
    the next read make the draw again. A texture whose urls could not be read is not waited for:
    the shape is drawn without that map.
    """

    __slots__ = ('__weakref__', '_fit_last', '_fit_units', '_fits', '_own', '_pieces', 'environment', 'look', 'meshes',
                 'needs', 'own_maker', 'packed', 'plan', 'radius', 'settled', 'ubo')

    def __init__(self, look: Optional[Look], needs: frozenset[str], meshes: Optional[Callable[[int], Any]],
                 radius: Optional[float], own_maker: Optional[Callable[[Any, Any, 'ShapeDraw'], Any]] = None) -> None:
        self.environment = shapestate.environment_stamp()
        self.look = look
        self.needs = needs
        #: The mesh at a level of detail.
        self.meshes = meshes
        #: The local radius the level of detail is chosen by, None where the geometry has one level.
        self.radius = radius
        #: ``make(shape, mode, draw)`` answers the :class:`~OpenGLContext.passes.selfdraw.OwnDraw` of a geometry that
        #: draws itself, or None. The shape is given at each call: the draw is held by the cache entry of its shape, so
        #: a reference to the shape from here would keep the entry, and the shape, for as long as the context lives.
        self.own_maker = own_maker
        self._own: Any = _UNMADE
        self.settled = True
        #: The :func:`~OpenGLContext.passes.shapestate.generation` the material's block was last made current at.
        self.packed = -1
        #: The material's block: its slot in the pool, or the buffer of its own where materials are not pooled.
        self.ubo: Any = None
        #: What :func:`plan_run` made of this draw last and what it made it from, to be used again while that is the
        #: same: the fields of its :class:`Planned` after the draw, which would hold the draw in a cycle.
        self.plan: Optional[tuple[tuple[Any, ...], tuple[Any, ...]]] = None
        self._pieces: dict[tuple[int, bool], Optional[Piece]] = {}
        self._fits: dict[Any, Optional[Fit]] = {}
        self._fit_units: Any = None
        self._fit_last: Optional[Fit] = None

    def piece(self, level: int, make: Callable[[int], Any], pooled: bool = False) -> Optional[Piece]:
        """The piece at ``level``; ``make(level)`` answers for a level not yet asked: a piece, None for a mesh the pass
        does not draw, or :data:`DEFER`

        ``pooled`` says whether the pass draws meshes in a pool from records, which ``make`` answers for.
        """
        try:
            return self._pieces[level, pooled]
        except KeyError:
            made = make(level)
            if made is DEFER:
                return None
            self._pieces[level, pooled] = made
            found: Optional[Piece] = made
            return found

    @property
    def own_unmade(self) -> bool:
        """Whether the geometry's own draw is still to be made: its maker has not answered"""
        return self._own is _UNMADE

    def has_piece(self, level: int, pooled: bool = False) -> bool:
        """Whether the answer for ``level`` is kept, which one a maker that deferred is not"""
        return (level, pooled) in self._pieces

    def has_fit(self, units: Any) -> bool:
        """Whether the answer for ``units`` is kept, which one a maker that deferred is not"""
        return units in self._fits

    def own(self, mode: Any, shape: Any) -> Any:
        """The geometry's :class:`~OpenGLContext.passes.selfdraw.OwnDraw` for ``shape``, made the first time it is asked
        for; None where the geometry draws itself some other way

        A maker that raises answers None for this call and is asked again at the next, so the shape is drawn
        through ``Shape.Render``, which meets the same error where the pass reports it.
        """
        if self._own is _UNMADE:
            maker = self.own_maker
            if maker is None:
                self._own = None
            else:
                try:
                    self._own = maker(shape, mode, self)
                except Exception:  # noqa: BLE001 Shape.Render draws the shape and reports what it raises
                    reraise_if_strict()
                    return None
        return self._own

    def fit(self, units: Any, make: Callable[[], Any]) -> Optional[Fit]:
        """The fit for the texture units ``units`` of a program; ``make()`` answers for units not yet asked, as
        :meth:`piece` does
        """
        if units is self._fit_units:
            return self._fit_last
        try:
            found = self._fits[units]
        except KeyError:
            made = make()
            if made is DEFER:
                return None
            found = self._fits[units] = made
        self._fit_units, self._fit_last = units, found
        return found


def draw_of(mode: Any, shape: Any, make: Callable[[Any], ShapeDraw]) -> ShapeDraw:
    """The draw held for ``shape`` in ``mode``'s cache; ``make(shape)`` where it holds none or the one it holds is stale

    The draw is held until a field of a node ``shape`` reaches is set and until the
    environment changes (:func:`~OpenGLContext.passes.shapestate.environment_changed`). One
    that is not settled is made again at each read.
    """
    context_cache = mode.cache
    held = context_cache.getData(shape, DRAW_KEY)
    if held is not None and held.settled and held.environment == shapestate.environment_stamp():
        return held  # type: ignore[no-any-return] # a holder's data is untyped
    made = make(shape)
    holder = context_cache.holder(shape, made, DRAW_KEY)
    shapestate.watch(holder, shape)
    return made


def levels_of(translations: Any, radii: Any, thresholds: Sequence[float]) -> Any:
    """The level of detail of each shape from the eye-space position of its origin and its radius

    ``translations`` is ``(n, 3)``, ``radii`` ``(n,)`` and ``thresholds`` the distances, in radii,
    at which the level steps up (:data:`~OpenGLContext.scenegraph.tessellationlod.DEFAULT_THRESHOLDS`).
    The distance is as :func:`~OpenGLContext.scenegraph.tessellationlod.camera_distance_radii` makes it.
    """
    distance = np.sqrt((translations * translations).sum(axis=1)) / np.maximum(radii, 1e-6)
    return np.searchsorted(np.asarray(thresholds, dtype=np.float64), distance, side='right')


def front_face(negative: bool, mirrored: bool) -> FrontFace:
    """The winding that is front for counter-clockwise triangles under a placement whose determinant is negative or not
    """
    return FrontFace.CW if negative != mirrored else FrontFace.CCW


# -- the frame ---------------------------------------------------------------------------

def frame_allows(owner: Any, shader: Any, id_map: Optional[dict]) -> bool:
    """Whether a pass's run of opaque shapes may be drawn from records

    The run needs a lit program that can, no picking, and nothing for a draw to be told per shape: no scoped lights,
    local fog, clip planes or baked light grid, no views drawn together, no tessellated patches and a frame that has not
    spent its time for making GL objects. The shapes of a frame with planar reflections that are not mirrors are drawn
    from records; :func:`plan_run` leaves the mirrors to ``Shape.Render``. The zones reaching each shape are set by the
    pass before the shape's draw, as a frame with zones draws every shape.
    """
    if (id_map is not None or not hasattr(shader, 'draw_planned') or not shader.program
            or not records_enabled(owner)):
        return False
    uploads = getattr(owner, 'uploads', None)
    return not (
        (uploads is not None and uploads.over)
        or getattr(owner, 'lightScopes', None)
        or getattr(owner, 'localFogs', None) or getattr(owner, 'clipPlanes', None)
        or getattr(owner, '_lightGrid', None) is not None
        or getattr(owner, 'viewCopies', 0) or getattr(owner, 'patchVertices', None)
        or getattr(owner, 'culledFaces', None) is not None or getattr(owner, 'castProjectors', None))


class Planned(NamedTuple):
    """One shape of a run, drawn from its record"""

    draw: ShapeDraw
    look: Look
    fit: Optional[Fit]
    piece: Optional[Piece]
    state: Optional[DrawState]
    #: The lit program's variant it is drawn with, None where the pass has one program.
    variant: Any
    #: Whether its placement turns triangles inside out.
    negative: bool
    #: What the geometry draws itself from, for a shape that is not one mesh.
    own: Any = None
    #: Where the material's block is, for a mesh in a pool: the page of the material pool or the buffer of its own, and
    #: the index of its record.
    page: Any = None
    material_index: int = 0
    #: What a neighbour must share to be drawn with it in one call (:func:`~OpenGLContext.passes.drawruns.run_key`),
    #: once worked out.
    run: Any = drawruns.UNKEYED


class _RunPlan(NamedTuple):
    """What :func:`plan_run` made of a run, and what it was made from, to answer the same run again"""

    #: References to the shapes of the run, in order (a shape removed from the scene is not kept alive by its plan), and
    #: the program's side of the frame they were planned for.
    nodes: list[Any]
    shader: Any
    frame: tuple[Any, ...]
    #: Whether each shape's placement turns triangles inside out, and the level of each of the shapes that have one (by
    #: row).
    negative: list[bool]
    stepping: list[int]
    radii: Any
    levels: list[int]
    #: The parts the planned draws need, which the selection of variants is told of again.
    needs: frozenset[frozenset[str]]
    found: list[Optional[Planned]]


def plan_run(owner: Any, shader: Any, singles: Sequence[Any], selection: Any, records: Any,
             own_only: bool = False, pooled: bool = False) -> list[Optional[Planned]]:
    """For each ``(index, record)`` of ``singles``, what to draw it from, or None for a shape ``Shape.Render`` draws

    ``records`` are the run's :class:`~OpenGLContext.passes.drawrecords.DrawRecords`, whose rows are the
    shapes' in order. The level of detail of the shapes that have one is worked out together. With
    ``own_only`` only the shapes whose geometry draws itself (:mod:`~OpenGLContext.passes.selfdraw`) are planned.
    A shape that reads a planar reflection (a mirror) is left to ``Shape.Render``, which sets the lookup it reads.
    With ``pooled`` a mesh in a pool is planned too, with where its material is (:mod:`~OpenGLContext.passes.drawruns`);
    without it such a mesh is drawn by ``Shape.Render``, which holds its draw for the one beside it.

    A run of the same shapes in the same order, with the same placements facing, at the same levels, under the same
    program and state of the shapes, is answered with the plan the run before it was made, which costs a comparison of
    the shapes and no question of any of them.
    """
    from OpenGLContext.scenegraph import tessellationlod  # noqa: PLC0415 kept with its use

    count = len(singles)
    memos = getattr(owner, '_runPlans', None)
    if memos is None:
        memos = owner._runPlans = {}
    if not count or records is None:
        memos.pop(own_only, None)
        return [None] * count
    negative = (np.linalg.det(records.exact[:, :3, :3]) < 0).tolist()
    reflecting = owner.mirrors.mirrorsRead()
    lod_on = tessellationlod.lod_enabled(owner)
    uploads = getattr(owner, 'uploads', None)
    frame = (shapestate.generation(), shapestate.environment_stamp(), materialpool.pooled_now(owner),
             bool(uploads is not None and uploads.over), selection.order_key() if selection is not None else None,
             shader.texture_units, bool(getattr(owner, 'viewerEyes', None)), lod_on, own_only, pooled)
    nodes = [record[5] for _index, record in singles]
    held = memos.get(own_only)
    if (held is not None and not reflecting and held.shader is shader and held.frame == frame
            and [each() for each in held.nodes] == nodes and held.negative == negative):
        if not held.stepping:
            levels: list[int] = []
        elif lod_on:
            levels = levels_of(records.exact[held.stepping, 3, :3], held.radii,
                               tessellationlod.DEFAULT_THRESHOLDS).tolist()
        else:
            levels = [0] * len(held.stepping)
        if levels == held.levels:
            if selection is not None:
                selection.note(held.needs)
            return list(held.found)
    found, final, stepping, radii, levels, needs = _plan_each(
        owner, shader, singles, selection, records, negative, own_only, pooled, reflecting, lod_on)
    if final and not reflecting:
        memos[own_only] = _RunPlan([weakref.ref(each) for each in nodes], shader, frame, negative, stepping, radii,
                                   levels, needs, found)
    else:
        memos.pop(own_only, None)
    return list(found)


def _plan_each(owner: Any, shader: Any, singles: Sequence[Any], selection: Any, records: Any, negative: list[bool],
               own_only: bool, pooled: bool, reflecting: bool,
               lod_on: bool) -> tuple[list[Optional[Planned]], bool, list[int], Any, list[int],
                                      frozenset[frozenset[str]]]:
    """The plan of each shape of a run; whether it is final (no shape waits for the draw, the program or the frame's
    time to make GL objects); and what is kept of it

    The kept parts are the rows of the shapes that have levels of detail, their radii and levels, and the parts the
    planned draws need.
    """
    from OpenGLContext.scenegraph import tessellationlod  # noqa: PLC0415 kept with its use

    count = len(singles)
    found: list[Optional[Planned]] = [None] * count
    seen_from_many = bool(getattr(owner, 'viewerEyes', None))
    uploads = getattr(owner, 'uploads', None)
    draws: list[Optional[ShapeDraw]] = [None] * count
    stepping: list[int] = []
    radii_of: list[float] = []
    final = True
    reads_mirror = owner.mirrors.readsMirror if reflecting else None
    for at, (_index, record) in enumerate(singles):
        node = record[5]
        if not shapestate.has_state(node):
            continue
        if reads_mirror is not None and reads_mirror(record):
            continue
        found_draw = draw_of(owner, node, shader.make_shape_draw)
        if found_draw.look is None:
            continue
        if found_draw.meshes is None:
            if found_draw.own_maker is None:
                continue
        elif own_only:
            continue
        draws[at] = found_draw
        if found_draw.radius is not None:
            stepping.append(at)
            radii_of.append(found_draw.radius)
        if not node.objectsReady:
            node.objectsReady = True
    levels: dict[int, int] = {}
    if stepping:
        if lod_on:
            positions = records.exact[stepping, 3, :3]
            stepped = levels_of(positions, np.asarray(radii_of, dtype=np.float64), tessellationlod.DEFAULT_THRESHOLDS)
            levels = dict(zip(stepping, stepped.tolist(), strict=True))
        else:
            levels = dict.fromkeys(stepping, 0)
    units = shader.texture_units
    generation = shapestate.generation()
    pooled_materials = materialpool.pooled_now(owner)
    needs: set[frozenset[str]] = set()
    for at, made in enumerate(draws):
        if made is None:
            continue
        draw = made
        look = draw.look
        assert look is not None
        if draw.meshes is None:
            own = draw.own(owner, singles[at][1][5])
            if own is not None:
                variant = selection.variant_for_needs(draw.needs) if selection is not None else None
                needs.add(draw.needs)
                found[at] = Planned(draw, look, None, None, None, variant, negative[at], own)
            elif draw.own_unmade:
                final = False
            continue
        if draw.radius is not None and lod_on and seen_from_many:
            continue
        level = levels.get(at, 0)
        # Read for each shape: making the one before may have spent the frame's time for GL objects.
        waiting = uploads is not None and uploads.over
        variant = selection.variant_for_needs(draw.needs) if selection is not None else None
        fitted_for = variant if variant is not None else units
        # What a plan was made from: the shapes' states and materials (the generation), the level, the program and the
        # placement.
        made_from = (generation, level, pooled_materials, waiting, fitted_for, negative[at])
        memo = draw.plan
        if memo is not None and memo[0] == made_from:
            found[at] = Planned(draw, *memo[1])
            needs.add(draw.needs)
            continue
        piece = draw.piece(level, functools.partial(shader.make_piece, draw, mode=owner, waiting=waiting,
                                                    pooled=pooled), pooled)
        if piece is None:
            final = final and draw.has_piece(level, pooled)
            continue
        fit = draw.fit(fitted_for, functools.partial(shader.make_fit, draw, owner, waiting, variant))
        if fit is None:
            final = final and draw.has_fit(fitted_for)
            continue
        page, index = None, 0
        if piece.slot is not None:
            block = shader.draw_material(draw, look, owner)
            page, index = (block.page, block.index) if isinstance(block, materialpool.Slot) else (block, 0)
        planned = Planned(draw, look, fit, piece, state_of(look, fit, piece.vertex_colors), variant, negative[at], None,
                          page, index)
        planned = found[at] = planned._replace(run=drawruns.make_run_key(planned))
        needs.add(draw.needs)
        draw.plan = (made_from, planned[1:])
    final = final and all(draw is None or draw.settled for draw in draws)
    return (
        found,
        final,
        stepping,
        np.asarray(radii_of, dtype=np.float64),
        [levels[at] for at in stepping],
        frozenset(needs),
    )


class ShapeDrawMixin:
    """The lit program's side of :class:`ShapeDraw`: making one, and drawing a shape from it

    Mixed into :class:`~OpenGLContext.passes.pbrpass.PBRShaderProgram`, which has the uniform
    setters, the material blocks and the texture units this works through.
    """

    #: The state the program's uniforms were last left in by a draw from a record, and the transmission mode it was
    #: applied under.
    drawState: Optional[DrawState] = None
    _drawn_tmode: Optional[str] = None
    #: The vertex array bound by a draw from a record, which :meth:`end_planned` unbinds.
    _replay_vao: Any = None
    #: Texture name by unit of what :meth:`bind_look` last bound, trusted while ``_boundTextures`` is :data:`_REPLAY`.
    _unit_binds: Optional[dict[int, int]] = None
    #: The phase of the own draws now being made, and the call that ends it.
    _own_phase: Optional[type] = None
    _own_leave: Optional[Callable[[], None]] = None
    #: Whether an own draw has bound a program other than the lit one, or left state for :meth:`_end_own` to put back.
    _own_bound = False
    #: Whether the lit program is set to read its matrices from the frame's draw records, which a draw of any other kind
    #: turns off first.
    _records_on = False

    if TYPE_CHECKING:
        # What the program this is mixed into provides, declared for a checker.
        program: Optional[int]
        vertex_color_program: Optional[int]
        texture_units: tuple[tuple[str, int], ...]
        ext_channels: Mapping[str, int]
        transmission_mode: str
        drawQueue: Any
        pipeline: Any
        setters: Any
        _mat3: Any
        _mat4: Any
        _draw_records: Any
        _location_cache: dict[Any, dict[str, Any]]
        _uniform_value_cache: dict[Any, dict[str, Any]]
        _boundTextures: Any
        _own_applied: Optional[dict[int, Any]]
        _active_program: Optional[int]
        _sampled: int
        _slots: Any
        _appearance_material: Any
        _appearance_seen: Any
        _appearance_tmode: Optional[str]
        repeatState: Any

        def _get_location(self, name: str, program: Optional[int] = None) -> int: ...
        def _bind_program(self, program: Optional[int]) -> None: ...
        def _set_uniform(self, name: str, value: Any, program: Optional[int], upload: Any) -> None: ...
        def set_projection(self, projection: Any, program: int) -> None: ...
        def set_previous_matrices(self, program: int, modelview: Any, row: Optional[int]) -> None: ...
        def _set_uniform1i(self, name: str, value: int, program: Optional[int] = None) -> None: ...
        def _material_ubo(self, material: Any) -> Any: ...
        def material_slot(self, material: Any) -> Any: ...
        def use_material_slot(self, slot: Any) -> None: ...
        def use_material_buffer(self, buffer: Any) -> None: ...
        def set_texture_mapping(self, mapping: Any) -> None: ...
        def set_impostor(self, views: int, hemi: bool = True) -> None: ...
        def set_fill_style(self, style: Any) -> None: ...
        def release_coverage(self) -> None: ...
        def set_alpha(self, alpha: float, alpha_mode: int, cutoff: float = 0.5) -> None: ...
        def set_transmission(self, transmission_factor: float, material: Any = None) -> None: ...
        def set_lightmap_strength(self, strength: float = 1.0) -> None: ...
        def set_texture_layers(self, table: Any, mode: Any = None, geometry: Any = None, program: Any = None,
                               units: Any = None) -> tuple[int, ...]: ...
        def set_vertex_color(self, enabled: bool) -> None: ...
        def set_fog_depths(self, owner: Any, depths: Any) -> None: ...
        def set_skinning(self, base: Optional[int], program: Any = None, instanced: bool = False) -> None: ...
        def set_record_draws(self, base: Optional[int], program: Optional[int] = None) -> None: ...
        def set_texgen(self, generator: Any, modelview: Any = None) -> None: ...
        def set_wave(self, style: Any, when: float = 0.0, program: Any = None, spacing: float = 0.0) -> None: ...

    # -- making ------------------------------------------------------------------------
    def forget_draw_state(self) -> None:
        """Have the next draw from a record set every uniform it leaves set"""
        self.drawState = None
        self._own_applied = None

    def make_shape_draw(self, shape: Any) -> ShapeDraw:
        """The :class:`ShapeDraw` of ``shape``: its look, or none for a shape ``Shape.Render`` draws"""
        from OpenGLContext.passes import pbrpass  # noqa: PLC0415 pbrpass imports this module
        from OpenGLContext.passes.shaderfeatures import shape_needs  # noqa: PLC0415 kept with its use
        from OpenGLContext.scenegraph import rendermodes  # noqa: PLC0415 as above
        from OpenGLContext.scenegraph.physicalmaterial import ChannelMaterial, appearance_alpha, source_of, two_sided  # noqa: PLC0415 as above
        from OpenGLContext.scenegraph.lightmap import lightmap_strength  # noqa: PLC0415 as above
        from OpenGLContext.scenegraph.shape import Shape  # noqa: PLC0415 the scenegraph imports the passes
        from OpenGLContext.scenegraph.texturelayers import is_layered, texture_layers  # noqa: PLC0415 as above
        from OpenGLContext.scenegraph.texturemapping import texture_mapping  # noqa: PLC0415 as above

        needs = shape_needs(shape)
        none = ShapeDraw(None, needs, None, None)
        kind = type(shape)
        if any(getattr(kind, name, None) is not getattr(Shape, name) for name in _SHAPE_METHODS) or shape.shadowOnly:
            return none
        geometry = shape.geometry
        appearance = shape.drawnAppearance
        if (getattr(geometry, 'drawsOwnProgram', False) or getattr(appearance, 'bringsProgram', False)
                or rendermodes.has_modes(appearance)
                or (two_sided(appearance) and not getattr(geometry, 'solid', True))):
            return none
        choice = getattr(geometry, 'meshDraw', None)
        drawn = choice(shape) if choice is not None else None
        if drawn is not None:
            meshes, radius = drawn
        elif (getattr(geometry, 'colors', None) is not None or getattr(geometry, 'texGen', None) is not None
              or getattr(geometry, 'waveStyle', None) or getattr(geometry, 'drawsOwnProgram', False)):
            return none
        else:
            # A geometry that draws itself, as text does, is set up from the look and drawn through ``Shape.Render``,
            # or from the record its own ``ownDraw`` makes.
            meshes, radius = None, None
        material = pbrpass.drawn_material(appearance, geometry, False)
        layers = texture_layers(appearance, geometry)
        if layers is not None:
            return none
        textures = getattr(material, 'textures', None) or {}
        if any(is_layered(holder) or not _is_image_texture(holder) for holder in textures.values()):
            return none
        mapping = texture_mapping(appearance, geometry)
        impostor = (int(getattr(material, 'octahedralViews', 0) or 0), bool(getattr(material, 'octahedralHemi', True)))
        alpha_mode, cutoff = appearance_alpha(appearance)
        code = pbrpass._ALPHA_MODES[alpha_mode]
        alpha = 1.0 - float(getattr(material, 'transparency', 0.0) or 0.0)
        channel = isinstance(source_of(material), ChannelMaterial)
        transmission = float(getattr(material, 'transmission', 0.0) or 0.0) if channel else 0.0
        lightmap = lightmap_strength(material) if channel else 0.0
        fill = shape.fillStyle()
        key = (mapping.key, impostor, alpha, code, cutoff, channel, transmission, lightmap, fill)
        look = Look(material, appearance, mapping, impostor, alpha, code, cutoff, channel, transmission, lightmap, fill,
                    dict(textures), key)
        maker = getattr(geometry, 'ownDraw', None) if meshes is None else None
        return ShapeDraw(look, needs, meshes, radius, maker)

    def make_fit(self, draw: ShapeDraw, mode: Any, waiting: bool, variant: Any = None) -> Any:
        """The :class:`Fit` of ``draw``'s look in the lit program ``variant``, or the one selected where that is None:
        its maps found and put on the program's units

        None where this program draws it by the slow path (a specular map read through a borrowed slot);
        :data:`DEFER` while the frame's time for making GL objects is spent.
        """
        from OpenGLContext.passes import pbrpass  # noqa: PLC0415 pbrpass imports this module
        from OpenGLContext.scenegraph.physicalmaterial import AppearanceMaterial  # noqa: PLC0415 as above

        look = draw.look
        assert look is not None
        if waiting and look.maps:
            return DEFER
        textures = look.maps
        found: list[tuple[str, int, Any]] = []
        units = variant.texture_units if variant is not None else self.texture_units
        channels = variant.ext_channels if variant is not None else self.ext_channels
        for channel, unit in units:
            holder = textures.get(channel)
            tex = holder.cached(mode) if holder is not None else None
            if tex is not None and getattr(tex, 'texture', None):
                found.append((channel, unit, tex))
            elif holder is not None and not _failed(holder):
                draw.settled = False
        hosts = {channel for channel, _unit, _texture in found}
        for guest, host in pbrpass.PBR_SHARED_CHANNELS.items():
            holder = textures.get(guest)
            shared = channels.get(host)
            if holder is None or shared is None or host in hosts:
                continue
            tex = holder.cached(mode)
            if tex is not None and getattr(tex, 'texture', None):
                found.append((guest, shared, tex))
                hosts.add(host)
            elif not _failed(holder):
                draw.settled = False
        sampled = 0
        for channel, _unit, _texture in found:
            sampled |= pbrpass.PBR_TEXTURE_BITS[channel]
        if sampled & pbrpass.PBR_TEXTURE_BITS['lightmap'] and getattr(textures.get('lightmap'), 'directional', False):
            sampled |= pbrpass.LIGHTMAP_DIRECTIONAL_BIT
        material = look.material
        phong = (isinstance(material, AppearanceMaterial) and material.x3dLit
                 and hasattr(material.material, 'diffuseColor'))
        specular = bool(phong and 'specularColor' in textures)
        slots = pbrpass.draw_slots([channel for channel, _unit, _texture in found], channels, phong, specular)
        if slots.specular is not None:
            return None
        borrowing = pbrpass.SLOT_BRDF in slots.layers
        return Fit(tuple((unit, tex) for _channel, unit, tex in found), sampled, slots, borrowing)

    def make_piece(self, draw: ShapeDraw, level: int, mode: Any = None, waiting: bool = False,
                   pooled: bool = False) -> Any:
        """The :class:`Piece` of ``draw``'s mesh at ``level``; None for a mesh drawn by ``Shape.Render``, :data:`DEFER`
        while the frame's time for making GL objects is spent

        A mesh in a pool is drawn by ``Shape.Render`` unless ``pooled`` says the pass draws such meshes from records.
        """
        mesh = draw.meshes(level) if draw.meshes is not None else None
        if (mesh is None or mesh.positions is None or not len(mesh.positions) or mesh.is_deformable
                or mesh.skin_joints is not None or mesh.fog_depths is not None):
            return None
        if waiting and mode.cache.getData(mesh, key=mesh._GPU_CACHE_KEY) is None:  # noqa: SLF001 the mesh's own key
            return DEFER
        gpu = mesh._gpu(mode)
        topology = _TOPOLOGIES.get(int(gpu.draw_mode))
        slot = gpu.slot
        if (
            topology is None
            or (slot is None and gpu.vertex_array is None)
            or (slot is not None and (not pooled or slot.pool.vao is None))
        ):
            return None
        backend = render_backend.current_gl()
        if slot is not None:
            draw_call = functools.partial(backend.draw_elements, topology, slot.index_count, IndexFormat.UINT32,
                                          slot.first_index, 1, slot.base_vertex)
            return Piece(mesh, gpu, draw_call, slot)
        if gpu.indexed:
            draw_call = functools.partial(backend.draw_elements, topology, gpu.count, IndexFormat.UINT32)
        else:
            draw_call = functools.partial(backend.draw_arrays, topology, gpu.count)
        return Piece(mesh, gpu, draw_call)

    # -- drawing -----------------------------------------------------------------------
    def apply_draw_state(self, state: DrawState, tmode: str) -> None:
        """Set the uniforms ``state`` stands for, as a draw through ``Shape.Render`` leaves them"""
        from OpenGLContext.passes import pbrpass  # noqa: PLC0415 pbrpass imports this module
        self.set_texture_mapping(state.mapping)
        self.set_impostor(*state.impostor)
        alpha, code, transmission = state.alpha, state.alpha_code, state.transmission
        if state.channel:
            if transmission > 0.0 and tmode == 'blend':
                alpha, code, transmission = max(1.0 - transmission, pbrpass.GLASS_MIN_OPACITY), 2, 0.0
            elif tmode != 'full':
                transmission = 0.0
        self.set_fill_style(state.fill)
        self.set_alpha(alpha, code, state.cutoff)
        self.set_transmission(transmission)
        if state.channel:
            self.set_lightmap_strength(state.lightmap)
        program = self.program
        self._set_uniform1i('materialTextures', state.sampled, program)
        self._set_uniform1i('brdfLUT', pbrpass.BORROWED_BRDF_UNIT if state.borrowing else pbrpass.IBL_UNITS['brdf'],
                            program)
        self._set_uniform1i('phongSpecularSlot', -1, program)
        self.set_texture_layers(None)
        self.set_vertex_color(state.vertex_colors)
        self.set_fog_depths(None, None)
        self.set_skinning(None)
        self.set_texgen(None)
        self.set_wave(None)

    def draw_material(self, draw: ShapeDraw, look: Look, mode: Any = None) -> Any:
        """The block of ``look``'s material: its slot in the material pool, or the buffer of its own where materials are
        not pooled
        """
        generation = shapestate.generation()
        pooled = materialpool.pooled_now(mode)
        if draw.packed != generation or draw.ubo is None or pooled is not isinstance(draw.ubo, materialpool.Slot):
            draw.ubo = self.material_slot(look.material) if pooled else self._material_ubo(look.material)
            draw.packed = generation
        return draw.ubo

    def bind_look(self, draw: ShapeDraw, look: Look, fit: Fit, mode: Any = None) -> None:
        """Bind the material block and the maps of ``look``, and note what the program holds"""
        block = self.draw_material(draw, look, mode)
        if isinstance(block, materialpool.Slot):
            self.use_material_slot(block)
        else:
            self.use_material_buffer(block)
        if fit.binds:
            trusted = self._boundTextures is _REPLAY
            held: dict[int, int] = (self._unit_binds or {}) if trusted else {}
            backend = render_backend.current_gl()
            changed = False
            for unit, texture in fit.binds:
                name = texture.texture
                if held.get(unit) != name:
                    backend.bind_texture(TextureKind.TEXTURE_2D, name, unit)
                    held[unit] = name
                    changed = True
            if changed:
                backend.select_texture_unit(0)
            self._unit_binds = held
            self._boundTextures = _REPLAY
        elif self._boundTextures is _REPLAY:
            pass
        else:
            self._unit_binds = {}
            self._boundTextures = _REPLAY
        self._sampled = fit.sampled
        self._slots = fit.slots
        self._appearance_material = look.material
        self._appearance_seen = look.appearance
        self._appearance_tmode = self.transmission_mode

    def set_up_draw(self, draw: ShapeDraw, look: Look, fit: Fit, state: DrawState, mode: Any = None) -> None:
        """Leave the program holding what a draw of ``look`` fitted as ``fit`` needs of it: the uniforms of ``state``,
        the material block and the maps
        """
        self.repeatState = None  # a draw through Shape.Render may not rely on what the one before it left
        tmode = self.transmission_mode
        if state is not self.drawState or tmode != self._drawn_tmode:
            self.apply_draw_state(state, tmode)
            self.drawState = state
            self._drawn_tmode = tmode
        if (look.material is not self._appearance_material
                or look.appearance is not self._appearance_seen
                or tmode != self._appearance_tmode):
            self.bind_look(draw, look, fit, mode)

    def configure_look(self, shape: Any, mode: Any) -> bool:
        """Set the program up for a draw of ``shape``'s geometry that draws itself, from the shape's record; False where
        ``Shape.Render`` sets it up

        What :meth:`~OpenGLContext.passes.pbrpass.PBRShaderProgram.configure_appearance` and the
        switches around it do for a shape that is not one mesh, such as a line of text.
        """
        if not records_enabled(mode):
            return False
        draw = draw_of(mode, shape, self.make_shape_draw)
        look = draw.look
        if look is None or draw.meshes is not None:
            return False
        fit = draw.fit(self.texture_units, functools.partial(self.make_fit, draw, mode, False, None))
        if fit is None:
            return False
        self.set_up_draw(draw, look, fit, state_of(look, fit, False), mode)
        return True

    def draw_planned(self, planned: Planned, row: int, mirrored: bool, mode: Any) -> None:
        """Draw the shape ``planned`` stands for, its matrices the ``row`` of the run's records

        What differs from the draw before is set first. A vertex array is left bound for the
        draw after it, and :meth:`end_planned` unbinds it.
        """
        own = planned.own
        if own is not None:
            self.draw_own(own, row, mode, front_face(planned.negative, mirrored))
            return
        if self._own_bound:
            self._end_own()
        self._leave_records()
        queue = self.drawQueue
        if queue is not None and queue.slots:
            queue.flush()
        assert planned.fit is not None and planned.piece is not None and planned.state is not None
        self.set_up_draw(planned.draw, planned.look, planned.fit, planned.state, mode)
        piece = planned.piece
        program = self.program
        if program not in piece.checked:
            piece.checked.add(program)
            piece.mesh.checkInputs(piece.gpu, self, mode)
        self.bind_own_vertex_array(piece.vertex_array)
        self._write_matrices(program, row)
        self.pipeline.set_cull(CullMode.BACK if piece.solid else CullMode.NONE,
                               front_face(planned.negative, mirrored))
        piece.draw()

    def draw_run(self, rows: Sequence[Planned], first_row: int, mirrored: bool, mode: Any) -> None:
        """Draw ``rows``, meshes in one pool that the program is set up for alike
        (:func:`~OpenGLContext.passes.drawruns.form_runs`), with one multi-draw call

        The vertex shader reads each draw's matrices and material from the frame's draw records, by the
        draw's place in the call; row ``first_row`` of the records is the first of ``rows``.
        """
        if self._own_bound:
            self._end_own()
        queue = self.drawQueue
        if queue is not None and queue.slots:
            queue.flush()
        head = rows[0]
        assert head.fit is not None and head.piece is not None and head.state is not None
        self.set_up_draw(head.draw, head.look, head.fit, head.state, mode)
        program = self.program
        for planned in rows:
            piece = planned.piece
            assert piece is not None
            if program not in piece.checked:
                piece.checked.add(program)
                piece.mesh.checkInputs(piece.gpu, self, mode)
        self.bind_own_vertex_array(head.piece.vertex_array)
        self.pipeline.set_cull(CullMode.BACK if head.piece.solid else CullMode.NONE,
                               front_face(head.negative, mirrored))
        self.set_record_draws(first_row, program)
        self._records_on = True
        counts, firsts, bases = drawruns.run_arguments(rows)
        render_backend.current_gl().multi_draw_elements(PrimitiveTopology.TRIANGLE_LIST, counts, firsts,
                                                        IndexFormat.UINT32, bases)

    def _leave_records(self) -> None:
        """Have the lit program read its matrices from its uniforms again, for the draws that are not of a run"""
        if self._records_on:
            self._records_on = False
            self.set_record_draws(None, self.program)

    def bind_coverage_page(self, texture: int) -> None:
        """Bind the atlas page ``texture`` as the base colour map of the draws that follow, unless a draw from a record
        left it bound there

        Text draws through the page's coverage in place of the material's own map; :meth:`release_coverage`
        has the next shape set its material and maps up again.
        """
        from OpenGLContext.passes import pbrpass  # noqa: PLC0415 pbrpass imports this module
        unit = pbrpass.PBR_UNITS['baseColor']
        held = self._unit_binds if self._boundTextures is _REPLAY and self._unit_binds is not None else None
        if held is not None and held.get(unit) == texture:
            return
        backend = render_backend.current_gl()
        backend.bind_texture(TextureKind.TEXTURE_2D, texture, unit)
        backend.select_texture_unit(0)
        if held is None:
            held = self._unit_binds = {}
            self._boundTextures = _REPLAY
        held[unit] = texture

    def bind_own_vertex_array(self, vertex_array: Any) -> None:
        """Bind ``vertex_array`` unless a draw from a record left it bound; :meth:`end_planned` unbinds it"""
        if vertex_array is not self._replay_vao:
            vertex_array.bind()
            self._replay_vao = vertex_array

    def _write_matrices(self, program: Any, row: int) -> None:
        """Write the model-view and normal matrices of ``row`` of the run's records to ``program``, as far as it takes
        them
        """
        records = self._draw_records
        held = self._location_cache.get(program)
        locations = held.get(_MATRICES) if held else None
        if locations is None:
            locations = self._locate_matrices(program)
            self._location_cache[program][_MATRICES] = locations
        modelview, normal = locations
        setters = self.setters
        if modelview != -1:
            (self._mat4 or setters.mat4)(modelview, records.modelview[row])
        if normal != -1:
            (self._mat3 or setters.mat3)(normal, records.normal[row])
        self.set_previous_matrices(program, records.modelview[row], row)

    def draw_own(self, own: Any, row: int, mode: Any, front: FrontFace) -> None:
        """Draw a shape from the record its geometry made of how it draws itself
        (:class:`~OpenGLContext.passes.selfdraw.OwnDraw`)

        The program the draw uses is bound where it is not bound, the uniforms of the record's state
        are set where the program was left in another, and the matrices are the ``row`` of the run's
        records. The lit program is bound again, and the phase of the draws left, when a draw of
        another kind follows or the run ends (:meth:`end_planned`).
        """
        self._leave_records()
        queue = self.drawQueue
        if queue is not None and queue.slots:
            queue.flush()
        phase = own.phase
        if phase is not self._own_phase:
            self._leave_phase()
            if phase is not None:
                self._own_leave = phase.enter(self, mode)
            self._own_phase = phase
        program = getattr(self, own.attribute)
        self._own_bound = True
        if self._active_program != program:
            self._bind_program(program)
        self.repeatState = None
        self._write_matrices(program, row)
        self.set_projection(mode.projection, program)
        state = own.state_for(mode)
        applied = self._own_applied
        if applied is None:
            applied = self._own_applied = {}
        if applied.get(program) is not state:
            setters = self.setters
            for name, value, kind in state.uniforms:
                self._set_uniform(name, value, program, getattr(setters, kind))
            applied[program] = state
        own.draw(self, program, mode, front, row)

    def _leave_phase(self) -> None:
        """End the phase of the own draws being made, if there is one"""
        leave = self._own_leave
        if leave is not None:
            self._own_leave = None
            leave()
        self._own_phase = None

    def _end_own(self) -> None:
        """Leave the phase of the own draws and bind the lit program again"""
        self._leave_phase()
        self._own_bound = False
        if self.program and self._active_program != self.program:
            self._bind_program(self.program)

    def _locate_matrices(self, program: Any) -> tuple[int, int]:
        """The locations of the model-view and normal matrices in ``program``; -1 for a matrix it does not take"""
        modelview = self._get_location('modelViewMatrix', program)
        lit = program == self.program or program == self.vertex_color_program
        normal = self._get_location('normalMatrix', program) if lit else -1
        return modelview, normal

    def end_planned(self) -> None:
        """Leave no vertex array bound, and forget the model-view matrices the draws from records set

        The draws set them without the uniform cache, which a draw that goes through ``set_matrices``
        compares with.
        """
        if self._own_bound:
            self._end_own()
        self._leave_records()
        if self._replay_vao is not None:
            self._replay_vao.unbind()
            self._replay_vao = None
        for held in self._uniform_value_cache.values():
            held.pop('modelViewMatrix', None)


def _failed(texture: Any) -> bool:
    """Whether none of the urls of ``texture`` could be read, so no image is coming for the map it fills"""
    return bool(loadsensor.load_state(texture) == loadsensor.FAILED)


def _is_image_texture(holder: Any) -> bool:
    """Whether ``holder`` is a texture node made from an image, whose GL texture is made once and read by name"""
    from OpenGLContext.scenegraph import imagetexture  # noqa: PLC0415 kept with its use
    return isinstance(holder, imagetexture._Texture) and type(holder).cached is imagetexture._Texture.cached  # noqa: SLF001 the image textures' base
