"""Skinned meshes on WebGPU: the joint palette, the draws that carry a mesh's first joint, and the poses that move the picture."""

import gc

import numpy as np
import pytest

from OpenGLContext.passes import webgpuskin
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


class Buffer:
    """A device buffer that keeps what is written to it."""

    def __init__(self, size):
        self.size = size
        self.data = bytearray(size)
        self.writes = []

    def write(self, data, offset=0):
        data = bytes(data)
        self.writes.append((offset, len(data)))
        self.data[offset:offset + len(data)] = data

    def matrices(self):
        return np.frombuffer(bytes(self.data), dtype=np.float32).reshape(-1, 16)


class Device:
    def __init__(self):
        self.buffers = []

    def create_buffer(self, usage, size=0, data=None):
        buffer = Buffer(size or len(data))
        if data is not None:
            buffer.write(data)
        self.buffers.append(buffer)
        return buffer


class Owner:
    """A mesh, as far as the palette's ranges read one."""


def pose(joints, value):
    """``joints`` matrices whose every float is ``value``, so each write can be told apart."""
    return np.full((joints, 4, 4), float(value))


class TestThePalette:
    def test_a_pose_is_written_at_the_first_joint_of_its_range_and_only_when_its_version_is_new(self):
        device = Device()
        palette = webgpuskin.SkinPalette(device, capacity=16)
        owner = Owner()
        assert palette.place(owner, pose(3, 1.0), 1) == 0
        palette.flush()
        assert palette.buffer.writes == [(0, 3 * 64)]
        assert palette.place(owner, pose(3, 1.0), 1) == 0
        palette.flush()
        assert len(palette.buffer.writes) == 1, 'the same pose is not written twice'
        assert palette.place(owner, pose(3, 2.0), 2) == 0
        palette.flush()
        assert len(palette.buffer.writes) == 2
        assert (palette.buffer.matrices()[:3] == 2.0).all()

    def test_each_mesh_has_a_range_of_its_own(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=16)
        first, second = Owner(), Owner()
        assert palette.place(first, pose(3, 1.0), 1) == 0
        assert palette.place(second, pose(5, 2.0), 1) == 3
        palette.flush()
        stored = palette.buffer.matrices()
        assert (stored[:3] == 1.0).all() and (stored[3:8] == 2.0).all()

    def test_a_range_whose_mesh_is_gone_is_given_to_the_next_mesh_of_that_size(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=16)
        gone, kept = Owner(), Owner()
        palette.place(gone, pose(4, 1.0), 1)
        palette.place(kept, pose(2, 2.0), 1)
        del gone
        gc.collect()
        assert palette.place(Owner(), pose(4, 3.0), 1) == 0
        assert palette.used == 6, 'the palette did not grow to hold it'

    def test_a_range_a_pose_has_outgrown_is_not_freed_twice(self):
        """The mesh's first range is given back when it needs a larger one, and not again when the mesh is collected."""
        palette = webgpuskin.SkinPalette(Device(), capacity=32)
        grown, neighbour = Owner(), Owner()
        palette.place(grown, pose(2, 1.0), 1)
        palette.place(neighbour, pose(2, 5.0), 1)
        palette.place(grown, pose(4, 1.0), 2)
        del grown
        gc.collect()
        owners = [Owner() for _ in range(4)]
        taken = [(palette.place(each, pose(2, 6.0), 1), 2) for each in owners]
        taken.append((palette.range_of(neighbour).base, 2))
        spans = sorted(taken)
        assert all(first[0] + first[1] <= second[0] for first, second in zip(spans, spans[1:])), 'two meshes hold the same joints: %s' % spans

    def test_a_palette_that_outgrows_its_buffer_fills_the_new_one_from_what_was_written(self):
        device = Device()
        palette = webgpuskin.SkinPalette(device, capacity=4)
        first, second = Owner(), Owner()
        palette.place(first, pose(3, 7.0), 1)
        before = palette.buffer
        palette.place(second, pose(3, 8.0), 1)
        palette.flush()
        assert palette.buffer is not before and palette.generation == 1
        assert palette.capacity == 8
        stored = palette.buffer.matrices()
        assert (stored[:3] == 7.0).all() and (stored[3:6] == 8.0).all()


