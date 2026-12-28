"""A frame's emitters are gathered into swarms once, and again where an emitter or the list of layer nodes is not what it was."""
from __future__ import annotations

import gc
import weakref

import numpy as np
import pytest

from OpenGLContext.passes.device import changewatch
from OpenGLContext.passes.device.particledrawer import EmitterSaid, HeldSwarms
from OpenGLContext.scenegraph.particles import ParticleEmitter
from OpenGLContext.scenegraph.particleswarm import SWARM_IDLE, SWARM_MINIMUM, Swarm, Swarms


class Path:
    """What a node path offers an emitter: the world matrix, one object while it does not change."""

    def __init__(self, x: float) -> None:
        self.matrix = np.eye(4)
        self.matrix[3, :3] = (x, 0.0, -10.0)

    def transformMatrix(self) -> np.ndarray:
        return self.matrix

    def __iter__(self):
        return iter(())          # no node above the emitter, which is all a stamp reads of a path


class CountingSwarms(Swarms):
    """Swarms that say how often the frame's emitters were formed into them."""

    formed = 0

    def form(self, members, scope=None):
        self.formed += 1
        return super().form(members, scope)


def flame(**named) -> ParticleEmitter:
    fields = dict(rate=20.0, lifetime=10.0, speed=1.0, worldSpace=True, maxParticles=300, seed=3)
    fields.update(named)
    return ParticleEmitter(**fields)


def entries_of(emitters, paths=None):
    paths = paths or [Path(float(i)) for i in range(len(emitters))]
    return [(emitter, path, emitter) for emitter, path in zip(emitters, paths, strict=True)]


