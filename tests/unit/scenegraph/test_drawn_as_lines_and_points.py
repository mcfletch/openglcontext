"""The nodes drawn as the engine's line set or point set, drawn on each graphics API."""
import numpy as np
import pytest
from vrml.x3d import nodes as x3d

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.helpers.apis import DRAWING_APIS, on

DOCUMENT = """<X3D profile="Immersive" version="4.0"><Scene><Viewpoint position="0 0 6"/>
<Shape><Appearance><Material emissiveColor="1 0.8 0.2"/></Appearance>%s</Shape></Scene></X3D>"""
#: Each node, and the fewest pixels it covers of 200 x 150 seen from 6 units away.
NODES = {
    'LineSet': ('<LineSet DEF="N" vertexCount="3"><Coordinate point="-2 0 0 0 1 0 2 0 0"/></LineSet>', 90),
    'NurbsCurve': ('<NurbsCurve DEF="N" order="3" tessellation="20"><Coordinate containerField="controlPoint" '
                   'point="-2 0 0 0 2 0 2 0 0"/></NurbsCurve>', 90),
    'Arc2D': ('<Arc2D DEF="N" radius="1"/>', 30),
    'Circle2D': ('<Circle2D DEF="N" radius="1"/>', 120),
    'Polyline2D': ('<Polyline2D DEF="N" lineSegments="-2 0 0 1 2 0"/>', 90),
    'Polypoint2D': ('<Polypoint2D DEF="N" point="-1 0 0 1 1 0"/>', 3),
}


def lit(image):
    return np.asarray(image).max(axis=2) > 60


@pytest.mark.parametrize('api', DRAWING_APIS)
@pytest.mark.parametrize('name', NODES)
def test_it_is_drawn_in_the_materials_colour_and_follows_its_fields(api, name):
    text, fewest = NODES[name]
    scene = Loader.loads((DOCUMENT % text).encode('utf-8'), 'lines.x3d')
    node = scene.getDEF('N')
    with scene_context(scene, size=(200, 150), **on(api)) as context:
        image = np.asarray(drawn_image(context))
        assert lit(image).sum() >= fewest
        assert np.abs(image[lit(image)].mean(axis=0) - (255, 204, 51)).max() < 30
        if name in ('LineSet', 'NurbsCurve'):
            where = 'coord' if name == 'LineSet' else 'controlPoint'
            setattr(node, where, x3d.Coordinate(point=[(-2, -1, 0), (0, -1, 0), (2, -1, 0)]))
        elif name in ('Arc2D', 'Circle2D'):
            node.radius = 0.5
        elif name == 'Polyline2D':
            node.lineSegments = [(-2, -1), (2, -1)]
        else:
            node.point = [(-1, -1), (0, -1)]
        moved = lit(drawn_image(context))
        assert moved.any()
        assert not (moved & lit(image)).sum() > 0.5 * lit(image).sum()
