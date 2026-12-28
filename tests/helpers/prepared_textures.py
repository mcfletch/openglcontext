"""What more than one test module takes from ``tests/unit/scenegraph/test_prepared_textures.py``."""

import io
import numpy as np
from PIL import Image

from OpenGLContext.scenegraph.imagetexture import ImageTexture


def image_texture(seed):
    pixels = (np.random.RandomState(seed).rand(32, 32, 3) * 255).astype(np.uint8)
    data = io.BytesIO()
    Image.fromarray(pixels, 'RGB').save(data, 'PNG')
    node = ImageTexture()
    node.loadFromData(data.getvalue(), url='texture%d.png' % seed)
    return node
