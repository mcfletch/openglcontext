"""Shader-based rendering pass implementing VRML97 lighting model

This module provides a shader-based alternative to the legacy fixed-function
rendering pipeline. It implements the VRML97 lighting model using GLSL shaders.

The shader pass is designed to:
1. Work alongside the existing flatcompat rendering path
2. Provide the same visual output as the fixed-function pipeline
3. Be selectable as an alternative render path
"""
from __future__ import annotations

import math
import os
import re
import logging
from collections.abc import Callable, Iterable, Sequence
from typing import Any, Optional, TYPE_CHECKING

from OpenGLContext.render import immediate, programs
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import ShaderStage, TextureKind
from OpenGLContext import contextresources
from OpenGLContext.arrays import array
import numpy as np
import numpy.typing as npt

if TYPE_CHECKING:
    from OpenGLContext.texture import Texture

log = logging.getLogger(__name__)

# Type aliases
Color3 = tuple[float, float, float]
Color4 = tuple[float, float, float, float]
Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]
Vec4 = tuple[float, float, float, float]
Matrix4 = npt.NDArray[np.float32]
Matrix3 = npt.NDArray[np.float32]

# Shader-text assembly (#include resolution, define injection, shadow budget)
# lives in shadersource; SHADER_DIR / preprocess_shader are re-exported here
# because tests and sibling passes import them from shaderpass.
from OpenGLContext.passes import frameblocks, glstate
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import blocks, uniforms
from OpenGLContext.passes.shadersource import (
    SHADER_DIR,
    SHADOW_INCLUDE_MARKER,
    SHADOW_INCLUDE_PATH,
    HARD_MAX_SHADOW_LIGHTS,
    preprocess_shader,
    required_inputs,
    shadow_defines,
    resolve_shadow_config,
    load_fragment_source,
    inject_defines,
    geometry_input_defines,
    geometry_stage_source,
    vertex_routing_source,
)
from OpenGLContext.passes.drawrecords import DrawRecords
from OpenGLContext.passes.shaderpass_shadow import _ShadowUniformMixin
from OpenGLContext.passes.texturelayerpass import LayerUnits, TextureLayersMixin
from OpenGLContext.scenegraph.texturemapping import texture_transform_matrix


#: The programs with a geometry stage, by GL name, for each context that linked one.
_GEOMETRY_STAGE: dict[Optional[contextresources.ContextKey], set[int]] = {}


def record_geometry_stage(program: int) -> None:
    """Record that ``program`` of the current context has a geometry stage."""
    _GEOMETRY_STAGE.setdefault(contextresources.context_key(), set()).add(int(program))


def has_geometry_stage(program: int) -> bool:
    """Whether ``program`` of the current context was recorded as having a geometry stage."""
    return int(program) in _GEOMETRY_STAGE.get(contextresources.context_key(), ())


def forget_geometry_stage(program: int) -> None:
    """Drop the record of ``program`` of the current context, as it is deleted."""
    _GEOMETRY_STAGE.get(contextresources.context_key(), set()).discard(int(program))


@contextresources.on_context_lost
def _forget_geometry_stages() -> None:
    """Drop the dying context's names, which the next context issues again."""
    _GEOMETRY_STAGE.pop(contextresources.context_key(), None)


def release_geometry_stage_hold(names: Iterable[Optional[int]]) -> None:
    """Bind each of `names` that has a geometry stage, then none

    Mesa keeps the program bound after one with a geometry stage alive,
    deleted or not, until a program with a geometry stage is bound again; a
    pass deleting its programs binds those first, so every one it deletes
    goes.
    """
    staged = [int(name) for name in names if name and has_geometry_stage(name)]
    for name in staged:
        programs.use_program(name)
    if staged:
        programs.use_program(0)


def link_program(vert_source: str, frag_source: str, validate: bool = True,
                 views: int = 0, strategy: str = 'geometry',
                 position: str = 'vPosition',
                 geometry_source: Optional[str] = None) -> int:
    """The name of a program compiled and linked from preprocessed sources.

    ``views`` of two or more compiles it for a shared draw of that many views,
    the fragment stage told ``MULTIVIEW_VIEWS`` and the ``ViewBlock`` pointed
    at its binding. ``position`` is the vertex stage's eye-space position,
    which a geometry stage projects to each view. ``strategy`` says how a
    draw reaches them: ``'geometry'``
    adds a geometry stage generated from the vertex shader, which sends each
    triangle to the views in ``viewMask`` (see
    :func:`OpenGLContext.passes.shadersource.geometry_stage_source`);
    ``'vertex'`` compiles the vertex stage to route each instanced copy to a
    view in ``viewList`` (see
    :func:`OpenGLContext.passes.shadersource.vertex_routing_source`).
    ``geometry_source`` is a program's own geometry stage, for a program not
    compiled for several views.
    """
    stages: list[tuple[ShaderStage, str]] = []
    if geometry_source is not None and not views:
        stages.append((ShaderStage.GEOMETRY, geometry_source))
    if views:
        from OpenGLContext.multiview.strategy import MultiviewCapabilities
        capabilities = MultiviewCapabilities.detect()
        if strategy == 'vertex':
            vert_source = vertex_routing_source(
                vert_source, views, capabilities.vertex_extension or '')
        else:
            geometry = geometry_stage_source(vert_source, views, capabilities.gl_version,
                                             position=position)
            vert_source = inject_defines(
                vert_source, geometry_input_defines(vert_source))
            stages.append((ShaderStage.GEOMETRY, geometry))
        frag_source = inject_defines(frag_source, ['#define MULTIVIEW_VIEWS %d' % views])
    stages.insert(0, (ShaderStage.VERTEX, vert_source))
    stages.append((ShaderStage.FRAGMENT, frag_source))
    program = programs.create_program(
        programs.stage_description(*stages),
        blocks=blocks.view_block_registry(views) if views else None, validate=validate).id
    if views or geometry_source is not None:
        record_geometry_stage(program)
    return program


def normal_matrix(modelview: Matrix4) -> Matrix4:
    """Inverse-transpose of a modelview's upper-left 3x3 (the normal matrix).

    Computed as the cofactor matrix / determinant directly, avoiding a
    ``np.linalg.inv`` (LAPACK) call per shape per frame -- ~3x faster, which
    matters for high-node-count scenes (CAD assemblies, skinned characters).
    Falls back to the plain 3x3 for a singular (degenerate) transform.
    """
    a = modelview.tolist()
    (a00, a01, a02) = a[0][0], a[0][1], a[0][2]
    (a10, a11, a12) = a[1][0], a[1][1], a[1][2]
    (a20, a21, a22) = a[2][0], a[2][1], a[2][2]
    c00 = a11 * a22 - a12 * a21
    c01 = a12 * a20 - a10 * a22
    c02 = a10 * a21 - a11 * a20
    det = a00 * c00 + a01 * c01 + a02 * c02
    if -1e-12 < det < 1e-12:
        return np.ascontiguousarray(modelview[:3, :3], dtype='f')
    inv = 1.0 / det
    # Row-major cofactor matrix already equals adjugate-transpose, so cofactor/det
    # is exactly inv(M).T -- the normal matrix.
    return np.array((
        (c00 * inv, c01 * inv, c02 * inv),
        ((a02 * a21 - a01 * a22) * inv, (a00 * a22 - a02 * a20) * inv, (a01 * a20 - a00 * a21) * inv),
        ((a01 * a12 - a02 * a11) * inv, (a02 * a10 - a00 * a12) * inv, (a00 * a11 - a01 * a10) * inv),
    ), dtype='f')


def _as_floats(value: Iterable[float]) -> tuple[float, ...]:
    return tuple(float(v) for v in value)


#: How a uniform's value reaches the GL: a location and an already-normalized value.
Upload = Callable[[int, Any], None]



class Setters:
    """The loose-uniform setters of one backend, by GLSL type; the program of a frame holds its backend's."""

    __slots__ = ('int', 'uint', 'float', 'vec2', 'vec3', 'vec4', 'mat3', 'mat4')

    int: Callable[..., None]
    uint: Callable[..., None]
    float: Callable[..., None]
    vec2: Callable[..., None]
    vec3: Callable[..., None]
    vec4: Callable[..., None]
    mat3: Callable[..., None]
    mat4: Callable[..., None]

    def __init__(self, backend: Any = None) -> None:
        make = uniforms.foreign_setter if backend is None else backend.foreign_setter
        self.int, self.uint, self.float = make('int'), make('uint'), make('float')
        self.vec2, self.vec3, self.vec4 = make('vec2'), make('vec3'), make('vec4')
        self.mat3, self.mat4 = make('mat3'), make('mat4')


#: Setters that find the backend at each call, for a program that is used before a frame begins.
_LAZY_SETTERS = Setters()

_BACKEND_SETTERS: dict[Any, Setters] = {}


