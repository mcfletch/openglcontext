"""The frames temporal visibility draws differently from the frame without it, over a walk and some turns.

Run in place of ``oglc-view``, with the arguments it takes and a ``--walk-route``, after setting ``POP_OUT`` to a
JSON path. The clock is a fixed step (``POP_FPS``, 60), so a tick is the same camera in every run. From the start
of the walk each tick is drawn with the option on, then twice with it off, and the first is compared pixel for pixel
with the second (``stable`` says the two with the option off were the same). The walk ends at ``POP_END`` metres along
the route; then the camera is put at ``POP_CORNER`` (the gallery's corner, 642,3,-2910, by default), looking along
the route at ``POP_CORNER_AT`` metres, and turned through 90 degrees at each of ``POP_RATES`` degrees a second.
``scripts/temporal_pop_summary.py`` reads the file.
"""
import json
import math
import os
import sys

import numpy as np

from OpenGLContext import atomicfiles
from OpenGLContext import context as ctxmod
from OpenGLContext import quaternion
from OpenGLContext.bin.view import main
from OpenGLContext.capture import read_back_buffer
from OpenGLContext.passes import renderpass, temporalpass
from OpenGLContext.ui import screen
from OpenGLContext.viewer import sceneviewer

DT = 1.0 / float(os.environ.get('POP_FPS', '60'))
END = float(os.environ.get('POP_END', '140'))
OUT = os.environ['POP_OUT']
CORNER = tuple(float(x) for x in os.environ.get('POP_CORNER', '642,3,-2910').split(','))
CORNER_AT = float(os.environ.get('POP_CORNER_AT', '77.07'))
RATES = [float(x) for x in os.environ.get('POP_RATES', '15,30,90,360').split(',')]
#: Frames the camera rests at the corner before a turn is recorded
SETTLE = 14
state = {'tick': 0, 'tv': True, 'phase': 'walk', 'recording': False, 'label': 'walk', 'results': [], 'sweep': None}

# The overlay's text changes between draws and would count as a difference.
for _name, _class in vars(screen).items():
    if isinstance(_class, type) and hasattr(_class, 'renderShaderOverlay'):
        _class.renderShaderOverlay = lambda self, _pass: None

sceneviewer.SceneViewerMixin._now = staticmethod(lambda: state['tick'] * DT)
temporalpass.TemporalVisibilityMixin.temporalVisibility = (
    lambda self: state['tv'] and not self._tv_unavailable and not self._tvGuard().failed)

advance_walk = sceneviewer.SceneViewerMixin.advanceWalkRoute


def advance(self):
    """The walk to ``END`` metres, then a scripted turn at the corner for each rate"""
    if state['phase'] == 'walk':
        result = advance_walk(self)
        if self._walkStart is not None:
            state['recording'] = True
            distance = (state['tick'] * DT - self._walkStart) * self._walk.speed
            state['distance'] = distance
            if distance >= END:
                state['phase'] = 'sweep'
                state['route'] = self._walk
        return result
    route = state['route']
    platform = self.getViewPlatform()
    if state['sweep'] is None:
        if not RATES:
            self.OnQuit()
            return True
        rate = RATES.pop(0)
        state['sweep'] = {'rate': rate, 'n': 0, 'heading': route.heading_at(CORNER_AT),
                          'total': int(math.ceil(math.radians(90) / (math.radians(rate) * DT)))}
        state['label'] = 'rest %g' % rate
        platform.setPosition(list(CORNER))
        platform.quaternion = quaternion.fromXYZR(0, 1, 0, -state['sweep']['heading'])
        state['recording'] = False
        state['settle'] = SETTLE
        return True
    sweep = state['sweep']
    if state.get('settle', 0) > 0:
        state['settle'] -= 1
        if state['settle'] == 0:
            state['recording'] = True
            state['label'] = 'sweep %g deg/s' % sweep['rate']
        return True
    if sweep['n'] >= sweep['total'] + 10:
        state['sweep'] = None
        return True
    heading = sweep['heading'] + math.radians(sweep['rate']) * DT * min(sweep['n'], sweep['total'])
    platform.quaternion = quaternion.fromXYZR(0, 1, 0, -heading)
    sweep['n'] += 1
    return True


sceneviewer.SceneViewerMixin.advanceWalkRoute = advance

real_draw = ctxmod.Context.OnDraw


def grab(self, temporal):
    """The frame drawn with the option on or off, read back at the swap"""
    state['tv'] = temporal
    frames = []
    presented = type(self).SwapBuffers

    def reading():
        frames.append(read_back_buffer()[0].copy())
        return presented(self)

    self.SwapBuffers = reading
    try:
        real_draw(self, force=1)
    finally:
        del self.SwapBuffers
    return frames[-1]


def draw(self, *_arguments, **_named):
    """One tick: drawn with the option on, then twice with it off, and the first compared with the second"""
    state['tick'] += 1
    if not state['recording']:
        state['tv'] = True
        return real_draw(self, *_arguments, **_named)
    on = grab(self, True)
    skipped = renderpass.FLAT.stats.skipped
    off = grab(self, False)
    off_again = grab(self, False)
    differing = np.any(on != off, axis=-1)
    box = None
    if differing.any():
        rows, columns = np.nonzero(differing)
        box = [int(columns.min()), int(columns.max()), int(rows.min()), int(rows.max())]
    state['results'].append({
        'tick': state['tick'], 'label': state['label'], 'distance': state.get('distance'),
        'stable': bool(np.array_equal(off, off_again)), 'differing': int(differing.sum()),
        'skipped': int(skipped), 'box': box})
    state['tv'] = True
    if len(state['results']) % 200 == 0:
        print('POP ticks', len(state['results']), state['label'], flush=True)
    return None


ctxmod.Context.OnDraw = draw


def quit_(_self, *_arguments, **_named):
    """Write the results; the process ends here, the viewer's own exit being a window's"""
    atomicfiles.write_text(OUT, json.dumps(state['results']))
    print('POP written', OUT, len(state['results']), flush=True)
    os._exit(0)


ctxmod.Context.OnQuit = quit_
sys.argv = ['oglc-view', *sys.argv[1:]]
main()
