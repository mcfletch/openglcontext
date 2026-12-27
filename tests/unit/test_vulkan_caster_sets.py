"""The single casters of a shadow map are one draw, recorded by one call (``WebGPUPass.encode_caster_run``, ``RenderPassEncoder.draw_mesh_set``,
``passes/webgpucasters.py``)."""
import contextlib

import numpy as np
import pytest

from OpenGLContext.passes import webgpucasters, webgpuscene, webgpushadow
from OpenGLContext.testing.scaling import check_scaling

# --- the columns: no device -------------------------------------------------


def box_corners(centre, half=0.5):
    """The eight corners of a box about ``centre``, in a world."""
    offsets = np.array([[x, y, z] for x in (-half, half) for y in (-half, half) for z in (-half, half)])
    return np.asarray(centre, dtype=np.float64) + offsets


def world_at(x, y=0.0, z=0.0):
    world = np.eye(4)
    world[3, :3] = (x, y, z)
    return world


def look_down_z():
    """A light's view and projection that see the casters within a few metres of the z axis, from 10 m up it, row-vector."""
    view = np.eye(4)
    view[3, 2] = -10.0
    projection = np.zeros((4, 4))
    projection[0, 0] = projection[1, 1] = 0.2
    projection[2, 2] = -0.1
    projection[3, 2] = -1.0
    projection[3, 3] = 1.0
    return view, projection


def columns_of(positions, tail=b''):
    return webgpucasters.CasterColumns.of([
        (('template', index), index, world_at(x), box_corners((x, 0.0, 0.0)), tail) for index, x in enumerate(positions)])


def test_a_map_sees_the_casters_inside_its_frustum_and_not_the_ones_beside_it():
    view, projection = look_down_z()
    columns = columns_of([0.0, 2.0, 40.0, -2.0, -40.0])
    found = columns.seen(view, projection, webgpuscene.OBJECT_BYTES)
    assert found.rows.tolist() == [0, 1, 3]
    assert found.members.tolist() == [0, 1, 3]


def test_a_map_that_sees_no_caster_has_none():
    view, projection = look_down_z()
    assert columns_of([40.0, -40.0]).seen(view, projection, 256) is None
    assert columns_of([]).seen(view, projection, 256) is None


def test_the_block_of_a_caster_is_its_model_view_in_the_lights_view_and_nothing_else():
    view, projection = look_down_z()
    stride = 256
    columns = columns_of([0.0, 2.0])
    found = columns.seen(view, projection, stride)
    assert len(found.blocks) == 2 * stride
    for index, x in enumerate((0.0, 2.0)):
        block = found.blocks[index * stride:(index + 1) * stride]
        assert block[:webgpuscene.OBJECT_BYTES] == webgpuscene.pack_depth_object(np.dot(world_at(x), view))
        assert not any(block[webgpuscene.OBJECT_BYTES:])


def test_a_caster_that_keeps_the_end_of_its_own_block_has_it_in_the_block():
    view, projection = look_down_z()
    tail = bytes(range(1, 13))
    found = columns_of([0.0], tail=bytes(100) + tail).seen(view, projection, 256)
    assert found.blocks[webgpuscene.OBJECT_BYTES - 12:webgpuscene.OBJECT_BYTES] == tail
    assert found.blocks[:webgpuscene.OBJECT_BYTES - 12] == webgpuscene.pack_depth_object(np.dot(world_at(0.0), view))[:-12]


def batch_of(positions, joints=None):
    """``(mesh, worlds, joints, boxes, skin)`` of casters of one mesh along the x axis."""
    worlds = np.array([world_at(x) for x in positions])
    boxes = np.array([box_corners((x, 0.0, 0.0)) for x in positions])
    return ('mesh', worlds, None if joints is None else np.asarray(joints, dtype=np.float32), boxes, None if joints is None else 'skin')


def test_the_casters_of_a_batch_a_map_sees_are_the_records_a_map_draws_of_them_one_batch_at_a_time():
    """Each batch's records are those of ``caster_views`` over the batch's boxes in the frustum, for any number of batches."""
    view, projection = look_down_z()
    batches = [batch_of([0.0, 2.0, 40.0, -2.0], [1.0, 2.0, 3.0, 4.0]), batch_of([-40.0, 40.0]), batch_of([0.5, -0.5, 60.0])]
    columns = webgpucasters.CasterColumns.of([('template', 'key', world_at(1.0), box_corners((1.0, 0.0, 0.0)), b'')], batches)
    found = columns.seen(view, projection, 256)
    assert found.rows.tolist() == [0]
    assert [(mesh, skin, count) for mesh, skin, count, _records in found.batches] == [('mesh', 'skin', 3), ('mesh', None, 2)]
    for (_mesh, _skin, _count, records), (_name, worlds, joints, boxes, _) in zip(found.batches, [batches[0], batches[2]], strict=True):
        seen = webgpushadow.inside_frustum(boxes, view, projection)
        assert records == webgpuscene.caster_views(worlds[seen], view, None if joints is None else joints[seen])


