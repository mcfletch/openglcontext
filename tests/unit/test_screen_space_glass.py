"""Glass and blended surfaces over a scene the screen-space passes correct (GL).

Reflections and occlusion are worked out from the opaque surfaces, so they are taken from and added to the picture of those surfaces
before anything seen through is drawn over it.
"""
import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_screen_space_reflections_frame import SIZE, room

#: The rows and columns of the picture the pane covers, clear of its edges.
COVERED = (slice(74, 92), slice(12, 84))


def before_the_floor(**material):
    """A thin pane across the lower half of the view, with the polished floor behind it."""
    return basenodes.Transform(translation=(0, -0.5, -1.5), children=[basenodes.Shape(
        appearance=basenodes.Appearance(material=PhysicalMaterial(metallic=0.0, roughness=0.0, **material)),
        geometry=basenodes.Box(size=(1.6, 0.9, 0.002)))])


def drawn(*more, **definition):
    """The picture once the reflections have a few frames behind them, seen from a metre and a half before the pane."""
    eye = basenodes.Viewpoint(position=(0, 0, 0), fieldOfView=1.0)
    with scene_context([eye, *room(), *more], size=(SIZE, SIZE), transmission='full', **definition) as context:
        return [drawn_image(context).astype(float) for _ in range(6)][-1]


def covered(*more, **definition):
    """The mean colour of the pixels the pane covers."""
    picture = drawn(*more, **definition)
    return picture[COVERED].reshape(-1, picture.shape[2])[:, :3].mean(axis=0)


#: A pane that refracts nothing and reflects nothing, and one that lets no light through and reflects nothing.
CLEAR = {'baseColor': (1.0, 1.0, 1.0), 'transmission': 1.0, 'ior': 1.0}
BLACK = {'baseColor': (0.0, 0.0, 0.0), 'transmission': 1.0, 'ior': 1.0}


@pytest.mark.parametrize('options', [
    {'reflections': {'method': 'screen'}}, {'occlusion': {'method': 'screen'}}, {'reflections': {'method': 'screen'}, 'occlusion': {'method': 'screen'}},
], ids=['reflections', 'occlusion', 'both'])
def test_clear_glass_shows_the_corrected_picture_behind_it(options):
    bare, through = covered(**options), covered(before_the_floor(**CLEAR), **options)
    assert np.abs(bare - through).max() < 3.0, (bare, through)


def test_the_reflections_of_what_is_behind_black_glass_are_not_added_to_it():
    through = covered(before_the_floor(**BLACK), reflections={'method': 'screen'})
    assert through.max() < 3.0, through


def test_the_reflections_of_what_is_behind_a_blended_surface_are_covered_by_it():
    """Paint of opacity 0.95 lets a twentieth of the floor's light through, whatever the floor reflects, and none of it is added on top."""
    paint = before_the_floor(baseColor=(0.0, 0.0, 0.0), transparency=0.05, specular=0.0)
    plain, traced = covered(paint), covered(paint, reflections={'method': 'screen'})
    assert traced.max() < plain.max() + 2.0, (plain, traced)


def test_glass_over_corrected_surfaces_has_its_own_light():
    """A pane drawn after the corrections reflects the environment as it does without them."""
    glass = before_the_floor(baseColor=(0.0, 0.0, 0.0), transmission=1.0, ior=2.4)
    plain, traced = covered(glass), covered(glass, reflections={'method': 'screen'}, occlusion={'method': 'screen'})
    assert plain.max() > 10.0, plain
    assert np.abs(plain - traced).max() < 4.0, (plain, traced)
