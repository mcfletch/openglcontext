"""What the WebGPU pass keeps of a scene after the scene is replaced: the crowds' tables and a ground's shared resources go with it."""

import gc
import weakref

import pytest

from OpenGLContext.passes import webgpucrowd, webgpushadow
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_layer_scenes as layer_scenes
from tests.unit import webgpu_scenes as scenes


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


class Node:
    """A shape or a path as far as the tables read one."""


STAMP = ('a stamp',)


def table_of(rows, node):
    rows.record([(node, Node())], [], 0, STAMP)


class TestTheTablesOfCrowds:
    def test_a_table_not_used_for_a_while_is_let_go_with_what_it_holds(self):
        rows = webgpucrowd.CrowdRows()
        old = Node()
        table_of(rows, old)
        watch = weakref.ref(old)
        del old
        kept = Node()
        paths = Node()
        table_of(rows, kept)
        for _ in range(webgpucrowd.CrowdRows.STALE_FRAMES + 1):
            rows.advance()
            rows.select([(kept, paths)], STAMP)
        gc.collect()
        assert watch() is None

    def test_a_table_used_inside_the_window_is_kept(self):
        rows = webgpucrowd.CrowdRows()
        first, second = Node(), Node()
        first_path, second_path = Node(), Node()
        rows.record([(first, first_path)], [], 0, STAMP)
        rows.record([(second, second_path)], [], 0, STAMP)
        for _ in range(webgpucrowd.CrowdRows.STALE_FRAMES - 1):
            rows.advance()
        assert rows.select([(first, first_path)], STAMP)
        assert rows.select([(second, second_path)], STAMP)

    def test_a_table_that_is_the_only_one_and_is_not_used_either_is_let_go(self):
        rows = webgpucrowd.CrowdRows()
        node = Node()
        table_of(rows, node)
        watch = weakref.ref(node)
        del node
        for _ in range(webgpucrowd.CrowdRows.STALE_FRAMES + 1):
            rows.advance()
        gc.collect()
        assert watch() is None
        assert rows.groups == [] and rows.members == frozenset() and rows.used == 0

    def test_forgetting_holds_no_table(self):
        rows = webgpucrowd.CrowdRows()
        node = Node()
        table_of(rows, node)
        watch = weakref.ref(node)
        del node
        rows.forget()
        gc.collect()
        assert watch() is None


class TestTheMemoryOfShadowMaps:
    def memory_of(self, node):
        memory = webgpushadow.ShadowMemory()
        memory.casters = webgpushadow.CasterSet(webgpushadow.MapInputs([node], []))
        return memory

    def test_it_is_let_go_after_a_run_of_frames_with_no_shadow_maps(self):
        node = Node()
        memory = self.memory_of(node)
        watch = weakref.ref(node)
        del node
        for _ in range(webgpushadow.ShadowMemory.IDLE_FRAMES):
            memory.unshadowed()
        gc.collect()
        assert watch() is not None
        memory.unshadowed()
        gc.collect()
        assert watch() is None and memory.casters is None and memory.last is None

    def test_a_frame_with_shadow_maps_starts_the_count_again(self):
        node = Node()
        memory = self.memory_of(node)
        watch = weakref.ref(node)
        del node
        for _ in range(3):
            for _ in range(webgpushadow.ShadowMemory.IDLE_FRAMES):
                memory.unshadowed()
            memory.shadowed()
        gc.collect()
        assert watch() is not None


def field_of_spheres(count=12, radius=0.4):
    shapes = [scenes.lit(basenodes.Sphere(radius=radius), scenes.tint(index, count)) for index in range(count)]
    movers = [basenodes.Transform(translation=(index * 1.1 - 6.0, 0.0, 0.0), children=[shape]) for index, shape in enumerate(shapes)]
    return [scenes.sun(), basenodes.Viewpoint(position=(0, 1.0, 12.0)), *movers], shapes


class TestAScenePutInPlaceOfAnother:
    def test_the_shapes_of_the_old_scene_are_freed_once_the_new_one_has_been_drawn_for_a_while(self):
        nodes, shapes = field_of_spheres()
        with scene_context(nodes, size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawn_image(context)
            assert context._webgpuPass.report().crowd_groups, 'the field is drawn as a crowd'
            watches = [weakref.ref(shape) for shape in shapes]
            replacement, _kept = field_of_spheres(12, 0.3)
            context.getSceneGraph().children = replacement
            # scene_context keeps the list it was given.
            nodes.clear()
            del nodes, shapes
            for _ in range(webgpucrowd.CrowdRows.STALE_FRAMES + 3):
                drawn_image(context)
            gc.collect()
            assert [watch() for watch in watches] == [None] * len(watches)

    def test_the_pass_counts_the_frames_it_draws(self):
        nodes, _shapes = field_of_spheres()
        with scene_context(nodes, size=(32, 32), api='webgpu', ibl='off') as context:
            drawn_image(context)
            rows = context._webgpuPass.crowds.rows
            before = rows.frame
            drawn_image(context)
            drawn_image(context)
            assert rows.frame == before + 2


class TestAGroundShading:
    def test_its_shared_resources_go_with_it(self):
        nodes = layer_scenes.a_tile_of_a_streamed_ground()
        with scene_context(nodes, size=(48, 48), api='webgpu', ibl='off') as context:
            drawn_image(context)
            shared = context._webgpuPass.layer_nodes._shared
            assert len(shared._held) == 1
            watch = weakref.ref(next(iter(shared._held)))
            context.getSceneGraph().children = [basenodes.Viewpoint(position=(0, 0, 5))]
            # scene_context keeps the list it was given.
            nodes.clear()
            del nodes
            for _ in range(webgpushadow.ShadowMemory.IDLE_FRAMES + 3):
                drawn_image(context)
            gc.collect()
            assert watch() is None
            assert len(shared._held) == 0
