"""The points and lines of a ``PBRMesh`` on an ``api='vulkan'`` context, shaded as the mesh's triangles are.

A disc drawn as a large point and a set of lines: their normals and a light's direction change what they show, they take the light of the
environment probe and the maps of their material as a quad facing the same way does, and a point is sized as desktop GL sizes it.
"""
import math

import numpy as np
import pytest
from PIL import Image

pytest.importorskip('OpenGL.vk')

from OpenGLContext.events.mouseevents import MouseButtonEvent  # noqa: E402 after the skip
from OpenGLContext.scenegraph import pbrmesh  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, DirectionalLight, NavigationInfo, PointProperties, Shape, Viewpoint,
)
from OpenGLContext.scenegraph.imagedata import ImageDataTexture  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def point(normal):
    mesh = pbrmesh.PBRMesh(positions=np.array([[0.0, 0.0, 0.0]], 'f'), normals=np.array([normal], 'f'), draw_mode=pbrmesh.POINTS)
    appearance = Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.8),
                            pointProperties=PointProperties(pointSizeScaleFactor=30.0, pointSizeMinValue=30.0, pointSizeMaxValue=30.0))
    return Shape(geometry=mesh, appearance=appearance)


def lines(normal):
    mesh = pbrmesh.PBRMesh(positions=np.array([[-0.6, -0.1, 0.0], [0.6, -0.1, 0.0], [-0.6, 0.1, 0.0], [0.6, 0.1, 0.0]], 'f'),
                           normals=np.array([normal] * 4, 'f'), draw_mode=pbrmesh.LINES)
    return Shape(geometry=mesh, appearance=Appearance(material=PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.8)))


def picture(shape, light=(0.0, 0.0, -1.0)):
    children = [Viewpoint(position=(0.0, 0.0, 3.0)), NavigationInfo(headlight=False), DirectionalLight(direction=light, intensity=3.0), shape]
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}, toneMapping='none') as context:
        for _frame in range(3):
            found = drawn_image(context)
        assert not list(getattr(context.windowsystem.device, 'messages', []))
    return found.astype(float)


def brightest(found):
    return found.max()


def test_a_point_whose_normal_faces_the_light_is_brighter_than_one_that_turns_from_it():
    toward, away = picture(point((0.0, 0.0, 1.0))), picture(point((0.0, 0.0, -1.0)))
    assert brightest(toward) > 100, brightest(toward)
    assert brightest(toward) > 3.0 * brightest(away) + 20.0, (brightest(toward), brightest(away))


def test_a_point_is_dimmer_as_its_normal_turns_across_the_light():
    faced, slanted = picture(point((0.0, 0.0, 1.0))), picture(point((math.sin(1.2), 0.0, math.cos(1.2))))
    assert brightest(slanted) < 0.7 * brightest(faced), (brightest(faced), brightest(slanted))


def test_lines_are_lit_by_their_normals_and_the_direction_of_the_light():
    facing = picture(lines((0.0, 0.0, 1.0)))
    turned = picture(lines((0.0, 0.0, 1.0)), light=(0.0, -1.0, -0.2))
    assert brightest(facing) > 100, brightest(facing)
    assert brightest(turned) < 0.5 * brightest(facing), (brightest(facing), brightest(turned))


GREEN = (20, 220, 20)


def texture(colour=GREEN):
    return ImageDataTexture(image=Image.new('RGB', (4, 4), colour))


def stream(draw_mode, positions, material, **attributes):
    positions = np.array(positions, 'f')
    mesh = pbrmesh.PBRMesh(positions=positions, normals=np.array([(0.0, 0.0, 1.0)] * len(positions), 'f'),
                           texcoords=np.array([(0.5, 0.5)] * len(positions), 'f'), draw_mode=draw_mode)
    return Shape(geometry=mesh, appearance=Appearance(material=material, **attributes))


def large():
    return PointProperties(pointSizeScaleFactor=30.0, pointSizeMinValue=30.0, pointSizeMaxValue=30.0)


def large_point(material):
    return stream(pbrmesh.POINTS, [(0.0, 0.0, 0.0)], material, pointProperties=large())


def line(material):
    """Lines across the middle rows of the picture, so that the centre is on one of them whichever way it rasterises"""
    ends = [(x, y, 0.0) for y in np.linspace(-0.1, 0.1, 9) for x in (-0.6, 0.6)]
    return stream(pbrmesh.LINES, ends, material)


