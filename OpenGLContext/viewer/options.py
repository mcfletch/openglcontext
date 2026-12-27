"""Everything a viewer can be told to do, in one object.

:class:`ViewerOptions` is what the viewing component reads.  An application
constructs one directly; ``oglc-view`` has ``argparse`` fill one in, since
``argparse`` populates any object handed to it as its namespace.  One type
serves both, so a library caller needs no command line and the two can never
drift into disagreeing about a default.

**The defaults live here, and only here.**  Every command-line option is
declared with ``default=argparse.SUPPRESS``, so an option nobody passed leaves
the field alone instead of overwriting it with ``None``.  A default written in
two places is a default that is eventually wrong in one of them.

    from OpenGLContext.viewer import ViewerContext, ViewerOptions

    class MyViewer(ViewerContext):
        options = ViewerOptions(source='model.glb', physics=True)
"""
from dataclasses import dataclass, field, fields
from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext import apioption, renderoptions

__all__ = ['PlacedLight', 'ViewerOptions', 'WINDOW_SIZE']

#: The window an interactive viewer opens when no size is given, and the one
#: it returns to from full screen: 1080p.
WINDOW_SIZE: tuple[int, int] = (1920, 1080)


@dataclass(frozen=True)
class PlacedLight:
    """A lamp the viewer puts into a scene that has none where one is wanted.

    ``location`` is in the viewer's world space, the frame :attr:`ViewerOptions.eye`
    is given in.  ``intensity`` is luminous intensity in candela, falling off
    with the square of the distance, as a glTF ``KHR_lights_punctual`` point
    light does; 40 cd is about a 40 W incandescent bulb.
    """

    location: tuple[float, float, float]
    intensity: float = 40.0