class TestABlockOfPoses:
    def test_poses_placed_as_a_block_are_written_as_each_would_be_placed(self):
        owners = [Owner() for _ in range(3)]
        poses = np.stack([pose(4, value) for value in (1.0, 2.0, 3.0)])
        alone = webgpuskin.SkinPalette(Device(), capacity=16)
        for owner, each in zip(owners, poses, strict=True):
            alone.place(owner, each, 5)
        alone.flush()
        block = webgpuskin.SkinPalette(Device(), capacity=16)
        for owner in owners:
            block.place(owner, pose(4, 0.0), 1)
        block.flush()
        ranges = [block.range_of(owner) for owner in owners]
        block.place_block(ranges, poses, [5, 5, 5])
        block.flush()
        assert np.array_equal(block.buffer.matrices()[:12], alone.buffer.matrices()[:12])
        assert [held.version for held in ranges] == [5, 5, 5]
        block.place(owners[1], poses[1], 5)
        assert block.flush() == 0, 'a pose placed as a block is the version place sees'

    def test_a_range_is_found_by_its_owner_and_a_new_range_moves_the_stamp(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=16)
        owner = Owner()
        assert palette.range_of(owner) is None
        before = palette.stamp
        palette.place(owner, pose(3, 1.0), 1)
        assert palette.range_of(owner).base == 0 and palette.stamp > before
        steady = palette.stamp
        palette.place(owner, pose(3, 2.0), 2)
        assert palette.stamp == steady, 'a pose that is written again moves no range'

    def test_the_boxes_of_a_stack_of_poses_are_those_of_each_pose(self):
        bars = [scenes.skinned_bar([np.eye(4), scenes.bend(angle)]).geometry for angle in (0.2, 0.7, 1.1)]
        stack = np.stack([bar.skin_pose()[0] for bar in bars])
        boxes = webgpuskin.posed_corners_stack(bars[0], stack)
        assert np.allclose(boxes, np.stack(webgpuskin.posed_corners_of(bars)))


class TestThePosesOfAFrame:
    """The poses a frame places are written together, as the GL palette's runs are."""

    @staticmethod
    def crowd(palette, count, joints=4, version=1):
        owners = [Owner() for _ in range(count)]
        for index, owner in enumerate(owners):
            palette.place(owner, pose(joints, index + 1), version)
        return owners

    def test_nothing_is_written_until_the_poses_are_flushed(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=64)
        self.crowd(palette, 3)
        assert palette.buffer.writes == []

    def test_the_poses_of_neighbouring_ranges_are_one_write(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=64)
        owners = self.crowd(palette, 10)
        assert palette.flush() == 1
        assert palette.buffer.writes == [(0, 10 * 4 * 64)]
        stored = palette.buffer.matrices()
        assert all((stored[index * 4:(index + 1) * 4] == index + 1).all() for index in range(10))
        for index, owner in enumerate(owners):
            palette.place(owner, pose(4, 100 + index), 2)
        assert palette.flush() == 1
        assert len(palette.buffer.writes) == 2
        assert (palette.buffer.matrices()[36:40] == 109).all()

    def test_a_flush_with_nothing_placed_writes_nothing(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=64)
        owners = self.crowd(palette, 3)
        palette.flush()
        for owner in owners:
            palette.place(owner, pose(4, 1.0), 1)
        assert palette.flush() == 0
        assert len(palette.buffer.writes) == 1

    def test_poses_with_a_range_between_them_that_did_not_change_are_two_writes(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=64)
        owners = self.crowd(palette, 3)
        palette.flush()
        palette.place(owners[0], pose(4, 50.0), 2)
        palette.place(owners[2], pose(4, 60.0), 2)
        assert palette.flush() == 2
        stored = palette.buffer.matrices()
        assert (stored[:4] == 50.0).all() and (stored[4:8] == 2.0).all() and (stored[8:12] == 60.0).all()

    def test_a_pose_placed_before_the_palette_grows_is_in_the_new_buffer(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=4)
        first, second = Owner(), Owner()
        palette.place(first, pose(3, 7.0), 1)
        palette.place(second, pose(3, 8.0), 1)
        palette.flush()
        stored = palette.buffer.matrices()
        assert (stored[:3] == 7.0).all() and (stored[3:6] == 8.0).all()

    def test_a_range_given_back_before_the_flush_is_not_written(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=64)
        gone = Owner()
        palette.place(gone, pose(4, 5.0), 1)
        del gone
        gc.collect()
        assert palette.flush() == 0


