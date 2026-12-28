"""The selection of the lights that shade each 2 by 2 pixels (``passes/webgpulightselect.py``, ``shaders/slang/light_select.slang``).

The arithmetic of the records and of the frame block's light word needs no device; the pictures are drawn on the software Vulkan device with
traced shadows, which is where the pass runs: a view with a prepass whose tiles list more lights than ``lights.sampleFrom``.
"""
import re
import types
from pathlib import Path

import numpy as np
import pytest

from OpenGLContext import renderoptions
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import webgpulightbin, webgpulightselect, webgpulights, webgpurayshadows, webgpuscene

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


class TestRayBlock:
    @pytest.mark.parametrize('shared, word', [(False, 0.0), (True, 1.0)])
    def test_the_rays_block_says_whether_pixels_fall_back_on_the_blocks_about_theirs(self, shared, word):
        written = []
        rays = webgpurayshadows.RayShadows.__new__(webgpurayshadows.RayShadows)
        rays.block = types.SimpleNamespace(write=written.append)
        rays.update(0, shared=shared)
        assert written[-1][7] == word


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
        assert ContextDefinition().lights.sampleFrom == webgpulights.SELECT_FROM
        assert ContextDefinition(lights={'sampleFrom': 0}).lights.sampleFrom == 0
        assert renderoptions.number(ContextDefinition(lights={'sampleFrom': 40}), 'lights.sampleFrom', 24) == 40.0


pytest.importorskip('OpenGL.vk')

from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_light_scenes as scenes  # noqa: E402 after the skip
from OpenGLContext.rendersettings import merged

SIZE = (128, 96)


def frames(children, count, skip=8, size=SIZE, **definition):
    """``count`` frames drawn after ``skip``, as floats.

    The pass spends a wall-clock budget a frame on making shapes, so a loaded machine draws the first frame with fewer of them made.
    A run with no frames to skip is drawn again, in a new context, until its first frame was drawn with every shape made.
    """
    fields = dict(shadowing={'method': 'rays'}, quality={'temporalAA': 'off'}, bloom=False)
    fields = merged(fields, definition)
    for _attempt in range(20):
        pictures = []
        with scene_context(children, size=size, api='vulkan', software=True, ibl='off', **fields) as context:
            for number in range(skip + count):
                picture = drawn_image(context).astype(float)
                if number >= skip:
                    pictures.append(picture)
                if number == 0 and skip == 0:
                    complete = not webgpu_pass(context)._unbuilt
            assert not context.windowsystem.device.messages
        if skip or complete:
            return pictures
    raise AssertionError('shapes of the scene were still unmade after the first frame of every attempt')


def crowd(count=200):
    """The lit floor under ``count`` lamps, each reaching a quarter of it."""
    return scenes.lit_floor(scenes.lamps(count, side=10.0, radius=5.0, intensity=1.5))


@pytest.mark.usefixtures('available')
class TestEquivalence:
    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_frame_with_no_more_lights_than_the_limit_is_what_the_exact_pass_draws(self):
        lamps = scenes.lamps(12, side=10.0, radius=5.0, intensity=1.5)
        selected = frames(scenes.lit_floor(lamps), 1, lights={'sampleFrom': 24})[0]
        exact = frames(scenes.lit_floor(scenes.lamps(12, side=10.0, radius=5.0, intensity=1.5)), 1, lights={'sampleFrom': 0})[0]
        assert np.abs(selected - exact).max() == 0

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_lamps_of_a_short_reach_are_all_shaded_where_they_reach(self):
        """Each lamp's range ends within a metre of it, so a work group of the selection leaves most of its tile's lamps out of its blocks,
        and no point is reached by more lamps than a record keeps as they are: the picture is that of every lamp shaded, but at the
        edges of the ranges."""
        def short():
            lamps = scenes.lamps(30, side=10.0, height=0.5, radius=100.0, intensity=1.5)
            for lamp in lamps:
                lamp._gltf_range = 1.0
            return scenes.lit_floor(lamps, boxes_count=0)
        selected = frames(short(), 1, lights={'sampleFrom': 8})[0]
        exact = frames(short(), 1, lights={'sampleFrom': 0})[0]
        assert exact.mean() > 30.0, exact.mean()
        assert np.abs(selected - exact).mean() < 0.3, np.abs(selected - exact).mean()

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_two_hundred_lights_selected_are_within_two_levels_of_all_of_them_shaded(self):
        """The mean of the frames, which averages the choice among the lights, against every light shaded: under 2 levels of 255 on average."""
        selected = np.mean(frames(crowd(), 16, lights={'sampleFrom': 24}), axis=0)
        exact = np.mean(frames(crowd(), 16, lights={'sampleFrom': 0}), axis=0)
        assert np.abs(selected - exact).mean() < 2.0, np.abs(selected - exact).mean()

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_selected_picture_is_as_bright_as_the_exact_one(self):
        """The rest's light is the sum of its irradiance, so the selection does not lose the light of the lights it leaves out."""
        selected = np.mean(frames(crowd(), 8, lights={'sampleFrom': 24}), axis=0)
        exact = np.mean(frames(crowd(), 8, lights={'sampleFrom': 0}), axis=0)
        assert abs(selected.mean() - exact.mean()) < 1.0, (selected.mean(), exact.mean())

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_frame_of_selected_lights_is_within_a_few_levels_of_the_mean_of_many(self):
        """The noise of one frame: the choice among the weakest lights is made again each frame."""
        pictures = frames(crowd(), 12, lights={'sampleFrom': 24})
        mean = np.mean(pictures, axis=0)
        noise = np.mean([np.sqrt(np.mean((each - mean) ** 2)) for each in pictures[:4]])
        assert noise < 3.0, noise

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_choice_is_made_again_each_frame(self):
        first, second = frames(crowd(), 2, lights={'sampleFrom': 24})
        assert 0.0 < np.abs(first - second).mean()


