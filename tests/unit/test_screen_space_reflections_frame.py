"""A context drawing a polished metal floor in front of a red wall with screenSpaceReflections on (GL)."""
import numpy as np

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.scenes import drawn_image, scene_context

SIZE = 96


def room():
    """A polished steel floor under a red-brick wall, lit by the environment alone."""
    steel = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.92), metallic=1.0, roughness=0.05))
    brick = basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.75, 0.12, 0.08), roughness=0.9))
    floor = basenodes.Transform(translation=(0, -1.5, -3), children=[
        basenodes.Shape(appearance=steel, geometry=basenodes.Box(size=(12, 0.2, 12)))])
    wall = basenodes.Transform(translation=(0, 0, -6.5), children=[
        basenodes.Shape(appearance=brick, geometry=basenodes.Box(size=(12, 8, 0.2)))])
    return [floor, wall]


def frames(count, **definition):
    with scene_context(room(), size=(SIZE, SIZE), **definition) as context:
        return [drawn_image(context).astype(int) for _ in range(count)]


def redness(image):
    lower = image[SIZE // 2 + 6:]
    return float((lower[..., 0] - lower[..., 2]).mean())


def test_the_wall_is_reflected_in_the_floor_once_there_is_a_frame_to_trace_in():
    plain = frames(1)[0]
    traced = frames(5, screenSpaceReflections=True)
    assert redness(traced[-1]) > redness(plain) + 4


def test_the_first_frame_has_nothing_to_trace_in_and_draws_as_without_the_option():
    plain = frames(1)[0]
    first = frames(1, screenSpaceReflections=True)[0]
    assert np.abs(plain - first).max() <= 3


def test_a_rougher_floor_than_the_limit_is_not_reflected():
    plain = frames(1)[0]
    traced = frames(5, screenSpaceReflections=True, ssrMaxRoughness=0.01)
    assert abs(redness(traced[-1]) - redness(plain)) < 1.5


def test_reflections_with_temporal_anti_aliasing_and_occlusion_draw():
    sequence = frames(8, screenSpaceReflections=True, temporalAA='taa', ambientOcclusion='gtao')
    assert redness(sequence[-1]) > redness(frames(1)[0]) + 3
    assert np.isfinite(sequence[-1]).all()


def test_reflections_and_occlusion_under_temporal_upscaling_draw_at_the_windows_size():
    sequence = frames(8, screenSpaceReflections=True, ambientOcclusion='gtao', temporalAA='taau', renderScale=0.5)
    assert sequence[-1].shape == (SIZE, SIZE, 3)
    assert redness(sequence[-1]) > redness(frames(1)[0]) + 2
    assert np.isfinite(sequence[-1]).all()