def setters_of(backend: Any) -> Setters:
    """The setters of ``backend``, made once."""
    found = _BACKEND_SETTERS.get(backend)
    if found is None:
        found = _BACKEND_SETTERS[backend] = Setters(backend)
    return found


def _mat4_bytes(location: int, raw: bytes) -> None:
    """Set one 4x4 matrix given as the bytes of its float32 elements."""
    _LAZY_SETTERS.mat4(location, np.frombuffer(raw, np.float32))


def _ignore(*args: Any, **named: Any) -> None:
    """Accept a call the pass would answer and the shader author already has."""


class ShaderAppearanceProgram(object):
    """Stands in for the pass's programs while an appearance's own one draws.

    A geometry node asks the pass which program to bind its vertex arrays
    against, and then for somewhere to put a material, a light set, a texture
    and the matrices. When the appearance is a ``Shader`` node carrying a GLSL
    program of its own, only the first of those has an answer: the uniforms are
    the shader author's, and ``GLSLObject.render`` has already supplied the ones
    the engine offers by name (``mat_modelproj`` and its relatives). So the
    program is reported and the rest are accepted and dropped.

    The geometry's arrays land where the shader reads them because
    ``GLSLObject.compile`` binds the engine's attribute names to the locations
    :mod:`OpenGLContext.scenegraph.vertexsemantics` declares before it links.
    """

    #: What a geometry node configures on the pass's shader and this one has
    #: nothing to say about. Anything outside the set is an AttributeError
    #: rather than a silent no-op, so a geometry that needs a real answer says
    #: so instead of drawing wrongly.
    _ACCEPTED = frozenset((
        'set_matrices', 'set_solid_color', 'set_text_mode', 'set_vertex_color',
        'set_wave', 'set_texture_enabled', 'set_texture_transform',
        'set_default_texture_transform', 'set_default_material',
        'bind_texture', 'unbind_texture',
    ))

    def __init__(self, program: int) -> None:
        self.program = program
        self.unlit_program = program
        self.vertex_color_program = program
        self.point_program = program
        self.line_program = program
        self.wide_line_program = program
        self.depth_program = program

    def use(self, lit: bool = True, vertex_colors: bool = False) -> bool:
        programs.use_program(self.program)
        return True

    def use_vertex_color(self) -> bool:
        return self.use()

    def use_point(self) -> bool:
        return self.use()

    def use_line(self) -> bool:
        return self.use()

    def use_depth(self) -> bool:
        return self.use()

    def unuse(self) -> None:
        programs.use_program(0)

    def bound_program(self) -> int:
        """The one program this has: an appearance draws with its own."""
        return int(self.program)

    def required_inputs(self, program: Optional[int] = None) -> frozenset[str]:
        """Nothing: what this program can be drawn without is its author's.

        The engine knows its own shaders' defaults and reports a geometry that
        cannot feed one (:func:`OpenGLContext.passes.shadersource.required_inputs`).
        A ``Shader`` node's GLSL is outside that agreement, so the check has
        nothing to hold it to.
        """
        return frozenset()

    def __getattr__(self, name: str) -> Any:
        if name in self._ACCEPTED or name.startswith('_set_uniform'):
            return _ignore
        raise AttributeError(name)


