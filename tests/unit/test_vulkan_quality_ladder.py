"""The quality ladder in the Vulkan pass (``quality.adapt``, ``passes/webgpuquality.py``): what a frame is drawn with as the GPU's time moves it.

The frames are drawn on the software Vulkan device, which has no fragment shading rate; the cases of the coarse rung are drawn on a GPU
and skipped where there is none.  The ladder's own decisions are in ``test_quality_ladder.py``.
"""
import contextlib
import logging

import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext import renderoptions  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import encoders as vulkan_encoders  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.passes import fogvolume, qualityladder, temporalaa, webgpuquality  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_light_scenes as scenes  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (128, 96)
#: Readings of a GPU far over the target take the ladder to its last rung within this many frames.
ENOUGH = 3 * qualityladder.DROP_AFTER
VARIABLES = tuple(webgpuquality.VARIABLES.values()) + ('OPENGLCONTEXT_QUALITY_ADAPT', 'OPENGLCONTEXT_QUALITY_TARGET_MS')


@pytest.fixture(autouse=True)
def unpinned(monkeypatch):
    """No variable of the shell names a setting the ladder changes."""
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    renderoptions.reset_env_cache()


@pytest.fixture
def hardware(monkeypatch):
    reason = vulkan_unavailable(prefer='hardware')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


@contextlib.contextmanager
def lit(software_device=True, **definition):
    """A context drawing a floor under many lamps, with traced shadows and reflections and the lights of each pixel sampled."""
    fields = dict(reflections={'method': 'rays'}, shadowing={'method': 'rays'}, quality={'temporalAA': 'off'}, lights={'sampleFrom': 24}, bloom=False)
    fields = merged(fields, definition)
    with scene_context(scenes.lit_floor(scenes.lamps(200, side=10.0, radius=5.0, intensity=1.5)), size=SIZE, api='vulkan',
                       software=software_device, ibl='off', **fields) as context:
        if not context.windowsystem.device.ray_queries:
            pytest.skip('the device traces no rays')
        yield context
        assert not context.windowsystem.device.messages


def draw(context, frames):
    for _ in range(frames):
        drawn_image(context)


@pytest.fixture
def readings(monkeypatch):
    """Readings of the test's own in place of the GPU timer's: ``readings(gpu, cpu)`` gives one of those milliseconds each frame."""
    def give(gpu, cpu=1.0, scale=lambda: 1.0):
        monkeypatch.setattr(webgpuquality.QualityPacer, 'reading',
                            lambda pacer: None if pacer.rung is None else webgpuquality.Reading(gpu, cpu, pacer.rung, scale()))
    return give


@pytest.fixture
def no_readings(monkeypatch):
    """The GPU timer's readings are left unread, so the ladder stays where a test puts it."""
    monkeypatch.setattr(webgpuquality.QualityPacer, 'reading', lambda pacer: None)


def used(monkeypatch):
    """The numbers each frame asked the pacer for, a dictionary a frame by the setting's name."""
    seen = []
    number = webgpuquality.QualityPacer.number
    asked = {}

    def noting(pacer, context, name):
        asked[name] = number(pacer, context, name)
        if name == 'reflections.rayShare':
            seen.append(dict(asked))
        return asked[name]

    monkeypatch.setattr(webgpuquality.QualityPacer, 'number', noting)
    return seen


def pipelines_made(device):
    """A list that each pipeline ``device`` makes from here is added to."""
    made = []

    def noting(make):
        def run(description):
            made.append(description)
            return make(description)

        return run

    for name in ('create_pipeline', 'create_compute_pipeline'):
        setattr(device, name, noting(getattr(device, name)))
    return made


