"""The selection of the lights that shade each 2 by 2 pixels (``passes/webgpulightselect.py``, ``shaders/slang/light_select.slang``).

The arithmetic of the records and of the frame block's light word needs no device; the pictures are drawn on the software Vulkan device with
traced shadows, which is where the pass runs: a view with a prepass whose tiles list more lights than ``sampleLightsFrom``.
"""
import re
from pathlib import Path

import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import webgpulightselect, webgpulights, webgpuscene

SLANG = Path(webgpulightselect.__file__).parents[1] / 'shaders' / 'slang'


class TestRecordArithmetic:
    def test_a_view_has_a_block_for_each_two_by_two_pixels(self):
        assert webgpulightselect.blocks_of((1920, 1080)) == (960, 540)

    def test_a_view_of_odd_size_has_a_block_for_the_odd_pixel(self):
        assert webgpulightselect.blocks_of((5, 3)) == (3, 2)

    def test_a_view_of_one_pixel_has_one_block(self):
        assert webgpulightselect.blocks_of((1, 1)) == (1, 1)

    def test_a_records_first_word_follows_the_rows_before_it(self):
        assert webgpulightselect.record_offset(3, 2, 10) == 23 * webgpulightselect.RECORD_WORDS

    def test_the_constants_are_the_shaders(self):
        select = (SLANG / '_light_select.slang').read_text()
        records = (SLANG / '_select_records.slang').read_text()
        assert int(re.search(r'#define SELECT_TOP (\d+)', select).group(1)) == webgpulightselect.SELECT_TOP
        assert int(re.search(r'#define SELECT_PICKS (\d+)', select).group(1)) == webgpulightselect.SELECT_PICKS
        assert int(re.search(r'RECORD_WORDS = (\d+)u', records).group(1)) == webgpulightselect.RECORD_WORDS

    def test_a_record_holds_every_word_the_pass_writes(self):
        """The last word of the sampled shadow pass's share is inside the record."""
        top, picks = webgpulightselect.SELECT_TOP, webgpulightselect.SELECT_PICKS
        sampled_at = top + 2 * picks + 4 * 4
        assert sampled_at + 11 <= webgpulightselect.RECORD_WORDS


class TestFrameBlock:
    def block(self):
        return webgpuscene.pack_frame(np.eye(4), [], (0.0, 0.0, 0.0), 1.0, 0, False)

    def info(self, block):
        offset = webgpuscene.LIGHT_INFO_OFFSET
        return np.frombuffer(block[offset:offset + 16], dtype=np.uint32)

    def test_the_light_word_holds_the_frames_number_and_the_length_selected_from(self):
        told = webgpuscene.with_light_info(self.block(), 5, 7, 20, seed=0x123456, select_from=24)
        first, base, width, word = self.info(told)
        assert (first, base, width) == (5, 7, 20)
        assert word & 0xFFFFFF == 0x123456 and word >> 24 == 24

    def test_a_frame_number_past_24_bits_wraps_and_leaves_the_length_alone(self):
        told = webgpuscene.with_light_info(self.block(), 0, seed=(1 << 24) + 9, select_from=3)
        word = int(self.info(told)[3])
        assert word & 0xFFFFFF == 9 and word >> 24 == 3

    def test_a_length_past_255_is_the_most_a_word_holds(self):
        told = webgpuscene.with_light_info(self.block(), 0, select_from=1000)
        assert int(self.info(told)[3]) >> 24 == 255

    def test_a_block_of_no_selection_has_a_zero_word(self):
        assert int(self.info(webgpuscene.with_light_info(self.block(), 0))[3]) == 0