@pytest.mark.usefixtures('available')
class TestMetal:
    """A brushed metal column between two neon strips under 40 bulbs: all of its light is specular, which the choice among the lights
    estimates from a few of them, so the frames of a metal are many levels from their mean unless the metal is shaded by every light."""
    SIZE = (192, 144)

    def pictures(self, count=12, **definition):
        return frames(scenes.galvanised_column(), count, size=self.SIZE, **merged({'lights': {'emissive': True, 'emissiveThreshold': 3.0}}, definition))

    @staticmethod
    def column(picture):
        height, width = picture.shape[:2]
        return picture[height // 8:7 * height // 8, 3 * width // 8:5 * width // 8]

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_frame_of_a_metal_under_many_lights_is_within_a_level_and_a_half_of_the_mean_of_many(self):
        pictures = [self.column(each) for each in self.pictures(lights={'sampleFrom': 24})]
        mean = np.mean(pictures, axis=0)
        noise = np.mean([np.sqrt(np.mean((each - mean) ** 2)) for each in pictures[:4]])
        assert noise < 1.5, noise

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_metal_is_as_bright_as_with_every_light_shaded(self):
        selected = np.mean([self.column(each) for each in self.pictures(lights={'sampleFrom': 24})], axis=0)
        exact = np.mean([self.column(each) for each in self.pictures(lights={'sampleFrom': 0})], axis=0)
        assert abs(selected.mean() - exact.mean()) < 1.0, (selected.mean(), exact.mean())


@pytest.mark.needs_api('vulkan', prefer='software', validation=True)
def test_the_environment_names_the_length_of_a_list_that_is_sampled_from(monkeypatch):
    exact = frames(crowd(), 1, lights={'sampleFrom': 0})[0]
    monkeypatch.setenv('OPENGLCONTEXT_SAMPLE_LIGHTS_FROM', '0')
    renderoptions.reset_env_cache()
    assert np.array_equal(frames(crowd(), 1)[0], exact)


class TestWhichBlocksAFrameChoosesFor:
    def test_a_view_s_first_frame_chooses_for_every_block(self):
        assert webgpulightselect.Alternation().next(2, ('view', 200)) == 0

    def test_the_frames_after_it_choose_for_each_half_in_turn(self):
        """Whatever the pass's frame number does between them: a frame that draws mirror views counts more than once."""
        alternation = webgpulightselect.Alternation()
        assert [alternation.next(2, ('view', 200)) for _ in range(5)] == [0, 1, 2, 1, 2]

    def test_records_of_another_view_or_other_lights_are_all_chosen_again(self):
        alternation = webgpulightselect.Alternation()
        alternation.next(2, ('view', 200))
        assert alternation.next(2, ('view', 201)) == 0
        assert alternation.next(2, ('view', 201)) != 0

    def test_a_share_of_one_chooses_for_every_block_every_frame(self):
        alternation = webgpulightselect.Alternation()
        assert [alternation.next(1, ('view', 200)) for _ in range(3)] == [0, 0, 0]


@pytest.mark.usefixtures('available')
class TestHalfTheBlocksAFrame:
    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_still_view_draws_as_when_every_block_is_chosen_every_frame(self):
        halved = np.mean(frames(crowd(), 16, lights={'sampleFrom': 24, 'sampleShare': 2}), axis=0)
        whole = np.mean(frames(crowd(), 16, lights={'sampleFrom': 24}), axis=0)
        assert np.abs(halved - whole).mean() < 0.5, np.abs(halved - whole).mean()

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_half_the_blocks_keep_the_record_of_the_frame_before(self):
        halved = frames(crowd(), 1, lights={'sampleFrom': 24, 'sampleShare': 2})[0]
        whole = frames(crowd(), 1, lights={'sampleFrom': 24})[0]
        assert 0.0 < np.abs(halved - whole).mean() < 3.0, np.abs(halved - whole).mean()

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_first_frame_has_every_block_chosen(self):
        """The records are all this frame's, so it differs only by the little weight the blocks about a pixel's are given."""
        halved = frames(crowd(), 1, skip=0, lights={'sampleFrom': 24, 'sampleShare': 2})[0]
        whole = frames(crowd(), 1, skip=0, lights={'sampleFrom': 24})[0]
        assert np.abs(halved - whole).mean() < 0.2, np.abs(halved - whole).mean()

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    @pytest.mark.parametrize('share', [1, 2])
    def test_the_lit_surfaces_are_told_to_fall_back_on_the_blocks_about_theirs(self, share, monkeypatch):
        """A record kept from the frame before may be of another surface, and a pixel that finds no record walks every light of its tile."""
        told = []
        update = webgpurayshadows.RayShadows.update

        def noting(rays, *args, **named):
            told.append(named.get('shared'))
            update(rays, *args, **named)

        monkeypatch.setattr(webgpurayshadows.RayShadows, 'update', noting)
        frames(crowd(), 1, lights={'sampleFrom': 24, 'sampleShare': share})
        assert told and all(each is (share > 1) for each in told)

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_changing_the_share_makes_no_new_pipeline(self):
        """The share is a value the shaders read, so a frame at one share is drawn with the pipelines of the other."""
        made = []
        with scene_context(crowd(), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}, quality={'temporalAA': 'off'}, lights={'sampleFrom': 24, 'sampleShare': 1},
                           bloom=False) as context:
            for _ in range(3):
                drawn_image(context)
            device = context.windowsystem.device
            make, compute = device.create_pipeline, device.create_compute_pipeline

            def noting(description):
                made.append(description.label)
                return make(description)

            def noting_compute(*args, **named):
                made.append(args)
                return compute(*args, **named)

            device.create_pipeline, device.create_compute_pipeline = noting, noting_compute
            for share in (2, 1, 2):
                context.contextDefinition.lights.sampleShare = share
                for _ in range(3):
                    drawn_image(context)
        assert not made, made

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_environment_names_the_share(self, monkeypatch):
        named = frames(crowd(), 1, lights={'sampleFrom': 24, 'sampleShare': 2})[0]
        monkeypatch.setenv('OPENGLCONTEXT_SAMPLE_LIGHTS_SHARE', '2')
        renderoptions.reset_env_cache()
        assert np.array_equal(frames(crowd(), 1, lights={'sampleFrom': 24})[0], named)


