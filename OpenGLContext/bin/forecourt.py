"""oglc-forecourt: a petrol forecourt at dusk, lit by a neon strip, a price sign and 120 coloured bulbs.

A canopy over four pumps, a brick shop behind it, a pole sign and three strings of coloured festoon bulbs over the wet asphalt.
The scene is for the lighting of ``api='vulkan'``: the neon strip, the sign and the shop's windows are emissive shapes that light the
ground and the pumps (``emissiveLights``), the bulbs are 120 point lights, and the lights cast traced shadows (``rayTracedShadows``).
Walk with the arrow keys and switch the options (docs/vulkan.rst):

``e``
    Emissive shapes as lights on and off (``emissiveLights``): the neon strip, the sign and the windows.
``s``
    Traced shadows on and off (``rayTracedShadows``).
``b``
    The bulbs on and off: 120 point lights and their glow.
``t``
    Temporal anti-aliasing: ``taa``, ``taau``, off (``temporalAA``), which averages the noise of the sampled shadows.

The command line sets the starting options.
"""
from __future__ import annotations

import logging
import math
import sys
from typing import Any, ClassVar, Optional

import numpy as np

from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

log = logging.getLogger(__name__)

__all__ = ['BULB_COLOURS', 'BULBS', 'CANOPY', 'Forecourt', 'MODES', 'arguments', 'main']

#: The ``temporalAA`` the ``t`` key steps through.
MODES: tuple[str, ...] = ('taa', 'taau', 'off')

#: The canopy's size over the pumps: across x, along z, and the height of its underside, in metres.
CANOPY: tuple[float, float, float] = (12.0, 7.0, 4.6)

#: The festoon strings: where each starts and ends (x, y, z) between its posts, and how far it sags.
STRINGS: tuple[tuple[tuple[float, float, float], tuple[float, float, float], float], ...] = (
    ((-14.0, 4.4, 9.0), (14.0, 4.4, 9.0), 1.1),
    ((-14.0, 4.0, 14.0), (14.0, 4.0, 14.0), 1.4),
    ((-14.0, 3.6, 19.0), (14.0, 3.6, 19.0), 1.2),
)

#: Bulbs on each string.
BULBS = 40

#: The colours of the bulbs, in linear light.
BULB_COLOURS: tuple[tuple[float, float, float], ...] = (
    (1.0, 0.18, 0.12), (1.0, 0.62, 0.10), (0.95, 0.9, 0.2), (0.15, 0.9, 0.3), (0.12, 0.55, 1.0), (0.7, 0.2, 1.0))

#: The emissive strength of a bulb, under the threshold of the lights a glowing shape is given: a bulb lights by its own point light.
BULB_GLOW = 2.0
#: The emissive colour, in linear radiance, at which a shape lights its surroundings in this scene.
LIGHT_THRESHOLD = 3.0

_UP = (0.0, 1.0, 0.0, 0.0)
_FLAT = (1.0, 0.0, 0.0, -math.pi / 2)


def _glow(colour: tuple[float, float, float], strength: float, base: tuple[float, float, float] = (0.04, 0.04, 0.04)) -> Any:
    return PhysicalMaterial(baseColor=base, metallic=0.0, roughness=0.5, emissiveColor=colour, emissiveStrength=strength)


def _sign_image() -> Any:
    """The price board's picture: warm digits on black, a line of fuel names and prices, flipped as a box face reads its texture."""
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new('RGB', (256, 384), (20, 14, 10))
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default(size=44)
    except TypeError:
        font = ImageFont.load_default()
    for row, (name, price) in enumerate((('UNL', '1.89'), ('SUP', '2.04'), ('DSL', '1.95'))):
        top = 20 + row * 120
        draw.rectangle((10, top, 246, top + 100), outline=(255, 200, 90), width=4)
        draw.text((24, top + 24), name, fill=(255, 220, 140), font=font)
        draw.text((130, top + 24), price, fill=(255, 190, 70), font=font)
    return image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)


