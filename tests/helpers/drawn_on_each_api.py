"""A document drawn on desktop GL and on Vulkan, for a test of what drawing does to the scene and not of the picture."""
from __future__ import annotations

import pytest


@pytest.fixture(params=['gl', 'vulkan'])
def drawn(request):
    """``drawn(scene, frames=2)`` draws the loaded document on the API of the test's case."""
    from OpenGLContext.testing.glcontext import api_unavailable  # noqa: PLC0415 kept with its use
    from OpenGLContext.testing.scenes import scene_context  # noqa: PLC0415 kept with its use
    refused = api_unavailable(request.param, 'core')
    if refused:
        pytest.skip(refused)

    def draw(scene, frames=2):
        with scene_context(scene, api=request.param) as context:
            for _ in range(frames):
                context.OnDraw(force=1)
    return draw
