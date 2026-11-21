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
        assert palette.buffer.writes == [(0, 3 * 64)]
        assert palette.place(owner, pose(3, 1.0), 1) == 0
        assert len(palette.buffer.writes) == 1, 'the same pose is not written twice'
        assert palette.place(owner, pose(3, 2.0), 2) == 0
        assert len(palette.buffer.writes) == 2
        assert (palette.buffer.matrices()[:3] == 2.0).all()

    def test_each_mesh_has_a_range_of_its_own(self):
        palette = webgpuskin.SkinPalette(Device(), capacity=16)
        first, second = Owner(), Owner()
        assert palette.place(first, pose(3, 1.0), 1) == 0
        assert palette.place(second, pose(5, 2.0), 1) == 3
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
        palette.place(grown, pose(4, 1.0), 2)
        assert palette.place(neighbour, pose(2, 5.0), 1) == 0, 'the range the mesh left'
        del grown
        gc.collect()
        assert palette.place(Owner(), pose(2, 6.0), 1) != 0, 'the neighbour still holds it'

    def test_a_palette_that_outgrows_its_buffer_fills_the_new_one_from_what_was_written(self):
        device = Device()
        palette = webgpuskin.SkinPalette(device, capacity=4)
        first, second = Owner(), Owner()
        palette.place(first, pose(3, 7.0), 1)
        before = palette.buffer
        palette.place(second, pose(3, 8.0), 1)
        assert palette.buffer is not before and palette.generation == 1
        assert palette.capacity == 8
        stored = palette.buffer.matrices()
        assert (stored[:3] == 7.0).all() and (stored[3:6] == 8.0).all()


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
        bases = [np.frombuffer(d.block[-4:], dtype=np.float32)[0] - 1.0 for d in draws]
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

    def test_a_mesh_that_is_not_posed_yet_has_no_joint(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        with scene_context(scenes.a_skinned_bar_before_it_is_posed(), size=SIZE, api='webgpu', ibl='off') as context:
            drawn_image(context)
            (draw,) = [d for d in webgpu_pass(context).prepare(context).draws if d.skin is not None]
        assert np.frombuffer(draw.block[-4:], dtype=np.float32)[0] == 0.0

    def test_a_skinned_caster_is_drawn_alone_by_its_own_pipeline_in_every_map(self):
        from OpenGLContext.passes.renderpass import webgpu_pass

        children = scenes.the_shadow_of_a_skinned_bar()
        with scene_context(children, size=SIZE, api='webgpu', ibl='off', shadowCascades=2) as context:
            drawn_image(context)
            planned = webgpu_pass(context).prepare(context)
        posed = [d for layer in planned.layer_draws for d in layer if d.skin is not None]
        assert posed and len(posed) == len(planned.layer_draws)
        assert all(not d.instanced and d.kind == 'shadow' for d in posed)
        bar = next(d for d in planned.draws if d.skin is not None)
        assert all(d.block[-4:] == bar.tail[-4:] for d in posed), 'each map poses the bar from its range'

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
