"""A context drawing with temporalAA='taa' (GL): the edge of a sphere is anti-aliased once the camera has stood still."""
import numpy as np
import pytest

from OpenGLContext.loaders.loader import Loader
from OpenGLContext.testing.scenes import drawn_image, scene_context

SPHERE = b"""<X3D version='4.0'><Scene><Shape><Appearance><Material emissiveColor='1 1 1'/></Appearance>
<Sphere radius='1.2'/></Shape></Scene></X3D>"""


def frames(count, **definition):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=(96, 96), **definition) as context:
        return [drawn_image(context).astype('d').mean(axis=2) for _ in range(count)]


def partial(image):
    """The pixels that are neither the background nor the sphere."""
    return int(((image > 12) & (image < 243)).sum())


def test_without_the_option_the_edge_is_a_hard_step():
    image = frames(1)[0]
    assert image[48, 48] > 240
    assert partial(image) < 40


def test_a_still_camera_converges_to_a_soft_edge_and_the_same_interior():
    plain = frames(1)[0]
    resolved = frames(16, quality={'temporalAA': 'taa'})[-1]
    assert resolved[48, 48] > 240
    assert partial(resolved) > partial(plain) + 20
    assert abs(resolved.mean() - plain.mean()) < 3.0


def test_every_frame_of_the_sequence_shows_the_sphere():
    for image in frames(6, quality={'temporalAA': 'taa'}):
        assert image[48, 48] > 240
        assert image[2, 2] < 12


def test_the_converged_image_changes_by_no_more_than_a_twelfth_of_its_range_between_frames():
    """Each frame is blended in at 1/16 of the compressed colour, so an edge pixel moves by about that much."""
    sequence = frames(24, quality={'temporalAA': 'taa'})
    change = np.abs(sequence[-1] - sequence[-2])
    assert change.max() <= 255 / 12
    assert change.mean() < 0.5
