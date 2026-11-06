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


def environment_nodes(extras: Any) -> list[Any]:
    """The scenegraph nodes ``asset.extras`` names under ``environment``: a Background, a DirectionalLight and a Fog.

    Nothing comes back for a document with no ``environment``.
    """
    record = extras.get('environment') if isinstance(extras, dict) else None
    if not isinstance(record, dict):
        return []
    from OpenGLContext.scenegraph.background import Background
    from OpenGLContext.scenegraph.fog import Fog
    from OpenGLContext.scenegraph.light import DirectionalLight
    nodes: list[Any] = []
    sky, ground = _colours(record.get('sky')), _colours(record.get('ground'))
    if sky is not None or ground is not None:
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
            nodes.append(Fog(color=colour, fogType='EXPONENTIAL', visibilityRange=float(reach)))
        else:
            log.warning('The tileset environment fog is not a colour and a range; it is left out.')
    return nodes
