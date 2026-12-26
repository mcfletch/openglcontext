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
import time
from collections.abc import Callable, Iterator

from OpenGLContext import renderoptions

__all__ = ['BETWEEN_FRAMES', 'PACED', 'SWITCH_SECONDS', 'Pacing', 'Settling', 'collect_between_frames', 'freeze_loaded', 'frozen', 'pace', 'switch_often']

#: The collector's thresholds once paced: a young collection after 2000 objects more were made than freed, an older generation after
#: ten young ones, and a full collection after a thousand of those.
PACED = (2000, 10, 1000)


#: The thresholds of a program that collects between its frames: a young collection after fifty thousand more objects were made than freed in one
#: frame, which no frame does, so that the only collections are the ones :func:`collect_between_frames` makes; the older generations as in :data:`PACED`.
BETWEEN_FRAMES = (50000, 10, 1000)


def frozen() -> int:
    """How many objects the collector no longer scans"""
    return gc.get_freeze_count()


def freeze_loaded() -> int:
    """Collect, then keep what survives out of later collections; how many objects were frozen by this call"""
    gc.collect()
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


class Settling:
    """The collector across a world that streams in: paced from the first :meth:`update`, and the program's objects frozen once the source has stayed settled.

    A world that arrives over seconds grows the heap while it does, and a full collection with the default thresholds scans all of it each time
    the older objects have grown by a quarter: a quarter of a second at the end of a town's load, and thirteen of them in its first eleven seconds.
    The collections are paced from the start, so a full one is not made until :func:`freeze_loaded` makes it, which is after the source has been
    settled (:meth:`~OpenGLContext.viewer.adapters.SceneAdapter.settled`) for ``frames`` updates in a row.
    """

    def __init__(self, frames: int = 30) -> None:
        self.frames = frames
        self.settled = 0
        #: How many objects the freeze put out of the collector's reach; None before it.
        self.frozen: int | None = None
        self._paced = False

    def update(self, loaded: bool, settled: Callable[[], bool]) -> int | None:
        """Count a frame of the program's loop: ``loaded`` is whether the first source has arrived and ``settled()`` asks whether it has stopped streaming.

        Returns how many objects the call froze, None for a call that froze none.
        """
        if self.frozen is not None:
            return None
        if not self._paced:
            self._paced = True
            pace()
        if not loaded:
            return None
        self.settled = self.settled + 1 if settled() else 0
        if self.settled < self.frames:
            return None
        self.frozen = freeze_loaded()
        pace()
        switch_often()
        return self.frozen


class _FrameCollector:
    """Which collection a frame boundary makes: the young generation every ``young`` frames and the first generation after every ``older`` of those."""

    def __init__(self, young: int, older: int) -> None:
        self.young = max(1, int(young))
        self.older = max(1, int(older))
        self.frames = 0
        self.collections = 0

    def due(self) -> int | None:
        """The generation to collect at this frame boundary, None for none."""
        self.frames += 1
        if self.frames % self.young:
            return None
        self.collections += 1
        return 1 if self.collections % self.older == 0 else 0


_collector: _FrameCollector | None = None


def collect_between_frames() -> float:
    """Run the collection that is due at a frame boundary, where a program asked for them (:class:`Pacing` ``between_frames``); the seconds it took.

    The device pass calls it once a frame as the frame is submitted, while the GPU works, so that no collection starts inside the stages that
    plan and record the next frame.  It does nothing in a program that did not ask.
    """
    held = _collector
    if held is None:
        return 0.0
    generation = held.due()
    if generation is None:
        return 0.0
    began = time.perf_counter()
    gc.collect(generation)
    return time.perf_counter() - began


class Pacing:
    """A program's collector kept out of its frames: call :meth:`loaded` where its world is made and :meth:`frame` once a frame.

    :meth:`loaded` collects and freezes what the program holds when its world has just been made (:func:`freeze_loaded`), paces
    collections (:func:`pace`) and hands the interpreter between threads more often (:func:`switch_often`).  What the first frames
    make from that world (the device pass's statics, textures and pictures, which a frame builds a few at a time) is made after it,
    so :meth:`frame` freezes it as well on frame ``settle`` of frames the program says were ready, ``True`` by default.  A program
    that knows when its world is loaded and that its frames have converged does the two itself.
    """

    def __init__(self, settle: int = 120, between_frames: bool | None = None, young: int = 3, older: int = 10) -> None:
        self.settle = settle
        #: Whether collections are made at the frame boundary (:func:`collect_between_frames`) once the program's objects are frozen: every ``young`` frames
        #: the young generation, and the first generation after ``older`` of those.  None asks ``OPENGLCONTEXT_GC_BETWEEN_FRAMES``, which is off unless set.
        self.between_frames = renderoptions.env_flag_once('OPENGLCONTEXT_GC_BETWEEN_FRAMES', False) if between_frames is None else bool(between_frames)
        self.young = young
        self.older = older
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
        self._pace()
        switch_often()
        return self.loaded_objects

    def unloaded(self) -> None:
        """Give the collector back everything frozen, for a program that has put its world away to make another.

        Nothing is collected here: the next :meth:`loaded` collects what the old world left and freezes the new one, and
        :meth:`frame` counts from the start.
        """
        gc.unfreeze()
        self.frames = 0
        self.loaded_objects = self.frozen = None

    def _pace(self) -> None:
        """Pace the collector: rare full collections, and where the program collects between frames, none but those."""
        global _collector
        if self.between_frames:
            pace(BETWEEN_FRAMES)
            _collector = _FrameCollector(self.young, self.older)
        else:
            pace()
            _collector = None

    def frame(self, ready: bool = True) -> bool:
        """Count a frame; True on the one that froze the program's objects.

        A frame that is not ``ready`` (the program still has shapes to build, or a still camera's history has not converged) restarts the count.
        """
        if self.frozen is not None:
            return False
        self.frames = self.frames + 1 if ready else 0
        if self.frames < self.settle:
            return False
        self.frozen = freeze_loaded()
        self._pace()
        switch_often()
        return True
