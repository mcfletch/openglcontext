"""A viewer you can embed, for whatever the adapters can open.

:class:`ViewerContext` opens a source -- from disk or over http(s) -- and shows
it: lit by its own lights or by a default rig, against the environment its
metals reflect, framed so the whole thing is visible, with its cameras and
animations reachable and walkable if you want to walk it.  ``oglc-view`` is this
class plus a command line.

    from OpenGLContext.viewer import ViewerContext, ViewerOptions

    class MyViewer(ViewerContext):
        options = ViewerOptions(source='model.glb', physics=True)

    MyViewer.ContextMainLoop()

Which format a source is in is not this module's business: a
:class:`~OpenGLContext.viewer.adapters.base.SceneAdapter`, chosen from the
source itself, reads the file and answers the handful of questions asked of
every scene.  Adding a format is writing one of those, not editing this.

Everything the viewer can be told is a
:class:`~OpenGLContext.viewer.options.ViewerOptions` field.  What it *does* is a
handful of methods meant to be overridden:

``prepareSource()``
    Where the scene comes from.  A browser that walks a catalogue has no single
    source and overrides this to nothing.
``requestInitialScene()``
    What to load first.  :meth:`requestSource` reads a source in the background
    through the context's :class:`~OpenGLContext.loaders.sceneloader.SceneLoader`,
    and :meth:`requestScene` runs a producer of your own the same way.
``loadScene()``
    Read the scene now, on the calling thread, which a capture needs.
``buildScenegraph(scene)``
    Turn a loaded scene into ``self.sg``.  Called again for each new model.
``onSceneReady()``
    Just after a scene has been built, on the render thread.
``buildPhysicsWorld()``
    What the walking avatar stands on, if not the shapes of ``self.sg``.

The pieces underneath are useful on their own and live beside this module:
:mod:`~OpenGLContext.viewer.adapters` (what a source is and how to read it),
:class:`~OpenGLContext.loaders.sceneloader.SceneLoader` (loading without freezing),
:mod:`~OpenGLContext.viewer.framing` (where to put the camera),
:mod:`~OpenGLContext.viewer.environment` (sky and skybox),
:mod:`~OpenGLContext.viewer.capture`, and
:class:`~OpenGLContext.move.physicswalk.PhysicsWalkMixin`, which every
interactive context has.

See [docs/gltf.rst](../../docs/gltf.rst).
"""
import os
from collections.abc import Callable
from typing import (
    TYPE_CHECKING, Any, Dict, List, NamedTuple, Optional, Sequence, Tuple, cast,
)

from vrml.field import Field
from vrml.protofunctions import getField

from OpenGLContext import renderoptions
from OpenGLContext.context import MultiViewContext
from OpenGLContext.scenegraph.light import DirectionalLight, Light, PointLight
from OpenGLContext.scenegraph.scenegraph import SceneGraph
from OpenGLContext.scenegraph.transform import Transform
from OpenGLContext.viewer import commentary
from OpenGLContext.viewer import debug
from OpenGLContext.viewer import environment as env
from OpenGLContext.viewer import framing
from OpenGLContext.loaders.sceneloader import LoadRequest, SceneLoader
from OpenGLContext.viewer.adapters import (
    SceneAdapter, UnknownSourceType, adapter_for, adapter_named,
)
from OpenGLContext.video.recorder import RecordingMixin
from OpenGLContext.viewer.capture import SettleCaptureMixin
from OpenGLContext.viewer.options import PlacedLight, ViewerOptions
from OpenGLContext.viewer.caption import CaptionMixin
from OpenGLContext.viewer.screens import ViewerScreensMixin
from OpenGLContext.multiview.grid import Grid
from OpenGLContext.viewer.source import (
    UnknownMember, declare_content_roots, resolve_source,
)

# ViewerContext is built by the module __getattr__ at the end of this file
# rather than defined here, so that importing this module chooses no window
# system; see it for why.
__all__ = ['KeyBinding', 'SceneViewerMixin', 'ViewerContext']  # noqa: F822 ViewerContext comes from __getattr__

#: How fast the turntable turns, in radians per second.
TURNTABLE_RATE = 0.5
#: Longest animation step taken from wall time, so a stall does not jump the pose.
MAX_ANIMATION_STEP = 0.1

#: The framed radius the default movement speeds are meant for.  Speeds are in
#: scene units a second, so a scene very much larger than this is crossed at a
#: crawl until they grow with it -- a city-sized 3D Tiles dataset at the default
#: eight units a second takes half an hour to fly across, which is slower than
#: anything streaming in can be noticed happening.  Scenes at or below this size
#: keep the speeds they have always had.
MOVEMENT_REFERENCE_RADIUS = 80.0

#: Modifier states, in the order a keyboard event reports them.  Naming them is
#: worth it: the two that are not shift are one position apart and a binding that
#: asks for the wrong one is silent rather than wrong.
NO_MODIFIERS = (False, False, False)
CONTROL = (False, True, False)


def _holder(definition: Any, name: str) -> Tuple[Any, str]:
    """``(node, field)``: the node holding the field ``name``, which is the definition or, for ``group.field``, one of its nodes."""
    group, dot, leaf = name.rpartition('.')
    return (getattr(definition, group), leaf) if dot else (definition, name)


def _isSet(definition: Any, name: str) -> bool:
    """Whether a definition's field holds a value rather than its default.

    ``name`` is ``group.field`` for a field of a settings node.  Reading the field would run its default and settle it, so the field
    is asked instead.
    """
    definition, name = _holder(definition, name)
    declared = getField(definition, name)
    return isinstance(declared, Field) and bool(declared.fhas(definition))


#: The :class:`ContextDefinition` field each rendering option of the viewer sets.
RENDER_FIELDS = (('screen_reflections', 'reflections.method'), ('ambient_occlusion', 'occlusion.method'))


def _render_value(option: str, value: Any) -> str:
    """The method a viewer option's value names: ``screen_reflections`` is a switch, the others a method already."""
    if option == 'screen_reflections':
        return 'screen' if value else 'off'
    return str(value)


def _traced(name: str) -> bool:
    """Whether the run asks for rays for the method ``name``, which a scene's screen-space setting does not replace."""
    return renderoptions.option_choice(None, name) == 'rays'


class KeyBinding(NamedTuple):
    """One key the viewer answers to.

    ``method`` is named rather than bound so the table can be a class attribute:
    the function to call is the one on *this* viewer, found when the callbacks
    are set up.  ``description`` says what the key does, in a form fit to list.
    """

    name: str
    method: str
    description: str
    modifiers: Tuple[bool, bool, bool] = NO_MODIFIERS
    #: Key state to answer to: 0 is the release.  Every one of these does a
    #: discrete thing once, and a held key repeats around twenty times a second
    #: -- twenty models loaded, twenty cameras past the one wanted.  The release
    #: happens exactly once however long the key is down.
    state: int = 0


if TYPE_CHECKING:
    class _Host:
        """What every interactive context brings that this mix-in refines.

        :class:`SceneViewerMixin` overrides these and calls up to them, so they
        have to be declared somewhere the mix-in can see. The movement two come
        from :class:`~OpenGLContext.move.physicswalk.PhysicsWalkMixin` and
        :class:`~OpenGLContext.move.viewplatformmixin.ViewPlatformMixin` in the
        assembled context, the views from
        :class:`~OpenGLContext.multiview.mixin.MultiViewMixin`, and the frame
        two from the context itself.
        """

        multiViewArrangement: str
        movementManager: Any
        def frameViews(self) -> bool: ...

        @classmethod
        def resolveDefinition(cls, definition: Any = None,
                              **named: Any) -> Any: ...
        def physicsAvatarScale(self, low: Any, high: Any) -> float: ...
        def setMovementManager(self, manager: Any) -> None: ...
        def cycleMovementMode(self, event: Any = None) -> Any: ...
        physicsPlatform: Any
        def onPhysicsModeChanged(self) -> None: ...
        def forgetPhysicsWorld(self) -> None: ...
        def setupCallbacks(self) -> None: ...
        def presentFrame(self) -> Any: ...
