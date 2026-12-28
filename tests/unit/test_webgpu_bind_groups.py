"""The bind groups of a device frame: each is made once, however many draws and pipelines read it."""
import collections

import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.render.batcheddraws import MeshPlan
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def two_pipelines():
    """A solid box beside one drawn from both sides: two lit pipelines that read one environment."""
    open_box = basenodes.IndexedFaceSet(
        coord=basenodes.Coordinate(point=[(-3, -1, 0), (-1.5, -1, 0), (-2, 1, 0)]),
        coordIndex=[0, 1, 2, -1], solid=False)
    return [scenes.sun(), scenes.lit(basenodes.Box(size=(1.5, 1.5, 1.5))), scenes.lit(open_box)]


#: The group of the environment textures, which every lit pipeline of a view reads alike.
ENVIRONMENT = 3


def test_a_group_a_frame_had_not_kept_is_made_once_for_all_that_read_it(monkeypatch):
    with scene_context(two_pipelines(), size=(32, 32), api='webgpu', ibl='off', shadows=False) as context:
        for _ in range(3):
            drawn_image(context)
        device = context.windowsystem.device
        made = collections.Counter()
        create = device.create_bind_group

        def counting(pipeline, index, entries):
            made[index] += 1
            return create(pipeline, index, entries)

        monkeypatch.setattr(device, 'create_bind_group', counting)
        # As a view drawn every other frame finds the table: its groups are not in it.
        context._webgpuPass.forget_bindings()
        drawn_image(context)
        assert made[ENVIRONMENT] == 1, dict(made)


def mapped(x, colour):
    texture = basenodes.PixelTexture(image=[1, 1, 3, colour])
    appearance = basenodes.Appearance(material=basenodes.Material(), texture=texture)
    return basenodes.Transform(translation=(x, 0.0, 0.0), children=[basenodes.Shape(geometry=basenodes.Box(), appearance=appearance)])


def test_a_group_asked_for_every_few_frames_is_kept_between_them(monkeypatch):
    first, second = mapped(-1.5, 0xFF0000), mapped(1.5, 0x0000FF)
    with scene_context([scenes.sun(), first, second], size=(32, 32), api='webgpu', ibl='off', shadows=False) as context:
        scene = context.getSceneGraph()
        both = list(scene.children)
        for _ in range(3):
            drawn_image(context)
        scene.children = both[:-1]
        for _ in range(3):
            drawn_image(context)
        device = context.windowsystem.device
        made = collections.Counter()
        create = device.create_bind_group

        def counting(pipeline, index, entries):
            made[index] += 1
            return create(pipeline, index, entries)

        monkeypatch.setattr(device, 'create_bind_group', counting)
        scene.children = both
        drawn_image(context)
        assert not made, dict(made)


def test_a_group_nothing_asks_for_is_let_go_after_a_while():
    from OpenGLContext.passes import devicepipelines

    first, second = mapped(-1.5, 0xFF0000), mapped(1.5, 0x0000FF)
    with scene_context([scenes.sun(), first, second], size=(32, 32), api='webgpu', ibl='off', shadows=False) as context:
        for _ in range(3):
            drawn_image(context)
        held = len(context._webgpuPass.recorder.groups)
        scene = context.getSceneGraph()
        scene.children = list(scene.children)[:-1]
        for _ in range(3 * devicepipelines.GROUP_FRAMES):
            drawn_image(context)
        assert len(context._webgpuPass.recorder.groups) < held


def test_letting_groups_go_keeps_the_table_and_its_plans_of_what_is_still_drawn():
    """Pruning the table does not replace it: what a pass made of its groups (the casters' sets) stays valid while the groups it read are still in the table."""
    from OpenGLContext.passes import devicepipelines

    table = devicepipelines.GroupTable()
    asked = {}
    table[('old',)], table[('new',)] = object(), object()
    asked[('old',)], asked[('new',)] = 3, 20
    table.plans[('old',)] = MeshPlan(None, None, (), None)
    table.plans[('new',)] = MeshPlan(None, None, (), None)
    table.plans[('old',)].used, table.plans[('new',)].used = 3, 20
    epoch = table.epoch
    table.let_go(asked, oldest=10)
    assert list(table) == [('new',)]
    assert list(table.plans) == [('new',)]
    assert asked == {('new',): 20}
    assert table.epoch == epoch
