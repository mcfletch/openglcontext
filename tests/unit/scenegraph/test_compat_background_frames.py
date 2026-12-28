"""A background drawn by the compatibility pass shows in every frame, not only the first.

The fixed-function draws of a frame set depth testing and face culling through the
compatibility verbs, behind the pipeline state cache. The background of the next
frame is drawn with depth testing off; with a cache that still described the state
before those verbs, it asks for no change, the depth test stays on, and a background
drawn at the far plane fails against the cleared depth buffer.
"""
import pytest
from PIL import Image

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing import glcontext
from OpenGLContext.testing.scenes import drawn_image, scene_context

SKY = (200, 120, 40)


def _side():
    texture = basenodes.ImageTexture()
    texture.setImage(Image.new('RGB', (4, 4), SKY))
    return texture


def _scene():
    sides = {name: _side() for name in ('front', 'back', 'left', 'right', 'top', 'bottom')}
    return [
        basenodes.Shape(
            geometry=basenodes.Box(size=(0.5, 0.5, 0.5)),
            appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(1, 0, 0)))),
        basenodes.CubeBackground(**sides),
    ]


def test_every_frame_of_a_compatibility_context_draws_the_cube_background():
    reason = glcontext.profile_unavailable('compatibility')
    if reason:
        pytest.skip(reason)
    with scene_context(_scene(), size=(64, 64),
                       environment={'OPENGLCONTEXT_PROFILE': 'compatibility'}) as context:
        context.OnDraw(force=1)
        corners = []
        for _ in range(3):
            image = drawn_image(context).astype(int)
            corners.append(tuple(image[2, 2]))
    assert all(max(abs(c - s) for c, s in zip(corner, SKY)) <= 3 for corner in corners), corners
