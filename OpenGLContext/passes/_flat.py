"""What every flat pass does, whichever profile it draws through

The flat pass observes the scenegraph's structure and draws it once per frame
in a fixed sequence -- background, opaque, transmissive, transparent, selection
and overlay -- rather than traversing it once per rendering mode.  This module
holds the part that is the same either way: the traversal, the sorting, the
frustum culling, the pick queue and the matrix stack.

It is a base class and not something to instantiate.  The two concrete passes
are :mod:`OpenGLContext.passes.flatcore` (GLSL, core profile) and
:mod:`OpenGLContext.passes.flatcompat` (fixed function, compatibility
profile), and :mod:`OpenGLContext.passes.renderpass` chooses between them for
a context and caches the choice across frames.
"""
from __future__ import annotations

from OpenGLContext.render import compat as render_compat
from OpenGLContext.render.compat import Feature, MatrixStack
from OpenGLContext.render import immediate, resources
from OpenGLContext.render import state as render_state
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import CompareFunction, CullMode, DepthState, FrontFace, PolygonMode
from OpenGLContext.render.state import BLEND_ALPHA, ColorMask, PipelineState
import contextlib
from dataclasses import replace
import functools
from types import MappingProxyType
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any, Optional, TYPE_CHECKING, cast

from OpenGLContext.scenegraph import boundingvolume,lod,lightgrid,lightprobegrid,billboard,layering
from OpenGLContext.scenegraph import rendermodes
from OpenGLContext.scenegraph import zone as zonenodes
from OpenGLContext.scenegraph import bindable
from OpenGLContext.passes import frameblocks, gbuffer, glowlights, shadersource, shapestate
from OpenGLContext.render import targets as render_targets
from OpenGLContext.scenegraph.imagebasedlight import ImageBasedLight
from OpenGLContext.arrays import (
    array, asarray, dot,
)
import numpy

from OpenGLContext import frustum
from OpenGLContext.move import navigationinfo
from OpenGLContext import contextresources, lighting, renderoptions
from OpenGLContext.passes import ibl, levelchoice, lightchoice, lightscope, materialpool
from OpenGLContext.passes.pickids import PickIds
from OpenGLContext.passes.disposal import let_go
from OpenGLContext.passes.framestate import FrameState
from OpenGLContext.debug.logs import getTraceback
from OpenGLContext.passes.renderfailures import describe
from OpenGLContext.passes.uploadbudget import DEFAULT_MILLISECONDS
from OpenGLContext.passes.shapedraw import frame_allows, plan_run
from OpenGLContext.scenegraph.particleswarm import ADDITIVE_SWARM_MINIMUM, swarms_of
from OpenGLContext.passes.variantdraw import VariantSelection
from OpenGLContext.passes.instancing import winding_signs
from vrml.vrml97 import nodetypes
from vrml.x3d import binding
from vrml.x3d import nodes as x3dnodes
from OpenGLContext.scenegraph import shaders

if TYPE_CHECKING:
    class _MatrixUniform:
        """The 4x4-matrix uniform the pass binds each of its matrices through.

        Its class is one of the set :mod:`OpenGLContext.scenegraph.shaders`
        builds at import from the GL matrix entry points, so what the pass needs
        of one is declared here rather than imported.  ``currentValue`` is the
        base class's customisation point for a value worked out on demand, and
        the pass replaces it per instance with a function of ``(shader, mode)``.
        """

        NEED_TRANSPOSE: bool
        NEED_INVERSE: bool
        currentValue: Callable[[Any, Any], Any]

        def __init__(self, name: str = '') -> None: ...
        def render(self, shader: Any, mode: Any) -> Any: ...
else:
    _MatrixUniform = shaders.FloatUniformm4
import logging
log = logging.getLogger( __name__ )

if TYPE_CHECKING:
    from OpenGLContext.multiview.strategy import ViewFrame
    from OpenGLContext.passes.flateffects import Lighting
    from OpenGLContext.passes.instancing import Batchers, Classifier
    from OpenGLContext.passes.uploadbudget import UploadBudget
    from OpenGLContext.passes.renderfailures import RenderFailureLog
    from OpenGLContext.passes.renderstats import RenderStats
    from OpenGLContext.passes import tonemapping
    from OpenGLContext.passes.shaderpass import SceneShaderProgram

__all__ = (
    'SGObserver',
    'FlatPass',
    'get_inv_modelproj',
    'get_inv_modelview',
    'get_modelproj',
    'get_modelview',
    'get_projection',
    'opaqueDrawOrder',
)


from OpenGLContext.passes.pathobserver import SGObserver
from OpenGLContext.passes.renderset import RecordSets, RenderSet, frustum_survivors, opaqueDrawOrder
from OpenGLContext.passes.scenewalk import GatheredPaths, SceneWalk
from OpenGLContext.passes.selection import (
    SelectionMixin,
)
from OpenGLContext.passes.flateffects import _FlatEffectsMixin
from OpenGLContext.passes.layerpass import LayeringPassMixin
from OpenGLContext.passes.multiviewpass import MultiviewPassMixin
from OpenGLContext.passes.temporalpass import TemporalVisibilityMixin
from OpenGLContext.passes.volumepass import VolumePassMixin
from OpenGLContext.passes.zonepass import ZonesMixin
from OpenGLContext.passes.probegridpass import ProbeGridMixin
from OpenGLContext.passes.clippass import ClipPlanesMixin
from OpenGLContext.passes.generatedtextures import GeneratedTexturesMixin
from OpenGLContext.passes.projectorpass import ProjectorsMixin
from OpenGLContext.passes.lightclusterpass import ClusteredLightsMixin, shading_lights
from OpenGLContext.passes.layerguard import LayerGuard
from OpenGLContext.strictfailures import reraise_if_strict
from OpenGLContext.render.backend import current_gl

# MRT draw-buffer index carrying the packed object id (attachment 1).
OBJECT_ID_ATTACHMENT = 1


def disable_object_id_blend() -> None:
    """Keep the object-id MRT attachment out of alpha blending.

    The transparent / transmissive passes enable blending for the colour
    attachment; the same enable would blend the packed object id in attachment 1,
    so a pick behind transparent geometry reads a corrupted (averaged) id. Indexed
    blend enables (core GL 3.3) switch blending off for just that attachment. A
    later ``glEnable(GL_BLEND)`` re-enables all attachments, so this must be issued
    after each pass turns blending on. Best-effort: drivers without indexed enables
    simply keep the prior (harmless in the single-attachment case) behaviour.
    """
    try:
        immediate.disable_attachment_blend(OBJECT_ID_ATTACHMENT)
    except current_gl().api_error as err:
        log.debug("indexed blend disable unavailable: %s", err)


#: The state a frame's opaque shapes are drawn in.
FRAME_STATE = PipelineState(
    cull=CullMode.BACK, front_face=FrontFace.CCW, depth=DepthState(True, CompareFunction.LESS))
#: Transparent shapes write no depth and pass at equal depth; the opaque state after them keeps the equal-depth
#: function.
TRANSPARENT_DEPTH = DepthState(False, CompareFunction.LESS_EQUAL)
OPAQUE_DEPTH = DepthState(True, CompareFunction.LESS_EQUAL)


def background_matrix(view: Any, path: Any) -> Any:
    """The modelview the background at the end of ``path`` is drawn with, from ``view``, the camera's rotation alone.

    Row vectors: the background is turned as the Transforms it is in turn it, then seen by the camera.  It moves with
    the camera, wherever those Transforms put it.
    """
    return dot(path.transformMatrix(translate=0, scale=0, rotate=1), view)


def get_modelview( shader: Any, mode: Any ) -> Any:
    return mode.matrix 
def get_projection( shader: Any, mode: Any ) -> Any:
    return mode.projection 
def get_modelproj( shader: Any, mode: Any ) -> Any:
    return dot( mode.matrix, mode.projection )

def get_inv_modelview( shader: Any, mode: Any ) -> Any:
    return dot( mode.viewPlatform.modelMatrix(inverse=True), mode.renderPath.transformMatrix( inverse=True ) )
def get_inv_projection( shader: Any, mode: Any ) -> Any:
    # The projection being drawn with, which in a tile of several views is
    # not what the camera would compute for the whole window.
    return numpy.linalg.inv( asarray( mode.projection, 'd' ) )
def get_inv_modelproj( shader: Any, mode: Any ) -> Any:
    mv = get_inv_modelview( shader, mode )
    proj = get_inv_projection( shader, mode )
    return dot( proj, mv )

def _color_select_render(pass_obj: 'FlatPass', mode: Any, toRender: Sequence[Any],
                         events: dict[Any, Any], *,
                         id_shift: int, read_alpha: bool,
                         setup_fixed_function: bool,
                         require_pick_enabled: bool,
                         missed: Optional[list[Any]] = None) -> None:
    """Shared legacy colour-buffer pick.

    ``missed``, where given, takes the events that hit nothing rather than
    their being dispatched, for a layer beneath to resolve; an event that
    hits is dispatched with the layer being drawn.

    Draws every renderable path in a unique colour-encoded id, reads back the id
    under each pick point and resolves it to a path. The compatibility and
    core-fallback passes differ only in how the id is packed and read and whether
    the fixed-function lighting state is toggled -- passed in here so the ~90-line
    body lives in one place rather than in a copy each. This is the legacy
    fallback; the modern path is ``SelectionMixin`` (MRT).
    """
    self = pass_obj
    compat = self.compat
    render_targets.clear(color=(0, 0, 0, 0), depth=1.0)
    if setup_fixed_function:
        compat.disable(Feature.LIGHTING)
        compat.enable(Feature.COLOR_MATERIAL)

    self.visible = False
    self.transparent = False
    self.lighting = False
    self.textured = False

    matrix = self.matrix
    drawing = getattr(self, 'drawingLayer', None)
    layer = drawing() if drawing is not None and getattr(self, 'layered', False) else None
    id_map: dict[int, Any] = {}

    pick_points: dict[tuple[int, int], list[Any]] = {}
    min_x, min_y = self.getViewport()[2:]
    max_x, max_y = 0, 0
    offset = 1   # half of the 2px pick square
    for event in events.values():
        x, y = key = tuple(event.getPickPoint())
        pick_points.setdefault(key, []).append(event)
        min_x = min((x - offset, min_x))
        max_x = max((x + offset, max_x))
        min_y = min((y - offset, min_y))
        max_y = max((y + offset, max_y))
    min_x = int(max((0, min_x)))
    min_y = int(max((0, min_y)))
    if max_x < min_x or max_y < min_y:
        return   # no pick points

    cd = mode.context.contextDefinition
    debug_selection = cd.debugSelection and (cd.pickEnabled or not require_pick_enabled)
    if not debug_selection:
        render_state.set_scissor((min_x, min_y, int(max_x) - min_x, int(max_y) - min_y))

    compat.matrix_mode(MatrixStack.MODELVIEW)
    try:
        id_holder = array([0, 0, 0, 0], 'B')
        id_setter = id_holder.view('<I')
        for index, (_key, mvmatrix, _tmatrix, _bvolume, path, node) in enumerate(toRender):
            color_id = (index + 1) << id_shift
            id_setter[0] = color_id
            compat.set_color_bytes(id_holder)
            self.matrix = mvmatrix
            self.renderPath = path
            compat.load_matrix(mvmatrix)
            node.Render(mode=self)
            id_map[color_id] = path
        depth_pixel = array([[0]], 'f')
        for point, event_set in pick_points.items():
            px, py = int(point[0]), int(point[1])
            texel = render_targets.window_target().read_color(px, py, 1, 1)
            # A pick drawn without alpha has no fourth byte: it is not what the id packed.
            lpixel = int(numpy.ascontiguousarray(texel).view('<u4')[0, 0, 0]) & (0xFFFFFFFF if read_alpha else 0xFFFFFF)
            paths = id_map.get(lpixel, [])
            depth_pixel[0][0] = render_targets.window_target().read_depth(px, py)[0, 0]
            for event in event_set:
                if missed is not None and not paths:
                    missed.append(event)
                    continue
                self._dispatchPickEvent(
                    mode, event, [paths], point[0], point[1], depth_pixel[0][0],
                    matrix, self.projection, self.viewport, layer=layer)
    finally:
        compat.set_color(1.0, 1.0, 1.0, 1.0)
        compat.disable(Feature.COLOR_MATERIAL)
        compat.enable(Feature.LIGHTING)
        render_state.set_scissor(None)


def presentFrame( context: Any ) -> Any:
    """Hand the finished frame to ``context`` to put on the screen.

    Not ``SwapBuffers``: presenting the frame is the context's own step, and it
    is the last moment the frame can be read -- the screenshot key and the
    capture machinery both read it there.  See
    :meth:`OpenGLContext.context.Context.presentFrame`.  A context that predates
    that method, or that is not one of ours, is simply swapped.
    """
    present = getattr( context, 'presentFrame', None )
    if present is not None:
        return present()
    return context.SwapBuffers()


