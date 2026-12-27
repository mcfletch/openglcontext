"""The weather of a frame on WebGPU and Vulkan: what the lit shader reads of it, with no device.

A scene's :class:`~OpenGLContext.scenegraph.weather.Weather` is found among the layer nodes of the walk and, where the context's
``weather`` option is on, becomes the two vectors at the end of the shader's ``Frame`` block (``weather`` in ``_frame.slang``):

* ``(wetness, puddles, rain, clock)``, the clock in seconds wrapped to :data:`CLOCK_WRAP`;
* ``(puddle frequency, wind x, wind z, 1)``, the frequency being the reciprocal of the puddles' spacing in metres, and the 1 saying
  that the frame has weather.

A frame without weather has zeros there.  ``shaders/slang/_weather.slang`` turns the vectors and a surface into the wet surface;
``rt_reflect.slang`` shades the surfaces a traced ray meets with the same function.  The rain is drawn by
:mod:`~OpenGLContext.passes.webgpurain`.

See ``docs/weather.rst``.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.scenegraph import weather as weathernodes

__all__ = ['CLOCK_WRAP', 'WEATHER_BYTES', 'enabled', 'frame_block', 'weather_of']

#: The bytes of the weather at the end of the ``Frame`` block: two ``float4``.
WEATHER_BYTES = 32

#: The seconds the weather's clock wraps at.  A single-precision clock past this loses the fraction of a second that moves a ring or a drop smoothly.
CLOCK_WRAP = 1024.0

_NO_WEATHER = bytes(WEATHER_BYTES)


def enabled(context: Any) -> bool:
    """Whether ``context``'s ``weather`` option is on: its definition's field, whose default is ``OPENGLCONTEXT_WEATHER``."""
    return renderoptions.flag(context, 'weather', renderoptions.env_flag_once('OPENGLCONTEXT_WEATHER', False))


def weather_of(layers: Iterable[tuple[Any, Any]]) -> Optional[weathernodes.Weather]:
    """The weather that applies among the walk's layer nodes ``(node, path)``: the first enabled ``Weather``, or None."""
    return weathernodes.bound_weather(node for node, _path in layers if isinstance(node, weathernodes.Weather))


def frame_block(weather: Optional[weathernodes.Weather], engine_time: float) -> bytes:
    """The ``weather`` words of the ``Frame`` block for ``weather`` (None for no weather) at ``engine_time`` seconds."""
    if weather is None or not weather.enabled:
        return _NO_WEATHER
    wind_x, wind_z = weather.wind
    clock = weather.time_at(engine_time) % CLOCK_WRAP
    return np.array([(weather.wet, weather.puddled, weather.rain, clock),
                     (1.0 / weather.spacing, wind_x, wind_z, 1.0)], dtype=np.float32).tobytes()