else:
    _Host = object

class SceneViewerMixin( CaptionMixin,
                       SettleCaptureMixin, RecordingMixin,
                       ViewerScreensMixin, _Host):
    """Showing one scene: assembly, cameras, animation and the caption.

    Four views of it as well as one: the navigation it declares
    (:meth:`viewerNavigation`) puts the plan and two elevations beside the
    camera this already had, and ``v`` switches between them. The viewer's own
    camera is what the perspective view draws through, so the model's
    cameras, the turntable and the fly-through move that view in either
    arrangement.
    """

    #: What to show and how.  A class attribute so a subclass can simply set it.
    options: ViewerOptions = ViewerOptions()
    #: The near plane walking replaced; a camera pose sets its own.
    _flyNear: Optional[float]
    #: A viewer opens on the scene; :kbd:`Alt+f` brings up the overlay.
    debugOverlayStartsVisible = False
    #: The metallic/roughness pass, because a glTF material has nothing to say
    #: to any other one, and the default rig's sun is sized for it.  Declared on
    #: the class so a view embedded in another program's window draws with it
    #: as ``oglc-view`` does, with no environment variable to set first.
    renderer: Optional[str] = 'pbr'

    @classmethod
    def resolveDefinition(cls, definition: Any = None, **named: Any) -> Any:
        """The context's definition, carrying the viewer's rendering settings.

        :attr:`options` choose shadows, screen-space reflections, ambient
        occlusion and the ambient scale where they say anything.  Where they do not, ``OPENGLCONTEXT_IBL_INTENSITY`` is left
        to supply the ambient scale, and failing that it is
        :data:`~OpenGLContext.viewer.environment.VIEWER_IBL_INTENSITY`.  The
        built-in studio is the environment a model is shown in, so it is not
        dimmed under the viewer's lights: ``iblStudioFill`` is
        :data:`~OpenGLContext.viewer.environment.VIEWER_STUDIO_FILL` where
        nothing else sets it.  ``--lights off`` turns the ``headlight`` off.
        A field the definition passed in already sets is left as it is.
        """
        resolved = super().resolveDefinition(definition, **named)
        options = cls.options
        if not _isSet(resolved, 'navigation'):
            resolved.navigation = cls.viewerNavigation()
        if options.shadows is not None and not _isSet(resolved, 'shadows'):
            resolved.shadows = options.shadows
        for option, name in RENDER_FIELDS:
            value = getattr(options, option)
            if value is not None and not _isSet(resolved, name) and not _traced(name):
                setattr(*_holder(resolved, name), _render_value(option, value))
        if not _isSet(resolved, 'iblIntensity'):
            if options.ibl_intensity is not None:
                resolved.iblIntensity = options.ibl_intensity
            elif not renderoptions.env_text_once('OPENGLCONTEXT_IBL_INTENSITY').strip():
                resolved.iblIntensity = env.VIEWER_IBL_INTENSITY
        if (not _isSet(resolved, 'iblStudioFill')
                and not renderoptions.env_text_once('OPENGLCONTEXT_IBL_STUDIO_FILL').strip()):
            resolved.iblStudioFill = env.VIEWER_STUDIO_FILL
        # No light added means none: a scene lit only by its glowing surfaces or its environment is not given the headlight.
        if options.lights == 'off' and not _isSet(resolved, 'headlight'):
            resolved.headlight = 'off'
        return resolved

    @classmethod
    def viewerNavigation(cls) -> Any:
        """The navigation a viewer declares: the classic one, and one view or four.

        The user steps through the movement modes with ``m`` and through the
        arrangements with ``v``; the views' furniture is up except in a
        capture or a recording, since what comes out of those is the scene
        rather than the interface.  The arrangement opened in is the
        ``--views`` option's, else :attr:`multiViewArrangement`.  The modes
        that move a body are declared once the context is built
        (:meth:`declareMovementModes`).
        """
        from OpenGLContext.move.navigationdefinition import Navigation
        from OpenGLContext.multiview.mixin import quadViews

        options = cls.options
        recording = bool(options.capture or options.capture_video)
        return Navigation(
            modes=['examine'], modeSwitching=['keys'],
            views=quadViews(
                arrangement=str(options.views or cls.multiViewArrangement),
                switching=['keys'] if recording else ['keys', 'controls']))

    #: Resolved scene source (path or URL).
    source: Optional[str] = None
    #: What library entries have replaced on the context definition.
    _displaced: Optional[Dict[str, Any]] = None
    #: How to read it.  Chosen from the source by :meth:`prepareSource`; a host
    #: with scenes of its own sets one directly.
    adapter: SceneAdapter = SceneAdapter()
    #: ``Viewpoint`` nodes for the model's own cameras, in document order.
    viewpoints: List[Any]
    #: The scene as the adapter loaded it, kept because it is what knows how to
    #: build an animation player wired to its own skins and morph targets.
    scene: Any = None
    #: Whether a scene has been built, as opposed to the empty one shown while
    #: the first is read.
    sceneLoaded: bool = False
    #: The load in flight.  A new one cancels it, so what ends up on screen is
    #: the scene asked for last and not whichever finished last.
    _sceneRequest: Optional[LoadRequest] = None

    #: Radius of the loaded model, which sizes the framing and the light rig.
    radius: float = 1.0
    #: The transform the whole model hangs from, and which the turntable turns.
    modelTransform: Optional[Transform] = None
    #: Which of them is bound.
    cameraIndex: int = 0

    #: The options this viewer started with, before any library entry's.
    _baseOptions: Optional[ViewerOptions] = None
    #: The fly-through: the scene's viewpoints as poses, made on first use;
    #: when the walk along them began; and whether its end has been drawn.
    _flyPath: Any = None
    _flyStart: float = 0.0
    _flyDone: bool = False
    #: The walk along a route file (:mod:`OpenGLContext.viewer.walkroute`): the
    #: route, read on first use; when the walk began, None while the dataset is
    #: still arriving; and the frames in a row it has been settled for.
    _walk: Any = None
    _walkStart: Optional[float] = None
    _walkSettled: int = 0
    #: The garbage collector's pacing across the load, which freezes what the program holds once the source has settled
    #: (:class:`OpenGLContext.gcpacing.Settling`); made by the first idle frame.
    _settling: Any = None
    #: The shelf, built on first use.
    _library: Any = None
    #: The library entry currently open, or None when the source came from
    #: somewhere else.  It is what PageUp/PageDown step along.
    libraryEntry: Any = None

    if TYPE_CHECKING:
        sceneLoader: SceneLoader
        sg: Any
        platform: Any
        contextDefinition: Any
        physicsYaw: float
        physicsWalking: bool

        def addEventHandler(self, eventType: str, *arguments: Any,
                            **named: Any) -> Any: ...
        def triggerRedraw(self, force: int = 0) -> Any: ...
        def mark(self, name: str, /, **fields: Any) -> None: ...
        def OnQuit(self, event: Any = None) -> None: ...
        def getSceneGraph(self) -> Any: ...
        def getViewPlatform(self) -> Any: ...
        def setupPhysics(self, enable: bool = False) -> bool: ...
        def enablePhysics(self, on: bool = True) -> bool: ...
        def stepPhysics(self, dt: Optional[float] = None) -> None: ...
        def getNavigation(self) -> Any: ...

    # -- start-up ---------------------------------------------------------
    def OnInit(self) -> None:  # pragma: no cover - live GL context setup
        self.viewpoints = []
        self.cameraIndex = 0
        self.modelTransform = None
        self._cameraNames: List[str] = []
        self._turntableStart = self._now()
        self._hooksStart = self._now()
        self._flyPath = None
        self._flyStart = self._now()
        self._flyDone = False
        self._defaultModelRotation: Sequence[float] = (0, 1, 0, 0.0)
        self._animations: List[Any] = []
        self._animationNames: List[str] = []
        self._animationIndex = 0
        self._animationPlaying = self.options.animate
        self._animationClock = 0.0
        self._animationLast: Optional[float] = None
        self._player: Any = None
        self.setupCaption()
        self.prepareSource()
        self.setupRecording(
            self.options.capture_video,
            fps=self.options.video_fps,
            seconds=self.options.video_seconds,
            size=self.options.size,
        )
        self.setupCapture(self.options.capture, self.options.capture_delay,
                          self.options.frames)
        # Neither a screenshot nor a recording carries the caption: it
        # names the file and the controls, which is for somebody driving
        # the viewer rather than for what comes out of it.
        self.showCaption(not self.capturing and not self.recording)
        if not self.capturing:
            debug.install(self)
            self.setupScreens()
        if self.capturing:
            # A capture has to be deterministic, and the settle logic has to see
            # the model, so it is loaded before the loop starts rather than
            # alongside it.
            from time import perf_counter
            started = perf_counter()
            scene = self.loadScene()
            self.loadSeconds = round(perf_counter() - started, 3)
            if scene is not None:
                self.buildScenegraph(scene)
                self.sceneLoaded = True
            elif getattr(self, 'sg', None) is None:
                self.sg = SceneGraph(children=[])
            self.setupWalking()
        else:
            # Show an empty scene at once and pull the model in behind it, so the
            # window is never frozen on a download.
            self.sg = SceneGraph(children=[])
            self.setupWalking()
            self.requestInitialScene()

    # -- where the scene comes from ---------------------------------------
    def prepareSource(self) -> None:
        """Resolve :attr:`source` and :attr:`adapter` from the options.

        **Nothing to open is not an error**: a viewer with no source shows its
        library instead, which is what makes ``oglc-view`` on its own a program
        rather than a usage message.  A source that was *named* and cannot be
        opened is an error, and it exits saying what it can open -- the answer
        to "not that" is usually "then what".

        A subclass that gets its scenes elsewhere -- a catalogue, a generator --
        overrides this.
        """
        try:
            declare_content_roots(self.options.content_roots)
        except ValueError as error:
            commentary.warn("ERROR: %s\n" % (error,))
            raise SystemExit(2) from None
        named = self.options.source or os.environ.get('GLTF')
        try:
            self.source = resolve_source(named)
        except UnknownMember as error:
            commentary.warn("ERROR: %s\n" % (error,))
            raise SystemExit(2) from None
        if self.source is None:
            if named:
                commentary.warn("ERROR: file not found: %s\n" % (named,))
                raise SystemExit(2)
            return
        try:
            self.adapter = (adapter_named(self.options.format)
                            if self.options.format
                            else adapter_for(self.source))
        except UnknownSourceType as error:
            commentary.warn("ERROR: %s\n" % (error,))
            raise SystemExit(2) from None

    def loadScene(self) -> Any:
        """Read the scene to show, here and now, as a :class:`ViewerScene`.

        On the calling thread: for a capture, which has to have the model
        before the first frame.  The window's own loads go through
        :meth:`requestSource`.
        """
        commentary.say("Loading %s ...\n" % self.source)
        request = self.sceneLoader.load_now(
            cast(str, self.source), reader=self.adapter, options=self.options)
        return self.adapter.present(request.result)

    def requestInitialScene(self) -> None:
        """Start loading whatever is shown first, if there is anything."""
        if self.source is None:
            return
        self.requestSource(self.source)

    # -- opening something else -------------------------------------------
    def openSource(self, source: str, format: Optional[str] = None) -> bool:
        """Show ``source`` instead of what is showing.  False if it cannot.

        The load runs in the background like the first one does, so the window
        keeps drawing the scene it already has while the next one arrives, and
        :meth:`requestSource` drops a load that a later one has overtaken, which
        is what makes clicking quickly through a library safe.
        """
        try:
            resolved = resolve_source(source)
        except UnknownMember as error:
            self.overlayError = True
            self.overlayText = "%s" % (error,)
            commentary.warn("ERROR: %s\n" % (error,))
            return False
        if resolved is None:
            self.overlayError = True
            self.overlayText = "Not found: %s" % (source,)
            commentary.warn("ERROR: file not found: %s\n" % (source,))
            return False
        try:
            adapter = (adapter_named(format) if format
                       else adapter_for(resolved))
        except UnknownSourceType as error:
            self.overlayError = True
            self.overlayText = "%s" % (error,)
            commentary.warn("ERROR: %s\n" % (error,))
            return False
        self.source, self.adapter = resolved, adapter
        # Opening a source directly -- a typed address, a file on the command
        # line -- is leaving the shelf behind, so there is no longer a list to
        # step along.  openEntry sets it again straight after this.
        self.libraryEntry = None
        self.requestSource(resolved)
        return True

    def openEntry(self, entry: Any) -> bool:
        """Show a :class:`~OpenGLContext.viewer.library.Entry` from the library.

        The entry's own options are applied first -- the roster records how each
        scene has to be shown, and a model framed for one is framed wrongly for
        the next -- and they are applied to a *fresh* copy of the options the
        viewer started with, so nothing accumulates as someone browses.
        """
        named = dict(entry.options)
        if self.baseOptions.rays:
            # The traced view has reflections and occlusion of its own.
            for option, _field in RENDER_FIELDS:
                named.pop(option, None)
        self.options = self.baseOptions.replace(**named)
        opened = self.openSource(entry.source)
        if opened:
            self.libraryEntry = entry
            self._applyEntryRendering(named)
        return opened

    def _applyEntryRendering(self, named: Dict[str, Any]) -> None:
        """Set the running context's rendering fields to what an entry names.

        A field no entry names is left alone. One an earlier entry set is given
        back the value it had before that entry.
        """
        definition = getattr(self, 'contextDefinition', None)
        if definition is None:
            return
        for option, name in RENDER_FIELDS:
            node, leaf = _holder(definition, name)
            if option in named:
                if name not in self._displacedRendering and _traced(name):
                    continue
                self._displacedRendering.setdefault(name, getattr(node, leaf))
                setattr(node, leaf, _render_value(option, named[option]))
            elif name in self._displacedRendering:
                setattr(node, leaf, self._displacedRendering.pop(name))

    @property
    def _displacedRendering(self) -> Dict[str, Any]:
        """The values :meth:`_applyEntryRendering` has replaced, by field name."""
        if self._displaced is None:
            self._displaced = {}
        return self._displaced

    @property
    def baseOptions(self) -> ViewerOptions:
        """The options this viewer was configured with, before any entry's.

        Remembered on first use, since :meth:`openEntry` overwrites
        :attr:`options` and would otherwise fold each entry's framing into the
        next one's starting point.
        """
        if self._baseOptions is None:
            self._baseOptions = self.options.replace()
        return self._baseOptions

    def stepLibrary(self, delta: int) -> None:
        """Open the next entry along in the list the current one came from.

        Its own **category**, since that is the list that was being browsed,
        and wrapping, so the end is not a dead stop.

        Nothing happens when the current scene did not come from the shelf --
        a file named on the command line, an address typed into the menu --
        because there is no list it is part of.
        """
        entry = self.libraryEntry
        if entry is None:
            return
        shelf = self.viewerLibrary().inCategory(entry.category)
        if not shelf:
            return
        try:
            index = [item.name for item in shelf].index(entry.name)
        except ValueError:
            index = 0
        self.openEntry(shelf[(index + delta) % len(shelf)])

    def nextInLibrary(self, event: Any = None) -> None:
        self.stepLibrary(1)

    def previousInLibrary(self, event: Any = None) -> None:
        self.stepLibrary(-1)

    # -- what it can offer to open ----------------------------------------
    def viewerLibrary(self) -> Any:
        """The shelf this viewer offers.  Override to curate your own.

        Built once and kept, because the pictures are filled in from a catalogue
        that has to be fetched and nobody wants to wait for it twice.
        """
        if self._library is None:
            from OpenGLContext.viewer.library import default_library
            self._library = default_library()
        return self._library

    def loadingLabel(self) -> str:
        """What the caption says while the first model is on its way."""
        return "Loading %s ..." % os.path.basename(self.source or 'scene')

    # -- the handover from the loader thread ------------------------------
    def requestSource(self, source: str, label: Optional[str] = None) -> None:
        """Read ``source`` with :attr:`adapter` in the background and show it.

        The scene reaches :meth:`applyLoadedScene` on the render thread, or the
        exception reading it raised reaches :meth:`applyFailedLoad`; the window
        draws what it already has meanwhile.  One scene is being loaded at a
        time: a request cancels the one before it, so someone paging through a
        catalogue faster than it downloads ends on the model they stopped on.
        ``label`` is what the caption says meanwhile, by default
        :meth:`loadingLabel`.
        """
        commentary.say("Loading %s ...\n" % source)
        self._supersede()
        label = label if label is not None else self.loadingLabel()
        self.onSceneLoading(label)
        self._sceneRequest = self.sceneLoader.load(
            source, reader=self.adapter, options=self.options, label=label,
            on_loaded=self._sourceArrived, on_failed=self._sceneFailed)

    def requestScene(self, produce: Callable[[], Any], label: str = '') -> None:
        """Load a scene that is not a source, and show it when it arrives.

        ``produce`` is a no-argument callable run on a worker: it builds the
        :class:`ViewerScene` and **must not touch GL**.  Otherwise as
        :meth:`requestSource`.
        """
        self._supersede()
        self.onSceneLoading(label)
        self._sceneRequest = self.sceneLoader.submit(
            produce, label=label,
            on_loaded=self._sceneArrived, on_failed=self._sceneFailed)

    def _supersede(self) -> None:
        if self._sceneRequest is not None:
            self._sceneRequest.cancel()

    def _sourceArrived(self, request: LoadRequest) -> None:
        try:
            scene = self.adapter.present(request.result)
        except Exception as error:      # a result that cannot be shown is a failed load
            self.applyFailedLoad(error)
            return
        self.applyLoadedScene(scene)

    def _sceneArrived(self, request: LoadRequest) -> None:
        self.applyLoadedScene(request.result)

    def _sceneFailed(self, request: LoadRequest) -> None:
        self.applyFailedLoad(request.error)

    def onSceneLoading(self, label: str) -> None:
        """A load has started: show ``label`` while it is read."""
        self.overlayText = label
        self.overlayError = False

    def applyLoadedScene(self, scene: Any) -> None:
        self.buildScenegraph(scene)
        self.onSceneReady()

    def applyFailedLoad(self, error: Optional[BaseException]) -> None:
        if getattr(self, 'sg', None) is None:
            self.sg = SceneGraph(children=[])
        self.overlayError = True
        message = str(error).splitlines()[0][:60] if error else 'load failed'
        self.overlayText = "FAILED: %s" % message
        commentary.warn("Load failed: %s\n" % (error,))

    def onSceneReady(self) -> None:
        """A scene has been built.  Give walking a world to work with.

        The avatar is taken out of the world rather than kept, because it was
        stood on the model that has just been replaced.
        """
        first = not self.sceneLoaded
        self.sceneLoaded = True
        if self.capturing or not self.options.physics:
            return
        self.forgetPhysicsWorld()
        if not self.enablePhysics(True) and first:
            commentary.say("Physics: no walkable geometry; using free-fly.\n")

    # -- assembling the scene ---------------------------------------------
    def buildScenegraph(self, scene: Any) -> None:
        """(Re)build ``self.sg`` from a loaded scene.

        Safe to call again with another scene, which is how a catalogue browser
        swaps models.

        A scene with cameras of its own is shown **where it was authored**, since
        those camera poses are in its own space and re-centring would leave them
        pointing at nothing.  So is one the adapter says must not be moved -- a
        world, whose ground plane is at y=0.  Anything else is a model: centred
        and turned to :attr:`ViewerOptions.yaw` so it is seen from
        three-quarters on.
        """
        self.scene = scene
        self.radius = scene.radius or 1.0
        self._hooksStart = self._now()
        # A new scene brings its own viewpoints, and its walk along them starts
        # now rather than when the viewer did.
        self._flyPath = None
        self._flyStart = self._now()
        self._flyDone = False
        # A dataset the viewer may not re-centre is a world -- its coordinates
        # are the world's and the camera flies about inside it -- so walking
        # drops in from wherever the camera got to.
        self.physicsDropIn = not self.adapter.recentres
        # How big the world is is only known once a scene has been framed, and
        # the speeds it is moved through follow from that.
        self.declareMovementModes()
        self.scaleMovementSpeeds()
        self._applyExposure(scene)
        self._applyMirrors(scene)
        self._cameraNames = [(camera.get('name') or 'camera')
                             for camera in scene.cameras]
        use_cameras = (not self.options.no_cameras) and bool(scene.viewpoints)

        children: List[Any] = []
        backdrops = self.backdropFor(scene)
        children.extend(backdrops)

        if use_cameras or not self.adapter.recentres:
            self.modelTransform = Transform(children=[scene.group])
            self._defaultModelRotation = (0, 1, 0, 0.0)
            children.append(self.modelTransform)
            if use_cameras:
                children.extend(scene.viewpoints)
                self.viewpoints = list(scene.viewpoints)
            else:
                self.viewpoints = []
        else:
            cx, cy, cz = scene.center
            centred = Transform(translation=(-cx, -cy, -cz), children=[scene.group])
            self._defaultModelRotation = (0, 1, 0, self.options.yaw)
            self.modelTransform = Transform(rotation=self._defaultModelRotation,
                                            children=[centred])
            children.append(self.modelTransform)
            self.viewpoints = []

        children.extend(self.lightsFor(scene))
        children.extend(self.sunLightsFor(backdrops))
        # Rules the orthographic views of the four; draws nothing in one view.
        children.append(Grid())
        self.sg = SceneGraph(children=children)
        self.setupAnimation(scene)

        if use_cameras:
            commentary.say("Found %d camera(s); PageUp/PageDown to cycle.\n"
                             % len(self.viewpoints))
            self.selectInitialCamera()
        else:
            self.frameModel(self.radius)
            self.reportStrays(scene)
        self.startSceneViews()
        self.updateOverlay()

    def startSceneViews(self) -> None:
        """Fit the plan and the elevations to what has just been loaded.

        Called for each scene the window opens, so a catalogue browser moving
        from model to model gets every view fitted to what is on screen now.
        The views themselves are made in :meth:`OnInit`, where there is a
        window to place them in.
        """
        self.frameViews()

    @staticmethod
    def reportStrays(scene: Any) -> None:
        """Say when the fit ignored geometry the file left far outside the model.

        The camera is framed on the model rather than on everything the file
        draws (see
        :func:`~OpenGLContext.loaders.gltf.transforms.framing_bounds`), so a
        part stranded a hundred model-widths away is still rendered but starts
        off screen.  Saying so is the difference between a model that looks
        complete and one the user goes looking through for what is missing.
        """
        strays = getattr(scene, 'strays', 0)
        if strays:
            commentary.say(
                "Framed on the model: %d part(s) of this file sit up to %.0f times "
                "its size away and start out of view.\n"
                % (strays, getattr(scene, 'stray_reach', 0.0)))

    def _applyMirrors(self, scene: Any) -> None:
        """Make the materials :attr:`ViewerOptions.mirrors` names mirrors, and report the names the scene has no material of."""
        if not self.options.mirrors:
            return
        from OpenGLContext.scenegraph.mirrorhooks import mark_mirrors  # noqa: PLC0415 only where mirrors are named
        for name in mark_mirrors(getattr(scene, 'materials', None) or {}, self.options.mirrors):
            commentary.warn('--mirror %s: the scene has no material of that name\n' % (name,))

    def _applyExposure(self, scene: Any) -> None:
        """Publish the exposure and ambient the PBR pass reads off this context.

        The loader's light meter is for a **self-lit scene on black**, whose own
        punctual lights would otherwise clip.  Shown against an environment that
        environment is the key light instead, and the punctual-only reading is
        then badly wrong -- a lamp whose bulb sits at its own centre meters an
        absurd illuminance and crushes the scene to nothing -- so the metered
        stop-down applies only in the black-background case.

        glTF has no ambient term at all; it is zeroed so a self-lit scene reads
        dark with crisp lights rather than washed flat.

        A baked scene's document may give the exposure its lightmaps are metered
        to (the glTF scene's ``extras.OGLC_exposure``); that applies whatever the
        backdrop, since the light it holds is the scene's own.

        An exposure the options give (``--exposure``) is drawn in place of the
        metered one: a picture compared with one shot at a known exposure.
        """
        metered = float(getattr(scene, 'exposure', 1.0))
        baked = getattr(scene, 'baked_exposure', None)
        given = getattr(self.options, 'exposure', None)
        if given is not None:
            camera = float(given)
        else:
            camera = metered if self.options.background == 'none' else 1.0
        self.gltf_exposure = camera * (baked or 1.0)
        self.gltf_scene_ambient = 0.0

    # -- the backdrop -----------------------------------------------------
    def backdropFor(self, scene: Any) -> List[Any]:
        """The ``Background`` to add, per :attr:`ViewerOptions.background`.

        Nothing, when the scene brought its own: a VRML world is authored
        complete, and a second ``Background`` beside its sky is not a second sky
        but a fight over which of the two is bound.  An explicit
        ``--background`` still wins, since asking for one is asking to replace
        whatever was there.  The sky of an ``--environment`` panorama is drawn at
        the environment's strength (:func:`~OpenGLContext.viewer.environment.environment_strength`).
        """
        spec = self.options.background
        if spec is None and env.count_backgrounds(scene.group):
            return []
        backdrop = env.background_for(spec, commentary.warn, sun_light=self.options.sun_light,
                                      strength=env.environment_strength(self.options.ibl_intensity))
        return [backdrop] if backdrop is not None else []

    def sunLightsFor(self, backdrops: List[Any]) -> List[Any]:
        """The sun of the backdrop's panorama as a directional light, per :attr:`ViewerOptions.sun_light`.

        Its illuminance is scaled as the image-based light is (``iblIntensity``), so the sun and the sky keep the shares of the
        light they have in the panorama.
        """
        if not self.options.sun_light:
            return []
        intensity = renderoptions.option_number(self, 'iblIntensity')
        found = [backdrop.sunLightNode(intensity=intensity) for backdrop in backdrops if hasattr(backdrop, 'sunLightNode')]
        return [light for light in found if light is not None]

    # -- lighting ---------------------------------------------------------
    def lightsFor(self, scene: Any) -> List[Any]:
        """The lights to add, per :attr:`ViewerOptions.lights`.

        ``auto`` leaves a scene that lights itself alone and rigs one that does
        not, so nothing is ever shown in the dark and nothing authored is
        overridden.  :attr:`ViewerOptions.point_lights` are added whatever the
        mode says.
        """
        placed = [self.placedLight(light) for light in self.options.point_lights]
        mode = self.options.lights
        if mode == 'off':
            return placed
        found = env.count_lights(scene.group)
        if mode == 'auto' and found:
            commentary.say("Found %d light(s) in the file; using them.\n" % found)
            return placed
        commentary.say("Adding a default sun + fill rig.\n")
        return self.defaultLights(self.radius) + placed

    #: Warm white, about 2700 K: the colour of an incandescent lamp.
    PLACED_LIGHT_COLOR = (1.0, 0.8, 0.6)

    @classmethod
    def placedLight(cls, light: PlacedLight) -> PointLight:
        """The PointLight for one of :attr:`ViewerOptions.point_lights`.

        Inverse-square, as a glTF point light is.  It casts no shadow, so an
        interior can have a lamp in every corner for the price of the lighting
        alone.
        """
        return PointLight(location=light.location, color=cls.PLACED_LIGHT_COLOR,
                          intensity=light.intensity, attenuation=(0.0, 0.0, 1.0),
                          shadows=False)

    @staticmethod
    def defaultLights(radius: float) -> List[Light]:
        """A low warm sun and a cool sky fill, sized to the model.

        One shadow-casting sun does the readable work -- low and well off to the
        side, so shadows are long and say something about the shape -- and the
        fill from the opposite side lifts them just enough to keep form in them.
        """
        return [
            DirectionalLight(direction=(-0.62, -0.42, -0.28),
                             color=(1.0, 0.86, 0.62), intensity=3.6,
                             shadows=True),
            PointLight(location=(radius * 2, radius * 2.2, -radius * 2),
                       color=(0.55, 0.68, 0.92), intensity=0.25,
                       attenuation=(1, 0, 0), shadows=False),
        ]

    # -- framing ----------------------------------------------------------
    def frameModel(self, radius: float) -> None:
        """Put the camera where the whole model can be seen.

        An explicit eye and target replace the fit entirely, which is how an
        interior shot -- standing inside a building looking along it -- is
        expressed, since no on-axis fit can say that.

        A scene may also name where it should be opened, and does when standing
        outside its bounding sphere would be the wrong place to arrive: a
        streamed dataset is somewhere to be rather than an object to look at,
        and fitting a city into the frame puts the camera kilometres away from
        anything. Asking for a fit -- ``--margin``, ``--elevation``, ``--tilt``
        -- says frame the whole thing after all, and gets the fit.
        """
        eye, target = self.options.eye, self.options.look_at
        fit_requested = any(value is not None for value in
                            (self.options.margin, self.options.elevation,
                             self.options.tilt))
        scene_pose = getattr(getattr(self, 'scene', None), 'pose', None)
        if eye is not None and target is not None:
            pose = framing.look_from(eye, target, radius)
        elif scene_pose is not None and not fit_requested:
            pose = scene_pose
        else:
            pose = framing.fit_sphere(radius, self.options.margin,
                                      self.options.elevation, self.options.tilt)
        if pose is None:
            return
        self.applyCameraPose(pose)

    def applyCameraPose(self, pose: framing.CameraPose) -> None:
        """Move the view platform to a computed pose.

        The pose carries its own clipping planes, so the free-fly near plane a
        walk was keeping to put back (:meth:`clipForWalking`) belongs to the
        scene the camera has left.
        """
        self._flyNear = None
        self.platform.setFrustum(pose.fov, None, pose.near, pose.far)
        self.platform.setPosition(pose.position)
        if pose.quaternion is not None:
            self.platform.quaternion = pose.quaternion
        else:
            self.platform.setOrientation(pose.orientation)

    # -- the model's own cameras ------------------------------------------
    def resolveCamera(self, selector: str) -> Optional[int]:
        """Index of the camera named or numbered ``selector``, or None."""
        for i, name in enumerate(self._cameraNames):
            if name == selector:
                return i
        lowered = selector.lower()
        for i, name in enumerate(self._cameraNames):
            if name.lower() == lowered:
                return i
        if selector.lstrip('-').isdigit():
            index = int(selector)
            if 0 <= index < len(self.viewpoints):
                return index
        return None

    def selectInitialCamera(self) -> None:
        """Bind the camera the options asked for, if any."""
        selector = self.options.camera
        if not selector:
            return
        index = self.resolveCamera(selector)
        if index is None:
            commentary.warn("No camera matching %r; using the first.\n" % selector)
            return
        self.viewpoints[index].set_bind = True
        self.cameraIndex = index

    def cycleViewpoint(self, delta: int) -> None:
        """Bind the camera ``delta`` along from the bound one.

        The frame that follows moves the view there
        (:func:`OpenGLContext.passes.viewpointbinding.bind_scene_viewpoint`),
        and a walked avatar with it.
        """
        if not self.viewpoints:
            return
        from vrml.x3d import binding  # noqa: PLC0415 beside its one use
        current = binding.bound(self.viewpoints[0])
        try:
            index = self.viewpoints.index(current)
        except ValueError:
            index = self.cameraIndex
        following = (index + delta) % len(self.viewpoints)
        self.viewpoints[following].set_bind = True
        self.cameraIndex = following
        self.updateOverlay()
        self.triggerRedraw(1)

    def nextCamera(self, event: Any = None) -> None:
        self.cycleViewpoint(1)

    def previousCamera(self, event: Any = None) -> None:
        self.cycleViewpoint(-1)

    # -- walking ----------------------------------------------------------
    def setupWalking(self) -> None:
        """Offer the walk/free-fly toggle for this model.

        A viewpoint that drops the avatar inside geometry is never a trap:
        ``g`` flies out and ``g`` again resumes walking from there.  Skipped for
        a capture, which wants one deterministic frame and not a simulation.
        """
        if self.capturing or getattr(self, 'sg', None) is None:
            self._freeManager = self.movementManager
            return
        self.declareMovementModes()
        self.physicsYaw = self.options.yaw
        wanted = self.sceneLoaded and self.options.physics
        if not self.setupPhysics(enable=wanted) and wanted:
            commentary.say("Physics: no walkable geometry; using free-fly.\n")
        commentary.say("Press 'g' to toggle walk (physics) / free-fly.\n")

    def declareMovementModes(self) -> None:
        """Say what the ways of moving are, before anything has moved.

        The modes belong to the *viewer*, not to the avatar: the controls page
        offers what the context declares, so they are declared before any
        physics world is built, and a viewer in free-fly has a controls page
        and modes for ``m`` to cycle.

        At scale 1 to begin with; :meth:`applyMovementModes` redeclares them
        against the avatar's real size once a world has been cooked.  A host
        that declared its own vocabulary keeps it.
        """
        definition = getattr(self, 'contextDefinition', None)
        if definition is None:
            return
        declared = definition.navigation
        if declared and declared.movingModes():
            return
        from OpenGLContext.move.modes import walk_fly_modes
        if declared:
            declared.setMovingModes(walk_fly_modes(1.0))
        else:
            from OpenGLContext.move.navigationdefinition import Navigation
            definition.navigation = Navigation(modes=walk_fly_modes(1.0))
        self._declaredMovementModes = True

    def movementScale(self) -> float:
        """How fast this scene should be moved through, against the defaults.

        The framed radius says how big the world is; a scene no larger than
        :data:`MOVEMENT_REFERENCE_RADIUS` moves at the speeds a model always
        has, and beyond that the speeds grow with it, so a traverse of any
        dataset takes a comparable handful of seconds.
        """
        return max(1.0, (getattr(self, 'radius', 1.0) or 1.0)
                   / MOVEMENT_REFERENCE_RADIUS)

    def scaleMovementSpeeds(self) -> None:
        """Retune our own movement modes to the size of the scene just framed.

        The mode *objects* are kept and their speeds rewritten, so the mode the
        player is in, the keys they have bound and anything watching
        ``navigation.current`` all survive a scene being swapped for a bigger
        one -- which is why this rewrites them rather than taking
        :meth:`~OpenGLContext.move.navigationdefinition.Navigation.scaled`
        copies.

        Modes a host declared itself are left alone: those are speeds somebody
        chose, and there is no scale at which to re-derive them.
        """
        if not getattr(self, '_declaredMovementModes', False):
            return
        from OpenGLContext.move.modes import (
            BOOST_SPEED, FLY_SPEED, RUN_SPEED, WALK_SPEED)
        scale = self.movementScale()
        speeds = (('walkSpeed', WALK_SPEED), ('runSpeed', RUN_SPEED),
                  ('flySpeed', FLY_SPEED), ('boostSpeed', BOOST_SPEED),
                  ('swimSpeed', WALK_SPEED))
        declared = getattr(getattr(self, 'contextDefinition', None),
                           'navigation', None)
        for mode in (declared.movingModes() if declared else ()):
            for name, base in speeds:
                if hasattr(mode, name):
                    setattr(mode, name, base * scale)
            if scale != 1.0:
                self._scaleSpeedHints(mode, scale, [name for name, _ in speeds])
        self.scaleFreeFlyStep(scale)

    def physicsAvatarScale(self, low: Any, high: Any) -> float:
        """How big a person is in the world this viewer opened.

        A model arrives in units nobody declared, so the avatar is sized against
        it -- the inherited rule, a fortieth of the longest side, which gives a
        bolt and a cathedral each someone who can walk around them.

        A scene that says it is in metres is not like that: 3D Tiles places its
        content in metres however many kilometres across the dataset is, so the
        person is a person. Sized off the extent, walking a city spawns a
        300-metre giant standing above the rooftops, and there is no dropping
        down into the streets from there.
        """
        if getattr(getattr(self, 'scene', None), 'metric', False):
            return 1.0
        return super(SceneViewerMixin, self).physicsAvatarScale(low, high)

    def setMovementManager(self, manager: Any) -> None:
        """Bind a movement manager, sized to the scene if one is already up.

        The manager and the scene arrive in either order -- a viewer binds one
        at startup, and a scene that loads in the background is framed later --
        so the sizing is applied from both ends.
        """
        super(SceneViewerMixin, self).setMovementManager(manager)
        self.scaleFreeFlyStep(self.movementScale())

    def scaleFreeFlyStep(self, scale: float) -> None:
        """Size the free-fly manager's step to the scene as well.

        Free-fly does not go through the movement modes: a plain view platform
        has no body to give a speed to, so the older manager steps a fixed
        distance per key press instead. Left alone that is a quarter of a metre
        at a time however fast the settings screen says the flying is, which in
        a city is standing still.

        Scaled from the class default rather than from the live value, so
        framing one scene after another does not compound.
        """
        manager = self.movementManager
        if manager is None:
            return
        default = getattr(type(manager), 'STEPDISTANCE', None)
        if default is not None:
            manager.STEPDISTANCE = default * scale

    @staticmethod
    def _scaleSpeedHints(mode: Any, scale: float, names: Sequence[str]) -> None:
        """Widen a mode's speed sliders to the range its speeds now occupy.

        The ranges in :attr:`MovementMode.UI_HINTS` suit a model-sized world, so
        at city scale the settings screen would offer a slider whose maximum is
        below the speed the viewer is actually flying at -- and touching it
        would slow the session to a crawl.  The scaled ranges go on the mode
        itself, leaving the class defaults for everyone else.
        """
        hints = getattr(mode, 'UI_HINTS', None)
        if not hints:
            return
        scaled = {key: dict(value) for key, value in hints.items()}
        for name in names:
            hint = scaled.get(name)
            if hint is None:
                continue
            for bound in ('minimum', 'maximum', 'step'):
                if bound in hint:
                    hint[bound] = float(hint[bound]) * scale
        mode.UI_HINTS = scaled

    def cycleMovementMode(self, event: Any = None) -> Any:
        """Step to the next declared movement mode, and name it in the caption.

        The modes are declared nodes on the context definition, so the settings
        screen presents this viewer's navigation the same way it presents any
        other program's, and there is nothing to cycle until a scene has
        declared some.
        """
        mode = super(SceneViewerMixin, self).cycleMovementMode(event)
        if mode is not None:
            self.updateOverlay()
        return mode

    def physicsSpawnViewpoints(self) -> Sequence[Any]:
        """The model's own cameras, the selected one first.

        Authored cameras are curated open spots, which is what a spawn wants,
        and the selected one supplies the heading to start out facing.
        """
        if not self.viewpoints:
            return ()
        index = self.cameraIndex
        return list(self.viewpoints[index:]) + list(self.viewpoints[:index])

    def onPhysicsModeChanged(self) -> None:
        super(SceneViewerMixin, self).onPhysicsModeChanged()
        self.updateOverlay()

    # -- animation --------------------------------------------------------
    def setupAnimation(self, scene: Any) -> None:
        """Bind a player to the chosen animation of a freshly loaded scene."""
        self._animations = list(getattr(scene, 'animations', []) or [])
        self._animationNames = [animation.name or ('animation%d' % i)
                                for i, animation in enumerate(self._animations)]
        self._animationIndex = self.resolveAnimation(self.options.animation)
        self._animationClock = 0.0
        self._animationLast = None
        self._player = None
        # A pinned time is one deterministic pose, so it clamps rather than
        # loops: at exactly the duration it must show the end, not wrap to nothing.
        loop = self.options.anim_time is None
        if not (self._animations and self.options.animate):
            return
        self._player = scene.player(self._animationIndex, loop=loop)
        if self._player is None:
            return
        commentary.say("Playing animation [%d/%d] %r (%.2fs).\n" % (
            self._animationIndex + 1, len(self._animations),
            self._animationNames[self._animationIndex], self._player.duration))
        self._player.evaluate(self.pinnedOr(0.0))   # show the first pose at once

    def resolveAnimation(self, selector: Any) -> int:
        """Index of the animation named or numbered ``selector`` (0 by default)."""
        if not self._animations or selector is None:
            return 0
        for i, name in enumerate(self._animationNames):
            if name == selector or name.lower() == str(selector).lower():
                return i
        if str(selector).lstrip('-').isdigit():
            return int(selector) % len(self._animations)
        commentary.warn("No animation matching %r; playing the first.\n" % selector)
        return 0

    def pinnedOr(self, t: float) -> float:
        """``t``, unless the options pin the animation to one time."""
        pinned = self.options.anim_time
        return pinned if pinned is not None else t

    def advanceAnimation(self) -> bool:
        """Advance the animation by wall time.  Returns whether to redraw."""
        if self._player is None:
            return False
        if self.options.anim_time is not None:
            self._player.evaluate(self.options.anim_time)
            return False            # a pinned pose is static; nothing to redraw for
        if not self._animationPlaying:
            return False
        now = self._now()
        if self._animationLast is not None:
            self._animationClock += min(now - self._animationLast,
                                        MAX_ANIMATION_STEP)
        self._animationLast = now
        self._player.evaluate(self._animationClock)
        return True

    def advanceHooks(self) -> bool:
        """Move whatever an ``OGLC_hook`` asked to be moved. Returns whether to redraw.

        The water an artist tagged in a model is a wave the card draws from a
        time the application has to supply, and this is where it comes from:
        seconds since the scene was mounted, so the phase starts where the
        model was authored rather than at whatever the wall clock says.
        A scene with no timed hook -- and one that is not a glTF -- is a return.
        A time pinned with ``--anim-time`` holds the hooks at that time as it
        holds the animation, and a held frame has nothing to redraw for.
        """
        advance = getattr(self.scene, 'advance', None)
        if advance is None:
            return False
        if self.options.anim_time is not None:
            advance(self.options.anim_time)
            return False
        return bool(advance(self._now() - self._hooksStart))

    def toggleAnimation(self, event: Any = None) -> None:
        self._animationPlaying = not self._animationPlaying
        self._animationLast = None      # do not count the time spent paused
        self.updateOverlay()
        self.triggerRedraw(1)

    def cycleAnimation(self, delta: int) -> None:
        """Play the next animation along, asking the scene for its player.

        **The scene builds it, not this.**  A player made here from the
        animation and the node transforms alone loses the skins and the
        world-matrix hook the scene wires in, so a skinned model -- Fox,
        CesiumMan, BrainStem -- froze in the pose it was last left in while the
        caption said the new animation was playing.
        """
        if not self._animations or self.scene is None:
            return
        self._animationIndex = (self._animationIndex + delta) % len(self._animations)
        self._player = self.scene.player(self._animationIndex, loop=True)
        self._animationClock = 0.0
        self._animationLast = None
        self.updateOverlay()
        self.triggerRedraw(1)

    def nextAnimation(self, event: Any = None) -> None:
        self.cycleAnimation(1)

    def previousAnimation(self, event: Any = None) -> None:
        self.cycleAnimation(-1)

    # -- turntable --------------------------------------------------------
    def toggleTurntable(self, event: Any = None) -> None:
        """Start or stop the slow spin.

        Stopping snaps back to the model's default facing, so a capture taken
        after one still matches a reference pose.
        """
        self.options.turntable = not self.options.turntable
        if self.options.turntable:
            self._turntableStart = self._now()
        elif self.modelTransform is not None:
            self.modelTransform.rotation = self._defaultModelRotation
        self.triggerRedraw(1)

    def advanceTurntable(self) -> bool:
        """Turn the model by wall time.  Returns whether to redraw."""
        if not self.options.turntable or self.modelTransform is None:
            return False
        base = self._defaultModelRotation[3]
        elapsed = self._now() - self._turntableStart
        self.modelTransform.rotation = (0, 1, 0, base + elapsed * TURNTABLE_RATE)
        return True

    # -- the fly-through --------------------------------------------------
    def flyThroughPath(self) -> List[Any]:
        """The path to walk: the scene's own viewpoints, in order.

        Empty when the scene brought fewer than two, which is a scene with no
        path of its own to walk -- the camera then stays where it was put.
        """
        if not self.options.fly_through or len(self.viewpoints) < 2:
            return []
        from OpenGLContext.viewer import flythrough
        if self._flyPath is None:
            self._flyPath = flythrough.poses_from(self.viewpoints)
        found: List[Any] = self._flyPath
        return found

    def flyThroughFraction(self) -> float:
        """How far along the path we are, from 0 at the start to 1 at the end.

        Measured in *recorded frames* while recording, so the path is the same
        length as the video however fast the machine drew it, and in wall time
        otherwise.
        """
        recorder = self.recorder
        if recorder is not None and recorder.limit:
            return min(1.0, recorder.frames_written / float(recorder.limit))
        elapsed = self._now() - self._flyStart
        return min(1.0, elapsed / max(self.options.video_seconds, 1e-6))

    def advanceFlyThrough(self) -> bool:
        """Put the camera where the path says.  Returns whether to redraw.

        False once the end of the path has been drawn: the camera then stays
        at the last viewpoint and nothing more is asked for.
        """
        path = self.flyThroughPath()
        if not path or self._flyDone:
            return False
        from OpenGLContext.viewer import flythrough
        fraction = self.flyThroughFraction()
        where, facing = flythrough.pose_at(path, fraction)
        platform = self.getViewPlatform()
        platform.setPosition(where)
        platform.quaternion = facing
        self._flyDone = fraction >= 1.0
        return True

    # -- the walk ---------------------------------------------------------
    #: Frames the dataset must have stayed settled for before a walk starts.
    WALK_SETTLE_FRAMES = 30

    def advanceWalkRoute(self) -> bool:
        """Put the camera where the route says, once the dataset has arrived.  Returns whether to redraw.

        The camera waits at the route's start until the source has had every
        tile it asked for for :data:`WALK_SETTLE_FRAMES` frames in a row, and the collector has been told to leave what is loaded alone, so a
        walk begins in a world and not in its loading. The walk is timed by the
        wall clock, as a player's is, and ends the session with the marks
        ``walk-start`` and ``walk-end`` around it.
        """
        path = self.options.walk_route
        if not path or not self.sceneLoaded:
            return False
        from OpenGLContext import quaternion
        from OpenGLContext.viewer.walkroute import WalkRoute
        if self._walk is None:
            self._walk = WalkRoute.read(path, self.options.walk_speed)
            # The camera goes from wherever it stood to the route's start.
            self.getViewPlatform().cut()
        route = self._walk
        distance = 0.0
        if self._walkStart is None:
            self._walkSettled = self._walkSettled + 1 if self._settling is not None and self._settling.frozen is not None and self.adapter.settled() else 0
            if self._walkSettled >= self.WALK_SETTLE_FRAMES:
                self._walkStart = self._now()
                self.mark('walk-start', length=round(route.length, 1), speed=route.speed,
                          seconds=round(route.duration(), 1))
        else:
            distance = (self._now() - self._walkStart) * route.speed
        platform = self.getViewPlatform()
        platform.setPosition([float(v) for v in route.position_at(distance)])
        platform.quaternion = quaternion.fromXYZR(0, 1, 0, -route.heading_at(distance))
        if self._walkStart is not None and distance >= route.length:
            self.mark('walk-end', length=round(route.length, 1))
            self.options.walk_route = None
            self.OnQuit()
        return True

    def wantsMoreFrames(self) -> bool:
        """A route not yet walked to its end still needs frames.

        What keeps an offscreen main loop going through the load, the wait for
        the dataset to settle and the walk itself: without it the loop draws
        ``frameCount`` frames and returns before the route has begun.
        """
        if self.options.walk_route:
            return True
        following = getattr(super(), 'wantsMoreFrames', None)
        return bool(following()) if following is not None else False

    # -- the caption ------------------------------------------------------
    def updateOverlay(self) -> None:
        """Recompose the caption: what is loaded, which camera, and how you move."""
        self.overlayText = "%s\n%s%s%s%s" % (
            os.path.basename(self.source or 'scene'), self._libraryLine(),
            self._cameraLine(), self._animationLine(), self._modeLine())

    def _cameraLine(self) -> str:
        if not self.viewpoints:
            return ''
        name = (self._cameraNames[self.cameraIndex]
                if self.cameraIndex < len(self._cameraNames) else 'camera')
        return "[%d/%d] %s   (PgUp/PgDn: cameras)\n" % (
            self.cameraIndex + 1, len(self.viewpoints), name)

    def _animationLine(self) -> str:
        if not self._animations:
            return ''
        name = (self._animationNames[self._animationIndex]
                if self._animationIndex < len(self._animationNames) else 'animation')
        state = 'playing' if self._animationPlaying else 'paused'
        extra = "  ([ ]: switch)" if len(self._animations) > 1 else ""
        return "anim [%d/%d] %s  (%s, k: pause)%s\n" % (
            self._animationIndex + 1, len(self._animations), name, state, extra)

    def _libraryLine(self) -> str:
        """Where in the shelf you are, when you got here from it."""
        entry = self.libraryEntry
        if entry is None:
            return ''
        shelf = self.viewerLibrary().inCategory(entry.category)
        names = [item.name for item in shelf]
        if entry.name not in names:
            return ''
        return "%s [%d/%d] %s   (Ctrl+PgUp/PgDn)\n" % (
            entry.category, names.index(entry.name) + 1, len(names), entry.name)

    def _modeLine(self) -> str:
        if self.physicsWalking:
            return "walk: arrows/WASD move, space jump, f fly   g: free-fly"
        return ("free-fly: arrows move, right-drag orbit, middle-drag pan, "
                "wheel in/out   g: walk (physics)")

    #: Every key the viewer answers to.  PageUp/PageDown are the scene's own
    #: cameras -- inside one world that is what they mean -- and Ctrl with them
    #: steps the *shelf*, to the next model along in the list this one came from.
    viewerKeys: Tuple[KeyBinding, ...] = (
        KeyBinding('<pagedown>', 'nextCamera', 'Next camera in this scene'),
        KeyBinding('<pageup>', 'previousCamera', 'Previous camera in this scene'),
        KeyBinding('n', 'nextCamera', 'Next camera in this scene'),
        KeyBinding('p', 'previousCamera', 'Previous camera in this scene'),
        KeyBinding('<pagedown>', 'nextInLibrary', 'Next model in the library',
                   CONTROL),
        KeyBinding('<pageup>', 'previousInLibrary',
                   'Previous model in the library', CONTROL),
        KeyBinding('k', 'toggleAnimation', 'Play or pause the animation'),
        KeyBinding(']', 'nextAnimation', 'Next animation'),
        KeyBinding('[', 'previousAnimation', 'Previous animation'),
        KeyBinding('t', 'toggleTurntable', 'Turntable on or off'),
        KeyBinding('i', 'showNotices', "The file's copyright and licence notices"),
    )

    # -- the frame --------------------------------------------------------
    def setupCallbacks(self) -> None:  # pragma: no cover - binds live event handlers
        super(SceneViewerMixin, self).setupCallbacks()
        for binding in self.viewerKeys:
            self.addEventHandler('keyboard', name=binding.name,
                                 state=binding.state,
                                 modifiers=binding.modifiers,
                                 function=getattr(self, binding.method))

    def advanceStreaming(self) -> bool:
        """Give a source that is still arriving its say in this frame.

        A 3D Tiles dataset is larger than memory and pages itself in against
        wherever the camera now is; a file read once wants nothing here and says
        so by not overriding :meth:`SceneAdapter.update`.
        """
        return bool(self.adapter.update(self))

    #: Frames a source must have stayed settled for before the collector is told to leave what is loaded alone.
    FREEZE_SETTLE_FRAMES = 30

    def freezeWhenSettled(self) -> None:
        """Pace the garbage collector from the first frame, and put what the program holds out of its reach once the first source has arrived

        A full collection of a loaded world takes a quarter of a second, in a frame, and recurs while a world loads and tiles stream.
        See :class:`OpenGLContext.gcpacing.Settling`.
        """
        from OpenGLContext import gcpacing

        if self._settling is None:
            self._settling = gcpacing.Settling(self.FREEZE_SETTLE_FRAMES)
        frozen = self._settling.update(self.sceneLoaded, self.adapter.settled)
        if frozen is not None:
            self.mark('gc-frozen', objects=frozen)

    def OnIdle(self, *arguments: Any) -> int:  # pragma: no cover - interactive idle loop
        self.freezeWhenSettled()
        streamed = self.advanceStreaming()
        animated = self.advanceAnimation()
        hooked = self.advanceHooks()
        if self.capturing:
            # Keep drawing so the adaptive analytic-sky IBL converges, as it
            # does live, before the frame is taken.
            self.triggerRedraw(1)
        elif self.physicsWalking:
            self.stepPhysics()
        elif self.advanceFlyThrough() or self.advanceWalkRoute() or self.advanceTurntable() \
                or animated or streamed or hooked:
            self.triggerRedraw(1)
        if self.recording:
            # A recording is a fixed number of frames rather than whatever the
            # machine managed, so it always wants the next one.
            self.triggerRedraw(1)
        return 1

    def OnShutdown(self, *args: Any, **named: Any) -> Any:  # pragma: no cover - GL teardown
        """Let the adapter release what it is holding, then tear down.

        A streaming source owns worker threads and a tile cache; leaving them
        running past the window is how a viewer fails to exit.
        """
        self.adapter.shutdown()
        shutdown = getattr(super(SceneViewerMixin, self), 'OnShutdown', None)
        return shutdown(*args, **named) if shutdown is not None else None

    def presentFrame(self) -> Any:  # pragma: no cover - GL swap + capture
        # The capture reads the back buffer, which holds the frame just drawn
        # only until it is swapped away.  Presenting is the step that owns that
        # moment; the screenshot key is taken from it too.
        captured = self.tickCapture()
        # Not before the scene is up: a recording that starts during the load
        # opens on black, and its first second is of the world arriving.
        if self.sceneLoaded:
            self.tickRecording()
        result = super(SceneViewerMixin, self).presentFrame()
        if captured:
            self.finishCapture()
        return result

    @staticmethod
    def _now() -> float:
        """Wall clock the animation and the turntable are advanced against."""
        from time import time
        return time()


class ViewerContext(SceneViewerMixin, MultiViewContext):
    """The viewing component, on whichever window system the definition names

    A screen that is up takes the keys and the mouse ahead of the navigation,
    as it does in every context, so the avatar does not walk off while
    somebody reads the settings.  It opens on one view unless its class or
    ``--views`` says otherwise.
    """

    multiViewArrangement = 'single'
