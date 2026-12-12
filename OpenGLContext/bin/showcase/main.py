"""oglc-showcase: the Vulkan renderer's showcase, a petrol station at dusk with every feature on.

A forecourt under a long red-neon canopy, a lattice mast carrying a giant tyre and a neon arrow, a tyre shop, street lamps, parked and
driving cars, people, palms and a skyline in haze.  The window is an ``api='vulkan'`` context with ``emissiveLights``,
``volumetricFog``, ``weather``, traced shadows, reflections and occlusion, bloom and ``temporalAA``.  Walk with the arrow keys,
or play one of the camera paths (``1`` the crane shot, ``2`` the walk through the forecourt, ``3`` the drive along the road,
``0`` stops it), and switch the features with the keys (``--help`` lists them).
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from collections.abc import Callable
from typing import Any, Optional

__all__ = ['PATHS', 'arguments', 'car_models', 'main', 'path_file', 'play']

#: The camera paths, by the key that plays each.
PATHS: dict[str, str] = {'1': 'hero', '2': 'walk', '3': 'drive'}
_DIRECTORY = Path(__file__).parent / 'paths'


def car_models(directory: Optional[str]) -> Any:
    """The :class:`~OpenGLContext.bin.showcase.assets.gltfcars.CarModels` of ``directory``, or None where no directory is named."""
    if not directory:
        return None
    from OpenGLContext.bin.showcase.assets.gltfcars import CarModels  # noqa: PLC0415 only a run that names a directory reads the files

    return CarModels(directory)


def path_file(name: str) -> Path:
    """The JSON file of the camera path ``name``."""
    return _DIRECTORY / ('%s.json' % name)


def build_parser() -> Any:
    """The command line of ``oglc-showcase``."""
    import argparse  # noqa: PLC0415 only the command parses arguments

    from OpenGLContext import apioption  # noqa: PLC0415 kept with the command line
    from OpenGLContext.bin.showcase.scene import Showcase  # noqa: PLC0415 kept with the command line

    keys = Showcase.help() + '\n  1 2 3 -- play the crane, walk and drive camera paths; 0 stops'
    parser = argparse.ArgumentParser(prog='oglc-showcase', description=(__doc__ or '').split('\n\n')[0], epilog='keys:\n' + keys,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--size', default='1280x720', metavar='WxH', help='the window size')
    parser.add_argument('--render-scale', type=float, default=1.0, metavar='SCALE', help='the fraction of the window a taau frame is drawn at, 0.5 to 1.0')
    parser.add_argument('--taa', choices=('taa', 'taau', 'off'), default='taau', help='temporal anti-aliasing to start with')
    parser.add_argument('--path', choices=sorted(PATHS.values()), help='play a camera path from the start')
    parser.add_argument('--loop', action='store_true', help='play the camera path again when it ends')
    parser.add_argument('--at', metavar='PATH:SECONDS', help='hold the camera at a time of a path, for a still, e.g. hero:6')
    parser.add_argument('--detail', type=float, default=1.0, help='the scale of the generated maps; under 1 builds faster')
    parser.add_argument('--full-quality', action='store_true', help='draw at full quality however long the GPU takes (qualityLadder off); --at does too')
    parser.add_argument('--no-rays', action='store_true', help='start with no traced shadows, reflections or occlusion')
    parser.add_argument('--emissive-threshold', type=float, default=3.0, help='the emissive radiance from which a shape is a light')
    parser.add_argument('--no-emissive', action='store_true', help='start with emissive shapes giving no light')
    parser.add_argument('--no-weather', action='store_true', help='start without the weather option')
    parser.add_argument('--omit', default='', metavar='PARTS', help="leave out parts of the scene, to measure them: a comma list of litter, midrise, people, planters, sway")
    parser.add_argument('--no-traffic', action='store_true', help='leave out the cars that drive the road')
    parser.add_argument('--cars', metavar='DIR', help='draw the cars from the modelled .glb files in DIR (<model>/<model>.glb) where there is a model for them')
    parser.add_argument('--gi', action='store_true', help='start with traced global illumination, which costs about 27 ms a frame at 4K from 1080p')
    parser.add_argument('--no-fog', action='store_true', help='start with no volumetric fog')
    parser.add_argument('--fog-density', type=float, default=1.0, help='a scale on the haze\'s extinction')
    parser.add_argument('--exposure', type=float, default=0.95, help='the exposure the frame is tone mapped at')
    parser.add_argument('--rain', action='store_true', help='start with rain')
    parser.add_argument('--time', choices=('dusk', 'late', 'night'), default='dusk', help='the time of day to start at')
    apioption.add_api_argument(parser)
    return parser


def arguments(argv: Optional[list[str]] = None) -> Any:
    """The command line, parsed."""
    return build_parser().parse_args(argv)


def definition_fields(options: Any) -> dict[str, Any]:
    """The context definition fields the command line asks for; the ray, fog and weather options need ``api='vulkan'``."""
    from OpenGLContext import apioption, renderoptions  # noqa: PLC0415 kept with the command line

    api = options.api or 'vulkan'
    fields: dict[str, Any] = dict(
        temporalAA=options.taa, renderScale=options.render_scale, bloom=True, ibl='full', iblIntensity=0.18, exposure=options.exposure, shadowCascades=2,
        emissiveLights=not options.no_emissive, emissiveLightThreshold=options.emissive_threshold, weather=not options.no_weather, ambientOcclusion='gtao', volumetricFog=not options.no_fog,
        volumetricFogRange=220.0, volumetricFogDensity=options.fog_density)
    if not options.no_rays:
        fields.update(rayTracedShadows=True, rayTracedReflections=True, rayTracedOcclusion=True, rayTracedGI=options.gi)
    # Settings give way where the GPU cannot hold the frame time; a still is the picture at full quality.
    fields['qualityLadder'] = not (options.full_quality or options.at) and renderoptions.env_flag('OPENGLCONTEXT_QUALITY_LADDER', True)
    fields.update(apioption.definition_fields(api))
    if renderoptions.env_text('OPENGLCONTEXT_BACKEND').strip():
        # a run that names its window system (the offscreen 'vulkan' one, say) is not given a GLFW window over it
        fields.pop('windowsystem', None)
    return fields


def play(options: Any, fields: dict[str, Any], make_scene: Callable[[], Any], paths: dict[str, str], *, title: str,
         setup: Optional[Callable[[Any, Any], None]] = None) -> int:
    """Open a window on the scene ``make_scene`` builds, with the camera paths ``paths`` (key to name) on its number keys.

    ``options`` carries ``size``, ``at``, ``path`` and ``loop``; the scene has ``children``, ``routes``, ``press`` and ``KEYS``.  ``setup`` is called with the
    scene once it is built and the context's definition.  This is what ``oglc-showcase``, ``oglc-bridge`` and ``oglc-garden`` run.  A scene with a ``start(context)`` method has it called once the scene is in the context.
    """
    from OpenGLContext import apioption, gcpacing
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.events import systemtime
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.viewer.camerapath import CameraPath

    width, height = (int(part) for part in options.size.lower().split('x'))
    still = None
    if options.at:
        name, _, seconds = options.at.partition(':')
        still = (name, float(seconds or 0.0))

    class SceneContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.pacing = gcpacing.Pacing(settle=60)
            # The scene is made with no collection, and what it holds is then out of the collector's way for the rest of the run.
            with self.pacing.loading():
                self.make_scene()

        def make_scene(self) -> None:
            self.showcase = make_scene()
            self.sg = basenodes.sceneGraph(children=self.showcase.children)
            for route in self.showcase.routes:
                self.sg.addRoute(*route)
            if hasattr(self.showcase, 'start'):
                # a scene that animates itself (a swaying canopy) is stepped by the context each frame
                self.showcase.start(self)
            if setup is not None:
                setup(self.showcase, self.contextDefinition)
            self.paths = {name: CameraPath.read(path_file(name)) for name in paths.values()}
            self.playing = None if still else options.path
            self.started: Optional[float] = None
            self.waited = 0
            self.held = still
            for key in list(self.showcase.KEYS) + list(paths) + ['0']:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('%s\n%s' % (title, self.showcase.help()))

        def OnKey(self, event: Any) -> None:
            key = event.name
            if key in paths:
                self.playing, self.started, self.held = paths[key], None, None
                print('camera path: %s' % self.playing)
            elif key == '0':
                self.playing = None
                print('camera path stopped')
            else:
                said = self.showcase.press(key, self.contextDefinition)
                if said:
                    print(said)
            self.triggerRedraw(True)

        def wantsMoreFrames(self) -> bool:
            # An offscreen loop runs a frame's idle phases (the camera path, the people) only while the context wants more frames, so a camera
            # path that plays asks for them: a window runs them every frame, and a run with no window measures what a window shows.
            return bool(BaseContext.wantsMoreFrames(self) or getattr(self, 'playing', None) is not None)

        def OnIdle(self, *_arguments: Any) -> int:
            self.pacing.frame(not BaseContext.wantsMoreFrames(self))
            if self.held is not None:
                name, seconds = self.held
                self._pose(self.paths[name], seconds)
                self.triggerRedraw(True)
                return 1
            if self.playing is not None:
                if self.started is None and self.shapesPreparing() and self.waited < 600:
                    # a path starts once the pass has built what the scene holds (or after 600 frames), so that nothing arrives while the camera moves
                    self.waited += 1
                    self._pose(self.paths[self.playing], 0.0)
                    self.triggerRedraw(True)
                    return 1
                now = systemtime.systemTime()
                if self.started is None:
                    self.started = now
                path = self.paths[self.playing]
                self._pose(path, now - self.started)
                if now - self.started > path.duration:
                    if options.loop:
                        self.started = now
                        self.getViewPlatform().cut()
                    else:
                        self.playing = None
                self.triggerRedraw(True)
                return 1
            return 0

        def _pose(self, path: CameraPath, seconds: float) -> None:
            platform = self.getViewPlatform()
            platform.setPosition([float(v) for v in path.eye_at(seconds)])
            platform.quaternion = path.quaternion_at(seconds)

    logging.basicConfig(level=logging.INFO)
    apioption.apply_api(options.api or 'vulkan')
    SceneContext.ContextMainLoop(definition=ContextDefinition(title=title, size=(width, height), **fields))
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    """Open the showcase in a window; ``--help`` prints the keys and exits."""
    options = arguments(argv)
    from OpenGLContext.bin.showcase.scene import Showcase

    def setup(showcase: Showcase, definition: Any) -> None:
        if options.rain:
            showcase.weather.rainIntensity = 0.5
        wanted = {'dusk': 0, 'late': 1, 'night': 2}[options.time]
        while showcase.time != wanted:
            showcase.press('n', definition)

    return play(options, definition_fields(options),
                lambda: Showcase(options.detail, traffic=not options.no_traffic, omit=[part for part in options.omit.split(',') if part], models=car_models(options.cars)), PATHS,
                title='OpenGLContext showcase', setup=setup)


if __name__ == '__main__':
    sys.exit(main())