class Forecourt:
    """The forecourt and what each key does to it; no GL.

    :attr:`children` is the scene, :attr:`bulbs` the 120 bulb lights. :meth:`press` applies a key to the context's definition and
    answers what it now is, as one line.
    """

    #: The keys :meth:`press` answers, and what each does.
    KEYS: ClassVar[dict[str, str]] = {
        'e': 'the neon strip, sign and windows as lights, on and off',
        's': 'traced shadows on and off',
        'b': 'the bulbs on and off',
        't': 'temporal anti-aliasing: taa, taau, off',
    }

    def __init__(self) -> None:
        self.bulbs: list[Any] = []
        self.children: list[Any] = self._build()

    # -- the scene ---------------------------------------------------------
    def _build(self) -> list[Any]:
        scene: list[Any] = [
            basenodes.NavigationInfo(headlight=False, type=['WALK', 'ANY'], speed=3.0, avatarSize=[0.4, 1.7, 0.5]),
            basenodes.Viewpoint(position=(-7.5, 1.7, 23.0), orientation=(0.0, 1.0, 0.0, -0.28), description='forecourt'),
            basenodes.Background(skyColor=[(0.02, 0.03, 0.09), (0.16, 0.12, 0.2), (0.55, 0.28, 0.2)], skyAngle=[1.2, 1.5707],
                                 groundColor=[(0.01, 0.01, 0.015), (0.03, 0.03, 0.04)], groundAngle=[1.5707]),
            basenodes.DirectionalLight(direction=(0.3, -0.6, -0.7), color=(0.35, 0.4, 0.7), intensity=0.25, shadows=False),
        ]
        scene += self._ground()
        scene += self._shop()
        scene += self._canopy()
        scene += self._pumps()
        scene += self._pole_sign()
        scene += self._bench()
        scene += self._cars()
        scene += self._festoons()
        return scene

    def _ground(self) -> list[Any]:
        asphalt = surfaces.pbr_material(surfaces.plaster(colour=(0.10, 0.10, 0.11), seed=11), roughness=0.38, metallic=0.0)
        kerb = surfaces.pbr_material(surfaces.sandstone(colour=(0.42, 0.38, 0.33)), roughness=0.7, metallic=0.0)
        ground = surfaces.shape(surfaces.panel(60.0, 50.0, repeat=2.5), asphalt, (0.0, 0.0, 10.0), _FLAT)
        island = surfaces.shape(surfaces.block((10.0, 0.18, 2.4), repeat=1.0), kerb, (0.0, 0.09, 3.0))
        return [ground, island]

    def _shop(self) -> list[Any]:
        brick = surfaces.pbr_material(surfaces.brick(colour=(0.34, 0.12, 0.07)), roughness=0.9, metallic=0.0)
        wall = surfaces.shape(surfaces.panel(26.0, 5.0, repeat=1.2), brick, (0.0, 2.5, -4.0))
        scene = [wall]
        for number in range(5):
            x = -9.0 + 4.5 * number
            scene.append(basenodes.Transform(translation=(x, 2.0, -3.9), children=[
                basenodes.Shape(geometry=basenodes.Box(size=(2.6, 1.6, 0.08)),
                                appearance=basenodes.Appearance(material=_glow((1.0, 0.55, 0.22), 3.6)))]))
            scene.append(basenodes.Transform(translation=(x, 2.0, -3.95), children=[
                basenodes.Shape(geometry=basenodes.Box(size=(2.9, 1.9, 0.06)),
                                appearance=basenodes.Appearance(material=PhysicalMaterial(
                                    baseColor=(0.1, 0.1, 0.1), metallic=0.8, roughness=0.35)))]))
        return scene

    def _canopy(self) -> list[Any]:
        width, depth, height = CANOPY
        # painted steel: a metal this wide and this close to the neon would show the grain of a rough traced reflection
        steel = surfaces.pbr_material(surfaces.plaster(colour=(0.82, 0.83, 0.85), seed=21), roughness=0.55, metallic=0.0)
        scene = [surfaces.shape(surfaces.block((width, 0.35, depth), repeat=1.0), steel, (0.0, height + 0.2, 3.0))]
        for x, z in ((-5.4, 0.4), (5.4, 0.4), (-5.4, 5.6), (5.4, 5.6)):
            scene.append(surfaces.shape(surfaces.block((0.4, height, 0.4), repeat=1.0, chamfer=0.05), steel, (x, height / 2, z)))
        # the neon along the front edge, and a cooler one along the back
        scene.append(basenodes.Transform(translation=(0.0, height - 0.05, 6.55), children=[
            basenodes.Shape(geometry=basenodes.Box(size=(width - 0.4, 0.09, 0.09)),
                            appearance=basenodes.Appearance(material=_glow((1.0, 0.06, 0.04), 9.0)))]))
        scene.append(basenodes.Transform(translation=(0.0, height - 0.05, -0.55), children=[
            basenodes.Shape(geometry=basenodes.Box(size=(width - 0.4, 0.09, 0.09)),
                            appearance=basenodes.Appearance(material=_glow((0.08, 0.5, 1.0), 7.0)))]))
        return scene

    def _pumps(self) -> list[Any]:
        paint = PhysicalMaterial(baseColor=(0.7, 0.05, 0.05), metallic=0.3, roughness=0.3)
        panel = PhysicalMaterial(baseColor=(0.85, 0.85, 0.88), metallic=0.9, roughness=0.25)
        scene = []
        for x in (-3.9, -1.3, 1.3, 3.9):
            scene.append(basenodes.Transform(translation=(x, 1.0, 3.0), children=[
                basenodes.Shape(geometry=basenodes.Box(size=(0.7, 1.7, 0.5)), appearance=basenodes.Appearance(material=paint))]))
            scene.append(basenodes.Transform(translation=(x, 1.35, 3.27), children=[
                basenodes.Shape(geometry=basenodes.Box(size=(0.5, 0.45, 0.06)), appearance=basenodes.Appearance(material=panel))]))
        return scene

    def _pole_sign(self) -> list[Any]:
        from OpenGLContext.scenegraph.imagedata import ImageDataTexture

        steel = PhysicalMaterial(baseColor=(0.5, 0.52, 0.56), metallic=1.0, roughness=0.35)
        board = PhysicalMaterial(baseColor=(0.05, 0.05, 0.05), metallic=0.0, roughness=0.5, emissiveColor=(1.0, 0.8, 0.45),
                                 emissiveStrength=5.0, emissiveTexture=ImageDataTexture(image=_sign_image()))
        return [
            basenodes.Transform(translation=(10.0, 3.0, 8.0), children=[
                basenodes.Shape(geometry=basenodes.Box(size=(0.25, 6.0, 0.25)), appearance=basenodes.Appearance(material=steel))]),
            basenodes.Transform(translation=(10.0, 5.6, 8.0), children=[
                basenodes.Shape(geometry=basenodes.Box(size=(1.8, 2.7, 0.3)), appearance=basenodes.Appearance(material=board))]),
        ]

    def _bench(self) -> list[Any]:
        timber = surfaces.pbr_material(surfaces.wood(colour=(0.45, 0.27, 0.13)), roughness=0.8, metallic=0.0)
        scene = [surfaces.shape(surfaces.block((2.0, 0.08, 0.5), repeat=0.5), timber, (-11.0, 0.5, -2.2))]
        for x in (-11.8, -10.2):
            scene.append(surfaces.shape(surfaces.block((0.08, 0.5, 0.45), repeat=0.5), timber, (x, 0.25, -2.2)))
        return scene

    def _cars(self) -> list[Any]:
        scene = []
        for x, z, turn, colour in ((-10.5, 12.0, 0.45, (0.05, 0.12, 0.45)), (7.0, 14.0, -0.35, (0.55, 0.55, 0.58))):
            paint = PhysicalMaterial(baseColor=colour, metallic=0.7, roughness=0.22)
            glass = PhysicalMaterial(baseColor=(0.02, 0.03, 0.04), metallic=0.0, roughness=0.05)
            lamp = _glow((1.0, 0.95, 0.8), 3.0, (0.8, 0.8, 0.8))
            parts: list[Any] = [
                basenodes.Transform(translation=(0.0, 0.55, 0.0), children=[
                    basenodes.Shape(geometry=basenodes.Box(size=(1.8, 0.7, 4.2)), appearance=basenodes.Appearance(material=paint))]),
                basenodes.Transform(translation=(0.0, 1.1, -0.2), children=[
                    basenodes.Shape(geometry=basenodes.Box(size=(1.6, 0.5, 2.2)), appearance=basenodes.Appearance(material=glass))]),
            ]
            for side in (-0.65, 0.65):
                parts.append(basenodes.Transform(translation=(side, 0.65, 2.12), children=[
                    basenodes.Shape(geometry=basenodes.Sphere(radius=0.12), appearance=basenodes.Appearance(material=lamp))]))
                parts.append(basenodes.SpotLight(location=(side, 0.65, 2.2), direction=(0.0, -0.08, 1.0), color=(1.0, 0.95, 0.8),
                                                 intensity=40.0, radius=30.0, cutOffAngle=0.55, beamWidth=0.35,
                                                 attenuation=(0.0, 0.0, 1.0)))
            scene.append(basenodes.Transform(translation=(x, 0.0, z), rotation=(0.0, 1.0, 0.0, turn), children=parts))
        return scene

    def _festoons(self) -> list[Any]:
        """Three strings of bulbs, each a point light and a small glowing sphere, over the forecourt."""
        looks = [basenodes.Appearance(material=_glow(colour, BULB_GLOW, (0.2, 0.2, 0.2))) for colour in BULB_COLOURS]
        scene: list[Any] = []
        for string, (start, end, sag) in enumerate(STRINGS):
            for number in range(BULBS):
                fraction = (number + 0.5) / BULBS
                point = np.array(start) + (np.array(end) - np.array(start)) * fraction
                point[1] -= sag * 4.0 * fraction * (1.0 - fraction)
                kind = (number + 2 * string) % len(BULB_COLOURS)
                light = basenodes.PointLight(
                    location=(float(point[0]), float(point[1]), float(point[2])), color=BULB_COLOURS[kind], intensity=0.6,
                    attenuation=(0.0, 0.0, 1.0), radius=30.0)
                self.bulbs.append(light)
                scene.append(light)
                scene.append(basenodes.Transform(translation=(float(point[0]), float(point[1]), float(point[2])), children=[
                    basenodes.Shape(geometry=basenodes.Sphere(radius=0.07), appearance=looks[kind], castShadow=False)]))
        for x in (-14.0, 14.0):
            for y, z in ((4.4, 9.0), (4.0, 14.0), (3.6, 19.0)):
                scene.append(basenodes.Transform(translation=(x, y / 2, z), children=[
                    basenodes.Shape(geometry=basenodes.Box(size=(0.15, y, 0.15)), appearance=basenodes.Appearance(
                        material=PhysicalMaterial(baseColor=(0.2, 0.2, 0.22), metallic=1.0, roughness=0.5)))]))
        return scene

    # -- the keys ------------------------------------------------------------
    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to ``definition``; what it now is, or an empty answer for a key the forecourt does not use."""
        if key == 'e':
            definition.emissiveLights = not bool(definition.emissiveLights)
            return 'emissive lights %s' % ('on' if definition.emissiveLights else 'off')
        if key == 's':
            definition.rayTracedShadows = not bool(definition.rayTracedShadows)
            return 'traced shadows %s' % ('on' if definition.rayTracedShadows else 'off')
        if key == 'b':
            now = not self.bulbs[0].on
            for light in self.bulbs:
                light.on = now
            return 'bulbs %s: %d lights' % ('on' if now else 'off', len(self.bulbs) if now else 0)
        if key == 't':
            mode = str(definition.temporalAA)
            definition.temporalAA = MODES[(MODES.index(mode) + 1) % len(MODES)] if mode in MODES else MODES[0]
            return 'temporal anti-aliasing: %s' % definition.temporalAA
        return ''

    @classmethod
    def help(cls) -> str:
        """The keys, one to a line."""
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())


def build_parser() -> Any:
    """The command line of ``oglc-forecourt``."""
    import argparse  # noqa: PLC0415 only the command parses arguments
    from OpenGLContext import apioption  # noqa: PLC0415 kept with the command line
    parser = argparse.ArgumentParser(
        prog='oglc-forecourt',
        description=(__doc__ or '').split('\n\n')[0],
        epilog='keys:\n' + Forecourt.help(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--taa', choices=MODES, default='taa', help='temporal anti-aliasing to start with')
    parser.add_argument('--no-emissive', action='store_true', help='start with emissive shapes giving no light')
    parser.add_argument('--no-rays', action='store_true', help='start with no traced shadows, reflections or occlusion')
    parser.add_argument('--render-scale', type=float, default=1.0, metavar='SCALE',
                        help='the fraction of the window a taau frame is drawn at, 0.5 to 1.0')
    apioption.add_api_argument(parser)
    return parser


def arguments(argv: Optional[list[str]] = None) -> Any:
    """The command line, parsed."""
    return build_parser().parse_args(argv)


def definition_fields(options: Any) -> dict[str, Any]:
    """The context definition fields the command line asks for; the ray options need ``api='vulkan'``."""
    from OpenGLContext import apioption  # noqa: PLC0415 kept with the command line
    api = options.api or 'vulkan'
    fields: dict[str, Any] = dict(
        temporalAA=options.taa, renderScale=options.render_scale, bloom=True, ibl='analytic',
        emissiveLights=not options.no_emissive, emissiveLightThreshold=LIGHT_THRESHOLD, shadowCascades=2)
    if not options.no_rays:
        fields.update(rayTracedShadows=True, rayTracedReflections=True, rayTracedOcclusion=True)
    fields.update(apioption.definition_fields(api))
    return fields


def main(argv: list[str] | None = None) -> int:
    """Open the forecourt in a window; ``--help`` prints the keys and exits."""
    options = arguments(argv)
    from OpenGLContext import apioption
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition

    class ForecourtContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.forecourt = Forecourt()
            self.sg = basenodes.sceneGraph(children=self.forecourt.children)
            for key in Forecourt.KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('oglc-forecourt\n' + Forecourt.help())

        def OnKey(self, event: Any) -> None:
            said = self.forecourt.press(event.name, self.contextDefinition)
            if said:
                print(said)
                self.triggerRedraw(True)

    logging.basicConfig(level=logging.INFO)
    apioption.apply_api(options.api or 'vulkan')
    ForecourtContext.ContextMainLoop(definition=ContextDefinition(
        title='OpenGLContext forecourt', size=(1280, 720), **definition_fields(options)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
