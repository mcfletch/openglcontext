"""A camera that is put somewhere, not moved, drops the history of the frames before it (no GL)."""
import types

import numpy as np
import pytest

from OpenGLContext.passes.device.screenstage import DeviceScreen  # noqa: E402 after the skip
from OpenGLContext import contextdefinition, renderoptions
from OpenGLContext.move.viewplatform import ViewPlatform
from OpenGLContext.passes import shadowmath, viewpointbinding
from OpenGLContext.passes.temporaldriver import TemporalDriver
from OpenGLContext.passes.device.devicepass import DevicePass
from OpenGLContext.scenegraph.basenodes import Viewpoint, sceneGraph

SIZE = (640, 360)


class Resolver:
    def resolve(self, *arguments):
        return 'image'

    def release(self):
        pass


def view_of(platform):
    projection = shadowmath.perspective_matrix(1.0, 640 / 360, 0.1, 100.0)
    return types.SimpleNamespace(camera=platform, modelproj=projection, projection=projection, part=None)


def driver_for(**changes):
    renderoptions.reset_env_cache()
    definition = contextdefinition.ContextDefinition(**changes)
    driver = TemporalDriver(make_resolve=Resolver)
    driver.configure(definition)
    return driver


def test_a_platform_counts_the_times_it_was_cut():
    platform = ViewPlatform()
    assert platform.cuts == 0
    platform.cut()
    platform.cut()
    assert platform.cuts == 2


def test_the_history_of_the_frames_before_a_cut_is_dropped():
    driver, platform, scene = driver_for(quality={'temporalAA': 'taa'}), ViewPlatform(), object()
    for _ in range(3):
        driver.begin_draw([view_of(platform)], SIZE, scene)
    assert driver._frame.history_valid  # noqa: SLF001 what the next resolve is given
    platform.cut()
    driver.begin_draw([view_of(platform)], SIZE, scene)
    assert driver._frame.reset_reason == 'camera cut'  # noqa: SLF001 what the next resolve is given
    driver.begin_draw([view_of(platform)], SIZE, scene)
    assert driver._frame.history_valid  # noqa: SLF001 a cut is one frame


class Scene:
    """A scenegraph with the two viewpoints, bound by the bind stack the nodes keep."""

    def __init__(self):
        self.near, self.far = Viewpoint(position=(0, 0, 5)), Viewpoint(position=(0, 0, 500))
        self.graph = sceneGraph(children=[self.near, self.far])


class Context:
    def __init__(self, graph):
        self.platform = ViewPlatform()
        self.graph = graph
        self.marks = []

    def getSceneGraph(self):
        return self.graph

    def getViewPlatform(self):
        return self.platform

    def mark(self, *arguments, **keywords):
        self.marks.append(arguments)


class Path(list):
    """A path to a viewpoint, the viewpoint last."""


@pytest.mark.parametrize('transition', ['TELEPORT', 'LINEAR'])
def test_a_viewpoint_bound_after_the_first_cuts_the_camera_unless_it_glides_there(transition, monkeypatch):
    scene = Scene()
    context = Context(scene.graph)
    scene.graph.viewpointPaths = ()
    monkeypatch.setattr(viewpointbinding.navigationinfo, 'transition_of', lambda info: (transition, 1.0))
    bound = []
    monkeypatch.setattr(viewpointbinding.binding, 'current_path', lambda listed: bound[-1])
    for view in (scene.near, scene.far):
        view.moveTo = lambda path, context, first=False: context.platform.setPosition((0, 0, 1))
    bound.append(Path([scene.near]))
    viewpointbinding.bind_scene_viewpoint(context)
    assert context.platform.cuts == 1
    bound.append(Path([scene.far]))
    viewpointbinding.bind_scene_viewpoint(context)
    assert context.platform.cuts == (2 if transition == 'TELEPORT' else 1)


class Held:
    """A screen-space pass that counts the times it is given back."""

    def __init__(self):
        self.released = 0

    def release(self):
        self.released += 1


class Pass:
    """What :meth:`DeviceScreen.note_camera_cut` reads of the stage."""

    note_camera_cut = DeviceScreen.note_camera_cut
    release_screen_space = DeviceScreen.release_screen_space

    def __init__(self):
        self.cuts_seen = None
        self.gbuffer = object()
        self.water = None
        self.held = {name: Held() for name in ('occlusion', 'reflections', 'glass_reflections', 'screen_apply', 'bounce', 'traced_bounce', 'frame_history')}
        for name, each in self.held.items():
            setattr(self, name, each)


def test_a_cut_gives_up_what_the_screen_space_passes_kept():
    platform, pass_ = ViewPlatform(), Pass()
    context = types.SimpleNamespace(getViewPlatform=lambda: platform)
    pass_.note_camera_cut(context, None)
    pass_.note_camera_cut(context, platform)
    assert all(each.released == 0 for each in pass_.held.values())
    platform.cut()
    pass_.note_camera_cut(context, platform)
    assert all(each.released == 1 for each in pass_.held.values())
    assert pass_.gbuffer is not None  # noqa: SLF001 the frame being prepared writes into it
    pass_.note_camera_cut(context, platform)
    assert all(each.released == 1 for each in pass_.held.values())
    assert np.isfinite(platform.position).all()