class TestAHeldGather:
    @pytest.fixture
    def held(self):
        changes = changewatch.Changes()
        return changes, HeldSwarms(changes), CountingSwarms()

    def test_the_same_emitters_at_the_same_paths_are_formed_once(self, held):
        _changes, hold, swarms = held
        emitters = [flame() for _ in range(SWARM_MINIMUM)]
        paths = [Path(float(i)) for i in range(SWARM_MINIMUM)]
        first = hold.gather(swarms, entries_of(emitters, paths))
        second = hold.gather(swarms, entries_of(emitters, paths))
        assert swarms.formed == 1
        assert second == first
        assert len(first) == 1 and isinstance(first[0][2], Swarm)

    def test_a_frame_with_a_clip_scope_is_formed_each_time_and_by_scope(self, held):
        _changes, hold, swarms = held
        emitters = [flame() for _ in range(SWARM_MINIMUM)]
        paths = [Path(float(i)) for i in range(SWARM_MINIMUM)]
        halves = {path: int(i >= SWARM_MINIMUM // 2) for i, path in enumerate(paths)}
        first = hold.gather(swarms, entries_of(emitters, paths), lambda path: halves[path])
        second = hold.gather(swarms, entries_of(emitters, paths), lambda path: halves[path])
        assert swarms.formed == 2, 'the planes that reach a path are not watched, so a scope is asked each frame'
        assert len(first) == len(second) == len(emitters), 'emitters under different planes are not one swarm'
        hold.gather(swarms, entries_of(emitters, paths))
        assert len(hold.gather(swarms, entries_of(emitters, paths))) == 1, 'without a scope they gather and are held again'

    def test_an_emitter_edited_is_formed_again(self, held):
        _changes, hold, swarms = held
        emitters = [flame() for _ in range(SWARM_MINIMUM)]
        paths = [Path(float(i)) for i in range(SWARM_MINIMUM)]
        hold.gather(swarms, entries_of(emitters, paths))
        emitters[0].size = 3.0
        found = hold.gather(swarms, entries_of(emitters, paths))
        assert swarms.formed == 2
        assert len(found) == 2, 'the emitter that no longer shares the look is drawn by itself'

    def test_another_list_of_nodes_is_formed_again(self, held):
        _changes, hold, swarms = held
        emitters = [flame() for _ in range(SWARM_MINIMUM + 1)]
        paths = [Path(float(i)) for i in range(SWARM_MINIMUM + 1)]
        hold.gather(swarms, entries_of(emitters[:-1], paths[:-1]))
        hold.gather(swarms, entries_of(emitters, paths))
        assert swarms.formed == 2
        hold.gather(swarms, entries_of(emitters, [Path(float(i)) for i in range(SWARM_MINIMUM + 1)]))
        assert swarms.formed == 3, 'a path that is another object is another place'


class TestForgetting:
    def test_a_hold_that_is_cleared_lets_go_of_the_nodes(self):
        import gc
        import weakref

        changes = changewatch.Changes()
        hold = HeldSwarms(changes)
        emitters = [flame() for _ in range(SWARM_MINIMUM)]
        hold.gather(CountingSwarms(), entries_of(emitters))
        watch = weakref.ref(emitters[0])
        hold.clear()
        del emitters
        gc.collect()
        assert watch() is None


class CountingEmitter(ParticleEmitter):
    """An emitter that says how often its pose was worked out and its look made."""

    poses = looks = 0

    def _pose(self, mode):
        self.poses += 1
        return super()._pose(mode)

    def look(self):
        self.looks += 1
        return super().look()


class TestWhatAnEmitterSaysEachStep:
    @pytest.fixture
    def said(self):
        changes = changewatch.Changes()
        emitter = CountingEmitter(rate=20.0, lifetime=10.0, speed=1.0, worldSpace=True, maxParticles=300, seed=3)
        return emitter, Path(0.0), EmitterSaid(emitter, changes), changes

    def test_the_pose_is_worked_out_once_while_the_path_stays_where_it_is(self, said):
        emitter, path, says, _changes = said
        first = says.pose(path)
        assert says.pose(path) is first and emitter.poses == 1
        assert np.allclose(first[0], (0.0, 0.0, -10.0))

    def test_a_path_that_moved_is_posed_again(self, said):
        emitter, path, says, _changes = said
        says.pose(path)
        path.matrix = path.matrix.copy()
        path.matrix[3, 0] = 4.0
        assert says.pose(path)[0][0] == 4.0 and emitter.poses == 2

    def test_a_direction_that_was_set_is_posed_again(self, said):
        emitter, path, says, _changes = said
        before = says.pose(path)[1]
        emitter.direction = (1.0, 0.0, 0.0)
        after = says.pose(path)[1]
        assert emitter.poses == 2 and not np.allclose(before, after)

    def test_a_system_in_its_own_space_has_the_origin_and_no_direction(self, said):
        emitter, path, _says, changes = said
        emitter.worldSpace = False
        says = EmitterSaid(emitter, changes)
        origin, direction = says.pose(path)
        assert not origin.any() and direction is None
        assert says.pose(path)[0] is origin

    def test_the_look_is_made_once_while_no_field_is_set(self, said):
        emitter, _path, says, _changes = said
        first = says.look()
        assert says.look() is first and emitter.looks == 1

    @pytest.mark.parametrize('name, value', [('size', 3.0), ('endAlpha', 0.5), ('color', (1.0, 0.0, 0.0)), ('blending', 'alpha'),
                                             ('sheetColumns', 2), ('colorKey', [0.0, 1.0])])
    def test_a_field_that_was_set_makes_the_look_again(self, said, name, value):
        emitter, _path, says, _changes = said
        says.look()
        setattr(emitter, name, value)
        says.look()
        assert emitter.looks == 2, name


@pytest.mark.needs_api('webgpu')
class TestOnTheDevice:
    def test_an_emitter_drawn_over_frames_has_its_look_made_once(self):
        from OpenGLContext.testing.scenes import drawn_image, scene_context
        from tests.helpers import webgpu_layer_scenes as scenes

        fire = CountingEmitter(rate=30.0, lifetime=1.0, speed=1.0, size=0.2, worldSpace=True)
        with scene_context([scenes.particle_view(), fire], size=(64, 64), api='webgpu', ibl='off') as context:
            for _ in range(9):
                drawn_image(context)
            assert fire._steps > 1 and fire.looks == 1, 'the look of an emitter stepped again and again is made once'
            fire.size = 0.5
            for _ in range(6):
                drawn_image(context)
            assert fire.looks == 2, 'and again once a field of it was set'


class TestSwarmsNoLongerDrawn:
    """A swarm no frame has formed for ``SWARM_IDLE`` calls is let go, so its emitters and their paths are not held."""

    @staticmethod
    def formed(swarms, count=SWARM_MINIMUM, **named):
        emitters = [flame(**named) for _ in range(count)]
        members = [(emitter, Path(float(i))) for i, emitter in enumerate(emitters)]
        (swarm, _found), = swarms.form(members)
        return swarm, members

    def test_it_is_dropped_with_what_was_made_for_it(self, monkeypatch):
        disposed, released = [], []
        monkeypatch.setattr(Swarm, 'dispose', lambda self: disposed.append(self))
        swarms = Swarms(release=released.append)
        swarm, _members = self.formed(swarms)
        for _ in range(SWARM_IDLE - 1):
            swarms.form([])
        assert len(swarms) == 1 and not disposed
        swarms.form([])
        assert len(swarms) == 0
        assert disposed == released == [swarm]

    def test_one_that_is_still_formed_is_kept(self):
        swarms = Swarms()
        swarm, members = self.formed(swarms)
        for _ in range(SWARM_IDLE * 2):
            (found, _indices), = swarms.form(members)
        assert found is swarm

    def test_gathering_no_records_ages_the_swarms(self):
        swarms = Swarms()
        self.formed(swarms)
        for _ in range(SWARM_IDLE):
            assert swarms.gather([]) == []
        assert len(swarms) == 0

    def test_a_frame_the_nodes_are_held_for_ages_the_swarms_not_in_it(self):
        changes = changewatch.Changes()
        hold, swarms = HeldSwarms(changes), Swarms(changes=changes)
        gone, _members = self.formed(swarms, blending='additive')
        entries = entries_of([flame(blending='alpha') for _ in range(SWARM_MINIMUM)])
        for _ in range(SWARM_IDLE * 2):
            found = hold.gather(swarms, entries)
        assert [entry[2] for entry in found] == list(swarms._swarms.values())  # noqa: SLF001 the swarms still held
        assert gone not in [entry[2] for entry in found]

    def test_disposing_a_swarm_lets_its_members_go(self):
        changes = changewatch.Changes()
        swarm, members = self.formed(Swarms(changes=changes))
        swarm.advance(1.0)
        emitter = weakref.ref(members[0][0])
        swarm.dispose()
        del members
        gc.collect()
        assert emitter() is None