def test_a_map_that_sees_only_some_of_a_set_has_draws_for_those():
    view, projection = look_down_z()
    columns = webgpucasters.CasterColumns.of([], [batch_of([40.0, -40.0]), batch_of([0.0])])
    found = columns.seen(view, projection, 256)
    assert len(found.rows) == 0 and found.blocks == b''
    assert [count for _mesh, _skin, count, _records in found.batches] == [1]


def test_casters_with_one_key_are_drawn_as_one_template():
    columns = webgpucasters.CasterColumns.of([
        ('a', 'one', world_at(0.0), box_corners((0, 0, 0)), b''), ('b', 'two', world_at(1.0), box_corners((1, 0, 0)), b''),
        ('c', 'one', world_at(2.0), box_corners((2, 0, 0)), b'')])
    assert columns.templates == ['a', 'b']
    assert columns.template_of.tolist() == [0, 1, 0]


def test_columns_that_disagree_in_length_are_refused():
    with pytest.raises(ValueError):
        webgpucasters.CasterColumns(['a'], np.zeros(2), np.zeros((1, 4, 4)), np.zeros((1, 8, 3)), np.zeros((1, 12)))
    with pytest.raises(ValueError):
        webgpucasters.CasterColumns(['a'], np.zeros(1), np.zeros((3, 4, 4)), np.zeros((3, 8, 3)), np.zeros((1, 12)), [webgpucasters.Batch('m', None, 2, 3)])


@pytest.mark.parametrize('alignment, stride', [(256, 256), (64, 256), (16, 208), (1, 208)])
def test_objects_are_a_stride_apart_that_the_device_binds_at(alignment, stride):
    assert webgpucasters.object_stride(alignment) == stride


# --- on a Vulkan device -------------------------------------------------------

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import encoders as vulkan_encoders  # noqa: E402 after the skip
from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.passes import webgpupass  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (96, 96)


@pytest.fixture
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def casters(count=6):
    """A sun, a floor and ``count`` spheres of radii of their own, which no two share a mesh and so none is drawn instanced."""
    floor = scenes.lit(basenodes.Box(size=(12.0, 0.2, 12.0)), (0.6, 0.6, 0.6))
    shapes = [basenodes.Transform(translation=(-3.0 + 1.2 * index, 0.6, 0.0), children=[
        scenes.lit(basenodes.Sphere(radius=0.3 + 0.02 * index), scenes.tint(index, count))]) for index in range(count)]
    return [scenes.sun(), basenodes.Transform(translation=(0.0, -0.6, 0.0), children=[floor]), *shapes]


def picture(nodes=None, **definition):
    with scene_context(nodes or casters(), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2, **definition) as context:
        for _ in range(3):
            drawn_image(context)
        image = drawn_image(context).astype(int)
        assert not context.windowsystem.device.messages
    return image


def test_the_casters_of_a_map_are_one_draw_and_one_call_records_them(available, monkeypatch):
    recorded = []
    original = vulkan_encoders._VulkanRenderEncoder.draw_mesh_set
    monkeypatch.setattr(vulkan_encoders._VulkanRenderEncoder, 'draw_mesh_set',
                        lambda self, shared, meshes, members, offset, stride: recorded.append(len(members)) or original(self, shared, meshes, members, offset, stride))
    with scene_context(casters(), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2) as context:
        drawn_image(context)
        scenes.shadows_every_frame(context)
        planned = webgpu_pass(context).prepare(context)
        runs = [draw for layer in planned.layer_draws for draw in layer if draw.kind == 'shadow_set']
        assert runs and len(runs) == len(planned.layer_draws)
        assert all(len(draw) >= 6 for draw in runs)
        drawn_image(context)
    assert recorded and max(recorded) >= 6


def test_the_draws_a_pass_makes_for_its_maps_do_not_grow_with_the_casters_they_see(available):
    """The draws a frame's maps ask the encoder to visit are one a map however many casters it sees (counted over eight casters and thirty-two)."""
    with contextlib.ExitStack() as stack:
        def prepare(count):
            context = stack.enter_context(scene_context(casters(count), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2))
            drawn_image(context)
            scenes.shadows_every_frame(context)
            pool = webgpu_pass(context)
            return lambda: sum(len(layer) for layer in pool.prepare(context).layer_draws)
        found = check_scaling(prepare, n=8, most=1.0, measure='count')
    assert found.ratio == 1.0