class VRML97ShaderProgram(TextureLayersMixin, _ShadowUniformMixin):
    """Manages the VRML97 lighting shader program and uniforms.

    This class encapsulates shader compilation, uniform management,
    and provides methods for setting up material and light parameters.
    """

    # Maximum lights supported (matches shader)
    MAX_LIGHTS: int = 8

    def __init__(self) -> None:
        self.program: Optional[int] = None
        self.unlit_program: Optional[int] = None
        self.vertex_color_program: Optional[int] = None  # For per-vertex color geometry
        self.point_program: Optional[int] = None  # For PointSet with per-vertex colors
        self.line_program: Optional[int] = None  # For IndexedLineSet with per-vertex colors
        #: Lines wider than a pixel or dashed, by X3D's LineProperties
        self.wide_line_program: Optional[int] = None
        self.depth_program: Optional[int] = None  # Position-only, for shadow depth passes
        #: The depth program that writes each instance into the six layers of a cube map in one draw: None until
        #: asked for (:meth:`use_layered_depth`), 0 where the driver does not take it.
        self.layered_depth_program: Optional[int] = None
        # Cache uniform locations per program: {program_id: {uniform_name: location}}
        self._location_cache: dict[int, dict[str, int]] = {}
        # Cache last value uploaded per (program, uniform) so a redundant set
        # (e.g. the same material on many shapes) skips the glUniform call. The
        # cache reflects exactly what we uploaded, so skipping is never stale.
        self._uniform_value_cache: dict[Optional[int], dict[str, Any]] = {}
        #: Which material's textures are currently bound, for the pass now
        #: running. Cleared whenever a program is activated, because anything
        #: drawn between passes -- the overlay, a depth map -- binds these units
        #: for itself and what was left on them is no longer known.
        self._boundTextures: Any = None
        self._compiled: bool = False
        # True only after every sub-program linked. Distinct from _compiled (which
        # means "compile was attempted"): a partial failure leaves _compiled=True
        # but _ok=False so use*/use_depth refuse to bind a half-built set of
        # programs.
        self._ok: bool = False
        # Shadow-sampler budget, resolved from the driver at compile time. The
        # class-level MAX_SHADOW_LIGHTS is the ceiling; the instance value may be
        # smaller on a texture-unit-starved driver. shadow_cube_array selects the
        # packed cube-array sampler over per-slot cube samplers.
        self.MAX_SHADOW_LIGHTS: int = type(self).MAX_SHADOW_LIGHTS
        self.shadow_cube_array: bool = False
        # Picking: the current shape's object id follows program switches. The
        # pass sets it on the lit program, but geometry may bind another program
        # (an unlit PointSet, per-vertex line/point) whose objectId uniform would
        # otherwise stay 0 -- making that geometry silently non-pickable. use*()
        # re-applies this to the newly-bound program, but only while _pick_active
        # (id buffer being written), so there is zero cost when not picking.
        self._current_object_id: int = 0
        self._pick_active: bool = False
        # The program this class last bound. Tracking it lets use*()
        # skip re-binding the already-active program every shape, and lets
        # set_matrices/set_object_id find the current program without a
        # glGetIntegerv(GL_CURRENT_PROGRAM) round-trip per draw. Reset each frame
        # by begin_frame() so a cross-frame external bind can't cause a stale skip.
        self._active_program: Optional[int] = None
        # Programs the static shadow sampler->unit mapping has been applied to, so
        # it isn't re-uploaded 2-3x per frame (the mapping never changes). A set,
        # since more than one program (lit + vertex-colour) receives shadows.
        self._shadow_samplers_program: set = set()
        # The program the shadow-uniform setters target. Defaults to the lit
        # program; bindShadowUniforms retargets it to also configure the
        # vertex-colour program so per-vertex-coloured / NURBS geometry gets
        # shadows.
        self._shadow_program: Optional[int] = None

    #: The matrix setters of the backend of the frame in progress, found at its start.
    _mat4: Any = None
    _mat3: Any = None
    #: The pipeline state cache of the frame in progress; see :mod:`OpenGLContext.render.state`.
    pipeline: Any = None
    #: The loose-uniform setters of the frame's backend; ones that look it up at each call before a frame begins.
    setters: Setters = _LAZY_SETTERS
    #: The backend of the frame in progress, whose draw verbs a geometry's draw calls
    #: (:mod:`OpenGLContext.multiview.strategy`); None before a frame begins, when they find it themselves.
    draw_backend: Any = None

    def _use_program(self, program: int) -> None:
        """Use the program named ``program`` through the current backend.

        :meth:`begin_frame` replaces this on the instance with the backend's own call.
        """
        programs.use_program(program)

    def begin_frame(self) -> None:
        """Reset per-frame bind tracking; call once at the top of each frame.

        Within a frame every VRML97 program switch goes through use*(), so the
        cached ``_active_program`` stays truthful and use*() can safely skip a
        redundant re-bind. Clearing it here bounds any staleness to a single
        frame (e.g. a background/legacy shader binding its own program).
        """
        self._active_program = None
        backend = render_backend.current_gl()
        self._mat4 = backend.foreign_setter('mat4')
        self._mat3 = backend.foreign_setter('mat3')
        self.pipeline = render_state.cache()
        self.pipeline.before_change = self.flushDraws
        # The backend's own call, kept in the instance so a bind is that call with nothing added.
        self.__dict__['_use_program'] = backend.use_program
        self.setters = setters_of(backend)
        self.draw_backend = backend

    def _bind_program(self, program: Optional[int]) -> None:
        """Use the program and record it for the default-arg lookups.

        This deliberately always issues the backend's use_program rather than skipping when the
        program "looks" already-active: other passes (the IBL probe build, bloom)
        bind their own programs mid-frame without going through this class, so a
        skip-cache would leave the wrong program bound (verified: it broke IBL
        uniform uploads with GL_INVALID_OPERATION). The cheap driver-side re-bind
        is kept; only the per-draw GL_CURRENT_PROGRAM *read* is eliminated.
        """
        self.flushDraws()
        # A new program means the texture units are not known to hold what the
        # last material bound; see :attr:`_boundTextures`.
        self._boundTextures = None
        # None is a program that was never compiled; 0 is what GL calls no
        # program, and unbinding is the right answer for both.
        self._use_program(program or 0)
        self._active_program = program

    #: The matrices of the draws the pass is about to make; see :meth:`set_draw_records`.
    _draw_records: Optional[DrawRecords] = None

    #: The :class:`~OpenGLContext.passes.selfdraw.OwnState` each program was left in by a draw from a record of a geometry that draws itself; forgotten as each run of draws starts and ends.
    _own_applied: Optional[dict[int, Any]] = None

    def set_previous_matrices(self, program: int, modelview: Any, row: Optional[int]) -> None:
        """Give ``program`` the draw's modelview of a frame ago; a program that draws no motion takes none."""

    def set_draw_records(self, matrices: Sequence[Any], previous: Optional[Any] = None) -> None:
        """Work out the modelview and normal matrices of ``matrices``, the draws of a run, together.

        A later :meth:`set_matrices` given one of these matrix objects reads its row.  No matrices
        clear the records.
        """
        self._draw_records = DrawRecords(matrices, previous) if len(matrices) else None
        self._own_applied = None

    def clear_draw_records(self) -> None:
        """Go back to working out each draw's matrices as it is made."""
        self._draw_records = None
        self._own_applied = None

    def _program_for_default(self) -> int:
        """Program a default-arg set_matrices/set_object_id targets.

        Geometry calls those right after a use*(), so the class's last-bound
        program is the one being drawn with -- no glGetIntegerv round-trip.
        Falls back to the lit program before anything is bound this frame (or
        after an explicit unbind).
        """
        program = self._active_program or self.program
        assert program is not None  # a program is always compiled+bound at draw time
        return program

    #: The programs a shared draw of several views binds. Each is compiled a
    #: second time for such a draw, with a geometry stage or with the vertex
    #: stage's routing as the strategy asks; see :meth:`select_program_set`.
    MULTIVIEW_PROGRAMS: tuple[str, ...] = ('program', 'vertex_color_program')

    #: Which set of :data:`MULTIVIEW_PROGRAMS` is in the attributes: 0 for the
    #: programs one view draws with, or the number of views a set was compiled
    #: for, with :attr:`program_strategy` saying how it reaches them.
    program_set: int = 0
    program_strategy: str = ''

    def select_program_set(self, views: int, strategy: str = 'geometry') -> bool:
        """Put the programs compiled for a shared draw of ``views`` views in place.

        ``strategy`` is ``'geometry'`` or ``'vertex'``; see :func:`link_program`.
        The set is compiled for
        :func:`~OpenGLContext.multiview.strategy.program_views` of ``views``,
        which :attr:`program_set` then holds, and serves any draw of up to that
        many. 0 views puts back the programs a single view draws with. A set is
        compiled the first time it is asked for and kept, with its uniform
        state, for the life of this object; everything that sets a uniform on
        ``program`` or ``vertex_color_program`` then sets it on the set in
        place. False where a set would not compile, which leaves the current
        one in place; a set that would not compile is not tried again.
        """
        from OpenGLContext.multiview.strategy import program_views
        views = program_views(views) if int(views) > 0 else 0
        key = (strategy, views) if views else ('', 0)
        if key == (self.program_strategy, self.program_set):
            return True
        if not self._compiled:
            self.compile()
        sets = self.__dict__.setdefault('_program_sets', {})
        if ('', 0) not in sets:
            sets[('', 0)] = {name: getattr(self, name) for name in self.MULTIVIEW_PROGRAMS}
        built = key not in sets
        if built:
            compiled = self._compile_program_set(views, strategy)
            if any(compiled.get(name) is None for name in self.MULTIVIEW_PROGRAMS):
                log.error('could not compile the programs for %d views drawn by '
                          'the %s strategy', views, strategy)
                sets[key] = None
                return False
            sets[key] = compiled
        elif sets[key] is None:
            return False
        for name, program in sets[key].items():
            setattr(self, name, program)
        self.program_strategy, self.program_set = key
        self._active_program = None
        if built:
            self._init_program_set()
        return True

    def _compile_program_set(self, views: int,
                             strategy: str = 'geometry') -> dict[str, Optional[int]]:
        """:data:`MULTIVIEW_PROGRAMS` compiled for a shared draw of ``views`` views."""
        return {
            'program': self._compile_one(
                'lit', 'vrml97_lighting.vert', 'vrml97_lighting.frag',
                validate=False, shadow_frag=True, views=views, strategy=strategy),
            'vertex_color_program': self._compile_one(
                'vertex_color', 'vrml97_vertex_color.vert', 'vrml97_vertex_color.frag',
                validate=False, shadow_frag=True, views=views, strategy=strategy),
        }

    #: Where the lit program reads texture layers: the diffuse texture's unit
    #: and three more, and a unit each for a cube map and a 3D texture.
    LAYER_UNITS = LayerUnits((0, 1, 2, 3), cube=10, volume=11)

    def layer_units(self) -> LayerUnits:
        """Where the lit program reads texture layers (:data:`LAYER_UNITS`)"""
        return self.LAYER_UNITS

    #: The unit the texture projectors' pictures are bound on.
    PROJECTOR_UNIT = 12

    def projector_unit(self) -> Optional[int]:
        """The unit the lit program reads projectors' pictures from; None for none"""
        return self.PROJECTOR_UNIT

    def _init_lit_layers(self, program: int) -> None:
        """Point the lit program's layer and projector samplers at their units, once"""
        for slot, unit in enumerate(self.LAYER_UNITS.flat[1:], 1):
            self._set_uniform1i('textureLayerMap%d' % slot, unit, program)
        self.init_layer_samplers(program)
        self._set_uniform1i('projectorImages', self.PROJECTOR_UNIT, program)
        self._set_uniform1i('projectorCount', 0, program)

    def _init_program_set(self) -> None:
        """The one-time setup a newly compiled set of lit programs needs."""
        try:
            for prog in self.shadow_receiver_programs():
                self._shadow_program = prog
                self._bind_program(prog)
                self.init_shadow_samplers()
            if self.program is not None:
                self._bind_program(self.program)
                self._init_lit_layers(self.program)
        finally:
            self._shadow_program = None
            self._bind_program(0)

    def set_view_mask(self, mask: int) -> None:
        """Which views the next shared draws reach, as a bit mask of view indices.

        Carried onto whatever lit program a geometry then binds, as the object id is.
        """
        self._view_mask = int(mask)
        if self.program_set and self._active_program:
            self._apply_view_mask(self._active_program)

    _view_mask: int = 0

    @property
    def view_mask(self) -> int:
        """Which views the shared draws in progress reach, as a bit mask."""
        return self._view_mask

    def _apply_view_mask(self, program: Optional[int]) -> None:
        """Set the mask on ``program``, which is bound: as a mask, or as a list."""
        if program is None or not self.program_set:
            return
        frameblocks.commit_view_route(self._view_mask, self.program_strategy, before=self.flushDraws)

    # Every GL program handle the pass may bind; cleared together on failure.
    _PROGRAM_ATTRS: tuple[str, ...] = (
        'program', 'unlit_program', 'vertex_color_program',
        'point_program', 'line_program', 'wide_line_program', 'depth_program', 'layered_depth_program',
    )

    #: The vertex shader each of those is compiled from. A geometry about to
    #: draw asks what the bound program cannot be drawn without, and this is
    #: how the handle it has leads back to the source that says so.
    VERTEX_SOURCES: dict[str, str] = {
        'program': 'vrml97_lighting.vert',
        'unlit_program': 'vrml97_unlit.vert',
        'vertex_color_program': 'vrml97_vertex_color.vert',
        'point_program': 'vrml97_point.vert',
        'line_program': 'vrml97_line.vert',
        'wide_line_program': 'vrml97_line.vert',
        'depth_program': 'shadow_depth.vert',
        'layered_depth_program': 'shadow_depth.vert',
    }

    def bound_program(self) -> int:
        """The program this has bound, or the lit one before anything is.

        What a geometry node is about to draw with, so what it is checked
        against; :meth:`_program_for_default` is the same answer for uniform
        uploads, where a program is always bound and None cannot happen.
        """
        return int(self._active_program or self.program or 0)

    def required_inputs(self, program: Optional[int] = None) -> frozenset[str]:
        """The vertex arrays ``program`` cannot be drawn without.

        Defaults to the program now bound, which is the one a geometry node is
        about to draw with -- the depth pass asks for a position and nothing
        else, where the lit program it shares its vertex arrays with asks for
        more. An unrecognised handle is owed nothing, since the engine can only
        speak for the shaders it compiled.
        """
        program = program or self.bound_program()
        for attribute, source in self.VERTEX_SOURCES.items():
            if program and getattr(self, attribute, None) == program:
                return required_inputs(source)
        return frozenset()

    def _clear_programs(self) -> None:
        """Null every program handle after a failed/partial compile.

        Leaves nothing for a later ``use*`` to bind, so a compile that got halfway
        can't hand a draw a ``None`` (or a linked-but-incomplete) program.
        """
        for name in self._PROGRAM_ATTRS:
            setattr(self, name, None)
        self._ok = False

    def release(self) -> None:
        """Delete every program this compiled, the multi-view sets included.

        With the context that compiled them current. The next use compiles
        them again.
        """
        held: set[Optional[int]] = {getattr(self, name, None) for name in self._PROGRAM_ATTRS}
        for found in (self.__dict__.pop('_program_sets', None) or {}).values():
            held.update((found or {}).values())
        release_geometry_stage_hold(held)
        for program in (int(name) for name in held if name):
            forget_geometry_stage(program)
            try:
                programs.delete_program(program)
            except Exception:
                log.debug('deleting program %s failed', program, exc_info=True)
        self._clear_programs()
        self._compiled = False
        self.program_set, self.program_strategy = 0, ''
        self._active_program = None
        self._location_cache.clear()
        self._uniform_value_cache.clear()
        self._shadow_samplers_program = set()

    def _compile_one(self, label: str, vert_name: str, frag_name: str,
                     validate: bool = True,
                     shadow_frag: bool = False, views: int = 0,
                     strategy: str = 'geometry',
                     geom_name: Optional[str] = None) -> Optional[int]:
        """Compile one program in isolation; return its handle or None.

        A break in any single shader must degrade only that feature, not take
        down the whole shader system. Failures are logged and return
        None so the caller can keep the programs that did compile.
        """
        try:
            # preprocess_shader resolves shared #includes (the _objectid_inc /
            # _lights_inc helpers); a shader with no includes
            # round-trips unchanged. The lit fragment additionally needs the
            # shadow-budget defines, so it goes through load_fragment_source.
            vert_source = preprocess_shader(vert_name)
            if shadow_frag:
                frag_source = load_fragment_source(
                    frag_name, self.MAX_SHADOW_LIGHTS, self.shadow_cube_array)
            else:
                frag_source = preprocess_shader(frag_name)
            geometry = preprocess_shader(geom_name) if geom_name else None
            return int(link_program(vert_source, frag_source, validate, views, strategy,
                                    geometry_source=geometry))
        except Exception as err:
            log.error("Failed to compile %s shader (%s/%s): %s",
                      label, vert_name, frag_name, err)
            return None

    def compile(self) -> bool:
        """Compile the shader programs from source files.

        Each program is compiled in isolation so one broken shader degrades only
        its feature; the lit program is the one the system can't do
        without, so ``_ok`` (the return value) tracks it.

        Returns:
            True if the essential (lit) program compiled, False otherwise.
        """
        if self._compiled:
            return self._ok

        # Resolve how many shadow lights (and which cube path) this driver's
        # texture-unit budget allows, then bake it into the fragment source.
        self.MAX_SHADOW_LIGHTS, self.shadow_cube_array = resolve_shadow_config()

        # validate=False on the lit program: it declares shadow samplers of
        # several texture targets that all default to unit 0 at link time (a
        # spurious "different type / same unit" validation failure). Real unit
        # assignment happens via init_shadow_samplers() before drawing.
        self.program = self._compile_one(
            'lit', 'vrml97_lighting.vert', 'vrml97_lighting.frag',
            validate=False, shadow_frag=True)
        self.unlit_program = self._compile_one(
            'unlit', 'vrml97_unlit.vert', 'vrml97_unlit.frag')
        # shadow_frag: the vertex-colour shader now #includes _shadow_inc, so it
        # needs the MAX_SHADOW_LIGHTS defines baked in like the lit program (2a)
        # -- and validate=False for the same reason the lit program has it,
        # since it now declares the same differently-targeted shadow samplers.
        self.vertex_color_program = self._compile_one(
            'vertex_color', 'vrml97_vertex_color.vert', 'vrml97_vertex_color.frag',
            validate=False, shadow_frag=True)
        self.point_program = self._compile_one(
            'point', 'vrml97_point.vert', 'vrml97_point.frag')
        self.line_program = self._compile_one(
            'line', 'vrml97_line.vert', 'vrml97_line.frag')
        self.wide_line_program = self._compile_one(
            'wide_line', 'vrml97_line.vert', 'vrml97_wide_line.frag',
            geom_name='vrml97_wide_line.geom')
        # Position-only depth program for the shadow-map pass.
        self.depth_program = self._compile_one(
            'depth', 'shadow_depth.vert', 'shadow_depth.frag', validate=False)

        self._compiled = True
        self._ok = self.program is not None
        if self._ok:
            # Assign shadow samplers to distinct texture units immediately, even
            # when shadows are disabled: the 2D-array and cube shadow samplers
            # are active in every program that includes the shadow code, and
            # must not alias unit 0 (a 2D target) or every draw fails with
            # GL_INVALID_OPERATION.  Every shadow receiver, not just the lit
            # program: the vertex-colour one includes the same samplers, and
            # otherwise only gets its units when shadows are switched on.
            try:
                self._init_program_set()
            except Exception as err:
                log.error("Shadow sampler init failed: %s", err)
            log.info("VRML97 shader programs compiled (lit ok; "
                     "unlit=%s vc=%s point=%s line=%s depth=%s)",
                     self.unlit_program is not None,
                     self.vertex_color_program is not None,
                     self.point_program is not None,
                     self.line_program is not None,
                     self.depth_program is not None)
        else:
            log.error("VRML97 lit shader failed to compile; shader rendering off")
        return self._ok

    def use(self, lit: bool = True, vertex_colors: bool = False) -> bool:
        """Activate the shader program.

        Args:
            lit: If True, use the lighting shader. If False, use unlit shader.
            vertex_colors: If True (and lit=True), use vertex color shader instead.

        Returns:
            True if shader was activated, False otherwise
        """
        if not self._compiled:
            self.compile()
        if not self._ok:
            return False

        if lit and vertex_colors:
            program = self.vertex_color_program
        elif lit:
            program = self.program
        else:
            program = self.unlit_program
        if program:
            self._bind_program(program)
            if self._pick_active:
                self._apply_object_id(program)
            if self.program_set and lit:
                self._apply_view_mask(program)
        return program is not None

    def use_depth(self) -> Optional[int]:
        """Activate the position-only depth program for shadow passes.

        Returns the program id in use. Falls back to the full lit program when a
        depth-only program was not compiled (keeps non-PBR paths working).
        """
        if not self._compiled:
            self.compile()
        if not self._ok:
            return None
        program = self.depth_program or self.program
        if program:
            self._bind_program(program)
        return program

    def use_layered_depth(self) -> Optional[int]:
        """Activate the depth program that draws every instance into the six faces of a cube map.

        Returns the program id, or None where this driver does not take it: the program is made on the first
        ask, and a failure to make it is remembered.
        """
        if not self._compiled:
            self.compile()
        if not self._ok:
            return None
        if self.layered_depth_program is None:
            try:
                self.layered_depth_program = self._compile_layered_depth() or 0
            except Exception as err:
                log.warning("Layered shadow depth program failed to compile: %s", err)
                self.layered_depth_program = 0
        program = self.layered_depth_program
        if program:
            self._bind_program(program)
        return program or None

    def _compile_layered_depth(self) -> Optional[int]:
        """The layered depth program, linked; None for a program set that has none to offer."""
        return None

    def set_shadow_views(self, views: Any, layer_base: int, program: Optional[int] = None) -> None:
        """Give the layered depth program the view of each face (six 4x4 matrices) and the layer its first face is written to."""
        if program is None:
            program = self.layered_depth_program
        loc = self._get_location('shadowViews', program)
        if loc != -1:
            self.setters.mat4(loc, np.ascontiguousarray(views, dtype='f'))
        self._set_uniform1i('shadowLayerBase', int(layer_base), program)

    def use_vertex_color(self) -> bool:
        """Activate the vertex color shader program.

        Use this for geometry with per-vertex colors (like NURBS with color arrays).

        Returns:
            True if shader was activated, False otherwise
        """
        return self.use(lit=True, vertex_colors=True)

    def use_point(self) -> bool:
        """Activate the point shader program.

        Use this for PointSet geometry with per-vertex colors.
        This is a simple unlit shader that passes through vertex colors.

        Returns:
            True if shader was activated, False otherwise
        """
        if not self._compiled:
            self.compile()
        if not self._ok:
            return False
        if self.point_program:
            self._bind_program(self.point_program)
            if self._pick_active:
                self._apply_object_id(self.point_program)
            return True
        return False

    def use_line(self) -> bool:
        """Activate the line shader program.

        Use this for IndexedLineSet geometry with per-vertex colors.
        This is a simple unlit shader that passes through vertex colors.

        Returns:
            True if shader was activated, False otherwise
        """
        if not self._compiled:
            self.compile()
        if not self._ok:
            return False
        if self.line_program:
            self._bind_program(self.line_program)
            if self._pick_active:
                self._apply_object_id(self.line_program)
            return True
        return False

    def use_wide_line(self) -> Optional[int]:
        """Activate the program for lines drawn by a LineProperties style; its handle, or None

        The program reads a colour per vertex; a line of one colour gives it
        as the constant value of `aColor`.
        """
        if not self._compiled:
            self.compile()
        if not self._ok or not self.wide_line_program:
            return None
        self._bind_program(self.wide_line_program)
        if self._pick_active:
            self._apply_object_id(self.wide_line_program)
        return self.wide_line_program

    def set_line_style(self, style: Any, viewport: Any, program: int) -> None:
        """Draw `program`'s next lines in `style`, a
        :class:`~OpenGLContext.scenegraph.drawproperties.LineStyle`, on a
        viewport of (x, y, width, height) pixels"""
        dashes = list(style.pattern[:MAX_DASHES])
        if len(dashes) % 2:
            dashes = dashes[:-1]
        self._set_uniform1f('lineWidth', style.width, program)
        self._set_uniform2f('viewportSize', (float(viewport[2]), float(viewport[3])), program)
        self._set_uniform1i('dashCount', len(dashes), program)
        self._set_uniform1f('dashPeriod', float(sum(dashes)), program)
        if dashes:
            self._set_uniform('dashes', tuple(dashes + [0.0] * (MAX_DASHES - len(dashes))),
                              program, self.setters.float)

    def unuse(self) -> None:
        """Deactivate the shader program, and the clip distances its draws enabled."""
        self._bind_program(0)
        self._enable_clip_distances(0)

    #: How many clip distances, from the first, are enabled; see set_clip_planes.
    _clip_enabled = 0

    def set_clip_planes(self, planes: Any) -> None:
        """Clip the next draws by `planes`, (n, 4) in the drawn object's own frame

        X3D's ClipPlane (``_clipplane_inc.glsl``): set on every program that
        draws the scene's shapes and on the depth program, with the first
        :data:`MAX_CLIP_PLANES` of them enabled as clip distances. An empty
        array draws unclipped.
        """
        count = frameblocks.commit_clip_planes(planes, before=self.flushDraws)
        self._enable_clip_distances(count)

    def enable_clip_distances(self, count: int) -> None:
        """Enable clip distance 0 to count-1 and disable those after, for a
        layer drawing with a program of its own that writes them"""
        self._enable_clip_distances(count)

    def _enable_clip_distances(self, count: int) -> None:
        """Enable clip distance 0 to count-1 and disable those after"""
        if count == self._clip_enabled:
            return
        immediate.set_clip_distances(count, self._clip_enabled)
        self._clip_enabled = count

    def _get_location(self, name: str, program: Optional[int] = None) -> int:
        """Get uniform location, caching the result.

        Args:
            name: Uniform name
            program: Shader program (defaults to lit program)

        Returns:
            Uniform location, or -1 if not found
        """
        if program is None:
            program = self.program

        if program is None:
            return -1

        # Use per-program cache
        if program not in self._location_cache:
            self._location_cache[program] = {}
        cache = self._location_cache[program]

        if name not in cache:
            cache[name] = programs.uniform_location(program, name)
        return cache[name]

    def set_matrices(
        self,
        modelview: Matrix4,
        projection: Matrix4,
        program: Optional[int] = None
    ) -> None:
        """Set the transformation matrices.

        Args:
            modelview: 4x4 modelview matrix (numpy array)
            projection: 4x4 projection matrix (numpy array)
            program: Shader program (defaults to currently active program)

        Note: If no program is specified, uses the currently bound program.
              This allows geometry nodes to update matrices without knowing
              which rendering mode (lit vs unlit) is active.
        """
        if program is None:
            # The program the class last bound -- geometry always
            # calls set_matrices right after a use*(), so this is the drawing
            # program, without a glGetIntegerv(GL_CURRENT_PROGRAM) round-trip.
            program = self._program_for_default()

        # A draw whose matrices were worked out with the rest of its run reads its rows;
        # any other is converted and solved here.
        records = self._draw_records
        row = None if records is None else records.row_of(modelview)
        # Skip the modelview upload -- and, crucially, the normal-matrix solve --
        # when the matrix is unchanged from the last draw. Merged static scenes
        # render many shapes under one shared transform, so this collapses a
        # per-shape upload + cofactor solve into once-per-transform.
        mv = np.ascontiguousarray(modelview, dtype='f') if records is None or row is None else records.modelview[row]
        mv_changed = not self._uniform_unchanged(program, 'modelViewMatrix', mv.tobytes())
        if mv_changed:
            mv_loc = self._get_location('modelViewMatrix', program)
            if mv_loc != -1:
                (self._mat4 or self.setters.mat4)(mv_loc, mv)
        self.set_previous_matrices(program, mv, row)
        # The projection is constant across every object in a frame; only upload
        # it when it actually changes (camera/frustum), not once per shape.
        self.set_projection(projection, program)

        # Normal matrix (inverse transpose of the upper-left 3x3) tracks modelview,
        # so it only needs recomputing/uploading when modelview changed.
        if mv_changed and (program == self.program or program == self.vertex_color_program):
            normal_loc = self._get_location('normalMatrix', program)
            if normal_loc != -1:
                # Inverse-transpose of the upper-left 3x3 (handles non-uniform
                # scale); a direct cofactor solve, not a per-shape LAPACK inv().
                (self._mat3 or self.setters.mat3)(
                    normal_loc, normal_matrix(mv) if records is None or row is None else records.normal[row])

    def set_projection(self, projection: Matrix4, program: int) -> None:
        """Set ``program``'s projection matrix, skipping the call where it holds these values

        The records of the run being drawn convert ``projection`` once for all of its draws.
        """
        records = self._draw_records
        if records is None:
            self._set_matrix_cached('projectionMatrix', projection, program)
        else:
            self._set_uniform('projectionMatrix', records.projection_bytes(projection), program, _mat4_bytes)

    def set_material(
        self,
        diffuse: Color3 = (0.8, 0.8, 0.8),
        specular: Color3 = (0.0, 0.0, 0.0),
        emissive: Color3 = (0.0, 0.0, 0.0),
        ambient_intensity: float = 0.2,
        shininess: float = 0.2,
        transparency: float = 0.0
    ) -> None:
        """Set material uniforms.

        Args match VRML97 Material node fields:
            diffuse: RGB diffuse color (0-1)
            specular: RGB specular color (0-1)
            emissive: RGB emissive color (0-1)
            ambient_intensity: Ambient intensity factor (0-1)
            shininess: Shininess factor (0-1, mapped to 1-128 in shader)
            transparency: Transparency (0=opaque, 1=fully transparent)
        """
        self._set_uniform3f('diffuseColor', diffuse)
        self._set_uniform3f('specularColor', specular)
        self._set_uniform3f('emissiveColor', emissive)
        self._set_uniform1f('ambientIntensity', ambient_intensity)
        self._set_uniform1f('shininess', shininess)
        self._set_uniform1f('transparency', transparency)
        self._set_uniform1i('unlit', 0)

    def set_unlit_material(self, color: Color3 = (1.0, 1.0, 1.0),
                           transparency: float = 0.0) -> None:
        """Draw the next shapes unlit: `color`, times a texture or a Color node

        White is how X3D draws an appearance with no material; an
        UnlitMaterial gives its emissiveColor and transparency.
        """
        red, green, blue = (float(part) for part in color)
        self.set_material(diffuse=(red, green, blue), specular=(0.0, 0.0, 0.0),
                          ambient_intensity=0.0, shininess=0.0, transparency=transparency)
        self._set_uniform1i('unlit', 1)

    def set_default_material(self) -> None:
        """Set VRML97 default material values."""
        self.set_material(
            diffuse=(0.8, 0.8, 0.8),
            specular=(0.0, 0.0, 0.0),
            emissive=(0.0, 0.0, 0.0),
            ambient_intensity=0.2,
            shininess=0.2,
            transparency=0.0
        )

    def set_scene_ambient(self, ambient: Color3 = (0.2, 0.2, 0.2)) -> None:
        """Set scene ambient color."""
        frameblocks.set_scene_ambient(ambient, before=self.flushDraws)

    def set_vertex_color(self, enabled: bool) -> None:
        """Whether the lit program reads the mesh's per-vertex colours in place
        of the material's diffuse colour"""
        self._set_uniform1i('hasVertexColor', int(bool(enabled)), self.program)

    #: The ``(mode, density, colour)`` :meth:`set_fog` last gave the programs,
    #: which an X3D shader is offered as ``x3d_Fog``.
    fog: tuple[int, float, tuple[float, ...]] = (0, 0.0, (0.0, 0.0, 0.0))

    def set_fog(self, density: float = 0.0, color: Color3 = (0.6, 0.7, 0.85),
                mode: int = 1) -> None:
        """Set the frame's fog on each program that draws the scene's shapes

        ``mode`` is one of :mod:`OpenGLContext.scenegraph.fog`'s codes and
        ``density`` the reciprocal of the visible range; density 0 is no fog.
        The shaders apply X3D's fog to the colour as it is displayed
        (``_x3d_fog_inc.glsl``).
        """
        self.fog = (int(mode), float(density), _as_floats(color))
        # Set before each draw a LocalFog covers
        frameblocks.commit_fog(mode, density, color, before=self.flushDraws)

    def set_fill_style(self, style: Any) -> None:
        """Draw the next polygons in `style`, a
        :class:`~OpenGLContext.scenegraph.drawproperties.FillStyle`
        (``_fill_inc.glsl``)"""
        values = (('hatchStyle', int(style.hatch), self.setters.int),
                  ('hatchColor', _as_floats(style.color), self.setters.vec3),
                  ('unfilled', int(not style.filled), self.setters.int))
        self._set_on_programs((self.program, self.vertex_color_program), values)

    def _set_on_programs(self, targets: Iterable[Optional[int]],
                         values: Iterable[tuple[str, Any, Upload]]) -> None:
        """Set `values`, (uniform, value, upload) each, on every one of `targets`

        A program is bound only where a value it holds differs, so setting the
        same values before each draw costs a comparison.
        """
        values = tuple(values)
        drawn: list[int] = []
        for name in targets:
            if name and not any(name == seen for seen in drawn):
                drawn.append(name)
        for name in drawn:
            held = self._uniform_value_cache.get(name, {})
            if all(uniform in held and held[uniform] == value for uniform, value, _ in values):
                continue
            with glstate.program(name):
                for uniform, value, upload in values:
                    self._set_uniform(uniform, value, name, upload)

    def set_num_lights(self, count: int, program: Optional[int] = None) -> None:
        """Set the number of active lights.

        The lights are one block every program reads, so ``program`` is accepted and ignored.
        """
        frameblocks.set_num_lights(min(count, self.MAX_LIGHTS), before=self.flushDraws)

    def set_light(
        self,
        index: int,
        light_type: str = 'directional',
        color: Color3 = (1.0, 1.0, 1.0),
        position: Vec4 = (0.0, 0.0, 1.0, 0.0),
        direction: Vec3 = (0.0, 0.0, -1.0),
        attenuation: Vec3 = (1.0, 0.0, 0.0),
        intensity: float = 1.0,
        beam_width: float = 1.57,
        cutoff_angle: float = 0.785,
        light_range: float = 0.0,
        light_radius: float = 0.0,
        attenuation_floor: float = 1.0,
        ambient_intensity: float = 0.0,
        facing: bool = False,
        program: Optional[int] = None
    ) -> None:
        """Set the parameters of a single light.

        Args:
            index: Light index (0 to MAX_LIGHTS-1)
            light_type: 'off', 'directional', 'point', or 'spot'
            color: RGB color (0-1)
            position: XYZ position (w=0 for directional, w=1 for positional)
            direction: XYZ direction (for directional and spot)
            attenuation: (constant, linear, quadratic) factors
            intensity: Light intensity multiplier
            beam_width: Spot inner cone angle (radians)
            cutoff_angle: Spot outer cone angle (radians)
            light_range: glTF's range, the distance its falloff window ends at; 0 for none
            light_radius: VRML97's and X3D's radius, the distance past which
                nothing is lit, in eye space; 0 for none
            attenuation_floor: the least the attenuation divides by: 1 for
                X3D's lights, which never light more than their intensity,
                and near 0 for glTF's, which fall off inverse-square
            ambient_intensity: X3D's ambientIntensity, the light's ambient
                term in the Phong equation; 0 for a glTF light
            facing: a spot light that falls off with the cosine of the angle
                from its direction, as a glowing panel does, in place of its cone
            program: accepted and ignored: every program reads the same lights
        """
        frameblocks.set_light(
            index, light_type, color, position, direction, attenuation, intensity, beam_width,
            cutoff_angle, light_range, light_radius, attenuation_floor, ambient_intensity,
            facing, before=self.flushDraws)

    def set_texture_enabled(self, enabled: bool, texture_unit: int = 0) -> None:
        """Enable or disable diffuse texture."""
        self._set_uniform1i('hasDiffuseTexture', 1 if enabled else 0)
        if enabled:
            self._set_uniform1i('diffuseTexture', texture_unit)

    def set_solid_color(self, color: Color4, fogged: bool = False) -> None:
        """Draw the unlit program's next shapes in one colour; `fogged` for a
        shape of the scene, which the frame's fog is over"""
        loc = self._get_location('solidColor', self.unlit_program)
        if loc != -1:
            self.setters.vec4(loc, color)
        self._set_uniform1i('fogSolid', int(fogged), self.unlit_program)

    def set_point_size(self, size: Any, program: int) -> None:
        """Draw `program`'s next points at `size`, a
        :class:`~OpenGLContext.scenegraph.drawproperties.PointSize`"""
        self._set_uniform1f('pointSizeScale', size.scale, program)
        self._set_uniform1f('pointSizeMinimum', size.minimum, program)
        self._set_uniform1f('pointSizeMaximum', size.maximum, program)
        self._set_uniform3f('pointSizeAttenuation', size.attenuation, program)

    def set_object_id(self, object_id: int, program: Optional[int] = None) -> None:
        """Set object ID for selection buffer (MRT).

        Args:
            object_id: Unique object ID (32-bit unsigned integer)
            program: Shader program (defaults to currently active program)
        """
        # Remember it so a later program switch (use_point/use_line/use(lit=False))
        # can carry the id onto whatever program the geometry actually draws with.
        self._current_object_id = object_id
        if program is None:
            program = self._program_for_default()

        loc = self._get_location('objectId', program)
        if loc != -1:
            self.setters.uint(loc, object_id)

    #: The light slots zones switch off for the draw; see set_lights_off.
    _lights_off = 0

    def set_lights_off(self, mask: int = 0, program: Optional[int] = None) -> None:
        """Switch off the lights in slots whose bits are set in ``mask``, for the next draw.

        Every program reads the mask from the one block; ``program`` is accepted
        and ignored.
        """
        self._lights_off = int(mask)
        frameblocks.set_lights_off(self._lights_off, before=self.flushDraws)

    def set_instancing(self, enabled: bool, program: Optional[int] = None) -> None:
        """Toggle the shader's per-instance path (instanced model + object id).

        When on, the vertex shader reads the modelview and picking id from the
        per-instance attributes (locations 5-9) instead of the per-draw uniforms.
        A single uniform, shared by the vertex and fragment stages.
        """
        if program is None:
            program = self.program
        loc = self._get_location('instancingEnabled', program)
        if loc != -1:
            self.setters.int(loc, 1 if enabled else 0)

    def _apply_object_id(self, program: Optional[int]) -> None:
        """Set the current object id on ``program`` (assumed just bound).

        Called from use*() during picking so geometry that switches away from the
        lit program still writes the right selection id. A no-op program or a
        program lacking the uniform is skipped.
        """
        if not program:
            return
        loc = self._get_location('objectId', program)
        if loc != -1:
            self.setters.uint(loc, self._current_object_id)

    def set_text_mode(
        self,
        enabled: bool,
        text_color: Color4 = (1.0, 1.0, 1.0, 1.0),
        background_color: Color4 = (0.0, 0.0, 0.0, 1.0),
        solid_background: bool = False
    ) -> None:
        """Configure text rendering mode for the unlit shader.

        Args:
            enabled: Enable text rendering mode
            text_color: RGBA color for text (foreground)
            background_color: RGBA color for background (when solid_background=True)
            solid_background: If True, render solid background instead of transparent
        """
        # Set text mode flag
        loc = self._get_location('textMode', self.unlit_program)
        if loc != -1:
            self.setters.int(loc, 1 if enabled else 0)

        # Set text color
        loc = self._get_location('textColor', self.unlit_program)
        if loc != -1:
            self.setters.vec4(loc, text_color)

        # Set background color
        loc = self._get_location('backgroundColor', self.unlit_program)
        if loc != -1:
            self.setters.vec4(loc, background_color)

        # Set solid background flag
        loc = self._get_location('textSolidBg', self.unlit_program)
        if loc != -1:
            self.setters.int(loc, 1 if solid_background else 0)

        # Also set useTexture for text mode (text always uses texture)
        if enabled:
            loc = self._get_location('useTexture', self.unlit_program)
            if loc != -1:
                self.setters.int(loc, 1)

    def bind_texture(self, texture_obj: Optional[Texture], texture_unit: int = 0) -> None:
        """Bind a texture for shader use.

        Args:
            texture_obj: OpenGLContext Texture object (has .texture attribute)
            texture_unit: Texture unit to bind to (default 0)
        """
        if texture_obj is None:
            self.set_texture_enabled(False)
            return

        render_backend.current_gl().bind_texture(TextureKind.TEXTURE_2D, texture_obj.texture, texture_unit)

        # Tell shader we have a texture
        self.set_texture_enabled(True, texture_unit)

    def bind_coverage(self, texture: int) -> None:
        """Draw the next shapes through `texture`, white with the coverage of
        text in its alpha, in place of the appearance's texture"""
        render_backend.current_gl().bind_texture(TextureKind.TEXTURE_2D, texture, 0)
        self.set_texture_enabled(True, 0)
        self.set_default_texture_transform()

    def release_coverage(self) -> None:
        """Stop drawing through the texture :meth:`bind_coverage` bound"""
        self.unbind_texture(0)

    def unbind_texture(self, texture_unit: int = 0) -> None:
        """Unbind texture and disable texture sampling."""
        render_backend.current_gl().bind_texture(TextureKind.TEXTURE_2D, 0, texture_unit)
        self.set_texture_enabled(False)

    def set_texture_transform(self, transform_node: Optional[Any] = None) -> None:
        """Upload the UV transform matrix for a VRML97 TextureTransform node.

        The matrix is row-major and multiplies a column ``(u, v, 1)``, so it
        is uploaded transposed: GL reads a matrix column by column.

        Args:
            transform_node: TextureTransform node, or None for identity
        """
        loc = self._get_location('textureMatrix')
        if loc != -1:
            self.setters.mat3(loc, texture_transform_matrix(transform_node), transpose=True)

    def set_default_texture_transform(self) -> None:
        """Set identity texture transform."""
        self.set_texture_transform(None)

    def _set_matrix_cached(self, name: str, matrix: Any, program: Optional[int] = None) -> None:
        """Set a mat4 uniform, skipping the call when its bytes are unchanged.

        For matrices that repeat across many draws in a frame this removes a per-draw call.
        """
        key = np.ascontiguousarray(matrix, dtype='f').tobytes()
        self._set_uniform(name, key, program, _mat4_bytes)

    #: Draws held until the next change of state (:mod:`OpenGLContext.scenegraph.meshpool`); None unless a loop of draws is queueing them.
    drawQueue: Any = None

    def flushDraws(self) -> None:
        """Make the draws held, before the state they were queued in changes"""
        queue = self.drawQueue
        if queue is not None and queue.slots:
            queue.flush()

    def beginDrawQueue(self) -> None:
        """Hold the draws of pooled meshes, to make a run of them in one call, until :meth:`endDrawQueue`"""
        from OpenGLContext.scenegraph.meshpool import DrawQueue
        if self.drawQueue is None:
            self.drawQueue = DrawQueue(self._drawPooled)

    def endDrawQueue(self) -> None:
        """Make the draws held, and draw each of the following at once"""
        queue = self.drawQueue
        if queue is not None:
            queue.flush()
            self.drawQueue = None

    @staticmethod
    def _drawPooled(pool: Any, slots: Any, primitive: int) -> None:
        pool.draw(slots, primitive)

    def _uniform_unchanged(self, program: Optional[int], name: str, value: Any) -> bool:
        """True if ``value`` equals the last value uploaded for this uniform."""
        if program is None:
            program = self.program
        pc = self._uniform_value_cache.get(program)
        if pc is None:
            pc = self._uniform_value_cache[program] = {}
        if name in pc and pc[name] == value:
            return True
        pc[name] = value
        queue = self.drawQueue
        if queue is not None and queue.slots:
            queue.flush()
        return False

    def _set_uniform(self, name: str, value: Any, program: Optional[int],
                     upload: Upload) -> None:
        """Shared scalar/vector uniform upload.

        Skips when the value is unchanged from the last upload for this program,
        resolves the location, then hands off to the type-specific ``upload(loc,
        value)``. ``value`` must already be normalized (int/float/float-tuple) so
        the change-cache key is canonical.
        """
        if self._uniform_unchanged(program, name, value):
            return
        # How the uniform reaches the GL, for uploading its value to another program
        # (:meth:`_copy_uniforms`); a program made without ``__init__`` has none yet.
        self.__dict__.setdefault('_uploaders', {})[name] = upload
        loc = self._get_location(name, program)
        if loc != -1:
            upload(loc, value)

    def _copy_uniforms(self, source: Optional[int], target: int) -> None:
        """Give ``target``, which must be the program bound, the values set on ``source``

        What a program was given through the uniform cache and holds a different
        value for is uploaded; matrices and other uniforms a draw sets itself
        are left to the draw.
        """
        held = self._uniform_value_cache.get(source)
        if not held:
            return
        for name, value in tuple(held.items()):
            upload = self.__dict__.get('_uploaders', {}).get(name)
            if upload is not None:
                self._set_uniform(name, value, target, upload)

    def _set_uniform1i(self, name: str, value: int, program: Optional[int] = None) -> None:
        value = int(value)
        # Most calls repeat the last value, which the cache answers in one call.
        held = self._uniform_value_cache.get(self.program if program is None else program)
        if held is not None and held.get(name, _NOT_SET) == value:
            return
        self._set_uniform(name, value, program, self.setters.int)

    def _set_uniform1f(self, name: str, value: float, program: Optional[int] = None) -> None:
        value = float(value)
        held = self._uniform_value_cache.get(self.program if program is None else program)
        if held is not None and held.get(name, _NOT_SET) == value:
            return
        self._set_uniform(name, value, program, self.setters.float)

    def _set_uniform2f(self, name: str, value: Vec2,
                       program: Optional[int] = None) -> None:
        self._set_uniform(name, _as_floats(value), program, self.setters.vec2)

    def _set_uniform3f(self, name: str, value: Vec3, program: Optional[int] = None) -> None:
        self._set_uniform(name, _as_floats(value), program, self.setters.vec3)

    def _set_uniform4f(self, name: str, value: Vec4, program: Optional[int] = None) -> None:
        self._set_uniform(name, _as_floats(value), program, self.setters.vec4)


