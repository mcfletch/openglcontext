#! /usr/bin/env python
"""Walk-around viewer for a 3D scene (``oglc-view``).

Opens a local file, an http(s) URL **or a member of an archive**, renders it
with the metallic/roughness PBR pass, and lets you walk through it with the
keyboard/mouse. What format the source is in is worked out from the source
itself, so one command opens them all:

===============================  ==============================================
``.gltf`` ``.glb`` ``.vrm``      a glTF 2.0 model
``.wrl`` ``.wrz`` ``.vrml``      a VRML97 world
``.x3d`` ``.x3dv`` ``.x3dj``     an X3D world
``.obj`` ``.stl`` ``.ply``       one mesh
``.off``                         one mesh
``.zip`` ``.tar.gz`` ``.tgz``    an archive; ``#member`` says what to open
===============================  ==============================================

Every format gets everything the viewer can do. If the file contains no lights, a
default sun + fill rig is added so the scene is never rendered in the dark;
shadows are on by default. A scene that brings its own sky keeps it.

The window fills the screen; ``--size WxH`` or ``--no-fullscreen`` opens a
window instead, 1920x1080 unless a size is given. The developer overlay starts
hidden; Alt + f brings it up.

A model with no camera of its own is centred and auto-framed. The fit is on the
*model*: a part the file stranded far outside the rest is still drawn but does
not push the camera back to take it in, and the viewer prints a line saying how
many such parts there are and how far out they go. See docs/viewer.rst.

Each camera the scene defines becomes a ``Viewpoint`` node, so PageUp/PageDown
cycle between them through OpenGLContext's standard viewpoint mechanism; cameras
are referred to by name where they have one. ``--capture`` renders the scene to a
PNG and exits, after a short settle delay so the analytic-sky IBL has converged.

Usage::

    oglc-view path/to/model.glb
    oglc-view path/to/world.wrl
    oglc-view https://example.com/model.glb
    oglc-view world.tar.gz#gallery.glb
    oglc-view https://example.com/world.tar.gz#gallery.glb
    oglc-view model.glb --camera aerial --capture shot.png --capture-delay 0.5
    oglc-view model.glb --list-cameras
    GLTF=path/to/model.gltf oglc-view

A ``.glb`` is self-contained, so URLs work cleanly. A ``.gltf`` URL fetches only
that file; models that reference external ``.bin``/texture files by relative URI
will be missing those. A world of several files travels as an archive: naming a
member with ``#`` unpacks the whole archive once, into a per-user directory,
and opens that member from inside it, so its relative references resolve. An archive holding exactly one
scene needs no ``#``; one holding several says which it holds. Extraction is the
content packs' own: bounded, and refusing a member that is absolute or climbs
out of the directory.

Controls (OpenGLContext's default view-platform navigation)::

    Up / Down arrow        walk forward / back
    Left / Right arrow     turn (yaw) left / right
    Ctrl + Up/Down          look up / down (pitch)
    Alt + Up/Down           move up / down (fly)
    Alt + Left/Right        strafe (slide) left / right
    -                       level the horizon
    right-mouse drag        orbit about the point under the cursor
    middle-mouse drag       pan: carry that point across the view
    mouse wheel             move toward / away from it
    PgUp / PgDn (or p / n)  cycle named cameras (if any)
    g                       toggle walk (physics) / free-fly
    k                       pause / resume animation; [ / ] switch animation
    t                       stop/start the turntable (stopping resets orientation)
    F2                      save a screenshot (iso-dated PNG in the current directory)
    Alt + s                 the same thing through the engine's own handler,
                            named for the program: oglc-view-screen-0001.png,
                            also in the current directory
    Alt + f                 the developer overlay: frame rate and time, which
                            renderer features are on, what the last frame cost
                            in shapes and draw calls, and where the camera is
                            (see docs/hud.rst)

Free-fly by default; ``--physics`` (or ``g``) walks the scene instead, with
gravity and collision keeping you on the ground and out of walls. ``g`` again
returns to free-fly, so a viewpoint inside the geometry is never a trap.

The viewer itself is :mod:`OpenGLContext.viewer`, which an application can embed
without this command line, and the formats it opens are the adapters registered
in :mod:`OpenGLContext.viewer.adapters`; see docs/gltf.rst.
"""
import argparse
import math
import os
from typing import Any, Optional

