"""KHR_materials_volume_scatter on WebGPU: the buffer the scattering draws fill and the samples a lit draw reads it by.

:mod:`OpenGLContext.passes.scatter` describes the method for GL.  Before the opaque draws, the shapes whose material
scatters light beneath its surface are drawn into :class:`ScatterTargets`: the light their diffuse transmission takes in
in the colour channels and the distance in front of the eye in the alpha, in a 32-bit float target with a depth buffer of its
own (``fragment_scatter`` of ``shaders/pbr_lit.wgsl``).  The lit draws read it texel by texel around each fragment of a
scattering material, weighted by the Burley profile (``subsurface_light``), at the offsets :func:`samples_block` holds.
"""
from __future__ import annotations

import numpy as np

from OpenGLContext.renderapi import rhi
from OpenGLContext.render.device import TextureFormat, TextureUsage

__all__ = ['COLOR_FORMAT', 'DEPTH_FORMAT', 'SAMPLES_BYTES', 'ScatterTargets', 'empty_buffer', 'samples_block']

COLOR_FORMAT = TextureFormat.RGBA32_FLOAT
DEPTH_FORMAT = TextureFormat.DEPTH32_FLOAT
#: The samples of :func:`~OpenGLContext.passes.scatter.scatter_samples` as vectors of four, then one vector of the least radius.
SAMPLES_BYTES = 56 * 16


def samples_block() -> bytes:
    """The ``ScatterSamples`` uniform: each sample's angle, radius and 1 over its probability, then the least radius."""
    from OpenGLContext.passes.scatter import scatter_samples  # noqa: PLC0415 the GL module reads GL's names

    samples, least = scatter_samples()
    block = np.zeros((56, 4), np.float32)
    block[:55, :3] = samples
    block[55, 0] = least
    return block.tobytes()


class ScatterTargets:
    """The scatter buffer and its depth, for a target of one size."""

    def __init__(self, device: rhi.Device, width: int, height: int) -> None:
        self.size = (width, height)
        self.color = device.create_texture(width, height, COLOR_FORMAT, TextureUsage.RENDER | TextureUsage.SAMPLED)
        self.depth = device.create_texture(width, height, DEPTH_FORMAT, TextureUsage.RENDER)


def empty_buffer(device: rhi.Device) -> rhi.Texture:
    """A one-texel buffer of no light and no distance, which a draw that does not read the scatter buffer is bound to."""
    made = device.create_texture(1, 1, COLOR_FORMAT, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
    made.write(np.zeros((1, 1, 4), np.float32))
    return made