#: What the uniform cache answers for a uniform no draw has set.
_NOT_SET = object()

#: The longest dash pattern the wide-line program takes.
MAX_DASHES = 8

#: The planes one draw is clipped by: the clip distances every GL implementation has.
MAX_CLIP_PLANES = blocks.MAX_CLIP_PLANES



class ShaderRenderMode:
    """Render mode flag indicating shader-based rendering is active.

    Geometry nodes can check mode.shader_mode to determine whether
    to use shader-based or legacy rendering.
    """
    shader_mode: bool = True
    shader_program: Optional[VRML97ShaderProgram] = None

    def __init__(self, base_mode: Any, shader_program: VRML97ShaderProgram) -> None:
        """Wrap a base render mode with shader capabilities.

        Args:
            base_mode: The underlying render mode (from flatcompat)
            shader_program: VRML97ShaderProgram instance
        """
        self._base_mode = base_mode
        self.shader_program = shader_program

    def __getattr__(self, name: str) -> Any:
        """Delegate to base mode for any attributes we don't override."""
        return getattr(self._base_mode, name)


#: The programs, per GL context, compiled on the first frame that asks.
_shader_programs: dict[Optional[contextresources.ContextKey], VRML97ShaderProgram] = {}

#: The identifier a cache keys on.  One implementation, in the module that owns
#: the subject; this name is where the passes look for it.
gl_context_key = contextresources.context_key


