"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_gbuffer.py``."""

import numpy as np

from OpenGLContext.passes.renderpass import device_pass


class Frame:
    """A drawn frame of a context and the G-buffer's textures read from its device, top row first."""

    def __init__(self, context):
        self.context = context
        self.device = context.windowsystem.liveDevice()
        self.textures = device_pass(context).screen.gbuffer_textures
        assert self.textures is not None

    def read(self, name):
        """The attachment as floats, an 8-bit one as the 0 to 1 a shader wrote."""
        texels = self.device.read_texture(getattr(self.textures, name))
        return texels.astype('d') / 255.0 if texels.dtype == np.uint8 else texels.astype('d')