def thin_walls():
    """Two walls 2 cm thick and 6 m tall that cross, seen from above as lines a pixel or two wide at three metres, over a floor nine metres off,
    under 200 lamps.

    A pixel of a line between the corner pixels of the blocks has the floor in all the blocks about it, so no block's surface matches the wall's.
    """
    walls = [scenes.Transform(translation=place, children=[scenes.Shape(geometry=scenes.Box(size=size), appearance=scenes.stone())])
             for place, size in (((0.3, 3.0, 0.03), (8.0, 6.0, 0.02)), ((-0.05, 3.0, 0.3), (0.02, 6.0, 8.0)))]
    return [*crowd(), *walls]


@pytest.mark.usefixtures('available')
class TestSurfaceNoBlockShows:
    """``lights.sampleNearest``: a pixel whose surface none of the four nearest blocks shows (the blocks all lie on a surface at least a quarter
    of the pixel's distance nearer or farther) takes the nearest of them in place of shading every light of its tile."""

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_definition_and_the_environment_name_the_choice(self, monkeypatch):
        assert ContextDefinition().lights.sampleNearest is False
        assert ContextDefinition(lights={'sampleNearest': True}).lights.sampleNearest is True
        monkeypatch.setenv('OPENGLCONTEXT_SAMPLE_LIGHTS_NEAREST', '1')
        renderoptions.reset_env_cache()
        assert ContextDefinition().lights.sampleNearest is True

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_without_the_choice_the_picture_is_that_of_the_default(self):
        assert np.array_equal(frames(thin_walls(), 1, lights={'sampleFrom': 24, 'sampleNearest': False})[0],
                              frames(thin_walls(), 1, lights={'sampleFrom': 24})[0])

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_choice_changes_the_pixels_of_a_line_between_blocks(self):
        nearest = frames(thin_walls(), 1, lights={'sampleFrom': 24, 'sampleNearest': True})[0]
        plain = frames(thin_walls(), 1, lights={'sampleFrom': 24})[0]
        assert np.abs(nearest - plain).max() > 0

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_choice_moves_the_picture_by_less_than_a_level_on_average(self):
        nearest = np.mean(frames(thin_walls(), 4, lights={'sampleFrom': 24, 'sampleNearest': True}), axis=0)
        plain = np.mean(frames(thin_walls(), 4, lights={'sampleFrom': 24}), axis=0)
        assert np.abs(nearest - plain).mean() < 1.0, np.abs(nearest - plain).mean()
        assert abs(nearest.mean() - plain.mean()) < 0.5

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_the_choice_made_while_a_scene_is_drawn_is_the_choice_made_before_it(self):
        def last_of_eight(before, after):
            with scene_context(thin_walls(), size=SIZE, api='vulkan', software=True, ibl='off', shadowing={'method': 'rays'}, quality={'temporalAA': 'off'}, lights={'sampleFrom': 24, 'sampleNearest': before}, bloom=False) as context:
                for _ in range(6):
                    drawn_image(context)
                context.contextDefinition.lights.sampleNearest = after
                drawn_image(context)
                return drawn_image(context).astype(float)

        nearest, plain = last_of_eight(True, True), last_of_eight(False, False)
        assert np.abs(nearest - plain).max() > 0
        assert np.array_equal(last_of_eight(False, True), nearest)
        assert np.array_equal(last_of_eight(True, False), plain)


