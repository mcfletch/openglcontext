"""Walk the sunroom of ``sunroom_engine.py`` with each lighting option on a key.

Run from the repository root with the workspace virtualenv, on a display::

    PYTHONPATH=openglcontext .venv/bin/python openglcontext/plans/lighting-decisions/sunroom_live.py

The room is baked into lightmaps before the window opens (about 75 s: three bounces, 32 texel cubes, rim texels moved inside their
faces). The window starts with what the engine draws without any of the options: the sun and the engine's own environment light.

``b``
    The room lit by its baked lightmaps, with the sun and the environment off, and back.
``i``
    The environment (image-based light) on and off.
``l``
    The sun on and off.
``o``
    Ambient occlusion. ``g`` screen-space global illumination.
``t``
    Temporal anti-aliasing: off, ``taa``, ``taau``.
"""
from __future__ import annotations

import os
import sys
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import sunroom_engine as sunroom  # noqa: E402 beside this file

from OpenGLContext.scenegraph import basenodes  # noqa: E402 the import path is set above

KEYS = {
    'b': 'the baked lightmaps (the sun and the environment go off) and back',
    'i': 'the environment (image-based light) on and off',
    'l': 'the sun on and off',
    'o': 'ambient occlusion on and off',
    'g': 'screen-space global illumination on and off',
    't': 'temporal anti-aliasing: off, taa, taau',
}
MODES = ('off', 'taa', 'taau')


class LiveRoom:
    """The room unbaked and baked behind a switch, and what each key does to it; no GL."""

    def __init__(self, plain: list[Any], baked: list[Any], sun: Any) -> None:
        keep = (basenodes.NavigationInfo, basenodes.Viewpoint, basenodes.Background, type(sun))
        head = [node for node in plain if isinstance(node, keep)]
        self.sun = sun
        self.switch = basenodes.Switch(choice=[basenodes.Group(children=[n for n in plain if n not in head]),
                                               basenodes.Group(children=[n for n in baked if not isinstance(n, keep)])], whichChoice=0)
        self.children = head + [self.switch]

    def press(self, key: str, definition: Any) -> str:
        """Apply ``key`` to ``definition``; what it now is, or an empty answer for a key the room does not use."""
        if key == 'b':
            self.switch.whichChoice = 1 - int(self.switch.whichChoice)
            baked = int(self.switch.whichChoice) == 1
            self.sun.on = not baked
            definition.ibl = 'off' if baked else 'auto'
            return 'lightmaps %s, sun %s, environment %s' % ('on' if baked else 'off', 'on' if self.sun.on else 'off', definition.ibl)
        if key == 'i':
            definition.ibl = 'auto' if definition.ibl == 'off' else 'off'
            return 'environment %s' % definition.ibl
        if key == 'l':
            self.sun.on = not self.sun.on
            return 'sun %s' % ('on' if self.sun.on else 'off')
        if key == 'o':
            definition.ambientOcclusion = 'off' if definition.ambientOcclusion != 'off' else 'gtao'
            return 'ambient occlusion: %s' % definition.ambientOcclusion
        if key == 'g':
            definition.screenSpaceGI = not bool(definition.screenSpaceGI)
            return 'screen-space global illumination %s' % ('on' if definition.screenSpaceGI else 'off')
        if key == 't':
            now = str(definition.temporalAA)
            definition.temporalAA = MODES[(MODES.index(now) + 1) % len(MODES)] if now in MODES else MODES[1]
            return 'temporal anti-aliasing: %s' % definition.temporalAA
        return ''


def main() -> int:
    from OpenGLContext.context import Context as BaseContext
    from OpenGLContext.contextdefinition import ContextDefinition
    plain, _receivers, sun = sunroom.room()
    print('baking the room ...', flush=True)
    baked, _baked_receivers, _baked_sun, seconds = sunroom.baked_room()
    print('baked in %.0f s' % seconds, flush=True)
    room = LiveRoom(plain, baked, sun)

    class RoomContext(BaseContext):
        renderer = 'pbr'

        def OnInit(self) -> None:
            self.sg = basenodes.sceneGraph(children=room.children)
            for key in KEYS:
                self.addEventHandler('keypress', name=key, function=self.OnKey)
            print('sunroom\n%s' % '\n'.join('  %s -- %s' % item for item in KEYS.items()))

        def OnKey(self, event: Any) -> None:
            said = room.press(event.name, self.contextDefinition)
            if said:
                print(said)
                self.triggerRedraw(True)

    RoomContext.ContextMainLoop(definition=ContextDefinition(
        title='sunroom', size=(1280, 960), temporalAA='off', ambientOcclusion='off', screenSpaceReflections=False, screenSpaceGI=False,
        probeGrid=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