class TestTheVertices:
    def test_each_vertex_has_its_four_joints_then_its_four_weights(self):
        bar = scenes.skinned_bar().geometry
        data = np.frombuffer(webgpuskin.skin_vertex_data(bar), dtype=np.float32).reshape(-1, 8)
        assert len(data) == len(bar.positions)
        assert (data[:, :4] == bar.skin_joints).all()
        assert np.allclose(data[:, 4:], bar.skin_weights)
        assert webgpuskin.SKIN_LAYOUT.stride == 32

    def test_a_mesh_the_cpu_deforms_is_not_skinned_on_the_device(self):
        bar = scenes.skinned_bar().geometry
        assert webgpuskin.is_skinned(bar)
        bar.skin_on_gpu = False
        assert not webgpuskin.is_skinned(bar)
        assert not webgpuskin.is_skinned(scenes.lit(scenes.basenodes.Box()).geometry)

    def test_a_scope_row_names_the_first_joint_plus_one_and_zero_for_none(self):
        tail = bytes(range(80))
        assert webgpuskin.joint_scope(tail, None) == tail
        found = webgpuskin.joint_scope(tail, 12)
        assert found[:-4] == tail[:-4]
        assert np.frombuffer(found[-4:], dtype=np.float32)[0] == 13.0

    def test_the_box_of_a_posed_mesh_holds_the_pose(self):
        bar = scenes.skinned_bar([np.eye(4), scenes.bend(0.9)]).geometry
        corners = webgpuskin.posed_corners(bar)
        assert corners.shape == (8, 3)
        assert corners[:, 0].min() < -0.7, 'the bent half reaches out to the side'
        assert corners[:, 1].max() < 2.0


@pytest.fixture
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


SIZE = (64, 64)


def frames(children, count=3, **definition):
    with scene_context(children, size=SIZE, api='webgpu', ibl='off', **definition) as context:
        for _ in range(count):
            image = drawn_image(context)
        return context, image.astype(int)


@pytest.mark.usefixtures('webgpu_is_available')
def first_joints(draw):
    """The first joint (plus one, 0 where the mesh is not posed) of each figure a draw stands for: the end of its block or of each instance's record."""
    if draw.instanced:
        return [float(joint) for joint in np.frombuffer(draw.instance_blocks, dtype=np.float32).reshape(draw.instances, -1)[:, -1]]
    return [float(np.frombuffer(draw.block[-4:], dtype=np.float32)[0])]


