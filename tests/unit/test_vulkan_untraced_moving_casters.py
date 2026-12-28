"""The shadow maps of a frame with no shadows traced, where something that casts moves.

A map that sees none of what moves is drawn from what it was drawn from, as in a traced frame; a map that sees it is drawn again.
"""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available():
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)


def with_a_mover(at):
    """The spot light's scene, and a ball a long way outside the spot's cone (or inside it where ``at`` says) that a test moves."""
    mover = basenodes.Transform(translation=at, children=[scenes.lit(basenodes.Sphere(radius=0.5))])
    return [*scenes.spot_shadow(), mover], mover


def frames(children, reuse, mover, steps):
    """The depth passes and the picture of each of ``steps`` offsets of ``mover``, after three settling frames."""
    made = []
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', shadowCascades=2, shadowing={'method': 'maps'}, quality={'temporalAA': 'off'},
                       bloom=False) as context:
        drawn_image(context)
        context._webgpuPass.shadows.memory.reuse = reuse
        for _ in range(3):
            drawn_image(context)
        for offset in steps:
            mover.translation = offset
            picture = drawn_image(context).astype(int)
            made.append((context._webgpuPass.shadow_passes_drawn, picture))
    return made


def test_a_caster_that_moves_outside_a_spot_lights_cone_keeps_the_map():
    children, mover = with_a_mover((40.0, 0.5, 40.0))
    passes = [count for count, _picture in frames(children, True, mover, [(40.0 + step, 0.5, 40.0) for step in (1.0, 2.0, 3.0, 4.0)])]
    # the first step takes the ball out of the columns of casters that stand still, which are made again
    assert passes[1:] == [0, 0, 0]


def test_a_caster_that_moves_inside_the_cone_draws_the_map_again():
    children, mover = with_a_mover((1.0, 0.5, 0.0))
    passes = [count for count, _picture in frames(children, True, mover, [(1.0 + step, 0.5, 0.0) for step in (0.2, 0.4, 0.6)])]
    assert all(count > 0 for count in passes), passes


def test_the_pictures_of_the_kept_maps_are_the_pictures_of_maps_drawn_every_frame():
    steps = [(40.0 + step, 0.5, 40.0) for step in (1.0, 2.0)] + [(1.0 + step, 0.5, 0.0) for step in (0.3, 0.6)]
    children, mover = with_a_mover((40.0, 0.5, 40.0))
    kept = frames(children, True, mover, steps)
    children, mover = with_a_mover((40.0, 0.5, 40.0))
    drawn = frames(children, False, mover, steps)
    for (_a, one), (_b, other) in zip(kept, drawn, strict=True):
        assert np.abs(one - other).max() == 0
