"""A context drawing a polished metal floor in front of a red wall with reflections.method='screen' (GL)."""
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


def room_without_an_environment():
    """:func:`room` lit by one directional light, for a context with ``ibl='off'``."""
    return room() + [basenodes.DirectionalLight(direction=(0, -0.4, -1), intensity=2.0)]


def varnished_room():
    """:func:`room` with a floor that is rough beneath a smooth clear coat."""
    scene = room()
    material = scene[0].children[0].appearance.material
    material.metallic, material.roughness, material.baseColor = 0.0, 1.0, (0.2, 0.2, 0.2)
    material.clearcoat, material.clearcoatRoughness = 1.0, 0.05
    return scene


def redness(image):
    lower = image[SIZE // 2 + 6:]
    return float((lower[..., 0] - lower[..., 2]).mean())


def test_the_wall_is_reflected_in_the_floor_once_there_is_a_frame_to_trace_in():
    plain = frames(1)[0]
    traced = frames(5, reflections={'method': 'screen'})
    assert redness(traced[-1]) > redness(plain) + 4


def test_a_scene_with_no_environment_reflects_the_wall_too():
    with scene_context(room_without_an_environment(), size=(SIZE, SIZE), ibl='off') as context:
        plain = drawn_image(context).astype(int)
    with scene_context(room_without_an_environment(), size=(SIZE, SIZE), ibl='off', reflections={'method': 'screen'}) as context:
        traced = [drawn_image(context).astype(int) for _ in range(5)][-1]
    assert redness(traced) > redness(plain) + 4


def test_a_smooth_clear_coat_over_a_rough_floor_reflects_the_wall():
    with scene_context(varnished_room(), size=(SIZE, SIZE)) as context:
        plain = drawn_image(context).astype(int)
    with scene_context(varnished_room(), size=(SIZE, SIZE), reflections={'method': 'screen'}) as context:
        traced = [drawn_image(context).astype(int) for _ in range(5)][-1]
    assert redness(traced) > redness(plain) + 2


def test_the_first_frame_has_nothing_to_trace_in_and_draws_as_without_the_option():
    plain = frames(1)[0]
    first = frames(1, reflections={'method': 'screen'})[0]
    assert np.abs(plain - first).max() <= 3


def test_a_rougher_floor_than_the_limit_is_not_reflected():
    plain = frames(1)[0]
    traced = frames(5, reflections={'method': 'screen', 'maxRoughness': 0.01})
    assert abs(redness(traced[-1]) - redness(plain)) < 1.5


def test_reflections_with_temporal_anti_aliasing_and_occlusion_draw():
    sequence = frames(8, reflections={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taa'})
    assert redness(sequence[-1]) > redness(frames(1)[0]) + 3
    assert np.isfinite(sequence[-1]).all()


def test_reflections_and_occlusion_under_temporal_upscaling_draw_at_the_windows_size():
    sequence = frames(8, reflections={'method': 'screen'}, occlusion={'method': 'screen'}, quality={'temporalAA': 'taau', 'renderScale': 0.5})
    assert sequence[-1].shape == (SIZE, SIZE, 3)
    assert redness(sequence[-1]) > redness(frames(1)[0]) + 2
    assert np.isfinite(sequence[-1]).all()