class FlatPass( ClusteredLightsMixin, _FlatEffectsMixin, VolumePassMixin, TemporalVisibilityMixin, LayeringPassMixin,
               MultiviewPassMixin,
                ProbeGridMixin, ZonesMixin, ClipPlanesMixin,
                GeneratedTexturesMixin, ProjectorsMixin, SelectionMixin, SGObserver ):
    """Flat rendering pass with a single function to render scenegraph

    Uses structural scenegraph observations to allow the actual
    rendering pass be a simple iteration over the paths known
    to be active in the scenegraph.

    Rendering Attributes:

        visible -- whether we are currently rendering a visible pass
        transparent -- whether we are currently doing a transparent pass
        lighting -- whether we currently are rendering a lit pass
        context -- context for which we are rendering
        cache -- cache of the context for which we are rendering
        projection -- projection matrix of current view platform
        modelView -- model-view matrix of current view platform
        viewport -- 4-component viewport definition for current context
        frustum -- viewing-frustum definition for current view platform
        MAX_LIGHTS -- queried maximum number of lights

        use_shaders -- whether to use shader-based rendering (core-profile compatible)
        shader_mode -- indicates shader mode is active (for geometry nodes to check)
        shader_program -- the SceneShaderProgram instance when use_shaders is True
        passCount -- not used, always set to 0 for code that expects a
        passCount to be available.
        transform -- ignored, legacy code only
    """
    passCount = 0
    #: Whether this pass writes its frame through a tone curve and exposure
    #: (:meth:`frameDisplay`).
    toneMapped = False
    visible = True
    transparent = False
    transform = True
    lighting = True
    lightingAmbient = True
    lightingDiffuse = True

    # this are now obsolete...
    selectNames = False
    selectForced = False

    cache = None

    #: What the frame being drawn cost, in shapes and draw calls.  Read
    #: through the developer overlay; see OpenGLContext.passes.renderstats.
    _stats: Optional['RenderStats'] = None

    #: What could not draw, for the life of this pass rather than of a frame.
    #: See OpenGLContext.passes.renderfailures.
    _failures: Optional['RenderFailureLog'] = None
    #: Switches the scene's audio off at its first failure.
    _audio_guard: Optional[LayerGuard] = None

    _pipeline: Any = None

    #: The frame being drawn, from :meth:`drawingFrame`; None between frames.
    frameState: Optional[FrameState] = None
    #: Which copies of each declared set this gather's frustum kept, by ``id``
    #: of the record's path. Belongs to the gather rather than to the shapes: a
    #: depth pass culling against a light must not read the camera's answer.
    visiblePlacements: Optional[dict[int, Any]] = None
    #: The walk and the record sets, made on first use: a pass may be built
    #: without ``__init__``.
    _sceneWalk: Optional[SceneWalk] = None
    _recordSets: Optional[RecordSets] = None

    @property
    def sceneWalk( self ) -> SceneWalk:
        """The walk of the scene, with what it keeps between frames."""
        found = self._sceneWalk
        if found is None:
            found = self._sceneWalk = SceneWalk()
        return found

    @property
    def recordSets( self ) -> RecordSets:
        """The record sets of the views, with what is kept of them between frames."""
        found = self._recordSets
        if found is None:
            found = self._recordSets = RecordSets()
        return found

    #: The lights of the scene's glowing shapes (``lights.emissive``), under a group walked beside the scene; None until
    #: the option is on.
    _glowLights: Optional[glowlights.GlowLights] = None

    def placeGlowLights( self, context: Any ) -> None:
        """Have the lights of the scene's glowing shapes walked with its own lights, where ``lights.emissive`` is on;
        once a frame

        The lights are made again where a path was added or removed, or a shape's state or volume was cleared, since the
        frame before; the walk of their own group counts as neither.
        """
        threshold = glowlights.lamp_threshold( context )
        held = self._glowLights
        if threshold <= 0.0:
            if held is not None and held.clear():
                self._walkAgain( held.group )
                self.purge()
            return
        if held is None:
            held = self._glowLights = glowlights.GlowLights()
            self.integrate( held.group )
        budget = self.glowShadowBudget()
        if held.update( self.paths.get( nodetypes.Rendering, () ), threshold,
                       (self._pathGeneration, shapestate.generation()), budget ):
            self._walkAgain( held.group )
            self.purge()
            held.keep( (self._pathGeneration, shapestate.generation()), threshold )

    def glowShadowBudget( self ) -> int:
        """The shadow maps left for the lights of glowing shapes once the scene's own casting lights have theirs; 0 for
        no limit, where no shadows are drawn or none is left"""
        if not getattr( self, 'use_shadows', False ):
            return 0
        own = sum( 1 for path in self.paths.get( nodetypes.Light, () )
                   if not hasattr( path[-1], '_shadow_ignores' ) and getattr( path[-1], 'shadows', True ) )
        return max( 0, shadersource.resolve_shadow_config()[0] - own )

    @property
    def pipeline(self) -> Any:
        """The pipeline state cache of the context this pass draws in; see :mod:`OpenGLContext.render.state`."""
        held = self._pipeline
        return held if held is not None else render_state.cache()

    @pipeline.setter
    def pipeline(self, cache: Any) -> None:
        self._pipeline = cache

    @property
    def stats(self) -> 'RenderStats':
        """This pass's frame counts, made on first use and then reused.

        One object for the life of the pass rather than one per frame, so a
        context that took a reference to it keeps reading live numbers.
        """
        if self._stats is None:
            from OpenGLContext.passes.renderstats import RenderStats
            self._stats = RenderStats()
        return self._stats

    _uploads: Optional['UploadBudget'] = None

    @property
    def uploads(self) -> 'UploadBudget':
        """The time this frame has spent making GL objects, against what it may spend
        (:mod:`OpenGLContext.passes.uploadbudget`)
        """
        if self._uploads is None:
            from OpenGLContext.passes.uploadbudget import UploadBudget
            self._uploads = UploadBudget()
        return self._uploads

    @property
    def failures(self) -> 'RenderFailureLog':
        """The causes of failure this pass has seen, made on first use."""
        if self._failures is None:
            from OpenGLContext.passes.renderfailures import RenderFailureLog
            self._failures = RenderFailureLog()
        return self._failures

    def renderFailed(self, where: str, node: Any, err: BaseException) -> None:
        """Note that ``node`` did not draw as it should have, and say so once.

        Catching what a node raises is what keeps one bad node from taking the
        frame with it; counting it is what keeps the resulting black window from
        being silent. The explanation goes out for the first occurrence of each
        cause and the rest are tallied for the summary at teardown.

        Called from the ``except`` block of a node's draw, it raises what that
        node raised where :mod:`~OpenGLContext.strictfailures` is strict.
        """
        reraise_if_strict()
        if self.failures.record(where, node, err):
            log.error('Failure in %s render: %s', where, describe(err))

    def recoverFromFailedDraw(self, shader: Any) -> None:
        """Put the pass's lit program back after a draw that raised.

        A geometry binds a program of its own and its vertex array, and puts
        the pass's program back when it has drawn; one that raised in between
        leaves them bound, and the next shape's matrices would be set at the
        lit program's uniform locations on the wrong program.
        """
        resources.unbind_vertex_array()
        shader.use(lit=True)

    def reportFailures(self) -> None:
        """Say what this pass could not draw, if anything failed at all.

        Through ``_failures`` rather than :attr:`failures` so a pass that had
        nothing go wrong does not make a log to report an empty one.
        """
        if self._failures is not None:
            self._failures.report()

    # Shader-based rendering support
    use_shaders: bool = False
    shader_mode: bool = False  # Set True during shader render passes
    shader_program: Optional['SceneShaderProgram'] = None
    _shader_program_instance: Optional['SceneShaderProgram'] = None

    # Shadow-mapping support (provided by ShadowMapMixin; no-ops on the base pass)
    use_shadows: bool = False
    shadow_pass: bool = False

    # IBL / transmission / bloom / cull phases live in _FlatEffectsMixin; the
    # first-frame block sets _gl_renderer, which those phases read.
    _gl_renderer: str = ''

    def prepareShadowReads(self, shader: Any) -> None:  # noqa: ARG002 the shadow mixin says how the program reads shadow maps
        """Have the lit program read shadow maps in the order the context names (mixin override); the base pass has no
        shadows
        """

    def renderShadowMaps(self, toRender: list[Any]) -> None:
        """Render shadow depth maps before the lit passes (mixin override)."""
        return None   # base pass has no shadows; ShadowMapMixin overrides this

    def prepareGroupMotion(self, groups: Sequence[Any]) -> None:  # noqa: ARG002 passes that draw motion say where groups stood
        """Work out together where the members of ``groups`` stood a frame ago; the base pass draws none"""

    def _beginDepthFrame(self) -> None:
        """Forget what the frame before kept of its figures' joint ranges (mixin override)."""
        return None   # base pass has no joint claims; ShadowMapMixin overrides this

    def renderFrameShadows(self, frames: Sequence['ViewFrame'],
                           active: 'ViewFrame') -> None:
        """Render the shadow maps once, for every view of the frame to read.

        Spot and point maps do not depend on the camera. The directional
        cascades are fitted to one view -- the active one, or, where it draws
        nothing that casts a shadow, the first view that does -- and that view
        is marked ``fitted``; every other view picks each fragment's cascade by
        which map holds it.
        """
        from OpenGLContext.passes.shadowmixin import casts_shadow

        def casts(frame: 'ViewFrame') -> bool:
            return any(casts_shadow(record[5]) for record in frame.toRender)

        fit = next((frame for frame in [active, *frames] if casts(frame)), active)
        for frame in frames:
            frame.fitted = frame is fit
        if fit is active:
            self.renderShadowMaps(active.toRender)
            return
        self.applyViewFrame(fit, gl=False)
        try:
            self.renderShadowMaps(fit.toRender)
        finally:
            self.applyViewFrame(active, gl=False)

    def bindShadowUniforms(self, fitted: bool = True) -> None:
        """Bind shadow maps onto the lit program after lights (mixin override)."""
        return None   # base pass has no shadows; ShadowMapMixin overrides this

    def bindNoShadows(self) -> None:
        """Have the lit programs read no shadow maps (mixin override)."""
        return None   # base pass has no shadows; ShadowMapMixin overrides this

    # The selection framebuffers, picking methods and use_mrt_selection flag live
    # in SelectionMixin.
    # Frames for which to keep reading back the MRT id/depth buffers. Reading the
    # whole id+depth buffer every frame is a CPU cost and a GPU pipeline stall;
    # since the readback only feeds pick lookups, we do it only while picking is
    # active (events seen) and for a couple of frames after, then stop.
    _pick_warm_frames: int = 0
    _PICK_WARM_RESET: int = 3

    _UNIFORM_NAMES = '''mat_modelview inv_modelview tps_modelview itp_modelview 
        mat_projection inv_projection tps_projection itp_projection
        mat_modelproj inv_modelproj tps_modelproj itp_modelproj'''.split()

    #: The twelve matrix uniforms :attr:`uniforms` builds, one for each name in
    #: ``_UNIFORM_NAMES``.  Each is also kept in the list, which is what
    #: :meth:`applyUniforms` walks; the attributes are how the lazy calculators
    #: below are attached to the right one.
    uniform_mat_modelview: '_MatrixUniform'
    uniform_inv_modelview: '_MatrixUniform'
    uniform_tps_modelview: '_MatrixUniform'
    uniform_itp_modelview: '_MatrixUniform'
    uniform_mat_projection: '_MatrixUniform'
    uniform_inv_projection: '_MatrixUniform'
    uniform_tps_projection: '_MatrixUniform'
    uniform_itp_projection: '_MatrixUniform'
    uniform_mat_modelproj: '_MatrixUniform'
    uniform_inv_modelproj: '_MatrixUniform'
    uniform_tps_modelproj: '_MatrixUniform'
    uniform_itp_modelproj: '_MatrixUniform'

    _uniforms: Optional[list['_MatrixUniform']] = None
    @property 
    def uniforms( self ) -> list['_MatrixUniform']:
        if self._uniforms is None:
            self._uniforms = []
            for name in self._UNIFORM_NAMES:
                attr = 'uniform_%s'%(name,)
                uniform = _MatrixUniform( name=name )
                self._uniforms.append( uniform )
                setattr( self, attr, uniform )
                if name.startswith( 'tps_' ) or name.startswith( 'itp_' ):
                    uniform.NEED_TRANSPOSE = True 
                else:
                    uniform.NEED_TRANSPOSE = False
                if name.startswith( 'inv_' ) or name.startswith( 'itp_' ):
                    uniform.NEED_INVERSE = True 
                else:
                    uniform.NEED_INVERSE = False 
            # now set up the lazy calculation operations 
            self.uniform_mat_modelview.currentValue = get_modelview
            self.uniform_mat_projection.currentValue = get_projection
            self.uniform_mat_modelproj.currentValue = get_modelproj
            self.uniform_tps_modelview.currentValue = get_modelview
            self.uniform_tps_projection.currentValue = get_projection
            self.uniform_tps_modelproj.currentValue = get_modelproj
            
            self.uniform_inv_modelview.currentValue = get_inv_modelview
            self.uniform_inv_projection.currentValue = get_inv_projection
            self.uniform_inv_modelproj.currentValue = get_inv_modelproj
            self.uniform_itp_modelview.currentValue = get_inv_modelview
            self.uniform_itp_projection.currentValue = get_inv_projection
            self.uniform_itp_modelproj.currentValue = get_inv_modelproj
            
        return self._uniforms
    
    def applyUniforms( self, shader: Any ) -> None:
        """Apply our uniforms to the shader as appropriate"""
        for uniform in self.uniforms:
            uniform.render( shader, self )

    def getShaderProgram(self) -> 'SceneShaderProgram':
        """Get or create the shader program for this render pass.

        Returns:
            SceneShaderProgram instance
        """
        if self._shader_program_instance is None:
            from OpenGLContext.passes.pbrpass import PBRShaderProgram  # noqa: PLC0415 pbrpass imports this module
            self._shader_program_instance = PBRShaderProgram()
        return self._shader_program_instance

    def current_program(self) -> int:
        """The GL program this pass currently expects bound during its geometry loop.

        A raw-GL geometry node (vegetation, terrain, particles) that binds its own
        program to draw restores to this afterwards, so the pass's meshes keep the
        program the pass bound for them -- without a ``glGetIntegerv(GL_CURRENT_PROGRAM)``
        round-trip per node. The live program is tracked on the pass's
        ``shader_program``."""
        sp = self._shader_program_instance
        if sp is None:
            return 0
        return int(getattr(sp, '_active_program', 0) or getattr(sp, 'program', 0) or 0)

    def setupShaderLights(self, matrix: Any) -> None:
        """Set up lights for shader-based rendering.

        Args:
            matrix: Base modelview matrix (camera view matrix)
        """
        from OpenGLContext.passes.shaderpass import configure_light_from_node

        shader = self.shader_program
        assert shader is not None, 'shader lights are only set up in shader mode'
        shader.use(lit=True)  # Ensure shader is bound before setting uniforms
        ceiling = self.maxLights(shader.MAX_LIGHTS)
        # More lights than slots are listed by cell (lightclusterpass), and
        # the slots hold what a list cannot.
        listed = self.listLights(shader, matrix)
        lamps = self.sceneLamps(matrix, ceiling) if listed is None else listed.lamps
        light_count = len(lamps)
        # Which light went into which slot, for the zones' per-draw light mask.
        bound = [light_node for light_node, _path, _matrix in lamps]
        bound_paths = [path for _node, path, _matrix in lamps]
        lit = [(light_node, light_matrix) for light_node, _path, light_matrix in lamps]
        self.boundLights = bound
        self.boundPaths = bound_paths
        self.setupProjectors(self.lightSet().projectors)
        self.lightScopes = self.lightScopes.following(
            lightscope.scoped_lights(bound_paths) + (() if listed is None else listed.scopes)
            + self.projectorScopes() + self.environmentScopes())
        # What a shape drawn by an X3D shader sets its lights from
        # (scenegraph.x3dshaders): each light with its eye-space matrix, in
        # slot order, whether the headlight follows them, and the view.
        self.shaderLights = lit
        self.shaderViewMatrix = matrix
        self.shaderHeadlight = (self.hasHeadlight(light_count) and light_count < ceiling
                                if listed is None else listed.headlight)

        # The slots are written to the values together and the block is committed once.
        with frameblocks.writing_lights(shader.flushDraws):
            for slot, (light_node, _path, light_matrix) in enumerate(lamps):
                configure_light_from_node(shader, slot, light_node, light_matrix)
            if self.shaderHeadlight:
                # Directional along the view, given in eye space.
                shader.set_light(light_count, light_type='directional',
                                 color=(1.0, 1.0, 1.0), direction=(0.0, 0.0, -1.0),
                                 intensity=1.0)
                light_count += 1
            shader.set_num_lights(light_count)

    #: The view, the lights and the ceiling the last :meth:`sceneLamps` chose among more lights than the ceiling for,
    #: and the indices of what it chose.
    _nearestLamps: Optional[tuple[tuple[Any, ...], Any]] = None

    def sceneLamps(self, matrix: Any, ceiling: int) -> list[tuple[Any, Any, Any]]:
        """The scene's lights a frame binds, in slot order: ``(node, path, matrix)`` each

        ``matrix`` is the light's modelview under the view ``matrix``, which
        takes its position and direction to eye space as ``glLightfv`` does.
        At most ``ceiling``; lights that are off, image-based lights and
        texture projectors are left out. Of more lights than that, the
        directional ones bind first and then the nearest to the camera. A
        program that lists lights by cell is given every light another way
        (:meth:`~OpenGLContext.passes.lightclusterpass.ClusteredLightsMixin.listLights`);
        this is what a program without that binds.
        """
        lights = self.lightSet() if hasattr(self, 'lightSet') else None
        paths = shading_lights(self.layerPaths(nodetypes.Light)) if lights is None else lights.shading
        if len(paths) <= ceiling:
            return [(path[-1], path, dot(path.transformMatrix(), matrix)) for path in paths]
        # The frame asks several times with the same view and the same lights: the nearest are worked out once.
        stamp = (id(lights), None if lights is None else lights.revision, ceiling,
                 numpy.asarray(matrix, dtype='d').tobytes())
        held = getattr(self, '_nearestLamps', None)
        if lights is not None and held is not None and held[0] == stamp:
            chosen = held[1]
        else:
            chosen = lightchoice.nearest_lamps(
                [getattr(path[-1], 'location', None) for path in paths],
                numpy.array([path.transformMatrix() for path in paths], dtype='d'), matrix, ceiling)
            self._nearestLamps = (stamp, chosen)
        return [(paths[at][-1], paths[at], dot(paths[at].transformMatrix(), matrix)) for at in chosen]

    def maxLights(self, ceiling: int) -> int:
        """Lights to bind this frame.  The base pass uses all the shader has."""
        return int(ceiling)

    def shaderBackgroundRender(self, vp: Any, matrix: Any) -> None:
        """Render background for shader mode.

        Uses the shader-based RenderShader method on background nodes
        when available, falling back to legacy rendering for backgrounds
        that don't support shader rendering (e.g. CubeBackground already
        has its own shader implementation).

        Args:
            vp: View platform
            matrix: Base matrix
        """
        # A clear or a draw of the background is no surface: it leaves the G-buffer's attachments as they were cleared.
        if self.framePlan.gbuffer:
            gbuffer.set_writing(self.pipeline, False)
        bPath = self.currentBackground()
        ibl.follow_background(None if bPath is None else bPath[-1],
                              gradients=self.x3dLighting())
        if bPath is not None:
            # Set up matrix for background rendering
            self.matrix = background_matrix(vp.quaternion.matrix(dtype='f'), bPath)
            background = bPath[-1]
            # Check if background has shader rendering capability
            if hasattr(background, 'RenderShader'):
                background.RenderShader(mode=self, clear=True)
            else:
                # For CubeBackground or other backgrounds with their own shader
                background.Render(mode=self, clear=True)
        else:
            # Default VRML background is black
            render_targets.clear(color=(0.0, 0.0, 0.0, 1.0), depth=1.0)

    def classifier(self) -> Classifier:
        """The function that answers a shape's ``(key, instanceable)`` for an instance grouping.

        The answer is the pass's own :meth:`_instanceKey` and :meth:`_instanceable`, kept on the
        shape's state (:mod:`OpenGLContext.passes.shapestate`) under this class of pass and the
        content-collapse setting it was asked with, so a shape no field has touched is asked once.
        """
        from OpenGLContext.passes.instancing import instance_collapse_is_enabled  # noqa: PLC0415 kept with its use
        kind: Any = (type(self), instance_collapse_is_enabled())

        def compute(shape: Any) -> tuple[Any, bool]:
            key = self._instanceKey(shape)
            return key, key is not None and bool(self._instanceable(shape))

        def classify(shape: Any) -> tuple[Any, bool]:
            if shapestate.has_state(shape):
                return shapestate.state_of(shape).batched(kind, shape, compute)
            return compute(shape)
        return classify

    def batchers(self) -> Batchers:
        """The ``(key, instanceable)`` functions of :meth:`classifier`, for a grouping made from two"""
        classify = self.classifier()
        return (lambda shape: classify(shape)[0]), (lambda shape: classify(shape)[1])

    def batchingFunctions(self) -> Batchers:
        """The ``(key, instanceable)`` functions an instance grouping is made with"""
        return self.batchers()

    def renderDepthPrepass(self, records: Sequence[Any]) -> int:
        """Write the depth of the opaque records ahead of the lit draws; the count drawn

        This pass draws none. A pass whose lit program computes its position as
        the depth program does takes
        :class:`~OpenGLContext.passes.depthprepass.DepthPrepassMixin`.
        """
        return 0

    def beginPrepassTrial(self) -> Any:
        """Start timing the opaque draws of this frame, for a pass that chooses its depth pre-pass by timing; this pass
        has none
        """
        return None

    def endPrepassTrial(self, stretch: Any) -> None:
        """Stop what :meth:`beginPrepassTrial` started"""

    def shaderRenderOpaque(self, toRender: list, id_map: Optional[dict] = None,
                           skip: Optional[set] = None) -> None:
        """Render opaque geometry using shaders, with the G-buffer attachments writable while they draw.

        See :meth:`_shaderRenderOpaque`.
        """
        stretch = self.beginPrepassTrial()
        try:
            if not self.framePlan.gbuffer:
                self._shaderRenderOpaque(toRender, id_map, skip)
                return
            self._gbuffer_writing = self.gbufferWriting()
            gbuffer.set_writing(self.pipeline, self._gbuffer_writing)
            try:
                self._shaderRenderOpaque(toRender, id_map, skip)
            finally:
                gbuffer.set_writing(self.pipeline, False)
        finally:
            self.endPrepassTrial(stretch)

    @staticmethod
    def _arranged(arranging: Optional[tuple[Any, ...]], selection: Any, groups: list,
                  single_recs: list) -> tuple[list, list]:
        """The instanced ``groups`` and the ``(None, record)`` pairs of ``single_recs`` in the order they are drawn in

        Batching puts what it leaves alone first; a shape with its own blend or depth state is still drawn after
        the others, and with a selection the draws of one program are together. ``arranging`` is the grouping's memo
        and the key its order was made under, where the grouping is held: the order is then kept with it and made
        again only when the shapes, their states or the variants are not what it was made from.
        """
        memo, key = arranging if arranging is not None else (None, None)
        held = None if memo is None else memo.arranged(key)
        if held is not None:
            if selection is not None:
                selection.note(held[0])
            return [groups[i] for i in held[1]], [(None, single_recs[i]) for i in held[2]]
        moded = rendermodes.mode_memo()
        singles = sorted(((None, rec) for rec in single_recs),
                         key=lambda item: moded(getattr(item[1][5], 'appearance', None)))
        found = list(groups)
        if selection is not None:
            groups = selection.grouped(groups)
            singles = selection.ordered(singles)
        if memo is not None:
            where = {id(group): at for at, group in enumerate(found)}
            place = {id(record): at for at, record in enumerate(single_recs)}
            memo.arrange(key, None if selection is None else selection.needs_seen(),
                         [where[id(group)] for group in groups], [place[id(pair[1])] for pair in singles])
        return groups, singles

    def _shaderRenderOpaque(self, toRender: list, id_map: Optional[dict] = None,
                            skip: Optional[set] = None) -> None:
        """Render opaque geometry using shaders.

        - ``toRender`` - list of (sortKey, mvmatrix, tmatrix, bvolume, path,
          node) tuples
        - ``id_map`` - optional dict to populate with {object_id: path} for MRT
          selection; where given, object IDs are set for each rendered object
        - ``skip`` - optional set of toRender indices to omit (transmissive
          shapes, which draw in shaderRenderTransmissive after the backdrop
          capture)
        """
        self.transparent = False
        debugFrustum = self.context.contextDefinition.debugBBox
        # The plan is for the view whose draw this is; a draw begun by another stage (a mirror, a zone) has none.
        temporal, self._tv_plan = self._tv_plan, None

        shader = self.shader_program
        assert shader is not None  # shader passes only run with a program bound
        shader._pick_active = id_map is not None
        shader.use(lit=True)
        # New frame: forget the last material so per-frame edits are re-uploaded.
        reset = getattr(shader, 'reset_appearance_cache', None)
        if reset is not None:
            reset()

        # Draw opaque geometry front-to-back so the GPU's early depth test can
        # reject occluded fragments before the (expensive) PBR fragment shader
        # runs -- this cuts overdraw cost, which dominates at high resolution.
        # The original toRender index is kept as the stable picking object id.
        selection = VariantSelection.for_pass(self, shader, id_map is not None)
        instancing = bool(getattr(self, 'instancing_enabled', False))
        # An instanced group is drawn by the program its members need together, so
        # the shapes batching leaves alone are ordered by program once it is done.
        program = selection.program_key if selection and not instancing else None

        def ordering() -> tuple[list[tuple[Optional[int], Any]], list[tuple], Any]:
            # The original toRender index is kept as the stable picking object id.
            pairs = None
            if program is None or selection is not None:
                pairs = self._orderedByColumns( toRender, skip, None if program is None else selection )
            if pairs is None:
                pairs = opaqueDrawOrder(
                    [(i, rec) for i, rec in enumerate(toRender) if not rec[0][0] and not (skip and i in skip)],
                    program)
            records = [rec for _i, rec in pairs]
            if not instancing:
                return pairs, records, None
            stack = toRender.stack if isinstance(toRender, RenderSet) else None
            if stack is not None:
                found = getattr( pairs, 'positions', None )
                stack = stack[[at for at, _rec in pairs] if found is None else found]
            return pairs, records, ([rec[5] for rec in records],
                                    winding_signs(stack if stack is not None else [rec[1] for rec in records]),
                                    stack)
        if program is None:
            # The same records are ordered and grouped the same way: what orders them is their
            # states, and what groups them is their shapes and the winding of their matrices.
            opaque, opaque_records, prepared = shapestate.derived(
                toRender, ('opaque', frozenset(skip) if skip else None), ordering)
        else:
            # What orders them is as above and the lit program each is drawn with.
            assert selection is not None  # a program key comes from the selection
            opaque, opaque_records, prepared, seen = shapestate.derived(
                toRender, ('opaque-by-program', frozenset(skip) if skip else None, selection.order_key()),
                lambda: (*ordering(), selection.needs_seen()))
            selection.note(seen)

        prog = shader.program

        # Instanced fast path: collapse groups of shapes that share one geometry
        # (and a compatible appearance) into single instanced draws, cutting the
        # O(N) per-object draw cost that dominates large duplicated-geometry
        # scenes. Off in the base pass; PBRPass enables it when the driver and
        # program support the per-instance attributes. Everything not grouped
        # (unique geometry, sub-threshold batches) falls through to the loop.
        singles: list[tuple[Optional[int], Any]] = opaque
        prepassed = 0
        # An instanced group is never a mirror (see PBRPass._instanceable),
        # so it draws reading no reflection.
        self.clearPlanarReflection()
        if getattr(self, 'instancing_enabled', False):
            from OpenGLContext.passes.instancing import GroupingBackoff, GroupMemo, build_instance_groups
            backoff = self.__dict__.get('_groupingBackoff')
            if backoff is None:
                backoff = self.__dict__['_groupingBackoff'] = GroupingBackoff()
            memo = self.__dict__.get('_groupMemo')
            if memo is None:
                memo = self.__dict__['_groupMemo'] = GroupMemo()
            if backoff.due():
                # One draw has one light mask, so records the zones or the scoped
                # lights give different lamps are batched apart, and a clipped
                # record is drawn by itself.
                groups, single_recs = build_instance_groups(
                    opaque_records,
                    min_instances=self.instanceMinimum(),
                    classify=self.classifier(),
                    apart=self.groupApart(opaque_records),
                    memo=memo,
                    prepared=prepared,
                )
                backoff.found(bool(groups))
                arranging: Optional[tuple[Any, ...]] = (memo, () if selection is None else selection.order_key())
            else:
                groups, single_recs = [], list(opaque_records)
                arranging = None
            groups, singles = self._arranged(arranging, selection, groups, single_recs)
            if temporal is not None:
                singles = self._leaveOut(temporal, singles)
            prepassed = self.renderDepthPrepass([rec for _i, rec in singles])
            if prepassed:
                shader.use(lit=True)
            if selection is not None:
                selection.begin()
            self.prepareGroupMotion(groups)
            try:
                for run in self.instanceRuns(groups, selection, shader, id_map):
                    self._drawInstanced(run, selection, shader, prog, id_map)
                if selection is not None:
                    prog = shader.program
            finally:
                self.prepareGroupMotion(())

        if not getattr(self, 'instancing_enabled', False):
            if temporal is not None:
                singles = self._leaveOut(temporal, singles)
            prepassed = self.renderDepthPrepass([rec for _i, rec in singles])
            if prepassed:
                shader.use(lit=True)
        self.stats.opaque += len(singles)
        self.stats.draws += len(singles)
        # Whatever moved since it was last drawn is classified against the
        # zones together, before the draws ask one at a time.
        self.refreshZones([record for _obj_index, record in singles])
        if selection is not None:
            selection.begin()
        # Draws of pooled meshes are held while the state they share lasts, and made together
        begin = getattr(shader, 'beginDrawQueue', None)
        if begin is not None:
            begin()
        # The shapes' matrices are worked out together, and each draw reads its row.
        install = getattr(shader, 'set_draw_records', None)
        if install is not None:
            matrices = [record[1] for _obj_index, record in singles]
            previous = self.previousMatrices([record for _obj_index, record in singles], matrices)
            if previous is None:
                install(matrices)
            else:
                install(matrices, previous)
        records = getattr(shader, '_draw_records', None) if install is not None else None
        batched = (records is not None and temporal is None and self.drawRunsOn(shader, id_map)
                   and frame_allows(self, shader, id_map))
        planned = (plan_run(self, shader, singles, selection, records, pooled=batched)
                   if records is not None and frame_allows(self, shader, id_map) else None)
        # Neighbouring meshes of a pool that are set up alike are drawn with one call, from this frame's records.
        run_ends = self.formDrawRuns(planned, singles, records) if batched and planned is not None else {}
        covered = 0
        # The first shape drawn by each program is set up as any shape is, which leaves the program holding what a
        # frame with nothing to say per shape needs of it; the shapes after it are drawn from their records.
        settled: set[Any] = set()
        replaying = False
        planner: Any = shader      # a program with records to draw from has the ShapeDrawMixin
        mirrored = bool(getattr(self, 'mirroredDraw', False))
        mirrors = self.mirrors
        reflecting = mirrors.mirrorsRead()
        apply_mirror = mirrors.applyPlanarReflection
        zoned = bool(self.zonePlanner.zones)
        ring = temporal.ring if temporal is not None else None
        idle = self.shapeStateIdle(picking=id_map is not None)
        try:
            for index, (_obj_index, record) in enumerate(singles):
                if index < covered:
                    continue
                _key, mvmatrix, tmatrix, bvolume, path, node = record
                self.matrix = mvmatrix
                self.renderPath = path
                # A draw whose answer is wanted is made inside a query. A shape left for a later frame for want
                # of its objects draws nothing, and its answer is not kept.
                queried = temporal.queried(record) if temporal is not None else None
                if queried is not None and ring is not None and not ring.begin(queried):
                    queried = None
                if queried is not None:
                    self.stats.tested += 1
                    waiting = self.uploads.deferred
                if planned is not None and (found := planned[index]) is not None:
                    try:
                        if selection is not None:
                            prog = selection.select(found.variant)
                        if prog not in settled:
                            settled.add(prog)
                            shader.set_matrices(mvmatrix, self.projection, program=prog)
                            self.applyLightGrid(shader, node, tmatrix, bvolume, prog)
                            self.applyZones(shader, path, tmatrix, bvolume, prog)
                            apply_mirror(shader, record, prog)
                        else:
                            if zoned:
                                # Each shape is handed the zones that reach it, which the run before it may not have
                                # been.
                                self.applyZones(shader, path, tmatrix, bvolume, prog)
                            if reflecting:
                                # A mirror drawn since left its reflection set, which a shape that is not one reads none
                                # of.
                                apply_mirror(shader, record, prog)
                        stop = run_ends.get(index)
                        if stop is None:
                            planner.draw_planned(found, index, mirrored, self)
                        else:
                            planner.draw_run(planned[index:stop], index + self.recordsBase, mirrored, self)
                            covered = stop
                            self.stats.draws -= stop - index - 1
                        replaying = True
                    except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                        planner.end_planned()
                        replaying = False
                        self.renderFailed('opaque', node, err)
                        self.recoverFromFailedDraw(shader)
                    finally:
                        if queried is not None and ring is not None:
                            ring.end(keep=self.uploads.deferred == waiting)
                    continue
                if replaying:
                    planner.end_planned()
                    replaying = False
                if selection is not None:
                    prog = selection.select(selection.variant_of(node))

                # A geometry that draws with a program of its own reads none of what is set
                # here for this one: it is drawn where `self.matrix` says.
                own = getattr(getattr(node, 'geometry', None), 'drawsOwnProgram', False)

                # Set matrices for this object (pass the program to avoid a per-draw
                # glGetIntegerv(GL_CURRENT_PROGRAM) round-trip).
                if not own:
                    shader.set_matrices(mvmatrix, self.projection, program=prog)

                # Set object ID for MRT selection buffer (stable per-path id; the
                # persistent map is maintained by _objectIdFor, not rebuilt here).
                # A non-pickable shape masks the id attachment instead, reading
                # through to whatever is behind it.
                masked = self._writeShapeId(shader, path, node, prog, id_map) if id_map is not None else False
                if not own and not idle:
                    self.applyLightGrid(shader, node, tmatrix, bvolume, prog)
                    self.applyZones(shader, path, tmatrix, bvolume, prog)
                    apply_mirror(shader, record, prog)

                # What draws with a program of its own writes no G-buffer unless its geometry says it does
                # (``writesGBuffer``: the layer's program is then compiled to).
                writes = getattr(getattr(node, 'geometry', None), 'writesGBuffer', False)
                unwritten = own and not writes and self.framePlan.gbuffer
                if unwritten:
                    gbuffer.set_writing(self.pipeline, False)
                try:
                    node.Render(mode=self)
                    if debugFrustum and bvolume:
                        bvolume.debugRender()
                except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                    self.renderFailed('opaque', node, err)
                    self.recoverFromFailedDraw(shader)
                finally:
                    if unwritten:
                        gbuffer.set_writing(self.pipeline, self._gbuffer_writing)
                    if queried is not None and ring is not None:
                        ring.end(keep=self.uploads.deferred == waiting)
                    if masked:
                        self._restoreShapeId(masked)
        finally:
            if replaying:
                planner.end_planned()
            end_queue = getattr(shader, 'endDrawQueue', None)
            if end_queue is not None:
                end_queue()
            if install is not None:
                shader.clear_draw_records()
            if selection is not None:
                selection.finish()

        shader.unuse()

    def drawRunsOn(self, shader: Any, id_map: Optional[dict]) -> bool:  # noqa: ARG002 passes that draw runs ask the shader and the pick
        """Whether the opaque loop draws neighbouring meshes of a pool with one call
        (:mod:`~OpenGLContext.passes.drawruns`); this pass does not
        """
        return False

    def formDrawRuns(self, planned: list, singles: list, records: Any) -> dict[int, int]:  # noqa: ARG002 passes that draw runs use them
        """The place in ``singles`` where each run of draws begins, and where it ends"""
        return {}

    #: Where in the record buffer the records of the opaque pass's runs begin.
    recordsBase = 0

    def depthRunsOn(self, shader: Any, depth_program: Optional[int]) -> bool:  # noqa: ARG002 passes that draw runs ask the shader
        """Whether a shadow depth pass draws the casters in a pool with one call each; this pass does not"""
        return False

    def appendDrawRecords(self, packed: Any) -> Optional[int]:  # noqa: ARG002 passes that draw runs keep the records
        """Put draw records where the next call reads them: the place of the first, None where they cannot be kept; this
        pass keeps none
        """
        return None

    def shaderRenderTransparent(self, toRender: list, id_map: Optional[dict] = None) -> None:
        """Render transparent geometry using shaders.

        - ``toRender`` - list of (sortKey, mvmatrix, tmatrix, bvolume, path,
          node) tuples
        - ``id_map`` - optional dict to populate with {object_id: path} for MRT
          selection; where given, object IDs are set for each rendered object
        """
        # Blended surfaces (glTF alphaMode=BLEND, or VRML97 transparency>0) draw
        # after all opaque geometry, back-to-front, with depth writes disabled so
        # overlapping translucent layers accumulate in the correct order. The
        # original toRender index is preserved as the picking object id.
        transparent = [(i, rec) for i, rec in enumerate(toRender) if rec[0][0]]
        if id_map is None:
            # asked for a frame with nothing blended as well, which is how a swarm that is gone ages out
            transparent = swarms_of(self, ADDITIVE_SWARM_MINIMUM).gather(
                transparent, self.clipPlanes.reaching if self.clipPlanes else None)
        if not transparent:
            return
        self.forgetOpaqueDepth()
        self.stats.transparent += len(transparent)
        self.stats.draws += len(transparent)
        # Eye looks down -z, so farthest-first is ascending eye-space origin z.
        transparent.sort(key=lambda ir: ir[1][1][3][2])

        self.transparent = True
        debugFrustum = self.context.contextDefinition.debugBBox

        shader = self.shader_program
        assert shader is not None  # shader passes only run with a program bound
        shader._pick_active = id_map is not None
        shader.use(lit=True)
        pipeline = self.pipeline
        pipeline.set_blend(BLEND_ALPHA)
        if id_map is not None:
            disable_object_id_blend()   # don't blend the picking id
        # Straight (non-premultiplied) alpha src-over: src*srcA + dst*(1-srcA).
        # The fragment shaders emit alpha as opacity, as the fixed-function
        # Material does (renderTransparent below uses the same factors).
        # tests/unit/passes/test_transparent_blend.py holds both profiles to it.
        pipeline.set_depth(TRANSPARENT_DEPTH)
        prog = shader.program

        self.refreshZones([record for _obj_index, record in transparent])
        # Each blended shape is drawn by the lit program holding the parts it needs, in the order the sort gave: a
        # switch of program keeps the order and a shape's parts are the ones its material asks for.
        selection = VariantSelection.for_pass(self, shader, id_map is not None)
        if selection is not None:
            for _obj_index, record in transparent:
                selection.variant_of(record[5])
            selection.begin()

        def draw_all(records: list, ids: Optional[dict]) -> None:
            # The run's matrices are worked out together and each draw reads its row.
            install = getattr(shader, 'set_draw_records', None)
            if install is not None:
                install([record[1] for _obj_index, record in records])
            try:
                draw_each(records, ids)
            finally:
                if install is not None:
                    shader.clear_draw_records()

        def draw_each(records: list, ids: Optional[dict]) -> None:
            # Shapes whose geometry draws itself are drawn from their records where the frame allows it.
            nonlocal prog
            drawn = getattr(shader, '_draw_records', None)
            planned = (plan_run(self, shader, records, selection, drawn, own_only=True)
                       if drawn is not None and frame_allows(self, shader, ids) else None)
            replaying = False
            planner: Any = shader      # a program with records to draw from has the ShapeDrawMixin
            try:
                for index, (_obj_index, record) in enumerate(records):
                    _key, mvmatrix, tmatrix, bvolume, path, node = record
                    self.matrix = mvmatrix
                    self.renderPath = path
                    if planned is not None and (found := planned[index]) is not None:
                        try:
                            if selection is not None:
                                prog = selection.select(found.variant)
                            if self.zonePlanner.zones:
                                self.applyZones(shader, path, tmatrix, bvolume, prog)
                            planner.draw_planned(found, index, bool(getattr(self, 'mirroredDraw', False)), self)
                            replaying = True
                        except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                            planner.end_planned()
                            replaying = False
                            self.renderFailed('transparent', node, err)
                            self.recoverFromFailedDraw(shader)
                        continue
                    if replaying:
                        planner.end_planned()
                        replaying = False
                    draw_one(record, ids)
            finally:
                if replaying:
                    planner.end_planned()

        def draw_one(record: Any, ids: Optional[dict]) -> None:
            nonlocal prog
            _key, mvmatrix, tmatrix, bvolume, path, node = record
            if selection is not None:
                prog = selection.select(selection.variant_of(node))

            # Set matrices for this object (pass program to avoid a
            # per-draw glGetIntegerv round-trip).
            shader.set_matrices(mvmatrix, self.projection, program=prog)

            # Set object ID for MRT selection buffer (stable per-path id),
            # or mask it for a non-pickable shape.
            masked = self._writeShapeId(shader, path, node, prog, ids)
            self.applyLightGrid(shader, node, tmatrix, bvolume, prog)
            self.applyZones(shader, path, tmatrix, bvolume, prog)
            self.applyPlanarReflection(shader, record, prog)

            try:
                node.RenderTransparent(mode=self)
                if debugFrustum and bvolume:
                    bvolume.debugRender()
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                self.renderFailed('transparent', node, err)
                self.recoverFromFailedDraw(shader)
            finally:
                self._restoreShapeId(masked)
        try:
            for weighted, records in self._weightingRuns(transparent):
                targets = self._beginOrderIndependent(shader) if weighted else None
                if targets is None:
                    # The colours alone: the ids are drawn below, nearest first
                    if id_map is not None:
                        pipeline.set_color_mask(ColorMask.NONE, OBJECT_ID_ATTACHMENT)
                    try:
                        draw_all(records, None)
                    finally:
                        if id_map is not None:
                            pipeline.set_color_mask(ColorMask.ALL, OBJECT_ID_ATTACHMENT)
                else:
                    try:
                        draw_all(records, None)
                    finally:
                        self._endOrderIndependent(shader, targets)
            if id_map is not None:
                # The picking ids and depth of the nearest transparent surface,
                # which a pick reads its shape and its point from: drawn again
                # with the colour attachment masked and depth written.
                disable_object_id_blend()
                pipeline.set_color_mask(ColorMask.NONE, 0)
                pipeline.set_depth_write(True)
                try:
                    draw_all(transparent, id_map)
                finally:
                    pipeline.set_color_mask(ColorMask.ALL, 0)
                    pipeline.set_depth_write(False)
        finally:
            self.transparent = False
            if selection is not None:
                selection.finish()
            shader.unuse()
            pipeline.set_blend(None)
            pipeline.set_depth(OPAQUE_DEPTH)

    INTERESTING_TYPES = [
        nodetypes.Rendering,
        nodetypes.Bindable,
        nodetypes.Light,
        nodetypes.Traversable,
        nodetypes.Background,
        nodetypes.TimeDependent,
        nodetypes.Fog,
        nodetypes.Viewpoint,
        nodetypes.NavigationInfo,
        nodetypes.Auditory,
        # Not a nodetype but a node class: an LOD or GeoLOD has to be found
        # again each frame so it can be told where the viewer is, and the same
        # path bookkeeping that finds the lights will find it.
        lod.Levelled,
        # And each Billboard, turned toward the camera once a frame.
        billboard.Billboard,
        # Likewise: the baked irradiance grid is looked up once a frame and
        # then sampled per object, so it is found the same way a light is.
        lightgrid.LightGrid,
        # The light-probe grid is found the same way and handed to the lit program once a frame.
        lightprobegrid.LightProbeGrid,
        # And the zones, which are placed once a frame and then decide the
        # environment and lights of each object drawn, and a scene's own
        # image-based light, which fills the scene's layer of the probe.
        zonenodes.Zone,
        ImageBasedLight,
        # The environmental sensors, told each frame what they sense.
        x3dnodes.X3DEnvironmentalSensorNode,
        # And the pick sensors, told each frame what they pick.
        x3dnodes.X3DPickSensorNode,
        # The fogs scoped to their groups, chosen per draw.
        x3dnodes.LocalFog,
        # The clip planes scoped to their groups, chosen per draw.
        x3dnodes.ClipPlane,
        # X3D's image-based light, the scene's when it has no ImageBasedLight.
        x3dnodes.EnvironmentLight,
        # The layer stack a scene is drawn as, and the groups placed on the
        # screen once a frame (passes.layerpass).
        x3dnodes.LayerSet,
        layering.Placed,
        x3dnodes.X3DViewportNode,
    ]

    #: The grid this frame's objects are lit from, or None where the scene
    #: carries none.  Settled once per frame by :meth:`setupLightGrid`, since
    #: every object without a lightmap asks for it.
    _lightGrid: Any = None

    def currentLightGrid(self) -> Optional[Any]:
        """The baked irradiance grid the scene carries, or None."""
        return lightgrid.bound_grid(self.paths.get(lightgrid.LightGrid, ()))

    def setupLightGrid(self) -> None:
        """Settle which grid this frame lights its objects from.

        With no grid the shader is told so once, here, rather than once per
        object: a scene that has none is the normal case and should cost
        nothing per draw.
        """
        self._lightGrid = self.currentLightGrid()
        apply = getattr(self.shader_program, 'set_light_grid', None)
        if apply is not None and self._lightGrid is None:
            apply()

    def shapeStateIdle(self, picking: bool = False) -> bool:
        """Whether the draws that follow set no state of their own for each shape.

        The light grid, the zones, the scoped lights, the clip planes, the local fog,
        the planar reflections and the mirror probes each hand a draw what reaches that shape. With none
        of them in the frame, and the program holding the state a draw with none of
        them leaves, a draw has nothing to hand over and the loop does not ask.
        ``picking`` is a pass writing object ids, which every draw sets.
        """
        return not (
            picking or self._lightGrid is not None or self.zonePlanner.zones or self.lightScopes
            or self.clipPlanes or self._clipApplied
            or self.localFogs or self._localFogApplied is not None
            or self.mirrors.mirrorsRead() or self._reflection_applied is not None or self._probe_applied is not None
            or self._lightsOffApplied != 0)

    def applyLightGrid(self, shader: Any, node: Any, tmatrix: Any,
                       bvolume: Any, program: Any = None) -> None:
        """Light the object about to be drawn from where it stands.

        A no-op unless the scene carries a grid, so the per-object lookup is
        paid for only where there is baked light to look up -- and skipped
        again for a surface that brought its own lightmap, which is most of a
        baked world by count.  The shader would ignore the sample for those
        anyway; taking it would still cost a lookup per surface per frame, and the grid
        light of the surface before is cleared from the program.
        """
        grid = self._lightGrid
        if grid is None:
            return
        apply = getattr(shader, 'set_light_grid', None)
        if apply is None:
            return
        live = self.__dict__.setdefault('_gridLive', set())
        if self._carriesLightmap(node):
            if program in live:
                # The sample of the draw before is still set, and a lightmap with no picture yet is not bound for the
                # shader to prefer.
                apply(program=program)
                live.discard(program)
            return
        apply(*grid.sample(self.objectCentre(tmatrix, bvolume)), program=program)
        live.add(program)

    @staticmethod
    def _carriesLightmap(shape: Any) -> bool:
        """Whether this shape's material brings baked light of its own."""
        appearance = getattr(shape, 'appearance', None)
        material = getattr(appearance, 'material', None)
        textures = getattr(material, 'textures', None)
        return textures is not None and textures.get('lightmap') is not None

    def objectCentre(self, tmatrix: Any, bvolume: Any) -> Any:
        """Where in the world the object being drawn is, for a light lookup.

        The middle of what is drawn rather than the origin it hangs from: a
        figure's origin is between its feet, which in a grid of samples metres
        apart is as likely to be in the floor as in the room.
        """
        centre = getattr(bvolume, 'center', None)
        local = (0.0, 0.0, 0.0) if centre is None else tuple(
            float(value) for value in centre)
        return dot(array(local + (1.0,), 'd'), tmatrix)[:3]

    def currentBackground( self ) -> Any:
        """The bound Background's path, or None.

        The background on top of the scene's stack that a drawn path reaches;
        with none, the first drawn whose ``bound`` is set, else the first drawn
        (:func:`OpenGLContext.scenegraph.bindable.current_path`).
        """
        return bindable.current_path( list( self.layerPaths( nodetypes.Background ) ) )

    def currentFog( self ) -> Any:
        """The bound Fog node's path, or None.

        Bound as the background is: the stack's topmost fog a drawn path
        reaches, or with none the first drawn.
        """
        from OpenGLContext.scenegraph.fog import bound_fog
        return bound_fog( self.layerPaths( nodetypes.Fog ) )

    def currentNavigation( self ) -> Any:
        """The bound NavigationInfo node, or None.

        Bound as the background is: the stack's topmost NavigationInfo a
        drawn path reaches, or with none the first drawn.
        """
        path = binding.current_path( list( self.layerPaths( nodetypes.NavigationInfo ) ) )
        return None if path is None else path[-1]

    def frameDisplay( self ) -> 'tonemapping.Display':
        """The tone curve, colour space and exposure this pass writes its scene with

        :func:`OpenGLContext.passes.tonemapping.display` for the definition
        and the scene being drawn, where the pass tone-maps
        (:attr:`toneMapped`); otherwise ``tonemapping.ENGINE``, which the
        layers drawing their own programs (terrain, vegetation, an HDR sky)
        read and the pass's own programs do not.
        """
        from OpenGLContext.passes import tonemapping  # noqa: PLC0415 contextdefinition imports it first
        # A capture of light (ZonesMixin.capturingLight) holds linear radiance, as a bloomed frame does.
        hdr = bool( self.framePlan.hdr or getattr( self, 'capturingLight', False ) )
        if not self.toneMapped:
            return self._displayedAs( tonemapping.ENGINE, hdr )
        state = self.frameState
        if state is not None and state.display is not None:
            held: 'tonemapping.Display' = state.display
            return self._displayedAs( held, hdr )
        shown = tonemapping.display( self, getattr( self, 'scene', None ) )
        if state is not None:
            state.display = shown
        return self._displayedAs( shown, hdr )

    @staticmethod
    def _displayedAs( shown: 'tonemapping.Display', hdr: bool ) -> 'tonemapping.Display':
        """``shown``, or a copy of it that says whether the frame is written as linear HDR"""
        return shown if shown.hdr == hdr else replace( shown, hdr=hdr )

    def frameFog( self ) -> Any:
        """The ``(mode, density, colour)`` the bound Fog fogs the frame's layers by, or None where
        the scene binds none.

        Worked out once for each layer drawn in a frame, since every layer that draws with its
        own program asks and each is told the same.
        """
        state = self.frameState
        layer = self.drawingLayer() if hasattr( self, 'drawingLayer' ) else None
        if state is not None and layer in state.fogs:
            return state.fogs[layer]
        path = self.currentFog()
        found = None if path is None else path[-1].fogParameters( path.transformMatrix() )
        if state is not None:
            state.fogs[layer] = found
        return found

    def _weightingRuns( self, transparent: list ) -> list[tuple[bool, list]]:
        """``transparent``, farthest first, as runs of ``(weighted, records)``

        A run is weighted where order-independent transparency is on and its
        records are drawn by the pass's own programs
        (:meth:`~OpenGLContext.scenegraph.shape.Shape.drawsWeighted`); the
        records between two such runs are blended in order, so a particle
        system behind a window is still drawn behind it.
        """
        from OpenGLContext.passes import oit  # noqa: PLC0415 GL module, imported where used
        if not oit.enabled( self ):
            return [(False, transparent)]
        runs: list[tuple[bool, list]] = []
        for entry in transparent:
            asks = getattr( entry[1][5], 'drawsWeighted', None )
            weighted = bool( asks and asks() )
            if runs and runs[-1][0] == weighted:
                runs[-1][1].append( entry )
            else:
                runs.append( (weighted, [entry]) )
        return runs

    def _beginOrderIndependent( self, shader: Any ) -> Optional[Any]:
        """The view's OIT targets, bound for its transparent surfaces, or None

        None where :func:`OpenGLContext.passes.oit.enabled` is false, where the
        pass's programs cannot draw into them, or where the view's depth
        could not be copied; the surfaces are then blended in order.
        """
        from OpenGLContext.passes import oit  # noqa: PLC0415 GL module, imported where used
        if not ( oit.enabled( self ) and hasattr( shader, 'set_oit' ) ):
            return None
        depth = self.opaqueDepth()
        if not depth:
            return None
        if getattr( self, '_oit_targets', None ) is None:
            self._oit_targets = oit.OITTargets()
        targets = self._oit_targets
        if not targets.begin( self.viewport, depth ):
            return None
        shader.set_oit(True)
        shader.use(lit=True)
        return targets

    def _endOrderIndependent( self, shader: Any, targets: Any ) -> None:
        """Compose ``targets`` over the view and blend in order from then on"""
        shader.set_oit(False)
        targets.compose()
        shader.use(lit=True)
        self.pipeline.set_blend(BLEND_ALPHA)

    def frameShading( self ) -> str:
        """The shading this pass draws its scene with

        :func:`OpenGLContext.passes.shading.frame_shading` for the
        definition and the scene being drawn.
        """
        from OpenGLContext.passes import shading  # noqa: PLC0415 contextdefinition imports it first
        return shading.frame_shading( self, getattr( self, 'scene', None ) )

    def polygonMode( self, frame: 'ViewFrame' ) -> Optional[PolygonMode]:
        """``GL_POINT`` or ``GL_LINE`` where ``frame``'s geometry is drawn as points or lines

        A view styled wireframe (:class:`OpenGLContext.multiview.views.ViewStyle`)
        is drawn as lines; otherwise the frame's shading decides
        (:meth:`frameShading`). None draws filled polygons.
        """
        from OpenGLContext.passes import shading  # noqa: PLC0415 contextdefinition imports it first
        if frame.view.style.wireframe:
            return PolygonMode.LINE
        return shading.polygon_mode( self.frameShading() )

    def x3dLighting( self ) -> bool:
        """Whether the scene is lit by X3D's rules rather than the engine's

        ``ContextDefinition.lighting`` (:mod:`OpenGLContext.lighting`): with
        ``auto``, a scene read from a VRML97 or X3D document is. Also tells
        the material views which rules this pass is drawing with.
        """
        scene = getattr( self, 'scene', None )

        def work() -> bool:
            chosen = renderoptions.option_choice(self, 'lighting')
            lighting.use( chosen )
            return lighting.scene_x3d_lit( scene, chosen )
        return cast('bool', self.frameAnswer( ('x3dLighting', scene), work ))

    def hasHeadlight( self, lights: int ) -> bool:
        """Whether a frame with ``lights`` of the scene's own lights adds the headlight

        A scene read from a document has X3D's default NavigationInfo where it
        binds none (:func:`OpenGLContext.move.navigationinfo.headlight`).
        """
        return cast('bool', self.frameAnswer( ('headlight', lights), lambda: navigationinfo.headlight(
            self.currentNavigation(), lights, self.x3dLighting(),
            renderoptions.option_choice(self.context, 'headlight') ) ))

    def frameAnswer( self, key: Any, work: Callable[[], Any] ) -> Any:
        """What ``work()`` answers, asked once for ``key`` in the frame being drawn

        The answer is the frame's: the options, the scene and the navigation it is made from do not change
        while a frame is drawn. Outside a frame (a stage driven on its own, a test) every asking works it out.
        """
        state = self.frameState
        if state is None:
            return work()
        answers = state.answers
        if key in answers:
            return answers[key]
        found = answers[key] = work()
        return found

    # Persistent object-id <-> path map for MRT picking. Stable per-path ids
    # (stashed on the NodePath) mean the {id: path} map is only mutated when the
    # scene structure changes, not rebuilt every warm frame -- the O(N) build
    # dominated pick cost on 10^5-part scenes. See purge() for invalidation.
    #: Whether materials are pooled in the frame being drawn, asked once as it begins; None between frames.
    poolingNow: Optional[bool] = None
    _sel_id_map: Optional[PickIds] = None
    _sel_next = 1

    # Instanced-geometry hooks. The base pass never instances; PBRPass overrides
    # instancing_enabled + the two methods below.
    @property
    def instancing_enabled( self ) -> bool:
        """Whether shapes sharing one geometry are drawn as one instanced draw."""
        return False

    def instanceMinimum( self ) -> int:
        """Smallest group worth collapsing into one instanced draw.

        Instancing has a fixed per-batch setup cost, so a pair of shapes is
        cheaper drawn as a pair. The shader passes override this to read
        OPENGLCONTEXT_INSTANCE_MIN.
        """
        return 8

    def _instanceable( self, shape: Any ) -> bool:
        """Whether this shape's geometry can be drawn instanced (base: never)."""
        return False

    def _instanceKey( self, shape: Any ) -> Any:
        """Batch key for a shape. Base: geometry + material + texture identity, so a
        group is a set of visually identical shapes. PBRPass widens this to
        geometry + texture set (materials vary per instance via a material array)."""
        from OpenGLContext.passes.instancing import geometry_instance_key
        return geometry_instance_key( shape )

    def instanceRuns(self, groups: list, selection: Any, shader: Any, id_map: Optional[dict]) -> list[list]:  # noqa: ARG002 passes that draw runs of groups use the arguments
        """``groups`` in order, cut into the runs drawn with one call each; here each group is a run of itself"""
        return [[group] for group in groups]

    def _drawInstanced(self, run: list, selection: Any, shader: Any, prog: Any, id_map: Optional[dict]) -> None:
        """Draw the groups of ``run`` with one call where the pass can, each by itself otherwise; a draw that fails is
        reported and the frame goes on
        """
        if selection is not None:
            prog = selection.select(selection.variant_of_group(run[0]))
        if len(run) > 1:
            try:
                drawn = self._drawInstanceRun(run, shader, prog)
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                self.renderFailed('instanced run', run[0], err)
                self.recoverFromFailedDraw(shader)
                self._group_runs_failed = True
                drawn = False
            if drawn:
                self.stats.instanceGroups += len(run)
                self.stats.instances += sum(len(group) for group in run)
                self.stats.draws += 1
                return
        for group in run:
            try:
                self._drawInstanceGroup(group, shader, prog, id_map)
            except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                self.renderFailed('instanced', group, err)
                self.recoverFromFailedDraw(shader)
            else:
                self.stats.instanceGroups += 1
                self.stats.instances += len(group)
                self.stats.draws += 1

    def _drawInstanceRun(self, groups: list, shader: Any, prog: Any) -> bool:
        raise NotImplementedError(
            "instanceRuns made a run of several groups but _drawInstanceRun is not implemented"
        )

    def _drawInstanceGroup( self, group: Any, shader: Any, prog: Any,
                            id_map: Optional[dict[int, Any]] ) -> None:
        """Draw one InstanceGroup in a single instanced call (subclass override)."""
        raise NotImplementedError(
            "instancing_enabled is True but _drawInstanceGroup is not implemented"
        )

    def _shapePickable( self, node: Any ) -> bool:
        """Whether this rendered node accepts picks (the default).

        The ``pickable`` flag is opt-out: only a Shape explicitly marked
        ``pickable=False`` is skipped; any node without the field (non-Shape
        renderables) stays pickable.
        """
        return bool( getattr( node, 'pickable', True ) )

    def _writeShapeId( self, shader: Any, path: Any, node: Any, prog: Any,
                       id_map: Optional[dict[int, Any]] ) -> bool:
        """Set this shape's object id, or mask the id attachment if non-pickable.

        Returns True when the id attachment (MRT draw buffer OBJECT_ID_ATTACHMENT)
        was masked off; the caller must restore it with ``_restoreShapeId`` once
        the shape has drawn. A masked shape is never allocated an id, so it can
        neither be resolved from the id map nor overwrite the id of geometry
        behind it -- the pick reads straight through.
        """
        if id_map is None:
            return False
        if self._shapePickable( node ):
            shader.set_object_id( self._objectIdFor( path ), program=prog )
            return False
        self.pipeline.set_color_mask(ColorMask.NONE, OBJECT_ID_ATTACHMENT)
        return True

    def _restoreShapeId( self, masked: bool ) -> None:
        """Re-enable writes to the id attachment after a masked (non-pickable) draw."""
        if masked:
            self.pipeline.set_color_mask(ColorMask.ALL, OBJECT_ID_ATTACHMENT)

    def _objectIdFor( self, path: Any ) -> int:
        """Return this path's stable object-id, allocating on first sight.

        The id is independent of draw/sort order (transparent shapes reorder with
        the camera), so the persistent map stays valid across frames.
        """
        oid = getattr( path, '_sel_id', 0 )
        if not oid:
            oid = self._sel_next
            self._sel_next += 1
            path._sel_id = oid
            self._selectionIdMap()[oid] = path
        return oid

    def _selectionIdMap( self ) -> PickIds:
        """The persistent {object_id: path} map (created lazily)."""
        if self._sel_id_map is None:
            self._sel_id_map = PickIds()
        return self._sel_id_map

    def renderAudio( self, context: Any ) -> int:
        """Keep the scene's sounds in step with the camera, for this frame.

        Delegates to :func:`OpenGLContext.audio.scene.update`; everything the
        engine needs -- the listener pose, the emitters' world positions, which
        voices start and stop -- is worked out there.  Returns how many nodes
        were driven, which is what the developer overlay reports.

        **A scene with nothing audible in it costs nothing**: no device is
        opened and no audio thread starts until a frame is drawn containing an
        ``Auditory`` node.  And a failure here is a warning, never a lost
        frame: a sound card that disappears mid-session must not take the
        window with it.
        """
        paths = self.paths.get( nodetypes.Auditory, () )
        if not paths:
            return 0
        if self._audio_guard is None:
            self._audio_guard = LayerGuard('scene audio', logger=log)
        return self._audio_guard.run(self._updateAudio, context, paths) or 0

    def _updateAudio( self, context: Any, paths: Sequence[Any] ) -> int:
        from OpenGLContext.audio import scene as audioscene
        surfaces = audioscene.acoustic_paths( self.paths.get( nodetypes.Rendering, () ) )
        return cast( int, audioscene.update( context, paths, zones=self.zones,
                                             table=self.zoneTable, surfaces=surfaces ) )

    def renderPhysics( self, context: Any ) -> None:
        """Tell the context's physics, where it has any, when the scene's shapes changed.

        The physics service makes static bodies of the shapes no body claims.
        A scene whose paths are as they were costs a comparison, and a context
        that never asked for physics costs a lookup.
        """
        service = getattr( getattr( context, 'services', None ), 'physics', None )
        if service is None:
            return
        try:
            service.scenery_changed( self.scene, self._pathGeneration )
            service.zones_changed( self.zones )
        except Exception as err:  # noqa: BLE001 the physics service is the application's: the frame is drawn without its colliders
            reraise_if_strict()
            log.warning( "Failure making the scene's colliders: %s", getTraceback( err ) )

    def selectLevels( self, matrix: Any ) -> None:
        """Let every LOD node choose its level for one viewer at ``matrix``.

        For a caller choosing levels from one camera of its own; a frame
        chooses them for all of its views at once, through
        :meth:`chooseLevels` from :meth:`prepareViews`.

        Before the render set is gathered, not during it: a level that changes
        replaces a subtree, and the flattened scenegraph the pass renders from
        has to be told about the new one before it walks it.

        Each node is given the matrix that places it and the lens it is seen
        through, since a node switching on screen coverage is answering a
        question about the projection as much as about the distance -- the same
        object through a narrower field of view covers more of the window.

        Only from the camera. A shadow pass draws the same scene from a light,
        and choosing detail by how far a *lamp* is from a figure would swap
        levels as the sun moved.

        The placing is done to the whole set at once -- one product of the
        stacked world matrices against the camera, then one distance and one
        scale per node out of two array expressions -- because at four-by-four
        a numpy call costs more than the arithmetic in it, and a scene has as
        many of these as it has models. What is left per node is the part that
        is that node's own: which of its thresholds the answer falls in, and
        whether that is a change the flattened scenegraph has to be told about.
        """
        if self.paths.get( lod.Levelled ):
            self.chooseLevels( [
                lod.Viewer( matrix, lod.viewer_tangent( self.fieldOfView() ) ) ] )

    def chooseLevels( self, viewers: Sequence['lod.Viewer'], hidden: frozenset[Any] = frozenset() ) -> None:
        """Let every LOD node draw the finest level any of ``viewers`` asks for.

        :meth:`selectLevels` is the one-camera case. A frame drawn through
        several views draws one level per node, because choosing a level
        replaces a subtree of the scene; the finest of the views' answers is
        drawn, so the closest view gets the detail it needs.

        Each viewer costs one product of the stacked world matrices and two
        array expressions, as a single camera does. A node under one of
        ``hidden``, the nodes a zone hides from every view, keeps the level it has.
        """
        paths = self.zonePlanner.shownLevels( self.paths.get( lod.Levelled, () ), hidden, self._pathGeneration )
        if not paths:
            return
        scale = self.levelScale()
        self.levels.choose( paths, [ lod.at_scale( viewer, scale ) for viewer in viewers ],
                           (self._pathGeneration, hidden) )

    def faceBillboards( self, modelview: Any ) -> None:
        """Turn every Billboard toward the camera whose modelview is ``modelview``

        Before the render set is gathered, as :meth:`chooseLevels` is: a
        Billboard that turns moves the paths through it. Paths come outermost
        first, so a Billboard inside another is turned in its parent's new
        coordinates.
        """
        paths = self.paths.get( billboard.Billboard, () )
        if paths:
            if self._facing is None:
                self._facing = billboard.Facing()
            self._facing.face( paths, modelview )

    #: What turns the Billboards, holding what each was last turned for.
    _facing: Optional[billboard.Facing] = None

    #: What chooses the level of each LOD node of a frame, made when the first is chosen.
    _levels: Optional[levelchoice.LevelChoice] = None

    @property
    def levels( self ) -> levelchoice.LevelChoice:
        """The pass's level choice, which holds what the last frame's was made from."""
        if self._levels is None:
            self._levels = levelchoice.LevelChoice()
        return self._levels

    def fieldOfView( self ) -> Optional[float]:
        """The viewer's vertical field of view in degrees, where it has one.

        None from anything that cannot be asked -- a pass rendering to a
        surface with no view platform behind it -- which a level of detail
        takes as the ordinary lens rather than failing the frame over it.
        """
        platform = getattr( self.context, 'getViewPlatform', None )
        if platform is None:
            return None
        return float( platform().frustum[0] )

    def _orderedByColumns( self, toRender: Any, skip: Optional[set],
                           selection: Any = None ) -> Optional[list[tuple[Optional[int], Any]]]:
        """The opaque records of ``toRender`` in drawing order, or None where the walk's columns cannot say
        (:meth:`RecordSets.ordered`)
        """
        return self.recordSets.ordered( toRender, skip, selection )


    def renderSet( self, matrix: Any,
                   gathered: Optional[GatheredPaths] = None,
                   among: Optional[numpy.ndarray] = None ) -> list[Any]:
        """The scene's shapes, culled to the frustum and ordered for drawing.

        Every path is asked for its world matrix, because a matrix is what the
        scenegraph may have changed since the last frame and the path is what
        knows.  Everything after that is done to the whole scene at once: the
        camera transform is one matrix product over a stacked array rather than
        one per shape, and the frustum test is one product against the clipping
        planes rather than eight points and six planes per shape.

        Culling *before* the sort key rather than after is what makes the rest
        of the frame proportional to what is on screen: a key is only worked out
        for a shape that survives, and in a level most shapes do not.  The keys
        of shapes nobody can see were never read.

        A record is ``(sortKey, mvmatrix, tmatrix, bvolume, path, node)``, and
        ``node`` is the one at the end of ``path``. It is carried rather than
        looked up because almost everything that reads a record wants it -- to
        key an instanced batch on, to ask whether it casts a shadow, to sort its
        material, to draw it -- and `path[-1]` is a Python call, made several
        times per record by those readers where the record did not carry it.

        ``gathered`` is the walk of the scene to cull; left out, it is the
        frame's (:meth:`frameGather`). ``among`` is a boolean per path of the
        walk, and leaves out before the cull every path it marks False.
        """
        if gathered is None:
            gathered = self.frameGather()
        return self.recordSets.records( self, matrix, gathered, among )


    @contextlib.contextmanager
    def drawingFrame( self ) -> Iterator[FrameState]:
        """Hold one frame's :class:`~OpenGLContext.passes.framestate.FrameState`.

        :attr:`frameState` is the new state inside the block and what it was
        before once the block ends, however it ends: a walk of the scene
        describes the frame that made it, and the next frame must not read it.
        """
        previous, self.frameState = self.frameState, FrameState()
        try:
            yield self.frameState
        finally:
            self.frameState = previous
            self.endFrameOptions()

    def gatherPaths( self ) -> GatheredPaths:
        """Walk the scene, and keep the walk for the rest of the frame being drawn.

        :meth:`frameGather` is how the rest of the frame reads it. See
        :meth:`_walkPaths` for what the table holds.
        """
        gathered = self._walkPaths()
        if self.frameState is not None:
            self.frameState.gathered = gathered
        return gathered

    def frameGather( self ) -> GatheredPaths:
        """This frame's walk of the scene, walked now if the frame has none.

        Outside a frame -- a depth pass driven on its own, a test -- every
        asking walks the scene, since there is no frame the answer belongs to.
        """
        state = self.frameState
        if state is not None and state.gathered is not None:
            return state.gathered
        return self.gatherPaths()

    def _walkPaths( self, fresh: bool = False ) -> GatheredPaths:
        """Walk the scene's renderable paths (:meth:`SceneWalk.walk`).

        ``fresh`` walks into arrays of its own rather than the frame's, for a
        walk of paths other than the frame's (a RenderedTexture's scene).
        """
        return self.sceneWalk.walk( self.paths.get( nodetypes.Rendering, ()), self, fresh )


    def placedMatrix( self, path: Any, matrix: Any, origin: Any ) -> Any:
        """`matrix` with the geometry's `origin` moved to first (:meth:`SceneWalk.placed_matrix`)"""
        return self.sceneWalk.placed_matrix( path, matrix, origin )


    def _frustumSurvivors( self, matrices: Any, points: Any, bounded: Any,
                           drawing: Any, extents: Optional[tuple[Any, Any]] = None,
                           placed: Optional[tuple[Any, Any]] = None ) -> Any:
        """Indices of the paths the frustum does not reject (:func:`~OpenGLContext.passes.renderset.frustum_survivors`)
        """
        return frustum_survivors( self.frustum.planes, matrices, points, bounded, drawing, extents, placed )


    def greatestDepth( self, toRender: Sequence[Any] ) -> float:
        """How far back the projection may be trimmed to, for this frame.

        Zero means "do not trim": one record of unknown extent could reach any
        distance, so the scan asks every bounding volume whether it has an
        extent at all and answers zero the moment one does not.

        Everything else answers the constant below, which is the floor that
        keeps the hundred-unit background inside the frustum.  A depth measured
        from the shapes would be an eye-space z in front of the camera and so
        never positive, and the floor is the larger of the two whatever the
        scene contains; measuring one would mean projecting every corner of
        every shape to reach a number that is never chosen.  Trimming to the
        shapes therefore means changing that floor as well, which changes the
        projection every scene is drawn with.
        """
        if isinstance( toRender, RenderSet ):
            return 0 if toRender.unbounded else self.TRIMMED_DEPTH
        for (_key,_mv,_tm,bv,_path,_node) in toRender:
            try:
                bv.getPoints()
            except (AttributeError,boundingvolume.UnboundedObject):
                return 0
        return self.TRIMMED_DEPTH

    #: Enough to keep the 100-unit background inside the frustum.
    TRIMMED_DEPTH = -(101*1.01)

    _render_mode_logged = False

    def Render( self, context: Any, mode: Any ) -> None:
        """Render the geometry attached to this flat-renderer's scenegraph"""
        self.uploads.begin_frame(renderoptions.option_number(self, 'drawing.uploadMilliseconds'))
        # Log render mode once on first frame
        if not self._render_mode_logged:
            self._render_mode_logged = True
            profile = getattr(context.contextDefinition, 'profile', 'unknown')
            render_mode = 'SHADER' if self.use_shaders else 'LEGACY'
            mrt_mode = 'MRT' if (self.use_shaders and self.use_mrt_selection) else 'LEGACY'
            log.info(f"Render mode: {render_mode}, Profile: {profile}, Selection: {mrt_mode}")
            # Report the actual GL driver. A `llvmpipe`/`softpipe`/`swrast`
            # renderer here means GL fell back to CPU software rendering (e.g. a
            # misconfigured container) -- warn loudly, since it silently caps
            # performance ~100x below the real GPU.
            device = RenderCapabilities.detect()
            renderer = device.renderer or '?'
            self._gl_renderer = renderer
            log.info("GL vendor=%s renderer=%s version=%s", device.vendor or '?', renderer,
                     '%d.%d' % device.version)
            if any(s in renderer.lower() for s in ('llvmpipe', 'softpipe', 'swrast', 'software')):
                log.warning(
                    "GL is running on a SOFTWARE rasteriser (%s) -- the GPU "
                    "is not being used; rendering will be very slow.", renderer)

            # Colour is written already sRGB-encoded: the PBR shaders end
            # with an explicit linearToSRGB() and the legacy path outputs
            # display-referred colour directly, so the framebuffer must NOT
            # re-encode. GL_FRAMEBUFFER_SRGB defaults off, but a backend that
            # requests an sRGB-capable default framebuffer can hand it to us
            # enabled -- which would double-encode and wash the frame out. No
            # pass here enables it, so disabling it once on the first frame with
            # the context current is enough; a pass that turns it on owns
            # restoring it.
            immediate.set_srgb_framebuffer(False)

        if self._sel_id_map is not None:
            self._sel_id_map.next_frame()
        # Reset per-frame caches
        self.stats.reset()
        context.renderStats = self.stats
        # The tessellation and texture filters a mesh or texture made in this
        # frame reads (OpenGLContext.passes.quality)
        from OpenGLContext.passes import quality  # noqa: PLC0415 contextdefinition imports it first
        quality.use( *quality.chosen( self ) )
        self._has_mousemove_handlers = None
        # Deferred runtime-transparent shapes are collected fresh each frame
        #; drained by renderTransparent.
        self._deferredTransparent: list[Any] = []

        # clear the projection matrix set up by legacy sg
        matrix = self.getModelView()
        self.matrix = matrix

        # Before the scene is walked, not after: sorting a shape asks its
        # appearance for a texture, which compiles one, and how a texture is
        # compiled depends on which pipeline will sample it.
        if self.use_shaders:
            self.shader_program = self.getShaderProgram()
            # Each of these changes how the programs are compiled, and the listing of lights
            # compiles them to see whether they do: it comes last, so they are compiled once.
            self.prepareShadowReads(self.shader_program)
            self.prepareDebugViews(self.shader_program)
            self.prepareToneCurve(self.shader_program)
            # A scene with more lights than the slots has programs of its own.
            self.prepareLightClusters(self.shader_program)
            self.shader_program.compile()
            # Reset the per-frame program-bind cache so a skip can
            # never be based on a program another pass/frame left bound.
            self.shader_program.begin_frame()
            self.shader_mode = True
        else:
            self.shader_mode = False
            self.shader_program = None
        #: The state cache of the context this frame draws in.
        self.pipeline = render_state.cache()
        # What the window system or the application bound since the last frame is asked of the
        # context by the first pass of this one.
        self.pipeline.forget_framebuffers()
        if self.shader_program is not None:
            self.shader_program.pipeline = self.pipeline
            self.pipeline.before_change = self.shader_program.flushDraws
        else:
            self.pipeline.before_change = None

        frames = self.prepareViews()
        self.clearUncovered( context, frames )
        active = self.activeFrame if self.activeFrame is not None else frames[0]
        matrix = active.modelView
        self.stats.shapes = sum( len( frame.toRender ) for frame in frames )

        # Get pick events
        events = context.getPickEvents()
        # pickEnabled=False suppresses the whole selection subsystem; events are
        # already empty (gated in addPickEvent), so only debugSelection remains.
        options = self.frameOptions()
        debugSelection = options.debug_selection

        # Optimize events: filter mouse-move if no handlers, de-duplicate by pixel
        if events:
            events = self._optimizePickEvents(context, events)

        # Keep the id/depth readback warm only while picking is active.
        if events:
            self._pick_warm_frames = self._PICK_WARM_RESET

        # Log pick event count for debugging
        if events:
            log.debug("Render: processing %d pick events", len(events))

        # MRT selection path: resolve picks from the object-id buffer, where
        # the frame's plan says it has one (frameplan.FramePlan.picking).
        picking = self.framePlan.picking
        use_mrt = picking != 'region'
        self.use_async_pick = picking == 'async'
        # Deferred events submitted on earlier frames are dispatched here as soon
        # as their fence signals; this frame's events are submitted after the
        # selection buffer is rendered (see below), so they resolve next frame.
        if self.use_async_pick:
            self.drainAsyncPicks(mode)
        elif use_mrt and events:
            # Synchronous readback of the PREVIOUS frame's buffer (one-frame
            # latency, but a GPU stall per pick).
            self.processPickEventsFromBuffer(mode, events)
            context.pickEvents.clear()
        elif events or debugSelection:
            # Legacy selection path, a view at a time: each event is drawn
            # through the camera of the view it was made in.
            with self.atWindowSize():
                self.selectRenderViews(mode, events, debugSelection)
            context.pickEvents.clear()

        # Load the root
        if not debugSelection:
            self.matrix = matrix
            self.visible = True
            self.transparent = False
            self.lighting = True
            self.textured = True

            # Set up generic "geometric" rendering parameters
            self.pipeline.forget()
            self.pipeline.apply(FRAME_STATE)

            if self.use_shaders:
                shader_program = self.shader_program
                assert shader_program is not None, (
                    'the frame set one where it settled use_shaders')
                # Asked once, before any view confines drawing to its rectangle:
                # building the environment probe renders offscreen.
                lighting = self.iblPrepare()
                # The zone probes this frame's share of captures is for, drawn
                # before anything is drawn that reads them, and before the frame's
                # own shadow maps: a capture draws the maps fitted about it, and the
                # frame's are drawn once, after it, rather than drawn and put back.
                self._frameShadowsPending = True
                try:
                    self.renderZoneProbes(frames, lighting)
                finally:
                    self._frameShadowsPending = False
                # Render shadow maps before binding the MRT selection FBO; the
                # shadow pass binds/unbinds its own depth FBOs and restores state.
                if self.use_shadows:
                    shader_program.use(lit=True)
                    self.renderFrameShadows(self.shadowFrames(frames), active)

                # Render into the MRT selection FBO only while picking is active.
                # Otherwise render straight to the screen: no second render
                # target, no full-buffer readback (a GPU stall), and no blit --
                # all of which are wasted when nothing is querying object IDs.
                selection_buffer = None
                id_map = None
                vp_size = context.getViewPort()

                if use_mrt and self._pick_warm_frames > 0:
                    selection_buffer = self._getSelectionBuffer()
                    if selection_buffer.ensure_size(int(vp_size[0]), int(vp_size[1])):
                        id_map = self._selectionIdMap()
                        selection_buffer.bind()
                        selection_buffer.clear()
                    else:
                        selection_buffer = None

                # The generated cube maps and rendered textures the last
                # frame's shapes wore, before anything reads them.
                self.renderGeneratedTextures(frames, lighting)
                # Every mirror's reflection, for every view, before any view
                # is drawn: they are views of their own, drawn into the
                # reflection atlas, and a view reads them as it shades.
                self.renderReflections(frames, lighting)
                shared: Optional[dict[int, Any]] = None
                self.beginTemporalDraw( frames )
                self.beginMotion( frames )
                try:
                    if self.sharesViews( frames ):
                        for frame in frames:
                            self.applyViewFrame(frame)
                            self._drawBackground(frame)
                        shared = self.renderShared(frames, id_map, lighting)
                    for frame in frames:
                        joined = (shared if shared is not None
                                  and self.polygonMode( frame ) is None else {})
                        self.renderViewShader(frame, id_map, lighting,
                                              background=shared is None,
                                              shared=joined)
                finally:
                    self.endTemporalDraw()
                    self.finishViews()

                from OpenGLContext.scenegraph.pbrmesh import PBRMesh
                # Delete VAOs whose meshes were GC'd since last frame, now
                # that this context is current.
                PBRMesh.flush_pending_deletes(self)

                # Finalize MRT selection buffer: keep the id->path map for next
                # frame's per-pixel pick lookups (read on demand from the FBO --
                # no full-framebuffer readback), then present.
                if selection_buffer is not None and id_map is not None:
                    self._pick_warm_frames -= 1
                    selection_buffer.set_id_map(id_map)
                    selection_buffer.blit_to_screen(int(vp_size[0]), int(vp_size[1]))

                # Async pick: submit this frame's samples now that the id buffer
                # holds this frame's render; they resolve on a later frame with no
                # GPU stall. Always clear the queue so events aren't resubmitted.
                if self.use_async_pick and events:
                    if selection_buffer is not None and id_map is not None:
                        self.submitAsyncPicks(mode, events, id_map)
                    context.pickEvents.clear()

            else:
                # Legacy fixed-function rendering path
                try:
                    for frame in frames:
                        self.renderViewLegacy(frame)
                finally:
                    self.finishViews()
            self.applyViewFrame(active, gl=False)
            # The glow goes on before anything is drawn over the views, and
            # before the frame is presented, so what is on screen is finished.
            if self.framePlan.hdr:
                self._end_bloom()

            # The HUD, the developer overlay and any screen that is open, drawn
            # over the finished frame rather than into the MRT buffer.  Outside
            # the branch above because it belongs to the *frame* and not to
            # either way of filling one: the overlay renderer builds its own
            # program and does not care which path drew the world, and a
            # compatibility-profile context whose menu could not be seen would
            # be a program nobody can use.  See OpenGLContext.ui.screen.
            overlay = getattr(context, 'renderShaderOverlay', None)
            if overlay is not None:
                overlay(self)

        presentFrame( context )
        self.matrix = matrix
        self.shader_mode = False  # Reset after render

    def _beginView( self, frame: 'ViewFrame', background: bool = True ) -> None:
        """Look through ``frame``'s view, clearing its rectangle if ``background``."""
        self.applyViewFrame( frame )
        self.visible = True
        self.transparent = False
        self.lighting = True
        self.textured = True
        self._deferredTransparent = []
        if background:
            self._drawBackground( frame )
        self.matrix = frame.modelView
        polygons = self.polygonMode( frame )
        if polygons is not None:
            immediate.polygon_mode( polygons )

    def _drawBackground( self, frame: 'ViewFrame' ) -> None:
        """Clear the view the pass is looking through to its background.

        A view with a flat background clears to it; any other draws the
        scene's bound ``Background``, which clears as it draws. A layer above
        the bottom of a stack clears the depth buffer within its rectangle,
        and draws its own bound ``Background`` where it binds one; the rest
        of a layer's parts clear nothing.
        """
        part = frame.part
        if part is not None and not part.bottom:
            if not part.first:
                return
            if self.currentBackground() is None:
                render_targets.clear(depth=1.0)
                return
            if self.use_shaders:
                self.shaderBackgroundRender( frame.camera, frame.modelView )
            else:
                self.legacyBackgroundRender( frame.camera, frame.modelView )
            return
        colour = frame.view.style.clear_colour()
        if colour is not None:
            render_targets.clear(color=tuple(colour), depth=1.0)
        elif self.use_shaders:
            self.shaderBackgroundRender( frame.camera, frame.modelView )
        else:
            self.legacyBackgroundRender( frame.camera, frame.modelView )

    def resetMeshDrawState( self ) -> None:
        """Put back the winding and culling a PBR mesh may have changed.

        After each view's geometry, so a mesh's clockwise winding or disabled
        culling never reaches the next view or the next frame. Nothing to do
        for a scene of VRML97 geometry alone.
        """
        from OpenGLContext.scenegraph.pbrmesh import PBRMesh
        PBRMesh.reset_draw_state( self )

    def _endView( self, frame: 'ViewFrame' ) -> None:
        """Undo what :meth:`_beginView` set that the next view must not inherit."""
        if self.polygonMode( frame ) is not None:
            immediate.polygon_mode( PolygonMode.FILL )

    def setupViewLighting( self, matrix: Any, lighting: Optional['Lighting'],
                           fitted: bool = False ) -> None:
        """Put the frame's lights, shadows and environment in ``matrix``'s eye space.

        ``lighting`` is the frame's :meth:`iblPrepare`; ``fitted`` marks the
        view the directional shadow cascades were fitted to.
        """
        shader_program = self.shader_program
        assert shader_program is not None, 'lighting is set up on a program'
        self.setupShaderLights(matrix)
        if self.use_shadows:
            # The maps are made for the layer navigation drives
            if self.drawsShadows():
                self.bindShadowUniforms(fitted=fitted)
            else:
                self.bindNoShadows()
        self.iblSetup(matrix, lighting)
        self.fogSetup()
        shader_program.set_default_material()
        shader_program.set_scene_ambient(self.sceneAmbient())
        self.setupLightGrid()
        self.setupProbeGrid()
        self.setupZones(matrix)

    #: The fill a context that says nothing gets: VRML97's stand-in for the
    #: light a scene with no lamps still shows.
    DEFAULT_AMBIENT: tuple[float, float, float] = (0.2, 0.2, 0.2)
    #: The ``gltf_scene_ambient`` values already reported as unusable.
    _ambientWarned: Any = None

    def sceneAmbient( self ) -> tuple[float, float, float]:
        """The flat fill light the shader adds to everything.

        None in a VRML97 or X3D document, whose ambient light is each light's
        ``ambientIntensity``. A glTF scene is lit by its image-based and
        punctual lights alone, and a flat fill lightens every shadow of a
        scene lit that way, so a glTF
        viewer sets ``context.gltf_scene_ambient`` low or to zero. It is one
        grey level or an RGB colour (extra components are ignored); anything
        else is reported once and :attr:`DEFAULT_AMBIENT` stands.
        """
        if self.x3dLighting():
            # X3D's ambient light is each light's ambientIntensity alone
            return (0.0, 0.0, 0.0)
        amb = getattr(getattr(self, 'context', None), 'gltf_scene_ambient', None)
        if amb is None:
            return self.DEFAULT_AMBIENT
        try:
            values = numpy.asarray(amb, dtype='d').ravel()
        except (TypeError, ValueError):
            values = numpy.zeros(0)
        if len(values) == 1 or len(values) >= 3:
            colour = values[:1].repeat(3) if len(values) == 1 else values[:3]
            if numpy.all(numpy.isfinite(colour)):
                return (float(colour[0]), float(colour[1]), float(colour[2]))
        if self._ambientWarned != repr(amb):
            self._ambientWarned = repr(amb)
            log.warning('context.gltf_scene_ambient is %r, which is neither a grey '
                        'level nor an RGB colour; the default fill is used', amb)
        return self.DEFAULT_AMBIENT

    def renderViewShader( self, frame: 'ViewFrame', id_map: Optional[dict[int, Any]],
                          lighting: Optional['Lighting'] = None, background: bool = True,
                          shared: Mapping[int, Any] = MappingProxyType({}) ) -> None:
        """Draw one view of the frame through the shader passes.

        Everything here is per view because it depends on the camera: the
        background is drawn from it, the lights are put in its eye space, the
        shadow maps are read through it and the shapes are the ones its frustum
        kept. ``lighting`` is the frame's :meth:`iblPrepare`. ``shared`` holds
        each path :meth:`renderShared` has already drawn for every view, by its
        ``id``, which this view leaves out; ``background`` is False where
        the background was drawn before them.
        """
        shader_program = self.shader_program
        assert shader_program is not None, 'shader views are drawn with a program'
        matrix = frame.modelView
        # A layer that is not picked writes no ids: a pick reads through it
        masked = id_map is not None and not self.pickable( frame )
        if masked:
            id_map = None
            self.maskObjectIds( True )
        self._beginView( frame, background )
        try:
            self.setupViewLighting(matrix, lighting, fitted=frame.fitted)
            toRender = ( [ record for record in frame.toRender
                           if shared.get( id( record[4] ) ) is not record[4] ]
                         if shared else frame.toRender )
            # Transmissive (glass) shapes are opaque-alpha but must draw after
            # the opaque scene so they can sample it as a backdrop; split them
            # out of the opaque pass unless transmission is disabled.
            transmissive = (self.transmissiveRecords(toRender)
                            if self.transmissionMode() != 'off' else set())
            scattering = self.shaderRenderScatter(self.scatterRecords(toRender))
            try:
                self._tv_plan = (self.temporalPlan(frame, toRender, self.frameGather(), id_map, shared)
                                 if self.temporalVisibility() else None)
                self.shaderRenderOpaque(toRender, id_map, skip=transmissive)
                self.correctOpaque(toRender, transmissive)
                self.shaderRenderTransmissive(toRender, transmissive, id_map)
            finally:
                self._tv_plan = None
                if scattering:
                    self.endScatter()
            self.shaderRenderTransparent(toRender, id_map)

            self.resetMeshDrawState()
        finally:
            self.clearPlanarReflection()
            self._endView( frame )
            if masked:
                self.maskObjectIds( False )

    def disposeResources( self ) -> None:
        """Release the programs, then what every mixin holds.

        See :mod:`OpenGLContext.passes.disposal`.
        """
        let_go( self, '_shader_program_instance' )
        let_go( self, '_oit_targets' )
        self.__dict__.pop( '_runPlans', None )
        self.shader_program = None
        super().disposeResources()

    def renderViewLegacy( self, frame: 'ViewFrame' ) -> None:
        """Draw one view of the frame through the fixed-function passes."""
        self._beginView( frame )
        try:
            self.legacyLightRender( frame.modelView )
            self.renderOpaque( frame.toRender )
            self.renderTransparent( frame.toRender )
        finally:
            self._endView( frame )

    def legacyBackgroundRender( self, vp: Any, matrix: Any ) -> None:
        """Do legacy background rendering"""
        bPath = self.currentBackground( )
        if bPath is not None:
            # legacy...
            self.matrix = background_matrix(vp.quaternion.matrix(dtype='f'), bPath)
            bPath[-1].Render( mode=self, clear=True )
        else:
            ### default VRML background is black
            render_targets.clear(color=(0.0, 0.0, 0.0, 1.0), depth=1.0)

    def legacyLightRender( self, matrix: Any ) -> None:
        """Do legacy light-rendering operation"""
        id = 0
        for path in self.layerPaths( nodetypes.Light ):
            tmatrix = path.transformMatrix()

            localMatrix = dot(tmatrix,matrix)
            self.matrix = localMatrix
            self.renderPath = path
            #glLoadMatrixf( localMatrix )

            #path[-1].Light( GL_LIGHT0+id, mode=self )
            id += 1
            if id >= (self.MAX_LIGHTS-1):
                break
        if not id:
            # default VRML lighting...
            from OpenGLContext.scenegraph import light
            light.DirectionalLight( direction = (0,0,-1.0))