class TestOnTheDevice:
    def test_a_posed_bar_is_drawn_bent_and_an_unposed_one_at_rest(self):
        _, bent = frames(scenes.a_skinned_bar_bent_at_the_middle())
        _, straight = frames(scenes.a_skinned_bar_before_it_is_posed())
        assert np.abs(bent - straight).max() > 60

    def test_a_new_pose_moves_the_picture_without_making_the_shape_again(self, monkeypatch):
        from OpenGLContext.passes import webgpupass

        made = []
        real = webgpupass.WebGPUPass.build_static
        monkeypatch.setattr(webgpupass.WebGPUPass, 'build_static', lambda self, device, shape: made.append(shape) or real(self, device, shape))
        children = scenes.a_skinned_bar_bent_at_the_middle()
        bar = children[-1]
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(3):
                bent = drawn_image(context).astype(int)
            pipelines = dict(context._webgpuPass._pipelines)
            bar.geometry.set_skin_matrices(np.array([np.eye(4), scenes.bend(-0.9)]))
            for _ in range(2):
                other = drawn_image(context).astype(int)
            assert np.abs(bent - other).max() > 60
            assert made.count(bar) == 1
            assert set(context._webgpuPass._pipelines) == set(pipelines)

    def test_the_draw_carries_the_first_joint_of_the_meshs_range(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        children = scenes.two_skinned_bars_in_two_poses()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            draws = [d for d in webgpu_pass(context).prepare(context).draws if d.skin is not None]
        bases = [joint - 1.0 for d in draws for joint in first_joints(d)]
        assert sorted(bases) == [0.0, 2.0], 'two bars of two joints, side by side in the palette'
        assert all(d.extras for d in draws), 'a posed tangent needs the second buffer'

    def test_shapes_of_one_posed_mesh_are_one_instanced_draw_in_its_range_of_the_palette(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.five_skinned_bars_of_one_mesh(), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            draws = webgpu_pass(context).prepare(context).draws
        (found,) = [d for d in draws if d.skin is not None]
        assert found.instanced and found.instances == 5
        records = np.frombuffer(found.instance_blocks, dtype=np.float32).reshape(5, -1)
        assert set(records[:, -1]) == {1.0}, 'each instance poses from the first joint of the mesh'

    def test_a_skinned_shape_of_placements_is_one_instanced_draw(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.a_skinned_bar_at_three_placements(), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            draws = webgpu_pass(context).prepare(context).draws
        (found,) = [d for d in draws if d.skin is not None]
        assert found.instanced and found.instances == 3

    def test_the_poses_of_every_figure_are_written_once_a_frame(self):
        children = scenes.skinned_bars_of_their_own(6)
        bars = [node.children[0].geometry for node in children if isinstance(node, scenes.basenodes.Transform)]
        with scene_context(children, size=SIZE, api='webgpu', ibl='off') as context:
            for _ in range(2):
                drawn_image(context)
            palette = context._webgpuPass.skin_palette()
            written = []
            real = palette.buffer.write
            palette.buffer.write = lambda data, offset=0: written.append((offset, len(data))) or real(data, offset)
            for index, bar in enumerate(bars):
                bar.set_skin_matrices(np.array([np.eye(4), scenes.bend(0.1 * index + 0.3)]))
            drawn_image(context)
        assert written == [(0, 6 * 2 * 64)], 'one write for six figures'

    def test_figures_of_one_build_share_a_mesh_and_are_one_instanced_draw_each_posed_from_its_own_joints(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.skinned_bars_of_their_own(6), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            draws = webgpu_pass(context).prepare(context).draws
        (found,) = [d for d in draws if d.skin is not None]
        assert found.instanced and found.instances == 6
        records = np.frombuffer(found.instance_blocks, dtype=np.float32).reshape(6, -1)
        assert list(records[:, -1]) == [1.0 + 2 * index for index in range(6)], 'each instance poses from the range of its own figure'

    def test_a_crowd_is_one_draw_made_from_the_table_of_its_figures_and_not_a_draw_for_each(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.skinned_bars_of_their_own(20), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            planned = webgpu_pass(context).prepare(context)
        assert planned.draws_of_shapes == []
        (found,) = [d for d in planned.draws if d.skin is not None]
        assert found.instanced and found.instances == 20

    def test_a_light_that_lights_one_figure_lights_that_figure_of_the_crowd(self):
        def crowd():
            children = scenes.skinned_bars_of_their_own(6)
            figures = [node for node in children if isinstance(node, scenes.basenodes.Transform)]
            figures[2].children.append(scenes.basenodes.PointLight(location=(0, 1, 2), color=(1, 0, 0), intensity=3.0, **{'global': False}))
            return [child for child in children if child not in figures[2:3]] + [figures[2]]

        _, together = frames(crowd())
        _, apart = frames(crowd(), instancing=False)
        assert np.abs(together - apart).max() <= 1
        _, plain = frames(scenes.skinned_bars_of_their_own(6))
        assert np.abs(together - plain).max() > 20, 'the light reaches the figure it is in'

    def test_a_figure_that_casts_no_shadow_is_not_in_the_shadows_of_the_crowd(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        children = scenes.the_shadows_of_skinned_bars_of_their_own(6)
        bars = [bar for node in children if isinstance(node, scenes.basenodes.Transform) for bar in node.children
                if getattr(getattr(bar, 'geometry', None), 'skin_joints', None) is not None]
        with scene_context(children, size=SIZE, api='webgpu', ibl='off', shadowCascades=2) as context:
            drawn_image(context)
            scenes.shadows_every_frame(context)
            bars[0].castShadow = False
            planned = webgpu_pass(context).prepare(context)
        assert {d.instances for layer in planned.layer_draws for d in layer if d.skin is not None} == {5}

    def test_the_instanced_figures_are_drawn_as_the_figures_one_at_a_time_are(self):
        _, together = frames(scenes.skinned_bars_of_their_own(6))
        _, apart = frames(scenes.skinned_bars_of_their_own(6), instancing=False)
        assert np.abs(together - apart).max() <= 1
        assert np.abs(together - frames(scenes.a_skinned_bar_before_it_is_posed())[1]).max() > 60

    def test_the_shadows_of_figures_of_one_build_are_one_instanced_draw_in_each_map(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.the_shadows_of_skinned_bars_of_their_own(5), size=SIZE, api='webgpu', ibl='off', shadowCascades=2) as context:
            drawn_image(context)
            scenes.shadows_every_frame(context)
            planned = webgpu_pass(context).prepare(context)
        assert planned.layer_draws
        for layer in planned.layer_draws:
            (posed,) = [d for d in layer if d.skin is not None]
            assert posed.instanced and posed.kind == 'shadow' and posed.instances == 5

    def test_the_instanced_shadows_are_cast_as_the_shadows_one_at_a_time_are(self):
        _, together = frames(scenes.the_shadows_of_skinned_bars_of_their_own(5), shadowCascades=2)
        _, apart = frames(scenes.the_shadows_of_skinned_bars_of_their_own(5), shadowCascades=2, instancing=False)
        assert np.abs(together - apart).max() <= 1
        floor = together[40:, :]
        assert (floor.sum(axis=2) < floor.sum(axis=2).max() * 0.6).any(), 'a dark patch on the floor'

    def test_a_mesh_that_is_not_posed_yet_has_no_joint(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.a_skinned_bar_before_it_is_posed(), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            (draw,) = [d for d in webgpu_pass(context).prepare(context).draws if d.skin is not None]
        assert first_joints(draw) == [0.0]

    def test_a_skinned_caster_is_drawn_by_its_own_pipeline_in_every_map(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        children = scenes.the_shadow_of_a_skinned_bar()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off', shadowCascades=2) as context:
            drawn_image(context)
            scenes.shadows_every_frame(context)
            planned = webgpu_pass(context).prepare(context)
        posed = [d for layer in planned.map_draws() for d in layer if d.skin is not None]
        assert posed and len(posed) == len(planned.layer_draws)
        assert all(d.kind == 'shadow' and (d.instances if d.instanced else 1) == 1 for d in posed), 'the one bar, once in each map'
        bar = next(d for d in planned.draws if d.skin is not None)
        (joint,) = first_joints(bar)
        for each in posed:
            # A map's record of a caster ends in its first joint, as an object block does.
            found = np.frombuffer(each.instance_blocks, dtype=np.float32)[16] if each.instanced else np.frombuffer(each.block[-4:], dtype=np.float32)[0]
            assert found == joint, 'each map poses the bar from its range'

    def test_a_pose_that_leaves_the_rest_boxs_shadow_is_still_cast(self):
        """The caster's box in the shadow maps is the posed bar's, so a bar bent out of its rest box is not culled from a map."""
        _, image = frames(scenes.the_shadow_of_a_skinned_bar(), shadowCascades=2)
        floor = image[40:, :]
        assert (floor.sum(axis=2) < floor.sum(axis=2).max() * 0.6).any(), 'a dark patch on the floor'

    def test_a_skinned_shape_in_wireframe_is_drawn_in_its_pose(self):
        _, bent = frames(scenes.a_skinned_bar_bent_at_the_middle(), shading='wireframe')
        _, rest = frames(scenes.a_skinned_bar_in_the_rest_pose(), shading='wireframe')
        assert np.abs(bent - rest).max() > 60

    def test_a_skinned_shape_in_wireframe_that_is_not_posed_yet_is_drawn_at_rest(self):
        _, unposed = frames(scenes.a_skinned_bar_before_it_is_posed(), shading='wireframe')
        _, rest = frames(scenes.a_skinned_bar_in_the_rest_pose(), shading='wireframe')
        assert np.abs(unposed - rest).max() <= 1

    def test_a_skinned_shape_as_points_is_drawn_in_its_pose(self):
        _, bent = frames(scenes.a_skinned_bar_bent_at_the_middle(), shading='point')
        _, rest = frames(scenes.a_skinned_bar_in_the_rest_pose(), shading='point')
        assert np.abs(bent - rest).max() > 60


class TestFreedRanges:
    """A range given back is reused for any mesh it can hold, joins the free ranges next to it, and gives the top of the palette back."""

    def palette(self):
        return webgpuskin.SkinPalette(Device(), capacity=64)

    def placed(self, palette, joints):
        """An owner placed with ``joints`` joints, and where."""
        owner = Owner()
        return owner, palette.place(owner, pose(joints, 1.0), 1)

    def test_a_range_is_split_for_a_mesh_with_fewer_joints(self):
        palette = self.palette()
        big, _at = self.placed(palette, 8)
        keep, _at = self.placed(palette, 2)
        del big
        gc.collect()
        small, at = self.placed(palette, 3)
        assert at == 0
        medium, at = self.placed(palette, 5)
        assert at == 3
        assert palette.used == 10, 'the palette grew past what the freed range held'
        assert keep is not None and small is not None and medium is not None

    def test_free_ranges_that_touch_are_one_range(self):
        palette = self.palette()
        owners = [self.placed(palette, 4)[0] for _ in range(4)]
        owners[0] = owners[1] = None
        gc.collect()
        wide, at = self.placed(palette, 8)
        assert at == 0
        assert palette.used == 16
        assert owners[2] is not None and wide is not None

    def test_free_ranges_that_touch_are_one_range_whichever_is_freed_last(self):
        palette = self.palette()
        owners = [self.placed(palette, 3)[0] for _ in range(4)]
        for index in (1, 0, 2):
            owners[index] = None
            gc.collect()
        wide, at = self.placed(palette, 9)
        assert at == 0
        assert owners[3] is not None and wide is not None

    def test_the_top_of_the_palette_is_given_back(self):
        palette = self.palette()
        first, _at = self.placed(palette, 4)
        second, _at = self.placed(palette, 4)
        del second
        gc.collect()
        palette.drain()
        assert palette.used == 4
        third, at = self.placed(palette, 2)
        assert at == 4
        assert first is not None and third is not None

    def test_a_free_range_that_is_too_small_is_left_for_a_smaller_mesh(self):
        palette = self.palette()
        small, _at = self.placed(palette, 2)
        keep, _at = self.placed(palette, 2)
        del small
        gc.collect()
        wide, at = self.placed(palette, 5)
        assert at == 4
        narrow, at = self.placed(palette, 2)
        assert at == 0
        assert keep is not None and wide is not None and narrow is not None

    def test_characters_of_many_sizes_streamed_in_and_out_do_not_grow_the_palette_without_limit(self):
        import random

        chooser = random.Random(7)
        palette = webgpuskin.SkinPalette(Device(), capacity=16)
        alive = []
        for _step in range(400):
            alive.append(self.placed(palette, chooser.randint(2, 40))[0])
            if len(alive) > 4:
                alive.pop(0)
        assert palette.generation <= 4, 'the buffer was made again %d times' % palette.generation
        assert palette.capacity <= 256


class TestARangeGivenBackOnAnotherThread:
    def test_the_free_ranges_are_changed_on_the_thread_that_flushes(self):
        import threading

        palette = webgpuskin.SkinPalette(Device(), capacity=16)
        owner = Owner()
        palette.place(owner, pose(4, 1.0), 1)
        keep = Owner()
        palette.place(keep, pose(4, 1.0), 1)

        def drop():
            nonlocal owner
            owner = None
            gc.collect()

        thread = threading.Thread(target=drop)
        thread.start()
        thread.join()
        assert palette._free == [], 'the finalizer changed the free ranges from its own thread'
        palette.flush()
        assert palette._free == [(0, 4)]

    def test_a_range_given_back_elsewhere_is_taken_by_the_next_mesh_without_a_flush(self):
        import threading

        palette = webgpuskin.SkinPalette(Device(), capacity=16)
        holder = [Owner()]
        palette.place(holder[0], pose(4, 1.0), 1)
        keep = Owner()
        palette.place(keep, pose(4, 1.0), 1)

        def drop():
            holder.clear()
            gc.collect()

        thread = threading.Thread(target=drop)
        thread.start()
        thread.join()
        assert palette.place(Owner(), pose(4, 2.0), 1) == 0

    def test_the_stamp_counts_a_range_given_back_elsewhere_once_it_is_read(self):
        import threading

        palette = webgpuskin.SkinPalette(Device(), capacity=16)
        holder = [Owner()]
        palette.place(holder[0], pose(4, 1.0), 1)
        before = palette.stamp

        def drop():
            holder.clear()
            gc.collect()

        thread = threading.Thread(target=drop)
        thread.start()
        thread.join()
        assert palette.stamp == before + 1

