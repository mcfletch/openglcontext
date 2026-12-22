"""A mesh whose tangents lie along its normals, on an ``api='vulkan'`` context.

A tangent along the normal has no part across it to take a direction from.  The coat's normal map and the anisotropy direction fall back
to what a mesh with no tangents is drawn with.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.pbrmesh import PBRMesh  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def quad(tangent, **fields):
    """A square facing the eye whose vertices have normal (0, 0, 1) and the tangent ``tangent`` (None for no tangents)."""
    positions = np.array([(-2, -2, 0), (2, -2, 0), (2, 2, 0), (-2, 2, 0)], 'f')
    normals = np.tile(np.array([0, 0, 1], 'f'), (4, 1))
    texcoords = np.array([(0, 0), (1, 0), (1, 1), (0, 1)], 'f')
    extra = {} if tangent is None else {'tangents': np.tile(np.array(tangent, 'f'), (4, 1))}
    mesh = PBRMesh(positions=positions, normals=normals, texcoords=texcoords, indices=np.array([0, 1, 2, 0, 2, 3], 'uint32'), solid=False, **extra)
    material = basenodes.PhysicalMaterial(baseColor=(0.8, 0.5, 0.3), roughness=0.4, **fields)
    return [scenes.sun(), basenodes.Shape(appearance=basenodes.Appearance(material=material), geometry=mesh)]


def middle(children):
    with scene_context(children, size=(48, 48), api='vulkan', software=True, ibl='analytic') as context:
        for _ in range(3):
            picture = drawn_image(context)
        assert not list(getattr(context.windowsystem.device, 'messages', []))
    return picture.astype(float)[16:32, 16:32]


@pytest.mark.parametrize('fields', [
    pytest.param({'clearcoat': 1.0, 'clearcoatNormalTexture': scenes.bumps()}, id='coat normal map'),
    pytest.param({'metallic': 1.0, 'anisotropyStrength': 0.8}, id='anisotropy'),
])
def test_a_tangent_along_the_normal_is_drawn_as_a_mesh_with_no_tangents_is(fields):
    degenerate = middle(quad((0.0, 0.0, 1.0, 1.0), **fields))
    plain = middle(quad(None, **fields))
    assert np.abs(degenerate - plain).max() < 2.0, (degenerate.mean(), plain.mean())
