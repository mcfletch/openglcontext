"""What a frame of one shape and one light asks of the options and the lights.

A frame with nothing in it still reads the context's options, asks whether the scene has a headlight and decides whether its lights
are listed by cell. Those are the fixed cost under every scene, so each is held to the count a frame needs: an option's answer is
worked out once a frame, and a scene whose lights fit the slots does no work of the listing's.
"""
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.passes import lighttable
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.light import PointLight
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image
from tests.helpers.frame_costs import counting as _counting

#: The reads of one still frame of a shape and a light: each option the frame consults once, with a few the stages share, and the
#: ones that decide how the lit programs are compiled (the shadow read order, soft shadows, the debug views, the tone curve).
MOST_OPTION_READS = 52


def _cube_and_light():
    cube = basenodes.Shape(geometry=basenodes.Box(), appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.3, 0.2))))
    return [PointLight(location=(2, 3, 4)), basenodes.Transform(translation=(0, 0, -5), children=[cube])]


@pytest.fixture
def still_cube(scene_context):
    with scene_context(_cube_and_light(), size=(64, 64), ibl='off') as context:
        for _ in range(5):
            context.OnDraw(force=1)
        yield context


def test_a_still_frame_reads_each_option_a_bounded_number_of_times(still_cube, monkeypatch):
    reads = _counting(monkeypatch, renderoptions, '_value')
    still_cube.OnDraw(force=1)
    assert len(reads) <= MOST_OPTION_READS, len(reads)


def test_a_frame_asks_whether_the_scene_has_a_headlight_once(still_cube, monkeypatch):
    asked = _counting(monkeypatch, FlatPass, 'hasHeadlight')
    still_cube.OnDraw(force=1)
    assert len(asked) <= 1, len(asked)


def test_a_scene_whose_lights_fit_the_slots_counts_none_of_them_in_a_frame(still_cube, monkeypatch):
    counted = _counting(monkeypatch, lighttable, 'shading_lights')
    asked = _counting(monkeypatch, FlatPass, 'hasHeadlight')
    still_cube.OnDraw(force=1)
    assert not counted
    assert len(asked) <= 1


def test_the_headlight_follows_the_lights_the_scene_has(scene_context):
    cube = _cube_and_light()[1]
    dark = PointLight(location=(0, 0, -200), intensity=0.0)
    with scene_context([cube], size=(64, 64), ibl='off') as context:
        def centre():
            return float(drawn_image(context).astype('d')[24:40, 24:40].mean())
        context.OnDraw(force=1)
        with_headlight = centre()
        context.sg.children = [dark, cube]
        without = centre()
        context.sg.children = [cube]
        again = centre()
    assert without < 2
    assert with_headlight > without + 5
    assert again == pytest.approx(with_headlight)