class TestWhichViewsSelect:
    def lights(self, count, select_from, side=40.0):
        """``count`` lights over the view, each reaching all of it."""
        rows = np.zeros((count, webgpulights.ROW_FLOATS), dtype=np.float32)
        rows[:, webgpulights.KIND] = 2.0
        rows[:, webgpulights.INTENSITY] = 1.0
        rows[:, webgpulights.COLOUR] = 1.0
        rows[:, webgpulights.POSITION] = (0.0, 0.0, -5.0)
        rows[:, webgpulights.ATTENUATION] = (0.0, 0.0, 1.0)
        rows[:, webgpulights.FLOOR] = 1.0
        rows[:, webgpulights.RANGE] = side
        clip = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, -1.0, -1.0], [0.0, 0.0, -1.0, 0.0]])
        return webgpulights.view_lights(rows, clip, (0.0, 0.0, 128.0, 128.0), select_from=select_from)

    def test_the_longest_tile_list_is_what_selects(self):
        view = self.lights(30, 24)
        assert view.tiles is not None and view.tiles.longest == 30 and view.selects

    def test_a_view_whose_lists_are_no_longer_than_the_limit_does_not(self):
        assert not self.lights(24, 24).selects

    def test_a_limit_of_zero_never_selects(self):
        assert not self.lights(60, 0).selects

    def test_a_view_with_no_tile_lists_does_not(self):
        assert not self.lights(5, 1).selects

    def test_the_definition_names_the_limit(self):
        assert ContextDefinition().sampleLightsFrom == webgpulights.SELECT_FROM
        assert ContextDefinition(sampleLightsFrom=0).sampleLightsFrom == 0
        assert renderoptions.number(ContextDefinition(sampleLightsFrom=40), 'sampleLightsFrom', 24) == 40.0


pytest.importorskip('OpenGL.vk')

from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_light_scenes as scenes  # noqa: E402 after the skip

SIZE = (128, 96)


@pytest.fixture
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def frames(children, count, skip=8, size=SIZE, **definition):
    """``count`` frames drawn after ``skip``, as floats."""
    pictures = []
    fields = dict(temporalAA='off', rayTracedShadows=True, bloom=False)
    fields.update(definition)
    with scene_context(children, size=size, api='vulkan', software=True, ibl='off', **fields) as context:
        for number in range(skip + count):
            picture = drawn_image(context).astype(float)
            if number >= skip:
                pictures.append(picture)
        assert not context.windowsystem.device.messages
    return pictures


def crowd(count=200):
    """The lit floor under ``count`` lamps, each reaching a quarter of it."""
    return scenes.lit_floor(scenes.lamps(count, side=10.0, radius=5.0, intensity=1.5))


@pytest.mark.usefixtures('available')
class TestEquivalence:
    def test_a_frame_with_no_more_lights_than_the_limit_is_what_the_exact_pass_draws(self):
        lamps = scenes.lamps(12, side=10.0, radius=5.0, intensity=1.5)
        selected = frames(scenes.lit_floor(lamps), 1, sampleLightsFrom=24)[0]
        exact = frames(scenes.lit_floor(scenes.lamps(12, side=10.0, radius=5.0, intensity=1.5)), 1, sampleLightsFrom=0)[0]
        assert np.abs(selected - exact).max() == 0

    def test_two_hundred_lights_selected_are_within_two_levels_of_all_of_them_shaded(self):
        """The mean of the frames, which averages the choice among the lights, against every light shaded: under 2 levels of 255 on average."""
        selected = np.mean(frames(crowd(), 16, sampleLightsFrom=24), axis=0)
        exact = np.mean(frames(crowd(), 16, sampleLightsFrom=0), axis=0)
        assert np.abs(selected - exact).mean() < 2.0, np.abs(selected - exact).mean()

    def test_the_selected_picture_is_as_bright_as_the_exact_one(self):
        """The rest's light is the sum of its irradiance, so the selection does not lose the light of the lights it leaves out."""
        selected = np.mean(frames(crowd(), 8, sampleLightsFrom=24), axis=0)
        exact = np.mean(frames(crowd(), 8, sampleLightsFrom=0), axis=0)
        assert abs(selected.mean() - exact.mean()) < 1.0, (selected.mean(), exact.mean())

    def test_a_frame_of_selected_lights_is_within_a_few_levels_of_the_mean_of_many(self):
        """The noise of one frame: the choice among the weakest lights is made again each frame."""
        pictures = frames(crowd(), 12, sampleLightsFrom=24)
        mean = np.mean(pictures, axis=0)
        noise = np.mean([np.sqrt(np.mean((each - mean) ** 2)) for each in pictures[:4]])
        assert noise < 3.0, noise

    def test_the_choice_is_made_again_each_frame(self):
        first, second = frames(crowd(), 2, sampleLightsFrom=24)
        assert 0.0 < np.abs(first - second).mean()
