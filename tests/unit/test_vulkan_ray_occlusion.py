"""Ambient occlusion traced by ray query in the raster pass of an ``api='vulkan'`` context (``rayTracedOcclusion``).

A floor seen from above, lit by its surroundings alone, so what darkens it is
what stands between it and them.  The floor is dark: the correction gives a
bright surface back much of what is occluded, as light bounced within it.
"""
import logging
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.contextdefinition import ContextDefinition  # noqa: E402 after the skip
from OpenGLContext.passes import webgpurayocclusion  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, NavigationInfo, Shape, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable, webgpu_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (64, 64)
#: The middle of the floor.
MIDDLE = (32, 32)


def dark():
    return Appearance(material=PhysicalMaterial(baseColor=(0.2, 0.2, 0.2), metallic=0.0, roughness=0.9))


def block(at, size):
    return Transform(translation=at, children=[Shape(geometry=Box(size=size), appearance=dark())])


def scene(*things):
    return [
        Viewpoint(position=(0.0, 4.0, 0.0), orientation=(1.0, 0.0, 0.0, -math.pi / 2)),
        NavigationInfo(headlight=False),
        block((0.0, -0.1, 0.0), (20.0, 0.2, 20.0)),
        *things,
    ]


def lid(height=4.5):
    """A slab over the whole floor, above the camera and so out of its view."""
    return block((0.0, height, 0.0), (20.0, 0.2, 20.0))


