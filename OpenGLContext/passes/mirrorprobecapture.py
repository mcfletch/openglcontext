"""Capturing a mirror's probe: the scene drawn into a cube from a point and read back as six faces.

A probe is made once, by whatever bakes a world: :func:`bake_mirror_probes` stands the camera at each
point, lets the world stream in around it, and has the render pass draw the six faces
(:meth:`~OpenGLContext.passes.glzones.Zones.requestMirrorProbe`). What it returns is what
:mod:`~OpenGLContext.passes.mirrorprobe` writes to a file, for the caller to keep beside its document
and name in a water tag's ``reflectionProbe``. ::

    class Baker(Context):
        api = 'gl'
        windowSystemName = 'offscreen'
        renderer = 'pbr'
        def OnInit(self):
            self.sg = sceneGraph(children=[sky, sun, world])

    with Baker(size=(256, 256)) as context:
        faces, = bake_mirror_probes(context, [(120.0, 4.0, -35.0)], size=256)
    pathlib.Path('river.hdr').write_bytes(mirrorprobe.encode(faces))

The faces are scene-linear radiance, the camera's exposure divided out, so the probe is read the same
under any exposure a viewer uses. The capture is drawn the way the scene is drawn from the point, with the
background in each face and every mirror in it reflecting the environment: no mirror is drawn a view for a
capture.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
from OpenGLContext.strictfailures import reraise_if_strict

__all__ = ['FRAMES_BEFORE', 'FRAMES_PER_PROBE', 'SIZE', 'ProbeRequest', 'bake_mirror_probes', 'capture_exposure',
           'serve']

log = logging.getLogger(__name__)

#: Texels on a side of a captured face unless the caller says another.
SIZE = 256

#: The frames drawn at a point before its capture is asked for, for a world that streams its content in around the
#: camera.
FRAMES_BEFORE = 6

#: The frames a capture is given before it is given up.
FRAMES_PER_PROBE = 10

#: The brightest radiance kept; a half-float face holds nothing above it.
BRIGHTEST = 60000.0

Point = tuple[float, float, float]


@dataclass
class ProbeRequest:
    """One capture asked of the render pass: where from, how large, and what came of it"""

    centre: Point
    size: int = SIZE
    #: Whether the depth of each face is read back as well (:class:`~OpenGLContext.passes.zoneprobes.DepthCapture`).
    wants_depth: bool = False
    #: The ``(6, size, size, 3)`` faces once drawn, else None.
    faces: Optional[np.ndarray] = None
    #: The depth of the faces once drawn, where :attr:`wants_depth`.
    depth: Optional[Any] = None
    #: Whether drawing it raised, which :func:`serve` logged.
    failed: bool = False
    #: The faces drawn in one :func:`serve` of a request that wants depth; the faces of a request that wants none are
    #: drawn together. A capture of six is drawn over ``ceil(6 / faces_per_serve)`` frames, so a frame spends no more
    #: than its share.
    faces_per_serve: int = 6
    #: The seconds :func:`serve` has spent drawing the request, over all the frames it took.
    seconds: float = 0.0
    #: The faces of a request that is drawn over several frames: how many are done, their radiance, and their depth.
    drawn: int = field(default=0, repr=False)
    _radiance: list[np.ndarray] = field(default_factory=list, repr=False)
    _depth: Optional[Any] = field(default=None, repr=False)
    #: Where above 0, the emission at which a material is drawn without its glow
    #: (:meth:`~OpenGLContext.passes.pbrpass.PBRShaderProgram.set_glow_cutoff`).
    glow_cutoff: float = 0.0

    @property
    def settled(self) -> bool:
        """Whether the request has an answer: faces, or a failure"""
        return self.faces is not None or self.failed


def serve(flat: Any, requests: list[ProbeRequest], frames: Sequence[Any], lighting: Any,
          limit: int = 1) -> list[ProbeRequest]:
    """Capture the first ``limit`` requests of ``requests`` that have no answer, with ``flat``'s frame of ``frames`` as
    their template; the requests it drew.

    A request is settled either way: its faces, or ``failed`` where drawing raised. Each request is drawn
    ``faces_per_serve`` faces in a call. Requests of one size whose next faces are the same are drawn together
    (:meth:`~OpenGLContext.passes.glzones.Zones.drawCubeBatch`), their depth read from the same tiles,
    where the pass can, and the rest a cube at a time. A request alone is drawn the way it would be drawn with
    others, so a probe captured again compares with what it held. The time a call took is shared among the
    requests it drew, in their :attr:`~ProbeRequest.seconds`.
    """
    started = time.perf_counter()
    waiting = [request for request in requests if not request.settled][:max(1, int(limit))]
    drawn: list[ProbeRequest] = []
    for cutoff in sorted({request.glow_cutoff for request in waiting}):
        with _glow_cutoff(flat, cutoff):
            served, complete = _serve_some(flat, [request for request in waiting if request.glow_cutoff == cutoff],
                                           frames, lighting)
        drawn.extend(served)
        if not complete:
            break
    if drawn:
        share = (time.perf_counter() - started) / len(drawn)
        for request in drawn:
            request.seconds += share
    return drawn


@contextmanager
def _glow_cutoff(flat: Any, cutoff: float) -> Iterator[None]:
    """Have ``flat``'s captures drawn with the glow cut-off ``cutoff`` until the block ends"""
    held = getattr(flat, 'captureGlowCutoff', 0.0)
    flat.captureGlowCutoff = cutoff
    try:
        yield
    finally:
        flat.captureGlowCutoff = held


