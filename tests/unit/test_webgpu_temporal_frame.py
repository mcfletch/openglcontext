"""A context drawing with temporalAA on WebGPU: the edge of a sphere is anti-aliased once the camera has stood still, and a window
resolved from half its size is as close to the picture drawn at twice the size as the GL one (``test_taau_quality.py``, same bounds).
"""
import logging

import numpy as np
import pytest

from OpenGLContext.events.mouseevents import MouseButtonEvent
from OpenGLContext.loaders.loader import Loader
from OpenGLContext.scenegraph import basenodes
from tests.unit import webgpu_scenes as scenes
from OpenGLContext.passes.webgputemporal import WebGPUResolve
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_taau_quality import (
    CONVERGED, SCALED, SIZE, bilinear, checkered_floor, error, far_from_edges, psnr, slanted_edge, to_display, to_linear,
)
from OpenGLContext.rendersettings import merged

SPHERE = b"""<X3D version='4.0'><Scene><Shape><Appearance><Material emissiveColor='1 1 1'/></Appearance>
<Sphere radius='1.2'/></Shape></Scene></X3D>"""


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def frames(count, **definition):
    scene = Loader.loads(SPHERE, 'sphere.x3d')
    with scene_context(scene, size=(96, 96), api='webgpu', ibl='off', **definition) as context:
        return [drawn_image(context).astype('d').mean(axis=2) for _ in range(count)]


def partial(image):
    """The pixels that are neither the background nor the sphere."""
    return int(((image > 12) & (image < 243)).sum())


class TestTemporalAA:
    def test_without_the_option_the_edge_is_a_hard_step(self):
        image = frames(1)[0]
        assert image[48, 48] > 240
        assert partial(image) < 40

    def test_a_still_camera_converges_to_a_soft_edge_and_the_same_interior(self):
        plain = frames(1)[0]
        resolved = frames(16, quality={'temporalAA': 'taa'})[-1]
        assert resolved[48, 48] > 240
        assert partial(resolved) > partial(plain) + 20
        assert abs(resolved.mean() - plain.mean()) < 3.0

    def test_every_frame_of_the_sequence_shows_the_sphere(self):
        for image in frames(6, quality={'temporalAA': 'taa'}):
            assert image[48, 48] > 240
            assert image[2, 2] < 12

    def test_the_converged_image_changes_by_no_more_than_a_twelfth_of_its_range_between_frames(self):
        sequence = frames(24, quality={'temporalAA': 'taa'})
        change = np.abs(sequence[-1] - sequence[-2])
        assert change.max() <= 255 / 12
        assert change.mean() < 0.5

    def test_the_window_is_the_size_of_the_option_off_frame(self):
        assert frames(2, quality={'temporalAA': 'taau', 'renderScale': 0.5})[-1].shape == (96, 96)

    def test_a_still_camera_asks_for_frames_until_the_history_is_as_long_as_it_gets(self):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(96, 96), api='webgpu', ibl='off', quality={'temporalAA': 'taa'}) as context:
            drawn_image(context)
            first = context.framesToConverge()
            for _ in range(20):
                drawn_image(context)
            assert first > 0
            assert context.framesToConverge() == 0

    def test_a_frame_with_no_option_asks_for_none(self):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(96, 96), api='webgpu', ibl='off') as context:
            drawn_image(context)
            assert context.framesToConverge() == 0


def drawn(children, size, count, move=None, **definition):
    """The last of ``count`` frames of ``children``, grey levels; ``move(platform, frame)`` places the camera each."""
    with scene_context(children, size=(size, size), api='webgpu', ibl='off', **definition) as context:
        platform = context.getViewPlatform()
        for number in range(count):
            if move is not None:
                move(platform, number)
            image = drawn_image(context)
    return image.astype(float).mean(axis=2)


def reference(children, move=None, count=2):
    """The scene at twice the size, averaged down to ``SIZE`` in linear light."""
    big = drawn(children, SIZE * 2, count, move)
    return to_display(to_linear(big).reshape(SIZE, 2, SIZE, 2).mean(axis=(1, 3)))


