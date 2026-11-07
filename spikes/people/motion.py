"""Quaternius' Universal Animation Library clips, retargeted onto the rig.

``grass-clumps/retarget.py`` carries a clip between two humanoid skeletons by
turning each bone to point where the source bone points. The library's clips
(``grass-clumps/ual/*_ual.glb``, on VRM bone names) are retargeted once onto
the rig of the default-shaped body. Every shape has the same bone rest
rotations (the identity), so those rotations play on any shape; only the hips
translation depends on the body, and it is scaled by the ratio of hip heights.
"""

from __future__ import annotations

import pickle
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from OpenGLContext import atomicfiles
from rigging import Rig

GRASS = Path(__file__).resolve().parents[3] / 'grass-clumps'
SOURCE = GRASS / 'ual' / 'male_character_ual.glb'


def _retarget() -> Any:
    """The grass-clumps retarget module, found beside this workspace's other asset tools."""
    if str(GRASS) not in sys.path:
        sys.path.insert(0, str(GRASS))
    import retarget  # noqa: PLC0415 the path is set on the line above
    return retarget


@dataclass
class Clip:
    """One retargeted clip: keyed local rotations per bone, and the hips' keyed translations."""

    name: str
    duration: float
    rotations: dict[int, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)
    translations: dict[int, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)

    def sample(self, when: float, bones: int, in_place: bool = True,
               rest: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        """Local rotations (bones, 4) and translations (bones, 3) at ``when`` seconds, looping."""
        when = when % self.duration if self.duration > 0 else 0.0
        rotation = np.zeros((bones, 4))
        rotation[:, 3] = 1.0
        for bone, (times, keys) in self.rotations.items():
            rotation[bone] = _slerp(times, keys, when)
        translation = np.zeros((bones, 3)) if rest is None else rest.copy()
        for bone, (times, keys) in self.translations.items():
            value = np.array([np.interp(when, times, keys[:, axis]) for axis in range(3)])
            if in_place and rest is not None:
                value[[0, 2]] = rest[bone, [0, 2]]
            translation[bone] = value
        return rotation, translation


def _slerp(times: np.ndarray, keys: np.ndarray, when: float) -> np.ndarray:
    after = int(np.searchsorted(times, when))
    if after <= 0:
        return keys[0]
    if after >= len(times):
        return keys[-1]
    before = after - 1
    span = max(times[after] - times[before], 1e-9)
    fraction = (when - times[before]) / span
    a, b = keys[before], keys[after]
    cosine = float(a @ b)
    if cosine < 0.0:
        b, cosine = -b, -cosine
    if cosine > 0.9995:
        out = a + fraction * (b - a)
    else:
        angle = np.arccos(cosine)
        out = (np.sin((1 - fraction) * angle) * a + np.sin(fraction * angle) * b) / np.sin(angle)
    return out / np.linalg.norm(out)


@dataclass
class Clips:
    """Every retargeted clip, with the rest translations and hip height they were made for."""

    clips: dict[str, Clip]
    rest: np.ndarray
    hips_height: float

    def names(self) -> list[str]:
        return list(self.clips)

    def translation_track(self, name: str, bone: int, rest: np.ndarray, hips: int,
                          in_place: bool = True) -> tuple[np.ndarray, np.ndarray]:
        """The keys of one bone's translation for a body whose rest translations are ``rest``.

        The body's own rest plus the clip's travel from the rest it was retargeted to, scaled by
        the ratio of hip heights; with ``in_place`` the horizontal travel is dropped.
        """
        times, keys = self.clips[name].translations[bone]
        scale = float(np.sum(rest[:hips + 1, 1])) / self.hips_height if self.hips_height else 1.0
        travel = keys - self.rest[bone]
        if in_place:
            travel[:, [0, 2]] = 0.0
        return times, rest[bone] + travel * scale

    def sample(self, name: str, when: float, rest: np.ndarray, hips: int, in_place: bool = True
               ) -> tuple[np.ndarray, np.ndarray]:
        """The pose of ``name`` for a body whose rest translations are ``rest``.

        The hips' translation is the body's own rest plus the clip's travel, scaled by the
        ratio of hip heights.
        """
        clip = self.clips[name]
        rotation, translation = clip.sample(when, len(rest), in_place, self.rest)
        height = float(np.sum(rest[:hips + 1, 1]))
        scale = height / self.hips_height if self.hips_height else 1.0
        moved = np.flatnonzero(np.any(translation != self.rest, axis=1))
        for bone in moved:
            translation[bone] = rest[bone] + (translation[bone] - self.rest[bone]) * scale
        keep = np.setdiff1d(np.arange(len(rest)), moved)
        translation[keep] = rest[keep]
        return rotation, translation


def retarget_clips(rig: Rig, rest: np.ndarray, source: Path = SOURCE) -> Clips:
    """Retarget every clip of the library onto the rig whose rest translations are ``rest``."""
    module = _retarget()
    nodes: list[dict] = [{'name': name, 'translation': [float(v) for v in rest[i]],
                          'rotation': [0.0, 0.0, 0.0, 1.0]} for i, name in enumerate(rig.names)]
    for bone, up in enumerate(rig.parent):
        if up >= 0:
            nodes[int(up)].setdefault('children', []).append(bone)
    document = module.Document({'asset': {'version': '2.0'}, 'nodes': nodes,
                                'scenes': [{'nodes': [0]}], 'scene': 0}, b'')
    target = module.Skeleton(document)
    library = module.Document.read(str(source))
    mapping = module.Retarget(module.Skeleton(library), target, align='directions')
    hips = rig.names.index('hips')
    clips: dict[str, Clip] = {}
    for animation in library.gltf['animations']:
        channels = mapping.clip(library, animation)
        clip = Clip(animation.get('name', 'clip'), 0.0)
        for channel in channels:
            keys = (np.asarray(channel.times, dtype=float), np.asarray(channel.values, dtype=float))
            target_dict = clip.rotations if channel.path == 'rotation' else clip.translations
            target_dict[int(channel.node)] = keys
            clip.duration = max(clip.duration, float(channel.times.max()))
        clips[clip.name] = clip
    return Clips(clips, rest.copy(), float(np.sum(rest[:hips + 1, 1])))


def load_or_retarget(rig: Rig, rest: np.ndarray, cache: Path) -> Clips:
    """The clips from a cache file, or retargeted and then cached."""
    stamp = (SOURCE.stat().st_mtime_ns, len(rig.names), tuple(rig.names))
    if cache.exists():
        with open(cache, 'rb') as handle:
            saved = pickle.load(handle)
        if saved['stamp'] == stamp:
            return saved['clips']
    clips = retarget_clips(rig, rest)
    cache.parent.mkdir(parents=True, exist_ok=True)
    atomicfiles.write_bytes(str(cache), pickle.dumps({'stamp': stamp, 'clips': clips}))
    return clips
