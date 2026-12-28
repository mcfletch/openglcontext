"""A frame's shadow maps on OpenGL: the depth passes and what the lit programs read.

:class:`Shadows` is held by the pass as ``shadows``. Its planner
(:class:`~OpenGLContext.passes.shadowplan.ShadowPlanner`) says which lights cast, which
casters each map takes and which maps are to be drawn again; :meth:`Shadows.render`
draws those into the maps (:class:`~OpenGLContext.passes.shadowpool.ShadowMaps`), and
:meth:`Shadows.bind` sets the maps and their matrices on the programs for each view. The
depth pass draws geometry through the pass with ``mode.matrix``, ``mode.projection`` and
``mode.shadow_pass`` set, so it covers every geometry node type. See docs/shadows.rst.
"""
from __future__ import annotations

import contextlib
import dataclasses
import itertools
import logging
from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING, Any, Optional, cast

import numpy as np

from OpenGLContext.render import immediate
from OpenGLContext.render.device import CullMode, DepthState
from OpenGLContext import renderoptions
from OpenGLContext.scenegraph import light as light_module
from OpenGLContext.passes import depthruns, shadowmath
from OpenGLContext.passes.shadowmath import (
    SHADOW_MIN_RESOLUTION, SHADOW_POLYGON_OFFSET_FACTOR, SHADOW_POLYGON_OFFSET_UNITS, light_depth_bias,
    shadow_intensity,
)
from OpenGLContext.passes.shadowcaps import ShadowCapabilities
from OpenGLContext.passes.shadowplan import ShadowPlanner, spot_shadow_kind
from OpenGLContext.passes.shadowpool import ShadowMaps

if TYPE_CHECKING:
    from OpenGLContext.passes.shadowmixin import ShadowMapMixin

log = logging.getLogger(__name__)

__all__ = ('Shadows', 'SHADOW_NORMAL_OFFSET')

# Shadow depth-pass acne controls, named rather than scattered as literals.
# Polygon offset is the single *primary* control; the receiver shader adds a
# small constant depth bias plus a normal offset as secondary.  Nothing culls
# front faces on top of these: a third control pushing the same way over-biases
# into peter-panning and drops shadows from open, single-sided casters, and the
# per-geometry ``solid`` handling the nodes already do covers the same ground.
SHADOW_NORMAL_OFFSET = 0.02    # receiver normal offset, world units (shader)
#: PCSS penumbra scale (relative light size); larger is softer.
LIGHT_SIZE = 0.02


class _JointClaims:
    """The palette ranges a frame's figures hold, claimed from the frame's casters once however many views draw them.

    A figure with no pose to draw has no range, and a group holding one is drawn unskinned; the claim of
    the others is still taken, so a view of posed figures is not drawn in the rest pose because the crowd
    it was cut from also holds a figure that is not posed.
    """

    def __init__(self) -> None:
        self._bases: dict[Any, Optional[int]] = {}
        #: Each group's joint base for every one of its members in an array, by group; the key holds the group.
        self._members: dict[Any, Optional[np.ndarray]] = {}
        #: The bases of each group claimed from, by group; the key holds the group.
        self._claimed: dict[Any, Optional[dict[Any, int]]] = {}

    def bases_of(self, mode: Any, group: Any) -> Optional[dict[Any, int]]:
        """The joint base of each figure of ``group`` by geometry, or None if one of them has none."""
        owner = group.master if group.master is not None else group
        if owner in self._claimed:
            claimed = self._claimed[owner]
        else:
            claimed = self._claimed[owner] = self._claim(mode, owner)
        if claimed is not None or owner is group:
            return claimed
        bases: dict[Any, int] = {}
        for record in group.members:
            geometry = record[5].geometry
            base = self._bases[geometry]
            if base is None:
                return None
            bases[geometry] = base
        return bases

    def instance_bases(self, group: Any, bases: dict[Any, int]) -> np.ndarray:
        """The joint base of every instance of ``group``, in draw order, where ``bases`` is what :meth:`bases_of`
        answered for it.

        A group cut from another's takes its rows of the array made once for the other.
        """
        from OpenGLContext.passes.instancing import group_has_sets, instance_counts, member_joint_bases
        master = group.master
        if master is not None and group.rows is not None and not group_has_sets(master):
            if master not in self._members:
                owner_bases = self._claimed.get(master)
                self._members[master] = None if owner_bases is None else np.fromiter(
                    (owner_bases[record[5].geometry] for record in master.members), dtype=np.int64,
                    count=len(master.members))
            held = self._members[master]
            if held is not None:
                return cast('np.ndarray', held[group.rows])
        return np.asarray(member_joint_bases(bases, group.members, instance_counts(group.members)), dtype=np.int64)

    def _claim(self, mode: Any, owner: Any) -> Optional[dict[Any, int]]:
        """Claim every figure of ``owner`` not claimed yet and write their poses into the palette in one call."""
        from OpenGLContext.scenegraph import skinning
        pending: list = []
        for record in owner.members:
            geometry = record[5].geometry
            if geometry in self._bases:
                continue
            claimed = geometry.skin_claim(mode)
            if claimed is None:
                self._bases[geometry] = None
                continue
            base, matrices = claimed
            self._bases[geometry] = base
            if matrices is not None:
                pending.append((base, matrices))
        if pending:
            palette = skinning.palette_for(mode)
            if palette is not None:
                palette.write_runs(pending)
        found: dict[Any, int] = {}
        for record in owner.members:
            geometry = record[5].geometry
            base = self._bases[geometry]
            if base is None:
                return None
            found[geometry] = base
        return found


