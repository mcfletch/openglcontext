"""Keeping Python's garbage collector out of a frame.

A full collection scans every object the program holds that can reach another, which in an engine with a world loaded
is every module, shader, scenegraph node and cached image description: a quarter of a second in a frame, every few
seconds while tiles stream. Most of those objects live as long as the program does. :func:`freeze_loaded` collects once,
at a time the program chooses (a world has just finished loading), and puts what survives out of the collector's reach,
so a later collection scans only what was made since.

Objects frozen are never collected, cycles included: freeze once the program's long-lived state is made, not after each
thing that is later let go.
"""
from __future__ import annotations

import gc

__all__ = ['freeze_loaded', 'frozen']


def frozen() -> int:
    """How many objects the collector no longer scans"""
    return gc.get_freeze_count()


def freeze_loaded() -> int:
    """Collect, then keep what survives out of later collections; how many objects were frozen by this call"""
    gc.collect()
    before = gc.get_freeze_count()
    gc.freeze()
    return gc.get_freeze_count() - before