class TestTilesMadeOnTheDevice:
    """The lists of the tiles a view's lights reach, made by ``light_bin.slang`` and by ``bin_rows``, give the picture the same lights."""

    def lit(self, monkeypatch, children, on_device, **definition):
        monkeypatch.setattr(webgpulightbin, 'supported', lambda _device: on_device)
        return frames(children, 1, **merged({'shadowing': {'method': 'maps'}, 'lights': {'sampleFrom': 0}}, definition))[0]

    def overhead_ortho(self, lamps):
        from OpenGLContext.scenegraph.viewpoint import OrthoViewpoint  # noqa: PLC0415 only this case needs it
        children = scenes.lit_floor(lamps)
        children[0] = OrthoViewpoint(position=(0.0, 9.0, 0.0), orientation=(1.0, 0.0, 0.0, -np.pi / 2), fieldOfView=[-7.0, -7.0, 7.0, 7.0])
        return children

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_perspective_view_lists_the_lights_the_host_lists(self, monkeypatch):
        device = self.lit(monkeypatch, scenes.lit_floor(scenes.lamps(60, side=14.0, radius=2.0, intensity=2.0)), True, size=(160, 120))
        host = self.lit(monkeypatch, scenes.lit_floor(scenes.lamps(60, side=14.0, radius=2.0, intensity=2.0)), False, size=(160, 120))
        assert np.abs(device - host).max() <= 1.0, np.abs(device - host).max()

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_an_orthographic_view_lists_the_lights_the_host_lists(self, monkeypatch):
        device = self.lit(monkeypatch, self.overhead_ortho(scenes.lamps(60, side=14.0, radius=2.0, intensity=2.0)), True, size=(160, 120))
        host = self.lit(monkeypatch, self.overhead_ortho(scenes.lamps(60, side=14.0, radius=2.0, intensity=2.0)), False, size=(160, 120))
        assert np.abs(device - host).max() <= 1.0, np.abs(device - host).max()

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_lights_that_reach_every_tile_are_listed_in_every_tile(self, monkeypatch):
        lamps = scenes.lamps(30, side=2.0, radius=40.0, intensity=0.5)
        device = self.lit(monkeypatch, scenes.lit_floor(lamps), True)
        host = self.lit(monkeypatch, scenes.lit_floor(scenes.lamps(30, side=2.0, radius=40.0, intensity=0.5)), False)
        assert np.abs(device - host).max() <= 1.0 and device.mean() > 10.0

    @pytest.mark.needs_api('vulkan', prefer='software', validation=True)
    def test_a_view_whose_lists_overflow_the_room_has_the_same_lights_listed_each_way(self, monkeypatch):
        """Thirty lights that reach all twenty tiles want 600 words and the lists have room for 359: the device does not make them, so which tiles find no room is not left to the order its groups run in."""
        monkeypatch.setattr(webgpulights, 'TILE_WORDS', 400)
        lamps = scenes.lamps(30, side=2.0, radius=40.0, intensity=0.5)
        device = self.lit(monkeypatch, scenes.lit_floor(lamps), True, size=(160, 120))
        host = self.lit(monkeypatch, scenes.lit_floor(scenes.lamps(30, side=2.0, radius=40.0, intensity=0.5)), False, size=(160, 120))
        assert np.abs(device - host).max() <= 1.0 and device.mean() > 10.0

    def test_a_view_whose_lists_overflow_the_room_is_listed_by_the_host_with_the_weakest_left_out(self):
        view = webgpulights.view_lights(self.every_tile_lights(40), np.eye(4), (0.0, 0.0, 128.0, 128.0), on_device=True, budget=300)
        assert view.on_device is None and view.tiles is not None
        assert view.tiles.dropped > 0 and view.tiles.longest < 40
        assert (view.rows[:, webgpulights.REACH] == 0.0).all()

    def test_a_view_whose_lists_fit_the_room_is_binned_on_the_device(self):
        view = webgpulights.view_lights(self.every_tile_lights(40), np.eye(4), (0.0, 0.0, 128.0, 128.0), on_device=True, budget=700)
        assert view.on_device is not None and view.tiles is None
        assert view.on_device.capacity == 40 * 16

    def every_tile_lights(self, count):
        rows = np.zeros((count, webgpulights.ROW_FLOATS), dtype=np.float32)
        rows[:, webgpulights.KIND] = 2.0
        rows[:, webgpulights.INTENSITY] = 4.0
        rows[:, webgpulights.COLOUR] = 1.0
        rows[:, webgpulights.ATTENUATION] = (0.0, 0.0, 1.0)
        rows[:, webgpulights.FLOOR] = 1.0
        rows[:, webgpulights.INTENSITY] = np.linspace(1.0, 2.0, count)
        return rows

    def test_a_view_binned_on_the_device_has_no_host_lists_and_each_lights_reach(self):
        rows = np.zeros((12, webgpulights.ROW_FLOATS), dtype=np.float32)
        rows[:, webgpulights.KIND] = 2.0
        rows[:, webgpulights.INTENSITY] = 4.0
        rows[:, webgpulights.COLOUR] = 1.0
        rows[:, webgpulights.ATTENUATION] = (0.0, 0.0, 1.0)
        rows[:, webgpulights.FLOOR] = 1.0
        rows[0, webgpulights.KIND] = 1.0
        clip = np.array([[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, -1.0, -1.0], [0.0, 0.0, -1.0, 0.0]])
        view = webgpulights.view_lights(rows, clip, (0.0, 0.0, 128.0, 128.0), on_device=True)
        assert view.tiles is None and view.on_device is not None and view.tiled
        assert view.on_device.grid == (4, 4) and view.on_device.clip[6] == 1
        reaches = view.rows[:, webgpulights.REACH]
        assert reaches[0] >= 1e20
        assert np.allclose(reaches[1:], webgpulights.reaches(rows)[1:], rtol=1e-5)
        assert rows[:, webgpulights.REACH].max() == 0.0

    def test_the_words_a_device_view_takes_are_its_counter_its_tiles_pairs_and_the_lists(self):
        general = np.diag([1.0, 1.0, 1.0, 2.0])
        shape = webgpulights.device_tiles(100, general, (0.0, 0.0, 640.0, 480.0))
        assert shape.tiles == 300 and shape.words == 1 + 600 + shape.capacity
        assert shape.capacity == 100 * 300 and shape.clip[6] == 0

    def test_the_lists_of_a_device_view_take_the_budget_and_no_more(self):
        shape = webgpulights.device_tiles(3000, np.diag([1.0, 1.0, 1.0, 2.0]), (0.0, 0.0, 3840.0, 2160.0))
        assert shape.words == webgpulights.TILE_WORDS

    def test_an_orthographic_projection_is_the_kind_the_shader_bins_by(self):
        clip = np.array([[0.1, 0.0, 0.0, 0.0], [0.0, 0.1, 0.0, 0.0], [0.0, 0.0, -0.02, 0.0], [0.0, 0.0, -1.0, 1.0]])
        assert webgpulights.device_tiles(5, clip, (0.0, 0.0, 64.0, 64.0)).clip[6] == 2