@pytest.fixture(scope='module')
def edge_figures():
    if api_unavailable('webgpu'):
        pytest.skip('no WebGPU device')
    truth = reference(slanted_edge())
    resolved = drawn(slanted_edge(), SIZE, CONVERGED, **SCALED)
    native = drawn(slanted_edge(), SIZE, 2)
    small = drawn(slanted_edge(), SIZE // 2, 2)
    return {'resolved': error(resolved, truth), 'native': error(native, truth),
            'upscaled': error(bilinear(small, SIZE), truth), 'psnr': psnr(resolved, truth),
            'native psnr': psnr(native, truth)}


class TestAStillSlantedEdge:
    def test_the_converged_edge_is_closer_to_the_reference_than_one_sample_a_pixel(self, edge_figures):
        assert edge_figures['resolved'] < 0.6 * edge_figures['native']

    def test_the_converged_edge_is_within_a_level_and_a_quarter_of_the_reference(self, edge_figures):
        assert edge_figures['resolved'] < 1.1

    def test_the_converged_edge_is_closer_than_a_bilinear_upscale_of_one_half_size_frame(self, edge_figures):
        assert edge_figures['resolved'] < 0.3 * edge_figures['upscaled']

    def test_the_converged_edge_is_over_30_decibels_from_the_reference(self, edge_figures):
        assert edge_figures['psnr'] > 30.0
        assert edge_figures['psnr'] > edge_figures['native psnr'] + 5.0


@pytest.fixture(scope='module')
def texture_figures():
    if api_unavailable('webgpu'):
        pytest.skip('no WebGPU device')
    truth = reference(checkered_floor())
    sharpened = drawn(checkered_floor(), SIZE, CONVERGED, **SCALED)
    unsharpened = drawn(checkered_floor(), SIZE, CONVERGED, **merged({'quality': {'textureLodBias': 1.0}}, SCALED))
    native = drawn(checkered_floor(), SIZE, 2)
    small = drawn(checkered_floor(), SIZE // 2, 2)
    return {'resolved': error(sharpened, truth), 'unbiased': error(unsharpened, truth),
            'native': error(native, truth), 'upscaled': error(bilinear(small, SIZE), truth)}


class TestAStillHighContrastTexture:
    def test_the_converged_texture_is_within_a_quarter_of_one_sample_a_pixel_from_the_reference(self, texture_figures):
        """Measured on llvmpipe: 7.74 against 6.62. The texture's cells are two texels, so the error is that of a moire pattern."""
        assert texture_figures['resolved'] <= 1.25 * texture_figures['native']

    def test_the_converged_texture_is_closer_than_a_bilinear_upscale_of_one_half_size_frame(self, texture_figures):
        assert texture_figures['resolved'] < 0.5 * texture_figures['upscaled']

    def test_the_mip_bias_halves_the_error(self, texture_figures):
        assert texture_figures['unbiased'] > 1.5 * texture_figures['resolved']


class TestAMovingCamera:
    FRAMES = 14

    def at(self, per_frame):
        def move(platform, frame):
            platform.position = (per_frame * frame, 0.0, 8.0)
        return move

    @pytest.mark.parametrize('per_frame', [0.1, 0.2, 0.4], ids=['1.4px', '2.9px', '5.8px'])
    def test_the_history_follows_the_camera_and_leaves_no_trail(self, per_frame):
        children = slanted_edge()[1:]
        last = per_frame * (self.FRAMES - 1)

        def final_pose(platform, _frame):
            platform.position = (last, 0.0, 8.0)
        truth = reference(children, final_pose)
        resolved = drawn(children, SIZE, self.FRAMES, self.at(per_frame), **SCALED)
        small = drawn(children, SIZE // 2, self.FRAMES, self.at(per_frame))
        gap = np.abs(resolved - truth)
        assert int((gap[far_from_edges(truth, 3)] > 30).sum()) == 0
        assert error(resolved, truth) < 0.95 * error(bilinear(small, SIZE), truth)


def click(context, point=(48, 48)):
    event = MouseButtonEvent()
    event.button, event.state, event.modifiers, event.pickPoint = 0, 1, (0, 0, 0), point
    context.addPickEvent(event)


class TestWhereTheOptionDoesNotApply:
    def test_a_frame_with_a_pointer_event_is_drawn_without_it_and_says_so_once(self, caplog):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(96, 96), api='webgpu', ibl='off', quality={'temporalAA': 'taa'}) as context:
            context.addEventHandler('mousebutton', button=0, state=1, function=lambda event: None)
            with caplog.at_level(logging.INFO, logger='OpenGLContext.passes.webgpupass'):
                drawn_image(context)
                before = context.framesToConverge()
                for _ in range(2):
                    click(context)
                    image = drawn_image(context)
                    context.flushPendingPicks()
                    assert context.framesToConverge() == 0
                    assert partial(image.astype('d').mean(axis=2)) < 40
        assert before > 0
        assert len([r for r in caplog.records if 'pointer events' in r.getMessage()]) == 1


class TestWhenTheOptionStops:
    def test_the_targets_and_the_history_are_given_back_when_the_option_is_switched_off(self):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(96, 96), api='webgpu', ibl='off', quality={'temporalAA': 'taau', 'renderScale': 0.5}) as context:
            for _ in range(3):
                drawn_image(context)
            held = context._webgpuPass._temporal
            assert held._scene is not None and held._resolve.size == (96, 96)
            context.contextDefinition.quality.temporalAA = 'off'
            image = drawn_image(context).astype('d').mean(axis=2)
            assert held._scene is None and held._resolve.size is None
        assert image[48, 48] > 240
        assert partial(image) < 40

    def test_a_resolve_that_fails_is_tried_once_and_the_frame_is_drawn_as_it_was(self, check_failing_layer):
        scene = Loader.loads(SPHERE, 'sphere.x3d')
        with scene_context(scene, size=(96, 96), api='webgpu', ibl='off', quality={'temporalAA': 'taa'}) as context:
            drawn_image(context)
            run = check_failing_layer(lambda: drawn_image(context), WebGPUResolve, 'resolve', context=context)
            image = drawn_image(context).astype('d').mean(axis=2)
            assert run.drawn == 10
            assert context.framesToConverge() == 0
        assert image[48, 48] > 240
        assert image[2, 2] < 12


COMBINATIONS = [
    pytest.param({'bloom': True}, id='bloom'),
    pytest.param({'shadows': True, 'shadowCascades': 2}, id='shadows'),
    pytest.param({'ibl': 'full'}, id='image-based-light'),
    pytest.param({'orderIndependentTransparency': True}, id='order-independent-transparency'),
    pytest.param({'transmission': 'full'}, id='transmission'),
]


@pytest.mark.usefixtures('built_at_once')
class TestWithTheOtherFrameOptions:
    """A resolved frame is the frame the option being off draws, to within what the jitter and the history change.

    The scene is made whole in the first frame, which is the one frame the option-off picture is.
    """

    def lit(self, **definition):
        count = definition.pop('count', 1)
        with scene_context(scenes.sphere() + [scenes.lit(basenodes.Box(size=(6, 0.2, 6)), (0.4, 0.4, 0.4))], size=(96, 96), api='webgpu',
                           **{'ibl': 'off', **definition}) as context:
            context.getViewPlatform().position = (0, 1, 5)
            for _ in range(count):
                image = drawn_image(context)
        return image.astype('d')

    @pytest.mark.parametrize('options', COMBINATIONS)
    @pytest.mark.parametrize('mode', [{'quality': {'temporalAA': 'taa'}}, {'quality': {'temporalAA': 'taau', 'renderScale': 0.667}}], ids=['taa', 'taau'])
    def test_the_picture_is_the_picture_the_option_being_off_draws(self, options, mode):
        plain = self.lit(**options)
        resolved = self.lit(count=24, **options, **mode)
        assert abs(resolved.mean() - plain.mean()) < 1.0
        assert np.abs(resolved - plain).mean() < 2.0
