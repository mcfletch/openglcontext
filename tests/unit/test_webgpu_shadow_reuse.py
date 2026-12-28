"""The shadow maps of a WebGPU frame that are drawn from what they were drawn from the frame before are not drawn again.

A map is a function of its light's view and projection, the casters (their worlds, geometry, pose and fields) and the
map's size.  ``shadow_passes_drawn`` counts the depth passes a frame encodes; an edit to each input makes it nonzero
and the picture then equals the one a pass that keeps nothing draws.
"""

import numpy as np
import pytest

from OpenGLContext.passes import webgpushadow
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


class Frames:
    """A scene drawn a frame at a time, and what each frame encoded."""

    def __init__(self, context, reuse=True):
        self.context = context
        self.pass_ = None
        self.reuse = reuse

    def draw(self):
        image = drawn_image(self.context).astype(int)
        self.pass_ = self.context._webgpuPass
        return image, self.pass_.shadow_passes_drawn

    def load(self, limit=20):
        """Draw until the pass has built every shape it was given, and answer the frame that finished it.

        A loading frame builds for a slice of time and leaves the rest of the shapes to the next, so how many frames that
        takes depends on how long the first shape's pipelines took to make.  The frame that finishes it is the first to
        draw the whole scene's maps.
        """
        for _ in range(limit):
            image, passes = self.draw()
            if not self.pass_.frame_state.loading:
                return image, passes
        raise AssertionError('the pass was still loading after %d frames' % limit)


def settle(frames, count=3):
    frames.load()
    for _ in range(count):
        frames.draw()


def planned_scene(children, reuse=True, **definition):
    return scene_context(children, size=SIZE, api='webgpu', ibl='off', shadowCascades=2, **definition)


def start(context, reuse):
    frames = Frames(context, reuse)
    frames.load()
    frames.pass_.shadows.memory.reuse = reuse
    return frames


class TestAStillSceneKeepsItsMaps:
    def test_the_second_frame_of_a_still_scene_draws_no_depth_pass(self):
        with planned_scene(scenes.sun_shadow()) as context:
            frames = Frames(context)
            _first, passes = frames.load()
            assert passes == 2, 'the cascades are drawn once'
            for _ in range(3):
                _image, passes = frames.draw()
                assert passes == 0

    def test_a_still_spot_light_draws_its_map_once(self):
        with planned_scene(scenes.spot_shadow()) as context:
            frames = Frames(context)
            assert frames.load()[1] == 1
            assert frames.draw()[1] == 0

    def test_a_still_point_light_draws_its_six_faces_once(self):
        with planned_scene(scenes.point_shadow()) as context:
            frames = Frames(context)
            assert frames.load()[1] == 6
            assert frames.draw()[1] == 0

    def test_the_picture_of_a_frame_that_keeps_its_maps_is_the_picture_of_one_that_draws_them(self):
        with planned_scene(scenes.sun_shadow()) as context:
            frames = start(context, True)
            settle(frames)
            kept, passes = frames.draw()
            assert passes == 0
        with planned_scene(scenes.sun_shadow()) as context:
            frames = start(context, False)
            settle(frames)
            drawn, passes = frames.draw()
            assert passes == 2
        assert np.abs(kept - drawn).max() == 0

    def test_a_camera_that_moves_over_a_spot_light_keeps_its_map(self):
        with planned_scene(scenes.spot_shadow()) as context:
            frames = Frames(context)
            settle(frames)
            before, _passes = frames.draw()
            context.platform.setPosition((3.0, 5, 3))
            image, passes = frames.draw()
            assert passes == 0, 'a spot light\'s map does not follow the camera'
            assert np.abs(image - before).max() > 20, 'the camera moved'

    def test_a_camera_that_moves_over_a_sun_draws_the_cascades_that_are_fitted_to_it(self):
        with planned_scene(scenes.sun_shadow()) as context:
            frames = Frames(context)
            settle(frames)
            context.platform.setPosition((3.0, 5, 3))
            _image, passes = frames.draw()
            assert passes > 0


def sun_scene():
    children = scenes.sun_shadow()
    return children, {'view': children[0], 'light': children[1], 'ball': children[3]}


def edit_light_direction(parts):
    parts['light'].direction = (-1, -1, 0.2)


def edit_shadow_bias(parts):
    parts['light'].shadowBias = 4.0


def edit_the_ball_moves(parts):
    parts['ball'].translation = (1.0, 0.5, 0.0)


def edit_the_ball_grows(parts):
    parts['ball'].children[0].geometry.radius = 1.4


def edit_the_ball_casts_no_shadow(parts):
    parts['ball'].children[0].castShadow = False


def edit_a_caster_is_added(parts):
    parts['ball'].children.append(scenes.lit(basenodes.Box(size=(0.5, 0.5, 0.5))))


def edit_a_caster_is_removed(parts):
    parts['ball'].children = []


def edit_the_light_is_put_out(parts):
    parts['light'].on = False


def edit_the_light_stops_casting(parts):
    parts['light'].shadows = False


def edit_the_shadow_intensity(parts):
    parts['light'].shadowIntensity = 0.5