def test_a_picture_with_the_casters_recorded_as_a_set_is_the_picture_with_them_recorded_one_at_a_time(available, monkeypatch):
    together = picture()
    assert together.max() > 60
    monkeypatch.setattr(WebGPUPass, 'MESH_PLANS', False)
    alone = picture()
    assert np.abs(together - alone).max() == 0


def test_a_picture_is_the_same_where_the_device_records_no_set_natively(available, monkeypatch):
    native = picture()
    monkeypatch.setattr(vulkan_encoders, 'NATIVE', None)
    assert np.abs(native - picture()).max() == 0


def test_a_native_loop_with_no_call_for_sets_leaves_them_to_the_device(available, monkeypatch):
    real = vulkan_encoders.NATIVE
    if real is None:
        pytest.skip('the native loop is not installed')

    class Older:
        def __getattr__(self, name):
            if name == 'record_mesh_set':
                raise AttributeError(name)
            return getattr(real, name)

    native = picture()
    monkeypatch.setattr(vulkan_encoders, 'NATIVE', Older())
    assert np.abs(native - picture()).max() == 0


def test_a_map_draws_the_same_blocks_as_the_casters_drawn_one_at_a_time(available):
    """The blocks a run holds, read as the draws of one caster each, are what one draw to each caster made."""
    with scene_context(casters(), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2) as context:
        drawn_image(context)
        scenes.shadows_every_frame(context)
        planned = webgpu_pass(context).prepare(context)
        for layer, run in zip(planned.layer_draws, planned.map_draws(), strict=True):
            drawn = [draw for draw in layer if draw.kind == 'shadow_set']
            assert drawn
            assert len(run) == sum(len(each) for each in drawn)
            assert all(len(draw.block) == webgpuscene.OBJECT_BYTES and draw.kind == 'shadow' for draw in run)
            matrices = np.frombuffer(b''.join(draw.block[:64] for draw in run), dtype=np.float32).reshape(-1, 4, 4)
            assert np.isfinite(matrices).all() and np.abs(matrices).max() > 0


def test_the_draws_of_a_still_scene_are_not_made_again(available):
    with scene_context(casters(), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2) as context:
        for _ in range(3):
            drawn_image(context)
        pool = webgpu_pass(context)
        made = pool._shadow_memory.casters
        drawn_image(context)
        assert pool._shadow_memory.casters is made


def test_the_columns_of_casters_that_stand_still_are_made_once_and_again_where_one_moves(available):
    nodes = casters()
    mover = nodes[-1]
    with scene_context(nodes, size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2) as context:
        for _ in range(3):
            drawn_image(context)
        pool = webgpu_pass(context)
        scenes.shadows_every_frame(context)
        pool.prepare(context)
        kept = pool._steady_casters
        assert kept is not None and len(kept[3]) == 7
        pool.prepare(context)
        assert pool._steady_casters[3] is kept[3], 'the same meshes at the same places are not made into columns again'
        mover.translation = (2.0, 0.6, 0.0)
        pool.prepare(context)
        assert pool._steady_casters[3] is not kept[3]
        assert len(pool._steady_casters[3]) == 6, 'the caster that moved is not one of the columns of casters that stand still'


def props(places=((-2.0, 1.2, 1.0), (2.0, 1.2, 1.0))):
    """A shape drawn at two placements, over the casters that stand still."""
    from OpenGLContext.scenegraph.instancedshape import InstancedShape

    placed = np.tile(np.eye(4, dtype='f'), (len(places), 1, 1))
    placed[:, 3, :3] = places
    return InstancedShape(geometry=basenodes.Box(size=(0.6, 0.6, 0.6)), appearance=basenodes.Appearance(material=basenodes.Material()), placements=placed)


@pytest.mark.parametrize('instancing', [True, False])
def test_a_shape_of_placements_that_stands_still_is_in_the_columns_made_once(available, instancing):
    shape = props()
    with scene_context([*casters(), shape], size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2, instancing=instancing) as context:
        for _ in range(3):
            drawn_image(context)
        pool = webgpu_pass(context)
        scenes.shadows_every_frame(context)
        pool.prepare(context)
        kept = pool._steady_casters[3]
        assert len(kept) == 9
        assert any(np.allclose(world[3, :3], (2.0, 1.2, 1.0)) for world in kept.worlds)
        pool.prepare(context)
        assert pool._steady_casters[3] is kept
        shape.placements[1, 3, 0] = 1.0     # the array the node holds, edited in place: nothing is announced
        for expected in (7, 7):
            pool.prepare(context)
            assert len(pool._steady_casters[3]) == expected, 'placements that changed are not among the casters that stand still'
        for _ in range(webgpupass.STILL_FRAMES):
            pool.prepare(context)
        assert len(pool._steady_casters[3]) == 9
        assert any(np.allclose(world[3, :3], (1.0, 1.2, 1.0)) for world in pool._steady_casters[3].worlds)


