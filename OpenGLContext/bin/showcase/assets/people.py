"""People and animals: pedestrians in five poses, a dog, a cyclist and a rider."""
from __future__ import annotations

from typing import Optional

from OpenGLContext.bin.showcase.assets._blocky import blocky
from OpenGLContext.bin.showcase.assets import kit

__all__ = ['POSES', 'cyclist', 'dog', 'pedestrian', 'rider']

POSES = ('stand', 'walk', 'sit', 'wait', 'phone')


def pedestrian(seed: int, pose: str = 'stand', *, clothing: Optional[str] = None) -> kit.Asset:
    """A person in ``pose``, one of :data:`POSES`."""
    if pose not in POSES:
        raise ValueError('no pose %r; the poses are %s' % (pose, ', '.join(POSES)))
    height = 1.05 if pose == 'sit' else 1.75
    return blocky(('pedestrian', seed, pose), (0.5, height, 0.3), 'plastic:#4a5a80')


def dog(seed: int) -> kit.Asset:
    """A dog standing, nose toward -Z."""
    return blocky(('dog', seed), (0.3, 0.55, 0.9), 'plastic:#8a6a3a')


def cyclist() -> kit.Asset:
    """A person on a bicycle."""
    return blocky('cyclist', (0.6, 1.8, 1.8), 'plastic:#3a6a4a')


def rider() -> kit.Asset:
    """A person on a small motorbike."""
    return blocky('rider', (0.7, 1.5, 2.0), 'plastic:#7a3a3a')
