"""Walk the rooms of the decision document with each lighting option on a key.

Run from the repository root with the workspace virtualenv, on a display::

    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/compare_live.py cornell
    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/compare_live.py glow
    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/compare_live.py probes

``cornell`` is a room with a red and a green wall, a cube and one lamp; ``glow`` is the same room with no lamp and a
glowing red wall; ``probes`` is the room with three white balls standing in it. The room is baked into lightmaps at
start (about 20 s) the first time. The window starts with what the engine draws without any of the options.

``b``
    The room lit by its baked lightmaps, with the lamp off, and back.
``l``
    The lamp on and off (on a baked room the lamp then lights it again, as a moving light would).
``o``
    Ambient occlusion. ``g`` screen-space global illumination. ``r`` screen-space reflections.
``t``
    Temporal anti-aliasing: off, ``taa``, ``taau``. ``m`` steps the render scale of ``taau``.
``p``
    The light probe grid (``probes`` only; the first press bakes it, about 10 s).
``j`` and ``k``
    Move the middle ball left and right.
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Any, ClassVar

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cornell_engine  # noqa: E402 the import path is set above

MODES = ('off', 'taa', 'taau')
SCALES = (1.0, 0.667, 0.5)
CACHE = os.path.join(os.path.expanduser('~'), '.cache', 'oglc-lighting-decisions')


def baked_room(scene):
    """The path of the room as a glb with its baked lightmaps, made in a process of its own if it is not there."""
    path = os.path.join(CACHE, '%s.glb' % scene)
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        subprocess.run([sys.executable, os.path.abspath(__file__), '--bake', path, scene], check=True)
    return path


def bake(path, scene):
    """Bake the room offscreen and write it as a glb (the tile format of ``oglc-bake-lightmaps``)."""
    import numpy as np
    from OpenGLContext_editor.bake import lightmaps as tiles
    from OpenGLContext.passes import lightmapcapture
    from OpenGLContext.testing.scenes import scene_context
    children, receivers, lamp = cornell_engine.room(scene)
    with scene_context(children, size=(64, 64), environment=cornell_engine.NO_ENVIRONMENT) as context:
        baked = lightmapcapture.bake_lightmaps(context, receivers, bounces=3, texels_per_unit=24, sample_step=2)
        for item in baked:
            item.install()
        exposure = lightmapcapture.metered_exposure(baked)
        shapes = [tiles.TileShape('room-%d' % number, item.shape.geometry, item.shape.appearance, np.identity(4))
                  for number, item in enumerate(baked)]
    tiles.write_tile(path, shapes, exposure)


class LiveCompare:
    """The room and what each key does to it; no GL."""

    KEYS: ClassVar[dict[str, str]] = {
        'b': 'the baked lightmaps (the lamp goes off) and back',
        'l': 'the lamp on and off',
        'o': 'ambient occlusion on and off',
        'g': 'screen-space global illumination on and off',
        'r': 'screen-space reflections on and off',
        't': 'temporal anti-aliasing: off, taa, taau',
        'm': 'the render scale of taau: 1.0, 0.667, 0.5',
        'p': 'the light probe grid on and off (probes)',
        'j': 'move the middle ball left (probes)',
        'k': 'move the middle ball right (probes)',
    }

    def __init__(self, scene: str = 'cornell', baked: Any = None) -> None:
        self.scene = scene
        children, _receivers, self.lamp = cornell_engine.room(scene)
        self.balls = [node for node in children if isinstance(node, basenodes.Transform)]
        self.grid: Any = None
        head = [node for node in children if isinstance(node, (basenodes.NavigationInfo, basenodes.Viewpoint, basenodes.PointLight))]
        body = [node for node in children if node not in head]
        self.choices: list[Any] = [basenodes.Group(children=body)]
        if baked is not None:
            self.choices.append(baked)
        self.switch = basenodes.Switch(choice=self.choices, whichChoice=0)
        self.children = head + [self.switch]
        if scene == 'probes':
            from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
            self.grid = LightProbeGrid(center=(0.0, 2.0, 0.0), size=(3.2, 3.2, 3.2), resolution=(5, 5, 5))
            self.children.append(self.grid)
        self.grid_baked = False
        self.pending: Any = None

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to ``definition``; what it now is, or an empty answer for a key the room does not use."""
        if key == 'b' and len(self.choices) > 1:
            self.switch.whichChoice = 1 - int(self.switch.whichChoice)
            self.lamp.on = int(self.switch.whichChoice) == 0
            return 'lightmaps %s, lamp %s' % ('on' if self.switch.whichChoice else 'off', 'on' if self.lamp.on else 'off')
        if key == 'l':
            self.lamp.on = not self.lamp.on
            return 'lamp %s' % ('on' if self.lamp.on else 'off')
        if key == 'o':
            definition.ambientOcclusion = 'off' if definition.ambientOcclusion != 'off' else 'gtao'
            return 'ambient occlusion: %s' % definition.ambientOcclusion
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
        if key == 'm':
            nearest = min(range(len(SCALES)), key=lambda at: abs(SCALES[at] - float(definition.renderScale)))
            definition.renderScale = SCALES[(nearest + 1) % len(SCALES)]
            return 'render scale %.3f' % definition.renderScale
        if key == 'p' and self.grid is not None:
            definition.probeGrid = not bool(definition.probeGrid)
            return 'light probe grid %s' % ('on' if definition.probeGrid else 'off')
        if key in 'jk' and len(self.balls) == 3:
            x, y, z = (float(v) for v in self.balls[1].translation)
            self.balls[1].translation = (x + (-0.15 if key == 'j' else 0.15), y, z)
            return 'middle ball at x = %.2f' % self.balls[1].translation[0]
        return ''

    @classmethod
    def help(cls) -> str:
        return '\n'.join('  %s -- %s' % item for item in cls.KEYS.items())


def main(argv: list[str]) -> int:
    if len(argv) > 3 and argv[1] == '--bake':
        bake(argv[2], argv[3])
        return 0
    scene = argv[1] if len(argv) > 1 else 'cornell'
    if scene not in cornell_engine.SCENE_MODES:
        raise SystemExit('the scenes are %s' % ', '.join(cornell_engine.SCENE_MODES))
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition
    from OpenGLContext.loaders import gltf  # noqa: PLC0415 only the command needs it
    baked = gltf.load_gltf(baked_room(scene)).group if scene != 'probes' else None
    room = LiveCompare(scene, baked)

    class RoomContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.sg = basenodes.sceneGraph(children=room.children)
            for key in LiveCompare.KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('compare_live %s\n%s' % (scene, LiveCompare.help()))

        def OnKey(self, event: Any) -> None:
            if event.name == 'p' and room.grid is not None and not room.grid_baked:
                from OpenGLContext.passes import probegridbake  # noqa: PLC0415 only the first press needs it
                print('baking the probe grid ...')
                probegridbake.bake_probe_grid(self, room.grid, size=24, bounces=2, frames_before=0)
                room.grid_baked = True
            said = room.press(event.name, self.contextDefinition)
            if said:
                print(said)
                self.triggerRedraw(True)

    RoomContext.ContextMainLoop(definition=ContextDefinition(
        title='lighting decisions: %s' % scene, size=(1280, 960), temporalAA='off', ambientOcclusion='off',
        screenSpaceReflections=False, screenSpaceGI=False, probeGrid=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
