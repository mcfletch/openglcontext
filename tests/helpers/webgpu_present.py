"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_present.py``."""

from OpenGLContext.render.device import Surface, SurfaceCapabilities, SurfaceLost, TextureFormat, TextureUsage


class FakeSurface(Surface):
    """A surface that is a texture of the configured size, with a count of what was asked of it."""

    def __init__(self, device, formats=(TextureFormat.RGBA8_UNORM,), modes=('fifo', 'immediate'), grant=None):
        self.device = device
        #: The extent the platform gives a surface whatever size it is configured at, or None for the size asked for.
        self.grant = grant
        self.extent = None
        self._capabilities = SurfaceCapabilities(tuple(formats), tuple(modes))
        self.configurations = []
        self.presented = 0
        self.closed = False
        self.texture = None
        self.lose_next = False
        #: An error every acquire raises while it is set.
        self.failure = None

    def capabilities(self):
        return self._capabilities

    def configure(self, format, size, present_mode):
        self.configurations.append((format, size, present_mode))
        self.extent = tuple(self.grant) if self.grant else tuple(size)
        self.texture = self.device.create_texture(
            self.extent[0], self.extent[1], format, TextureUsage.RENDER | TextureUsage.COPY_SRC)

    def acquire(self):
        if self.failure is not None:
            raise self.failure
        if self.lose_next:
            self.lose_next = False
            raise SurfaceLost('outdated')
        assert self.texture is not None, 'a surface is configured before a frame is acquired'
        return self.texture

    def present(self):
        self.presented += 1

    def close(self):
        self.closed = True
