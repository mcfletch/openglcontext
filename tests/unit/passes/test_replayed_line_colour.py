"""A line or point set keeps its colour when something else draws in one colour between its frames.

The shadow pass and the selection pass both write the unlit program's colour between two lit passes.
"""
import numpy as np

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import renderpass
from OpenGLContext.testing.scenes import drawn_image, scene_context

SCENE = b"""#X3D V4.0 utf8
PROFILE Immersive
Viewpoint { position 0 0 6 }
Shape { appearance Appearance { material Material { emissiveColor 1 0.8 0.2 } }
  geometry IndexedLineSet { coord Coordinate { point [ -2 1 0, 2 1 0 ] } coordIndex [ 0 1 -1 ] } }
"""

def gold(image):
    image = np.asarray(image).astype(int)
    return int(((image[..., 0] > 230) & (image[..., 1] > 180) & (image[..., 2] < 90)).sum())


def test_a_colour_written_between_two_frames_is_not_the_lines():
    with scene_context(Loader.loads(SCENE, 'a.x3dv'), size=(200, 150), api='gl') as context:
        for _ in range(3):
            first = gold(drawn_image(context))
        shader = renderpass.current_pass().shader_program
        shader.use(lit=False)
        shader.set_solid_color((0.0, 0.0, 0.0, 1.0))
        assert first > 50
        assert gold(drawn_image(context)) == first

