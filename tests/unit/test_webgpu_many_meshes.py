"""A scene of many different meshes draws every one of them on the Vulkan device, static or not, textured or not."""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.pbrmesh import PBRMesh  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image  # noqa: E402 after the skip

#: Meshes a side of the grid, and the picture a side: a cell is 19 pixels and the cube in it 6 to 12.
SIDE = 10
SIZE = (240, 240)
#: The half side of mesh 0's cube and how much more each mesh's has.
HALF, GROWTH = 0.18, 0.002
HEIGHT = 8.0
FIELD_OF_VIEW = math.pi / 2


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def cube(half):
    """The 24 vertices and 12 triangles of a cube of half-side ``half``, with outward normals and texture coordinates."""
    positions, normals, texcoords, indices = [], [], [], []
    for axis in range(3):
        for sign in (-1.0, 1.0):
            normal = np.zeros(3)
            normal[axis] = sign
            across, along = np.roll(np.eye(3), -axis, axis=0)[1:]
            first = len(positions)
            for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                positions.append(half * (normal + u * across + v * along))
                normals.append(normal)
                texcoords.append(((u + 1) / 2, (v + 1) / 2))
            order = (0, 1, 2, 0, 2, 3) if sign > 0 else (0, 2, 1, 0, 3, 2)
            indices.extend(first + each for each in order)
    return (np.array(positions, np.float32), np.array(normals, np.float32), np.array(texcoords, np.float32),
            np.array(indices, np.uint32))


def colour_of(n):
    """A colour for mesh ``n`` that no other mesh of the grid has, and none is dark: each channel is one of 0.45, 0.7 or 1."""
    return tuple((0.45, 0.7, 1.0)[(n // 3 ** channel) % 3] for channel in range(3))


def grid(static, textured=()):
    """``SIDE * SIDE`` cubes, each a mesh of its own (different in size) and a material of its own, lit by emission alone.

    The cubes of the numbers in ``textured`` take their colour from a picture of one colour.
    """
    children = []
    for n in range(SIDE * SIDE):
        positions, normals, texcoords, indices = cube(HALF + GROWTH * n)
        mesh = PBRMesh(positions=positions, normals=normals, texcoords=texcoords, indices=indices)
        mesh.static = static
        colour = colour_of(n)
        material = PhysicalMaterial(baseColor=(0.0, 0.0, 0.0), emissiveColor=colour if n not in textured else (1.0, 1.0, 1.0),
                                    emissiveStrength=1.0, roughness=1.0, metallic=0.0)
        if n in textured:
            texels = [1, 1, 3, (int(colour[0] * 255) << 16) | (int(colour[1] * 255) << 8) | int(colour[2] * 255)]
            material.emissiveTexture = basenodes.PixelTexture(image=texels)
        placed = ((n % SIDE) - (SIDE - 1) / 2, 0.0, (n // SIDE) - (SIDE - 1) / 2)
        children.append(basenodes.Transform(
            translation=placed, children=[basenodes.Shape(geometry=mesh, appearance=basenodes.Appearance(material=material))]))
    # Above the grid looking down: the picture's right is +x and its bottom is +z.
    camera = basenodes.Viewpoint(position=(0.0, HEIGHT, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2), fieldOfView=FIELD_OF_VIEW)
    return [camera, *children]


def pixel_of(n):
    """The picture's column and row of the centre of mesh ``n``'s cube top."""
    x, z = (n % SIDE) - (SIDE - 1) / 2, (n // SIDE) - (SIDE - 1) / 2
    scale = 1.0 / (HEIGHT - HALF - GROWTH * n) / math.tan(FIELD_OF_VIEW / 2)
    return round(SIZE[0] * (0.5 + 0.5 * x * scale)), round(SIZE[1] * (0.5 + 0.5 * z * scale))


def missing(picture):
    """The numbers of the meshes whose cube is not in ``picture``: where the centre of its cell is dark."""
    absent = []
    for n in range(SIDE * SIDE):
        column, row = pixel_of(n)
        if picture[row - 1:row + 2, column - 1:column + 2].max() < 80:
            absent.append(n)
    return absent


@pytest.mark.parametrize('static', [False, True], ids=['dynamic', 'static'])
def test_every_mesh_of_a_scene_of_many_is_drawn(static):
    """A hundred meshes, each of its own size and material and a third of them textured, are all in the frame the pass has made them for."""
    with scene_context(grid(static, textured=range(0, SIDE * SIDE, 3)), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        picture = settled_image(context)
        assert missing(picture) == []
        assert not context.wantsMoreFrames()


@pytest.mark.parametrize('static', [False, True], ids=['dynamic', 'static'])
def test_the_frames_before_the_scene_is_prepared_draw_what_is_ready(monkeypatch, static):
    """The pass makes the statics of the shapes it has not drawn before a few to a frame (in the loading slices as in the frames after them); a picture taken after two frames has some of the meshes."""
    from OpenGLContext.passes import webgpupass

    for prefix in ('STATIC', 'LOADING'):
        monkeypatch.setattr(webgpupass, prefix + '_SECONDS', 0.0)
    monkeypatch.setattr(webgpupass, 'STATIC_FREE', 8)
    monkeypatch.setattr(webgpupass, 'LOADING_FREE', 8)
    with scene_context(grid(static), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        drawn_image(context)
        early = missing(drawn_image(context))
        assert 0 < len(early) < SIDE * SIDE
        assert context.shapesPreparing() > 0
        assert missing(settled_image(context)) == []
        planned = webgpu_pass(context).prepare(context)
        # A static shape is drawn from the pass's stored records, a moving one from a draw of the frame.
        assert len(planned.draws_of_shapes) + len(planned.stored_by_shape) == SIDE * SIDE


def test_a_settled_image_that_the_context_never_finishes_wanting_is_an_error(monkeypatch):
    from OpenGLContext.passes import webgpupass

    for prefix in ('STATIC', 'LOADING'):
        monkeypatch.setattr(webgpupass, prefix + '_SECONDS', 0.0)
    monkeypatch.setattr(webgpupass, 'STATIC_FREE', 2)
    monkeypatch.setattr(webgpupass, 'LOADING_FREE', 2)
    with scene_context(grid(False), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        with pytest.raises(AssertionError, match='still wanted frames after 3'):
            settled_image(context, limit=3)
