"""oglc-fog-demo: a hall at dusk in a haze, with light shafts from its windows and from spots over the dais.

The hall of :mod:`OpenGLContext.bin.mirrorhall` (brick, plaster, sandstone, marble and bronze) under a low
orange sun that comes in through its two windows, with a warm haze in it: a ``Fog`` node with an extinction, which
``volumetricFog`` scatters the sun, the lamps and two spot lights in (docs/vulkan.rst, "Volumetric fog"). The windows'
glazing bars lay their shadow in the shafts.  The hall's marble floor is polished, so the shafts and the lit patches
show in it.

``f``
    Volumetric fog on and off (``volumetricFog``).
``[`` and ``]``
    The density of the haze halved and doubled, from an eighth to eight times what the node holds
    (``volumetricFogDensity``).
``a``
    The haze's anisotropy: even, forward, strongly forward (``Fog.anisotropy``).
``s``
    The sun on and off.
``l``
    The lamps and spots on and off.

The command line sets the starting options.  Volumetric fog runs on ``--api vulkan``; the shafts are shadowed by
the shadow maps, or by rays where ``--ray-shadows`` traces them.
"""
from __future__ import annotations

import logging
import sys
from typing import Any, ClassVar, Optional

from OpenGLContext.bin.mirrorhall import HEIGHT, Hall
from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.fog import Fog

log = logging.getLogger(__name__)

__all__ = ['ANISOTROPIES', 'DENSITIES', 'FogHall', 'SPOTS', 'SUN', 'arguments', 'main']

#: The sun's direction and colour: low and orange, coming in through the right wall's windows.
SUN = (-0.88, -0.40, -0.25)
SUN_COLOUR = (1.0, 0.66, 0.38)
#: The ``volumetricFogDensity`` the ``[`` and ``]`` keys move between.
DENSITIES: tuple[float, float] = (0.125, 8.0)
#: The anisotropies the ``a`` key steps through.
ANISOTROPIES: tuple[float, ...] = (0.0, 0.45, 0.8)
#: Where the spots over the dais hang: x and z, at the height of the cornice, aimed down and a little toward the far wall.
SPOTS: tuple[tuple[float, float], ...] = ((-3.0, -6.0), (3.0, -6.0))

#: The haze: 0.045 extinction per metre is a visibility of about 90 m.
HAZE_COLOUR = (1.0, 0.86, 0.70)
HAZE_EXTINCTION = 0.045


