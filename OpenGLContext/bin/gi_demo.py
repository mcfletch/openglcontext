"""oglc-gi-demo: a neon-lit alley at night, lit by traced global illumination.

The alley of :mod:`OpenGLContext.bin.gi_alley`: white plaster walls, wet stone, wood, brick and steel, and no light
but the neon strips, signs and windows that glow. What they light is lit by the rays of ``rayTracedGI``
(docs/vulkan.rst), so a wall takes the colour of the strip beside it. Walk with the arrow keys and switch the options:

``g``
    Traced global illumination on and off (``rayTracedGI``, and ``screenSpaceGI`` where the device traces no rays).
``r``
    Traced reflections on and off (``rayTracedReflections``): the puddles and the wet stone show the strips.
``e``
    The glowing surfaces as lamps on and off (``emissiveLights``): the neon lights what is near it with a traced shadow of its own, and
    the bounce light takes what the lamps give to the surfaces about them. Off, the rays alone bring the neon's light, which shows as grain.
``b``
    Bloom on and off (``bloom``): the glow round the neon.
``[`` and ``]``
    The intensity of the bounce light halved and doubled (``rayTracedGIIntensity``).
``m``
    The render scale a ``taau`` frame is drawn at: 1.0, 0.667, 0.5 (``renderScale``).

It draws with ``api='vulkan'`` on a device with ray queries; ``--api`` names another.
"""
from __future__ import annotations

import logging
import sys
from typing import Any, ClassVar, Optional

from OpenGLContext.bin.gi_alley import Alley

log = logging.getLogger(__name__)

__all__ = ['GIDemo', 'INTENSITIES', 'MODES', 'SCALES', 'arguments', 'main']

#: The ``temporalAA`` the command line offers.
MODES: tuple[str, ...] = ('off', 'taa', 'taau')

#: The ``renderScale`` the ``m`` key steps through.
SCALES: tuple[float, ...] = (1.0, 0.667, 0.5)

#: The least and most the ``[`` and ``]`` keys take ``rayTracedGIIntensity`` to.
INTENSITIES: tuple[float, float] = (0.25, 8.0)


class GIDemo:
    """The alley and what each key does to it; no GL.

    :attr:`children` is the scene. :meth:`press` applies a key to the context's definition and answers what
    it now is, as one line.
    """

    #: The keys :meth:`press` answers, and what each does.
    KEYS: ClassVar[dict[str, str]] = {
        'g': 'traced global illumination on and off',
        'r': 'traced reflections on and off',
        'e': 'the glowing surfaces as lamps on and off',
        'b': 'bloom on and off',
        '[': 'half the bounce light',
        ']': 'twice the bounce light',
        'm': 'the render scale of taau: 1.0, 0.667, 0.5',
    }

    def __init__(self) -> None:
        self.children: list[Any] = Alley().children

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to ``definition``; what it now is, or an empty answer for a key the demo does not use."""
        if key == 'g':
            on = not bool(definition.rayTracedGI)
            definition.rayTracedGI = definition.screenSpaceGI = on
            return 'traced global illumination %s' % ('on' if on else 'off')
        if key == 'r':
            definition.rayTracedReflections = not bool(definition.rayTracedReflections)
            return 'traced reflections %s' % ('on' if definition.rayTracedReflections else 'off')
        if key == 'e':
            definition.emissiveLights = not bool(definition.emissiveLights)
            return 'emissive lamps %s' % ('on' if definition.emissiveLights else 'off')
        if key == 'b':
            definition.bloom = not bool(definition.bloom)
            return 'bloom %s' % ('on' if definition.bloom else 'off')
        if key in '[]':
            intensity = float(definition.rayTracedGIIntensity) * (0.5 if key == '[' else 2.0)
            definition.rayTracedGIIntensity = min(INTENSITIES[1], max(INTENSITIES[0], intensity))
            return 'bounce light x%.2f' % definition.rayTracedGIIntensity
        if key == 'm':
            scale = float(definition.renderScale)
            nearest = min(range(len(SCALES)), key=lambda at: abs(SCALES[at] - scale))
            definition.renderScale = SCALES[(nearest + 1) % len(SCALES)]
            return 'render scale %.3f' % definition.renderScale
        return ''

    @classmethod
    def help(cls) -> str:
        """The keys, one to a line."""
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())

    @staticmethod
    def definition_fields(options: Any) -> dict[str, Any]:
        """The :class:`~OpenGLContext.contextdefinition.ContextDefinition` fields the demo opens with, from its parsed command line."""
        return {
            'rayTracedShadows': True, 'rayTracedReflections': not options.no_reflections,
            'rayTracedGI': not options.no_gi, 'screenSpaceGI': not options.no_gi, 'emissiveLights': not options.no_lamps,
            'bloom': True, 'temporalAA': options.taa, 'renderScale': options.render_scale,
        }


def build_parser() -> Any:
    """The command line of ``oglc-gi-demo``."""
    import argparse  # noqa: PLC0415 only the command parses arguments
    from OpenGLContext import apioption  # noqa: PLC0415 kept with the command line
    parser = argparse.ArgumentParser(
        prog='oglc-gi-demo',
        description=(__doc__ or '').split('\n\n')[0],
        epilog='keys:\n' + GIDemo.help(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--taa', choices=MODES, default='taau', help='temporal anti-aliasing to start with')
    parser.add_argument('--no-gi', action='store_true', help='start with global illumination off')
    parser.add_argument('--no-reflections', action='store_true', help='start with traced reflections off')
    parser.add_argument('--no-lamps', action='store_true', help='start with the glowing surfaces giving light by the rays alone, not as lamps')
    parser.add_argument('--render-scale', type=float, default=0.667, metavar='SCALE',
                        help='the fraction of the window a taau frame is drawn at, 0.5 to 1.0')
    apioption.add_api_argument(parser)
    parser.set_defaults(api='vulkan')
    return parser


def arguments(argv: Optional[list[str]] = None) -> Any:
    """The command line, parsed."""
    return build_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Open the alley in a window; ``--help`` prints the keys and exits."""
    options = arguments(argv)
    from OpenGLContext import apioption
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.scenegraph import basenodes

    class DemoContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.demo = GIDemo()
            self.sg = basenodes.sceneGraph(children=self.demo.children)
            for key in GIDemo.KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('oglc-gi-demo\n' + GIDemo.help())

        def OnKey(self, event: Any) -> None:
            said = self.demo.press(event.name, self.contextDefinition)
            if said:
                print(said)
                self.triggerRedraw(True)

    logging.basicConfig(level=logging.INFO)
    apioption.apply_api(options.api)
    DemoContext.ContextMainLoop(definition=ContextDefinition(
        title='OpenGLContext traced global illumination', size=(1280, 720),
        **GIDemo.definition_fields(options), **apioption.definition_fields(options.api)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
