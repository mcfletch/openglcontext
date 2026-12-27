"""Environment and effects phases for the FlatPass shader render loop.

The rendering concerns that ``FlatPass.Render()`` sequences besides drawing
the scene: image-based lighting, KHR transmission (glass), the HDR bloom wrap
and frustum/cluster visibility culling, with planar reflections from
:mod:`OpenGLContext.passes.reflectionpass`. Holding them in ``_FlatEffectsMixin``
keeps ``Render`` a thin phase list and each concern in one place. The mixin is composed
into ``FlatPass``, so ``self`` is the pass and every ``self.matrix`` /
``self.shader_program`` / ``self._writeShapeId`` reference resolves through the
combined class.
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable, Iterator, Sequence
from typing import TYPE_CHECKING, Any, Optional

import numpy as np
from vrml.x3d import nodes as x3dnodes

from OpenGLContext.render import state as render_state
from OpenGLContext.render.state import BLEND_ALPHA
from OpenGLContext import renderoptions
from OpenGLContext.passes.disposal import PassResources, let_go
from OpenGLContext.passes.layerguard import LayerGuard
from OpenGLContext.passes import gbuffer as gbuffer_module
from OpenGLContext.passes.gbuffer import DRAW_BUFFERS as GBUFFER_DRAW_BUFFERS
from OpenGLContext.passes.ambientocclusion import AmbientOcclusion
from OpenGLContext.passes.motionhistory import MotionHistory
from OpenGLContext.passes.framehistory import FrameHistory
from OpenGLContext.passes.screenspacegi import DEFAULT_RADIUS as gi_radius
from OpenGLContext.passes.screenspacegi import ScreenSpaceGI
from OpenGLContext.passes.screenspacereflections import ScreenSpaceReflections
from OpenGLContext.passes.temporaldriver import TemporalDriver
from OpenGLContext.render import lodbias
from OpenGLContext.passes.reflectionpass import ReflectionsMixin
from OpenGLContext.debug.logs import getTraceback
from OpenGLContext.passes import localfog, shading, shapestate, tonemapping
from OpenGLContext.passes.variantdraw import VariantSelection
from OpenGLContext.scenegraph import fog as fognode

if TYPE_CHECKING:
    from OpenGLContext.passes.bloom import BloomPass
    from OpenGLContext.passes.gputimer import GpuTimer
    from OpenGLContext.passes.ibl import IBLController, IBLProbe
    from OpenGLContext.passes.scatter import ScatterBuffer
    from OpenGLContext.passes.transmission import TransmissionBackdrops
    from OpenGLContext.render.device import CullMode

log = logging.getLogger(__name__)

#: A frame's environment lighting, from :meth:`_FlatEffectsMixin.iblPrepare`:
#: the mode (``'full'``, ``'analytic'`` or ``'off'``) and the probe where it is
#: ``'full'``.
Lighting = tuple[str, Optional["IBLProbe"]]


class _FlatEffectsMixin(ReflectionsMixin, PassResources):
    """IBL + transmission + bloom + visibility culling phases for FlatPass.

    Planar reflections come from :class:`~OpenGLContext.passes.reflectionpass.ReflectionsMixin`.
    """

    if TYPE_CHECKING:
        pipeline: Any
        shader_program: Any
        def getShaderProgram(self) -> Any: ...
        paths: dict[type, list[Any]]
        _gl_renderer: str
        context: Any
        matrix: Any
        projection: Any
        viewport: Any
        viewFrames: Sequence[Any]
        projectionJitter: Optional[Callable[[Any], Any]]
        frustum: Any
        renderPath: Any
        transparent: bool
        boundLights: Sequence[Any]
        #: The faces a shape's draw culls, which the shape sets for its draw (``Shape``); None for none.
        culledFaces: Optional["CullMode"]

        def renderFailed(self, where: str, node: Any, err: BaseException) -> None: ...
        def recoverFromFailedDraw(self, shader: Any) -> None: ...

        def _writeShapeId(self, shader: Any, path: Any, node: Any, prog: Any,
                          id_map: Optional[dict]) -> Any: ...

        def _restoreShapeId(self, masked: Any) -> None: ...

        def applyZones(self, shader: Any, path: Any, tmatrix: Any, bvolume: Any,
                       program: Any = None) -> None: ...
        def refreshZones(self, records: Sequence[Any]) -> None: ...
        def applyLightGrid(self, shader: Any, node: Any, tmatrix: Any,
                           bvolume: Any, program: Any = None) -> None: ...

        def currentFog(self) -> Any: ...
        def x3dLighting(self) -> bool: ...

    # Transmission (KHR_materials_transmission). Filled on the first frame from the
    # GL renderer string; 'full' captures an opaque backdrop, 'blend' fakes it.
    _transmission_mode: Optional[str] = None
    _transmission_backdrops: Optional["TransmissionBackdrops"] = None
    #: The volume-scatter buffer (KHR_materials_volume_scatter), made on the
    #: first frame with a scattering material in view.
    _scatter_buffer: Optional["ScatterBuffer"] = None

    # Image-based lighting (environment reflection for metals). Resolved once from
    # the GL renderer; the probe is built lazily on the first 'full' frame.
    _ibl_controller: Optional["IBLController"] = None
    #: The ``ibl`` choice ``_ibl_controller`` was made for: a different one makes the controller again.
    _ibl_requested: str = ''
    _ibl_probe: Optional["IBLProbe"] = None

    # Cluster-cull the per-object frustum test when there are at least this many
    # records and OPENGLCONTEXT_INSTANCE_CLUSTER_CULL is set. The per-object test
    # below is pure Python (no frustcullaccel here), so its O(N) cost dominates
    # huge static fields; cluster culling replaces most per-instance tests with a
    # handful of per-cluster ones (see passes/instancing.cluster_cull).
    CLUSTER_CULL_MIN = 256
    CLUSTER_CULL_SIZE = 64

    _bloom_pass: Optional["BloomPass"] = None
    _bloom_active = False
    #: Whether the frame in the HDR target gets its bloom, as against only its tone curve.
    _bloom_glow = True
    #: Temporal anti-aliasing (``temporalAA``), made on the first frame that asks about it.
    _temporal: Optional[TemporalDriver] = None
    #: Whether the frame being drawn writes the G-buffer (:mod:`OpenGLContext.passes.gbuffer`).
    _gbuffer_active = False
    #: Whether this frame applies ambient occlusion, reflections or bounce light, which write the G-buffer to read it.
    _screen_space_frame = False
    #: Whether the corrections are in the scene's colour already, made before what is seen through was drawn over it.
    _screen_space_corrected = False
    #: Whether the opaque draws of this frame write the G-buffer's attachments, or leave them as they were cleared.
    _gbuffer_writing = False
    #: Ambient occlusion over the G-buffer (``ambientOcclusion``), made on the first frame that asks for it.
    _ambient_occlusion: Optional[AmbientOcclusion] = None
    #: Screen-space reflections (``screenSpaceReflections``), made on the first frame that asks for them.
    _reflections: Optional[ScreenSpaceReflections] = None
    #: Bounce light (``screenSpaceGI``), and the frame before, which it and the reflections shade with.
    _bounce: Optional[ScreenSpaceGI] = None
    _frame_history: Optional[FrameHistory] = None
    #: Where the shapes and the camera were a frame ago, for the motion the G-buffer holds.
    _motion: Optional[MotionHistory] = None
    _motion_keys = 0
    #: The phase added to the vegetation's dithered fades this frame (see ``TemporalDriver.dither_shift``).
    ditherShift = 0.0
    _screen_space_guard: Optional[LayerGuard] = None
    #: Whether the log has said the context has too few draw buffers for the G-buffer.
    _screen_space_refused = False
    #: Whether the log has said the context cannot render to RGBA16F, which bloom, the resolve and the G-buffer are drawn into.
    _float_refused = False
    #: Frames the screen-space passes have run, which turns their sampling pattern from one to the next.
    _screen_space_frames = 0
    #: What switches bloom off for good if it raises.
    _bloom_guard: Optional[LayerGuard] = None
    #: The GPU time of the world's draw and resolve while ``dynamicResolution`` moves the render scale.
    _temporal_timer: Optional["GpuTimer"] = None
    #: How many of the timer's readings the driver has been given.
    _timer_readings = 0
    #: Whether the timer is bracketing a stretch of this frame.
    _timer_open = False
    #: The size the frame's views are drawn at while a temporal resolve upscales them, else None.
    _drawing_size: Optional[tuple[int, int]] = None
    #: Whether the frame being drawn is jittered and resolved, which the pick of the frame reads.
    _temporal_frame = False
    #: What :meth:`_startBloom` was given, so the scene pass can be begun again.
    _bloom_request: Optional[tuple[int, int, bool, bool, Optional[tuple[int, int]]]] = None
    #: The views' rectangles in the window's pixels, while ``_drawing_size`` has them in the scene's.
    _window_rects: Optional[list[Any]] = None
    #: Whether this pass's colour can be composited through the HDR bloom
    #: chain: its shaders write linear HDR while bloom is on. A pass whose
    #: output is already display-referred says False and draws straight to
    #: the framebuffer.
    supports_bloom = True

    def disposeResources(self) -> None:
        """Release the environment probe, bloom and the transmission backdrop."""
        let_go(self, '_ibl_probe')
        let_go(self, '_bloom_pass')
        let_go(self, '_temporal')
        let_go(self, '_ambient_occlusion')
        let_go(self, '_reflections')
        let_go(self, '_bounce')
        let_go(self, '_frame_history')
        let_go(self, '_temporal_timer')
        let_go(self, '_transmission_backdrops')
        let_go(self, '_scatter_buffer')
        self._bloom_active = False
        super().disposeResources()

    # -- image-based lighting ----------------------------------------------
    def iblPrepare(self) -> Lighting:
        """This frame's environment-lighting mode, and the probe when it is 'full'.

        Resolves the effective IBL mode (with fps-adaptive degradation) and
        builds the probe the first time 'full' is asked for. The build renders
        offscreen, so a frame of several views asks here once, before any view
        confines drawing to its rectangle, and hands the answer to each view's
        :meth:`iblSetup`.
        """
        shader = self.shader_program
        if shader is None or not hasattr(shader, 'set_ibl_mode'):
            return 'off', None
        from OpenGLContext.passes import ibl
        requested = renderoptions.choice(self, 'ibl', 'auto')
        if self._ibl_controller is None or requested != self._ibl_requested:
            self._ibl_requested = requested
            base = ibl.resolve_ibl_mode(self._gl_renderer, requested=requested)
            self._ibl_controller = ibl.IBLController(
                base, adaptive=ibl.ibl_is_adaptive(
                    requested,
                    capturing=bool(getattr(getattr(self, 'context', None),
                                           'renderingForCapture', False))))
        fc = getattr(getattr(self, 'context', None), 'frameCounter', None)
        fps = fc.recentFps() if fc is not None else 0.0
        mode = self._ibl_controller.effective_mode(fps)

        probe = None
        if mode == 'full':
            if self._ibl_probe is None:
                # A program that reads zone probes reads the scene's from a
                # cube-map array too, so the probe is built as one.
                self._ibl_probe = ibl.IBLProbe(
                    layers=1 if getattr(shader, 'zone_probes_supported', False) else 0)
            if self._ibl_probe.ensure_built():   # builds with its own programs bound
                probe = self._ibl_probe
            else:
                mode = 'analytic'                # build failed -> degrade this frame
        return mode, probe

    def environmentTurn(self) -> Any:
        """The 4x4 turn from a world direction to the direction the environment is read in.

        The inverse of the rotation the bound background is drawn with, where
        the probe's environment is that background's panorama: a background
        inside a rotating ``Transform`` is turned, and what it supplies
        turns with it. The identity otherwise, an environment light having
        a ``rotation`` of its own. The matrix is in the engine's
        row-vector layout, as ``eyeToWorld`` is.
        """
        from OpenGLContext.passes import ibl  # noqa: PLC0415 kept with its use
        turn = np.identity(4, dtype='f')
        path = self.currentBackground()  # type: ignore[attr-defined]  # the pass's
        if path is not None and ibl.environment_owner() is path[-1] \
                and self.sceneImageLight() is None:  # type: ignore[attr-defined]  # the pass's
            rotation = np.asarray(path.transformMatrix(translate=0, scale=0, rotate=1), dtype='f')
            turn[:3, :3] = rotation[:3, :3].T
        return turn

    def iblSetup(self, matrix: Any,
                 prepared: Optional[Lighting] = None) -> str:
        """Bind the environment-lighting path onto the PBR program for one view.

        ``prepared`` is this frame's :meth:`iblPrepare`, asked for here where
        it is not given. Binds the probe textures and the camera's eye-to-world
        transform, and sets ``iblMode``.
        Returns the effective mode string.
        """
        shader = self.shader_program
        if shader is None:
            return 'off'
        if not hasattr(shader, 'set_ibl_mode'):
            if hasattr(shader, 'set_eye_to_world') and shader.use(lit=True):
                shader.set_eye_to_world(
                    np.linalg.inv(np.asarray(matrix, dtype='d')).astype('f'))
            return 'off'
        from OpenGLContext.passes import ibl
        mode, probe = prepared if prepared is not None else self.iblPrepare()
        mode = ibl.scene_mode(mode, probe, self.x3dLighting())

        # eyeToWorld is uploaded with glUniformMatrix4fv, which targets the bound
        # program; the probe build leaves no program bound, so bind the lit PBR
        # program before setting matrix/probe uniforms.
        shader.use(lit=True)
        if probe is not None:
            probe.bind(shader)
        # Where the camera is in the world, which is what turns an eye-space
        # normal into a world-space one. Uploaded every frame rather than only
        # for the paths that were the first to want it: the env probe is
        # world-oriented, so are the shadow cascades, and so is the baked
        # irradiance grid, and a uniform that is right only when some other
        # feature happens to be switched on is a trap for the next one.
        eye_to_world = np.linalg.inv(np.asarray(matrix, dtype='d')).astype('f')
        shader.set_eye_to_world(eye_to_world)
        shader.set_environment_turn(self.environmentTurn())
        # ContextDefinition.iblIntensity scales the (un-shadowed) ambient /
        # environment term. Below 1.0 a shadow-casting key light reads clearly
        # instead of being lifted by full-strength ambient. 1.0 = unchanged.
        ibl_scale = float(renderoptions.number(
            self, 'iblIntensity',
            renderoptions.env_number('OPENGLCONTEXT_IBL_INTENSITY', 1.0)))
        # The bound lights are the scene's own; with none the default headlight
        # is all the light there is besides the environment.
        studio_fill = float(renderoptions.number(
            self, 'iblStudioFill',
            renderoptions.env_number('OPENGLCONTEXT_IBL_STUDIO_FILL', ibl.STUDIO_FILL)))
        shader.set_ibl_mode(ibl.MODE_CODE[mode], ibl_scale,
                            ibl.fill_scale(mode, probe, bool(self.boundLights),
                                           studio_fill))
        # The tone curve, colour space and exposure (tonemapping.display); the
        # metered exposure is 1.0 unless a glTF scene with absolute-unit punctual
        # lights set a light-meter value on the context.
        if hasattr(shader, 'set_display'):
            shader.set_display(
                tonemapping.frame_display(self),
                float(getattr(getattr(self, 'context', None), 'gltf_exposure', 1.0)))
        if hasattr(shader, 'set_shading'):
            shader.set_shading(shading.frame_shading(self))
        if hasattr(shader, 'set_debug_view'):
            shader.set_debug_view(renderoptions.option_choice(self, 'debugView'))
        # Bloom: the scene renders into a linear HDR target, so the PBR shader emits
        # linear HDR (tone-mapping moves to the bloom composite). Off by default.
        if hasattr(shader, 'set_hdr_output'):
            shader.set_hdr_output(bool(getattr(self, '_bloom_active', False)))
        return mode

    def prepareDebugViews(self, shader: Any) -> None:
        """Have the lit programs hold the code of the debug views while the context names one

        Called before the frame's programs are compiled.
        """
        ask = getattr(shader, 'set_debug_views', None)
        if ask is not None:
            ask(renderoptions.option_choice(self, 'debugView') != 'off')

    def prepareToneCurve(self, shader: Any) -> None:
        """Have the lit programs hold the tone curve of the frame's display and no other

        Called before the frame's programs are compiled.
        """
        ask = getattr(shader, 'set_tone_curve', None)
        if ask is not None:
            ask(tonemapping.operator_code(tonemapping.frame_display(self).operator))

    def fogSetup(self) -> None:
        """Hand this frame's fog to the program, whichever pass draws: the bound
        Fog node the pass has already collected. A scene with none is left
        pixel-identical."""
        shader = self.shader_program
        if shader is not None and hasattr(shader, 'set_fog'):
            self.applyFog(shader)

    def applyFog(self, shader: Any) -> None:
        """Hand the shader the fog the camera is standing in, or none.

        The node's own accumulated matrix decides the scale of its
        ``visibilityRange``, so a fog authored for a model carries its range
        with it when the model is placed at a different size.
        """
        path = self.currentFog()
        if path is None:
            self._globalFog = (fognode.FOG_NONE, 0.0, (0.6, 0.7, 0.85))
        else:
            self._globalFog = path[-1].fogParameters(path.transformMatrix())
        mode, density, color = self._globalFog
        shader.set_fog(density, color, mode=mode)
        self.localFogs = localfog.local_fogs(self.paths.get(x3dnodes.LocalFog, ()))
        self._localFogApplied = None

    #: The bound Fog's ``(mode, density, colour)`` this frame.
    _globalFog: Any = None
    #: This frame's enabled LocalFogs (:func:`OpenGLContext.passes.localfog.local_fogs`).
    localFogs: Any = ()
    #: The LocalFog path the shader's fog is set from now, or None for the bound Fog.
    _localFogApplied: Any = None

    def applyLocalFog(self, shader: Any, path: Any) -> None:
        """Give the draw at the end of `path` the LocalFog it is in, or the bound Fog"""
        if not self.localFogs and self._localFogApplied is None:
            return
        found = localfog.fog_for(self.localFogs, path) if self.localFogs else None
        if found is self._localFogApplied:
            return
        self._localFogApplied = found
        if found is None:
            mode, density, color = self._globalFog or (fognode.FOG_NONE, 0.0, (0.0, 0.0, 0.0))
        else:
            mode, density, color = found[-1].fogParameters(found.transformMatrix())
        setter = getattr(shader, 'set_fog', None)
        if setter is not None:
            setter(density, color, mode=mode)


    # -- transmission (KHR_materials_transmission) --------------------------
    def transmissionMode(self) -> str:
        """Resolve the transmission path once, from the GL renderer string.

        Only the PBR program implements transmission; other shader programs stay
        'off'. See :func:`OpenGLContext.passes.transmission.resolve_mode`.
        """
        if self._transmission_mode is None:
            requested = renderoptions.choice(self, 'transmission', 'auto')
            shader = None if requested == 'off' else self.shader_program
            if requested == 'off':
                self._transmission_mode = 'off'
            elif shader is not None and hasattr(shader, 'set_transmission'):
                from OpenGLContext.passes.transmission import resolve_mode
                self._transmission_mode = resolve_mode(self._gl_renderer,
                                                       requested=requested)
            else:
                self._transmission_mode = 'off'
        return self._transmission_mode

    def transmissiveRecords(self, toRender: list) -> set:
        """Indices of opaque records whose material has transmission > 0.

        The answer for a set of records that is held is held with it: callers read it.
        """
        walked = getattr(toRender, 'walked', None)
        if walked is not None and not shapestate.walk_effects(walked)[1]:
            return set()
        found: set = shapestate.derived(toRender, 'transmissive', lambda: self._transmissiveRecords(toRender))
        return found

    @staticmethod
    def _transmissiveRecords(toRender: list) -> set:
        out = set()
        for i, rec in enumerate(toRender):
            if rec[0][0]:
                continue  # already routed to the blended pass
            shape = rec[5]
            if shapestate.has_state(shape):
                if shapestate.state_of(shape).transmissive:
                    out.add(i)
                continue
            appearance = getattr(shape, 'appearance', None)
            material = getattr(appearance, 'material', None)
            if material is not None and getattr(material, 'transmission', 0.0) > 0.0:
                out.add(i)
        return out

    def shaderRenderTransmissive(self, toRender: list, indices: set,
                                 id_map: Optional[dict] = None) -> None:
        """Draw transmissive (glass) shapes after the opaque backdrop is ready.

        'full': capture the opaque colour buffer to a mipmapped texture, then draw
        each shape sampling it at the refracted screen position (back-to-front so
        overlapping glass composits sensibly). 'blend': the shapes are drawn as
        alpha-blended surfaces by shaderRenderTransparent-style state; here we just
        run the same draw with blending on and no backdrop.
        """
        mode = self.transmissionMode()
        if not indices or mode == 'off':
            return

        records = [(i, toRender[i]) for i in indices]
        # back-to-front: eye looks down -z, so ascending eye-space origin z.
        records.sort(key=lambda ir: ir[1][1][3][2])

        shader = self.shader_program
        buffer = None
        if mode == 'full':
            from OpenGLContext.passes.transmission import TransmissionBackdrops
            # The view's rectangle, not the window: the shader maps the view's
            # clip space onto the whole backdrop, and a window of several views
            # holds the others beside it.
            x, y, width, height = (int(value) for value in self.viewport)
            if self._transmission_backdrops is None:
                self._transmission_backdrops = TransmissionBackdrops()
            buffer = self._transmission_backdrops.for_view(
                width, height,
                [(frame.rect[2], frame.rect[3]) for frame in self.viewFrames],
                hdr=bool(self._bloom_active))
            buffer.capture(x, y)             # copies the just-drawn opaque scene
            self.renderTransmissionBackFaces([record for _i, record in records], buffer)

        shader._pick_active = id_map is not None
        shader.transmission_mode = mode
        shader.use(lit=True)
        # Transmissive shapes reconfigure under the new transmission mode.
        reset = getattr(shader, 'reset_appearance_cache', None)
        if reset is not None:
            reset()
        prog = shader.program

        if buffer is not None:
            shader.bind_transmission_backdrop(buffer)
        else:  # blend fallback
            self.pipeline.set_blend(BLEND_ALPHA)
            if id_map is not None:
                from OpenGLContext.passes._flat import disable_object_id_blend
                disable_object_id_blend()   # don't blend the picking id
            self.pipeline.set_depth_write(False)

        # Each shape of the glass is drawn with the lit program holding its parts
        # and the frame's: the light-probe grid is not in every full program.
        selection = VariantSelection.for_pass(self, shader, id_map is not None)
        if selection is not None:
            for _obj_index, record in records:
                selection.variant_of(record[5])
            selection.begin()

        self.transparent = (mode == 'blend')
        debugFrustum = self.context.contextDefinition.debugBBox
        self.refreshZones([record for _obj_index, record in records])
        try:
            for _obj_index, record in records:
                _key, mvmatrix, tmatrix, bvolume, path, node = record
                self.matrix = mvmatrix
                self.renderPath = path
                if selection is not None:
                    prog = selection.select(selection.variant_of(node))
                shader.set_matrices(mvmatrix, self.projection, program=prog)
                masked = self._writeShapeId(shader, path, node, prog, id_map)
                self.applyLightGrid(shader, node, tmatrix, bvolume, prog)
                self.applyZones(shader, path, tmatrix, bvolume, prog)
                self.applyPlanarReflection(shader, record, prog)
                try:
                    if mode == 'blend':
                        node.RenderTransparent(mode=self)
                    else:
                        node.Render(mode=self)
                    if debugFrustum and bvolume:
                        bvolume.debugRender()
                except Exception as err:
                    log.error("Failure in shader transmissive render: %s",
                              getTraceback(err))
                finally:
                    self._restoreShapeId(masked)
        finally:
            self.transparent = False
            if selection is not None:
                selection.finish()
            shader.transmission_mode = 'off'
            if mode == 'full':
                shader.clear_transmission_backdrop()
            else:
                self.pipeline.set_blend(None)
                self.pipeline.set_depth_write(True)
            shader.unuse()

    def renderTransmissionBackFaces(self, records: Sequence[Any], buffer: Any) -> int:
        """Draw the back faces of the glass ``records`` into ``buffer``'s depth; the count drawn

        Each shape's positions are drawn with the depth program, front faces
        culled, into the buffer's depth cleared to the far plane, which leaves the
        nearest back face at each texel for the glass draws to measure their
        thickness against (:mod:`~OpenGLContext.passes.transmission`). A frame
        the depth program cannot stand in for the lit one in (clip planes, several
        views in one draw, points or lines) draws nothing, and its glass keeps
        the declared thickness.
        """
        possible = getattr(self, 'depthPrepassPossible', None)
        if possible is None or not possible() or buffer.depth_target is None:
            return 0
        from OpenGLContext.passes.transmission import back_face_geometry  # noqa: PLC0415 beside its use
        from OpenGLContext.render.device import CompareFunction, CullMode, DepthState  # noqa: PLC0415 beside its use
        from OpenGLContext.render.state import ColorMask  # noqa: PLC0415 beside its use
        from OpenGLContext.scenegraph.shape import Shape  # noqa: PLC0415 the scenegraph imports the passes
        chosen = [(record, geometry) for record in records
                  if (geometry := back_face_geometry(record[5], Shape)) is not None]
        if not chosen:
            return 0
        shader = self.shader_program
        assert shader is not None, 'glass is drawn with the pass program'
        depth_program = shader.use_depth()
        pipeline = self.pipeline
        writing = pipeline.snapshot().but(color_mask=ColorMask.NONE, blend=None,
                                          depth=DepthState(write=True, compare=CompareFunction.LESS))
        culled, self.culledFaces = getattr(self, 'culledFaces', None), CullMode.FRONT
        begin = getattr(shader, 'beginDrawQueue', None)
        if begin is not None:
            begin()
        try:
            with contextlib.ExitStack() as scope:
                scope.enter_context(buffer.begin_back_faces())
                scope.enter_context(pipeline.scoped(writing))
                if render_state.cache().scissor_test():
                    # A view of several in a window is scissored to its own rectangle of the window
                    scope.enter_context(render_state.scissor(0, 0, buffer.w, buffer.h))
                try:
                    for record, geometry in chosen:
                        self.matrix = record[1]
                        shader.set_matrices(record[1], self.projection, program=depth_program)
                        try:
                            geometry.depthDraw(self)
                        except Exception as err:
                            self.renderFailed('transmission back faces', geometry, err)
                            self.recoverFromFailedDraw(shader)
                            shader.use_depth()
                finally:
                    end_queue = getattr(shader, 'endDrawQueue', None)
                    if end_queue is not None:
                        end_queue()
        finally:
            self.culledFaces = culled
        return len(chosen)

    # -- volume scatter (KHR_materials_volume_scatter) ---------------------
    def scatterRecords(self, toRender: list) -> list:
        """The opaque records whose material scatters light beneath its surface

        The answer for a set of records that is held is held with it: callers read it.
        """
        walked = getattr(toRender, 'walked', None)
        if walked is not None and not shapestate.walk_effects(walked)[2]:
            return []
        held: list = shapestate.derived(toRender, 'scattering', lambda: self._scatterRecords(toRender))
        return held

    @staticmethod
    def _scatterRecords(toRender: list) -> list:
        from OpenGLContext.passes.scatter import has_volume_scatter  # noqa: PLC0415 beside its use
        found = []
        for record in toRender:
            if record[0][0]:
                continue  # routed to the blended pass
            if shapestate.has_state(record[5]):
                if shapestate.state_of(record[5]).scatters:
                    found.append(record)
                continue
            appearance = getattr(record[5], 'appearance', None)
            material = getattr(appearance, 'material', None)
            if material is not None and has_volume_scatter(material):
                found.append(record)
        return found

    def shaderRenderScatter(self, records: list) -> bool:
        """Draw the scattering shapes' light into the scatter buffer; whether it was drawn

        The program reads the buffer for the rest of the opaque shapes, until
        :meth:`endScatter`. Nothing is drawn where the program has no sampler
        for it or nothing scattering is in view.
        """
        shader = self.shader_program
        if not records or not getattr(shader, 'volume_scatter_supported', False):
            return False
        from OpenGLContext.passes.scatter import ScatterBuffer  # noqa: PLC0415 beside its use
        x, y, width, height = (int(value) for value in self.viewport)
        if self._scatter_buffer is None:
            self._scatter_buffer = ScatterBuffer()
        buffer = self._scatter_buffer
        if not buffer.ensure_size(width, height):
            log.warning('The volume-scatter buffer is not a complete framebuffer here; '
                        'scattering materials are drawn without it')
            let_go(self, '_scatter_buffer')
            return False
        shader.use(lit=True)
        prog = shader.program
        shader.set_scatter_pass(True)
        try:
            with buffer.begin():
                for record in records:
                    _key, mvmatrix, tmatrix, bvolume, path, node = record
                    self.matrix = mvmatrix
                    self.renderPath = path
                    shader.set_matrices(mvmatrix, self.projection, program=prog)
                    self.applyLightGrid(shader, node, tmatrix, bvolume, prog)
                    self.applyZones(shader, path, tmatrix, bvolume, prog)
                    try:
                        node.Render(mode=self)
                    except Exception as err:
                        log.error('Failure drawing a shape into the scatter buffer: %s',
                                  getTraceback(err))
        finally:
            render_state.set_viewport(x, y, width, height)
            shader.set_scatter_pass(False)
        shader.bind_scatter_buffer(buffer)
        reset = getattr(shader, 'reset_appearance_cache', None)
        if reset is not None:
            reset()
        return True

    def endScatter(self) -> None:
        """Stop the program reading the scatter buffer"""
        shader = self.shader_program
        if shader is not None and hasattr(shader, 'bind_scatter_buffer'):
            shader.use(lit=True)
            shader.bind_scatter_buffer(None)
            shader.unuse()

    # -- visibility culling ------------------------------------------------
    def _cluster_cull_enabled(self) -> bool:
        return renderoptions.env_flag_once('OPENGLCONTEXT_INSTANCE_CLUSTER_CULL', False)

    def frustumVisibilityFilter(self, records: list) -> list:
        """Filter records for visibility using frustum planes

        This does per-object culling based on frustum lookups
        rather than object query values.  It should be fast
        *if* the frustcullaccel module is available, if not
        it will be dog-slow.
        """
        if self._cluster_cull_enabled() and len(records) >= self.CLUSTER_CULL_MIN:
            try:
                return self._clusterFrustumFilter(records)
            except Exception as err:
                log.error("Cluster cull failed, falling back to per-object: %s",
                          getTraceback(err))
        result = []
        for record in records:
            (key,mv,tm,bv,path,node) = record
            if bv is not None:
                visible = bv.visible(
                    self.frustum, tm.astype('f'),
                    occlusion=False,
                    mode=self
                )
                if visible:
                    result.append( record )
            else:
                result.append( record )
        return result

    def _clusterFrustumFilter(self, records: list) -> list:
        """Cluster-accelerated equivalent of frustumVisibilityFilter.

        Spatially clusters the records by world translation and tests each
        cluster's (padded) AABB against the frustum once; only records in a
        possibly-visible cluster pay the exact per-instance test, so a cluster
        wholly outside the frustum is skipped with no per-instance work. The
        cluster AABB is padded by the largest member world bounding radius, so it
        can never reject a cluster that has a visible member -- the result is
        identical to the per-object filter, just cheaper.
        """
        from OpenGLContext.passes.instancing import cluster_cull
        from OpenGLContext.scenegraph import boundingvolume

        cullable = [r for r in records if r[3] is not None]
        forced = [r for r in records if r[3] is None]
        if not cullable:
            return records

        positions = np.empty((len(cullable), 3), 'f')
        max_radius = 0.0
        for i, (_key, _mv, tm, bv, _path) in enumerate(cullable):
            tm = np.asarray(tm, 'f')
            positions[i] = tm[3][:3]
            scale = max(float(np.linalg.norm(tm[j][:3])) for j in range(3))
            size = np.asarray(getattr(bv, 'size', (1.0, 1.0, 1.0)), 'f')
            max_radius = max(max_radius, 0.5 * float(np.linalg.norm(size)) * scale)

        ident = np.eye(4, dtype='f')
        R = max_radius

        def cluster_visible(mn: np.ndarray, mx: np.ndarray) -> bool:
            center = ((mn + mx) * 0.5).tolist()
            size = (mx - mn + 2.0 * R).tolist()
            aabb = boundingvolume.AABoundingBox(center=center, size=size)
            return bool(aabb.visible(self.frustum, ident, occlusion=False, mode=self))

        def instance_visible(rec: Any) -> bool:
            return bool(rec[3].visible(self.frustum, np.asarray(rec[2], 'f'),
                                       occlusion=False, mode=self))

        kept = cluster_cull(cullable, positions, cluster_visible, instance_visible,
                            cluster_size=self.CLUSTER_CULL_SIZE)
        return forced + kept

    # -- HDR bloom wrap ----------------------------------------------------
    def _bloomGuard(self) -> LayerGuard:
        """What switches bloom off for good if starting or compositing it raises."""
        if self._bloom_guard is None:
            self._bloom_guard = LayerGuard('bloom', off=self._bloomOff, logger=log)
        return self._bloom_guard

    def _bloomOff(self) -> None:
        """Draw to the window again: a frame that failed in bloom may be bound to its target."""
        self._bloom_active = False
        self._gbuffer_active = False
        self.endTemporalDraw()
        self._endTemporalTimer()
        self._leaveDrawingSize()
        try:
            if self._bloom_pass is not None:
                self._bloom_pass.abandon()
        except Exception:
            log.debug('binding the framebuffer bloom drew over failed', exc_info=True)

    def windowSize(self) -> tuple[int, int]:
        """The window's size in pixels, which the HUD, the overlay and the resolved image are drawn at."""
        width, height = self.context.getViewPort()
        return int(width), int(height)

    def drawingSize(self) -> tuple[int, int]:
        """The size of the surface the world is drawn into.

        The window's size, except while a ``taau`` frame is drawn: then ``renderScale`` of it, which is
        what the views' rectangles, the viewport, the scissor and everything sized from them (text,
        line widths, the transmission and scatter buffers, the OIT targets) are measured in.
        """
        return self._drawing_size if self._drawing_size is not None else self.windowSize()

    def drawingScale(self) -> float:
        """The scene's size as a fraction of the window's along its width: 1 unless a ``taau`` frame is drawn."""
        if self._drawing_size is None:
            return 1.0
        return self._drawing_size[0] / max(1, self.windowSize()[0])

    def outputRect(self, rect: Sequence[float]) -> tuple[float, float, float, float]:
        """``rect``, a rectangle in the pixels the world is drawn in, in the window's pixels."""
        x, y, width, height = (float(value) for value in rect)
        if self._drawing_size is None:
            return x, y, width, height
        window_w, window_h = self.windowSize()
        drawing_w, drawing_h = self._drawing_size
        return (x * window_w / drawing_w, y * window_h / drawing_h,
                width * window_w / drawing_w, height * window_h / drawing_h)

    def outputViewport(self) -> tuple[float, float, float, float]:
        """The viewport in the window's pixels: ``viewport`` while the world is drawn at the window's size.

        For a measure authored in screen pixels and carried to clip space by the viewport's size, such as
        a line's width: given in the window's pixels it covers the same fraction of the picture at any
        ``renderScale``. See :mod:`OpenGLContext.passes.drawingsize` for which readers ask.
        """
        return self.outputRect(self.viewport)

    def _scaleViews(self, window: tuple[int, int], scene: tuple[int, int]) -> None:
        """Put the views' rectangles in the scene's pixels, keeping the window's to put back."""
        from OpenGLContext.passes.bloom import scaled_rect
        frames = getattr(self, 'viewFrames', None) or ()
        self._window_rects = [frame.rect for frame in frames]
        for frame in frames:
            frame.rect = scaled_rect(frame.rect, window, scene)
        self._drawing_size = scene
        self._applyActiveView()

    def _leaveDrawingSize(self) -> None:
        """The views' rectangles in the window's pixels again, once the world is drawn."""
        rects, self._window_rects = self._window_rects, None
        self._drawing_size = None
        self._temporal_frame = False
        if rects is None:
            return
        for frame, rect in zip(getattr(self, 'viewFrames', None) or (), rects):
            frame.rect = rect
        self._applyActiveView()

    def _applyActiveView(self) -> None:
        """Look through the active view again, so the pass's viewport is its rectangle as it now is."""
        active = getattr(self, 'activeFrame', None)
        if active is not None:
            self.applyViewFrame(active, gl=False)

    @contextlib.contextmanager
    def atWindowSize(self) -> Iterator[None]:
        """Within the block, draw into the window at its size with the views' rectangles in its pixels.

        For a draw that reads the window's pixels back, which the pick of a ``taau`` frame is: the
        scene pass is set down for the block and begun again after it, so a frame drawn at ``renderScale``
        and a pick at a pixel of the window do not meet in two coordinate systems.
        """
        pass_, request = self._bloom_pass, self._bloom_request
        if not self._bloom_active or pass_ is None or request is None:
            yield
            return
        frames = getattr(self, 'viewFrames', None) or ()
        scene_rects = [frame.rect for frame in frames]
        pass_.abandon()
        for frame, rect in zip(frames, self._window_rects or scene_rects):
            frame.rect = rect
        self._applyActiveView()
        try:
            yield
        finally:
            for frame, rect in zip(frames, scene_rects):
                frame.rect = rect
            self._applyActiveView()
            pass_.begin(request[0], request[1], request[2] or request[3], request[3], scene_size=request[4])

    def _begin_bloom(self) -> bool:
        """Start rendering into the HDR bloom target, if bloom is enabled. The scene
        renders to a linear HDR FBO; _end_bloom composites the glow back to screen.

        A failure to start is logged once, and bloom stays off from then on.
        """
        from OpenGLContext.passes import bloom
        self._bloom_active = False
        self._gbuffer_active = False
        self._leaveDrawingSize()
        if self.supports_bloom and not self.hdrTargetsSupported():
            self.applyMipBias(0.0)
            self._askForConvergence()
            return False
        glow = self.supports_bloom and bloom.bloom_enabled(self)
        temporal = False
        screen_space = False
        if self.supports_bloom:
            driver = self.temporalDriver()
            driver.configure(self, bool(getattr(self.context, 'renderingForCapture', False) or getattr(self.context, 'recording', False)))
            temporal = driver.wanted
            screen_space = self.screenSpaceWanted()
        if not (glow or temporal or screen_space):
            self.applyMipBias(0.0)
            self._askForConvergence()
            return False
        # The window, not the pass's viewport: with several views the viewport
        # is one view's tile, and the target holds all of them.
        w, h = self.windowSize()
        if not w or not h or self._bloomGuard().failed:
            return False
        self._bloom_glow = glow
        scene = None
        if temporal:
            frames = getattr(self, 'viewFrames', None) or ()
            self._temporal_frame = driver.resolvable(frames)
            found = driver.scene_size(frames, (w, h))
            scene = found if found != (w, h) else None
        self.applyMipBias(driver.mip_bias if temporal and self._temporal_frame else 0.0)
        # A resolved frame carries the motion of the shapes that move on their own in the G-buffer.
        gbuffer = screen_space or (temporal and self._temporal_frame and self.motionWanted())
        self._screen_space_frame = screen_space
        self._screen_space_corrected = False
        self._bloom_request = (w, h, temporal, gbuffer, scene)
        self._bloom_active = bool(self._bloomGuard().run(self._startBloom, *self._bloom_request))
        if not self._bloom_active:
            self._temporal_frame = False
        elif scene is not None:
            self._scaleViews((w, h), scene)
        return self._bloom_active

    def hdrTargetsSupported(self) -> bool:
        """False where an option is on that draws into RGBA16F targets and the context cannot render to them.

        Bloom, the temporal resolve and the screen-space passes all draw the scene into a linear RGBA16F target
        (``float_render_target`` of :class:`~OpenGLContext.render.capabilities.RenderCapabilities`: ``GL_EXT_color_buffer_float``
        on ES 3.0 and 3.1). Where the context cannot, the frame is drawn straight to the window as it is with the options off,
        and the log says so once.
        """
        wanted = (renderoptions.flag(self, 'bloom', renderoptions.env_flag('OPENGLCONTEXT_BLOOM', False))
                  or renderoptions.option_choice(self, 'temporalAA') != 'off'
                  or renderoptions.option_choice(self, 'ambientOcclusion') != 'off'
                  or renderoptions.option_flag(self, 'screenSpaceReflections')
                  or renderoptions.option_flag(self, 'screenSpaceGI'))
        if not wanted:
            return True
        from OpenGLContext.render.capabilities import RenderCapabilities
        if RenderCapabilities.detect().has('float_render_target'):
            return True
        if not self._float_refused:
            self._float_refused = True
            log.info('bloom, temporalAA, ambientOcclusion and screenSpaceReflections draw into RGBA16F targets and this '
                     'context cannot render to them; they are off')
        return False

    def applyMipBias(self, bias: float) -> None:
        """Sample the context's mipmapped textures with the LOD ``bias`` from this frame on.

        ``log2(renderScale)`` and the authored ``textureLodBias`` for a frame resolved from a smaller
        scene, 0 for any other; see :mod:`OpenGLContext.render.lodbias`.
        """
        try:
            lodbias.apply(bias)
        except Exception:
            log.debug('setting the textures\' LOD bias failed', exc_info=True)

    def _litProgram(self) -> Any:
        """The pass's lit shader program, or None for a pass that has none."""
        getter = getattr(self, 'getShaderProgram', None)
        return getter() if getter is not None else None

    def screenSpaceWanted(self) -> bool:
        """Whether ambient occlusion or screen-space reflections are on and this pass's program can feed them."""
        wanted = (renderoptions.option_choice(self, 'ambientOcclusion') != 'off'
                  or renderoptions.option_flag(self, 'screenSpaceReflections')
                  or renderoptions.option_flag(self, 'screenSpaceGI'))
        if not (wanted and hasattr(self._litProgram(), 'set_gbuffer')):
            return False
        buffers = self._gbufferBuffers()
        if buffers < GBUFFER_DRAW_BUFFERS:
            if not self._screen_space_refused:
                self._screen_space_refused = True
                log.info('ambient occlusion and screen-space reflections need %d draw buffers and colour attachments and this '
                         'context has %d; they are off', GBUFFER_DRAW_BUFFERS, buffers)
            return False
        return True

    def gbufferWriting(self) -> bool:
        """Whether the opaque draws write the G-buffer this frame.

        A frame that corrects its colour from it (occlusion, reflections, bounce light) always does. A frame
        that only resolves writes it for the motion of the shapes that move on its own, so it does while one
        did in the frame before; a world where nothing moves leaves the attachments cleared, which the resolve
        reads as the camera's motion alone.
        """
        history = self._motion
        return self._screen_space_frame or history is None or history.moved_before

    def motionWanted(self) -> bool:
        """Whether a temporally resolved frame writes the G-buffer, for the motion of the shapes that move on their own."""
        return (hasattr(self._litProgram(), 'set_gbuffer') and self._gbufferBuffers() >= GBUFFER_DRAW_BUFFERS)

    @staticmethod
    def _gbufferBuffers() -> int:
        """The draw buffers and colour attachments the context can write at once, the lesser of the two."""
        from OpenGLContext.render.capabilities import RenderCapabilities
        capabilities = RenderCapabilities.detect()
        return min(int(capabilities.limit('max_draw_buffers', GBUFFER_DRAW_BUFFERS) or 0),
                   int(capabilities.limit('max_color_attachments', GBUFFER_DRAW_BUFFERS) or 0))

    def _startBloom(self, width: int, height: int, sample_depth: bool = False, gbuffer: bool = False,
                    scene_size: Optional[tuple[int, int]] = None) -> bool:
        from OpenGLContext.passes import bloom
        if self._bloom_pass is None:
            self._bloom_pass = bloom.BloomPass()
        program = self._litProgram()
        if hasattr(program, 'set_gbuffer'):
            program.set_gbuffer(gbuffer)
        self._bloom_pass.begin(width, height, sample_depth or gbuffer, gbuffer, scene_size)
        if gbuffer:
            self._gbuffer_active = True
            gbuffer_module.set_writing(self.pipeline, False)
        return True

    def _screenSpaceGuard(self) -> LayerGuard:
        """What switches the screen-space passes off for good if one raises."""
        if self._screen_space_guard is None:
            self._screen_space_guard = LayerGuard('screen-space lighting', logger=log)
        return self._screen_space_guard

    def applyScreenSpace(self, pass_: Any) -> Any:
        """The scene's colour with the screen-space corrections made, or None where there are none.

        Reads the G-buffer the lit pass wrote. A window of one view is corrected; the G-buffer of a window of
        several views holds each view in its own rectangle and is left as it is.
        """
        frames: Sequence[Any] = getattr(self, 'viewFrames', None) or ()
        if len(frames) != 1 or getattr(frames[0], 'part', None) is not None:
            if self._bounce is not None:
                self._bounce.forget()
            return None
        buffers, depth, scene = pass_.gbuffer_textures, pass_.depth_texture, pass_.scene_texture
        if buffers is None or depth is None or scene is None:
            return None
        drawn = self._temporal.drawn_projection if self._temporal is not None else None
        projection = drawn if drawn is not None else frames[0].projection
        number = self._screen_space_frames
        self._screen_space_frames += 1
        probe_specular = None
        probe_diffuse = None
        corrected = None
        if self._frame_history is None:
            self._frame_history = FrameHistory()
        if renderoptions.option_flag(self, 'screenSpaceReflections'):
            if self._reflections is None:
                self._reflections = ScreenSpaceReflections(self._frame_history)
            corrected, probe_specular = self._reflections.apply(
                scene, depth, buffers, projection, frames[0].modelView, frames[0].modelproj,
                float(renderoptions.option_number(self, 'ssrMaxRoughness')), frame=number)
            scene = corrected
        if renderoptions.option_flag(self, 'screenSpaceGI'):
            if self._bounce is None:
                self._bounce = ScreenSpaceGI(self._frame_history)
            corrected, probe_diffuse = self._bounce.apply(
                scene, depth, buffers, projection, frames[0].modelView,
                gi_radius, number)
            self._bounce.settle(frames[0].modelproj)
            scene = corrected
        if renderoptions.option_choice(self, 'ambientOcclusion') != 'off':
            if self._ambient_occlusion is None:
                self._ambient_occlusion = AmbientOcclusion()
            radius = float(renderoptions.option_number(self, 'ambientOcclusionRadius'))
            corrected = self._ambient_occlusion.apply(
                scene, depth, buffers, projection, radius, 1.0, number, ambient_specular=probe_specular,
                ambient_diffuse=probe_diffuse)
        return corrected

    def correctOpaque(self, toRender: list, transmissive: set) -> bool:
        """Make the screen-space corrections in the scene's colour now, before glass and blended surfaces are drawn over it.

        The G-buffer describes the opaque surfaces alone, so what it corrects is the picture of those. Glass then refracts the
        corrected light. ``transmissive`` holds the indices of the glass among the records ``toRender``. Returns whether the picture was
        corrected: a frame with nothing seen through is corrected at its end, with no copy.
        """
        pass_ = self._bloom_pass
        if pass_ is None or not (self._bloom_active and self._gbuffer_active and self._screen_space_frame):
            return False
        if not transmissive and not shapestate.derived(
                toRender, 'blended', lambda: any(record[0][0] for record in toRender)):
            return False
        corrected = self._screenSpaceGuard().run(self.applyScreenSpace, pass_)
        if corrected is None:
            return False
        pass_.replace_scene(corrected)
        self._screen_space_corrected = True
        return True

    def rememberFrame(self, shown: Any) -> None:
        """Keep the finished colour of the frame for the reflections of the next."""
        frames: Sequence[Any] = getattr(self, 'viewFrames', None) or ()
        if self._frame_history is not None and len(frames) == 1 and shown is not None:
            self._frame_history.remember(shown, frames[0].modelproj)

    def levelScale(self) -> float:
        """The share of the window's coverage the levels of detail are chosen for: the fraction of the window's size the frame is drawn at (1 unless ``taau`` resolves it) times ``levelDetail``."""
        driver = self._temporal
        drawn = 1.0 if driver is None or not driver.wanted else float(driver.plan.effective_scale)
        return drawn * renderoptions.option_number(self, 'levelDetail')

    def temporalDriver(self) -> TemporalDriver:
        """The pass's temporal anti-aliasing, made on first use."""
        if self._temporal is None:
            self._temporal = TemporalDriver()
        return self._temporal

    def beginTemporalDraw(self, frames: Sequence[Any]) -> None:
        """Plan a frame resolved over time and jitter the views about to be drawn.

        Called with the frame's views just before they are drawn; a window of one view is jittered and
        any other is drawn as it would be without the option.
        """
        driver = self._temporal
        self.projectionJitter = None
        self.ditherShift = 0.0
        if driver is None or not self._bloom_active:
            return
        if driver.begin_draw(frames, self.windowSize(), getattr(self, 'scene', None)):
            self.stats.renderScale = float(driver.plan.effective_scale)
            self.projectionJitter = driver.jitter
            self.ditherShift = driver.dither_shift
            self._beginTemporalTimer(driver)

    def _askForConvergence(self) -> None:
        """Tell the context how many frames the resolve still wants, and ask for the next one if any.

        A window draws only when something changes, and a history takes several frames to reach the
        picture a still camera converges on. :meth:`Context.noteConvergence
        <OpenGLContext.context.Context.noteConvergence>` keeps the count for the loop and for a
        settled capture; the request is the one a frame that is not finished makes.  A light-probe grid kept fresh by captures
        wants frames until its light has settled as well, and screen-space reflections and bounce light until their
        rays have averaged out.
        """
        wanted = self._temporal.frames_to_converge() if self._temporal is not None else 0
        grids = getattr(self, 'probeGridFramesToSettle', None)
        if grids is not None:
            wanted = max(wanted, int(grids()))
        # A screen-space pass that failed runs no more, and what it last counted is not waited for
        guard = self._screen_space_guard
        if guard is None or not guard.failed:
            if self._reflections is not None and renderoptions.option_flag(self, 'screenSpaceReflections'):
                wanted = max(wanted, self._reflections.converging)
            if self._bounce is not None and renderoptions.option_flag(self, 'screenSpaceGI'):
                wanted = max(wanted, self._bounce.converging)
        context = getattr(self, 'context', None)
        note = getattr(context, 'noteConvergence', None)
        if note is not None:
            note(wanted)
        if wanted > 0:
            trigger = getattr(context, 'triggerRedraw', None)
            if trigger is not None:
                trigger(0)

    def _beginTemporalTimer(self, driver: TemporalDriver) -> None:
        """Time the world's draw and the resolve of this frame, and give the driver the readings that have arrived.

        Only where ``dynamicResolution`` is on. A reading is a frame or two late and is tagged with
        the scale its frame was drawn at, so the controller can tell it from one of the scale since.
        """
        if driver.dynamic is None:
            return
        if self._temporal_timer is None:
            from OpenGLContext.passes.gputimer import GpuTimer  # noqa: PLC0415 only a pass that measures asks
            self._temporal_timer = GpuTimer()
        timer = self._temporal_timer
        timer.begin(tag=driver.plan.effective_scale)
        self._timer_open = True
        if timer.reading != self._timer_readings and timer.milliseconds is not None:
            self._timer_readings = timer.reading
            driver.observe_gpu(timer.milliseconds, float(timer.tag))

    def _endTemporalTimer(self) -> None:
        """Stop the timer if this frame started it."""
        if self._timer_open and self._temporal_timer is not None:
            self._timer_open = False
            self._temporal_timer.end()

    def beginMotion(self, frames: Sequence[Any]) -> None:
        """Start the frame's motion: this frame's projection and the one before, which the lit programs draw it between."""
        if not self._gbuffer_active or len(frames) != 1:
            return
        if self._motion is None:
            self._motion = MotionHistory()
        self._motion.begin_frame(frames[0].projection, frames[0].modelView)
        program = self._litProgram()
        from OpenGLContext.scenegraph import skinning
        palette = skinning.palette_for(self)
        tracked = False
        if palette is not None and palette.track_previous():
            palette.begin_frame()
            tracked = palette.previous_ready
            if tracked and palette.used:
                self._motion.moved = True       # a skinned figure's pose moves where its node does not
        if hasattr(program, 'set_previous_palette'):
            program.set_previous_palette(tracked)
        if hasattr(program, 'set_motion_projections'):
            program.set_motion_projections(self._motion.projection, self._motion.previous_projection)

    def _motionKey(self, record: Any) -> int:
        """The key the motion history keeps the record's shape by, which stays the same from frame to frame."""
        path = record[4]
        key = getattr(path, '_motion_key', 0)
        if not key:
            self._motion_keys += 1
            key = path._motion_key = self._motion_keys
        return int(key)

    def previousMatrices(self, records: Sequence[Any], matrices: "Sequence[Any] | np.ndarray") -> Optional[np.ndarray]:
        """The modelview each of ``records`` had a frame ago, for the matrices it has now; None where no motion is drawn."""
        history = self._motion
        if history is None or not self._gbuffer_active:
            return None
        return history.previous([self._motionKey(record) for record in records], np.asarray(matrices, dtype=np.float32))

    def previousPlacements(self, records: Sequence[Any]) -> Optional[list[Optional[np.ndarray]]]:
        """The placements each of ``records`` that stands for a set had a frame ago, whole; None for a record that does not.

        The whole result is None where no motion is drawn. Each set is kept for the next frame as it is now.
        """
        history = self._motion
        if history is None or not self._gbuffer_active:
            return None
        found: list[Optional[np.ndarray]] = []
        for record in records:
            placements = getattr(record[5], 'instancePlacements', None)
            now = None if placements is None else placements()
            found.append(None if now is None else history.previous_placements(self._motionKey(record), now))
        return found

    def endTemporalDraw(self) -> None:
        """Draw from here on with the projection the camera made."""
        self.projectionJitter = None
        self.ditherShift = 0.0
        if self._temporal is not None:
            self._temporal.end_draw()

    def _end_bloom(self) -> None:
        """Composite the glow onto the frame, each view within its own rectangle.

        Called once the views are drawn and before anything is drawn over them,
        so the overlay is not bloomed and the frame presented is the finished
        one. A layout that leaves part of the window to no view has the window
        cleared first. A failure is logged once, and bloom stays off from then on.
        """
        from OpenGLContext.multiview.views import covers
        self._leaveDrawingSize()
        frames = getattr(self, 'viewFrames', None) or ()
        rects = [frame.rect for frame in frames] if len(frames) > 1 else None
        width, height = self.windowSize()
        pass_ = self._bloom_pass
        self._bloom_active = False
        try:
            if pass_ is not None:
                source = None
                corrected = (self._screenSpaceGuard().run(self.applyScreenSpace, pass_)
                             if self._gbuffer_active and self._screen_space_frame and not self._screen_space_corrected
                             else None)
                if self._temporal is not None and self._temporal.active:
                    buffers = pass_.gbuffer_textures
                    source = self._temporal.resolve(
                        corrected if corrected is not None else pass_.scene_texture, pass_.depth_texture,
                        buffers.motion if buffers is not None else None,
                        buffers.surface if buffers is not None else None)
                if source is None:
                    source = corrected
                if self._gbuffer_active and (renderoptions.option_flag(self, 'screenSpaceReflections')
                                             or renderoptions.option_flag(self, 'screenSpaceGI')):
                    self._screenSpaceGuard().run(
                        self.rememberFrame, source if source is not None else pass_.scene_texture)
                self._bloomGuard().run(
                    pass_.composite, rects,
                    clear=rects is not None and not covers(rects, width, height),
                    display=tonemapping.frame_display(self),
                    source=source, glow=self._bloom_glow)
        finally:
            self._endTemporalTimer()
            self._askForConvergence()
