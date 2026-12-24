"""A context drawing a floor and a wall with ambientOcclusion='gtao' (GL): the crease between them darkens."""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 96

#: How far the room is moved towards the camera: its crease is 6 m away, where the occlusion radius is many pixels.
NEARER = 10


def room():
    """A sandstone floor under a brick wall, lit by the environment alone."""
    stone = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.75, 0.62, 0.45), roughness=0.9))
    brick = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.55, 0.25, 0.18), roughness=0.8))
    floor = basenodes.Transform(translation=(0, -1.5, -3 + NEARER), children=[
        basenodes.Shape(appearance=stone, geometry=basenodes.Box(size=(8, 0.2, 8)))])
    wall = basenodes.Transform(translation=(0, 0, -6.5 + NEARER), children=[
        basenodes.Shape(appearance=brick, geometry=basenodes.Box(size=(8, 6, 0.2)))])
    return [floor, wall]


def frame(**definition):
    with scene_context(room(), size=(SIZE, SIZE), **definition) as context:
        return drawn_image(context).astype(int)


def test_the_crease_between_floor_and_wall_is_darker_with_occlusion_and_the_rest_is_not():
    plain = frame()
    occluded = frame(ambientOcclusion='gtao', ambientOcclusionRadius=1.0)
    difference = plain.mean(axis=2) - occluded.mean(axis=2)
    assert difference.max() > 6
    assert difference.min() > -3
    assert (np.abs(difference) <= 2).mean() > 0.7


def test_the_darkening_is_a_band_along_the_crease_and_not_scattered_over_the_image():
    plain = frame()
    occluded = frame(ambientOcclusion='gtao', ambientOcclusionRadius=1.0)
    changed = (plain.mean(axis=2) - occluded.mean(axis=2)) > 3
    rows = np.where(changed.any(axis=1))[0]
    assert len(rows) > 0
    assert rows.max() - rows.min() < SIZE // 3


def test_occlusion_with_temporal_anti_aliasing_converges_to_the_same_darkening():
    still = frame(ambientOcclusion='gtao', ambientOcclusionRadius=1.0)
    scene_frames = []
    with scene_context(room(), size=(SIZE, SIZE), ambientOcclusion='gtao', ambientOcclusionRadius=1.0,
                       temporalAA='taa') as context:
        for _ in range(12):
            scene_frames.append(drawn_image(context).astype(int))
    assert abs(scene_frames[-1].mean() - still.mean()) < 4.0
