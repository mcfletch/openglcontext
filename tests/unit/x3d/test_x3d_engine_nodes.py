"""The engine's Teapot and HDRBackground in X3D documents, in the OpenGLContext component."""
import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.scenegraph.hdrbackground import HDRBackground
from OpenGLContext.scenegraph.teapot import Teapot

PANORAMA = 'https://example.com/sky_1k.hdr'

WORLD = ('''#X3D V4.1 utf8
PROFILE Full
COMPONENT OpenGLContext:1
DEF pot Shape {
  geometry Teapot { size 2.0 }
  appearance Appearance { material PhysicalMaterial { metallic 1 roughness 0.1 } }
}
DEF sky HDRBackground { exposure 2.0 }
''').encode('utf-8')


def problems(scene):
    return [str(each) for each in scene.problems if each.severity != 'info']


def test_a_document_names_both_nodes():
    scene = Loader.loads(WORLD, 'engine.x3dv')
    assert problems(scene) == []
    assert type(scene.getDEF('pot').geometry) is Teapot
    assert scene.getDEF('pot').geometry.size == pytest.approx(2.0)
    sky = scene.getDEF('sky')
    assert type(sky) is HDRBackground and sky.exposure == pytest.approx(2.0)


@pytest.mark.parametrize('encoding,name', [('classic', 'again.x3dv'), ('xml', 'again.x3d'),
                                          ('json', 'again.x3dj')])
def test_both_are_written_in_their_component_and_read_back(encoding, name):
    from vrml import x3d as documents
    text = documents.dumps(Loader.loads(WORLD, 'engine.x3dv'), encoding=encoding)
    assert 'OpenGLContext' in text and 'Teapot' in text and 'HDRBackground' in text
    again = Loader.loads(text.encode('utf-8'), name)
    assert problems(again) == []
    assert type(again.getDEF('pot').geometry) is Teapot
    assert again.getDEF('sky').exposure == pytest.approx(2.0)