from OpenGLContext import apioption, renderoptions
from OpenGLContext.contentpacks.catalog import BadCatalog
from OpenGLContext.viewer.commentary import say
from OpenGLContext.viewer.environment import apply_render_env, viewer_defaults

viewer_defaults()   # before anything that renders is imported

from OpenGLContext.viewer.adapters import (
    UnknownSourceType, adapter_for, adapter_named, known_sources,
)
from OpenGLContext.viewer.sceneviewer import ViewerContext
from OpenGLContext.viewer.options import PlacedLight, ViewerOptions
from OpenGLContext.viewer.source import (
    UnknownMember, declare_content_roots, open_pack, resolve_source,
)


# -- command line ---------------------------------------------------------

def _parse_size(text: str) -> tuple[int, int]:
    """Parse a ``WxH`` window size into an (int, int) tuple."""
    try:
        w, h = (int(v) for v in text.lower().split('x'))
        return (w, h)
    except Exception:
        raise argparse.ArgumentTypeError("size must be WxH, e.g. 1100x680") from None


def _positive_int(text: str) -> int:
    """A whole number above zero, for a rate."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError('expected a whole number, got %r'
                                         % (text,)) from None
    if value <= 0:
        raise argparse.ArgumentTypeError('expected a number above zero, got %d'
                                         % (value,))
    return value


def _positive_float(text: str) -> float:
    """A finite number above zero, for a length of time."""
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError('expected a number, got %r'
                                         % (text,)) from None
    if not (value > 0 and math.isfinite(value)):
        raise argparse.ArgumentTypeError('expected a number above zero, got %r'
                                         % (text,))
    return value


def _directory(text: str) -> str:
    """A path naming an existing directory."""
    if not os.path.isdir(text):
        raise argparse.ArgumentTypeError('%r is not a directory' % (text,))
    return text


def _format_names() -> list[str]:
    """The registered adapter names, for ``--format``'s help."""
    from OpenGLContext import plugins
    return sorted(entry.name for entry in plugins.Adapter.all())


def _parse_vec3(text: str) -> tuple[float, ...]:
    """Parse an ``X,Y,Z`` world-space point."""
    parts = text.split(',')
    if len(parts) != 3:
        raise argparse.ArgumentTypeError('expected X,Y,Z, got %r' % text)
    return tuple(float(v) for v in parts)


def _parse_point_light(text: str) -> PlacedLight:
    """Parse ``X,Y,Z`` or ``X,Y,Z,INTENSITY`` into a :class:`PlacedLight`."""
    try:
        values = [float(v) for v in text.split(',')]
    except ValueError:
        values = []
    if len(values) not in (3, 4) or not all(math.isfinite(v) for v in values):
        raise argparse.ArgumentTypeError(
            'expected X,Y,Z or X,Y,Z,INTENSITY, got %r' % text)
    x, y, z = values[:3]
    if len(values) == 3:
        return PlacedLight((x, y, z))
    if values[3] < 0.0:
        raise argparse.ArgumentTypeError(
            'a light cannot have a negative intensity: %r' % text)
    return PlacedLight((x, y, z), intensity=values[3])


class _Accumulate(argparse.Action):
    """Add each use of an option to the tuple its field already holds.

    ``append`` would copy the field and call ``append`` on it, which a tuple
    does not have; the options' defaults are tuples so that one default is
    never shared and edited by two instances.
    """

    def __call__(self, parser: argparse.ArgumentParser, namespace: Any,
                 values: Any, option_string: str | None = None) -> None:
        setattr(namespace, self.dest,
                tuple(getattr(namespace, self.dest, ())) + (values,))


