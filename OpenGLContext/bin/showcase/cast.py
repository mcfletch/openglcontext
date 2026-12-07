"""The people of a showcase scene, animated: who stands, talks, sits and walks where, and how the engine's population carries them.

A scene places its people with :func:`~OpenGLContext.bin.showcase.assets.people.pedestrian`, which tags each asset with what it is
doing (``asset.activity``).  A :class:`Cast` takes the tagged assets of a scene and gives each its clips:

* ``stand`` plays ``Idle_Loop``, ``wait`` ``Idle_Talking_Loop``, ``sit`` ``Sitting_Idle_Loop`` (``Sitting_Talking_Loop`` for every third
  seat), and ``phone`` ``Idle_Talking_Loop`` with the right arm held to the ear by a clip of the cast's own (:data:`PHONE_ARM`);
* ``walk`` puts the figure on the nearest of the scene's routes, walking at a pace of its own with its feet matched to the ground
  (:class:`~OpenGLContext.character.routes.Walkers`), and a figure with no route within :data:`REACH` metres stands.

Each figure starts at a point of its clip of its own and plays it at a rate within 8 per cent of the clip's, so no two are in step.  The
animation is the engine's :class:`~OpenGLContext.character.population.Population`: figures near the camera are posed every frame,
farther ones at lower rates, and ones the camera does not see or that are beyond :data:`~OpenGLContext.character.animationlod.AnimationLOD.DEFAULT_BANDS`
keep their pose.

No GL: :meth:`Cast.update` takes the context only to read its camera and to hand to the crowds, which pose on its device.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from typing import Any, Optional

import numpy as np

from OpenGLContext import entropy
from OpenGLContext.character import gaitmeasure
from OpenGLContext.character.animationlod import AnimationLOD, PoseSchedule, ViewCone
from OpenGLContext.character.population import Population
from OpenGLContext.character.proclips import constant_pose
from OpenGLContext.character.routes import Route

log = logging.getLogger(__name__)

__all__ = ['Cast', 'PHONE_ARM', 'REACH']

#: How far from a route a walker may be placed and still walk it, in metres.
REACH = 4.0

#: The local rotations ``(x, y, z, w)`` of the right upper and lower arm that bring the hand to the side of the head, as the
#: roster's figures share one skeleton.
PHONE_ARM: Mapping[str, tuple[float, float, float, float]] = {
    'rightUpperArm': (0.1504, 0.0319, 0.9155, 0.3718),
    'rightLowerArm': (-0.0915, 0.7778, 0.1094, 0.6121),
}

#: What each activity plays and, for the ones that hold something over it, the overlay: ``(clip, overlay)``.
CLIPS: Mapping[str, tuple[str, Optional[tuple[str, tuple[str, ...]]]]] = {
    'stand': ('Idle_Loop', None),
    'wait': ('Idle_Talking_Loop', None),
    'phone': ('Idle_Talking_Loop', ('Phone_Ear', ('rightUpperArm',))),
    'sit': ('Sitting_Idle_Loop', None),
}

#: The metres a second each figure's walk is played to carry its feet at, and the metres to the right of its way it keeps.
PACE = (1.1, 1.45)
LANE = (0.35, 0.75)


class Cast:
    """The animated people of one scene.

    ``routes`` are the lines walkers walk, by name; ``ground`` is a function of two arrays ``(x, z)`` that answers the ground's height, for
    walkers on a slope; ``lod`` is the :class:`~OpenGLContext.character.animationlod.AnimationLOD` that decides how often each figure is
    posed (the engine's default bands where none is given) and ``budget`` the most poses a frame makes (no limit where none).
    """

    def __init__(self, routes: Optional[Mapping[str, Route]] = None, *, ground: Optional[Callable[[np.ndarray, np.ndarray], np.ndarray]] = None,
                 lod: Optional[AnimationLOD] = None, budget: Optional[int] = None) -> None:
        self.routes = dict(routes or {})
        self._numbers = {name: number for number, name in enumerate(self.routes)}
        self._rng = entropy.generator('showcase-cast')
        self.population = Population(routes=list(self.routes.values()), ground=ground, lod=lod if lod is not None else AnimationLOD(),
                                     schedule=PoseSchedule(budget=budget, stream='showcase-cast-schedule'))
        self.assets: list[Any] = []
        self._strides: dict[str, float] = {}
        self._seated = 0

    def __len__(self) -> int:
        return len(self.assets)

    # -- who is in it ------------------------------------------------------
    def adopt(self, children: Iterable[Any]) -> int:
        """Take the figures among ``children`` (assets tagged with an ``activity`` and carrying a model) into the cast; how many."""
        taken = 0
        for asset in children:
            if getattr(asset, 'model', None) is not None and (getattr(asset, 'activity', '') in CLIPS or getattr(asset, 'activity', '') == 'walk'):
                self.add(asset)
                taken += 1
        return taken

    def add(self, asset: Any) -> int:
        """Give ``asset``, a figure placed by the scene, its animation; its row in the population."""
        model, activity = asset.model, asset.activity
        constant_pose(model, 'Phone_Ear', PHONE_ARM)
        self.assets.append(asset)
        if activity == 'walk':
            row = self._walker(asset)
            if row is not None:
                return row
            activity = 'stand'
        clip, overlay = CLIPS[activity]
        if activity == 'sit':
            self._seated += 1
            if self._seated % 3 == 0:
                clip = 'Sitting_Talking_Loop'
        length = float(model.mixer.clips[clip].duration)
        return self.population.add_idle(model, asset, clip, offset=float(self._rng.uniform(0.0, length)), rate=float(self._rng.uniform(0.92, 1.08)),
                                        overlays=None if overlay is None else {'phone': overlay})

    def _walker(self, asset: Any) -> Optional[int]:
        """The row of ``asset`` walking the route nearest it, or None where no route is within :data:`REACH`."""
        spot = (float(asset.translation[0]), float(asset.translation[2]))
        best: Optional[tuple[float, str]] = None
        for name, route in self.routes.items():
            station, off = route.nearest(spot)
            if best is None or abs(off) < best[0]:
                best = (abs(off), name)
        if best is None or best[0] > REACH:
            log.info('a walker at %.1f, %.1f has no route within %g m; it stands', *spot, REACH)
            return None
        model = asset.model
        if asset.figure not in self._strides:
            self._strides[asset.figure] = gaitmeasure.measure_stride(model, 'Walk_Loop')
        heading = float(asset.rotation[1]) * float(asset.rotation[3]) - self.population.facing
        length = float(model.mixer.clips['Idle_Loop'].duration)
        return self.population.add_walker(
            model, asset, self._numbers[best[1]], walk='Walk_Loop', idle='Idle_Loop', stride=self._strides[asset.figure],
            pace=float(self._rng.uniform(*PACE)), offset=float(self._rng.uniform(0.0, length)), rate=float(self._rng.uniform(0.92, 1.08)),
            near=spot, heading=heading)

    # -- what is in the way ------------------------------------------------
    @staticmethod
    def obstacles(assets: Iterable[Any], tall: float = 3.0, pole: float = 0.4) -> list[tuple[float, float, float]]:
        """``(x, z, radius)`` discs for the assets that are not people: each one's footprint, or for an asset taller than ``tall`` metres (a lamp, a palm)
        a disc of ``pole`` metres at its origin, where its trunk is.

        Footprints are the discs round the asset's box, so a bench is wider to a route than it is.  A route's
        :meth:`~OpenGLContext.character.routes.Route.clearance` to these is what keeps walkers off the furniture.
        """
        found: list[tuple[float, float, float]] = []
        for asset in assets:
            if getattr(asset, 'model', None) is not None or not hasattr(asset, 'bounds'):
                continue
            low, high = asset.bounds
            x, _y, z = (float(v) for v in asset.translation)
            if float(high[1]) > tall:
                found.append((x, z, pole))
                continue
            yaw = float(asset.rotation[1]) * float(asset.rotation[3])
            middle = (np.asarray(low) + np.asarray(high)) / 2.0
            cos, sin = np.cos(yaw), np.sin(yaw)
            found.append((x + float(middle[0]) * cos + float(middle[2]) * sin, z - float(middle[0]) * sin + float(middle[2]) * cos,
                          0.5 * float(np.hypot(high[0] - low[0], high[2] - low[2]))))
        return found

    # -- the frame ---------------------------------------------------------
    def start(self, context: Any) -> None:
        """Step the cast each frame on ``context``'s clock."""
        self._context = context
        context.animate(lambda step: self.update(step, context))

    def update(self, dt: float, context: Any = None) -> int:
        """Advance the cast ``dt`` seconds, with the camera and the device of ``context``; how many figures were posed."""
        eye, view = None, None
        if context is not None:
            platform = context.getViewPlatform()
            eye = tuple(float(v) for v in platform.position[:3])
            view = ViewCone.from_platform(platform)
        return self.population.update(dt, eye, view, mode=context)

    def settle(self, seconds: float, eye: Any = None, context: Any = None) -> int:
        """Run the cast ``seconds`` forward and pose every figure where it has got to, for a still or a test; how many were posed."""
        return self.population.advance(seconds, eye=eye, mode=context)