#            glLoadMatrixf( matrix )
#            l.Light( GL_LIGHT0, mode = self )
        self.matrix = matrix
    
    def applyLegacyLights( self, path: Any, tmatrix: Any, bvolume: Any ) -> None:
        """Switch off the fixed-function lights leaving out the draw of `path`; none here

        The compatibility pass's lights are scoped and bounded per draw
        (:meth:`OpenGLContext.passes.flatcompat.FlatPass.applyLegacyLights`).
        """

    def renderGeometry( self, mvmatrix: Any ) -> None:
        """Draw everything visible from ``mvmatrix``, and nothing else

        A whole frame is more than its geometry -- a background, lights, the
        selection buffer, the overlay.  A caller that wants only the geometry,
        drawn from a matrix of its own choosing, asks for it here: rendering the
        scene from a light's point of view to fill a depth map is what this is
        for.  The ``shadow_1`` tutorial (``tests/tutorials/shadows/shadow_1.py``) walks through it.
        """
        toRender = self.renderSet( mvmatrix )
        self.renderOpaque( toRender )
        self.renderTransparent( toRender )

    def renderOpaque( self, toRender: Sequence[Any] ) -> None:
        """Render the opaque geometry from toRender (in reverse order)"""
        self.transparent = False
        debugFrustum = self.context.contextDefinition.debugBBox
        for key,mvmatrix,_tmatrix,bvolume,path,node in toRender:
            if not key[0]:
                self.matrix = mvmatrix
                self.renderPath = path
