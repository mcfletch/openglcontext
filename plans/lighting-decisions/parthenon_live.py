"""Walk the Parthenon's cella of ``parthenon_engine.py`` with each lighting option on a key.

Run from the repository root with the workspace virtualenv, on a display::

    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/parthenon_live.py [--view NAME] [--grid]

The cella is lit by the sun through the east doorway and the sky through both; the model's doorway lamps are not read. The
window opens with every pass the G-buffer feeds switched on: temporal anti-aliasing, ambient occlusion (1.5 m), screen-space
reflections and screen-space global illumination, over the engine's own environment light. The sun's shadows have four
cascades within 60 m of the camera (``shadowCascades``, ``shadowDistance``): the count the engine chooses by itself follows
the frame rate, and at the rate this scene draws at it is one cascade over the whole view. ``--view`` names a camera of
``parthenon_scene.VIEWS`` (``naos-floor`` by default); ``--grid`` bakes a light probe grid with probes 2.5 m apart before the
window opens (about 40 s) and puts it on the ``p`` key.

``o``
    Ambient occlusion on and off; ``[`` and ``]`` halve and double its radius, from 0.15 m to 12 m.
``g``
    Screen-space global illumination on and off.
``r``
    Screen-space reflections on and off.
``t``
    Temporal anti-aliasing: off, ``taa``, ``taau``.
``i``
    The environment (image-based light) on and off.
``z``
    A zone over the cella that captures its light from the middle, on and off.
``p``
    The baked probe grid on and off (with ``--grid``).
``l``
    The sun on and off.
``-`` and ``=``
    The exposure halved and doubled. The cella lit by the sun and sky alone holds a few per cent of the light of the day
    outside, as the path-traced reference does; the engine has no eye adaptation, so the exposure is set by hand.

The environment light is pinned to ``full``: in ``auto`` it steps down to ``analytic`` when the frame rate falls below 45, which
changes every surface at once and leaves a zone nothing to capture into.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import parthenon_engine as cella  # noqa: E402 beside this file
import parthenon_scene as scene  # noqa: E402 beside this file

from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above

KEYS = {
    'o': 'ambient occlusion on and off',
    '[': 'a smaller occlusion radius',
    ']': 'a larger occlusion radius',
    'g': 'screen-space global illumination on and off',
    'r': 'screen-space reflections on and off',
    't': 'temporal anti-aliasing: off, taa, taau',
    'i': 'the environment (image-based light) on and off',
    'z': 'a zone capturing the cella on and off',
    'p': 'the baked probe grid on and off (with --grid)',
    'l': 'the sun on and off',
    '-': 'half the exposure',
    '=': 'twice the exposure',
}
MODES = ('off', 'taa', 'taau')
#: The occlusion radius the ``[`` and ``]`` keys move between, in metres.
RADII = (0.15, 12.0)


class LiveCella:
    """The cella with its zone and probe grid behind switches, and what each key does to it; no GL."""

    def __init__(self, children: list[Any], sun: Any, grid: Optional[Any] = None) -> None:
        self.sun = sun
        self.zone = basenodes.Switch(choice=[cella.capturing_zone()], whichChoice=-1)
        self.grid = None if grid is None else basenodes.Switch(choice=[grid], whichChoice=-1)
        self.children = children + [self.zone] + ([] if self.grid is None else [self.grid])

    @staticmethod
    def _flip(switch: Any) -> bool:
        switch.whichChoice = 0 if int(switch.whichChoice) < 0 else -1
        return int(switch.whichChoice) == 0

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to ``definition``; what it now is, or an empty answer for a key the cella does not use."""
        if key == 'o':
            definition.ambientOcclusion = 'off' if definition.ambientOcclusion != 'off' else 'gtao'
            return 'ambient occlusion: %s (radius %.2f m)' % (definition.ambientOcclusion, float(definition.ambientOcclusionRadius))
        if key in '[]':
            radius = float(definition.ambientOcclusionRadius) * (0.5 if key == '[' else 2.0)
            definition.ambientOcclusionRadius = min(RADII[1], max(RADII[0], radius))
            return 'occlusion radius %.2f m' % definition.ambientOcclusionRadius
        if key == 'g':
            definition.screenSpaceGI = not bool(definition.screenSpaceGI)
            return 'screen-space global illumination %s' % ('on' if definition.screenSpaceGI else 'off')
        if key == 'r':
            definition.screenSpaceReflections = not bool(definition.screenSpaceReflections)
            return 'screen-space reflections %s' % ('on' if definition.screenSpaceReflections else 'off')
        if key == 't':
            now = str(definition.temporalAA)
            definition.temporalAA = MODES[(MODES.index(now) + 1) % len(MODES)] if now in MODES else MODES[1]
            return 'temporal anti-aliasing: %s' % definition.temporalAA
        if key == 'i':
            definition.ibl = 'full' if definition.ibl == 'off' else 'off'
            return 'environment %s' % definition.ibl
        if key in '-=':
            definition.exposure = float(definition.exposure) * (0.5 if key == '-' else 2.0)
            return 'exposure %g' % definition.exposure
        if key == 'z':
            return 'zone capture %s' % ('on' if self._flip(self.zone) else 'off')
        if key == 'p':
            if self.grid is None:
                return 'no probe grid: start with --grid to bake one'
            return 'probe grid %s' % ('on' if self._flip(self.grid) else 'off')
        if key == 'l':
            self.sun.on = not self.sun.on
            return 'sun %s' % ('on' if self.sun.on else 'off')
        return ''


def baked_grid(view: str) -> Any:
    """A probe grid over the cella's two rooms, 2.5 m apart and two bounces, baked in a context of its own."""
    import time
    from OpenGLContext.passes import probegridbake
    from OpenGLContext.testing.scenes import scene_context
    grid = cella.probe_grid(2.5)
    started = time.time()
    with scene_context(cella.room(view)[0] + [grid], size=(64, 64), environment=cella.NO_ENVIRONMENT) as baking:
        probegridbake.bake_probe_grid(baking, grid, size=24, bounces=2, frames_before=0)
    print('baked the probe grid in %.0f s' % (time.time() - started), flush=True)
    return grid


def main(argv: Optional[list[str]] = None) -> int:
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition
    parser = argparse.ArgumentParser(description=(__doc__ or '').split('\n\n')[0])
    parser.add_argument('--view', choices=sorted(scene.VIEWS), default='naos-floor', help='the camera to start at')
    parser.add_argument('--grid', action='store_true', help='bake a probe grid before the window opens and put it on the p key')
    options = parser.parse_args(argv)
    grid = baked_grid(options.view) if options.grid else None
    children, _receivers, sun = cella.room(options.view)
    live = LiveCella(children, sun, grid)

    class CellaContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.sg = basenodes.sceneGraph(children=live.children)
            for key in KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('the cella\n%s' % '\n'.join('  %s -- %s' % item for item in KEYS.items()), flush=True)

        def OnKey(self, event: Any) -> None:
            said = live.press(event.name, self.contextDefinition)
            if said:
                print(said, flush=True)
                self.triggerRedraw(True)

    CellaContext.ContextMainLoop(definition=ContextDefinition(
        title='the cella', size=(1280, 960), temporalAA='taa', ambientOcclusion='gtao', ambientOcclusionRadius=1.5,
        screenSpaceReflections=True, screenSpaceGI=True, probeGrid=True, shadowCascades=4, shadowDistance=60.0, ibl='full'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