def get_shader_program() -> VRML97ShaderProgram:
    """The VRML97 shader programs for the context that is current.

    Per context, not per process: a program is a *name* the context that
    created it issued, and it means nothing in another one.  A second window
    handed the first one's programs draws through names its driver never
    issued -- GL_INVALID_VALUE from glUseProgram where the caller is lucky, and
    some other object's name where it is not.

    A mapping rather than one slot, because a program holding two windows draws
    both of them: one slot belongs to whichever drew last, so every frame of
    every context misses and recompiles six programs. Compiling is the cost of
    the first frame *in a context*, which is where a shader compile belongs.

    The same keying as the text renderers (``shadertext``) and the shadow
    capabilities (``shadowcaps``), for the same reason.
    """
    context = gl_context_key()
    program = _shader_programs.get(context)
    if program is None:
        program = _shader_programs[context] = VRML97ShaderProgram()
    return program


@contextresources.on_context_lost
def drop_shader_programs() -> None:
    """Forget the programs belonging to the current GL context.

    Keying alone leaves them reachable by the next context the driver gives the
    same address to; letting go as the context dies is what makes the key
    trustworthy.
    """
    _shader_programs.pop(gl_context_key(), None)


#: The radius a light of radius 0 is given, so the shader, for which 0 is
#: unbounded, lights nothing with it.
_NO_REACH = 1e-6