def build_parser(prog: str = 'oglc-view') -> argparse.ArgumentParser:
    """The viewer's command line.

    Every option is declared ``default=argparse.SUPPRESS`` so that an option
    nobody passed leaves the corresponding :class:`ViewerOptions` field alone.
    The defaults are the dataclass's, stated once, and the help text below
    names them where a user needs to know.
    """
    parser = argparse.ArgumentParser(
        prog=prog,
        description='Walk-around viewer for a 3D scene: %s.' % ', '.join(
            # Suffixes and conventional file names; the content types the same
            # adapters answer to are not something anyone types.
            key for key in known_sources() if '/' not in key),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        argument_default=argparse.SUPPRESS,
        epilog="A local path, an http(s) URL, or an archive with #member naming "
               "what to open inside it. .glb is self-contained (URLs work "
               "cleanly); a .gltf that references external .bin/textures should "
               "travel as an archive or be downloaded locally as a set. Falls "
               "back to the GLTF env var.",
    )
    parser.add_argument('source', nargs='?',
                        help='scene file path, http(s) URL, or archive#member '
                             '(or set GLTF=...)')
    parser.add_argument('--pack', metavar='KEY',
                        help='open a content pack the engine publishes, by key '
                             '(openglcontext/gallery is the level-of-detail '
                             'demo world); fetched and checked against its '
                             'digest the first time, then opened from this '
                             "machine's store")
    parser.add_argument('--format', metavar='NAME',
                        help='read the source as this format instead of guessing '
                             'from its name (%s); for a URL that serves a scene '
                             'from a path with no suffix'
                             % ', '.join(_format_names()))
    parser.add_argument('--content-root', dest='content_roots', action=_Accumulate,
                        type=_directory, metavar='DIR',
                        help='let a scene read from a file under DIR reference '
                             'any file under DIR, such as a ../maps folder '
                             'beside its own; without one a scene reads only '
                             'under its own directory. Repeat for more')
    parser.add_argument('--camera', metavar='NAME|INDEX',
                        help='initial camera, by the name the scene gives it '
                             '(preferred) or 0-based index')
    parser.add_argument('--list-cameras', action='store_true',
                        help="print the scene's camera names and exit")
    parser.add_argument('--no-cameras', action='store_true',
                        help="ignore the scene's own cameras; centre and auto-frame it")
    parser.add_argument('--views', choices=('single', 'quad'),
                        help='open with one view of the scene or four -- the '
                             'plan, the front and left elevations, and this '
                             "camera; `v` switches between them either way")
    parser.add_argument('--capture-video', dest='capture_video', metavar='PATH',
                        help='record the scene to a video file, then exit. With '
                             '--fly-through the camera walks the scene\'s own '
                             'cameras in order')
    parser.add_argument('--video-seconds', dest='video_seconds',
                        type=_positive_float, metavar='SECONDS',
                        help='how long the recording is, and how long a '
                             '--fly-through takes with or without one '
                             '(default 12)')
    parser.add_argument('--video-fps', dest='video_fps', type=_positive_int,
                        metavar='N',
                        help='frames a second in the recording (default 30)')
    parser.add_argument('--fly-through', dest='fly_through',
                        action='store_true',
                        help="walk the camera along the scene's own viewpoints, "
                             'in the order it declares them')
    parser.add_argument('--walk-route', dest='walk_route', metavar='FILE',
                        help='walk the camera along the route in this JSON file once the scene has '
                             'loaded, then exit; with OPENGLCONTEXT_TELEMETRY the walk is recorded '
                             'between the marks walk-start and walk-end')
    parser.add_argument('--walk-speed', dest='walk_speed', type=float, metavar='M/S',
                        help="metres a second to walk the route at (default the file's)")
    parser.add_argument('--capture', '--capture-image', dest='capture',
                        metavar='PATH',
                        help='render to PATH (PNG) after settling, then exit')
    parser.add_argument('--capture-delay', type=float, metavar='SECONDS',
                        help='seconds to let the scene settle before --capture (default 0.5)')
    parser.add_argument('--frames', type=int, metavar='N',
                        help='minimum frames to render before --capture (default 10)')
    parser.add_argument('--shadows', action=argparse.BooleanOptionalAction,
                        help='force shadows on/off (default: on)')
    parser.add_argument('--lights', choices=['auto', 'on', 'off'],
                        help="default light rig: auto (add only if the file has none), "
                             "on (always add), off (never add, and no headlight)")
    parser.add_argument('--point-light', dest='point_lights', action=_Accumulate,
                        type=_parse_point_light, metavar='X,Y,Z[,CANDELA]',
                        help='add a warm point light at X,Y,Z (world space, as '
                             '--eye), beside the rig or the file\'s own lights; '
                             'CANDELA is its intensity (default 40, about a 40 W '
                             'bulb). Repeat for more lamps')
    parser.add_argument('--rays', action='store_true',
                        help='draw with traced shadows, reflections and bounce light (global illumination): '
                             'Vulkan, on a device with ray queries, unless --api names another API')
    parser.add_argument('--screen-reflections', action=argparse.BooleanOptionalAction,
                        help='screen-space reflections on/off (default: OPENGLCONTEXT_REFLECTIONS, else off)')
    parser.add_argument('--ambient-occlusion', choices=['off', 'screen', 'rays'],
                        help='ambient occlusion: screen space, or traced on a Vulkan device with ray queries '
                             '(default: OPENGLCONTEXT_AO, else off)')
    parser.add_argument('--ibl-intensity', type=float, metavar='SCALE',
                        help='scale the analytic-sky ambient/IBL contribution')
    parser.add_argument('--sun-light', action='store_true',
                        help="light with the --environment panorama's sun as a directional light "
                             "that casts shadows, and the sky without it as the image-based light")
    parser.add_argument('--mirror', dest='mirrors', action=_Accumulate, metavar='MATERIAL',
                        help='make the flat surfaces of the glTF material named MATERIAL mirrors '
                             'of the scene, as a "mirror" OGLC_hook on it would. Repeat for more')
    parser.add_argument('--exposure', type=float, metavar='SCALE',
                        help='draw a glTF scene at this camera exposure (a multiplier on its '
                             'light) in place of the one its light meter sets')
    parser.add_argument('--environment', metavar='PREFIX|HDR|NAME',
                        help='image-based environment: a cubemap face prefix '
                             '(<PREFIX>{RT,LF,UP,DN,FR,BK}.jpg), an equirectangular '
                             'Radiance .hdr panorama (local path or http(s) URL), or a '
                             'bundled CC0 HDRI name (e.g. studio_small_03). Reflected '
                             'by metals and drawn as the skybox. Pins full IBL.')
    parser.add_argument('--background', metavar='SPEC',
                        help="background: 'sky' (default), 'reference-sky' (the gradient "
                             "render baselines are drawn against), 'none', or 'R,G,B'")
    apioption.add_api_argument(parser)
    parser.add_argument('--size', type=_parse_size, metavar='WxH',
                        help='window size, e.g. 1100x680 (default 1920x1080)')
    parser.add_argument('--fullscreen', action=argparse.BooleanOptionalAction,
                        help='fill the screen (default: on, unless --size '
                             'names a window, or $OPENGLCONTEXT_FULLSCREEN)')
    # Streaming sources (3D Tiles): ignored by a format that is read once.
    parser.add_argument('--sse', type=float, metavar='PIXELS',
                        help='streamed datasets: max screen-space error in '
                             'pixels; lower = more detail (default 16)')
    parser.add_argument('--target-fps', dest='target_fps', type=float, metavar='FPS',
                        help='streamed datasets: hold this frame rate by raising the screen-space error (up to 4 times '
                             '--sse) while frames are slower than it, and lowering it again when they are well within it')
    parser.add_argument('--memory', type=int, metavar='MiB',
                        help='streamed datasets: resident tile memory budget '
                             '(default 512)')
    parser.add_argument('--no-recenter', dest='no_recenter', action='store_true',
                        help='streamed datasets: do not shift a geospatial '
                             '(Earth-centred) dataset to the origin')
    parser.add_argument('--cache-dir', dest='cache_dir', metavar='DIR',
                        help='where to cache data fetched from a URL')
    parser.add_argument('--physics', action=argparse.BooleanOptionalAction,
                        help='walk the model with gravity + collision (default off, so '
                             'an isolated/floorless model stays framed instead of the '
                             'avatar falling past it); press "g" or pass --physics to walk')
    parser.add_argument('--turntable', action='store_true',
                        help='slowly rotate the model')
    parser.add_argument('--no-rotate', dest='no_rotate', action='store_true',
                        help='never rotate the model (fixed orientation, to line a '
                             'capture up with a reference image)')
    parser.add_argument('--animation', metavar='NAME|INDEX',
                        help='play this glTF animation (name or 0-based index); '
                             'default: play the first animation if any')
    parser.add_argument('--no-animation', dest='animate', action='store_false',
                        help='do not play embedded animations')
    parser.add_argument('--anim-time', type=float, metavar='SECONDS',
                        help='pin the animation, and any OGLC_hook water, to '
                             'this time (deterministic capture)')
    parser.add_argument('--yaw', type=float,
                        help='initial model yaw (radians) when auto-framing '
                             '(default -0.62, or $OPENGLCONTEXT_VIEW_YAW)')
    parser.add_argument('--margin', type=float, metavar='FACTOR',
                        help='auto-frame fit factor (default 1.15); below 1 pulls '
                             'the camera in so the model fills more of the frame')
    parser.add_argument('--elevation', type=float, metavar='FRAC',
                        help='auto-frame camera height as a fraction of the model '
                             'radius (default 0.22)')
    parser.add_argument('--tilt', type=float, metavar='RADIANS',
                        help='auto-frame camera rotation about X in radians; negative looks down (default -0.10)')
    parser.add_argument('--eye', type=_parse_vec3, metavar='X,Y,Z',
                        help='explicit camera position (world space); with --look-at '
                             'this bypasses auto-framing (e.g. an interior shot)')
    parser.add_argument('--look-at', dest='look_at', type=_parse_vec3,
                        metavar='X,Y,Z', help='explicit camera target (world space)')
    return parser


