"""Lines, points and vertex-coloured shapes leave class 0 in the G-buffer over what is behind them (GL).

Their programs draw in the opaque phase with the G-buffer attachments writable. An output a fragment shader does not
write is undefined, and the occlusion of a surface class read from one darkens the pixel or leaves it by chance.
"""
import numpy as np
import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.passes import gbuffer
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.drawn_gbuffer import GLFrame

SIZE = (64, 64)
WALL = b"""#X3D V4.0 utf8
PROFILE Immersive
NavigationInfo { headlight FALSE }
Viewpoint { position 0 0 6 }
Transform { translation 0 0 -1 children Shape {
  appearance Appearance { material PhysicalMaterial { baseColor 0.2 0.2 0.2 } } geometry Box { size 20 20 0.1 } } }
"""
GREEN = b"material Material { emissiveColor 0 1 0 }"
LINE = b"IndexedLineSet { coord Coordinate { point [ -1.5 0.1 0, 1.5 0.1 0 ] } coordIndex [ 0 1 -1 ] %s }"
COLOURS = b"color Color { color [ 0 1 0, 0 1 0 ] }"
THINGS = {
    'a line': b"Shape { appearance Appearance { %s } geometry %s }" % (GREEN, LINE % b""),
    'a line of coloured vertices': b"Shape { geometry %s }" % (LINE % COLOURS),
    'a wide line': b"Shape { appearance Appearance { lineProperties LineProperties { linewidthScaleFactor 6 } %s } geometry %s }"
                   % (GREEN, LINE % COLOURS),
    'points': b"Shape { appearance Appearance { %s pointProperties PointProperties { pointSizeScaleFactor 6 pointSizeMaxValue 6 } } "
              b"geometry PointSet { coord Coordinate { point [ -1 0 0, 1 0 0 ] } } }" % GREEN,
    'points of their own colours': b"Shape { geometry PointSet { coord Coordinate { point [ -1 0 0, 1 0 0 ] } %s } }" % COLOURS,
    'a face of coloured vertices': b"Shape { appearance Appearance { %s } geometry IndexedFaceSet { "
                                   b"coord Coordinate { point [ -1 -1 0, 1 -1 0, 0 1 0 ] } coordIndex [ 0 1 2 -1 ] "
                                   b"color Color { color [ 0 1 0, 0 1 0, 0 1 0 ] } } }" % GREEN,
}


@pytest.mark.parametrize('thing', THINGS)
def test_its_pixels_are_of_no_surface(thing):
    scene = Loader.loads(WALL + THINGS[thing], 'a.x3dv')
    with scene_context(scene, size=SIZE, api='gl', occlusion={'method': 'screen'}) as context:
        for _ in range(3):
            image = np.asarray(drawn_image(context)).astype(int)
            covered = (image[..., 1] > 120) & (image[..., 0] < 60)
            assert covered.any(), 'the scene shows it'
            _roughness, _metallic, kind = gbuffer.decode_surface(GLFrame(SIZE).read('surface'))
            assert set(np.unique(kind[covered])) == {gbuffer.SURFACE_NONE}
            assert gbuffer.SURFACE_OPAQUE in kind[~covered]
