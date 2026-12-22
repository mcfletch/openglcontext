"""The sky, sun and haze a tileset asks for in ``asset.extras.environment``.

A tileset is geometry; the hour it is seen at is not in its tiles. A dataset that wants to open at evening or at night says so
in its root document, and a second root document over the same tile files is a second hour::

    "asset": {"version": "1.1", "extras": {"environment": {
        "sky": [[0.12, 0.16, 0.30], [0.55, 0.38, 0.40], [0.95, 0.62, 0.38]],
        "ground": [[0.2, 0.18, 0.2], [0.35, 0.28, 0.28]],
        "light": {"direction": [-0.8, -0.3, -0.5], "color": [1.0, 0.62, 0.34], "intensity": 1.35},
        "fog": {"color": [0.52, 0.42, 0.46], "range": 420.0}}}}

``sky`` is the colours from the zenith down to the horizon and ``ground`` those from the nadir up to it, each an RGB triple in 0 to 1.
``light`` is one directional light, its ``direction`` the way the light travels. ``fog`` is exponential haze that hides
everything beyond ``range`` metres. Any part that is absent is not made, and a part that cannot be read is left out.

Three further records use what the render passes add:

``fog`` also takes the fields of the :class:`~OpenGLContext.scenegraph.fog.Fog` node's medium, which volumetric fog and aerial
perspective read: ``extinction`` (1/m), ``heightFalloff`` (1/m), ``baseHeight`` (m), ``anisotropy`` (-1 to 1),
``ambientIntensity``, ``aerialPerspective``, ``aerialDistanceScale``, ``sunGlow`` and ``hazeSource`` (``sky`` or ``color``).

``weather`` makes a :class:`~OpenGLContext.scenegraph.weather.Weather` node from ``wetness``, ``puddles``, ``overcast``,
``rainIntensity``, ``puddleScale``, ``windSpeed`` and ``clock``.

``dusk`` paints a twilight or night sky with :func:`~OpenGLContext.scenegraph.dusksky.dusk_panorama` and installs it as an
:class:`~OpenGLContext.scenegraph.hdrbackground.HDRBackground`, which also lights the scene from it; it takes the place of
``sky`` and ``ground``. Its keys are the painter's: ``night``, ``sunAzimuth`` (radians), ``sunElevation`` (degrees), ``cloud``,
``overcast``, ``haze``, ``brightness``, ``stars``, ``seed``, and ``width``, the panorama's width in pixels (1024 by default)::

    "environment": {"dusk": {"night": 0.8, "cloud": 0.4, "brightness": 0.6},
                    "fog": {"color": [0.05, 0.07, 0.13], "range": 260.0, "extinction": 0.015, "heightFalloff": 0.04},
                    "weather": {"wetness": 0.7, "puddles": 0.35}}
"""
from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from typing import Any

__all__ = ['environment_nodes']

log = logging.getLogger(__name__)


def _colours(value: Any) -> list[list[float]] | None:
    """A list of RGB triples in 0 to 1, or None where ``value`` is not one."""
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)) or not value:
        return None
    found: list[list[float]] = []
    for item in value:
        if (not isinstance(item, Sequence) or isinstance(item, (str, bytes)) or len(item) != 3
                or not all(isinstance(c, (int, float)) and not isinstance(c, bool) and 0.0 <= c <= 1.0 for c in item)):
            return None
        found.append([float(c) for c in item])
    return found


def _vector(value: Any) -> list[float] | None:
    """Three finite numbers, or None."""
    if (not isinstance(value, Sequence) or isinstance(value, (str, bytes)) or len(value) != 3
            or not all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in value)):
        return None
    return [float(c) for c in value]


