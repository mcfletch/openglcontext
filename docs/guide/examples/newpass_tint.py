"""A new full-screen pass, built from the pieces the engine's screen-space passes are built from, on a device of its own.

The pass multiplies a texture by a colour. It has what every pass of the frame has: a Slang module with a fragment entry, a pipeline made
from it, a uniform block the host writes, a bind group of the textures it reads, and a render pass into the texture it writes.

    python docs/guide/examples/newpass_tint.py
"""
from __future__ import annotations

import pathlib
import tempfile

import numpy as np

from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.passes.webgpuscreenpass import COLOUR
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, BufferBinding, BufferUsage, Device, Pipeline, ShaderStages, TextureBinding, TextureFormat, TextureUsage,
)
from OpenGLContext.render.state import PipelineState

HERE = pathlib.Path(__file__).resolve().parent
#: What the pass writes and reads: a half float colour, as the frame's own targets are.
FORMAT = TextureFormat.RGBA16_FLOAT
BLOCK_BYTES = 16


class TintPass:
    """``tint_fragment`` of ``newpass_tint.slang`` over one texture."""

    def __init__(self, device: Device, compiled: pathlib.Path) -> None:
        self.device = device
        # The module is found in this directory instead of the engine's, and built into ``compiled`` where slangc is on the path.
        program = slang.module_program(device, 'newpass_tint', vertex='screen_vertex', fragment='tint_fragment', directory=HERE, compiled=compiled)
        block = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.FRAGMENT),)
        images = (BindingLayout(0, COLOUR, ShaderStages.FRAGMENT),)
        self.pipeline: Pipeline = device.create_pipeline(pipelines.description(PipelineState(), program=program, bind_groups=(block, images), color_format=FORMAT))
        self.block = device.create_buffer(BufferUsage.UNIFORM, size=BLOCK_BYTES)
        self.block_group: BindGroup = device.create_bind_group(self.pipeline, 0, [BufferBinding(0, self.block, size=BLOCK_BYTES)])

    def run(self, source: np.ndarray, tint: tuple[float, float, float, float]) -> np.ndarray:
        """``source`` (height, width, 4 float16) times ``tint``, drawn on the device and read back."""
        height, width = source.shape[:2]
        usage = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
        read, written = (self.device.create_texture(width, height, FORMAT, usage) for _ in range(2))
        read.write(source.astype(np.float16))
        self.block.write(np.array(tint, np.float32).tobytes())
        images = self.device.create_bind_group(self.pipeline, 1, [TextureBinding(0, read)])
        frame = self.device.begin_frame()
        with frame.render_pass(written, None, clear=(0.0, 0.0, 0.0, 0.0)) as encoder:
            encoder.set_pipeline(self.pipeline)
            encoder.set_bind_group(0, self.block_group)
            encoder.set_bind_group(1, images)
            encoder.draw(3)
        self.device.submit(frame)
        self.device.wait_idle()
        return np.asarray(self.device.read_texture(written))


def main(adapter: str = 'software') -> np.ndarray:
    """Tint a gradient on a Vulkan device, print what came back and return it."""
    from OpenGLContext.backends.vulkan.device import VulkanDevice  # noqa: PLC0415 kept with its use

    device = VulkanDevice.create(adapter)
    try:
        with tempfile.TemporaryDirectory() as compiled:
            tinted = TintPass(device, pathlib.Path(compiled))
            gradient = np.zeros((4, 8, 4), np.float16)
            gradient[..., 0] = np.linspace(0.0, 1.0, 8)[None, :]
            gradient[..., 1] = 0.5
            gradient[..., 3] = 1.0
            picture = tinted.run(gradient, (1.0, 0.5, 0.0, 1.0))
            print('red of the first row, before and after:', gradient[0, :, 0].astype(float).round(3).tolist(), picture[0, :, 0].astype(float).round(3).tolist())
            print('green of the first texel after:', round(float(picture[0, 0, 1]), 3))
            return picture
    finally:
        device.close()


if __name__ == '__main__':
    main()
