"""The bind groups of a device frame: each is made once, however many draws and pipelines read it."""
import collections

import pytest

from OpenGLContext.scenegraph import basenodes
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
        context._webgpuPass._groups.clear()
        drawn_image(context)
        assert made[ENVIRONMENT] == 1, dict(made)