@dataclass
class ViewerOptions:
    """What to show, how to light it, where to stand, and what to do then.

    Mutable: a browser that walks a catalogue rewrites ``yaw`` and
    ``background`` as it moves from model to model.
    """

    #: Scene to open: a filesystem path or an http(s) URL.  None falls back to
    #: the ``GLTF`` environment variable.
    source: Optional[str] = None
    #: Adapter to read it with, by registry name (``gltf``, ``vrml97``, ...).
    #: None chooses one from the source, which is what a named file settles;
    #: this is for a URL that serves a scene from a path with no suffix.
    format: Optional[str] = None
    #: A content pack to open instead of a source, by key: one the engine
    #: publishes, such as ``openglcontext/gallery``, fetched on first use.
    pack: Optional[str] = None
    #: Directories declared content roots before the source opens
    #: (:func:`OpenGLContext.loaders.resolver.add_content_root`): a world read
    #: from a file under one may reference any file under it, such as a
    #: ``../maps`` folder beside its own. They apply to the whole process.
    content_roots: tuple[str, ...] = ()

    #: Open with one view of the scene (``'single'``) or four (``'quad'``) --
    #: the plan, the front and left elevations, and the camera the viewer
    #: would otherwise have had alone. None opens in the arrangement the
    #: viewer class declares as ``multiViewArrangement``, one view unless it
    #: says otherwise. ``v`` switches between one view and four however this
    #: starts.
    views: Optional[str] = None

    # -- cameras ----------------------------------------------------------
    #: Initial camera, by the glTF's own name or a 0-based index.
    camera: Optional[str] = None
    #: Ignore the model's cameras; centre it and frame the whole thing.
    no_cameras: bool = False
    #: Print the camera names and exit, without opening a window.
    list_cameras: bool = False

    # -- auto-framing -----------------------------------------------------
    #: Model yaw when auto-framing, in radians -- the three-quarter angle.
    yaw: float = field(default_factory=lambda: renderoptions.env_number(
        'OPENGLCONTEXT_VIEW_YAW', -0.62))
    #: Fit factor: below 1 pulls the camera in so a wide, flat model whose
    #: bounding sphere overstates its footprint still fills the frame.
    margin: Optional[float] = None
    #: Camera height as a fraction of the model radius.
    elevation: Optional[float] = None
    #: The camera's rotation about X in radians; negative looks down.
    tilt: Optional[float] = None
    #: Explicit camera position in world space.  With :attr:`look_at` this
    #: replaces auto-framing entirely, which is how an interior shot is set up.
    eye: Optional[tuple[float, ...]] = None
    #: Explicit camera target in world space.
    look_at: Optional[tuple[float, ...]] = None

    # -- lighting and environment -----------------------------------------
    #: ``auto`` adds a default rig only to a model with no lights of its own;
    #: ``on`` always adds it, ``off`` never does.
    lights: str = 'auto'
    #: Point lights to add wherever the scene is, beside the rig or the
    #: file's own lights: the lamps an interior needs when the file has none.
    point_lights: tuple[PlacedLight, ...] = ()
    #: Force shadows on or off; None leaves the renderer's own default.
    shadows: Optional[bool] = None
    #: Traced shadows, reflections and bounce light, on Vulkan unless ``api`` names another API (``--rays``).
    rays: bool = False
    #: Screen-space reflections on or off; None leaves the renderer's own setting.
    screen_reflections: Optional[bool] = None
    #: ``off``, ``screen`` or ``rays`` (:attr:`~OpenGLContext.rendersettings.OcclusionSettings.method`); None leaves the renderer's own setting.
    ambient_occlusion: Optional[str] = None
    #: Scale on the analytic-sky ambient contribution.
    ibl_intensity: Optional[float] = None
    #: The camera exposure a glTF scene is drawn at, in place of the one its light meter sets; None meters it.
    exposure: Optional[float] = None
    #: Light with the environment panorama's sun as a directional light that casts shadows, and the sky without it as the
    #: image-based light (:mod:`OpenGLContext.loaders.panoramasun`).
    sun_light: bool = False
    #: The document's materials, by name, whose flat surfaces mirror the scene
    #: (:func:`~OpenGLContext.scenegraph.mirrorhooks.mark_mirrors`).
    mirrors: tuple[str, ...] = ()
    #: Image-based environment: a cubemap face prefix, an equirectangular
    #: Radiance ``.hdr``, or a bundled HDRI name.  Reflected by metals and
    #: drawn as the skybox.
    environment: Optional[str] = None
    #: ``sky``, ``none``, ``cube``, ``hdr`` or an ``R,G,B`` triple.  None picks
    #: the loaded environment if there is one and the gradient sky otherwise.
    background: Optional[str] = None

    # -- animation --------------------------------------------------------
    #: Play embedded animations.
    animate: bool = True
    #: Which animation, by name or 0-based index; None plays the first.
    animation: Optional[str] = None
    #: Pin the animation to this time, for a reproducible capture.
    anim_time: Optional[float] = None
    #: Slowly rotate the model.
    turntable: bool = False
    #: Never rotate the model, so a capture lines up with a reference image.
    no_rotate: bool = False

    # -- moving about ------------------------------------------------------
    #: Walk the model with gravity and collision.  Off by default: an isolated
    #: or floorless model would otherwise drop the avatar out of the shot,
    #: where a framed view was what was wanted.
    physics: bool = field(
        default_factory=lambda: renderoptions.env_flag(
            'OPENGLCONTEXT_PHYSICS', False))

    # -- streaming sources -------------------------------------------------
    #: Screen-space error target in pixels for a streamed dataset: how wrong a
    #: tile may look before a finer one is fetched.  Lower is sharper and
    #: slower.  None leaves the adapter's own default.
    sse: Optional[float] = None
    #: Resident tile memory in MiB.  None leaves the adapter's own default.
    memory: Optional[int] = None
    #: Frames a second a streamed dataset is held to by raising the screen-space error while frames are slower, and lowering it
    #: while they are well within it, from ``sse`` up to four times that.  None, the default, keeps the error as it is.
    target_fps: Optional[float] = None
    #: Do not shift an Earth-centred dataset to the origin.  It is shifted by
    #: default because float precision runs out at planetary coordinates.
    no_recenter: bool = False
    #: Where to cache tiles fetched from a URL.  None uses the shared cache.
    cache_dir: Optional[str] = None

    # -- the window and the frame -----------------------------------------
    #: The graphics API to draw with: ``gl``, ``gles`` or ``webgpu``.  None is
    #: ``OPENGLCONTEXT_API``, and desktop OpenGL where that is unset.
    api: Optional[str] = None
    #: The framebuffer's size in pixels as ``(width, height)``, whatever the display's scale.  None is :data:`WINDOW_SIZE`
    #: in the toolkit's units for an interactive viewer and the backend's default for a capture.
    size: Optional[tuple[int, int]] = None
    #: Fill the screen.  None fills it unless :attr:`size` names a window,
    #: with ``OPENGLCONTEXT_FULLSCREEN`` pinning that default.  A hidden
    #: window never fills the screen, so a capture never does.
    fullscreen: Optional[bool] = None
    #: Render to this PNG once the scene has settled, then exit.
    capture: Optional[str] = None
    #: Seconds to let the scene settle before capturing.
    capture_delay: float = 0.5
    #: Frames to render before capturing, whatever the delay says.
    frames: int = 10
    #: Record to this video file, then exit.
    capture_video: Optional[str] = None
    #: How long the recording is, in seconds.
    video_seconds: float = 12.0
    #: Frames a second in the recording.
    video_fps: int = 30
    #: Walk the camera along the scene's own viewpoints while recording.
    fly_through: bool = False
    #: A route file for the camera to walk (:mod:`OpenGLContext.viewer.walkroute`),
    #: from where the scene has settled, ending the session when it is walked.
    walk_route: Optional[str] = None
    #: Metres a second to walk the route at; None for the file's own.
    walk_speed: Optional[float] = None

    def window(self) -> dict[str, Any]:
        """The :class:`ContextDefinition` fields for the viewer's window.

        ``size`` and ``fullscreen`` for an interactive viewer; for a capture or
        a recording, ``size`` alone and only when one was given, since the size
        is the resolution of what it writes. Where :attr:`api` or
        ``OPENGLCONTEXT_API`` names an API, the fields that choose it follow
        (:func:`~OpenGLContext.apioption.definition_fields`).
        """
        recording = bool(self.capture or self.capture_video)
        named = apioption.definition_fields(self.api, windowed=not recording)
        if recording:
            return {'size': self.size, **named} if self.size else named
        fullscreen = self.fullscreen
        if fullscreen is None:
            fullscreen = renderoptions.env_flag(
                'OPENGLCONTEXT_FULLSCREEN', self.size is None)
        return {'size': self.size or WINDOW_SIZE, 'sizeInPixels': self.size is not None,
                'fullscreen': fullscreen, **named}

    def replace(self, **named: Any) -> 'ViewerOptions':
        """A copy with ``named`` changed -- for a caller who wants to keep the
        original, since a viewer edits the options it is given."""
        from dataclasses import replace as _replace
        return _replace(self, **named)


#: Field names, for the parity check that keeps the command line and the
#: dataclass describing the same viewer.
OPTION_NAMES: Sequence[str] = tuple(f.name for f in fields(ViewerOptions))
