"""Keeping Python's garbage collector out of a frame.

A full collection scans every object the program holds that can reach another, which in an engine with a world loaded
is every module, shader, scenegraph node and cached image description: a quarter of a second in a frame, every few
seconds while tiles stream. Most of those objects live as long as the program does. :func:`freeze_loaded` collects once,
at a time the program chooses (a world has just finished loading), and puts what survives out of the collector's reach,
so a later collection scans only what was made since.

Objects frozen are never collected, cycles included: freeze once the program's long-lived state is made, not after each
thing that is later let go.

What is made afterwards, the tiles and tree fields that stream in and out, is still scanned.  Python starts a young
collection after 700 more objects were made than freed, and a full one after ten of those and a quarter growth of the
older objects, which with a world streaming is a full collection every few seconds of up to a third of a second.
:func:`pace` raises those counts so a full collection is a rare event; the young ones stay cheap.
"""
from __future__ import annotations

import contextlib
import gc
from collections.abc import Iterator

__all__ = ['PACED', 'SWITCH_SECONDS', 'Pacing', 'freeze_loaded', 'freeze_settled', 'frozen', 'pace', 'switch_often']

#: The collector's thresholds once paced: a young collection after 2000 objects more were made than freed, an older generation after
#: ten young ones, and a full collection after a thousand of those.
PACED = (2000, 10, 1000)


def frozen() -> int:
    """How many objects the collector no longer scans"""
    return gc.get_freeze_count()


def freeze_loaded() -> int:
    """Collect, then keep what survives out of later collections; how many objects were frozen by this call"""
    gc.collect()
    before = gc.get_freeze_count()
    gc.freeze()
    return gc.get_freeze_count() - before


def freeze_settled() -> int:
    """Collect the young generations, then keep what survives out of later collections; how many objects were frozen by this call.

    A program in its frames freezes what its first frames made this way.  :func:`freeze_loaded` scans every object made since the last freeze, and
    for a scene of some thousand shapes with their statics and pictures that is a second in one frame; the younger generations are a few
    thousand objects.  The garbage cycles that are older than they are stay in what is frozen.
    """
    gc.collect(1)
    before = gc.get_freeze_count()
    gc.freeze()
    return gc.get_freeze_count() - before


#: How long a thread holds the interpreter before another that is waiting for it is given it: the 5 ms Python starts with, a tenth of that.
SWITCH_SECONDS = 0.0005


def switch_often(seconds: float = SWITCH_SECONDS) -> float:
    """Have the interpreter handed between threads every ``seconds``; the interval it had.

    A frame loop waiting for the interpreter while a worker thread (a scatter, a tile's parse) computes waits up to the interval
    each time it asks, and asks after every call into the driver.
    """
    import sys  # noqa: PLC0415 kept with its use

    before = sys.getswitchinterval()
    sys.setswitchinterval(seconds)
    return before


def pace(thresholds: tuple[int, int, int] = PACED) -> tuple[int, int, int]:
    """Make full collections rare by setting the collector's ``thresholds``; the thresholds it had."""
    before = gc.get_threshold()
    gc.set_threshold(*thresholds)
    return before


class Pacing:
    """A program's collector kept out of its frames: call :meth:`loaded` where its world is made and :meth:`frame` once a frame.

    :meth:`loaded` collects and freezes what the program holds when its world has just been made (:func:`freeze_loaded`), paces
    collections (:func:`pace`) and hands the interpreter between threads more often (:func:`switch_often`).  What the first frames
    make from that world (the device pass's statics, textures and pictures, which a frame builds a few at a time) is made after it,
    so :meth:`frame` freezes it as well on frame ``settle`` of frames the program says were ready, ``True`` by default, which is a frame
    that has no time for a full collection (:func:`freeze_settled`).  A program that knows when its world is loaded and that its frames have
    converged does the two itself.
    """

    def __init__(self, settle: int = 120) -> None:
        self.settle = settle
        self.frames = 0
        #: How many objects the freeze of :meth:`loaded` and of the settled frame put out of the collector's reach; None before each.
        self.loaded_objects: int | None = None
        self.frozen: int | None = None

    @contextlib.contextmanager
    def loading(self) -> Iterator[None]:
        """A block that makes the program's world: no collection runs in it, and :meth:`loaded` follows it where it ends without an error."""
        was = gc.isenabled()
        gc.disable()
        try:
            yield
        except BaseException:
            if was:
                gc.enable()
            raise
        if was:
            gc.enable()
        self.loaded()

    def loaded(self) -> int:
        """Freeze what the program holds now, pace collections and the interpreter's thread switches; how many objects were frozen."""
        self.loaded_objects = freeze_loaded()
        pace()
        switch_often()
        return self.loaded_objects

    def frame(self, ready: bool = True) -> bool:
        """Count a frame; True on the one that froze the program's objects.

        A frame that is not ``ready`` (the program still has shapes to build, or a still camera's history has not converged) restarts the count.
        """
        if self.frozen is not None:
            return False
        self.frames = self.frames + 1 if ready else 0
        if self.frames < self.settle:
            return False
        self.frozen = freeze_settled()
        pace()
        switch_often()
        return True
