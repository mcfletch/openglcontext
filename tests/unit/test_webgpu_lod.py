"""LOD nodes on WebGPU: the levels a frame chooses, and what editing the node or the camera does to the next frame."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpuscene
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context, settled_image
from tests.unit import webgpu_lod_scenes as scenes

SIZE = (48, 48)


def test_the_walk_finds_the_paths_of_the_lod_nodes():
    near = basenodes.LOD(level=scenes.levels(), range=[10.0])
    coverage = basenodes.ScreenCoverageLOD(level=scenes.levels(), screenCoverage=[0.3], radius=1.0)
    found = webgpuscene.walk([basenodes.Group(children=[near]), coverage])
    assert [path[-1] for path in found.levelled] == [near, coverage]


def centre(image):
    return image[SIZE[1] // 2, SIZE[0] // 2].astype(int)


def frames(children, edits, count=3, **definition):
    """The centre pixel of the last of ``count`` frames after each of ``edits``, the first of them before any."""
    found = []
    with scene_context(children, size=SIZE, api='webgpu', ibl='off', tessellationLOD=False, **definition) as context:
        for edit in edits:
            if edit is not None:
                edit()
            for _ in range(count):
                image = drawn_image(context)
            image = settled_image(context)
            found.append(centre(image))
    return found


def is_red(pixel):
    return pixel[0] > pixel[1] + 60 and pixel[0] > pixel[2] + 60


def is_green(pixel):
    return pixel[1] > pixel[0] + 40 and pixel[1] > pixel[2] + 40


def is_blue(pixel):
    return pixel[2] > pixel[0] + 40 and pixel[2] > pixel[1] + 40


@pytest.mark.usefixtures('webgpu_is_available')
class TestAFrameDrawnSmallerThanTheWindow:
    @pytest.mark.needs_api('webgpu')
    def test_a_coverage_node_draws_the_coarser_level_its_fewer_pixels_ask_for(self):
        def chosen(scale):
            node = basenodes.ScreenCoverageLOD(level=scenes.levels(), screenCoverage=[0.25, 0.15, 0.0], radius=1.0)
            return frames([scenes.seen_from(5.0), scenes.sun(), node], [None], quality={'temporalAA': 'taau', 'renderScale': scale})[0]
        full, half, quarter = chosen(1.0), chosen(0.5), chosen(0.25)
        assert is_red(full) and is_green(half) and is_blue(quarter), (full, half, quarter)


@pytest.mark.usefixtures('webgpu_is_available')
class TestWhatEditingDoes:
    @pytest.mark.needs_api('webgpu')
    def test_a_node_moved_away_changes_level_in_the_next_frame(self):
        node = basenodes.LOD(level=scenes.levels(), range=[10.0, 20.0])
        mover = basenodes.Transform(children=[node])
        near, far = frames([scenes.seen_from(5.0), scenes.sun(), mover], [None, lambda: setattr(mover, 'translation', (0, 0, -9.0))])
        assert is_red(near) and is_green(far)

    @pytest.mark.needs_api('webgpu')
    def test_a_camera_that_moves_changes_the_level(self):
        node = basenodes.LOD(level=scenes.levels(), range=[10.0, 20.0])
        with scene_context([scenes.seen_from(5.0), scenes.sun(), node], size=SIZE, api='webgpu', ibl='off', tessellationLOD=False) as context:
            near = centre(settled_image(context))
            platform = context.getViewPlatform()
            platform.position = (0, 0.5, 14.0)
            for _ in range(3):
                far = centre(drawn_image(context))
        assert is_red(near) and is_green(far)

    @pytest.mark.needs_api('webgpu')
    def test_the_ranges_of_the_node(self):
        node = basenodes.LOD(level=scenes.levels(), range=[10.0, 20.0])
        before, after = frames([scenes.seen_from(5.0), scenes.sun(), node], [None, lambda: setattr(node, 'range', [2.0, 20.0])])
        assert is_red(before) and is_green(after)

    @pytest.mark.needs_api('webgpu')
    def test_the_coverage_of_a_node(self):
        node = basenodes.ScreenCoverageLOD(level=scenes.levels(), screenCoverage=[0.3, 0.1, 0.02], radius=1.0)
        before, after = frames([scenes.seen_from(3.0), scenes.sun(), node], [None, lambda: setattr(node, 'screenCoverage', [9.0, 0.1, 0.02])])
        assert is_red(before) and is_green(after)

    @pytest.mark.needs_api('webgpu')
    def test_a_node_below_every_coverage_is_not_drawn(self):
        node = basenodes.ScreenCoverageLOD(level=scenes.levels(), screenCoverage=[0.9, 0.8, 0.7], radius=1.0)
        (found,) = frames([scenes.seen_from(6.0), scenes.sun(), node], [None])
        assert found.sum() == 0

    @pytest.mark.needs_api('webgpu')
    def test_a_level_that_was_a_group_is_drawn_whole(self):
        group = basenodes.Group(children=[scenes.lit(basenodes.Sphere(radius=1.0), (0.9, 0.15, 0.1)),
                                          basenodes.Transform(translation=(0, 0, -3), children=[scenes.lit(basenodes.Box(), (0.1, 0.8, 0.2))])])
        node = basenodes.LOD(level=[group, scenes.levels()[1]], range=[10.0])
        (found,) = frames([scenes.seen_from(5.0), scenes.sun(), node], [None])
        assert is_red(found)

    @pytest.mark.needs_api('webgpu')
    def test_each_level_is_drawn_once_before_the_node_chooses_by_distance(self):
        node = basenodes.LOD(level=scenes.levels(), range=[10.0, 20.0])
        seen = []
        with scene_context([scenes.seen_from(5.0), scenes.sun(), node], size=SIZE, api='webgpu', ibl='off', tessellationLOD=False) as context:
            while len(seen) < 3 or context.shapesPreparing():
                seen.append(centre(drawn_image(context)))
                assert len(seen) < 60
            final = centre(drawn_image(context))
        assert [is_red(each) for each in seen[:3]] == [True, False, False] and is_green(seen[1]) and not is_red(seen[2])
        assert is_red(final), 'then the level its distance names'

    @pytest.mark.needs_api('webgpu')
    def test_a_frame_that_changes_a_level_walks_what_holds_the_node_again_once(self):
        node = basenodes.LOD(level=scenes.levels(), range=[10.0, 20.0])
        with scene_context([scenes.seen_from(5.0), scenes.sun(), node], size=SIZE, api='webgpu', ibl='off') as context:
            settled_image(context)
            walks = []
            real = webgpuscene._walk_part
            webgpuscene._walk_part = lambda *arguments, **named: walks.append(1) or real(*arguments, **named)
            try:
                context.getViewPlatform().position = (0, 0.5, 14.0)
                drawn_image(context)
            finally:
                webgpuscene._walk_part = real
        assert walks == [1]

    @pytest.mark.needs_api('webgpu')
    def test_a_frame_that_changes_no_level_does_not_walk_the_scene(self):
        node = basenodes.LOD(level=scenes.levels(), range=[10.0, 20.0])
        with scene_context([scenes.seen_from(5.0), scenes.sun(), node], size=SIZE, api='webgpu', ibl='off') as context:
            settled_image(context)
            walks = []
            real = webgpuscene._walk_part

            def counting(*arguments, **named):
                walks.append(1)
                return real(*arguments, **named)

            webgpuscene._walk_part = counting
            try:
                drawn_image(context)
            finally:
                webgpuscene._walk_part = real
        assert walks == []