class Shadows:
    """The shadow maps of one pass."""

    #: The frame's per-light shadow bindings, built by :meth:`render` and dropped with the maps they refer to.
    bindings: Optional[list[dict]] = None
    #: How many casting lights draw into the shared depth array this frame at most.
    _array_lights: int = 0
    # Depth-pass instance grouping, cached across frames + lights. The
    # group/single partition depends only on the caster set (geometry keys), so a
    # static scene reuses it every frame, and two directional lights that cull to
    # the same occluder set share one build. Keyed on the caster signature (a moved
    # caster invalidates) and the occluder set's path identities (a change in which
    # casters a light sees invalidates). Bounded to a handful of entries.
    _depth_grouping_cache: Optional[dict] = None
    #: The grouping of the frame's casters, kept while the shapes and their states are the same.
    _depth_group_memo: Optional[Any] = None
    #: The frame's casters, what their grouping was made for, the grouping's groups and where each record is in them.
    _depth_pool_index: Optional[tuple[list, tuple, list, dict[int, tuple[int, int]]]] = None
    #: The palette ranges the frame's figures were claimed into: see :meth:`_jointBases` and :meth:`jointClaims`.
    _depth_bases: Optional['_JointClaims'] = None
    #: Whether a point light's instanced casters are drawn into the six faces of its cube at once; None until asked.
    _layered_cubes: Optional[bool] = None

    def __init__(self, owner: "ShadowMapMixin") -> None:
        #: The pass whose frames these maps shadow.
        self.owner: Any = owner
        #: Which lights, casters and maps.
        self.planner = ShadowPlanner(owner)
        #: The depth textures.
        self.maps = ShadowMaps(owner)

    def release(self) -> None:
        """Release every depth texture and forget what they held, with the owning context current. Idempotent."""
        self.maps.release()
        self.bindings = None
        self.planner.forget()
        # The grouping holds render records for the outgoing scene.
        self._depth_grouping_cache = None

    @contextlib.contextmanager
    def captureShadowMaps(self) -> Iterator[None]:
        """Draw and read spot maps and directional cascades in a depth array of the captures' own until the block ends

        A capture fits the cascades about the points it is drawn from and the frame fits them to its camera, so with an
        array for each, neither draws over what the other holds, and each map is drawn again only where what it shows
        changed. The frame's array and shadow bindings are back in force as the block ends. Point lights' cube maps do
        not depend on the camera and are the same for both.
        """
        held = self.bindings
        with self.maps.capturing() as disposed:
            try:
                yield
            finally:
                # Maps disposed of inside the block are not put back.
                if not disposed():
                    self.bindings = held

    def render(self, toRender: list) -> None:
        """Render depth maps for all shadow-casting lights this frame.

        ``toRender`` is the active view's draw list, which the directional
        cascades are fitted to. Whether there is anything to cast is a question
        about the whole scene, not about that view: a view looking at the sky
        still leaves every other view its shadows, and a caster behind the
        camera still casts into it. Where the active view holds no caster the
        cascades are fitted to the whole caster pool.
        """
        owner, planner = self.owner, self.planner
        self.bindings = []
        self._beginDepthFrame()
        planner.ageMemos()
        if not owner.use_shadows:
            return
        shader = owner.shader_program
        if shader is None or shader.program is None:
            return
        # Let geometry opt out of casting shadows (``node.castShadow = False``) — dense
        # alpha foliage (grass) is expensive to render into every cascade for little
        # visual gain. This keeps the opted-out geometry out of the cascade fit /
        # camera-visible occluder set; the planner's caster pool excludes it too.
        toRender, occluder_points = planner.visibleCasters(toRender)

        caps = planner.caps = self.maps.capabilities()
        self._applyPerLightShadowSettings()
        shader.use(lit=True)
        # Assign the shadow samplers to distinct units up front: even unused they
        # are active samplers, and leaving the 2D-array/cube samplers aliasing
        # unit 0 (a 2D target) is an illegal draw in the depth pass.
        shader.init_shadow_samplers()
        shader.set_shadow_count(0)  # don't sample stale maps during the depth pass

        camera_view = np.asarray(owner.getModelView(), dtype='d')
        camera_proj = np.asarray(owner.projection, dtype='d')
        # The cascades are fitted to the camera-visible geometry (resolution follows what
        # you can see)...
        # ...but the caster POOL must not be limited to the camera frustum: an
        # object behind the camera can still cast a shadow onto visible geometry
        # (walk forward past a column and its shadow must not pop out). Refresh the
        # full renderable set + its camera-independent world geometry (reusing last
        # frame's when nothing moved); each light's cull then keeps only the
        # casters in its frustum.
        planner.refresh()
        if occluder_points is None:
            occluder_points = planner._caster_points_raw
        if occluder_points is None:
            return      # nothing in the scene offers a bound to cast from
        # Spot/point near-far must bound the whole caster pool, not the
        # camera-visible subset: fitting them to occluder_points let a caster
        # outside the camera frustum fall past the near/far planes, so its shadow
        # popped as the camera moved. Fall back to the camera-visible points only
        # if the scene has no bounding volumes at all.
        if planner.points is None:
            planner.points = occluder_points

        max_slots = min(caps.max_shadow_lights(), shader.MAX_SHADOW_LIGHTS)
        needed, self._array_lights = planner.arrayUse(max_slots, shader.MAX_CASCADES)
        self.maps.reserveLayers(needed)
        # A light zones confine to their shapes has no shadow to draw while
        # none of those shapes is in view.
        zoned = getattr(owner, 'zoneLightSeen', None)
        frusta = planner.shadowFrusta() if zoned is not None else None
        slot = 0
        # Each map's pass puts the framebuffer and viewport it found back from the
        # state cache's memo, so the batch asks the driver for nothing per cascade
        # or cube face.
        for light_index, path in planner.shadowCasters():
            light_node = path[-1]
            if slot >= max_slots:
                break
            if frusta is not None and zoned is not None \
                    and not zoned(light_node, frusta):
                continue
            binding = self._renderLight(
                path, light_node, slot, light_index,
                camera_view, camera_proj, occluder_points,
            )
            if binding is not None:
                binding['path'] = path
                binding['intensity'] = shadow_intensity(light_node)
                self.bindings.append(binding)
                slot += 1

    def _applyPerLightShadowSettings(self) -> None:
        """Give the maps the resolution the casting lights ask for.

        Applied only before the maps are first allocated, so honouring the field
        never triggers a mid-frame texture realloc; a later resolution change is
        ignored until the maps are released. Each light's ``shadowBias`` is read
        where its own map is built instead, since it converts against that map's
        projection.
        """
        owner = self.owner
        resolution = self.planner.mapResolution(owner.shadow_resolution)
        if resolution is not None and self.maps.unallocated:
            owner.shadow_resolution = resolution
            owner.shadow_cube_resolution = max(SHADOW_MIN_RESOLUTION, resolution // 2)

    # -- light dispatch ----------------------------------------------------
    def _renderLight(self, path: Any, light_node: Any, slot: int, light_index: int,
                     camera_view: np.ndarray, camera_proj: np.ndarray,
                     occluder_points: np.ndarray) -> Optional[dict]:
        # Spot/point fit their near-far to the full caster pool (planner.points);
        # only the directional cascades still follow the camera-visible
        # occluder_points.
        caps = self.planner.caps
        if isinstance(light_node, light_module.SpotLight):
            cutoff = float(getattr(light_node, 'cutOffAngle', 0.785))
            if spot_shadow_kind(cutoff, caps) == 'point':
                return self._renderPoint(path, light_node, slot, light_index)
            return self._renderSpot(path, light_node, slot, light_index)
        if isinstance(light_node, light_module.DirectionalLight):
            return self._renderDirectional(path, light_node, slot, light_index,
                                           camera_view, camera_proj, occluder_points)
        if isinstance(light_node, light_module.PointLight):
            return self._renderPoint(path, light_node, slot, light_index)
        return None

    def _renderSpot(self, path: Any, light_node: Any, slot: int,
                    light_index: int) -> Optional[dict]:
        plan = self.planner.spotPlan(path, light_node)
        if plan is None:
            return None
        owner = self.owner
        smap = self.maps.shared()
        layer = slot * owner.shader_program.MAX_CASCADES
        key = (smap.texture, layer)
        if not self.planner.depthMapFresh(light_node, plan.drawn_from, key, plan.state):
            # What a directional light left in the layer is gone.
            self.planner.forgetLayer(key)
            whole = self._clearsWholeArray(smap)
            bind = smap.keep_layer if whole else smap.bind_layer
            if not bind(layer, owner.shadow_resolution, self.maps.layers()):
                return None
            try:
                if plan.casters:
                    self._renderDepth(plan.casters, plan.view.astype('f'), plan.proj.astype('f'))
            finally:
                smap.unbind()
            self.planner.markDepthRendered(light_node, plan.drawn_from, key, plan.state)
        return {'kind': 'spot', 'slot': slot, 'light_index': light_index,
                'light': (plan.view, plan.proj),
                'bias': shadowmath.depth_bias_terms(
                    plan.proj, light_depth_bias(light_node), owner.shadow_resolution)}

    def _renderDirectional(self, path: Any, light_node: Any, slot: int,
                           light_index: int, camera_view: np.ndarray,
                           camera_proj: np.ndarray,
                           occluder_points: np.ndarray) -> Optional[dict]:
        owner, planner = self.owner, self.planner
        most = owner.shader_program.MAX_CASCADES
        smap = self.maps.shared()
        base_layer = slot * most
        plan = planner.directionalPlan(path, light_node, slot, camera_view, camera_proj,
                                       occluder_points, smap.texture, most, self.maps.layers())
        if plan is None or isinstance(plan, dict):
            return plan
        resolution = owner.shadow_resolution
                # The occluder set is partitioned into instanced groups + singles once and used for every
        # cascade that draws all of it; it is made when one does.
        grouping = None
        try:
            whole = len(plan.jobs) == len(plan.cascades) and self._clearsWholeArray(smap)
            for job in plan.jobs:
                bind = smap.keep_layer if whole else smap.bind_layer
                if not bind(base_layer + job.cascade, resolution, self.maps.layers()):
                    return None
                if len(job.casters) == len(plan.occluders):
                    if grouping is None:
                        grouping = self._depthGrouping(plan.occluders)
                    casters, parts = plan.occluders, grouping
                else:
                    casters, parts = job.casters, self._depthGrouping(job.casters)
                self._renderDepth(casters, job.view, job.proj, grouping=parts)
                planner.markDepthRendered(light_node, job.drawn_from, (smap.texture, base_layer + job.cascade),
                                          job.state)
        finally:
            smap.unbind()
        if plan.interval > 1:
            planner.keepCascades(slot, plan.direction, smap.texture, plan.cascades)
        # Each cascade fits its own box, so a world bias is a different share of each one's depth range.
        texel_bias = light_depth_bias(light_node)
        binding = {'kind': 'directional', 'slot': slot, 'light_index': light_index,
                   'lights': [(view, proj) for view, proj, _far, _reused in plan.cascades],
                   'splits': [far for _view, _proj, far, _reused in plan.cascades],
                   'biases': [shadowmath.depth_bias_terms(proj, texel_bias, resolution)
                              for _view, proj, _far, _reused in plan.cascades],
                   'fade': plan.fade}
        if plan.memo_key is not None:
            planner.remember((smap.texture, base_layer), plan.memo_key, binding)
        return binding

    def _clearsWholeArray(self, smap: Any) -> bool:
        """Whether the light about to draw owns the whole depth array and has cleared it in one call

        The only light drawing into the array has every layer it holds to draw, so the layers clear together.
        What other lights or earlier frames left in the array is gone, and the planner is told to forget it.
        False where another light shares the array or the driver clears one layer at a time; the
        caller then clears each layer as it draws it.
        """
        caps = self.planner.caps
        if self._array_lights != 1 or caps is None or not caps.has_layered_clear:
            return False
        if not smap.clear_all(self.owner.shadow_resolution, self.maps.layers()):
            return False
        self.planner.forget(smap.texture)
        return True

    def _renderPoint(self, path: Any, light_node: Any, slot: int, light_index: int) -> Optional[dict]:
        caps = self.planner.caps
        if not (caps and caps.has_cube_shadow):
            return None
        plan = self.planner.pointPlan(path, light_node)
        if plan is None:
            return None
        owner = self.owner
        cube_array = bool(owner.shader_program.shadow_cube_array)
        smap = self.maps.cubeArray() if cube_array else self.maps.cube(slot)
        proj = shadowmath.cube_projection(plan.near, plan.far)
        key = (smap.texture, slot)
        # A cache hit means no caster left any face's frustum, so every face still holds what it was cleared to
        # or drawn with.
        if not self.planner.depthMapFresh(light_node, plan.drawn_from, key, plan.state):
            if self._renderCubeFaces(smap, plan.pos, proj, slot, cube_array, plan.reach,
                                     None if plan.state is None else plan.state.records,
                                     ignores=getattr(light_node, '_shadow_ignores', frozenset()),
                                     through_glass=bool(getattr(light_node, '_shadow_through_glass', False))) is None:
                return None
            self.planner.markDepthRendered(light_node, plan.drawn_from, key, plan.state)
        # Cube-array slots share one texture (bound once in bind);
        # the fallback binds this slot's own cube map.
        return {'kind': 'point', 'slot': slot, 'light_index': light_index,
                'texture': None if cube_array else smap.texture,
                'light_pos': tuple(float(x) for x in plan.pos),
                'near': plan.near, 'far': plan.far,
                'source': float(getattr(light_node, '_source_radius', 0.0)),
                'bias': shadowmath.depth_bias_terms(
                    proj, light_depth_bias(light_node), owner.shadow_cube_resolution)}

    def bind(self, fitted: bool = True) -> None:
        """Bind rendered shadow maps onto every shadow-receiving program.

        Call after the lights are set, once per view drawn. The maps are the
        same for every view; what is set per view is how the view's eye space
        reaches each light's clip space, composed here from the camera the pass
        is looking through. ``fitted`` says whether that camera is the one the
        directional cascades were fitted to: a view that is not chooses each
        fragment's cascade by which map holds it, since the split distances are
        measured along the fitted camera.

        The lit program *and* the vertex-colour program both sample shadows,
        so their uniforms are set in turn; the depth textures are shared GL
        state and bind only once.
        """
        shader = self.owner.shader_program
        if shader is None or shader.program is None:
            return
        bindings = self.bindings or []
        caps = self.planner.caps
        camera_view = np.asarray(self.owner.getModelView(), dtype='d')
        eye_to_world = np.linalg.inv(camera_view).astype('f')
        # Shared depth array (spot + CSM) and, when packed, the point cube-array
        # are GL texture state -> bind once for the whole frame.
        if self.maps.array is not None:
            shader.bind_shadow_array(self.maps.array.texture)
        if shader.shadow_cube_array and self.maps.cube_array is not None:
            shader.bind_cube_array(self.maps.cube_array.texture)
        soft = self.owner.shadow_soft
        source_reads = renderoptions.option_integer(self.owner, 'shadowing.sourceReads') if bindings else 0
        for prog in shader.shadow_receiver_programs():
            shader._shadow_program = prog
            shader._bind_program(prog)
            shader.init_shadow_samplers()
            if not bindings:
                shader.set_shadow_count(0)
                continue
            shader.set_shadow_params(
                resolution=self.owner.shadow_resolution,
                normal_offset=SHADOW_NORMAL_OFFSET,
                soft=soft,
                gather=bool(caps and caps.has_texture_gather),
                light_size=LIGHT_SIZE,
                source_reads=source_reads,
                eye_to_world=eye_to_world,
                cascade_by_fit=not fitted,
            )
            for b, (light_slot, lit) in zip(bindings, self._shadowLightSlots(bindings), strict=True):
                shader.set_shadow_intensity(b['slot'], b.get('intensity', 1.0) if lit else 0.0)
                if b['kind'] == 'spot':
                    shader.bind_spot_slot(
                        b['slot'], light_slot,
                        shadowmath.shadow_matrix_eye(camera_view, *b['light']),
                        b['bias'])
                elif b['kind'] == 'directional':
                    shader.bind_csm_slot(
                        b['slot'], light_slot,
                        [shadowmath.shadow_matrix_eye(camera_view, view, proj)
                         for view, proj in b['lights']],
                        b['splits'], b['biases'], b.get('fade'))
                elif b['kind'] == 'point':
                    shader.bind_cube_slot(b['slot'], light_slot, b['texture'],
                                          b['light_pos'], b['near'], b['far'],
                                          b['bias'], b.get('source', 0.0))
            shader.set_shadow_count(len(bindings))
        shader._shadow_program = None
        shader._bind_program(shader.program)

    def bindNoShadows(self) -> None:
        """Have every shadow-receiving program read no shadow map

        For a layer of a stack other than the one the maps were made for
        (:mod:`OpenGLContext.passes.layerpass`), whose lights are not the ones
        the maps' slots name.
        """
        shader = self.owner.shader_program
        if shader is None or shader.program is None:
            return
        for prog in shader.shadow_receiver_programs():
            shader._shadow_program = prog
            shader._bind_program(prog)
            shader.init_shadow_samplers()
            shader.set_shadow_count(0)
        shader._shadow_program = None
        shader._bind_program(shader.program)

    def _shadowLightSlots(self, bindings: Sequence[dict]) -> list[tuple[int, bool]]:
        """For each shadow map, the light slot the view bound its light to, and whether it did

        A view binds its lights in its own order, so a map's light is found by
        its path. A map whose light the view bound no slot for is given a slot
        no other map's light has, to be drawn with no strength.
        """
        bound = getattr(self.owner, 'boundPaths', None)
        if not bound:
            return [(b['light_index'], True) for b in bindings]
        found: list[Optional[int]] = []
        for b in bindings:
            path = b.get('path')
            found.append(next((n for n, each in enumerate(bound) if each is path), None))
        taken = {n for n in found if n is not None}
        spare = (n for n in itertools.count() if n not in taken)
        return [(n, True) if n is not None else (next(spare), False) for n in found]

    def _renderCubeFaces(self, smap: Any, pos: np.ndarray, proj: np.ndarray,
                         slot: int, cube_array: bool,
                         reach: Optional[tuple[np.ndarray, float]] = None,
                         pool: Optional[list] = None,
                         ignores: frozenset[Any] = frozenset(),
                         through_glass: bool = False) -> Optional[bool]:
        """Render (and clear) all six faces of a point light's cube depth map.

        ``reach`` is the light's position and radius where it has one: a caster wholly past the
        radius shadows nothing the light reaches and is left out of every face. ``pool`` is the
        casters inside it where they have been taken already, which each face is cut from; the frame's
        casters otherwise. ``ignores`` are shapes left out of every face: the glowing shape a light of
        ``lights.emissive`` sits inside (:mod:`~OpenGLContext.passes.glowlights`). With ``through_glass``
        a shape that lets light through (:func:`~OpenGLContext.passes.shadowmath.lets_light_through`) is
        left out too: a window's glass between a glowing panel and the room.

        Where the driver writes a layer from the vertex stage, the instanced casters of ``pool`` are drawn
        into all six faces at once (:meth:`_renderLayeredCube`); every other caster, and every caster where
        it does not, is drawn into each face that sees it.

        Returns True on success, None if a face bind failed (the caller then skips
        the light this frame).
        """
        if pool is not None and (ignores or through_glass):
            pool = self.planner.castingOnly(pool, ignores, through_glass)
        if pool is not None and self._layeredCubes():
            done = self._renderLayeredCube(smap, pos, proj, slot, cube_array, pool)
            if done is not False:
                return done
            self._layered_cubes = False   # the driver would not attach every face to one pass
        return self._renderEachFace(smap, pos, proj, slot, cube_array, reach, pool, ignores, through_glass)

    def _renderEachFace(self, smap: Any, pos: np.ndarray, proj: np.ndarray, slot: int, cube_array: bool,
                        reach: Optional[tuple[np.ndarray, float]], pool: Optional[list],
                        ignores: frozenset[Any] = frozenset(), through_glass: bool = False) -> Optional[bool]:
        """Clear each face of a cube map and draw into it the casters whose bounds meet its frustum; None where a face
        would not bind
        """
        try:
            for face in range(6):
                view = shadowmath.cube_face_view(pos, face)
                if not self._clearFace(smap, slot, face, cube_array):
                    return None
                if pool is not None:
                    occluders = self.planner.castersWithin(pool, view, proj)
                else:
                    occluders = self.planner.castersWithin(self.planner.casters or [], view, proj, reach)
                    if ignores or through_glass:
                        occluders = [record for record in occluders
                                     if self.planner.casts(record, ignores, through_glass)]
                if not occluders:
                    continue   # face cleared above; nothing to render into it
                self._renderDepth(occluders, view, proj)
        finally:
            smap.unbind()
        return True

    def _clearFace(self, smap: Any, slot: int, face: int, cube_array: bool) -> bool:
        """Begin the pass on one face of a cube map, which clears it; False where it will not bind.

        Every face is cleared to depth 1.0 each time the cube is drawn, even when no caster lies in its
        90-degree frustum. A receiver samples the cube by the light-to-fragment direction, which can land
        on any face, so a face left holding undefined depth (first frame, from glTexStorage with no write)
        or last frame's depth (a caster that has since left its frustum) gives phantom shadows that never clear.
        """
        if cube_array:
            return bool(smap.bind_face(slot, face, self.owner.shadow_cube_resolution))
        return bool(smap.bind_face(face, self.owner.shadow_cube_resolution))

    def _layeredCubes(self) -> bool:
        """Whether a point light's instanced casters are drawn into all six faces of its cube at once.

        Needs a vertex stage that writes the layer, and a depth program built for it. The ``shadowing.layeredCubes``
        option, or ``OPENGLCONTEXT_LAYERED_CUBE_SHADOWS``, turns it off.
        """
        if not renderoptions.option_flag(self.owner, 'shadowing.layeredCubes'):
            return False
        caps = self.planner.caps
        if self._layered_cubes is None:
            make = getattr(self.owner.shader_program, 'use_layered_depth', None)
            self._layered_cubes = bool(caps is not None and caps.has_vertex_layer and make is not None
                                       and make() is not None)
        return self._layered_cubes

    def _renderLayeredCube(self, smap: Any, pos: np.ndarray, proj: np.ndarray, slot: int, cube_array: bool,
                           pool: list) -> Optional[bool]:
        """Draw ``pool`` into a cube map: the casters that cannot be instanced into each face that sees them, then every
        group once for all six.

        False where the driver would not attach all six faces to one pass (the cube is cleared again by the
        caller's per-face render), None where a face would not bind.
        """
        groups, singles = self._depthGrouping(pool)
        if singles:
            # The singles' boxes are the pool's, cut to them.
            held = set(map(id, singles))
            chosen = np.flatnonzero(np.fromiter((id(record) in held for record in pool), dtype=bool, count=len(pool)))  # noqa: OGC131 pool holds the records while their ids are compared
            self.planner.keepBoxes(singles, self.planner.casterBoxes(pool).subset(chosen, len(pool)))
        views = np.stack([shadowmath.cube_face_view(pos, face) for face in range(6)])
        try:
            for face in range(6):
                if not self._clearFace(smap, slot, face, cube_array):
                    return None
                if singles:
                    occluders = self.planner.castersWithin(singles, views[face], proj)
                    if occluders:
                        self._renderDepth(occluders, views[face], proj, grouping=([], occluders))
            if not groups:
                return True
            if not smap.keep_layers(self.owner.shadow_cube_resolution):
                return False
            self._renderDepth([], np.eye(4, dtype='f'), proj, grouping=(groups, []),
                              layers=(views, slot * 6 if cube_array else 0))
        finally:
            smap.unbind()
        return True

    def _renderDepthGroups(self, groups: list, shader: Any, depth_prog: Any, light_view: np.ndarray,
                           layers: Optional[tuple[np.ndarray, int]] = None) -> None:
        """Write each of ``groups`` into the shadow map, one instanced draw apiece.

        With ``layers`` (the six face views of a cube and its first layer) each instance is drawn six times,
        once into each face, by the program that writes the layer.

        The depth program's instancing, wave, skinning and matrix uniforms are set once for the run, and
        skinning again only where one group is skinned and the next is not. The draws leave the program
        with instancing and skinning off, which the singles that follow read.
        """
        if not groups:
            return
        clip = getattr(self.owner, 'applyClipPlanes', None)
        skinning = getattr(shader, 'set_skinning', None)
        waving = getattr(shader, 'set_wave', None)
        from OpenGLContext.passes.instancing import draw_instanced_mesh
        skinned: Optional[bool] = None
        armed = False
        try:
            for group in groups:
                try:
                    if not armed:
                        if layers is None:
                            shader.use_depth()
                        else:
                            shader.use_layered_depth()
                        if clip is not None:
                            clip(shader, None, None)
                        # projectionMatrix is the light's; the modelview is each instance's own, read from its
                        # attributes.
                        shader.set_matrices(light_view, self.owner.projection, program=depth_prog)
                        if layers is not None:
                            shader.set_shadow_views(layers[0], layers[1], program=depth_prog)
                        shader.set_instancing(True, program=depth_prog)
                        if waving is not None:
                            # A batch is never water, and the wave of the last caster of the frame before is still set
                            # on the program.
                            waving(None, program=depth_prog)
                        armed, skinned = True, None
                    placed = self._placeDepthGroup(group, light_view)
                    if placed is None:
                        continue
                    wants = placed[2] is not None
                    if skinning is not None and wants != skinned:
                        skinning(0 if wants else None, program=depth_prog, instanced=True)
                        skinned = wants
                    draw_instanced_mesh(*placed[:2], [0] * len(placed[1]), joint_bases=placed[2],
                                        copies=0 if layers is None else 6)
                except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                    # What the failed draw left on the program is not known, so the next group sets it all again.
                    armed = False
                    self.owner.renderFailed('instanced shadow depth', group, err)
        finally:
            if armed:
                shader.set_instancing(False, program=depth_prog)
            if skinning is not None and skinned:
                # The uniform outlives the draws that set it, and the caster after them -- a batch of crates,
                # a single ground quad -- reads a per-instance joint base nothing has bound.
                skinning(None, program=depth_prog)

    def _placeDepthGroup(
        self, group: Any, light_view: np.ndarray
    ) -> Optional[tuple[Any, np.ndarray, Optional[np.ndarray]]]:
        """What drawing a whole InstanceGroup into the shadow map takes: its mesh, the members' modelviews and joint
        bases.

        The per-instance modelview is in LIGHT space (tmatrix * light_view), so the
        depth shader's instanced branch places each caster correctly. Ids and materials
        are irrelevant to a depth pass, so they pack 0.

        A skinned batch also carries the place each figure's joints start in the
        palette, and the depth program skins from it exactly as the colour one
        does: the shadow is of the pose the body is in, not of the pose it was
        built in. The joint bases are None for a group drawn unskinned, and the
        whole answer is None for a group of no instances.
        """
        from OpenGLContext.passes.instancing import group_world
        # The members' world matrices are stacked once for the group, which lasts while the casters stand still.
        modelviews = np.matmul(group_world(group), np.asarray(light_view, dtype='f'))
        if not len(modelviews):
            return None
        bases = self._jointBases(group)
        return (group.geometry.instanceGPU(self.owner), modelviews,
                None if bases is None else self.jointClaims().instance_bases(group, bases))

    def _beginDepthFrame(self) -> None:
        """Forget where the frame's figures read their joints: the next frame poses them again."""
        self._depth_bases = None

    def _jointBases(self, group: Any) -> Optional[dict[Any, int]]:
        """Where each member of a depth group reads its joints, or None where the group is drawn unskinned.

        Every view of a frame draws some of the same figures, so the palette ranges of all the casters a
        group was cut from are claimed and written once, and each view's group reads them. A figure that
        has no pose to draw makes only the groups it is a member of unskinned.
        """
        if getattr(group.geometry, 'skin_joints', None) is None:
            return None
        return self.jointClaims().bases_of(self.owner, group)

    def jointClaims(self) -> _JointClaims:
        """The palette ranges the frame's figures hold, claimed once for the colour pass and every shadow view"""
        claims = self._depth_bases
        if claims is None:
            claims = self._depth_bases = _JointClaims()
        return claims

    def _depthGrouping(self, toRender: list) -> tuple[list, list]:
        """Partition depth casters into instanced groups + singles.

        Returns ``(groups, singles)``; with instancing disabled every caster is a
        single. The partition depends only on the caster set (geometry keys), not
        the light or cascade, so a directional light's cascades -- which all draw
        the same occluder set -- build it once and share it rather than rebuilding
        it inside each cascade's depth pass.
        """
        if not getattr(self.owner, 'instancing_enabled', False):
            return [], toRender
        # Reuse a previous frame's / other light's partition when the caster set
        # and this light's visible subset are both unchanged. Building the
        # key is O(N) id reads, cheaper than build_instance_groups' per-record
        # geometry/material key + winding computation.
        key = (self.planner.casterVersion, tuple(id(rec[4]) for rec in toRender),
               getattr(self.owner, "clipPlanes", None))
        cache = self._depth_grouping_cache
        if cache is None:
            cache = self._depth_grouping_cache = {}
        hit: Optional[tuple[list, list]] = cache.get(key)
        if hit is not None:
            return hit
        result = self._subsetGrouping(toRender)
        if result is None:
            from OpenGLContext.passes.instancing import build_instance_groups
            batch_key, instanceable = self.owner.batchingFunctions()
            clip_apart = getattr(self.owner, 'clipApart', None)
            # The frame's casters are the same shapes in the same order from frame to frame with new matrices, so
            # their grouping is kept while nothing it was made from changes.
            memo = None
            if toRender is getattr(self.planner, 'casters', None):
                memo = self._depth_group_memo
                if memo is None:
                    from OpenGLContext.passes.instancing import GroupMemo
                    memo = self._depth_group_memo = GroupMemo()
            result = build_instance_groups(
                list(toRender), min_instances=self.owner.instanceMinimum(),
                key=batch_key, instanceable=instanceable,
                apart=clip_apart if getattr(self.owner, 'clipPlanes', None) else None, memo=memo)
        # Only a few distinct caster sets exist per frame (one per shadow-casting
        # light); clear rather than grow unbounded if the scene churns.
        if len(cache) >= 8:
            cache.clear()
        cache[key] = result
        return result

    def _subsetGrouping(self, toRender: list) -> Optional[tuple[list, list]]:
        """The grouping of some of the frame's casters, cut from the grouping of all of them.

        A cube face or a cascade draws the casters that reach it, a few of the frame's thousands. Grouping
        them again for each view repeats work that the frame's own grouping holds: a member's group is the
        one it was in, and its world matrix and joint base are the ones already made. None where ``toRender``
        is the frame's casters, or holds a record that is not one of them.
        """
        pool = getattr(self.planner, 'casters', None)
        if not pool or toRender is pool:
            return None
        stamp = (self.planner.casterVersion, getattr(self.owner, 'clipPlanes', None))
        held = self._depth_pool_index
        if held is None or held[0] is not pool or held[1] != stamp:
            groups, singles = self._depthGrouping(pool)
            places: dict[int, tuple[int, int]] = {}
            for number, group in enumerate(groups):
                for row, record in enumerate(group.members):
                    places[id(record)] = (number, row)  # noqa: OGC131 the pool held beside it holds every record
            for record in singles:
                places[id(record)] = (-1, 0)  # noqa: OGC131 the pool held beside it holds every record
            held = self._depth_pool_index = (pool, stamp, groups, places)
        groups, places = held[2], held[3]
        rows: dict[int, list[int]] = {}
        loose = []
        for record in toRender:
            place = places.get(id(record))  # noqa: OGC131 the pool held beside it holds every record
            if place is None:
                return None
            if place[0] < 0:
                loose.append(record)
            else:
                rows.setdefault(place[0], []).append(place[1])
        return [groups[number].subset(chosen) for number, chosen in sorted(rows.items())], loose

    def _renderDepth(self, toRender: list, light_view: np.ndarray,
                     light_proj: np.ndarray,
                     grouping: Optional[tuple[list, list]] = None,
                     layers: Optional[tuple[np.ndarray, int]] = None) -> None:
        """Write ``toRender`` into the depth map the pass is on, as seen through ``light_view`` and ``light_proj``.

        ``layers`` is the six face views of a cube and the layer of the first, for a draw of instanced groups
        into every face at once: ``light_view`` is then the identity and the groups alone are drawn.
        """
        shader = self.owner.shader_program
        # Position-only program: a shadow pass is just a vertex transform + depth
        # write, not the full PBR fragment shader (which ran ~22x per frame here).
        depth_prog = shader.use_depth() if layers is None else shader.use_layered_depth()
        saved = (self.owner.matrix, self.owner.projection, self.owner.shadow_pass)
        self.owner.shadow_pass = True
        self.owner.projection = np.asarray(light_proj, dtype='f')
        light_view = np.asarray(light_view, dtype='f')

        caps = self.planner.caps
        depth_clamp = bool(caps and caps.has_depth_clamp)
        # Don't force front-face culling here: it dropped
        # shadows from open / single-sided casters (a ground quad, a leaf card)
        # and over-stacked with the polygon + normal offsets into peter-panning.
        # Disable culling so every caster writes depth; the geometry nodes still
        # honour their own ``solid`` flag. The caller's state is put back by the scope.
        pipeline = self.owner.pipeline
        before = pipeline.snapshot()
        casting = before.but(
            cull=CullMode.NONE,
            depth=dataclasses.replace(
                before.depth or DepthState(), bias=int(SHADOW_POLYGON_OFFSET_UNITS),
                slope_bias=SHADOW_POLYGON_OFFSET_FACTOR))
        if depth_clamp:
            immediate.set_depth_clamp(True)
        try:
            with pipeline.scoped(casting):
                # Instance the depth pass too: without this an instanced scene draws
                # its color pass in one call but re-draws every caster per-shape into
                # each shadow map (N casters * cascades), which dominates the frame.
                # The group/single partition is caster-set-only, so callers that render
                # the same set into several layers (directional cascades) pass a
                # precomputed grouping; otherwise build it here.
                if grouping is None:
                    grouping = self._depthGrouping(toRender)
                groups, casters = grouping
                clip = getattr(self.owner, 'applyClipPlanes', None)
                self._renderDepthGroups(groups, shader, depth_prog, light_view, layers)
                # Every caster's light-space modelview in one product of the
                # stacked world matrices.
                modelviews = (
                    (np.asarray([record[2] for record in casters], dtype='f').reshape(-1, 4) @ light_view).reshape(
                        -1, 4, 4
                    )
                    if casters
                    else np.zeros((0, 4, 4), dtype='f')
                )
                left = (depthruns.draw_depth_runs(self.owner, shader, depth_prog, casters, modelviews) if casters
                        else [])
                for at in left:
                    record, modelview = casters[at], modelviews[at]
                    self.owner.matrix = modelview
                    # A caster binds whatever program it draws through (a line set
                    # draws through the unlit one and leaves it bound), so the depth
                    # program is bound here rather than assumed to have survived the
                    # caster before. A uniform location resolved against one program
                    # and uploaded into another writes into whatever sits at that
                    # location, and raises where nothing does.
                    shader.use_depth()
                    shader.set_matrices(self.owner.matrix, self.owner.projection, program=depth_prog)
                    if clip is not None:
                        clip(shader, record[4], record[2])
                    try:
                        record[5].Render(mode=self.owner)
                    except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                        self.owner.renderFailed('shadow depth', record[5], err)
        finally:
            end_clip = getattr(self.owner, 'endClipPlanes', None)
            if end_clip is not None:
                end_clip(shader)
            if depth_clamp:
                immediate.set_depth_clamp(False)
            self.owner.matrix, self.owner.projection, self.owner.shadow_pass = saved