def _eye_radius(light_node: Any, modelview_matrix: Optional[Matrix4]) -> float:
    """A light's radius carried into eye space by its modelview's largest scale

    0, which the shader reads as unbounded, for a light with an infinite
    radius or none.
    """
    radius = float(getattr(light_node, 'radius', float('inf')))
    if not np.isfinite(radius):
        return 0.0
    radius = max(radius, _NO_REACH)
    if modelview_matrix is None:
        return radius
    rows = np.asarray(modelview_matrix, dtype='d')[:3, :3].tolist()
    return radius * max(math.sqrt(x * x + y * y + z * z) for x, y, z in rows)


#: The least a glTF light's attenuation divides by: KHR_lights_punctual falls
#: off inverse-square with no floor, and this keeps the division finite.
GLTF_ATTENUATION_FLOOR = 1e-4


def _attenuation_floor(light_node: Any) -> float:
    """The least `light_node`'s attenuation divides by: X3D's 1, a glTF light's
    :data:`GLTF_ATTENUATION_FLOOR`, or the floor a node made for a glowing shape
    carries (:mod:`~OpenGLContext.passes.glowlights`)"""
    carried = getattr(light_node, '_attenuation_floor', None)
    if carried is not None:
        return float(carried)
    return GLTF_ATTENUATION_FLOOR if hasattr(light_node, '_gltf_range') else 1.0


