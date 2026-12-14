"""oglc-bridge: a street and a canal in full sun under a highway on piers, drawn with traced global illumination."""
from __future__ import annotations

from typing import Any, Optional

__all__ = ['PATHS', 'arguments', 'definition_fields', 'main']

#: Where a parked model stands when the command line does not say: ``(x, z, heading)``, on the street under the highway.
PARKED_AT = (3.0, -16.0, 112.0)


def _parked(given: str) -> tuple[str, Optional[tuple[float, float, float]]]:
    """``FILE`` or ``FILE@X,Z,HEADING`` as the file and where it goes, None where not said."""
    path, at, place = given.rpartition('@')
    if at:
        try:
            x, z, heading = (float(v) for v in place.split(','))
        except ValueError:
            pass
        else:
            return path, (x, z, heading)
    return given, None


#: The camera paths, by the key that plays each.
PATHS: dict[str, str] = {'1': 'underpass', '2': 'quay', '3': 'rise', '4': 'canal', '5': 'lawn'}


def build_parser() -> Any:
    """The command line of ``oglc-bridge``."""
    import argparse  # noqa: PLC0415 only the command parses arguments

    from OpenGLContext import apioption  # noqa: PLC0415 kept with the command line
    from OpenGLContext.bin.showcase.bridge import TIMES, Bridge  # noqa: PLC0415 kept with the command line

    parser = argparse.ArgumentParser(prog='oglc-bridge', description=(__doc__ or '').split('\n\n')[0], epilog='keys:\n' + Bridge.help(),
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--size', default='1280x720', metavar='WxH', help='the window size')
    parser.add_argument('--render-scale', type=float, default=1.0, metavar='SCALE', help='the fraction of the window a taau frame is drawn at, 0.5 to 1.0')
    parser.add_argument('--taa', choices=('taa', 'taau', 'off'), default='taau', help='temporal anti-aliasing to start with')
    parser.add_argument('--path', choices=sorted(PATHS.values()), help='play a camera path from the start')
    parser.add_argument('--loop', action='store_true', help='play the camera path again when it ends')
    parser.add_argument('--at', metavar='PATH:SECONDS', help='hold the camera at a time of a path, for a still, e.g. underpass:6')
    parser.add_argument('--detail', type=float, default=1.0, help='the scale of the generated maps; under 1 builds faster')
    parser.add_argument('--no-gi', action='store_true', help='start with no traced global illumination')
    parser.add_argument('--gi-far', type=float, default=40.0, metavar='METRES', help='the distance from the eye beyond which a pixel takes the irradiance cache and sends no ray')
    parser.add_argument('--gi-rays', type=int, default=1, help='rays a traced pixel sends each frame')
    parser.add_argument('--reference', type=int, default=0, metavar='HITS', help='the bounce light as a path trace of that many surface hits, to compare the drawn light against')
    parser.add_argument('--no-rays', action='store_true', help='start with no traced shadows, reflections or occlusion')
    parser.add_argument('--no-fog', action='store_true', help='start with no volumetric fog')
    parser.add_argument('--fog-density', type=float, default=1.0, help="a scale on the haze's extinction")
    parser.add_argument('--exposure', type=float, default=0.7, help='the exposure the frame is tone mapped at')
    parser.add_argument('--time', type=int, choices=range(len(TIMES)), default=0, help='the time of day to start at: ' + ', '.join('%d %s' % (k, n) for k, (n, _) in enumerate(TIMES)))
    parser.add_argument('--omit', default='', metavar='PARTS', help='leave out parts of the scene, to measure them: a comma list of people, skyline, palms, highway, flora, dress, facades, films')
    parser.add_argument('--park', action='append', default=[], type=_parked, metavar='FILE[@X,Z,HEADING]',
                        help='stand a glTF model in the scene, such as a car: at X,Z metres, its front turned HEADING degrees from +z (default %g,%g,%g)' % PARKED_AT)
    parser.add_argument('--no-traffic', action='store_true', help='leave out the cars and bicycles that move')
    apioption.add_api_argument(parser)
    return parser


def arguments(argv: Optional[list[str]] = None) -> Any:
    """The command line, parsed."""
    return build_parser().parse_args(argv)


def definition_fields(options: Any) -> dict[str, Any]:
    """The context definition fields the command line asks for; the ray options need ``api='vulkan'``."""
    from OpenGLContext import apioption, renderoptions  # noqa: PLC0415 kept with the command line

    api = options.api or 'vulkan'
    fields: dict[str, Any] = dict(
        temporalAA=options.taa, renderScale=options.render_scale, bloom=True, ibl='full', iblIntensity=1.0, exposure=options.exposure, shadowCascades=3,
        ambientOcclusion='gtao', volumetricFog=not options.no_fog, volumetricFogRange=400.0, volumetricFogDensity=options.fog_density, rayTracedWater=True,
        weather=True, emissiveLights=False)
    if not options.no_rays:
        fields.update(rayTracedShadows=True, rayTracedReflections=True, rayTracedOcclusion=True)
        fields.update(rayTracedGI=not options.no_gi, rayTracedGIFar=options.gi_far, rayTracedGIRays=options.gi_rays, rayTracedGIRange=60.0)
        if options.reference:
            fields.update(rayTracedGI=True, rayTracedGIReference=options.reference, rayTracedGIRays=16, rayTracedGIRange=1000.0)
    fields.update(apioption.definition_fields(api))
    if renderoptions.env_text('OPENGLCONTEXT_BACKEND').strip():
        fields.pop('windowsystem', None)
    return fields


def main(argv: Optional[list[str]] = None) -> int:
    """Open the bridge scene in a window; ``--help`` prints the keys and exits."""
    options = arguments(argv)
    from OpenGLContext.bin.showcase.bridge import Bridge  # noqa: PLC0415 only the window needs the scene
    from OpenGLContext.bin.showcase.main import play  # noqa: PLC0415 only the window needs it

    def scene() -> Bridge:
        made = Bridge(options.detail, traffic=not options.no_traffic, omit=[part for part in options.omit.split(',') if part], time=options.time)
        for path, place in options.park:
            made.park(path, *(place or PARKED_AT))
        return made

    return play(options, definition_fields(options), scene, PATHS, title='OpenGLContext bridge')
