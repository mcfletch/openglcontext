"""The same scene drawn on desktop GL and on OpenGL ES comes out the same.

Each scene is rendered by the engine in a desktop 3.3 core context and in an ES
context on the same device, and the two pictures are compared.  A difference is
either a defect in the ES path or a documented limit, listed in :data:`LIMITS`
with the reason.
"""

import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import GLUnavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = (96, 96)

#: Scenes whose pictures may differ, as (mean absolute difference, fraction of
#: pixels more than 8 apart), with the reason.  Everything else must match exactly.
LIMITS: dict = {}


def lit(geometry, colour=(0.8, 0.2, 0.1), **material):
    appearance = basenodes.Appearance(
        material=basenodes.Material(diffuseColor=colour, **material))
    return basenodes.Shape(appearance=appearance, geometry=geometry)


def sun():
    return basenodes.DirectionalLight(direction=(-1, -1, -1), intensity=1.0)


def box():
    return [sun(), lit(basenodes.Box(size=(2.5, 2.5, 2.5)))]


def sphere():
    return [sun(), lit(basenodes.Sphere(radius=1.8))]


def cone():
    return [sun(), lit(basenodes.Cone(bottomRadius=1.6, height=3.0))]


def cylinder():
    return [sun(), lit(basenodes.Cylinder(radius=1.5, height=3.0))]


def two_lights():
    return [
        sun(),
        basenodes.PointLight(location=(2, 2, 2), intensity=1.0, color=(0.2, 0.4, 1.0)),
        lit(basenodes.Sphere(radius=1.8), (0.9, 0.9, 0.9), specularColor=(1, 1, 1), shininess=0.6),
    ]


def transparency():
    return [
        sun(),
        lit(basenodes.Box(size=(3, 3, 3)), (0.1, 0.6, 0.2)),
        lit(basenodes.Sphere(radius=1.4), (0.9, 0.1, 0.1), transparency=0.5),
    ]


def textured():
    texture = basenodes.PixelTexture(
        image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    appearance = basenodes.Appearance(material=basenodes.Material(), texture=texture)
    return [sun(), basenodes.Shape(appearance=appearance,
                                   geometry=basenodes.Box(size=(2.5, 2.5, 2.5)))]


def vertex_colours():
    face = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (0, 2, 0)]),
        coordIndex=[0, 1, 2, -1],
        color=basenodes.Color(color=[(1, 0, 0), (0, 1, 0), (0, 0, 1)]),
        colorPerVertex=True, solid=False)
    return [basenodes.Shape(geometry=face)]


def lines():
    geometry = basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)]),
        coordIndex=[0, 1, 2, 3, 0, -1],
        color=basenodes.Color(color=[(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0)]),
        colorPerVertex=True)
    return [basenodes.Shape(geometry=geometry)]


def points():
    positions = [(x * 0.5 - 2, y * 0.5 - 2, 0) for x in range(9) for y in range(9)]
    geometry = basenodes.PointSet(
        coord=basenodes.Coordinate(point=positions),
        color=basenodes.Color(color=[(1.0, (i % 9) / 9.0, 0.2) for i in range(81)]))
    return [basenodes.Shape(geometry=geometry)]


def fog():
    return [
        sun(),
        basenodes.Fog(color=(0.6, 0.6, 0.7), fogType='LINEAR', visibilityRange=14),
        lit(basenodes.Box(size=(2.5, 2.5, 2.5))),
    ]


def spot():
    return [
        basenodes.SpotLight(location=(0, 4, 4), direction=(0, -1, -1), cutOffAngle=0.7,
                            beamWidth=0.4, intensity=1.5),
        lit(basenodes.Box(size=(5, 0.4, 5)), (0.7, 0.7, 0.7)),
    ]


def sky():
    return [
        basenodes.Background(
            skyColor=[(0.1, 0.2, 0.7), (0.8, 0.9, 1.0)], skyAngle=[1.4],
            groundColor=[(0.3, 0.2, 0.1), (0.1, 0.1, 0.1)], groundAngle=[1.4]),
        sun(), lit(basenodes.Sphere(radius=1.4)),
    ]


def shadows():
    ground = basenodes.Transform(translation=(0, -1.6, 0), children=[
        lit(basenodes.Box(size=(8, 0.2, 8)), (0.6, 0.6, 0.6))])
    return [
        basenodes.DirectionalLight(direction=(-0.4, -1, -0.5), intensity=1.4),
        ground, lit(basenodes.Sphere(radius=1.2)),
    ]


SCENES = {
    'textured': textured,
    'vertex colours': vertex_colours,
    'lines': lines,
    'points': points,
    'fog': fog,
    'spot light': spot,
    'background': sky,
    'shadows': shadows,
    'box': box,
    'sphere': sphere,
    'cone': cone,
    'cylinder': cylinder,
    'two lights': two_lights,
    'transparency': transparency,
}


def render(api, children, **definition):
    with scene_context(children, size=SIZE, api=api, **definition) as context:
        image = None
        for _ in range(4):
            image = drawn_image(context)
    return image.astype(int)


@pytest.mark.parametrize('name', sorted(SCENES))
def test_the_picture_matches_desktop_gl(name):
    try:
        desktop = render('gl', SCENES[name]())
        es = render('gles', SCENES[name]())
    except GLUnavailable as err:
        pytest.skip(str(err))
    assert desktop.any(), 'the desktop picture is empty: the scene draws nothing'
    assert es.any(), 'the ES picture is empty: the scene draws nothing on ES'
    difference = np.abs(desktop - es)
    mean = float(difference.mean())
    far = float((difference.max(axis=2) > 8).mean())
    allowed_mean, allowed_far = LIMITS.get(name, (0.0, 0.0))
    assert mean <= allowed_mean and far <= allowed_far, (
        '%s: mean difference %.4f, %.3f%% of pixels more than 8 apart'
        % (name, mean, 100.0 * far))
