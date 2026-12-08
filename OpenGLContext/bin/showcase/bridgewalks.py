"""Where people walk in the bridge scene: lines on the promenade and the quay that keep clear of the piers, benches, bins, lamps and palms.  No GL.

The highway's piers stand across both at x = -6.25 and 6.25, so each has a line west of them and one east.  A walker follows its line to the
end, waits, turns and walks back (:class:`~OpenGLContext.character.routes.Route`).
"""
from __future__ import annotations

__all__ = ['WALKS']

#: Each line as ``(x, z)`` points: the promenade west and east of the piers, and the quay.
WALKS = {
    'promenade west': ((-125.0, -10.5), (-12.0, -10.5)),
    'promenade east': ((12.0, -10.5), (44.0, -10.5)),
    'quay far west': ((-118.0, 19.8), (-102.0, 19.8)),
    'quay west': ((-31.0, 19.8), (-13.0, 19.8)),
    'quay east': ((13.0, 19.8), (31.0, 19.8)),
}
