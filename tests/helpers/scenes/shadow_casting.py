"""Shadows of lines and points, and the lights that get a shadow map."""

from OpenGLContext.scenegraph import basenodes
from tests.helpers.scenes.basic import SCENES, lit


def shadow_ground(*casters, light=None):
    """A floor under ``casters``, seen from above and lit by a sun whose shadow map is coarse enough to show a line's."""
    floor = basenodes.Transform(translation=(0, -1.5, 0), children=[lit(basenodes.Box(size=(9, 0.2, 9)), (0.7, 0.7, 0.7))])
    camera = basenodes.Viewpoint(position=(0, 6, 6), orientation=(1, 0, 0, -0.78), fieldOfView=1.0)
    sun_light = light or basenodes.DirectionalLight(direction=(0, -1, 0), intensity=1.5, shadowMapResolution=128)
    return [camera, sun_light, floor, *casters]


def glowing_shape(geometry, cast=True):
    shape = basenodes.Shape(appearance=basenodes.Appearance(material=basenodes.Material(emissiveColor=(1, 1, 0))),
                            geometry=geometry)
    shape.castShadow = cast
    return shape


def shadow_of_a_line():
    return shadow_ground(glowing_shape(basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2, 0, -1), (2, 0, -1), (2, 0, 1), (-2, 0, 1), (-2, 0, -1)]),
        coordIndex=[0, 1, 2, 3, 4, -1])))


def shadow_of_points():
    return shadow_ground(glowing_shape(basenodes.PointSet(
        coord=basenodes.Coordinate(point=[(x * 0.4, 0.0, z * 0.4) for x in range(-5, 6) for z in range(-3, 4)]))))


def line_that_does_not_cast():
    return shadow_ground(glowing_shape(basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-2, 0, 0), (2, 0, 0)]), coordIndex=[0, 1, -1]), cast=False))


def moved_lines_and_a_sphere():
    """A line of a shape moved by its transform, beside a sphere: lines and triangles in one map."""
    line = basenodes.Transform(translation=(1.5, 0.2, -1.0), children=[glowing_shape(basenodes.IndexedLineSet(
        coord=basenodes.Coordinate(point=[(-1, 0, 0), (1, 0, 0), (1, 1, 0)]), coordIndex=[0, 1, 2, -1]))])
    ball = basenodes.Transform(translation=(-1.5, 0, 0), children=[lit(basenodes.Sphere(radius=0.8), (0.8, 0.3, 0.2))])
    return shadow_ground(line, ball)


def lights_out_of_view():
    """Five point lights that cast shadows, the first three beside the view where they reach nothing in it.

    A light whose range (``effectiveRange``) does not reach into the view's frustum does not take one of the four shadow maps."""
    def lamp(x, y, z, colour):
        return basenodes.PointLight(location=(x, y, z), intensity=4.0, color=colour,
                                    attenuation=(1.0, 0.0, 0.3), shadowMapResolution=256)

    away = [lamp(90, 0, 0, (1, 0, 0)), lamp(-90, 0, 0, (0, 1, 0)), lamp(0, 90, 0, (0, 0, 1))]
    near = [lamp(2, 2, 3, (1.0, 0.9, 0.7)), lamp(-2, 2, 3, (0.5, 0.7, 1.0))]
    ball = lit(basenodes.Sphere(radius=0.9), (0.8, 0.8, 0.8))
    floor = basenodes.Transform(translation=(0, -1.0, 0), children=[lit(basenodes.Box(size=(8, 0.2, 8)), (0.7, 0.7, 0.7))])
    return [basenodes.Viewpoint(position=(0, 1, 7), fieldOfView=1.0), *away, *near, ball, floor]


SHADOW_STREAM_SCENES = {
    'the shadow of a line': shadow_of_a_line,
    'the shadow of points': shadow_of_points,
    'a line that casts no shadow': line_that_does_not_cast,
    'shadows of a line and a sphere': moved_lines_and_a_sphere,
    'lights outside the view take no shadow map': lights_out_of_view,
}
SCENES.update(SHADOW_STREAM_SCENES)