class FogHall:
    """The hall at dusk and what each key does to it; no GL.

    :attr:`children` is the scene. :meth:`press` applies a key to the scene and to the context's definition and
    answers what it now is, as one line.
    """

    #: The keys :meth:`press` answers, and what each does.
    KEYS: ClassVar[dict[str, str]] = {
        'f': 'volumetric fog on and off',
        '[': 'a thinner haze',
        ']': 'a thicker haze',
        'a': "the haze's anisotropy: even, forward, strongly forward",
        's': 'the sun on and off',
        'l': 'the lamps and spots on and off',
    }

    def __init__(self) -> None:
        self.fog = Fog(color=HAZE_COLOUR, extinction=HAZE_EXTINCTION, anisotropy=ANISOTROPIES[1], ambientIntensity=0.04)
        self.sun = basenodes.DirectionalLight(direction=SUN, color=SUN_COLOUR, intensity=30.0)
        self.lamps: list[Any] = []
        self.children: list[Any] = self._build()
        self._sun_intensity = float(self.sun.intensity)
        self._lamp_intensities = [float(lamp.intensity) for lamp in self.lamps]

    def _build(self) -> list[Any]:
        hall = Hall()
        polished = surfaces.pbr_material(hall.finish.floor, roughness=0.14)
        border = surfaces.pbr_material(hall.finish.border, roughness=0.18)
        room = hall.room()
        scene = [node for node in room if not isinstance(node, (basenodes.DirectionalLight, basenodes.Viewpoint, basenodes.Background))]
        for node in scene:
            if isinstance(node, basenodes.PointLight):
                node.color = (1.0, 0.80, 0.55)
                node.intensity = 0.3
                self.lamps.append(node)
        for x, z in SPOTS:
            spot = basenodes.SpotLight(
                location=(x, HEIGHT - 0.3, z), direction=(0.0, -1.0, -0.18), color=(1.0, 0.88, 0.70), intensity=60.0,
                beamWidth=0.22, cutOffAngle=0.42, attenuation=(1.0, 0.0, 0.03), radius=30.0)
            self.lamps.append(spot)
            scene.append(spot)
        sky = basenodes.Background(
            skyColor=[(0.10, 0.12, 0.24), (0.55, 0.36, 0.30), (0.95, 0.62, 0.36)], skyAngle=[1.2, 1.5],
            groundColor=[(0.10, 0.09, 0.08), (0.20, 0.15, 0.11)], groundAngle=[1.35])
        # Across the hall toward a window, whose shaft comes toward the eye; and from the near end toward the dais.
        windows = basenodes.Viewpoint(position=(-7.2, 1.4, 3.5), orientation=(0.0, 1.0, 0.0, -1.745), description='Windows')
        dais = basenodes.Viewpoint(position=(1.0, 1.5, 7.0), orientation=(0.0, 1.0, 0.0, 0.1), description='Dais')
        return [windows, dais, self.sun, self.fog, sky, *scene, *hall.floor(polished, border)]

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to the scene and ``definition``; what it now is, or an empty answer for a key the demo does not use."""
        if key == 'f':
            definition.volumetricFog = not bool(definition.volumetricFog)
            return 'volumetric fog %s' % ('on' if definition.volumetricFog else 'off')
        if key in '[]':
            density = float(definition.volumetricFogDensity) * (0.5 if key == '[' else 2.0)
            definition.volumetricFogDensity = min(DENSITIES[1], max(DENSITIES[0], density))
            return 'haze density %.3g times the node\'s' % definition.volumetricFogDensity
        if key == 'a':
            now = float(self.fog.anisotropy)
            nearest = min(range(len(ANISOTROPIES)), key=lambda at: abs(ANISOTROPIES[at] - now))
            self.fog.anisotropy = ANISOTROPIES[(nearest + 1) % len(ANISOTROPIES)]
            return 'anisotropy %.2f' % self.fog.anisotropy
        if key == 's':
            self.sun.intensity = 0.0 if float(self.sun.intensity) > 0.0 else self._sun_intensity
            return 'sun %s' % ('on' if float(self.sun.intensity) > 0.0 else 'off')
        if key == 'l':
            on = not all(float(lamp.intensity) > 0.0 for lamp in self.lamps)
            for lamp, intensity in zip(self.lamps, self._lamp_intensities):
                lamp.intensity = intensity if on else 0.0
            return 'lamps %s' % ('on' if on else 'off')
        return ''

    @classmethod
    def help(cls) -> str:
        """The keys, one to a line."""
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())


def build_parser() -> Any:
    """The command line of ``oglc-fog-demo``."""
    import argparse  # noqa: PLC0415 only the command parses arguments
    from OpenGLContext import apioption  # noqa: PLC0415 kept with the command line
    parser = argparse.ArgumentParser(
        prog='oglc-fog-demo',
        description=(__doc__ or '').split('\n\n')[0],
        epilog='keys:\n' + FogHall.help(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--no-fog', action='store_true', help='start with volumetric fog off')
    parser.add_argument('--density', type=float, default=1.0, metavar='SCALE',
                        help='the scale on the haze\'s extinction, 0.125 to 8')
    parser.add_argument('--ray-shadows', action='store_true', help='trace the shadows by ray query, which shadows the shafts as well')
    parser.add_argument('--taa', choices=('off', 'taa', 'taau'), default='off', help='temporal anti-aliasing to start with')
    parser.add_argument('--render-scale', type=float, default=1.0, metavar='SCALE',
                        help='the fraction of the window a taau frame is drawn at, 0.5 to 1.0')
    apioption.add_api_argument(parser)
    return parser


def arguments(argv: Optional[list[str]] = None) -> Any:
    """The command line, parsed."""
    return build_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Open the hall in a window; ``--help`` prints the keys and exits."""
    options = arguments(argv)
    from OpenGLContext import apioption
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition

    class FogContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.hall = FogHall()
            self.sg = basenodes.sceneGraph(children=self.hall.children)
            for key in FogHall.KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('oglc-fog-demo\n' + FogHall.help())

        def OnKey(self, event: Any) -> None:
            said = self.hall.press(event.name, self.contextDefinition)
            if said:
                print(said)
                self.triggerRedraw(True)

    logging.basicConfig(level=logging.INFO)
    apioption.apply_api(options.api or 'vulkan')
    FogContext.ContextMainLoop(definition=ContextDefinition(
        title='OpenGLContext volumetric fog', size=(1280, 720),
        volumetricFog=not options.no_fog, volumetricFogDensity=options.density, rayTracedShadows=options.ray_shadows,
        bloom=True, iblIntensity=0.2,
        temporalAA=options.taa, renderScale=options.render_scale,
        **apioption.definition_fields(options.api or 'vulkan')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
