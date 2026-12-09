"""The draws of meshes a pass records together, each with the plan made for its static, are the draws it records one at a time
(``WebGPUPass.mesh_plan``, ``RenderPassEncoder.draw_meshes``)."""
import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.backends.vulkan import device as vulkan_device  # noqa: E402 after the skip
from OpenGLContext.passes.renderpass import webgpu_pass  # noqa: E402 after the skip
from OpenGLContext.passes.webgpupass import WebGPUPass  # noqa: E402 after the skip
from OpenGLContext.scenegraph import basenodes  # noqa: E402 after the skip
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip
from tests.unit import webgpu_scenes as scenes  # noqa: E402 after the skip

SIZE = (96, 96)


@pytest.fixture(autouse=True)
def available(monkeypatch):
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')


def scene():
    """Two skinned bars in two poses, a mirrored one, and spheres and a box of materials of their own."""
    figures = scenes.two_skinned_bars_in_two_poses()
    mirrored = basenodes.Transform(translation=(0.0, 0.0, -1.0), scale=(-0.5, 0.5, 0.5), children=[scenes.skinned_bar([np.eye(4), scenes.bend(0.4)])])
    plain = [basenodes.Transform(translation=(-2.0 + 2.0 * n, -1.6, 0.0), children=[
        scenes.lit(basenodes.Sphere(radius=0.4) if n % 2 else basenodes.Box(size=(0.6, 0.6, 0.6)), scenes.tint(n, 3))]) for n in range(3)]
    texture = basenodes.PixelTexture(image=[2, 2, 3, 0xFF0000, 0x00FF00, 0x0000FF, 0xFFFF00])
    painted = basenodes.Shape(appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(1, 1, 1), baseTexture=texture)),
                              geometry=basenodes.Box(size=(0.5, 0.5, 0.5)))
    return [*figures, mirrored, *plain, basenodes.Transform(translation=(2.0, 1.6, 0.0), children=[painted])]


def picture(**definition):
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off', **definition) as context:
        for _ in range(3):
            drawn_image(context)
        image = drawn_image(context).astype(int)
        assert not context.windowsystem.device.messages
    return image


@pytest.mark.parametrize('definition', [{}, {'shadows': True}, {'rayTracedShadows': True, 'rayTracedOcclusion': True}, {'temporalAA': 'taa'}],
                         ids=['plain', 'shadows', 'traced', 'taa'])
def test_meshes_recorded_together_are_the_picture_of_meshes_recorded_one_at_a_time(monkeypatch, definition):
    together = picture(**definition)
    monkeypatch.setattr(WebGPUPass, 'MESH_PLANS', False)
    alone = picture(**definition)
    assert together.max() > 60
    assert np.abs(together - alone).max() == 0


def test_meshes_are_recorded_by_the_calls_that_record_them_together(monkeypatch):
    calls = []
    original = vulkan_device._VulkanRenderEncoder.draw_meshes
    monkeypatch.setattr(vulkan_device._VulkanRenderEncoder, 'draw_meshes', lambda self, shared, draws: calls.append(len(draws)) or original(self, shared, draws))
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        assert sum(calls) >= 6


def test_meshes_are_the_same_picture_where_the_device_records_none_natively(monkeypatch):
    native = picture()
    monkeypatch.setattr(vulkan_device, 'NATIVE', None)
    assert np.abs(native - picture()).max() == 0


def test_a_still_scene_has_its_plans_made_once():
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        pool = webgpu_pass(context)
        held = dict(pool._groups.plans)
        drawn_image(context)
        assert set(pool._groups.plans) == set(held)
        assert all(pool._groups.plans[key] is plan for key, plan in held.items())


def test_a_native_loop_with_no_call_for_meshes_leaves_them_to_the_device(monkeypatch):
    """A build of ``native/render_core`` from before ``record_meshes`` still records the runs, and the meshes are bound one at a time."""
    real = vulkan_device.NATIVE
    if real is None:
        pytest.skip('the native loop is not installed')

    class Older:
        def __getattr__(self, name):
            if name == 'record_meshes':
                raise AttributeError(name)
            return getattr(real, name)

    native = picture()
    monkeypatch.setattr(vulkan_device, 'NATIVE', Older())
    assert np.abs(native - picture()).max() == 0


def test_plans_of_draws_no_frame_has_made_lately_are_let_go_and_made_again_by_the_next_that_draws_them():
    from OpenGLContext.passes import webgpupass

    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        before = drawn_image(context).astype(int)
        pool = webgpu_pass(context)
        made = [key for key in pool._groups.plans if key[0] == 'mesh']
        assert made
        pool._frames += webgpupass.GROUP_FRAMES + 1
        pool.let_go_groups()
        assert not [key for key in pool._groups.plans if key[0] == 'mesh']
        after = drawn_image(context).astype(int)
        assert set(key for key in pool._groups.plans if key[0] == 'mesh') == set(made)
    assert np.abs(before - after).max() == 0


