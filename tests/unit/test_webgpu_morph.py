"""A mesh whose morph weights change is drawn as it is deformed (``PBRMesh.set_morph_weights``)."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.pbrmesh import PBRMesh  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def morphing_triangle():
    """A small triangle whose one morph target grows its top corner to the top of the view."""
    positions = np.array([(-1.0, -1.0, 0.0), (1.0, -1.0, 0.0), (0.0, -0.5, 0.0)], np.float32)
    target = np.array([(0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 3.5, 0.0)], np.float32)
    mesh = PBRMesh(positions=positions, normals=np.tile((0.0, 0.0, 1.0), (3, 1)).astype(np.float32),
                   indices=np.array([0, 1, 2], np.uint32), morph_targets=[{'positions': target}])
    return mesh, basenodes.Shape(geometry=mesh, appearance=basenodes.Appearance(
        material=PhysicalMaterial(baseColor=(0.9, 0.2, 0.1), roughness=0.9, metallic=0.0)))


def covered(picture):
    found = picture.astype(int)
    return int(((found[..., 0] > 60) & (found[..., 1] < 90)).sum())


def test_the_picture_follows_the_morph_weights():
    mesh, shape = morphing_triangle()
    with scene_context([scenes.sun(), shape], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            rest = covered(drawn_image(context))
        mesh.set_morph_weights([1.0])
        for _ in range(3):
            morphed = covered(drawn_image(context))
        mesh.set_morph_weights([0.0])
        for _ in range(3):
            back = covered(drawn_image(context))
    assert morphed > 2 * rest and back == pytest.approx(rest, rel=0.05)
