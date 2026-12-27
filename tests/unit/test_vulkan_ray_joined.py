"""Meshes traced as the parts of one structure (``OPENGLCONTEXT_RAY_JOIN``) look as they do traced one by one.

Each scene has two meshes with one transform and different materials, which the ray scene joins: the picture is drawn with the join and
without it, and a ray that read the material of the wrong part would change it.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext import renderoptions  # noqa: E402 after the skip
from OpenGLContext.render.device import JoinedRayGeometry  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, Shape, Transform, UnlitMaterial, Viewpoint,
)
from OpenGLContext.scenegraph.pbrmesh import PBRMesh  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (64, 64)
FRAMES = 8
#: The frames a joined scene is given to place its parts: the ray scene is built beside the frames, and a machine busy with other work builds it later.
MOST_FRAMES = 200


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def drawn(monkeypatch, children, join, **definition):
    """The picture the scene settles to, and the number of parts of each joined placement of its still meshes."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_RAY_JOIN', '1' if join else '0')
    renderoptions.reset_env_cache()
    definition.setdefault('ibl', 'off')
    with scene_context(children, size=SIZE, api='vulkan', software=True, **definition) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        # Meshes are joined with those that arrive in the same frame. A captured run prepares every shape in its first frame, where
        # a frame otherwise has a slice of time to prepare them in and a busy machine spreads them over several.
        context.captureRun.capturing = True
        parts: list[int] = []
        for frame in range(MOST_FRAMES):
            picture = drawn_image(context)
            block = context._webgpuPass._ray_scene.made._placed_block
            parts = [len(each.geometry.parts) for each in (block.placements if block else ()) if isinstance(each.geometry, JoinedRayGeometry)]
            if frame + 1 >= FRAMES and (parts or not join):
                break
        assert not list(getattr(device, 'messages', []))
    return picture.astype(float), parts


def quad(corners, appearance):
    """A two-sided quad as a still mesh of the kind a loaded world has, which the pass holds from frame to frame."""
    points = np.array(corners, np.float32)
    normal = np.cross(points[1] - points[0], points[3] - points[0])
    mesh = PBRMesh(positions=points, normals=np.tile(normal / np.linalg.norm(normal), (4, 1)).astype(np.float32),
                   texcoords=np.array([(0, 0), (1, 0), (1, 1), (0, 1)], np.float32), indices=np.array([0, 1, 2, 0, 2, 3], np.uint32),
                   solid=False, unique=True)
    mesh.static = True
    return Shape(geometry=mesh, appearance=appearance)


def panel(x, colour):
    """An upright panel two units wide high behind the mirror floor, above the top of the view."""
    return quad([(x - 1, 5, -4), (x + 1, 5, -4), (x + 1, 7, -4), (x - 1, 7, -4)], Appearance(material=UnlitMaterial(emissiveColor=colour)))


def mirrored_panels():
    floor = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.04))
    return [Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))), NavigationInfo(headlight=False),
            Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(20.0, 0.2, 20.0)), appearance=floor)]),
            panel(-1.5, (1.0, 0.0, 0.0)), panel(1.5, (0.0, 1.0, 0.0))]


def test_a_reflection_shows_each_part_in_its_own_material(monkeypatch):
    apart, none = drawn(monkeypatch, mirrored_panels(), False, reflections={'method': 'rays'})
    together, parts = drawn(monkeypatch, mirrored_panels(), True, reflections={'method': 'rays'})
    assert none == [] and parts == [2]
    floor = together[36:50]
    reds = (floor[..., 0] > 100) & (floor[..., 1] < 60)
    greens = (floor[..., 1] > 100) & (floor[..., 0] < 60)
    assert reds[:, :32].sum() > 10 and greens[:, 32:].sum() > 10
    assert np.abs(together - apart).mean() < 0.5


def card(z, opaque_left):
    """A horizontal card 2 units over the floor, from z-1 to z+1, whose texture keeps its left half or its right."""
    rows = np.zeros((16, 16, 4), np.uint8)
    rows[..., :3] = (40, 160, 40)
    rows[:, slice(0, 8) if opaque_left else slice(8, 16), 3] = 255
    appearance = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=0.0, roughness=0.9, baseTexture=scenes.picture_texture(rows)),
                            alphaMode='MASK', alphaCutoff=0.5)
    return quad([(-1, 2, z - 1), (1, 2, z - 1), (1, 2, z + 1), (-1, 2, z + 1)], appearance)


def shaded_floor():
    floor = Transform(translation=(0.0, -0.1, 0.0), children=[scenes.lit(Box(size=(14.0, 0.2, 14.0)), (0.8, 0.8, 0.8))])
    return [Viewpoint(position=(-3.0, 8.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)), NavigationInfo(headlight=False),
            DirectionalLight(direction=(-1.0, -1.0, 0.0), intensity=2.0), floor, card(-1.2, True), card(1.2, False)]


def test_each_part_casts_the_shadow_its_own_picture_cuts_out(monkeypatch):
    apart, _none = drawn(monkeypatch, shaded_floor(), False, shadowing={'method': 'rays'})
    together, parts = drawn(monkeypatch, shaded_floor(), True, shadowing={'method': 'rays'})
    assert 2 in parts
    assert np.abs(together - apart).mean() < 0.5
    assert (np.abs(together - apart) > 40).mean() < 0.01


def test_bounce_light_takes_the_colour_of_the_part_it_met(monkeypatch):
    walls = [quad([(-4, 0, -2), (0, 0, -2), (0, 4, -2), (-4, 4, -2)], Appearance(material=UnlitMaterial(emissiveColor=(1.0, 0.0, 0.0)))),
             quad([(0, 0, -2), (4, 0, -2), (4, 4, -2), (0, 4, -2)], Appearance(material=UnlitMaterial(emissiveColor=(0.0, 1.0, 0.0))))]
    floor = Transform(translation=(0.0, -0.1, 0.0), children=[scenes.lit(Box(size=(14.0, 0.2, 14.0)), (0.8, 0.8, 0.8))])
    children = [Viewpoint(position=(0.0, 3.0, 5.0), orientation=(1.0, 0.0, 0.0, -math.radians(30.0))), NavigationInfo(headlight=False), floor, *walls]
    apart, _none = drawn(monkeypatch, children, False, gi={'method': 'rays'})
    together, parts = drawn(monkeypatch, children, True, gi={'method': 'rays'})
    assert 2 in parts
    assert np.abs(together - apart).mean() < 1.5
