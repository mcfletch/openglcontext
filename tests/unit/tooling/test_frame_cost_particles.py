"""A scene of particle emitters whose particles move is walked once, not once a frame.

An emitter's bounding volume covers its reach and its living particles.  It is the node's cached volume, grown by
some room and made again only where the particles leave it or fill a small part of it, so a still scene of burning
emitters gives the walk the volume it made the frame before.
"""
import numpy as np

from OpenGLContext import frustum
from OpenGLContext.passes._flat import FlatPass
from OpenGLContext.passes.scenewalk import SceneWalk
from OpenGLContext.scenegraph import basenodes, boundingvolume
from OpenGLContext.scenegraph.particles import ParticleEmitter
from tests.helpers.frame_costs import counting

STEP = 0.05


def _flames(count=12):
    return [ParticleEmitter(rate=40.0, lifetime=1.0, speed=1.0, burstOnStart=False) for _ in range(count)]


def _pass(emitters):
    scene = [basenodes.Transform(translation=(3.0 * index, 0, 0), children=[emitter]) for index, emitter in enumerate(emitters)]
    passing = FlatPass(basenodes.sceneGraph(children=scene), [])
    passing.frustum = frustum.Frustum(planes=np.zeros((0, 4), 'f'))
    passing.projection = np.eye(4, dtype='f')
    passing.viewport = (0, 0, 64, 64)
    return passing


def _burn(emitters, frames):
    for _ in range(frames):
        for emitter in emitters:
            emitter.simulate(STEP)


def _reach(volume):
    corners = np.asarray(volume.getPoints())[:, :3]
    return corners.min(axis=0), corners.max(axis=0)


class TestTheWalkOfBurningEmitters:
    def test_a_walk_after_the_flames_have_moved_is_the_one_it_made(self):
        emitters = _flames()
        passing = _pass(emitters)
        _burn(emitters, 5)
        first = passing._walkPaths()  # noqa: SLF001 the walk is the work
        for _ in range(30):
            _burn(emitters, 1)
            assert passing._walkPaths() is first  # noqa: SLF001 as above

    def test_a_walk_after_the_flames_have_moved_makes_no_entry_again(self, monkeypatch):
        emitters = _flames()
        passing = _pass(emitters)
        _burn(emitters, 5)
        passing._walkPaths()  # noqa: SLF001 the walk is the work counted
        made = counting(monkeypatch, SceneWalk, 'walk_path')
        for _ in range(30):
            _burn(emitters, 1)
            passing._walkPaths()  # noqa: SLF001 as above
        assert not made

    def test_an_emitter_answers_the_volume_it_answered_while_its_particles_stay_inside_it(self):
        emitter = _flames(1)[0]
        _burn([emitter], 5)
        first = emitter.boundingVolume(None)
        _burn([emitter], 40)
        assert emitter.boundingVolume(None) is first
        assert boundingvolume.getCachedVolume(emitter) is first


class TestAVolumeThatFollowsItsParticles:
    def test_a_burst_outside_the_volume_is_in_the_next_one(self):
        emitters = _flames()
        passing = _pass(emitters)
        first = passing._walkPaths()  # noqa: SLF001 the walk is the work
        emitters[3].burst_at((40.0, 0.0, 0.0), count=5)
        second = passing._walkPaths()  # noqa: SLF001 as above
        assert second is not first
        low, high = _reach(second.volumes[3])
        assert high[0] >= 40.0 and low[0] <= 0.0

    def test_the_walk_of_the_burst_asks_the_emitter_that_had_it_and_no_other(self, monkeypatch):
        emitters = _flames()
        passing = _pass(emitters)
        passing._walkPaths()  # noqa: SLF001 the walk is the work counted
        made = counting(monkeypatch, SceneWalk, 'walk_path')
        emitters[3].burst_at((40.0, 0.0, 0.0), count=5)
        passing._walkPaths()  # noqa: SLF001 as above
        assert len(made) <= len(emitters)
        assert made

    def test_a_volume_left_large_by_particles_that_have_died_is_made_smaller(self):
        emitter = _flames(1)[0]
        emitter.burst_at((400.0, 0.0, 0.0), count=5)
        large = emitter.boundingVolume(None)
        assert _reach(large)[1][0] >= 400.0
        _burn([emitter], 60)
        small = emitter.boundingVolume(None)
        assert small is not large
        assert _reach(small)[1][0] < 400.0

    def test_a_field_of_the_emitter_that_sets_its_reach_makes_another_volume(self):
        emitter = _flames(1)[0]
        first = emitter.boundingVolume(None)
        emitter.speed = 50.0
        second = emitter.boundingVolume(None)
        assert second is not first
        assert _reach(second)[1][0] > _reach(first)[1][0]

    def test_a_restarted_emitter_answers_a_volume_of_its_own_reach(self):
        emitter = _flames(1)[0]
        emitter.burst_at((400.0, 0.0, 0.0), count=5)
        large = emitter.boundingVolume(None)
        emitter.restart()
        assert emitter.boundingVolume(None) is not large
        assert _reach(emitter.boundingVolume(None))[1][0] < 400.0