#                glMatrixMode(GL_MODELVIEW)
#                glLoadMatrixf( mvmatrix )
                try:
                    node.Render( mode = self )
                    if debugFrustum:
                        bvolume.debugRender( )
                except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                    self.renderFailed( 'opaque', node, err )
    def renderTransparent( self, toRender: Sequence[Any] ) -> None:
        """Render the transparent geometry from toRender (in forward order)"""
        self.transparent = True
        self.forgetOpaqueDepth()
        setup = False
        debugFrustum = self.context.contextDefinition.debugBBox
        try:
            for key,mvmatrix,_tmatrix,bvolume,path,node in toRender:
                if key[0]:
                    if not setup:
                        setup = True
                        self.pipeline.set_blend(BLEND_ALPHA)
                        self.pipeline.set_depth(TRANSPARENT_DEPTH)

                    self.matrix = mvmatrix
                    self.renderPath = path
                    self.compat.load_matrix( mvmatrix )
                    self.applyFixedClipPlanes( path, _tmatrix )
                    self.applyLegacyLights( path, _tmatrix, bvolume )
                    try:
                        node.RenderTransparent( mode = self )
                        if debugFrustum:
                            bvolume.debugRender( )
                    except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                        self.renderFailed( 'transparent', node, err )
        finally:
            self.transparent = False
            self.endFixedClipPlanes()
            if setup:
                self.pipeline.set_blend(None)
                self.pipeline.set_depth(OPAQUE_DEPTH)
        # Draw shapes deferred from the opaque pass.
        self._renderDeferredTransparent()
    def addTransparent( self, other: Any ) -> None:
        """Defer a shape found transparent during the opaque pass.

        `Shape.Render` calls this and returns without drawing when a shape
        statically classed opaque turns out transparent at render time. Record it
        (with the current modelview matrix and path) so `renderTransparent` can
        replay it, instead of silently dropping it for the frame.
        """
        if getattr( self, '_deferredTransparent', None ) is None:
            self._deferredTransparent = []
        self._deferredTransparent.append(
            ( self.matrix, self.renderPath, other ) )

    def _renderDeferredTransparent( self ) -> None:
        """Draw shapes deferred via addTransparent, then clear the queue.

        Self-contained blend setup/teardown so it renders correctly whether or
        not the main transparent loop already ran.
        """
        deferred = getattr( self, '_deferredTransparent', None )
        if not deferred:
            return
        self.transparent = True
        self.pipeline.set_blend(BLEND_ALPHA)
        self.pipeline.set_depth(TRANSPARENT_DEPTH)
        try:
            for matrix, path, shape in deferred:
                self.matrix = matrix
                self.renderPath = path
                self.compat.load_matrix( matrix )
                try:
                    shape.RenderTransparent( mode = self )
                except Exception as err:  # noqa: BLE001 one node's failure must not take the frame with it
                    self.renderFailed( 'deferred transparent', shape, err )
        finally:
            self._deferredTransparent = []
            self.pipeline.set_blend(None)
            self.pipeline.set_depth(OPAQUE_DEPTH)
            self.transparent = False

    def selectRender( self, mode: Any, toRender: Sequence[Any],
                      events: dict[Any, Any], missed: Optional[list[Any]] = None ) -> None:
        """Legacy colour-buffer pick fallback for the core/shader FlatPass.

        Packs the id shifted 12 bits into RGBA (no fixed-function lighting).
        Shared body in :func:`_color_select_render`; ``missed`` as there.
        """
        _color_select_render(
            self, mode, toRender, events,
            id_shift=12, read_alpha=True,
            setup_fixed_function=False, require_pick_enabled=False, missed=missed)

    MAX_LIGHTS = -1

    @functools.cached_property
    def compat(self) -> Any:
        """The fixed-function verbs of the context's backend, found once; see :mod:`OpenGLContext.render.compat`.

        A pass with no context or a context that names no backend (a stand-in for one) answers the backend the thread
        draws with. Raises :class:`~OpenGLContext.render.device.DeviceUnavailable` on a backend with no fixed-function
        pipeline.
        """
        backend = getattr(getattr(self, 'context', None), 'backend', None)
        return render_compat.current() if backend is None else render_compat.of(backend)

    def __call__( self, context: Any ) -> bool:
        """Draw one frame of ``context``'s scene; see :meth:`drawingFrame`.

        The pipeline cache's ``before_change`` hook is the program's ``flushDraws``, set for the frame
        and cleared when it ends, however it ends: the cache outlives the frame and the hook holds the program.
        """
        try:
            with contextresources.frame_key(), self.drawingFrame():
                self.poolingNow = materialpool.pooling( self )
                return self._drawFrame( context )
        finally:
            self.poolingNow = None
            held = self._pipeline
            if held is not None:
                held.before_change = None

    def _drawFrame( self, context: Any ) -> bool:
        """Everything a frame does, from placing the views to presenting it."""
        # These values are temporarily stored locally, we are
        # in the context lock, so we're not causing conflicts
        if self.MAX_LIGHTS == -1:
            self.MAX_LIGHTS = 8 #glGetIntegerv( GL_MAX_LIGHTS )
        self.context = context
        self.cache = context.cache
        self._beginDepthFrame()
        self.walkPending()
        self.placeGlowLights( context )
        self.layoutViews( context )

        # Anything the application pins to the camera -- a first-person weapon,
        # a held tool -- is placed here, in the one window where the view
        # platform is settled and no geometry has been gathered yet. Written
        # any earlier (an idle callback, an event handler) it is posed from the
        # *previous* frame's camera, and the pinned object visibly lags and
        # then catches up as the player moves.
        attach = getattr( context, 'placeViewAttachments', None )
        if attach is not None:
            attach( self )

        # The zones, placed once for the frame: the audio below hears them,
        # and every draw and capture after it is lit by them.
        self.placeZones()

        # Here rather than in Render(): every concrete pass overrides Render()
        # and one of them would eventually forget, leaving a default install
        # silent while a sound played directly through the engine still worked.
        self.renderAudio( context )
        self.renderPhysics( context )

        if self._begin_bloom():
            try:
                self.Render( context, self )
            finally:
                # A frame that stopped short of compositing still has to give
                # the framebuffer back.
                if self.framePlan.hdr:
                    self._end_bloom()
        else:
            self.Render( context, self )
        return True # flip yes, for now we always flip...


    def calculateFrustum( self ) -> Any:
        """Construct our Frustum instance (currently by extracting from mv matrix)"""
        # TODO: calculate from view platform instead
        self.frustum = frustum.Frustum.fromViewingMatrix(
            self.modelproj,
            normalize = 1
        )
        return self.frustum
    
    def getProjection( self ) -> Any:
        """Retrieve the projection matrix for the rendering pass"""
        return self.projection
    def getViewport( self ) -> Any:
        """Retrieve the viewport parameters for the rendering pass"""
        return self.viewport
    def getModelView( self ) -> Any:
        """Retrieve the base model-view matrix for the rendering pass"""
        return self.modelView
    
    def setViewPlatform( self, vp: Any ) -> None:
        """Set our view platform"""
        self.viewPlatform = vp
        self.projection = vp.viewMatrix().astype('f')
        self.modelView = vp.modelMatrix().astype('d')
        self.modelproj = dot( self.modelView, self.projection )
        self.matrix = None

