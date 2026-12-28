"""``Weather``: wet surfaces, puddles and falling rain for a scene.

A scene holds at most one ``Weather`` that applies; the first enabled one found is the weather.  On a
context with the ``weather`` option on (``api='vulkan'`` and ``api='webgpu'``) it does two things:

* Surfaces are wet.  ``wetness`` darkens and saturates the base colour, lowers the roughness toward a wet
  value and puts a thin water film over the surface that reflects as a smooth dielectric does.  ``puddles``
  is how much of the surface that faces up is standing water: a mask made from the surface's own normal and
  a noise over the world's ground plane, in which the surface is a flat, near-perfect mirror.  While it
  rains, rings spread over the puddles.  Outside the puddles the film takes the surface's own roughness and normal, so a damp rough
  surface reflects in broken, blurred glints and only the hollows of its grain and the puddles reflect sharply.
  A material opts out with ``PhysicalMaterial.wettable``.  The
  traced reflections shade what they hit with the same rules, so a wet wall shows wet in a wet floor.
* Rain falls.  ``rainIntensity`` is the share of ``RAIN_STREAKS`` streaks drawn in a box that follows the
  camera.  Each streak is lit by the frame's lights, so it shows where a lamp shines and not against an
  unlit sky.  ``windDirection`` and ``windSpeed`` slant the streaks and carry the rings' ripple.
* The sky clouds over.  ``overcast`` is how much of the sky a low cloud deck covers, 0 clear to 1 overcast; the node only says it, and
  :class:`~OpenGLContext.scenegraph.weathersky.WeatherSky` repaints an ``HDRBackground``'s panorama to match.

The node is in the engine's ``OpenGLContext`` component, so X3D documents of every encoding name it.
The renderer's half is :mod:`OpenGLContext.passes.device.weatherblock` and
:mod:`OpenGLContext.passes.device.raindrawer`; ``docs/weather.rst`` is the guide.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any, Optional

import numpy as np
from vrml import field, node
from vrml.vrml97 import nodetypes
from vrml.x3d import components

__all__ = ['Weather', 'RAIN_STREAKS', 'bound_weather']

#: The streaks drawn at a ``rainIntensity`` of 1.
RAIN_STREAKS = 16384


def _unit(value: float) -> float:
    """``value`` from 0 to 1; 0 where it is not a finite number."""
    number = float(value)
    return min(max(number, 0.0), 1.0) if math.isfinite(number) else 0.0


def _positive(value: float, fallback: float) -> float:
    """``value`` where it is a finite number above 0, else ``fallback``."""
    number = float(value)
    return number if math.isfinite(number) and number > 0.0 else fallback


class Weather(nodetypes.Children, node.Node):
    """Wet surfaces, puddles and rain; see the module docstring."""

    PROTO = 'Weather'
    COMPONENT = ('OpenGLContext', 1)
    SINCE = '4.0'

    #: How wet the surfaces are, 0 dry to 1 soaked.
    wetness = field.newField('wetness', 'SFFloat', 1, 0.0, minimum=0.0, maximum=1.0)
    #: The share of upward-facing ground that stands in puddles, 0 none to 1 most of it.
    puddles = field.newField('puddles', 'SFFloat', 1, 0.0, minimum=0.0, maximum=1.0)
    #: How much of the sky a low cloud deck covers, 0 clear to 1 overcast.
    overcast = field.newField('overcast', 'SFFloat', 1, 0.0, minimum=0.0, maximum=1.0)
    #: How hard it rains, 0 not at all to 1 the full ``RAIN_STREAKS``; it also sets how many puddles ripple.
    rainIntensity = field.newField('rainIntensity', 'SFFloat', 1, 0.0, minimum=0.0, maximum=1.0)
    #: The way the wind blows, a direction in the world; its vertical part is ignored.
    windDirection = field.newField('windDirection', 'SFVec3f', 1, [1.0, 0.0, 0.0])
    #: The wind's speed in metres a second; rain drifts with it.
    windSpeed = field.newField('windSpeed', 'SFFloat', 1, 0.0, minimum=0.0)
    #: The colour of the light a rain streak scatters, before the lights tint it.
    rainColor = field.newField('rainColor', 'SFColor', 1, [0.85, 0.9, 1.0])
    #: How fast a drop falls in still air, in metres a second.
    rainSpeed = field.newField('rainSpeed', 'SFFloat', 1, 9.0, minimum=0.0)
    #: The length of a streak in metres.
    rainLength = field.newField('rainLength', 'SFFloat', 1, 0.6, minimum=0.0)
    #: Half the side of the box of rain that follows the camera, in metres.
    rainRadius = field.newField('rainRadius', 'SFFloat', 1, 14.0, minimum=0.0)
    #: The distance between puddles in metres, about.
    puddleScale = field.newField('puddleScale', 'SFFloat', 1, 3.5, minimum=0.0)
    #: Seconds on the weather's clock, which moves the rain and the rings.  Below zero it is the engine's clock;
    #: from zero up it is held there, so a picture of the weather is the same each time it is drawn.
    clock = field.newField('clock', 'SFFloat', 1, -1.0)
    enabled = field.newField('enabled', 'SFBool', 1, True)

    UI_HINTS = {
        'wetness': {'label': 'Wetness', 'minimum': 0.0, 'maximum': 1.0, 'step': 0.05},
        'puddles': {'label': 'Puddles', 'minimum': 0.0, 'maximum': 1.0, 'step': 0.05},
        'overcast': {'label': 'Overcast', 'minimum': 0.0, 'maximum': 1.0, 'step': 0.05},
        'rainIntensity': {'label': 'Rain', 'minimum': 0.0, 'maximum': 1.0, 'step': 0.05},
        'windSpeed': {'label': 'Wind (m/s)', 'minimum': 0.0, 'maximum': 40.0, 'step': 0.5},
        'rainSpeed': {'label': 'Fall speed (m/s)', 'minimum': 1.0, 'maximum': 20.0, 'step': 0.5},
        'rainLength': {'label': 'Streak length (m)', 'minimum': 0.05, 'maximum': 3.0, 'step': 0.05},
        'rainRadius': {'label': 'Rain box radius (m)', 'minimum': 2.0, 'maximum': 60.0, 'step': 1.0},
        'puddleScale': {'label': 'Puddle spacing (m)', 'minimum': 0.5, 'maximum': 30.0, 'step': 0.5},
    }

    def drawsNothing(self) -> bool:
        """Whether the node draws no rain, which is when it is disabled or it does not rain."""
        return not self.enabled or self.streaks == 0

    @property
    def wet(self) -> float:
        """:attr:`wetness` from 0 to 1."""
        return _unit(self.wetness)

    @property
    def puddled(self) -> float:
        """:attr:`puddles` from 0 to 1."""
        return _unit(self.puddles)

    @property
    def cloud_cover(self) -> float:
        """:attr:`overcast` from 0 to 1."""
        return _unit(self.overcast)

    @property
    def rain(self) -> float:
        """:attr:`rainIntensity` from 0 to 1."""
        return _unit(self.rainIntensity)

    @property
    def streaks(self) -> int:
        """How many rain streaks the frame draws."""
        return int(round(self.rain * RAIN_STREAKS))

    @property
    def wind(self) -> tuple[float, float]:
        """The wind's velocity over the ground in metres a second, as (x, z): :attr:`windDirection` without its height, scaled to :attr:`windSpeed`."""
        x, _y, z = (float(v) for v in self.windDirection)
        length = math.hypot(x, z)
        speed = _positive(self.windSpeed, 0.0)
        if length < 1e-9 or not math.isfinite(length):
            return 0.0, 0.0
        return x / length * speed, z / length * speed

    @property
    def spacing(self) -> float:
        """:attr:`puddleScale` in metres, 3.5 where it is not a positive number."""
        return _positive(self.puddleScale, 3.5)

    def time_at(self, engine_time: float) -> float:
        """The weather's clock for the engine's ``engine_time``: :attr:`clock` where it is zero or more, else ``engine_time``."""
        held = float(self.clock)
        return held if math.isfinite(held) and held >= 0.0 else float(engine_time)

    def color_of_rain(self) -> np.ndarray:
        """:attr:`rainColor` as a float32 triple."""
        return np.asarray(self.rainColor, np.float32)[:3]


def bound_weather(weathers: Iterable[Weather]) -> Optional[Weather]:
    """The first enabled ``Weather`` of ``weathers`` (nodes), or None."""
    for each in weathers:
        if each.enabled:
            return each
    return None


components.register(Weather)