def parse_args(argv: list[str] | None = None, prog: str = 'oglc-view',
               options: ViewerOptions | None = None) -> ViewerOptions:
    """Parse the viewer's command line into a :class:`ViewerOptions` (no GL).

    ``options`` is filled in and returned when given, so a program built on this
    one can start from its own defaults and let the user override them.
    """
    return build_parser(prog).parse_args(
        argv, namespace=options if options is not None else ViewerOptions())


class TestContext(ViewerContext):
    """``oglc-view`` itself: the viewing component, configured from the command line."""


def _list_cameras(source: str, format: Optional[str] = None) -> int:
    """Print the scene's camera names, for choosing one with ``--camera``.

    The adapter answers, so this works for every format rather than only the one
    the listing was first written for.
    """
    adapter = adapter_named(format) if format else adapter_for(source)
    scene = adapter.load(source)
    if not scene.cameras:
        say("(no cameras defined in %s)\n" % os.path.basename(source))
    for i, camera in enumerate(scene.cameras):
        # An author names a camera in whatever language they work in, and this
        # listing is how someone finds the name to pass to --camera.
        say("%d: %s\n" % (i, camera.get('name') or 'camera'))
    return 0


def main(argv: Optional[list[str]] = None, prog: str = 'oglc-view') -> Any:
    parser = build_parser(prog)
    options = parser.parse_args(argv, namespace=ViewerOptions())
    if options.pack:
        try:
            options.source = open_pack(options.pack)
        except (IOError, UnknownMember, BadCatalog) as error:
            parser.error(str(error))
    source = options.source or renderoptions.env_text('GLTF') or None
    declare_content_roots(options.content_roots)
    if options.list_cameras:
        if not source:
            parser.error('nothing to list cameras for (pass a path or a URL)')
        try:
            return _list_cameras(resolve_source(source) or source, options.format)
        except (UnknownSourceType, UnknownMember) as error:
            parser.error(str(error))

    if getattr(options, 'capture_video', None):
        # A recording wants a clean frame for the same reason a screenshot
        # does: the developer overlay is for watching, not for keeping.
        renderoptions.default_env('OPENGLCONTEXT_DISABLE_FPS_DISPLAY', '1')
        # Asked for now rather than at the first frame: a machine that cannot
        # record should say so before it opens a window and draws a world.
        from OpenGLContext.video.recorder import (
            RecordingUnavailable, load_encoder_api,
        )
        try:
            load_encoder_api()
        except RecordingUnavailable as error:
            parser.error(str(error))
        renderoptions.default_env('OPENGLCONTEXT_API', 'gl')
    apply_render_env(options)
    TestContext.options = options
    return TestContext.ContextMainLoop(**options.window())


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    main()