def _ambient_intensity(light_node: Any) -> float:
    """`light_node`'s ambientIntensity; 0 for a glTF light, which has none"""
    if hasattr(light_node, '_gltf_range'):
        return 0.0
    return float(getattr(light_node, 'ambientIntensity', 0.0) or 0.0)


def configure_light_from_node(
    shader_program: VRML97ShaderProgram,
    index: int,
    light_node: Any,
    modelview_matrix: Optional[Matrix4] = None,
    program: Optional[int] = None
) -> None:
    """Configure shader light from a VRML97 Light node.

    Args:
        shader_program: VRML97ShaderProgram instance
        index: Light index (0 to MAX_LIGHTS-1)
        light_node: A VRML97 Light node (DirectionalLight, PointLight, SpotLight)
        modelview_matrix: Modelview matrix to transform light position/direction to eye space.
                         This is required to match fixed-function OpenGL behavior where
                         glLightfv transforms the light by the current modelview matrix.
        program: Shader program to set uniforms on (defaults to main lit program)
    """
    from OpenGLContext.scenegraph import light as light_module

    if not light_node.on:
        shader_program.set_light(index, light_type='off', program=program)
        return

    # Get light color and intensity
    color = tuple(light_node.color)
    intensity = float(light_node.intensity)

    def transform_direction(direction: Vec3) -> Vec3:
        """Transform direction vector by modelview matrix (ignoring translation)."""
        if modelview_matrix is None:
            return direction
        # For directions, use only the upper 3x3 rotation/scale part
        # Note: OpenGLContext matrices are row-major (row vectors), so use d @ M
        d = np.array([direction[0], direction[1], direction[2]], dtype=np.float32)
        mv3 = modelview_matrix[:3, :3]
        transformed = d @ mv3
        # Normalize the result
        length = np.sqrt(np.sum(transformed * transformed))
        if length > 0:
            transformed = transformed / length
        return (float(transformed[0]), float(transformed[1]),
                float(transformed[2]))

    def transform_position(position: Vec3) -> Vec4:
        """Transform position by modelview matrix."""
        if modelview_matrix is None:
            return (float(position[0]), float(position[1]),
                    float(position[2]), 1.0)
        # For positions, use full 4x4 transform
        # Note: OpenGLContext matrices are row-major (row vectors), so use p @ M
        p = np.array([position[0], position[1], position[2], 1.0], dtype=np.float32)
        transformed = p @ modelview_matrix
        # Return as (x, y, z, 1.0) - w=1 for positional light
        return (float(transformed[0]), float(transformed[1]), float(transformed[2]), 1.0)

    # A directional or spot light aimed nowhere lights nothing: X3D's
    # spot and diffuse terms are zero for it, and the shader cannot normalise it.
    aimed = getattr(light_node, 'direction', None)
    if (isinstance(light_node, (light_module.DirectionalLight, light_module.SpotLight))
            and aimed is not None and not np.any(np.asarray(aimed, dtype=np.float64))):
        shader_program.set_light(index, light_type='off', program=program)
        return

    # Determine light type and parameters
    if isinstance(light_node, light_module.DirectionalLight):
        # Directional light - direction is constant
        # VRML direction is where light points (e.g., (0,-1,0) means pointing down)
        # Pass to shader as-is; shader will negate to get direction toward light
        orig_direction = tuple(light_node.direction)
        direction = transform_direction(orig_direction)
        shader_program.set_light(
            index,
            light_type='directional',
            color=color,
            direction=direction,
            intensity=intensity,
            ambient_intensity=_ambient_intensity(light_node),
            program=program,
        )

    elif isinstance(light_node, light_module.SpotLight):
        # Spot light - has position, direction, and cone angles
        position = transform_position(tuple(light_node.location))
        direction = transform_direction(tuple(light_node.direction))
        attenuation = tuple(light_node.attenuation)

        # VRML97 uses cutOffAngle and beamWidth in radians
        cutoff_angle = float(light_node.cutOffAngle)
        beam_width = float(getattr(light_node, 'beamWidth', cutoff_angle))

        shader_program.set_light(
            index,
            light_type='spot',
            color=color,
            position=position,
            direction=direction,
            attenuation=attenuation,
            intensity=intensity,
            beam_width=beam_width,
            cutoff_angle=cutoff_angle,
            light_range=float(getattr(light_node, '_gltf_range', 0.0)),
            light_radius=_eye_radius(light_node, modelview_matrix),
            attenuation_floor=_attenuation_floor(light_node),
            ambient_intensity=_ambient_intensity(light_node),
            facing=bool(getattr(light_node, '_facing', False)),
            program=program,
        )

    elif isinstance(light_node, light_module.PointLight):
        # Point light - has position and attenuation
        position = transform_position(tuple(light_node.location))
        attenuation = tuple(light_node.attenuation)

        shader_program.set_light(
            index,
            light_type='point',
            color=color,
            position=position,
            attenuation=attenuation,
            intensity=intensity,
            light_range=float(getattr(light_node, '_gltf_range', 0.0)),
            light_radius=_eye_radius(light_node, modelview_matrix),
            attenuation_floor=_attenuation_floor(light_node),
            ambient_intensity=_ambient_intensity(light_node),
            program=program,
        )

    else:
        # Unknown light type - treat as directional
        direction = getattr(light_node, 'direction', (0.0, 0.0, -1.0))
        direction = transform_direction((direction[0], direction[1], direction[2]))
        shader_program.set_light(
            index,
            light_type='directional',
            color=color,
            direction=direction,
            intensity=intensity,
            program=program,
        )


