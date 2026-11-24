"""Order-independent transparency on WebGPU: the runs, the composite, and how the pass plans a frame."""

import numpy as np
import pytest

from OpenGLContext.passes import webgpuoit as oit
from OpenGLContext.render.device import TextureFormat, TextureUsage
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes
from tests.unit.test_rhi_webgpu import webgpu_unavailable


class TestRuns:
    def test_no_draws_make_no_runs(self):
        assert oit.runs_of([]) == []

    def test_equal_flags_make_one_run(self):
        assert oit.runs_of([True, True, True]) == [(True, 0, 3)]

    def test_a_draw_that_blends_in_order_splits_the_weighted_ones_about_it(self):
        assert oit.runs_of([True, False, True, True]) == [(True, 0, 1), (False, 1, 2), (True, 2, 4)]

    def test_runs_cover_every_draw_once(self):
        flags = [True, True, False, False, False, True, False]
        runs = oit.runs_of(flags)
        assert [index for _w, first, end in runs for index in range(first, end)] == list(range(len(flags)))
        assert all(len({flags[i] for i in range(first, end)}) == 1 for _w, first, end in runs)


@pytest.fixture(scope='module')
def device():
    from OpenGLContext.renderapi.webgpu import device as webgpudevice

    reason = webgpu_unavailable()
    if reason:
        pytest.skip(reason)
    made = webgpudevice.WebGPUDevice.create(prefer='software')
    yield made
    made.close()


class TestTheComposite:
    def composed(self, device, accumulated, weights, base=(0.0, 0.0, 1.0, 1.0), format_=TextureFormat.RGBA16_FLOAT):
        targets = oit.Targets(device, 2, 2)
        targets.accumulated.write(np.full((2, 2, 4), accumulated, np.float16))
        targets.weights.write(np.full((2, 2, 1), weights, np.float16))
        color = device.create_texture(2, 2, format_, TextureUsage.RENDER | TextureUsage.COPY_SRC | TextureUsage.COPY_DST)
        color.write(np.full((2, 2, 4), base, np.float16 if format_ == TextureFormat.RGBA16_FLOAT else np.uint8))
        frame = device.begin_frame()
        targets.compose(frame, color)
        device.submit(frame)
        return device.read_texture(color)[0, 0]

    def test_a_pixel_nothing_covered_keeps_the_frame(self, device):
        got = self.composed(device, (0.0, 0.0, 0.0, 1.0), 0.0)
        assert got.tolist() == [0.0, 0.0, 1.0, 1.0]

    def test_one_surface_is_laid_over_the_frame_as_a_plain_blend_is(self, device):
        # colour (1, 0.5, 0) at opacity 0.25 and weight 8: the targets hold c a w and 1 - a, and a w
        got = self.composed(device, (1 * 0.25 * 8, 0.5 * 0.25 * 8, 0.0, 0.75), 0.25 * 8)
        assert got[:3] == pytest.approx([0.25 * 1.0, 0.25 * 0.5, 0.75], abs=2e-3)

    def test_two_surfaces_are_weighted_by_what_each_adds(self, device):
        # red a=0.5 w=1 and blue a=0.5 w=3: the colour is (0.5 * 1 * red + 0.5 * 3 * blue) / (0.5 + 1.5), covered 0.75
        accumulated = (0.5 * 1.0, 0.0, 0.5 * 3.0, 0.25)
        got = self.composed(device, accumulated, 0.5 + 1.5, base=(0.0, 0.0, 0.0, 1.0))
        assert got[:3] == pytest.approx([0.75 * 0.25, 0.0, 0.75 * 0.75], abs=2e-3)
        assert got[3] == pytest.approx(1.0)

    def test_the_composite_is_laid_over_a_frame_of_eight_bit_channels_too(self, device):
        got = self.composed(device, (1 * 0.5 * 4, 0, 0, 0.5), 0.5 * 4, base=(0, 0, 255, 255), format_=TextureFormat.RGBA8_UNORM)
        assert got.tolist()[:2] == [128, 0] and got[2] in (127, 128) and got[3] == 255

    def test_a_pipeline_is_made_once_for_each_colour_format(self, device):
        targets = oit.Targets(device, 2, 2)
        assert targets.pipeline(TextureFormat.RGBA8_UNORM) is targets.pipeline(TextureFormat.RGBA8_UNORM)
        assert targets.pipeline(TextureFormat.RGBA8_UNORM) is not targets.pipeline(TextureFormat.RGBA16_FLOAT)


