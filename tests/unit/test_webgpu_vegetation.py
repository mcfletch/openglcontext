"""Vegetation on WebGPU: the cull that keeps the instances in view, the slots a node's draws of one frame use, and a set that changes."""
import numpy as np
import pytest

from OpenGLContext.passes import webgpuvegetation
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_layer_scenes as scenes

SIZE = (64, 64)


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def drawer_of(context, geometry):
    return context.drawingPass().layer_nodes.drawers[geometry]


def kept(device, slot, parts=1):
    """The instance count each part of ``slot``'s command holds, after the frame has run."""
    data = bytes(device.wgpu.queue.read_buffer(slot.command.wgpu, 0, 20 * parts))
    return np.frombuffer(data, np.uint32).reshape(parts, 5)[:, 1].tolist()


def scene(node, **view):
    return [scenes.seen_from(**view), scenes.sun(), scenes.floor(), node]


class TestTheCull:
    def test_the_cards_in_view_are_counted_and_the_rest_are_not(self):
        shape = scenes.cards(count=400)
        node = shape.geometry
        with scene_context(scene(shape, field=0.3, pitch=-0.15), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawn_image(context)
            drawer = drawer_of(context, node)
            device = context.windowsystem.device
            (rows, _parts), = drawer.sets()
            counted = kept(device, rows._slots[0])[0]
        assert 0 < counted < 400

    def test_a_disc_keeps_the_cards_inside_it(self):
        shape = scenes.cards(count=400)
        node = shape.geometry
        node.disc = (2.0, -1.0, 4.0)
        with scene_context(scene(shape, field=2.0, pitch=-0.5), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            drawer = drawer_of(context, node)
            device = context.windowsystem.device
            (rows, _parts), = drawer.sets()
            counted = kept(device, rows._slots[0])[0]
        inside = np.hypot(node.pos[:, 0] - 2.0, node.pos[:, 2] + 1.0) - 0.5 * node.width * node.scales <= 4.0
        assert counted <= int(inside.sum())
        assert counted > 0

    def test_a_node_that_is_not_culled_draws_the_whole_set_from_the_staged_buffer(self):
        shape = scenes.cards(count=50, cull=False)
        with scene_context(scene(shape), size=SIZE, api='webgpu', ibl='off') as context:
            image = drawn_image(context)
            while context.shapesPreparing():
                image = drawn_image(context)
            (rows, _parts), = drawer_of(context, shape.geometry).sets()
        assert image.any()
        assert rows._slots == []

    def test_every_part_of_a_command_counts_the_same_instances(self):
        shape = scenes.trees(count=12)
        with scene_context(scene(shape, position=(0, 5.0, 14.0), pitch=-0.3), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            (rows, parts), = drawer_of(context, shape.geometry).sets()
            device = context.windowsystem.device
            counts = kept(device, rows._slots[0], parts=2)
        assert len(parts) == 2
        assert counts[0] == counts[1] > 0


class TestWhatTheLayersOfAViewShare:
    def layers(self, context, monkeypatch, nodes):
        """The blocks the drawers of ``nodes`` write in one frame, and how many times the values of a view were worked out for them."""
        made, blocks = [], []
        view_values = webgpuvegetation.view_values
        monkeypatch.setattr(webgpuvegetation, 'view_values', lambda *a: made.append(1) or view_values(*a))
        for node in nodes:
            ring = drawer_of(context, node).ring
            monkeypatch.setattr(ring, 'add', lambda block, add=ring.add: blocks.append(block) or add(block))
        drawn_image(context)
        return blocks, len(made)

    def test_layers_placed_and_lit_alike_have_the_view_worked_out_once(self, monkeypatch):
        shapes = [scenes.cards(count=20) for _ in range(4)]
        nodes = [shape.geometry for shape in shapes]
        nodes[1].far_fade = 33.0
        with scene_context([scenes.seen_from(), scenes.sun(), scenes.floor(), *shapes], size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            blocks, made = self.layers(context, monkeypatch, nodes)
        assert made == 1 and len(blocks) == 4
        assert blocks[0] == blocks[2] == blocks[3] != blocks[1]

    @pytest.mark.parametrize('differs', ['place', 'sun', 'sun colour'])
    def test_a_layer_that_differs_has_values_of_its_own(self, monkeypatch, differs):
        shapes = [scenes.cards(count=20) for _ in range(2)]
        nodes = [shape.geometry for shape in shapes]
        children = list(shapes)
        if differs == 'place':
            children[1] = basenodes.Transform(translation=(1, 0, 0), children=[shapes[1]])
        elif differs == 'sun':
            nodes[1].sun = np.array([1.0, 0.0, 0.0])
        with scene_context([scenes.seen_from(), scenes.sun(), scenes.floor(), *children], size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            if differs == 'sun colour':
                drawer_of(context, nodes[1]).sun_color = (0.2, 0.3, 0.4)
            blocks, made = self.layers(context, monkeypatch, nodes)
        assert made == 2 and blocks[0] != blocks[1]


class TestTheSlotsOfAFrame:
    def test_a_node_drawn_for_a_shadow_map_has_a_slot_for_each_draw(self):
        shape = scenes.trees(count=12)
        light = basenodes.DirectionalLight(direction=(-0.6, -1, -0.3), intensity=1.0, shadows=True)
        children = [scenes.seen_from(position=(0, 7.0, 12.0), pitch=-0.5), light, scenes.floor(), shape]
        with scene_context(children, size=SIZE, api='webgpu', ibl='off', shadowCascades=2) as context:
            drawn_image(context)
            (rows, _parts), = drawer_of(context, shape.geometry).sets()
        assert len(rows._slots) >= 3

    def test_the_next_frame_uses_the_slots_again(self):
        shape = scenes.cards(count=50)
        with scene_context(scene(shape), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            (rows, _parts), = drawer_of(context, shape.geometry).sets()
            made = len(rows._slots)
            for _ in range(3):
                drawn_image(context)
        assert len(rows._slots) == made == 1


class TestASetThatChanges:
    def test_a_set_of_about_the_same_size_uses_the_buffers_of_the_one_before(self):
        shape = scenes.cards(count=50)
        node = shape.geometry
        with scene_context(scene(shape), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            (rows, _parts), = drawer_of(context, node).sets()
            source, slot = rows.source, rows._slots[0]
            node.update_instances(node.pos[:40], node.yaws[:40], node.scales[:40])
            fewer = drawn_image(context)
            (again, _parts), = drawer_of(context, node).sets()
            assert (again.source, again._slots) == (source, [slot])
            assert again.count == 40
            node.update_instances(np.tile(node.pos, (9, 1)), np.tile(node.yaws, 9), np.tile(node.scales, 9))
            drawn_image(context)
            (more, _parts), = drawer_of(context, node).sets()
            assert more.source is not source and more.count == 360
        lone = scenes.cards(count=50)
        held = lone.geometry
        held.update_instances(held.pos[:40], held.yaws[:40], held.scales[:40])
        assert (fewer == scene_image_without(scene(lone))).all()

    def test_new_instances_are_drawn_from_the_next_frame(self):
        shape = scenes.cards(count=50)
        node = shape.geometry
        with scene_context(scene(shape), size=SIZE, api='webgpu', ibl='off') as context:
            first = drawn_image(context)
            node.update_instances(node.pos[:5], node.yaws[:5], node.scales[:5])
            second = drawn_image(context)
        assert first.astype(int).sum() > second.astype(int).sum()
        assert (first != second).any()

    def test_a_set_emptied_draws_no_cards(self):
        shape = scenes.cards(count=50)
        node = shape.geometry
        empty = np.zeros((0, 3), np.float32)
        with scene_context(scene(shape), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            node.update_instances(empty, empty[:, 0], empty[:, 0])
            image = drawn_image(context)
            bare = scene_image_without(scene(scenes.cards(count=0)))
        assert (image == bare).all()

    def test_a_node_that_is_switched_off_is_not_drawn(self):
        shape = scenes.cards(count=50)
        shape.geometry.drawn = False
        with scene_context(scene(shape), size=SIZE, api='webgpu', ibl='off') as context:
            image = drawn_image(context)
        assert (image == scene_image_without(scene(scenes.cards(count=0)))).all()

    def test_the_trees_staged_again_replace_those_drawn(self):
        shape = scenes.trees(count=20)
        node = shape.geometry
        with scene_context(scene(shape, position=(0, 5.0, 14.0)), size=SIZE, api='webgpu', ibl='off') as context:
            first = drawn_image(context)
            node.update(100.0, 100.0, radius=5.0)
            second = drawn_image(context)
            bare = scene_image_without([scenes.seen_from(position=(0, 5.0, 14.0)), scenes.sun(), scenes.floor()])
        assert (first != second).any()
        assert (second == bare).all()


def scene_image_without(children):
    with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
        return drawn_image(context)