def appearance_solid_color(appearance: Any, x3d: bool = False) -> Color4:
    """The one colour an appearance draws geometry that carries no colour of
    its own -- a line, an unlit point cloud.

    Under X3D's rules (`x3d`) the material's emissive colour, as 19775-1
    gives it for lines and points. Under the engine's, a material that emits
    takes its emissive colour, because that is what an unlit surface of it
    looks like, and anything else its base/diffuse colour. White where there
    is no material at all, which is what a caller who gave the geometry no
    appearance is asking for.
    """
    material = getattr(appearance, 'material', None) if appearance else None
    if material is None:
        return (1.0, 1.0, 1.0, 1.0)
    alpha = 1.0 - float(getattr(material, 'transparency', 0.0) or 0.0)
    emissive = getattr(material, 'emissiveColor', None)
    if emissive is not None and (x3d or any(float(part) > 0.0 for part in emissive)):
        return (float(emissive[0]), float(emissive[1]), float(emissive[2]),
                alpha)
    base = getattr(material, 'baseColor', None)
    if base is None:
        base = getattr(material, 'diffuseColor', None)
    if base is None:
        return (1.0, 1.0, 1.0, alpha)
    return (float(base[0]), float(base[1]), float(base[2]), alpha)


def configure_material_from_node(
    shader_program: VRML97ShaderProgram,
    material_node: Optional[Any]
) -> None:
    """Configure shader material from a VRML97 Material node.

    Args:
        shader_program: VRML97ShaderProgram instance
        material_node: A VRML97 Material node
    """
    if material_node is None:
        shader_program.set_default_material()
        return
    from vrml.x3d import nodes as x3dnodes  # noqa: PLC0415 kept with its use
    if isinstance(material_node, x3dnodes.UnlitMaterial):
        shader_program.set_unlit_material(tuple(material_node.emissiveColor),
                                          float(material_node.transparency))
        return

    from OpenGLContext.scenegraph.material_fields import read_material_fields
    f = read_material_fields(material_node)   # shared raw read

    shader_program.set_material(
        diffuse=f.diffuseColor,
        specular=f.specularColor,
        emissive=f.emissiveColor,
        ambient_intensity=f.ambientIntensity,
        shininess=f.shininess,
        transparency=f.transparency,
    )
