"""oglc-lighting-lab: the screen-space lighting options on a hall of polished marble, brick and metal.

The hall of :mod:`OpenGLContext.bin.mirrorhall` with its marble floor polished and a few metal spheres standing
on it. Walk with the arrow keys and switch the options (docs/lighting-pipeline.rst):

``t``
    Temporal anti-aliasing: off, ``taa``, ``taau`` (``temporalAA``).
``o``
    Ambient occlusion on and off (``ambientOcclusion``): the foot of the walls, the plinths and the spheres.
``r``
    Screen-space reflections on and off (``screenSpaceReflections``): the walls and columns in the floor.
``[`` and ``]``
    The occlusion radius halved and doubled, from 0.15 m to 2.4 m (``ambientOcclusionRadius``).
``m``
    The render scale a ``taau`` frame is drawn at: 1.0, 0.667, 0.5 (``renderScale``).

The command line sets the starting options.
"""
from __future__ import annotations

import sys
from typing import Any, ClassVar, Optional

from OpenGLContext.bin import demoshell
from OpenGLContext.bin.mirrorhall import Hall
from OpenGLContext.scenegraph import basenodes, surfaces
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

__all__ = ['LightingLab', 'MODES', 'SCALES', 'arguments', 'main']

#: The ``temporalAA`` the ``t`` key steps through.
MODES: tuple[str, ...] = ('off', 'taa', 'taau')

#: The ``renderScale`` the ``m`` key steps through.
SCALES: tuple[float, ...] = (1.0, 0.667, 0.5)

#: The occlusion radius the ``[`` and ``]`` keys move between, in metres.
RADII: tuple[float, float] = (0.15, 2.4)

#: Where the spheres stand: x, z and radius in metres, on the floor of the hall.
SPHERES: tuple[tuple[float, float, float], ...] = (
    (-2.5, 4.0, 0.45), (0.0, 2.0, 0.35), (2.5, 4.5, 0.55), (-1.0, -1.5, 0.4))


class LightingLab(demoshell.Demo):
    """The hall and what each key does to it; no GL.

    :attr:`children` is the scene. :meth:`press` applies a key to the context's definition and answers what
    it now is, as one line.
    """

    #: The keys :meth:`press` answers, and what each does.
    KEYS: ClassVar[dict[str, str]] = {
        't': 'temporal anti-aliasing: off, taa, taau',
        'o': 'ambient occlusion on and off',
        'r': 'screen-space reflections on and off',
        '[': 'a smaller occlusion radius',
        ']': 'a larger occlusion radius',
        'm': 'the render scale of taau: 1.0, 0.667, 0.5',
    }

    def __init__(self) -> None:
        self.children: list[Any] = self._build()

    def _build(self) -> list[Any]:
        hall = Hall()
        polished = surfaces.pbr_material(hall.finish.floor, roughness=0.12)
        border = surfaces.pbr_material(hall.finish.border, roughness=0.15)
        scene = hall.room() + hall.floor(polished, border)
        metals = hall.finish.columns
        for number, (x, z, radius) in enumerate(SPHERES):
            scene.append(basenodes.Transform(translation=(x, radius, z), children=[
                basenodes.Shape(geometry=basenodes.Sphere(radius=radius),
                                appearance=basenodes.Appearance(material=metals[number % len(metals)]))]))
        return scene

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to ``definition``; what it now is, or an empty answer for a key the lab does not use."""
        if key == 't':
            now = str(definition.temporalAA)
            definition.temporalAA = MODES[(MODES.index(now) + 1) % len(MODES)] if now in MODES else MODES[1]
            return 'temporal anti-aliasing: %s' % definition.temporalAA
        if key == 'o':
            definition.ambientOcclusion = 'off' if definition.ambientOcclusion != 'off' else 'gtao'
            return 'ambient occlusion: %s' % definition.ambientOcclusion
        if key == 'r':
            definition.screenSpaceReflections = not bool(definition.screenSpaceReflections)
            return 'screen-space reflections %s' % ('on' if definition.screenSpaceReflections else 'off')
        if key in '[]':
            radius = float(definition.ambientOcclusionRadius) * (0.5 if key == '[' else 2.0)
            definition.ambientOcclusionRadius = min(RADII[1], max(RADII[0], radius))
            return 'occlusion radius %.2f m' % definition.ambientOcclusionRadius
        if key == 'm':
            scale = float(definition.renderScale)
            nearest = min(range(len(SCALES)), key=lambda at: abs(SCALES[at] - scale))
            definition.renderScale = SCALES[(nearest + 1) % len(SCALES)]
            return 'render scale %.3f' % definition.renderScale
        return ''


def build_parser() -> Any:
    """The command line of ``oglc-lighting-lab``."""
    parser = demoshell.parser('oglc-lighting-lab', __doc__, LightingLab, api=None)
    parser.add_argument('--taa', choices=MODES, default='off', help='temporal anti-aliasing to start with')
    parser.add_argument('--ao', action='store_true', help='start with ambient occlusion on')
    parser.add_argument('--ssr', action='store_true', help='start with screen-space reflections on')
    parser.add_argument('--render-scale', type=float, default=1.0, metavar='SCALE',
                        help='the fraction of the window a taau frame is drawn at, 0.5 to 1.0')
    return parser


def arguments(argv: Optional[list[str]] = None) -> Any:
    """The command line, parsed."""
    return build_parser().parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Open the hall in a window; ``--help`` prints the keys and exits."""
    options = arguments(argv)
    return demoshell.main(options, LightingLab, prog='oglc-lighting-lab', title='OpenGLContext lighting lab', fields=dict(
        temporalAA=options.taa, ambientOcclusion='gtao' if options.ao else 'off',
        screenSpaceReflections=options.ssr, renderScale=options.render_scale))


if __name__ == '__main__':
    sys.exit(main())
