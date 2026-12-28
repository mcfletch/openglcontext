"""Backgrounds."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import lit, sun


SIDES = ('right', 'left', 'top', 'bottom', 'front', 'back')


def side_picture(index, alpha=False):
    """A side's image: a colour of its own, a white corner at the top left and a black one at the bottom right.

    With ``alpha`` the right half of the picture is half transparent.
    """
    import numpy as np
    from PIL import Image

    base = [(220, 60, 60), (60, 200, 80), (70, 90, 230), (230, 200, 60), (200, 70, 200), (60, 210, 210)][index]
    rows = np.zeros((8, 8, 4), np.uint8)
    rows[...] = (*base, 255)
    rows[:3, :3] = (255, 255, 255, 255)
    rows[6:, 6:] = (0, 0, 0, 255)
    if alpha:
        rows[:, 4:, 3] = 110
    picture = Image.fromarray(rows, 'RGBA')
    picture.info['url'] = 'memory:webgpu-parity-side-%d-%d' % (index, alpha)
    return picture


def looking_about():
    """A wide view turned to see the front and the right side of a background, and a little of the top."""
    return basenodes.Viewpoint(position=(0, 0, 0), orientation=(0.3, 1, 0, -0.7), fieldOfView=1.9)


def cube_background(sides=SIDES, alpha=False, **sky):
    background = basenodes.Background(**sky)
    for index, name in enumerate(SIDES):
        if name in sides:
            getattr(background, name).setImage(side_picture(index, alpha))
    return background


def cube_sides():
    return [looking_about(), cube_background(skyColor=[(0.1, 0.1, 0.3), (0.6, 0.7, 0.9)], skyAngle=[1.5]),
            sun(), lit(basenodes.Sphere(radius=0.4))]


def cube_sides_part_transparent():
    return [looking_about(), cube_background(('front', 'right', 'top'), alpha=True,
                                             skyColor=[(0.9, 0.4, 0.1), (0.2, 0.2, 0.8)], skyAngle=[1.2],
                                             groundColor=[(0.1, 0.3, 0.1)], groundAngle=[]),
            sun(), lit(basenodes.Sphere(radius=0.4))]


def cube_sides_without_a_sky():
    return [looking_about(), cube_background(('front', 'left', 'top', 'back'))]


def texture_background():
    from OpenGLContext.scenegraph.imagetexture import ImageTexture

    def image(index):
        texture = ImageTexture()
        texture.setImage(side_picture(index))
        return texture

    pixels = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    return [looking_about(),
            basenodes.TextureBackground(skyColor=[(0.0, 0.0, 0.4), (0.5, 0.7, 1.0)], skyAngle=[1.5],
                                        frontTexture=image(4), rightTexture=image(0), topTexture=image(2),
                                        leftTexture=pixels),
            sun(), lit(basenodes.Sphere(radius=0.4))]


def cube_map_background():
    background = basenodes.CubeBackground(faceLayout='CUBEMAP')
    for index, name in enumerate(SIDES):
        getattr(background, name).setImage(side_picture(index))
    return [looking_about(), background]


def transparent_background():
    return [basenodes.Background(skyColor=[(0.9, 0.3, 0.1), (0.1, 0.2, 0.9)], skyAngle=[1.57], transparency=0.5),
            sun(), lit(basenodes.Sphere(radius=1.4))]


def fully_transparent_background():
    return [basenodes.Background(skyColor=[(0.9, 0.3, 0.1)], transparency=1.0), sun(),
            lit(basenodes.Sphere(radius=1.4))]


def panorama(height=16, width=32):
    """Linear radiance: a bright sun in a blue sky over dark ground, with a bar of colour at the horizon."""
    import numpy as np

    rows = np.zeros((height, width, 3), np.float32)
    rows[:height // 2] = (0.2, 0.4, 1.2)
    rows[height // 2:] = (0.05, 0.08, 0.04)
    rows[height // 2 - 1:height // 2 + 1] = (1.5, 0.6, 0.2)
    rows[2:5, 6:10] = (30.0, 28.0, 20.0)
    rows[:, 20] = (0.0, 2.0, 0.0)
    return rows


def hdr_background(exposure=1.0):
    from OpenGLContext.scenegraph.hdrbackground import HDRBackground

    return [basenodes.Viewpoint(position=(0, 0, 4), orientation=(0, 1, 0, -0.4), fieldOfView=1.7),
            HDRBackground(image=panorama(), exposure=exposure), sun(), lit(basenodes.Sphere(radius=0.6))]


def hdr_background_exposed():
    return hdr_background(2.5)
