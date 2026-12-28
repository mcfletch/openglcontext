"""Measures authored in the window's pixels keep their size when the scene is drawn at half of it (GL).

Each is drawn plain and with ``taau`` at ``quality.renderScale`` 0.5, after the frames the jitter cycle takes to
converge, and measured in the pixels of the window.
"""
import numpy as np
import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = (96, 96)
CONVERGED = 40

LINE = '<IndexedLineSet coordIndex="0 1"><Coordinate point="-6 0 0 6 0 0"/></IndexedLineSet>'
POINT = '<PointSet><Coordinate point="0 0 0"/></PointSet>'


def document(body, appearance=''):
    return Loader.loads(('<X3D version="4.0"><Scene><Background skyColor="0 0 0"/>'
                         '<Viewpoint position="0 0 10"/><Shape><Appearance>'
                         '<Material emissiveColor="1 1 1"/>%s</Appearance>%s</Shape>'
                         '</Scene></X3D>' % (appearance, body)).encode(), 'scene.x3d')


def converged(scene, taau):
    definition = {'quality': {'temporalAA': 'taau', 'renderScale': 0.5}} if taau else {}
    with scene_context(scene, size=SIZE, **definition) as context:
        for _ in range(CONVERGED if taau else 2):
            image = drawn_image(context)
        return image.astype(float).mean(axis=2) / 255.0


def lit(image):
    return float(image.clip(0, 1).sum())


@pytest.mark.parametrize('taau', [False, True], ids=['plain', 'taau'])
def test_a_line_five_pixels_wide_is_five_pixels_of_the_window(taau):
    image = converged(document(LINE, '<LineProperties linewidthScaleFactor="5"/>'), taau)
    assert 4.0 <= lit(image[:, SIZE[0] // 2]) <= 6.0


@pytest.mark.parametrize('taau', [False, True], ids=['plain', 'taau'])
def test_a_point_eight_pixels_across_covers_the_window_pixels_it_names(taau):
    image = converged(document(POINT, '<PointProperties pointSizeScaleFactor="8" pointSizeMaxValue="8"/>'), taau)
    assert 50.0 <= lit(image) <= 80.0


@pytest.mark.parametrize('taau', [False, True], ids=['plain', 'taau'])
def test_a_screen_group_is_measured_in_pixels_of_the_window(taau):
    square = '<Shape><Appearance><Material emissiveColor="1 1 1"/></Appearance><Rectangle2D size="20 20"/></Shape>'
    scene = Loader.loads(('<X3D version="4.0"><Scene><Background skyColor="0 0 0"/><Viewpoint position="0 0 10"/>'
                          '<Transform translation="0 0 -50"><ScreenGroup>%s</ScreenGroup></Transform>'
                          '</Scene></X3D>' % square).encode(), 'scene.x3d')
    image = converged(scene, taau)
    assert 18.0 <= lit(image[:, SIZE[0] // 2]) <= 22.0
