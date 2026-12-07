"""oglc-water-demo: a canal at dusk, with its water shaded by tracing (docs/water.rst#water-traced).

A stone-walled canal of :mod:`OpenGLContext.bin.harbour`: lamps and coloured lights on a bridge, lit windows in brick houses and a
moored boat, all reflected in a sheet of water that refracts the canal's bed and the boat's hull and breaks the reflections up with its
ripple.  Walk with the arrow keys and switch what draws the water and its surroundings:

``w``
    The water: shaded by ray query (``rayTracedWater``) or the blended planar-mirrored surface.
``r``
    Traced reflections on and off (``rayTracedReflections``), which the surfaces round the canal show each other with.
``s``
    Traced shadows on and off (``rayTracedShadows``).
``t``
    Temporal anti-aliasing: off, ``taa``, ``taau`` (``temporalAA``).
``c``
    A calm canal and a choppy one (the water's ``WaterStyle``).

The command line sets the starting options; the options need ``--api vulkan`` on a device with ray queries and fall back to the
raster passes elsewhere.
"""
from __future__ import annotations

import logging
import math
import sys
from typing import Any, ClassVar, Optional

from OpenGLContext.bin.harbour import BOAT_AT, HALF_WIDTH, LENGTH, Harbour
from OpenGLContext.events import systemtime
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.water import BREEZE, CHOPPY, wave_height, wave_normal, water_surface

log = logging.getLogger(__name__)

__all__ = ['STYLES', 'WaterDemo', 'arguments', 'main']

#: The ``temporalAA`` the ``t`` key steps through.
MODES: tuple[str, ...] = ('off', 'taa', 'taau')

#: The canal's water in a light breeze, and in wind.
STYLES = {
    'calm': BREEZE.varied(name='canal', amplitude=0.03, wavelength=4.5, steepness=0.05, ripple=0.55, speed=0.6),
    'choppy': CHOPPY.varied(name='canal-chop', amplitude=0.14, wavelength=5.0, steepness=0.07, ripple=0.7, speed=1.2),
}

#: Where the camera stands to start: on the near quay, looking along the canal toward the bridge, in metres.
EYE = (-24.0, 3.1, -8.3)
LOOK_AT = (0.0, 1.4, 1.0)