def _serve_some(flat: Any, waiting: list[ProbeRequest], frames: Sequence[Any],
                lighting: Any) -> tuple[list[ProbeRequest], bool]:
    """Capture the requests of ``waiting``, together where the pass can; the requests drawn, and False where the pass
    had nothing to draw from.
    """
    together = _serve_together(flat, waiting, frames, lighting) if waiting and hasattr(flat, 'zoneStage') else set()
    drawn = [request for place, request in enumerate(waiting) if place in together]
    rest = [request for place, request in enumerate(waiting) if place not in together]
    if rest:
        # The cubes share one fit of the directional shadows about all their centres, drawn once for the frame.
        with flat.zoneStage.shadowsAround([request.centre for request in rest], frames):
            for request in rest:
                if not _serve_one(flat, request, frames, lighting):
                    return drawn, False
                drawn.append(request)
    return drawn, True


def _serve_one(flat: Any, request: ProbeRequest, frames: Sequence[Any], lighting: Any) -> bool:
    """Draw the next ``faces_per_serve`` faces of ``request``'s cube under the shadows in force, and settle it with the
    last; False where the pass had nothing to draw from.
    """
    from OpenGLContext.passes.zoneprobes import CaptureTarget, DepthCapture
    target = flat.zoneStage.probeTarget
    if target is None or target.size != request.size:
        if target is not None:
            target.release()
        target = flat.zoneStage.probeTarget = CaptureTarget(request.size)
    if request.wants_depth and request._depth is None:
        request._depth = DepthCapture()
    faces = range(request.drawn, min(6, request.drawn + max(1, int(request.faces_per_serve))))
    try:
        if not flat.zoneStage.drawCubeFaces(target, request.centre, faces, frames, lighting, False,
                                            depth=request._depth, shadows=False):
            return False
        request._radiance.append(read_faces(target, faces) / capture_exposure(flat))
        request.drawn = faces.stop
        if request.drawn >= 6:
            request.faces = np.concatenate(request._radiance)
            request.depth = request._depth
            request._radiance = []
    except Exception:  # noqa: BLE001 one probe that cannot be captured is marked failed
        reraise_if_strict()
        log.exception('the mirror probe at %r was not captured', request.centre)
        request.failed = True
    return True