class TestTheScaleJoinsTheLadder:
    """A ``taau`` frame of a context with ``quality.adapt`` on is drawn at a render scale that follows the GPU's time, as the last step of the ladder."""

    @staticmethod
    def scale(context):
        held = webgpu_pass(context)
        return held._temporal.driver.plan.effective_scale if held._temporal else 1.0

    def test_the_scale_drops_after_the_last_rung_with_no_dynamic_resolution_named(self, readings):
        with lit(quality={'adapt': 'ladder', 'temporalAA': 'taau'}) as context:
            readings(100.0, scale=lambda: self.scale(context))
            draw(context, 2)
            assert self.scale(context) == pytest.approx(1.0)
            draw(context, 4 * ENOUGH)
            assert context.renderStats.qualityRung == 'shared'
            assert self.scale(context) == pytest.approx(temporalaa.MIN_SCALE)

    def test_a_dynamic_resolution_the_application_turned_off_holds_the_scale(self, readings):
        with lit(quality={'adapt': 'settings', 'temporalAA': 'taau'}) as context:
            readings(100.0, scale=lambda: self.scale(context))
            draw(context, 4 * ENOUGH)
            assert context.renderStats.qualityRung == 'shared'
            assert self.scale(context) == pytest.approx(1.0)

    def test_a_frame_that_is_read_back_is_drawn_at_the_render_scale(self, readings, monkeypatch):
        readings(100.0)
        with lit(quality={'adapt': 'ladder', 'temporalAA': 'taau', 'renderScale': 0.75}) as context:
            monkeypatch.setattr(type(context), 'renderingForCapture', property(lambda self: True))
            draw(context, 4 * ENOUGH)
            assert context.renderStats.qualityRung is None
            assert self.scale(context) == pytest.approx(0.75)

    def test_a_context_without_the_ladder_holds_the_scale(self, readings):
        with lit(quality={'temporalAA': 'taau'}) as context:
            draw(context, 4 * ENOUGH)
            assert self.scale(context) == pytest.approx(1.0)


@contextlib.contextmanager
def glowing(**definition):
    """A context drawing a street lit by a neon strip, its shadows not traced."""
    fields = dict(quality={'adapt': 'ladder', 'temporalAA': 'off'}, lights={'emissive': True}, bloom=False)
    fields = merged(fields, definition)
    with scene_context(scenes.neon_street(), size=SIZE, api='vulkan', software=True, ibl='off', **fields) as context:
        yield context
        assert not context.windowsystem.device.messages


def merge_distances(monkeypatch):
    """The ``lights.mergeDistance`` each frame read from the pacer."""
    seen = []
    measure = webgpuquality.QualityPacer.measure

    def noting(pacer, context, name):
        found = measure(pacer, context, name)
        if name == 'lights.mergeDistance':
            seen.append(found)
        return found

    monkeypatch.setattr(webgpuquality.QualityPacer, 'measure', noting)
    return seen


