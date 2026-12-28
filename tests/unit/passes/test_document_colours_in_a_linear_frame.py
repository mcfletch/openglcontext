"""An X3D document has the same colours in a frame drawn in linear light as in one drawn for the display.

Occlusion, traced or screen-space lighting and the temporal average each draw the frame as linear HDR, which the
composite takes through the tone curve and encodes. What X3D gives as a displayed colour is written so that it comes out
as given.
"""
import numpy as np
import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.apis import DRAWING_APIS, on

HEADER = b"""#X3D V4.0 utf8
PROFILE Immersive
NavigationInfo { headlight FALSE }
Viewpoint { position 0 0 6 }
"""
PLAIN = b"Appearance { material Material { emissiveColor 0.5 0.3 0.7 } }"
QUAD = b"coord Coordinate { point [ -1 -1 0, 1 -1 0, 1 1 0, -1 1 0 ] } coordIndex [ 0 1 2 3 -1 ]"
#: What is drawn: every way a document's own colours reach the picture.
SCENES = {
    'a sky of one colour': b"Background { skyColor [ 0.5 0.3 0.7 ] }",
    'a sky and a ground': b"Background { skyColor [ 0.4 0.5 0.7, 0.7 0.8 0.9 ] skyAngle [ 1.4 ] groundColor [ 0.3 0.27 0.22 ] }",
    'an unlit surface': b"Shape { appearance %s geometry IndexedFaceSet { %s } }" % (PLAIN, QUAD),
    'vertex colours': b"Shape { geometry IndexedFaceSet { %s color Color { color [ 0.5 0.3 0.7, 0.2 0.3 0.7, 0.5 0.1 0.7, 0.5 0.3 0.1 ] } } }" % QUAD,
    'a line': b"Shape { appearance %s geometry IndexedLineSet { coord Coordinate { point [ -1 0 0, 1 0 0 ] } coordIndex [ 0 1 -1 ] } }" % PLAIN,
    'points': b"Shape { appearance %s geometry PointSet { coord Coordinate { point [ -1 0 0, 0 0 0, 1 0 0 ] } } }" % PLAIN,
    'a lit Material': b"DirectionalLight { direction 0 0 -1 } Shape { appearance Appearance { material Material { diffuseColor 0.5 0.3 0.7 } } "
                      b"geometry IndexedFaceSet { %s } }" % QUAD,
    'text': b"Shape { appearance %s geometry Text { string [ \"M\" ] fontStyle FontStyle { size 3 justify [ \"MIDDLE\" \"MIDDLE\" ] } } }" % PLAIN,
}


@pytest.mark.parametrize('api', DRAWING_APIS)
@pytest.mark.parametrize('name', SCENES)
def test_its_colours_are_those_of_a_plain_frame(api, name):
    def drawn(**options):
        with scene_context(Loader.loads(HEADER + SCENES[name], 'a.x3dv'), size=(96, 96), **on(api), **options) as context:
            for _ in range(3):
                image = drawn_image(context)
            return np.asarray(image).astype(int)
    plain = drawn()
    assert plain.max() > 60
    linear = drawn(occlusion={'method': 'screen', 'radius': 0.001})
    differing = np.abs(plain - linear).max(axis=2)
    if name == 'text':    # the edge of a letter is blended, in linear light in the linear frame
        differing = differing[(plain >= plain.reshape(-1, 3).max(axis=0) - 2).all(axis=2)]
        assert differing.size > 50
    assert differing.max() <= 3
