"""Environment probes captured inside zones.

A zone whose environment asks for a capture (``ZoneEnvironment.capture``) is
lit and reflected by what can be seen from inside it rather than by the
scene's sky: a room by its own walls and doorway, a tunnel by its bore and
lamps, a forest by its trees. The pass draws the scene into the six faces of a
cube from the zone's capture centre, and the probe convolves that cube into a
layer of its irradiance and prefiltered arrays
(:meth:`~OpenGLContext.passes.ibl.IBLProbe.convolve`), which ``pbr.frag``
reads for fragments inside the zone.

When a zone is captured, and how often, is :class:`CaptureSchedule`'s
business and has no GL in it:

* A zone is captured the first time something it lights is drawn, and then
  captured again, :data:`BOUNCES` times in all. The first capture draws the
  zone's own surfaces with no environment light, only the direct light
  reaching them and the sky seen through its openings; each later one draws
  them lit by the capture before, which adds the light bouncing once more
  off the walls.
* It is captured once more the first time the camera is inside it, since a
  world that streams its content in may not have loaded what surrounds a zone
  until the camera is near it, and the directional shadows are fitted to the
  camera's surroundings.
* At most one zone is captured in a frame, the nearest to the camera first,
  and :data:`FACES_PER_FRAME` limits how many of its faces are drawn in one
  frame, so a scene arriving with many zones spreads the work over frames.
* A zone whose capture fails to draw, or whose whole cube the probe refuses
  :data:`ATTEMPTS` times, is asked for no more captures until the probes are
  lost, and reads the scene's environment meanwhile.

:class:`CaptureTarget` is the GL side: the cube the faces are drawn into and
the depth buffer they share.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from collections.abc import Callable, Hashable, Iterable
from typing import Optional

import numpy as np

from OpenGLContext.render import resources, targets
from OpenGLContext.render.device import (
    ColorOps, DepthOps, FilterMode, MipmapMode, SamplerDescription, TextureDescription,
    TextureFormat, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.render.targets import RenderPass, RenderTarget

log = logging.getLogger(__name__)

__all__ = ['ATTEMPTS', 'BOUNCES', 'FACES_PER_FRAME', 'MAXIMUM_CAPTURE_SIZE', 'MINIMUM_CAPTURE_SIZE', 'CaptureSchedule',
           'CaptureTarget', 'DepthCapture', 'capture_size']

#: How many times a zone is captured when it is first needed. Each capture
#: after the first sees the zone lit by the one before, one bounce more.
BOUNCES = 2

#: How many cube faces are drawn in one frame, of the one zone being
#: captured. Six captures a zone in a frame; fewer spreads a capture over
#: frames. The context's ``zoneCaptureFaces`` or
#: ``OPENGLCONTEXT_ZONE_CAPTURE_FACES`` overrides it.
FACES_PER_FRAME = 6

#: The smallest and largest face of a zone's capture, in texels. A face of 64 takes a quarter of the memory of
#: one of 128, and 128 a quarter of 256; the screen-space reflections give the sharp part of a room's reflection.
MINIMUM_CAPTURE_SIZE = 32
MAXIMUM_CAPTURE_SIZE = 512

#: How many whole cubes of one zone the probe may refuse to take into its
#: layer before the zone is given up until the probes are lost.
ATTEMPTS = 3


def capture_size(requested: int, default: int) -> int:
    """The width of a capture's faces for a zone that asks for ``requested`` texels, or ``default`` where it asks for none.

    A request is rounded down to a power of two and held between :data:`MINIMUM_CAPTURE_SIZE` and
    :data:`MAXIMUM_CAPTURE_SIZE`.
    """
    asked = int(requested)
    if asked <= 0:
        return int(default)
    size = 1 << (asked.bit_length() - 1)
    return max(MINIMUM_CAPTURE_SIZE, min(MAXIMUM_CAPTURE_SIZE, size))


@dataclass
class _Capture:
    """What the schedule knows about one zone's probe."""

    layer: int
    done: int = 0
    wanted: int = 0
    inside: bool = False
    face: int = 0
    #: Whole cubes the probe would not take, and whether the zone was given up.
    refused: int = 0
    failed: bool = False


