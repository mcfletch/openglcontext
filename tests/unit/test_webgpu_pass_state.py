"""A WebGPU pass given a new device starts as a new pass does: nothing made on the first one, and nothing planned for the frames drawn on it, is left."""

import collections
import inspect
import enum
import weakref

import numpy as np
import pytest

from OpenGLContext.passes.deviceenvironment import AdaptedIbl  # noqa: E402 after the skip
from OpenGLContext.passes import webgpupass
from OpenGLContext.passes.devicestate import FrameState
from OpenGLContext.passes.webgpuquality import QualityPacer
from OpenGLContext.passes.renderstats import RenderStats
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_mirror_scenes as mirror_scenes
from tests.unit import webgpu_scenes as scenes

SIZE = (48, 48)
DEPTH = 6

_WEAK = (weakref.WeakKeyDictionary, weakref.WeakValueDictionary, weakref.WeakSet)
_PLAIN = (str, bytes, int, float, bool, type(None), frozenset, range, enum.Enum)


def differences(held, fresh, path, depth=0):
    """Where ``held`` is not what a new pass holds: the paths of the attributes whose values differ in kind, contents or size.

    What is nested more than ``DEPTH`` objects deep is not compared.
    """
    if held is fresh or depth > DEPTH:
        return []
    if inspect.ismethod(held):
        return []  # a request of the pass that a part holds
    if depth and isinstance(held, (webgpupass.WebGPUPass, FrameState, RenderStats, AdaptedIbl, QualityPacer)):
        return []  # what the parts share: the pass, whose attributes are compared from the top, and the state it keeps between devices
    if type(held) is not type(fresh):
        return ['%s is a %s, a new pass has a %s' % (path, type(held).__name__, type(fresh).__name__)]
    if isinstance(held, np.ndarray):
        return [] if np.array_equal(held, fresh) else [path]
    if isinstance(held, _WEAK):
        return [] if len(held) == len(fresh) else ['%s holds %d' % (path, len(held))]
    if isinstance(held, _PLAIN):
        return [] if held == fresh else ['%s is %r' % (path, held)]
    if isinstance(held, (dict, collections.OrderedDict)):
        if set(held) != set(fresh):
            return ['%s has %d entries, a new pass has %d' % (path, len(held), len(fresh))]
        return [each for key in held for each in differences(held[key], fresh[key], '%s[%r]' % (path, key), depth + 1)]
    if isinstance(held, (list, tuple)):
        if len(held) != len(fresh):
            return ['%s has %d items, a new pass has %d' % (path, len(held), len(fresh))]
        return [each for at, (a, b) in enumerate(zip(held, fresh)) for each in differences(a, b, '%s[%d]' % (path, at), depth + 1)]
    if isinstance(held, set):
        return [] if held == fresh else ['%s has %d items' % (path, len(held))]
    if callable(held) and not hasattr(held, '__dict__'):
        return []
    slots = [name for klass in type(held).__mro__ for name in getattr(klass, '__slots__', ())]
    names = list(getattr(held, '__dict__', {})) + slots
    if not names:
        return [] if held == fresh else [path]
    return [each for name in names for each in differences(getattr(held, name, None), getattr(fresh, name, None), '%s.%s' % (path, name), depth + 1)]


SCENES = {
    'a lit sphere that scatters': scenes.sphere_that_scatters,
    'lights, shadows and a floor': scenes.sun_and_spot_shadows,
    'a sky and two lights': scenes.sky_and_two_lights,
    'a mirror on the wall': mirror_scenes.a_mirror_on_the_wall,
    'blended surfaces': scenes.transparency,
    'text': scenes.text,
}


@pytest.fixture(autouse=True)
def available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


class TestForgettingTheDevice:
    @pytest.mark.parametrize('name', sorted(SCENES))
    def test_the_pass_is_what_a_new_one_is_except_for_what_it_keeps_between_devices(self, name):
        with scene_context(SCENES[name](), size=SIZE, api='webgpu') as context:
            drawn_image(context)
            drawn_image(context)
            held = context._webgpuPass
            fresh = webgpupass.WebGPUPass(context)
            held._forget(context.windowsystem.device)
            skipped = set(webgpupass.WebGPUPass.PERSISTENT)
            found = [each for name_ in vars(fresh) if name_ not in skipped
                     for each in differences(getattr(held, name_), getattr(fresh, name_), name_)]
            assert not found, '\n'.join(found)
            assert held.frame_state.device is context.windowsystem.device
            assert (held.frame_state.loading, held.frame_state.traced, held.frame_state.picking) == (True, False, False)

    def test_a_pass_that_forgot_draws_the_frame_it_drew(self):
        with scene_context(scenes.sun_and_spot_shadows(), size=SIZE, api='webgpu') as context:
            before = drawn_image(context)
            context._webgpuPass._forget(context.windowsystem.device)
            assert np.array_equal(drawn_image(context), before)

    def test_what_a_pass_keeps_between_devices_is_the_context_the_counters_and_the_controllers(self):
        with scene_context(scenes.sun_and_spot_shadows(), size=SIZE, api='webgpu') as context:
            drawn_image(context)
            held = context._webgpuPass
            kept = {name: getattr(held, name) for name in webgpupass.WebGPUPass.PERSISTENT}
            held._forget(context.windowsystem.device)
            assert all(getattr(held, name) is value for name, value in kept.items())


class TestANewAttributeCannotBeMissed:
    def test_the_constructor_sets_only_what_a_new_device_leaves(self, monkeypatch):
        monkeypatch.setattr(webgpupass.WebGPUPass, '_reset_device_state', lambda self: None)
        assert set(vars(webgpupass.WebGPUPass(object()))) == set(webgpupass.WebGPUPass.PERSISTENT)

    def test_every_other_attribute_is_set_where_a_new_device_sets_it_again(self):
        made = webgpupass.WebGPUPass(object())
        again = object.__new__(webgpupass.WebGPUPass)
        kept = {name: getattr(made, name) for name in webgpupass.WebGPUPass.PERSISTENT}
        vars(again).update(kept)
        again._reset_device_state()
        assert set(vars(again)) == set(vars(made))
        assert all(getattr(again, name) is value for name, value in kept.items())


class TestPicksInFlightWhenTheDeviceChanges:
    """Their texels went with the device, so each event is answered with no surface, and the staging memory is given back without a wait."""

    def test_forgetting_answers_them(self, monkeypatch):
        from OpenGLContext.passes import devicepicks, webgpupick

        answered, released = [], []

        class Read:
            def release(self):
                released.append(True)

        monkeypatch.setattr(devicepicks.DevicePicks, 'deliver_batch', lambda self, batch: answered.append(batch.read.result()))
        made = webgpupass.WebGPUPass(object())
        batch = devicepicks._PickBatch([object(), object()], Read(), [(1, 1), (2, 2)], [], np.eye(4), np.eye(4), (0, 0, 8, 8))
        made.picks.batches = [batch]
        made._forget(object())
        assert released == [True]
        assert answered == [[(webgpupick.NOTHING, webgpupick.FAR)] * 2]
        assert made.picks.batches == []