@pytest.fixture(autouse=True)
def validating(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def opened(children, api='vulkan', **definition):
    reason = vulkan_unavailable(prefer='software') if api == 'vulkan' else webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    definition.setdefault('rayTracedOcclusion', True)
    definition.setdefault('ambientOcclusionRadius', 12.0)
    return scene_context(children, size=SIZE, api=api, software=True, ibl='analytic', **definition)


def settled(context, frames=8):
    if context.windowsystem.device.api == 'vulkan' and not context.windowsystem.device.ray_queries:
        pytest.skip('no ray queries')
    for _ in range(frames):
        picture = drawn_image(context)
    assert not list(getattr(context.windowsystem.device, 'messages', []))
    return picture.astype(float).mean(axis=2)


def drawn(children, api='vulkan', frames=8, **definition):
    """The brightness of the picture the scene settles to."""
    with opened(children, api, **definition) as context:
        return settled(context, frames)


def middle(picture):
    return picture[24:40, 24:40].mean()


def test_what_is_out_of_view_occludes():
    open_floor = middle(drawn(scene()))
    covered = middle(drawn(scene(lid())))
    assert covered < 0.75 * open_floor, (covered, open_floor)


def test_the_screen_space_search_alone_knows_nothing_of_it():
    open_floor = middle(drawn(scene(), rayTracedOcclusion=False, ambientOcclusion='gtao'))
    covered = middle(drawn(scene(lid()), rayTracedOcclusion=False, ambientOcclusion='gtao'))
    assert covered > 0.95 * open_floor, (covered, open_floor)


def test_an_open_floor_is_not_occluded_by_itself():
    plain = drawn(scene(), rayTracedOcclusion=False)
    traced = drawn(scene())
    assert np.abs(traced - plain).max() < 3.0, np.abs(traced - plain).max()


def test_nothing_past_the_radius_occludes():
    open_floor = middle(drawn(scene(), ambientOcclusionRadius=2.0))
    covered = middle(drawn(scene(lid()), ambientOcclusionRadius=2.0))
    assert covered > 0.97 * open_floor, (covered, open_floor)


def standing_block():
    """A block standing on the floor right of the middle, its side at column 46 of the picture."""
    return scene(block((1.0, 0.75, 0.0), (0.6, 1.5, 3.0)))


def test_the_floor_darkens_toward_what_stands_on_it():
    picture = drawn(standing_block(), ambientOcclusionRadius=1.5)
    beside, away = picture[28:36, 40].mean(), picture[28:36, 8].mean()
    assert beside < 0.85 * away, (beside, away)


@pytest.mark.parametrize('share', [1, 2])
def test_the_rays_of_a_frame_trace_a_pixel_of_the_half_size_target_by_the_share(monkeypatch, share):
    threads = []

    class Recording(webgpurayocclusion.ComputeScreenPass):
        def run(self, frame, outputs, *arguments, **keywords):
            across, down = keywords.get('threads') or (outputs[0].width, outputs[0].height)
            threads.append(across * down)
            return super().run(frame, outputs, *arguments, **keywords)

    monkeypatch.setattr(webgpurayocclusion, 'ComputeScreenPass', Recording)
    drawn(standing_block(), frames=3, rayTracedOcclusionShare=share)
    assert threads == [SIZE[0] // 2 * SIZE[1] // 2 // share] * 3


def test_half_the_pixels_traced_a_frame_settle_to_the_picture_of_all_of_them():
    every = drawn(standing_block(), frames=40, ambientOcclusionRadius=1.5, rayTracedOcclusionShare=1)
    half = drawn(standing_block(), frames=40, ambientOcclusionRadius=1.5, rayTracedOcclusionShare=2)
    assert every[28:36, 44].mean() < 0.85 * every[28:36, 8].mean()
    assert np.abs(half - every).mean() < 1.0, np.abs(half - every).mean()
    assert np.percentile(np.abs(half - every), 99) < 8.0, np.percentile(np.abs(half - every), 99)


def test_the_environment_sets_the_share_a_definition_starts_with(monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_RAY_OCCLUSION_SHARE', '2')
    assert ContextDefinition().rayTracedOcclusionShare == 2
    monkeypatch.delenv('OPENGLCONTEXT_RAY_OCCLUSION_SHARE')
    assert ContextDefinition().rayTracedOcclusionShare == 1


def test_a_settled_picture_has_little_grain():
    covered = drawn(scene(lid()), frames=40)[24:40, 24:40]
    assert covered.std() < 3.0, covered.std()


def test_the_occlusion_follows_what_moves():
    moved = lid()
    with opened(scene(moved)) as context:
        before = middle(settled(context))
        moved.translation = (60.0, 4.5, 0.0)
        after = middle(settled(context, 40))
    assert after > 1.25 * before, (before, after)


def test_switching_it_off_leaves_the_floor_as_the_environment_lights_it():
    with opened(scene(lid())) as context:
        before = middle(settled(context))
        context.contextDefinition.rayTracedOcclusion = False
        after = middle(settled(context))
    assert after > 1.25 * before, (before, after)


def test_traced_reflections_and_occlusion_are_drawn_together():
    covered = middle(drawn(scene(lid()), rayTracedReflections=True, rayTracedShadows=True))
    open_floor = middle(drawn(scene(), rayTracedReflections=True, rayTracedShadows=True))
    assert covered < 0.8 * open_floor, (covered, open_floor)


def test_a_device_with_no_ray_queries_draws_without_it_and_says_so_once(caplog):
    caplog.set_level(logging.INFO)
    open_floor = middle(drawn(scene(), api='webgpu'))
    covered = middle(drawn(scene(lid()), api='webgpu'))
    assert covered > 0.95 * open_floor, (covered, open_floor)
    assert caplog.text.count('rayTracedOcclusion is off') == 2


def walled_mirror():
    """A metal floor between walls at its sides and behind the camera: what it mirrors is the sky ahead, past the walls that hide much of its surroundings."""
    metal = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.15))
    return [
        Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))),
        NavigationInfo(headlight=False),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(20.0, 0.2, 20.0)), appearance=metal)]),
        block((-2.5, 3.0, 2.0), (0.2, 6.0, 12.0)),
        block((2.5, 3.0, 2.0), (0.2, 6.0, 12.0)),
        block((0.0, 3.0, 8.0), (5.0, 6.0, 0.2)),
    ]


def test_sky_a_traced_reflection_reaches_is_not_occluded_again():
    place = (slice(38, 46), slice(28, 36))
    mirrored = drawn(walled_mirror(), rayTracedReflections=True, rayTracedOcclusion=False)[place].mean()
    both = drawn(walled_mirror(), rayTracedReflections=True)[place].mean()
    alone = drawn(walled_mirror())[place].mean()
    assert alone < 0.9 * mirrored, (alone, mirrored)
    assert both > 0.97 * mirrored, (both, mirrored)
