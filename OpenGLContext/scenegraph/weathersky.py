"""``WeatherSky``: an ``HDRBackground`` whose panorama follows the ``overcast`` of a :class:`~OpenGLContext.scenegraph.weather.Weather`.

A panorama is painted for a cover level and installed with ``setImage``, which also makes it the scene's environment light.  Painting
takes seconds, so the cover is quantised to ``levels`` steps from clear to overcast and each step is painted once, on first use.
The object holds no GL: :meth:`WeatherSky.sync` compares numbers and calls ``setImage`` when the level has moved, and an application
calls it where it changes the weather (or once a frame; an unchanged level costs one comparison).

Given ``workers`` (an executor, such as a ``concurrent.futures.ThreadPoolExecutor``) the object paints on them: the sky in force stays until
the one wanted has been painted, and a ``sync()`` called once a frame installs it on the frame after the painter finishes, so a change of
weather costs the frame that installs the panorama and not the seconds of painting.  The workers also have the background make ready what its
environment light reads of the panorama (``HDRBackground.prepare``), so that installing it costs no more than the draws that convolve it.  :meth:`WeatherSky.warm` has every level painted ahead of the change.
"""
from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Executor, Future
from typing import Any

import numpy as np

from OpenGLContext.scenegraph.weather import Weather

__all__ = ['WeatherSky']


class WeatherSky:
    """Keeps ``background``'s panorama in step with ``weather.overcast``.

    ``paint(overcast)`` returns the equirectangular panorama (``(H, W, 3)`` float radiance) of a sky with that cover, 0 to 1; for the
    generated sky it is ``lambda cover: dusksky.dusk_panorama(2048, overcast=cover)``.  ``levels`` is the number of steps between
    clear and overcast, so that there are ``levels + 1`` skies at most.  The sky of the weather's present cover is installed on construction.
    ``workers`` is where the painting of later skies is done; none paints each sky in the call that wants it.  ``paint`` runs on those
    threads, so it reads what it needs when it starts and holds no GL.
    """

    def __init__(self, background: Any, weather: Weather, paint: Callable[[float], np.ndarray], levels: int = 4,
                 workers: Executor | None = None) -> None:
        if levels < 1:
            raise ValueError('a sky has at least one step between clear and overcast, not %r' % (levels,))
        self.background = background
        self.weather = weather
        self.paint = paint
        self.levels = int(levels)
        self.workers = workers
        self._skies: dict[int, np.ndarray] = {}
        self._painting: dict[int, Future[np.ndarray]] = {}
        #: Whether the installed sky was painted before the last :meth:`repaint`.
        self._stale = False
        self.level = self.level_of(weather.cloud_cover)
        self._skies[self.level] = self.paint(self.cover_of(self.level))
        background.setImage(self._skies[self.level])

    def level_of(self, cover: float) -> int:
        """The step nearest ``cover``, 0 clear to ``levels`` overcast."""
        return int(round(min(max(float(cover), 0.0), 1.0) * self.levels))

    def cover_of(self, level: int) -> float:
        """The cover, 0 to 1, that ``level`` paints."""
        return level / self.levels

    def _painted(self, cover: float) -> np.ndarray:
        """The sky of ``cover``, made on a worker: painted, and prepared by the background where it can be, so that installing it is cheap."""
        sky = self.paint(cover)
        prepare = getattr(self.background, 'prepare', None)
        return sky if prepare is None else np.asarray(prepare(sky))

    def _sky(self, level: int) -> np.ndarray | None:
        """The sky of ``level``: painted here, or on the workers where there are some, in which case None until it is painted."""
        if level in self._skies:
            return self._skies[level]
        if self.workers is None:
            self._skies[level] = self.paint(self.cover_of(level))
            return self._skies[level]
        future = self._painting.get(level)
        if future is None:
            future = self._painting[level] = self.workers.submit(self._painted, self.cover_of(level))
        if not future.done():
            return None
        del self._painting[level]
        self._skies[level] = future.result()
        return self._skies[level]

    def warm(self) -> None:
        """Have every level that is not painted painted on the workers, so that a later change of cover installs at once; nothing without workers."""
        if self.workers is None:
            return
        for level in range(self.levels + 1):
            if level not in self._skies and level not in self._painting:
                self._painting[level] = self.workers.submit(self._painted, self.cover_of(level))

    def sync(self) -> bool:
        """Install the sky of the weather's present cover when it is not the installed one; whether it did.

        With workers, a sky still being painted is not waited for: the call answers False and the sky in force stays, until a later call finds it painted.
        A painter that raised raises here, and the next call has it painted again.
        """
        level = self.level_of(self.weather.cloud_cover)
        if level == self.level and not self._stale:
            return False
        sky = self._sky(level)
        if sky is None:
            return False
        self.level, self._stale = level, False
        self.background.setImage(sky)
        return True

    def repaint(self) -> None:
        """Forget the painted skies and install the present level's afresh, after what ``paint`` reads has changed (the time of day, say).

        With workers the sky in force stays until the new one is painted, and skies being painted for the old state are dropped when they arrive.
        """
        self._skies.clear()
        self._painting.clear()
        self._stale = True
        self.sync()