def _serve_together(flat: Any, waiting: list[ProbeRequest], frames: Sequence[Any], lighting: Any) -> set[int]:
    """Draw the next faces of the requests of ``waiting`` together, those of one size and one run of faces in a
    submission; the positions in ``waiting`` of those drawn.

    A request the pass could not draw is left as it was.
    """
    from OpenGLContext.passes.zoneprobes import DepthCapture
    runs: dict[tuple[int, int, int], list[int]] = {}
    for place, request in enumerate(waiting):
        first = request.drawn
        runs.setdefault((request.size, first, min(6, first + max(1, int(request.faces_per_serve)))), []).append(place)
    done: set[int] = set()
    for (size, first, stop), places in sorted(runs.items()):
        same = [waiting[place] for place in places]
        for request in same:
            if request.wants_depth and request._depth is None:
                request._depth = DepthCapture()
        try:
            faces = flat.zoneStage.drawCubeBatch([request.centre for request in same], size, frames, lighting,
                                       [request._depth for request in same], range(first, stop))
        except Exception:  # noqa: BLE001 each probe of the batch is then captured by itself
            reraise_if_strict()
            log.exception('%d mirror probes were not captured together', len(same))
            faces = None
        if faces is None:
            continue
        faces = np.clip(np.nan_to_num(faces, nan=0.0, posinf=BRIGHTEST, neginf=0.0), 0.0,
                        BRIGHTEST) / capture_exposure(flat)
        for request, cube in zip(same, faces):
            request._radiance.append(cube.astype(np.float32))
            request.drawn = stop
            if stop >= 6:
                request.faces = np.concatenate(request._radiance)
                request.depth = request._depth
                request._radiance = []
        done.update(places)
    return done


def capture_exposure(flat: Any) -> float:
    """The multiplier the pass's colour is written with, which a capture holds"""
    metered = float(getattr(getattr(flat, 'context', None), 'gltf_exposure', 1.0))
    return max(metered * float(flat.frameDisplay().exposure), 1e-6)


def read_faces(target: Any, faces: Sequence[int] = range(6)) -> np.ndarray:
    """The ``faces`` of ``target``'s cube as ``(len(faces), N, N, 3)`` float32 radiance, finite and no brighter than
    :data:`BRIGHTEST`
    """
    read = np.stack([np.asarray(target.cube.read(0, layer=face, floats=True), dtype=np.float32)[..., :3]
                     for face in faces])
    clean: np.ndarray = np.clip(np.nan_to_num(read, nan=0.0, posinf=BRIGHTEST, neginf=0.0), 0.0, BRIGHTEST)
    return clean


def bake_mirror_probes(context: Any, centres: Sequence[Point], size: int = SIZE,
                       frames_before: int = FRAMES_BEFORE, frames_per_probe: int = FRAMES_PER_PROBE,
                       before_frame: Optional[Callable[[Point], None]] = None,
                       progress: Optional[Callable[[int, int], None]] = None) -> list[np.ndarray]:
    """The probe of each of ``centres``, a ``(6, size, size, 3)`` array each, in the order given.

    ``context`` is an open context (an offscreen one, usually) whose scene holds the world.
    ``before_frame(point)`` is called before each frame with the camera's position, for a world
    that streams its content in around the camera; ``frames_before`` frames are drawn at a point
    before its capture is asked for, so that what streamed in has been drawn. ``progress(done, total)``
    is called after each probe. A probe whose capture is not drawn within ``frames_per_probe`` frames
    raises ``RuntimeError``, as does a context that drew no render pass.
    """
    from OpenGLContext.passes import renderpass
    renderpass.require_gl(context)
    context.OnDraw(force=1)
    flat = renderpass.current_pass()
    if flat is None or not hasattr(flat, 'zoneStage'):
        raise RuntimeError('the context drew no render pass that captures probes')
    baked: list[np.ndarray] = []
    for index, centre in enumerate(centres):
        point = (float(centre[0]), float(centre[1]), float(centre[2]))
        context.platform.setPosition(point)
        for _ in range(max(0, int(frames_before))):
            if before_frame is not None:
                before_frame(point)
            context.OnDraw(force=1)
        request = flat.zoneStage.requestMirrorProbe(point, size)
        for _ in range(max(1, int(frames_per_probe))):
            if before_frame is not None:
                before_frame(point)
            context.OnDraw(force=1)
            if request.settled:
                break
        if request.faces is None:
            raise RuntimeError('the mirror probe at %r was not captured' % (point,))
        baked.append(request.faces)
        if progress is not None:
            progress(index + 1, len(centres))
    return baked