def test_the_shadows_of_placements_are_the_same_kept_and_made_each_frame(available, monkeypatch):
    def drawn():
        with scene_context([*casters(), props()], size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2) as context:
            for _ in range(4):
                image = drawn_image(context)
        return image.astype(int)

    kept = drawn()
    monkeypatch.setattr(WebGPUPass, 'steady_casters', lambda self, plain: (self.steady_columns([], (True, 4)), plain))
    assert np.abs(kept - drawn()).max() == 0


def test_a_picture_is_the_same_with_the_columns_of_casters_that_stand_still_made_each_frame(available, monkeypatch):
    kept = picture()
    original = WebGPUPass.steady_casters

    def always(self, plain):
        self._steady_casters = None
        return original(self, plain)

    monkeypatch.setattr(WebGPUPass, 'steady_casters', always)
    assert np.abs(kept - picture()).max() == 0


def test_the_plans_of_a_set_are_given_back_to_the_native_loop_as_they_are_let_go(available):
    native = vulkan_encoders.NATIVE
    if native is None or not hasattr(native, 'held_plans'):
        pytest.skip('the native loop has no table of plans')
    import gc

    gc.collect()    # the plans of passes that earlier tests left to be let go
    before = native.held_plans()
    with scene_context(casters(), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True, shadowCascades=2) as context:
        for _ in range(3):
            drawn_image(context)
        assert native.held_plans() > before
    del context     # the pass, with every plan of its groups, is let go with its context
    gc.collect()
    assert native.held_plans() == before


def test_the_native_loop_refuses_a_member_that_is_not_a_template_and_a_plan_that_was_let_go():
    native = vulkan_encoders.NATIVE
    if native is None or not hasattr(native, 'record_mesh_set'):
        pytest.skip('the native loop has no call for sets')
    number = native.register_plan(1, 2, 3, [4], 5)
    try:
        args = np.zeros((1, 3), dtype=np.int32)
        take = np.array([number], dtype=np.uint32)
        lists = np.zeros(1, dtype=np.uint32)
        with pytest.raises(IndexError):
            native.record_mesh_set(0, 0, 0, [], take, lists, args, np.array([1], dtype=np.uint32), 0, 256)
    finally:
        native.release_plans([number])
    with pytest.raises(RuntimeError):
        native.record_mesh_set(0, 0, 0, [], np.array([number], dtype=np.uint32), np.zeros(1, dtype=np.uint32), np.zeros((1, 3), dtype=np.int32),
                               np.array([0], dtype=np.uint32), 0, 256)


def test_the_native_loop_refuses_offsets_that_do_not_fit_32_bits_and_templates_with_a_negative_count():
    native = vulkan_encoders.NATIVE
    if native is None or not hasattr(native, 'record_mesh_set'):
        pytest.skip('the native loop has no call for sets')
    number = native.register_plan(1, 2, 3, [4], 5)
    try:
        take, lists = np.array([number], dtype=np.uint32), np.zeros(1, dtype=np.uint32)
        members = np.zeros(3, dtype=np.uint32)
        with pytest.raises(ValueError, match='32 bits'):
            native.record_mesh_set(0, 0, 0, [], take, lists, np.zeros((1, 3), dtype=np.int32), members, 0, 1 << 31)
        with pytest.raises(ValueError, match='32 bits'):
            native.record_mesh_set(0, 0, 0, [], take, lists, np.zeros((1, 3), dtype=np.int32), members, (1 << 32) - 2, 1)
        for negative in ([-6, 0, 0], [6, -1, 0]):
            with pytest.raises(ValueError, match='negative'):
                native.record_mesh_set(0, 0, 0, [], take, lists, np.array([negative], dtype=np.int32), members, 0, 256)
    finally:
        native.release_plans([number])


def test_the_native_loop_refuses_a_null_device_and_does_not_abort():
    native = vulkan_encoders.NATIVE
    if native is None or not hasattr(native, 'record_mesh_set'):
        pytest.skip('the native loop has no call for sets')
    number = native.register_plan(1, 2, 3, [4], 5)
    try:
        with pytest.raises(ValueError, match='null'):
            native.record_mesh_set(0, 0, 0, [], np.array([number], dtype=np.uint32), np.zeros(1, dtype=np.uint32),
                                   np.array([[6, 0, 0]], dtype=np.int32), np.zeros(1, dtype=np.uint32), 0, 256)
        with pytest.raises(ValueError, match='null'):
            native.record_runs(0, 0, 0, [], [], 16)
    finally:
        native.release_plans([number])