@pytest.fixture(autouse=True)
def webgpu_is_available(request):
    if 'device' in request.fixturenames:
        return
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


class TestPlanningAFrame:
    def planned(self, children, **definition):
        with scene_context(children, size=(32, 32), api='webgpu', ibl='off', transmission='full', **definition) as context:
            drawn_image(context)
            pass_ = context._webgpuPass
            return pass_.prepare(context)

    def kinds(self, planned):
        return [step.kind for step in planned.steps]

    def test_a_frame_with_nothing_transparent_is_one_colour_pass(self):
        assert self.kinds(self.planned(scenes.box())) == ['colour']

    def test_transparent_surfaces_are_one_weighted_pass_where_the_definition_has_it_on(self):
        planned = self.planned(scenes.overlapping_veils(), orderIndependentTransparency=True)
        assert self.kinds(planned) == ['colour', 'weighted']
        assert [d.weighted for d in planned.steps[1].draws] == [True, True, True]

    def test_they_are_blended_in_order_where_it_is_off(self):
        planned = self.planned(scenes.overlapping_veils(), orderIndependentTransparency=False)
        assert self.kinds(planned) == ['colour']
        assert not any(d.weighted for d in planned.draws)

    def test_text_between_two_surfaces_splits_the_weighted_pass(self):
        planned = self.planned(scenes.veils_and_text(), orderIndependentTransparency=True)
        assert self.kinds(planned) == ['colour', 'weighted', 'colour', 'weighted']

    def test_a_shape_the_pass_does_not_draw_weighted_blends_in_order(self, monkeypatch):
        from OpenGLContext.scenegraph.shape import Shape

        monkeypatch.setattr(Shape, 'drawsWeighted', lambda self: False)
        planned = self.planned(scenes.overlapping_veils(), orderIndependentTransparency=True)
        assert self.kinds(planned) == ['colour']

    def test_glass_that_refracts_is_drawn_before_the_weighted_surfaces(self):
        planned = self.planned(scenes.veils_and_glass(), orderIndependentTransparency=True)
        assert self.kinds(planned) == ['colour', 'backdrop', 'colour', 'weighted']

    def test_blended_surfaces_are_ordered_by_where_their_origins_are(self):
        planned = self.planned(scenes.overlapping_veils(), orderIndependentTransparency=False)
        depths = [d.depth for d in planned.draws]
        assert depths == sorted(depths) and len(depths) == 3

    def test_the_targets_are_kept_while_the_frame_is_the_same_size(self):
        with scene_context(scenes.overlapping_veils(), size=(32, 32), api='webgpu', ibl='off',
                           orderIndependentTransparency=True) as context:
            drawn_image(context)
            held = context._webgpuPass._oit
            assert held is not None and held.size == (32, 32)
            drawn_image(context)
            assert context._webgpuPass._oit is held

    def test_surfaces_of_equal_opacity_look_the_same_in_whichever_order_they_are_drawn(self):
        def picture(children):
            with scene_context(children, size=(48, 48), api='webgpu', ibl='off',
                               orderIndependentTransparency=True) as context:
                return drawn_image(context).astype(int)

        one, other = picture(scenes.overlapping_veils()), picture(scenes.overlapping_veils_in_another_order())
        assert np.abs(one - other).max() <= 1

    def test_surfaces_blended_in_order_are_drawn_farthest_first_whatever_the_order_of_the_scene(self):
        def picture(children):
            with scene_context(children, size=(48, 48), api='webgpu', ibl='off',
                               orderIndependentTransparency=False) as context:
                return drawn_image(context).astype(int)

        assert (picture(scenes.overlapping_veils()) == picture(scenes.overlapping_veils_in_another_order())).all()