class WaterDemo:
    """The canal and what each key does to it; no GL.

    :attr:`children` is the scene. :meth:`step` moves the water and the boat to a time, :meth:`press` applies a key to the context's
    definition and answers what it now is, as one line.
    """

    #: The keys :meth:`press` answers, and what each does.
    KEYS: ClassVar[dict[str, str]] = {
        'w': 'the water: shaded by ray query, or blended and planar-mirrored',
        'r': 'traced reflections on and off',
        's': 'traced shadows on and off',
        't': 'temporal anti-aliasing: off, taa, taau',
        'c': 'a calm canal and a choppy one',
    }

    def __init__(self) -> None:
        self.harbour = Harbour()
        self.style = 'calm'
        self.sheet = water_surface(-LENGTH / 2, LENGTH / 2, -HALF_WIDTH, HALF_WIDTH, level=0.0, resolution=161, style=STYLES['calm'], on_gpu=True)
        water = basenodes.Shape(geometry=self.sheet, appearance=self.sheet.appearance)
        self.children: list[Any] = self._build(water)

    def _build(self, water: Any) -> list[Any]:
        eye = basenodes.Viewpoint(position=EYE, description='Quay')
        dx, dy, dz = (LOOK_AT[i] - EYE[i] for i in range(3))
        yaw, pitch = math.atan2(-dx, -dz), math.atan2(dy, math.hypot(dx, dz))
        eye.orientation = _orientation(yaw, pitch)
        sky = basenodes.Background(
            skyColor=[(0.015, 0.025, 0.07), (0.07, 0.07, 0.20), (0.45, 0.22, 0.32), (0.95, 0.52, 0.30)],
            skyAngle=[0.55, 1.1, 1.5708], groundColor=[(0.20, 0.13, 0.12)], groundAngle=[1.5708])
        haze = basenodes.Fog(color=(0.36, 0.20, 0.24), visibilityRange=180.0, fogType='EXPONENTIAL')
        return [eye, basenodes.NavigationInfo(headlight=False, type=['WALK'], speed=3.0), sky, haze,
                *self.harbour.lights(), *self.harbour.scenery(), water]

    def step(self, seconds: float) -> None:
        """Move the water to ``seconds`` and the boat with it: it floats on the surface under it, bobbing and rolling a little."""
        style = self.sheet.waveStyle
        self.sheet.wave_time = seconds
        x, z = BOAT_AT
        spacing = self.sheet.wave_spacing
        rise = float(wave_height(style, x, z, seconds, spacing))
        along = wave_normal(style, x + 2.0, z, seconds, spacing), wave_normal(style, x - 2.0, z, seconds, spacing)
        across = wave_normal(style, x, z + 1.0, seconds, spacing), wave_normal(style, x, z - 1.0, seconds, spacing)
        boat = self.harbour.boat
        boat.translation = (x, rise, z)
        pitch = 0.5 * (float(along[0][2]) - float(along[1][2]))
        roll = 0.5 * (float(across[0][0]) - float(across[1][0]))
        boat.rotation = _orientation(0.0, 0.0, roll, pitch)

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to ``definition``; what it now is, or an empty answer for a key the demo does not use."""
        if key == 'w':
            definition.rayTracedWater = not bool(definition.rayTracedWater)
            return 'water %s' % ('shaded by ray query' if definition.rayTracedWater else 'blended and planar-mirrored')
        if key == 'r':
            definition.rayTracedReflections = not bool(definition.rayTracedReflections)
            return 'traced reflections %s' % ('on' if definition.rayTracedReflections else 'off')
        if key == 's':
            definition.rayTracedShadows = not bool(definition.rayTracedShadows)
            return 'traced shadows %s' % ('on' if definition.rayTracedShadows else 'off')
        if key == 't':
            now = str(definition.temporalAA)
            definition.temporalAA = MODES[(MODES.index(now) + 1) % len(MODES)] if now in MODES else MODES[1]
            return 'temporal anti-aliasing: %s' % definition.temporalAA
        if key == 'c':
            self.style = 'choppy' if self.style == 'calm' else 'calm'
            self.sheet.waveStyle = STYLES[self.style]
            return 'the canal is %s' % self.style
        return ''

    @classmethod
    def help(cls) -> str:
        """The keys, one to a line."""
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())


def _orientation(yaw: float, pitch: float, roll: float = 0.0, tilt: float = 0.0) -> tuple[float, float, float, float]:
    """The axis and angle that turn by ``yaw`` about y, then ``pitch`` about x (and ``roll`` about z and ``tilt`` about x for a boat)."""
    import numpy as np  # noqa: PLC0415 kept with its use

    def turn(axis: int, angle: float) -> Any:
        c, s = math.cos(angle), math.sin(angle)
        matrix = np.identity(3)
        a, b = [(1, 2), (2, 0), (0, 1)][axis]
        matrix[a, a], matrix[a, b], matrix[b, a], matrix[b, b] = c, -s, s, c
        return matrix

    rotation = turn(1, yaw) @ turn(0, pitch + tilt) @ turn(2, roll)
    angle = math.acos(max(-1.0, min(1.0, 0.5 * (np.trace(rotation) - 1.0))))
    if angle < 1e-9:
        return (0.0, 1.0, 0.0, 0.0)
    axis = np.array([rotation[2, 1] - rotation[1, 2], rotation[0, 2] - rotation[2, 0], rotation[1, 0] - rotation[0, 1]])
    norm = float(np.linalg.norm(axis))
    if norm < 1e-9:
        return (0.0, 1.0, 0.0, angle)
    axis = axis / norm
    return (float(axis[0]), float(axis[1]), float(axis[2]), angle)


def build_parser() -> Any:
    """The command line of ``oglc-water-demo``."""
    import argparse  # noqa: PLC0415 only the command parses arguments
    from OpenGLContext import apioption  # noqa: PLC0415 kept with the command line
    parser = argparse.ArgumentParser(
        prog='oglc-water-demo',
        description=(__doc__ or '').split('\n\n')[0],
        epilog='keys:\n' + WaterDemo.help(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--taa', choices=MODES, default='taau', help='temporal anti-aliasing to start with')
    parser.add_argument('--no-ray-water', action='store_true', help='start with the blended, planar-mirrored water')
    parser.add_argument('--render-scale', type=float, default=0.5, metavar='SCALE',
                        help='the fraction of the window a taau frame is drawn at, 0.5 to 1.0')
    parser.add_argument('--size', default='1920x1080', metavar='WxH', help='the window size in pixels')
    apioption.add_api_argument(parser)
    return parser


def arguments(argv: Optional[list[str]] = None) -> Any:
    """The command line, parsed."""
    return build_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Open the canal in a window; ``--help`` prints the keys and exits."""
    options = arguments(argv)
    from OpenGLContext import apioption
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition

    class DemoContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.demo = WaterDemo()
            self.started = systemtime.systemTime()
            self.sg = basenodes.sceneGraph(children=self.demo.children)
            for key in WaterDemo.KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('oglc-water-demo\n' + WaterDemo.help())

        def OnIdle(self) -> Any:
            self.demo.step(systemtime.systemTime() - self.started)
            self.triggerRedraw(True)
            return True

        def OnKey(self, event: Any) -> None:
            said = self.demo.press(event.name, self.contextDefinition)
            if said:
                print(said)
                self.triggerRedraw(True)

    logging.basicConfig(level=logging.INFO)
    apioption.apply_api(options.api or 'vulkan')
    width, height = (int(part) for part in options.size.lower().split('x'))
    DemoContext.ContextMainLoop(definition=ContextDefinition(
        title='OpenGLContext water demo', size=(width, height), temporalAA=options.taa, renderScale=options.render_scale,
        rayTracedWater=not options.no_ray_water, rayTracedReflections=True, rayTracedShadows=True, rayTracedOcclusion=True,
        bloom=True, ibl='analytic', iblIntensity=0.35,
        **apioption.definition_fields(options.api or 'vulkan')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
