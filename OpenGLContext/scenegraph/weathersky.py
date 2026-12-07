"""``WeatherSky``: an ``HDRBackground`` whose panorama follows the ``overcast`` of a :class:`~OpenGLContext.scenegraph.weather.Weather`.

A panorama is painted for a cover level and installed with ``setImage``, which also makes it the scene's environment light.  Painting
takes seconds, so the cover is quantised to ``levels`` steps from clear to overcast and each step is painted once, on first use.
The object holds no GL: :meth:`WeatherSky.sync` compares numbers and calls ``setImage`` when the level has moved, and an application
calls it where it changes the weather (or once a frame; an unchanged level costs one comparison).
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from OpenGLContext.scenegraph.weather import Weather

__all__ = ['WeatherSky']


class WeatherSky:
    """Keeps ``background``'s panorama in step with ``weather.overcast``.

    ``paint(overcast)`` returns the equirectangular panorama (``(H, W, 3)`` float radiance) of a sky with that cover, 0 to 1; for the
    generated sky it is ``lambda cover: dusksky.dusk_panorama(2048, overcast=cover)``.  ``levels`` is the number of steps between
    clear and overcast, so that there are ``levels + 1`` skies at most.  The sky of the weather's present cover is installed on construction.
    """

    def __init__(self, background: Any, weather: Weather, paint: Callable[[float], np.ndarray], levels: int = 4) -> None:
        if levels < 1:
            raise ValueError('a sky has at least one step between clear and overcast, not %r' % (levels,))
        self.background = background
        self.weather = weather
        self.paint = paint
        self.levels = int(levels)
        self._skies: dict[int, np.ndarray] = {}
        self.level = self.level_of(weather.cloud_cover)
        background.setImage(self._sky(self.level))

    def level_of(self, cover: float) -> int:
        """The step nearest ``cover``, 0 clear to ``levels`` overcast."""
        return int(round(min(max(float(cover), 0.0), 1.0) * self.levels))

    def cover_of(self, level: int) -> float:
        """The cover, 0 to 1, that ``level`` paints."""
        return level / self.levels

    def _sky(self, level: int) -> np.ndarray:
        if level not in self._skies:
            self._skies[level] = self.paint(self.cover_of(level))
        return self._skies[level]

    def sync(self) -> bool:
        """Install the sky of the weather's present cover when its level is not the installed one; whether it did."""
        level = self.level_of(self.weather.cloud_cover)
        if level == self.level:
            return False
        self.level = level
        self.background.setImage(self._sky(level))
        return True

    def repaint(self) -> None:
        """Forget the painted skies and install the present level's afresh, after what ``paint`` reads has changed (the time of day, say)."""
        self._skies.clear()
        self.background.setImage(self._sky(self.level))
