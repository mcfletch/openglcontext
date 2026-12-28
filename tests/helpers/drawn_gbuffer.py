"""The G-buffer of a frame a context has just drawn, read the same way from the GL passes and from the device pass."""

import numpy as np

from OpenGLContext.passes import renderpass
from tests.helpers.gbuffer import _read
from tests.helpers.webgpu_gbuffer import Frame

#: How many channels each attachment of the GL passes has.
CHANNELS = {'surface': 4, 'normal': 2, 'ambient_diffuse': 4, 'ambient_specular': 4}


class GLFrame:
    """The attachments of the GL pass that is current, top row first."""

    def __init__(self, size: tuple[int, int]) -> None:
        self.size = size
        self.textures = renderpass.current_pass()._bloom_pass.gbuffer_textures  # noqa: SLF001 the pass's own target
        assert self.textures is not None

    def read(self, name: str) -> np.ndarray:
        """The attachment as floats."""
        return _read(getattr(self.textures, name), CHANNELS[name], *self.size)


def drawn_gbuffer(context, api: str, size: tuple[int, int]):
    """What :meth:`read` reads the attachments of ``context``'s last frame with, while the context is current."""
    return GLFrame(size) if api == 'gl' else Frame(context)