def _number(value: Any, low: float, high: float) -> float | None:
    """A finite number from ``low`` to ``high``, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value) if low <= value <= high else None


#: The numeric fields of a Fog's medium a record may carry, each with its range.
_FOG_FIELDS = {
    'extinction': (0.0, math.inf), 'heightFalloff': (0.0, math.inf), 'baseHeight': (-math.inf, math.inf),
    'anisotropy': (-1.0, 1.0), 'ambientIntensity': (0.0, math.inf), 'aerialPerspective': (0.0, math.inf),
    'aerialDistanceScale': (0.0, math.inf), 'sunGlow': (0.0, math.inf),
}
#: The numeric fields of a Weather a record may carry, each with its range.
_WEATHER_FIELDS = {
    'wetness': (0.0, 1.0), 'puddles': (0.0, 1.0), 'overcast': (0.0, 1.0), 'rainIntensity': (0.0, 1.0),
    'puddleScale': (0.0, math.inf), 'windSpeed': (0.0, math.inf), 'clock': (-1.0, math.inf),
}
#: The keys of a ``dusk`` record, each with the painter's argument and its range.
_DUSK_FIELDS = {
    'night': ('night', 0.0, 1.0), 'sunAzimuth': ('sun_azimuth', -math.tau, math.tau), 'sunElevation': ('sun_elevation', -90.0, 90.0),
    'cloud': ('cloud', 0.0, 1.0), 'overcast': ('overcast', 0.0, 1.0), 'haze': ('haze', 0.0, 1.0),
    'brightness': ('brightness', 0.0, math.inf),
}


def _numbers(record: dict[str, Any], ranges: dict[str, tuple[float, float]]) -> dict[str, float]:
    """The entries of ``record`` that are numbers within their ``ranges``."""
    found = {name: _number(record.get(name), low, high) for name, (low, high) in ranges.items()}
    return {name: value for name, value in found.items() if value is not None}


def _dusk_sky(record: Any) -> Any:
    """An HDRBackground painted from a ``dusk`` record, or None where the record cannot be painted."""
    if not isinstance(record, dict):
        return None
    width = record.get('width', 1024)
    if isinstance(width, bool) or not isinstance(width, int) or not 16 <= width <= 8192 or width % 2:
        return None
    arguments: dict[str, Any] = {}
    for key, (name, low, high) in _DUSK_FIELDS.items():
        if key in record:
            value = _number(record[key], low, high)
            if value is None:
                return None
            arguments[name] = value
    if isinstance(record.get('stars'), bool):
        arguments['stars'] = record['stars']
    if isinstance(record.get('seed'), int) and not isinstance(record['seed'], bool):
        arguments['seed'] = record['seed']
    from OpenGLContext.scenegraph.dusksky import dusk_panorama
    from OpenGLContext.scenegraph.hdrbackground import HDRBackground
    return HDRBackground(image=dusk_panorama(width, **arguments))


def environment_nodes(extras: Any) -> list[Any]:
    """The scenegraph nodes ``asset.extras`` names under ``environment``: a sky, a DirectionalLight, a Fog and a Weather.

    Nothing comes back for a document with no ``environment``.
    """
    record = extras.get('environment') if isinstance(extras, dict) else None
    if not isinstance(record, dict):
        return []
    from OpenGLContext.scenegraph.background import Background
    from OpenGLContext.scenegraph.fog import Fog
    from OpenGLContext.scenegraph.light import DirectionalLight
    nodes: list[Any] = []
    painted = _dusk_sky(record.get('dusk'))
    if painted is not None:
        nodes.append(painted)
    elif 'dusk' in record:
        log.warning('The tileset environment dusk record cannot be painted; it is left out.')
    sky, ground = _colours(record.get('sky')), _colours(record.get('ground'))
    if painted is None and (sky is not None or ground is not None):
        fields: dict[str, Any] = {}
        if sky is not None:
            fields['skyColor'] = sky
            fields['skyAngle'] = [1.2, math.pi / 2][:len(sky) - 1] if len(sky) > 1 else []
        if ground is not None:
            fields['groundColor'] = ground
            fields['groundAngle'] = [math.pi / 2][:len(ground) - 1] if len(ground) > 1 else []
        nodes.append(Background(**fields))
    light = record.get('light')
    if isinstance(light, dict):
        direction = _vector(light.get('direction'))
        colour = _vector(light.get('color', [1.0, 1.0, 1.0]))
        intensity = light.get('intensity', 1.0)
        if (direction is not None and any(direction) and colour is not None
                and isinstance(intensity, (int, float)) and not isinstance(intensity, bool) and intensity >= 0.0):
            nodes.append(DirectionalLight(direction=direction, color=colour, intensity=float(intensity)))
        else:
            log.warning('The tileset environment light is not a direction, a colour and an intensity; it is left out.')
    haze = record.get('fog')
    if isinstance(haze, dict):
        colour = _vector(haze.get('color'))
        reach = haze.get('range')
        if colour is not None and isinstance(reach, (int, float)) and not isinstance(reach, bool) and reach > 0.0:
            medium: dict[str, Any] = dict(_numbers(haze, _FOG_FIELDS))
            if haze.get('hazeSource') in ('sky', 'color'):
                medium['hazeSource'] = haze['hazeSource']
            nodes.append(Fog(color=colour, fogType='EXPONENTIAL', visibilityRange=float(reach), **medium))
        else:
            log.warning('The tileset environment fog is not a colour and a range; it is left out.')
    wet = record.get('weather')
    if wet is not None:
        fields = _numbers(wet, _WEATHER_FIELDS) if isinstance(wet, dict) else {}
        if fields:
            from OpenGLContext.scenegraph.weather import Weather
            nodes.append(Weather(**fields))
        else:
            log.warning('The tileset environment weather has no field that can be used; it is left out.')
    return nodes