EDITS = {
    'the light turns': edit_light_direction,
    'a caster moves': edit_the_ball_moves,
    'a caster\'s geometry changes': edit_the_ball_grows,
    'a caster stops casting': edit_the_ball_casts_no_shadow,
    'a caster is added': edit_a_caster_is_added,
    'a caster is removed': edit_a_caster_is_removed,
}
#: Edits that change what a lit surface reads of the maps and not what the maps hold.
BLOCK_ONLY = {
    'the light\'s bias': edit_shadow_bias,
    'the light\'s intensity of shadow': edit_the_shadow_intensity,
}


class TestEachInputRedrawsTheMaps:
    @pytest.mark.parametrize('name', list(EDITS))
    def test_an_edit_redraws_the_maps_and_the_picture_is_the_one_that_keeps_nothing(self, name):
        pictures = {}
        for reuse in (True, False):
            children, parts = sun_scene()
            with planned_scene(children) as context:
                frames = start(context, reuse)
                settle(frames)
                EDITS[name](parts)
                image, passes = frames.draw()
                pictures[reuse] = image
                if reuse:
                    assert passes > 0, 'the maps were drawn again for %s' % name
                    _again, after = frames.draw()
                    assert after == 0, 'and kept again'
        assert np.abs(pictures[True] - pictures[False]).max() == 0

    @pytest.mark.parametrize('name', list(BLOCK_ONLY))
    def test_what_only_the_lit_surface_reads_leaves_the_maps_as_they_are(self, name):
        pictures = {}
        for reuse in (True, False):
            children, parts = sun_scene()
            with planned_scene(children) as context:
                frames = start(context, reuse)
                settle(frames)
                frames.draw()
                before = frames.pass_.shadows.memory.last.block
                BLOCK_ONLY[name](parts)
                image, passes = frames.draw()
                pictures[reuse] = image
                if reuse:
                    assert passes == 0
                    assert frames.pass_.shadows.memory.last.block != before, 'the lit surface was told'
        assert np.abs(pictures[True] - pictures[False]).max() == 0

    def test_a_light_put_out_leaves_no_map(self):
        children, parts = sun_scene()
        with planned_scene(children) as context:
            frames = Frames(context)
            settle(frames)
            edit_the_light_is_put_out(parts)
            _image, passes = frames.draw()
            assert passes == 0
            assert frames.pass_.layer_draw_counts == []

    def test_a_map_that_comes_back_after_a_frame_without_one_is_drawn_again(self):
        children, parts = sun_scene()
        with planned_scene(children) as context:
            frames = Frames(context)
            settle(frames)
            parts['light'].shadows = False
            frames.draw()
            parts['ball'].translation = (2.0, 0.5, 0.0)
            parts['light'].shadows = True
            _image, passes = frames.draw()
            assert passes == 2

    def test_a_pose_that_changes_redraws_the_maps(self):
        children = scenes.the_shadows_of_skinned_bars_of_their_own(3)
        bars = [bar for node in children if isinstance(node, basenodes.Transform) for bar in node.children
                if getattr(getattr(bar, 'geometry', None), 'skin_joints', None) is not None]
        pictures = {}
        for reuse in (True, False):
            children = scenes.the_shadows_of_skinned_bars_of_their_own(3)
            bars = [bar for node in children if isinstance(node, basenodes.Transform) for bar in node.children
                    if getattr(getattr(bar, 'geometry', None), 'skin_joints', None) is not None]
            with planned_scene(children) as context:
                frames = start(context, reuse)
                settle(frames)
                if reuse:
                    assert frames.draw()[1] == 0, 'a still pose keeps the maps'
                bars[1].geometry.set_skin_matrices(np.array([np.eye(4), scenes.bend(1.1)], dtype=np.float64))
                image, passes = frames.draw()
                pictures[reuse] = image
                if reuse:
                    assert passes > 0
        assert np.abs(pictures[True] - pictures[False]).max() == 0

    def test_the_size_of_the_maps_redraws_them(self):
        with planned_scene(scenes.sun_shadow()) as context:
            frames = Frames(context)
            settle(frames)
            context.contextDefinition.shadowCascades = 3
            _image, passes = frames.draw()
            assert passes == 3


class TestTheKeptMemory:
    def test_the_memory_says_what_the_maps_were_drawn_from(self):
        with planned_scene(scenes.sun_shadow()) as context:
            frames = Frames(context)
            settle(frames)
            memory = frames.pass_.shadows.memory
            assert isinstance(memory, webgpushadow.ShadowMemory)
            assert memory.reuse