class CaptureSchedule:
    """Which zone's probe to capture next, and which layer each probe is in.

    Zones are identified by any hashable key the caller chooses. Layer 0 is
    the scene's own environment, so zones are given layers from 1.
    """

    def __init__(self, bounces: int = BOUNCES) -> None:
        self.bounces = max(1, int(bounces))
        self._captures: dict[Hashable, _Capture] = {}
        self._free: list[int] = []
        self._next_layer = 1

    def __len__(self) -> int:
        return len(self._captures)

    @property
    def layers(self) -> int:
        """How many array layers the probes need, the scene's included."""
        return self._next_layer

    def layer(self, key: Hashable) -> Optional[int]:
        """The layer ``key``'s probe is in, or None before its first capture."""
        capture = self._captures.get(key)
        if capture is None or not capture.done:
            return None
        return capture.layer

    def captured(self, key: Hashable) -> int:
        """How many captures of ``key`` have been finished."""
        capture = self._captures.get(key)
        return 0 if capture is None else capture.done

    def request(self, key: Hashable) -> bool:
        """Something lit by ``key``'s probe is about to be drawn.

        Returns whether this is the first request, so the caller knows a
        capture is now waiting.
        """
        if key in self._captures:
            return False
        layer = self._free.pop(0) if self._free else self._claim()
        self._captures[key] = _Capture(layer, wanted=self.bounces)
        return True

    def reserve(self, key: Hashable) -> bool:
        """Give ``key`` a layer that is filled some other way than a capture.

        An image-based light a document ships is uploaded rather than drawn,
        so it takes a layer with nothing to capture. Returns whether this is
        the first time, so the caller knows an upload is waiting.
        """
        if key in self._captures:
            return False
        layer = self._free.pop(0) if self._free else self._claim()
        self._captures[key] = _Capture(layer, wanted=0)
        return True

    def layer_of(self, key: Hashable) -> Optional[int]:
        """The layer ``key`` holds, filled or not, or None where it has none."""
        capture = self._captures.get(key)
        return None if capture is None else capture.layer

    def settled(self, key: Hashable) -> bool:
        """Whether ``key``'s probe has been captured and none of its captures
        is still to be drawn."""
        capture = self._captures.get(key)
        return capture is not None and capture.done > 0 and capture.wanted == 0

    @property
    def waiting(self) -> bool:
        """Whether any capture is still to be drawn."""
        return any(capture.wanted > 0 for capture in self._captures.values())

    def _claim(self) -> int:
        layer = self._next_layer
        self._next_layer += 1
        return layer

    def camera_inside(self, key: Hashable) -> None:
        """The camera is inside ``key``'s zone: capture it again, once."""
        capture = self._captures.get(key)
        if capture is None or capture.inside or capture.failed:
            return
        capture.inside = True
        capture.wanted = max(capture.wanted, 1)

    def keep(self, keys: Iterable[Hashable]) -> None:
        """Forget every zone but ``keys``, freeing their layers for reuse."""
        alive = set(keys)
        for key in [key for key in self._captures if key not in alive]:
            self._free.append(self._captures.pop(key).layer)
        self._free.sort()

    def lost(self) -> None:
        """Every probe past the scene's was lost: capture each again, those given up too."""
        for capture in self._captures.values():
            capture.done = 0
            capture.face = 0
            capture.wanted = self.bounces
            capture.refused = 0
            capture.failed = False

    def failed(self, key: Hashable) -> None:
        """Drawing ``key``'s capture failed: ask for none of it until :meth:`lost`."""
        capture = self._captures[key]
        capture.wanted = 0
        capture.face = 0
        capture.failed = True

    def refused(self, key: Hashable) -> bool:
        """The probe would not take ``key``'s whole cube into its layer.

        Returns whether the zone is given up, which it is once this has
        happened :data:`ATTEMPTS` times; until then the capture is drawn again.
        """
        capture = self._captures[key]
        capture.refused += 1
        if capture.refused < ATTEMPTS:
            return False
        self.failed(key)
        return True

    def given_up(self, key: Hashable) -> bool:
        """Whether ``key``'s captures were given up after a failure."""
        capture = self._captures.get(key)
        return capture is not None and capture.failed

    def next(self, nearness: Callable[[Hashable], float]) -> Optional[Hashable]:
        """The zone to capture now, the nearest by ``nearness`` first, or None.

        A zone part way through a capture is finished before another starts.
        """
        waiting = [key for key, capture in self._captures.items() if capture.wanted > 0]
        if not waiting:
            return None
        started = [key for key in waiting if self._captures[key].face > 0]
        if started:
            return started[0]
        return min(waiting, key=nearness)

    def faces(self, key: Hashable, budget: int) -> list[int]:
        """The faces of ``key``'s cube to draw now, at most ``budget`` of them."""
        capture = self._captures[key]
        return list(range(capture.face, min(6, capture.face + max(1, int(budget)))))

    def drawn(self, key: Hashable, faces: int) -> bool:
        """``faces`` more faces of ``key`` were drawn; return whether its cube is whole."""
        capture = self._captures[key]
        capture.face += int(faces)
        if capture.face < 6:
            return False
        capture.face = 0
        return True

    def finished(self, key: Hashable) -> None:
        """``key``'s cube has been convolved into its layer."""
        capture = self._captures[key]
        capture.done += 1
        capture.wanted = max(0, capture.wanted - 1)