@pytest.mark.usefixtures('software', 'built_at_once')
class TestTheLastRungMergesDistantLights:
    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_frame_with_lamps_and_no_traced_shadows_ends_on_it(self, readings, monkeypatch):
        seen = merge_distances(monkeypatch)
        readings(100.0)
        with glowing() as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'distant'
        assert seen[0] == 0.0 and seen[-1] == qualityladder.MERGE_DISTANCE

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_frame_with_traced_shadows_has_no_such_rung(self, readings):
        readings(100.0)
        with glowing(shadowing={'method': 'rays'}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'shared'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_scene_with_the_lamps_off_has_no_such_rung(self, readings):
        readings(100.0)
        with glowing(lights={'emissive': False}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'shared'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_distance_the_definition_names_is_left_alone(self, readings, monkeypatch):
        seen = merge_distances(monkeypatch)
        readings(100.0)
        with glowing(lights={'mergeDistance': 60.0}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'shared'
        assert set(seen) == {60.0}


def with_levels():
    """The street, and a box that is drawn as a coarser one past a few metres."""
    from OpenGLContext.scenegraph import lod  # noqa: PLC0415 kept with its use
    from OpenGLContext.scenegraph.basenodes import Box, Shape  # noqa: PLC0415 kept with its use

    levels = [Shape(geometry=Box(size=(size, size, size))) for size in (0.4, 0.5)]
    return [*scenes.neon_street(), lod.ScreenCoverageLOD(level=levels, screenCoverage=[0.5, 0.01], radius=0.5)]


@pytest.mark.usefixtures('software', 'built_at_once')
class TestTheLastRungDrawsCoarserLevels:
    def drawn(self, readings, monkeypatch, scene, **definition):
        shares = []
        measure = webgpuquality.QualityPacer.measure

        def noting(pacer, context, name):
            found = measure(pacer, context, name)
            if name == 'quality.levelDetail':
                shares.append(found)
            return found

        monkeypatch.setattr(webgpuquality.QualityPacer, 'measure', noting)
        readings(100.0)
        fields = dict(shadowing={'method': 'rays'}, quality={'adapt': 'ladder', 'temporalAA': 'off'}, bloom=False)
        fields = merged(fields, definition)
        with scene_context(scene, size=SIZE, api='vulkan', software=True, ibl='off', **fields) as context:
            draw(context, ENOUGH)
            return context.renderStats.qualityRung, shares

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_scene_with_level_of_detail_nodes_ends_on_it_with_traced_shadows(self, readings, monkeypatch):
        rung, shares = self.drawn(readings, monkeypatch, with_levels())
        assert rung == 'distant'
        assert shares[0] == 1.0 and shares[-1] == qualityladder.LEVEL_DETAIL

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_scene_without_them_has_no_such_rung(self, readings, monkeypatch):
        rung, _shares = self.drawn(readings, monkeypatch, scenes.neon_street())
        assert rung == 'shared'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_share_the_definition_names_is_left_alone(self, readings, monkeypatch):
        rung, shares = self.drawn(readings, monkeypatch, with_levels(), quality={'levelDetail': 0.8})
        assert rung == 'shared'
        assert set(shares) == {0.8}


@pytest.mark.usefixtures('software', 'built_at_once')
class TestWhetherItRuns:
    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_it_is_off_unless_asked_for(self, readings):
        readings(100.0)
        with lit() as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung is None

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_it_starts_at_full_quality(self, no_readings):
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, 2)
            assert context.renderStats.qualityRung == 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_environment_switches_it_on(self, monkeypatch, no_readings):
        monkeypatch.setenv('OPENGLCONTEXT_QUALITY_ADAPT', 'settings')
        renderoptions.reset_env_cache()
        with lit() as context:
            draw(context, 2)
            assert context.renderStats.qualityRung == 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_run_whose_frames_are_read_back_stays_at_full_quality(self, readings, monkeypatch):
        readings(100.0)
        seen = used(monkeypatch)
        with lit(quality={'adapt': 'ladder'}) as context:
            context.captureRun.capturing = True
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung is None
        assert seen[-1]['lights.sampleShare'] == 1 and seen[-1]['reflections.rayShare'] == 1

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_gpus_time_reaches_it(self, monkeypatch):
        found = []
        reading = webgpuquality.QualityPacer.reading

        def noting(pacer):
            answer = reading(pacer)
            if answer is not None:
                found.append(answer)
            return answer

        monkeypatch.setattr(webgpuquality.QualityPacer, 'reading', noting)
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, 12)
        assert found and all(each.gpu_milliseconds > 0.0 and each.cpu_milliseconds > 0.0 for each in found), found


@pytest.mark.usefixtures('software', 'built_at_once')
class TestWhatARungChanges:
    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_gpu_over_its_time_draws_with_the_cheaper_settings(self, readings, monkeypatch):
        readings(100.0)
        seen = used(monkeypatch)
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'shared'
        assert seen[0] == {'lights.sampleShare': 1, 'reflections.rayShare': 1, 'fog.haloLights': fogvolume.HALO_LIGHTS}
        assert seen[-1] == {'lights.sampleShare': 2, 'reflections.rayShare': 2, 'fog.haloLights': 4}

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_frame_the_cpu_makes_slowly_stays_at_full_quality(self, readings):
        readings(30.0, cpu=40.0)
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_setting_the_definition_names_is_left_alone(self, readings, monkeypatch):
        readings(100.0)
        seen = used(monkeypatch)
        with lit(quality={'adapt': 'ladder'}, lights={'sampleShare': 1}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'shared'
        assert seen[-1]['lights.sampleShare'] == 1 and seen[-1]['reflections.rayShare'] == 2

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_setting_the_shell_names_is_left_alone(self, readings, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_RAY_REFLECTION_SHARE', '1')
        renderoptions.reset_env_cache()
        readings(100.0)
        seen = used(monkeypatch)
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, ENOUGH)
        assert seen[-1]['lights.sampleShare'] == 2 and seen[-1]['reflections.rayShare'] == 1

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_with_every_setting_named_there_is_nothing_below_full(self, readings):
        readings(100.0)
        with lit(quality={'adapt': 'ladder', 'shadingRate': '1x1'}, lights={'sampleShare': 1, 'sampleNearest': False}, reflections={'rayShare': 1}, occlusion={'rayShare': 1}, fog={'haloLights': 8}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_change_of_rung_makes_no_pipeline(self, no_readings):
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, 4)
            made = pipelines_made(context.windowsystem.device)
            for name in ('shared', 'full', 'shared'):
                webgpu_pass(context).quality_ladder.governor.ladder.reset(name)
                draw(context, 3)
                assert context.renderStats.qualityRung == name
        assert not made, [getattr(each, 'label', each) for each in made]

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_application_names_the_frame_time(self, readings):
        readings(100.0)
        with lit(quality={'adapt': 'ladder'}) as context:
            webgpu_pass(context).quality_ladder.target_milliseconds = 200.0
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_definition_names_the_frame_time(self, readings):
        """A reading of 100 ms is under the 200 ms the definition names, so the ladder stays on ``full``; with the default it would go down."""
        readings(100.0)
        with lit(quality={'adapt': 'ladder', 'target': 200.0}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'full'
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung != 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_environment_names_the_frame_time(self, readings, monkeypatch):
        readings(100.0)
        monkeypatch.setenv('OPENGLCONTEXT_QUALITY_TARGET_MS', '200')
        renderoptions.reset_env_cache()
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung == 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_target_set_on_the_pass_outranks_the_definition(self, readings):
        readings(100.0)
        with lit(quality={'adapt': 'ladder', 'target': 200.0}) as context:
            webgpu_pass(context).quality_ladder.target_milliseconds = 5.0
            draw(context, ENOUGH)
            assert context.renderStats.qualityRung != 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_resolution_follows_the_ladders_frame_time(self, readings):
        """Dynamic resolution's own target is 15 ms: a reading of 10 ms is over the 5 the application names, and the scale drops."""
        with lit(quality={'adapt': 'ladder', 'temporalAA': 'taau', 'renderScale': 0.75}) as context:
            held = webgpu_pass(context)
            held.quality_ladder.target_milliseconds = 5.0
            readings(10.0, scale=lambda: held._temporal.driver.plan.effective_scale if held._temporal else 0.75)
            draw(context, 3 * ENOUGH)
            assert held._temporal.driver.plan.effective_scale < 0.75

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_new_device_keeps_the_frame_time_the_application_named(self, no_readings):
        with lit(quality={'adapt': 'ladder'}) as context:
            draw(context, 2)
            held = webgpu_pass(context)
            held.quality_ladder.target_milliseconds = 20.0
            held._forget(context.windowsystem.device)
            draw(context, 2)
            assert held.quality_ladder.target_milliseconds == 20.0
            assert context.renderStats.qualityRung == 'full'

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_resolution_gives_way_after_the_last_rung(self, readings):
        with lit(quality={'adapt': 'ladder', 'temporalAA': 'taau', 'renderScale': 0.75}) as context:
            def scale():
                return webgpu_pass(context)._temporal.driver.plan.effective_scale if webgpu_pass(context)._temporal else 0.75

            readings(100.0, scale=scale)
            draw(context, 2)
            assert scale() == pytest.approx(0.75)
            draw(context, 2 * ENOUGH)
            assert context.renderStats.qualityRung == 'shared'
            assert webgpu_pass(context)._temporal.driver.governed
            assert scale() < 0.75


@pytest.mark.usefixtures('software', 'built_at_once')
class TestADeviceThatShadesEveryPixel:
    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_its_ladder_has_no_coarse_rung_and_says_nothing_alarming(self, readings, caplog):
        readings(100.0)
        with caplog.at_level(logging.WARNING), lit(quality={'adapt': 'ladder'}) as context:
            assert not context.windowsystem.device.coarse_shading
            draw(context, ENOUGH)
            assert [each.name for each in webgpu_pass(context).quality_ladder.governor.ladder.rungs] == ['full', 'shared']
        assert not [each for each in caplog.records if 'shading' in each.getMessage()]

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_shading_rate_asked_of_it_is_said_once_and_every_pixel_shaded(self, caplog):
        with caplog.at_level(logging.INFO), lit(quality={'shadingRate': '2x1'}) as context:
            draw(context, 4)
        said = [each for each in caplog.records if 'quality.shadingRate' in each.getMessage()]
        assert len(said) == 1 and said[0].levelno == logging.INFO


@pytest.fixture
def rates(monkeypatch):
    """The shading rates the passes set, other than the 1 by 1 each starts with."""
    seen = []
    setting = vulkan_encoders._VulkanRenderEncoder.set_shading_rate

    def noting(encoder, width, height):
        if (width, height) != (1, 1):
            seen.append((width, height))
        setting(encoder, width, height)

    monkeypatch.setattr(vulkan_encoders._VulkanRenderEncoder, 'set_shading_rate', noting)
    return seen


@pytest.mark.usefixtures('hardware', 'built_at_once')
class TestTheCoarseRung:
    @staticmethod
    def coarse(context):
        if not context.windowsystem.device.coarse_shading:
            pytest.skip('the device has no fragment shading rate')

    def test_it_is_the_last_rung_and_shades_the_lit_surfaces_two_pixels_at_a_time(self, readings, rates):
        readings(100.0)
        with lit(software_device=False, quality={'adapt': 'ladder'}) as context:
            self.coarse(context)
            draw(context, 2)
            assert not rates
            draw(context, 2 * ENOUGH)
            assert context.renderStats.qualityRung == 'coarse'
        assert rates and set(rates) == {(2, 1)}

    def test_a_change_to_it_and_back_makes_no_pipeline(self, no_readings, rates):
        with lit(software_device=False, quality={'adapt': 'ladder'}) as context:
            self.coarse(context)
            draw(context, 4)
            made = pipelines_made(context.windowsystem.device)
            ladder = webgpu_pass(context).quality_ladder.governor.ladder
            ladder.reset('coarse')
            draw(context, 3)
            assert rates
            ladder.reset('full')
            del rates[:]
            draw(context, 3)
            assert not rates
        assert not made, [getattr(each, 'label', each) for each in made]

    def test_the_definition_asks_for_it_without_the_ladder(self, rates):
        with lit(software_device=False, quality={'shadingRate': '2x1'}) as context:
            self.coarse(context)
            draw(context, 3)
            assert context.renderStats.qualityRung is None
        assert rates and set(rates) == {(2, 1)}

    def test_the_picture_is_close_to_the_one_shaded_at_every_pixel(self):
        pictures = []
        for rate in ('1x1', '2x1'):
            with lit(software_device=False, quality={'shadingRate': rate}, lights={'sampleFrom': 0}) as context:
                self.coarse(context)
                draw(context, 3)
                pictures.append(drawn_image(context).astype(float))
        difference = abs(pictures[0] - pictures[1]).mean()
        assert 0.0 < difference < 3.0, difference
