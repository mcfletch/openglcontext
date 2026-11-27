"""Which temporal and screen-space lighting options a graphics API and a context can run.

The settings screen shows an option it cannot run dimmed, with the reason, and the render passes refuse it by the
same rules (:meth:`~OpenGLContext.passes.flateffects._FlatEffectsMixin.hdrTargetsSupported`,
:meth:`~OpenGLContext.passes.flateffects._FlatEffectsMixin.screenSpaceWanted`). :func:`unavailable` is the
answer: field name to reason, empty for an option that runs.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Optional

from OpenGLContext.passes.gbuffer import DRAW_BUFFERS

__all__ = ['unavailable', 'G_BUFFER_OPTIONS', 'HDR_OPTIONS', 'WEBGPU_UNSUPPORTED']

#: The options that read the G-buffer, which needs a colour attachment for each of its textures.
G_BUFFER_OPTIONS = ('ambientOcclusion', 'ambientOcclusionRadius', 'screenSpaceReflections', 'ssrMaxRoughness',
                    'screenSpaceGI')

#: The options that draw the scene into a linear RGBA16F target.
HDR_OPTIONS = ('temporalAA', 'renderScale', 'textureLodBias') + G_BUFFER_OPTIONS

#: What the WebGPU pass does not run, and why.
WEBGPU_UNSUPPORTED: Mapping[str, str] = {
    'ambientOcclusion': 'WebGPU draws no G-buffer',
    'ambientOcclusionRadius': 'WebGPU draws no G-buffer',
    'screenSpaceReflections': 'WebGPU draws no G-buffer',
    'ssrMaxRoughness': 'WebGPU draws no G-buffer',
    'screenSpaceGI': 'WebGPU draws no G-buffer',
    'dynamicResolution': 'the WebGPU pass does not time its frame',
}


def unavailable(api: str, float_targets: bool = True, draw_buffers: Optional[int] = None,
                color_attachments: Optional[int] = None) -> dict[str, str]:
    """The options a context of ``api`` with these capabilities cannot run, each with the reason.

    ``float_targets`` is whether it renders to RGBA16F; ``draw_buffers`` and ``color_attachments`` are its limits
    (None where unknown, which counts as enough).
    """
    found: dict[str, str] = {}
    if api == 'webgpu':
        found.update(WEBGPU_UNSUPPORTED)
        return found
    if not float_targets:
        for name in HDR_OPTIONS + ('dynamicResolution',):
            found[name] = 'this context cannot render to floating-point targets'
    for limit, label in ((draw_buffers, 'draw buffers'), (color_attachments, 'colour attachments')):
        if limit is not None and limit < DRAW_BUFFERS:
            for name in G_BUFFER_OPTIONS:
                found.setdefault(name, 'it needs %d %s and this context has %d' % (DRAW_BUFFERS, label, limit))
    return found
