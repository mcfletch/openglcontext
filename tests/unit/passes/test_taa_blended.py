"""A blended surface that moves leaves no trail in a temporally resolved frame (GL).

A glass pane crosses a lit wall. After the pane has passed, the wall behind where it was must read as the wall: the
history of the frames the pane covered it in is not carried into a frame that shows the wall.
"""
import numpy as np

from PIL import Image

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 64


def scene():
    grain = np.random.default_rng(3).integers(20, 90, (64, 64, 1)).repeat(3, axis=2).astype('u1')
    wall = basenodes.Shape(geometry=basenodes.Box(size=(40, 20, 0.1)), appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0, 0, 0), emissiveColor=(1, 1, 1), roughness=1.0, metallic=0.0,
                                  emissiveTexture=ImageDataTexture(image=Image.fromarray(grain, 'RGB')))))
    pane_material = basenodes.Material(diffuseColor=(1.0, 0.2, 0.1), emissiveColor=(1.0, 0.2, 0.1), transparency=0.5)
    pane = basenodes.Transform(translation=(-3.0, 0, 3.0), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(1.5, 3, 0.05)), appearance=basenodes.Appearance(material=pane_material))])
    return [basenodes.Viewpoint(position=(0, 0, 8)), basenodes.Transform(translation=(0, 0, -2), children=[wall]), pane], pane


def last_frame(**options):
    children, pane = scene()
    with scene_context(children, size=(SIZE, SIZE), **options) as context:
        for step in range(14):
            pane.translation = (-3.0 + 0.45 * step, 0, 3.0)
            image = drawn_image(context)
        pane.translation = (30.0, 0, 3.0)      # out of the frame
        image = drawn_image(context)
    return image.astype(float)


def red_excess(image):
    return float((image[20:44, 8:40, 0] - image[20:44, 8:40, 2]).mean())


def test_the_wall_where_the_pane_was_shows_no_red_a_frame_after_it_left():
    plain = last_frame()
    resolved = last_frame(quality={'temporalAA': 'taa'})
    # The pane crossed the middle rows from the left up to x of about +3 m; its path covers the columns 8 to 40.
    assert abs(red_excess(resolved) - red_excess(plain)) < 0.5