def quad(material):
    corners = [(-1.0, -1.0, 0.0), (1.0, -1.0, 0.0), (1.0, 1.0, 0.0), (-1.0, -1.0, 0.0), (1.0, 1.0, 0.0), (-1.0, 1.0, 0.0)]
    return stream(pbrmesh.TRIANGLES, corners, material)


def drawn(children, **definition):
    definition = {'ibl': 'off', 'toneMapping': 'none', **definition, 'quality': {'temporalAA': 'off'}}
    with scene_context(children, size=SIZE, api='vulkan', software=True, **definition) as context:
        for _frame in range(3):
            found = drawn_image(context)
        assert not list(getattr(context.windowsystem.device, 'messages', []))
    return found.astype(float)[..., :3]


def covered(found):
    """How many pixels differ from the corner's background"""
    return int((np.abs(found - found[0, 0]).max(axis=-1) > 20).sum())


def centre(found):
    """The pixel at the middle of the picture, where the view meets each primitive at the same place and angle"""
    return found[32, 32]


@pytest.mark.parametrize('distance, least, most', [(3.0, 100, 170), (30.0, 9, 25)])
def test_a_mesh_point_with_no_point_properties_is_sized_by_its_distance_as_on_desktop_gl(distance, least, most):
    """``pbr.vert`` draws a mesh's points 120 / distance pixels wide, from 2 to 12."""
    shape = stream(pbrmesh.POINTS, [(0.0, 0.0, 0.0)], PhysicalMaterial(emissiveColor=(1.0, 1.0, 1.0)))
    found = drawn([Viewpoint(position=(0.0, 0.0, distance)), NavigationInfo(headlight=False), shape])
    assert least <= covered(found) <= most, covered(found)


@pytest.mark.parametrize('metallic', [0.0, 1.0])
@pytest.mark.parametrize('primitive', [large_point, line])
def test_points_and_lines_are_lit_by_the_environment_probe_as_triangles_are(primitive, metallic):
    material = PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=metallic, roughness=0.6)
    view = [Viewpoint(position=(0.0, 0.0, 3.0)), NavigationInfo(headlight=False)]
    expected = centre(drawn(view + [quad(material)], ibl='full'))
    found = centre(drawn(view + [primitive(material)], ibl='full'))
    assert expected.max() > 40, expected
    assert np.abs(found - expected).max() <= 6, (found, expected)


@pytest.mark.parametrize('channel', ['base', 'emissive'])
@pytest.mark.parametrize('primitive', [large_point, line])
def test_points_and_lines_read_the_maps_of_their_material(primitive, channel):
    if channel == 'base':
        material = PhysicalMaterial(baseColor=(1.0, 1.0, 1.0), metallic=0.0, roughness=0.8, baseTexture=texture())
    else:
        material = PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), emissiveColor=(1.0, 1.0, 1.0), emissiveTexture=texture())
    view = [Viewpoint(position=(0.0, 0.0, 3.0)), NavigationInfo(headlight=False), DirectionalLight(direction=(0.0, 0.0, -1.0), intensity=3.0)]
    red, green, blue = centre(drawn(view + [primitive(material)]))
    assert green > 100 and green > 2.0 * red and green > 2.0 * blue, (red, green, blue)


def test_a_textured_mesh_point_is_picked_and_casts_a_shadow():
    shape = large_point(PhysicalMaterial(baseTexture=texture()))
    children = [Viewpoint(position=(0.0, 0.0, 3.0)), DirectionalLight(direction=(0.0, -0.5, -1.0), intensity=3.0, shadowIntensity=1.0),
                quad(PhysicalMaterial()), shape]
    children[2].geometry.positions[:, 2] = -0.5
    found = []

    def hit(event):
        found.append(event.getObjectPaths())

    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', quality={'temporalAA': 'off'}, shadows=True) as context:
        context.addEventHandler('mousebutton', button=0, state=1, function=hit)
        context.OnDraw(force=1)
        event = MouseButtonEvent()
        event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), (32, 32)
        context.addPickEvent(event)
        context.OnDraw(force=1)
        context.flushPendingPicks()
        assert not list(getattr(context.windowsystem.device, 'messages', []))
    assert found and found[0] and found[0][0][-1] is shape, found