def test_a_draw_names_its_static_and_does_not_hold_it():
    """A draw a pass keeps (a shadow map's casters are compared with the next frame's) must not keep a shape's mesh alive: a mesh that changed is let go."""
    from OpenGLContext.passes.webgpupass import _Static

    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        planned = webgpu_pass(context).prepare(context)
        draws = [each for each in planned.draws if each.kind == 'mesh']
        assert draws and all(each.token is not None for each in draws)
        assert not [value for each in draws for value in vars(each).values() if isinstance(value, _Static)]


def test_the_native_loop_holds_a_device_while_it_lives():
    """Its function pointers are held by the device's handle, which a device made after it may be given again by another driver."""
    native = vulkan_device.NATIVE
    if native is None or not hasattr(native, 'loaded_devices'):
        pytest.skip('the native loop is not installed, or is one with no table of devices')
    before = native.loaded_devices()
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        assert native.loaded_devices() == before + 1
        assert context.windowsystem.device is not None
    assert native.loaded_devices() == before


def test_the_draws_of_a_crowd_name_their_static_and_do_not_hold_it():
    from OpenGLContext.passes.webgpupass import _Static
    from tests.unit.test_vulkan_settled_with_crowds import crowd, statics

    with scene_context([scenes.sun(), *statics(4), *crowd()], size=SIZE, api='vulkan', software=True, ibl='off') as context:
        for _ in range(3):
            drawn_image(context)
        pool = webgpu_pass(context)
        for fresh in (False, True):
            if fresh:
                pool._crowd_rows.forget()
            planned = pool.prepare(context)
            groups = [each for each in planned.draws if each.instanced and each.run_key is None]
            assert groups and all(each.token is not None for each in groups)
            assert not [value for each in groups for value in vars(each).values() if isinstance(value, _Static)]


def test_the_draws_of_a_shadow_map_have_plans_of_their_own(monkeypatch):
    kinds = []
    real = WebGPUPass.make_mesh_plan
    monkeypatch.setattr(WebGPUPass, 'make_mesh_plan', lambda self, device, system, draw, palette: kinds.append(draw.kind) or real(self, device, system, draw, palette))
    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True) as context:
        drawn_image(context)
        assert webgpu_pass(context).shadow_passes_drawn > 0
    assert 'shadow' in kinds and 'mesh' in kinds


def moving_scene():
    """A sphere and a skinned bar on transforms the test moves, in front of a dark scene."""
    mover = basenodes.Transform(translation=(0.0, 0.0, 0.0), children=[
        scenes.lit(basenodes.Sphere(radius=0.6), (1.0, 1.0, 1.0), emissiveColor=(1.0, 1.0, 1.0))])
    return mover, [scenes.sun(), mover, *scenes.two_skinned_bars_in_two_poses()]


def moved_picture():
    """The picture of a frame after the sphere moved."""
    mover, children = moving_scene()
    with scene_context(children, size=SIZE, api='vulkan', software=True, ibl='off', temporalAA='taa') as context:
        for _ in range(3):
            drawn_image(context)
        mover.translation = (0.4, 0.0, 0.0)
        image = drawn_image(context).astype(int)
        assert not context.windowsystem.device.messages
    return image


def test_the_draws_of_shapes_that_moved_are_recorded_with_the_plans_of_their_statics(monkeypatch):
    """A moving shape's draw of the motion pass names its static's token, so that it is recorded together with the others and not by a call of its own."""
    seen = []
    original = WebGPUPass.plan_motion

    def spy(self, planned, draws, model_view, projection):
        original(self, planned, draws, model_view, projection)
        seen.extend(planned.motion_draws)

    monkeypatch.setattr(WebGPUPass, 'plan_motion', spy)
    together = moved_picture()
    singles = [draw for draw in seen if not draw.instanced and draw.run_key is None and draw.wire is None]
    assert singles and all(draw.token is not None for draw in singles)
    monkeypatch.setattr(WebGPUPass, 'MESH_PLANS', False)
    alone = moved_picture()
    assert np.abs(together - alone).max() == 0


def test_the_plans_of_a_still_scene_are_the_same_objects_after_the_bind_groups_are_pruned():
    """Letting go of groups nothing asked for does not make a set of casters again while its groups are in use."""
    from OpenGLContext.passes import webgpupass

    with scene_context(scene(), size=SIZE, api='vulkan', software=True, ibl='off', shadows=True) as context:
        for _ in range(3):
            drawn_image(context)
        pool = webgpu_pass(context)
        table = pool._groups
        held = dict(table.plans)
        sets = [pool._steady_casters[3].resolved] if pool._steady_casters is not None else []
        for _ in range(webgpupass.GROUP_FRAMES + 2):
            drawn_image(context)
        assert pool._groups is table
        assert all(table.plans.get(key) is plan for key, plan in held.items())
        assert [pool._steady_casters[3].resolved] == sets if sets else True