class TestLayerNodesThatCast:
    """Trees and terrain are drawn into the maps by renderers of their own, which say what their draws are made from."""

    def two_frames(self, children, edit, **definition):
        """The pictures and depth passes of the frame after ``edit``, kept and not, and the passes a still frame took."""
        found = {}
        for reuse in (True, False):
            with planned_scene(children(), **definition) as context:
                frames = start(context, reuse)
                settle(frames)
                still = frames.draw()[1]
                edit(context)
                image, passes = frames.draw()
                found[reuse] = (image, passes, still)
        return found

    def test_still_trees_keep_the_maps(self):
        with planned_scene(scenes_of_layers().trees_casting_shadows()) as context:
            frames = Frames(context)
            assert frames.load()[1] == 2
            assert frames.draw()[1] == 0

    def test_trees_staged_again_redraw_the_maps_and_the_picture_is_the_one_that_keeps_nothing(self):
        layers = scenes_of_layers()
        shape = layers.trees(count=12)
        parts = lambda: [layers.seen_from(position=(0, 7.0, 12.0), pitch=-0.5),  # noqa: E731 a scene builder
                         basenodes.DirectionalLight(direction=(-0.6, -1, -0.3), intensity=1.0, shadows=True), layers.floor(), shape]

        def edit(_context):
            node = shape.geometry
            node.update(4.0, 0.0, radius=30.0)

        found = self.two_frames(parts, edit)
        assert found[True][1] > 0 and found[True][2] == 0
        assert np.abs(found[True][0] - found[False][0]).max() == 0

    def test_still_terrain_keeps_the_maps(self):
        with planned_scene(scenes_of_layers().casting_a_shadow()) as context:
            frames = Frames(context)
            assert frames.load()[1] == 2
            assert frames.draw()[1] == 0

    def test_terrain_that_moves_redraws_the_maps(self):
        layers = scenes_of_layers()
        holder = {}

        def parts():
            children = layers.casting_a_shadow()
            ground = children.pop()
            holder['move'] = basenodes.Transform(translation=(0, 0, 0), children=[ground])
            return [*children, holder['move']]

        def edit(_context):
            holder['move'].translation = (2.0, 0.0, 0.0)

        found = self.two_frames(parts, edit)
        assert found[True][1] > 0 and found[True][2] == 0
        assert np.abs(found[True][0] - found[False][0]).max() == 0


def scenes_of_layers():
    from tests.unit import webgpu_layer_scenes

    return webgpu_layer_scenes


class TestAPosedCrowd:
    """The shadows of figures follow the pose the processor holds: every frame for figures it poses, and as often as the crowd refreshes it for figures a compute pass poses."""

    def passes_of(self, compute, frames=14):
        from OpenGLContext.character.crowd import Crowd
        from tests.helpers import _crowd_api_perf_harness as harness

        models, roots = harness._children(6, {'skeleton': 'gpu' if compute else 'cpu', 'joints': 9, 'vertices': 64})
        crowd = Crowd(compute=compute)
        for model in models:
            crowd.add(model)
        passes = []
        with scene_context(roots, size=SIZE, api='webgpu', ibl='off', shadowCascades=2) as context:
            context.platform.setPosition((0, 2, 14))
            for _ in range(frames):
                crowd.update(1 / 60.0, mode=context)
                drawn_image(context)
                passes.append(context._webgpuPass.shadow_passes_drawn)
            assert (crowd._skeleton is not None) == compute
        return passes

    def test_figures_the_processor_poses_cast_a_shadow_of_the_pose_of_each_frame(self):
        assert all(count > 0 for count in self.passes_of(False))

    def test_figures_a_compute_pass_poses_cast_the_shadow_of_the_pose_the_crowd_last_refreshed(self):
        from OpenGLContext.character.crowd import Crowd

        passes = self.passes_of(True, frames=3 * Crowd.BOUNDS_INTERVAL)
        drawn = [at for at, count in enumerate(passes) if count > 0]
        assert 0 in drawn and len(drawn) >= 3
        assert max(b - a for a, b in zip(drawn, drawn[1:], strict=False)) <= Crowd.BOUNDS_INTERVAL
        assert len(drawn) < len(passes), 'the frames between refreshes keep their maps'


class TestTheCascadesTheFrameRateAllows:
    def layers(self, context, frames, fps=None):
        counts = []
        for _ in range(frames):
            if fps is not None:
                context.frameCounter.recentFps = lambda: fps
            drawn_image(context)
            plan = context._webgpuPass.shadows.memory.last.plan if context._webgpuPass.shadows.memory.last else None
            counts.append(0 if plan is None else len(plan.layers))
        return counts

    def test_a_definition_that_pins_the_count_gets_it_from_the_first_frame(self):
        with scene_context(scenes.sun_shadow(), size=SIZE, api='webgpu', ibl='off', shadowCascades=3) as context:
            assert self.layers(context, 2) == [3, 3]

    def test_a_scene_nothing_pins_starts_with_one_cascade_and_gets_a_second_with_headroom(self):
        from OpenGLContext.passes import shadowcascades

        with scene_context(scenes.sun_shadow(), size=SIZE, api='webgpu', ibl='off') as context:
            counts = self.layers(context, shadowcascades.UP_FRAMES + 3, fps=500.0)
            assert counts[0] == 1 and counts[-1] == 2

    def test_a_frame_rate_that_sags_takes_the_second_cascade_away(self):
        from OpenGLContext.passes import shadowcascades

        with scene_context(scenes.sun_shadow(), size=SIZE, api='webgpu', ibl='off') as context:
            assert self.layers(context, shadowcascades.UP_FRAMES + 2, fps=500.0)[-1] == 2
            assert self.layers(context, 2, fps=30.0)[-1] == 1