@dataclass
class DepthCapture:
    """The depth of each face of a capture, for a caller that wants distances as well as colour.

    ``faces`` holds each face's ``(N, N)`` float32 depth in 0 to 1, in the order the cube's texels are stored;
    ``near`` and ``far`` are the planes of the projection they were drawn with.
    """

    near: float = 0.1
    far: float = 1000.0
    faces: list[np.ndarray] = field(default_factory=list)

    def stacked(self) -> np.ndarray:
        """The six faces as one ``(6, N, N)`` array."""
        return np.stack(self.faces)


class CaptureTarget:
    """The cube a zone's capture is drawn into, with the depth buffer it needs.

    ``size`` is the width of a face in pixels, which is the probe's
    environment size so the prefilter samples it as it samples the scene's.
    """

    def __init__(self, size: int) -> None:
        self.size = int(size)
        self.cube: Optional[TextureObject] = None
        self._target: Optional[RenderTarget] = None
        self._depth: Optional[TextureObject] = None
        self._pass: Optional[RenderPass] = None

    def _ensure(self) -> None:
        if self.cube is not None:
            return
        size = self.size
        levels = max(1, size.bit_length())
        cube = resources.create_texture(TextureDescription(
            size, size, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER,
            layers=6, cube=True, mip_levels=levels))
        cube.set_sampling(SamplerDescription(
            FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.LINEAR,
            WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
        cube.unbind()
        # A texture rather than a renderbuffer: OpenGL ES reads depth back only from a texture.
        self._depth = resources.create_texture(TextureDescription(size, size, TextureFormat.DEPTH24, TextureUsage.RENDER | TextureUsage.SAMPLED))
        self.cube = cube
        self._target = targets.create_target([TextureTarget(cube, 0, 0)], TextureTarget(self._depth), 'zone capture')

    def begin(self) -> None:
        """Make the capture's storage, ready for :meth:`face` to draw into; :meth:`end`
        puts the caller's target and viewport back."""
        self._ensure()

    def face(self, face: int) -> None:
        """Draw into ``face`` of the cube, cleared: the faces of a capture are one pass, which :meth:`end` ends."""
        assert self.cube is not None and self._target is not None, 'face() is called between begin() and end()'
        self._target.set_color(0, TextureTarget(self.cube, 0, face))
        ops = [ColorOps(clear=(0.0, 0.0, 0.0, 1.0))]
        viewport = (0, 0, self.size, self.size)
        if self._pass is None:
            self._pass = self._target.begin(ops, DepthOps(), viewport=viewport)
        else:
            self._pass.switch(self._target, ops, DepthOps(), viewport=viewport)

    def read_depth(self) -> np.ndarray:
        """The ``(size, size)`` float32 depth of the face last drawn, in 0 to 1; call before the next :meth:`face`."""
        assert self._target is not None, 'read_depth() is called between begin() and end()'
        return self._target.read_depth(0, 0, self.size, self.size)

    def _finish(self) -> None:
        ended, self._pass = self._pass, None
        if ended is not None:
            ended.end()

    def end(self, whole: bool) -> None:
        """Give the caller's target back; with ``whole``, build the cube's mips."""
        self._finish()
        if whole and self.cube is not None:
            self.cube.generate_mipmaps()
            self.cube.unbind()

    def release(self) -> None:
        """Let go of the GL objects; the next capture makes them again."""
        try:
            self._finish()
            if self._target is not None:
                self._target.delete()
            if self._depth is not None:
                self._depth.delete()
            if self.cube is not None:
                self.cube.delete()
        except Exception as err:     # pragma: no cover - teardown after the context
            log.debug('zone capture target teardown: %s', err)
        self.cube = self._target = self._depth = None
