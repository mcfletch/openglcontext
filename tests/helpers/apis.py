"""The graphics APIs a test of what is drawn runs on, as parameters named ``api``."""

from typing import Any

import pytest

__all__ = ['DEVICE_APIS', 'DRAWING_APIS', 'on']


def _param(api: str) -> Any:
    return pytest.param(api, marks=pytest.mark.needs_api(api, software=api == 'vulkan'))


#: The APIs drawn by the device pass.
DEVICE_APIS = [_param('webgpu'), _param('vulkan')]

#: Those and desktop GL, which the GL passes draw.
DRAWING_APIS = [_param('gl'), *DEVICE_APIS]


def on(api: str) -> dict[str, Any]:
    """The arguments of ``scene_context`` and ``draw_scene`` for a context of ``api``: Vulkan on the CPU rasteriser."""
    return {'api': api, 'software': True} if api == 'vulkan' else {'api': api}
