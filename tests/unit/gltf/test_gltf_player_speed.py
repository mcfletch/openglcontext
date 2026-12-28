"""The player's per-frame path: scalar sampling that agrees with the array sampling, and a player that does the work once per channel.

``Sampler.sample`` answers what ``Sampler.evaluate`` answers without building an array, and ``Player`` writes through
channels compiled on its first frame; the cases here hold the two to the same values over every interpolation,
the clamps at the ends of the keys and the turns of a rotation the long way round.
"""
import math

import numpy as np
import pytest

from OpenGLContext.loaders.gltf import loader
from OpenGLContext.loaders.gltf.animation import Sampler, quat_slerp, quat_xyzw_to_vrml
from OpenGLContext.loaders.gltf.animationwriter import Animation, spin, swing
from OpenGLContext.loaders.gltf.writer import GLTFWriter, SceneNode
from OpenGLContext.scenegraph.pbrmesh import PBRMesh


def _random_rotations(count, seed):
    generator = np.random.default_rng(seed)
    q = generator.normal(size=(count, 4))
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def _reference(sampler, t):
    """The array arithmetic the sampler is held to: the one-at-a-time helpers over the same keys."""
    times, keys = sampler.times, sampler.values
    if t <= times[0]:
        return keys[0]
    if t >= times[-1]:
        return keys[-1]
    i = int(np.searchsorted(times, t, side='right')) - 1
    u = (t - times[i]) / (times[i + 1] - times[i])
    if sampler.interpolation == 'STEP':
        return keys[i]
    if sampler.is_rotation:
        return quat_slerp(keys[i], keys[i + 1], u)
    return keys[i] + (keys[i + 1] - keys[i]) * u


class TestSampleAgreesWithEvaluate:
    @pytest.mark.parametrize('interpolation', ['LINEAR', 'STEP'])
    def test_vectors_between_keys(self, interpolation):
        times = [0.0, 0.5, 1.25, 3.0]
        values = np.random.default_rng(1).normal(size=(4, 3))
        sampler = Sampler(times, values, interpolation)
        for t in (-1.0, 0.0, 0.1, 0.5, 0.9, 1.25, 2.9, 3.0, 9.0):
            assert np.allclose(sampler.sample(t), _reference(sampler, t), atol=1e-12), t
            assert np.allclose(sampler.sample(t), sampler.evaluate(t), atol=1e-12), t

    def test_rotations_take_the_short_way_round(self):
        times = np.linspace(0.0, 4.0, 9)
        sampler = Sampler(times, _random_rotations(9, 7), is_rotation=True)
        for t in np.linspace(-0.5, 4.5, 61):
            got = np.asarray(sampler.sample(float(t)))
            assert abs(np.linalg.norm(got) - 1.0) < 1e-9
            assert np.allclose(got, _reference(sampler, float(t)), atol=1e-9), t

    def test_a_pair_of_keys_that_are_nearly_the_same_rotation_is_interpolated_without_dividing_by_nothing(self):
        q = np.array([0.0, 0.0, 0.0, 1.0])
        near = np.array([1e-5, 0.0, 0.0, 1.0])
        sampler = Sampler([0.0, 1.0], [q, near / np.linalg.norm(near)], is_rotation=True)
        assert np.allclose(sampler.sample(0.5), quat_slerp(q, near / np.linalg.norm(near), 0.5), atol=1e-12)

    def test_one_key_is_every_time(self):
        sampler = Sampler([2.0], [[1.0, 2.0, 3.0]])
        assert list(sampler.sample(0.0)) == [1.0, 2.0, 3.0] == list(sampler.sample(5.0))

    def test_cubic_splines_are_answered_as_they_always_were(self):
        values = np.random.default_rng(3).normal(size=(6, 3))
        sampler = Sampler([0.0, 1.0], values, 'CUBICSPLINE')
        assert np.allclose(sampler.sample(0.3), sampler.evaluate(0.3))

    def test_a_scalar_channel_is_one_number(self):
        sampler = Sampler([0.0, 1.0], [[2.0], [4.0]])
        assert list(sampler.sample(0.25)) == [2.5]


class TestAxisAngle:
    def test_matches_the_array_conversion(self):
        for q in _random_rotations(40, 5):
            x, y, z, angle = quat_xyzw_to_vrml(q)
            w = q[3]
            assert angle == pytest.approx(2 * math.acos(max(-1, min(1, w))))
            assert np.allclose([x, y, z], q[:3] / math.sqrt(1 - w * w))

    def test_no_rotation_is_the_default_axis(self):
        assert quat_xyzw_to_vrml((0.0, 0.0, 0.0, 1.0)) == (0.0, 1.0, 0.0, 0.0)

    def test_a_quaternion_that_is_not_unit_is_scaled_first(self):
        assert quat_xyzw_to_vrml((0.0, 0.0, 0.0, 3.0)) == (0.0, 1.0, 0.0, 0.0)


def _doc(count):
    triangle = PBRMesh(positions=np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], 'f4'),
                       normals=np.array([[0, 0, 1]] * 3, 'f4'), indices=np.array([0, 1, 2], 'u4'))
    nodes = [SceneNode(mesh=triangle, name='n%d' % i, translation=(i, 0, 0)) for i in range(count)]
    writer = GLTFWriter()
    indices = [writer.add_node(node) for node in nodes]
    writer.add_animation(Animation('all', [(swing if i % 2 else spin)(*((node, (0, 0, 1), 0.2, 4.0) if i % 2 else (node, (0, 1, 0), 4.0)), phase=i / count, duration=8.0)
                                           for i, node in enumerate(nodes)]))
    return loader.load_gltf(writer.to_glb(), base_url='http://example/p.glb'), indices


class TestPlayerWrites:
    def test_each_frame_writes_the_value_the_sampler_gives(self):
        scene, indices = _doc(6)
        player = scene.player(0)
        for t in (0.0, 0.7, 2.2, 7.9, 8.4):
            player.evaluate(t)
            for index, channel in zip(indices, player.animation.channels, strict=True):
                expected = quat_xyzw_to_vrml(channel.sampler.sample(player.time(t)))
                assert np.allclose(scene.node_transforms[index].rotation, expected, atol=1e-5), (t, index)

    def test_a_channel_added_after_the_first_frame_is_played(self):
        scene, indices = _doc(2)
        player = scene.player(0)
        player.evaluate(1.0)
        extra = player.animation.channels[0]
        from OpenGLContext.loaders.gltf.animation import Channel
        player.animation.channels.append(Channel(indices[1], 'translation', Sampler([0.0, 8.0], [[0, 0, 0], [0, 8, 0]])))
        player.animation._duration = None
        player.evaluate(2.0)
        assert tuple(scene.node_transforms[indices[1]].translation) == pytest.approx((0.0, 2.0, 0.0))
        assert extra in player.animation.channels

    def test_a_channel_for_a_node_the_scene_does_not_have_is_left_alone(self):
        scene, _ = _doc(2)
        player = scene.player(0)
        from OpenGLContext.loaders.gltf.animation import Channel
        player.animation.channels.append(Channel(99, 'translation', Sampler([0.0, 1.0], [[0, 0, 0], [1, 1, 1]])))
        player.evaluate(0.5)
        assert 99 not in scene.node_transforms and len(player._compiled[1]) == 2

    def test_a_pointer_that_fails_is_reported_once_and_not_driven_again(self):
        scene, _ = _doc(1)
        player = scene.player(0)
        from OpenGLContext.loaders.gltf.animation import PointerChannel
        calls = []

        def broken(value):
            calls.append(value)
            raise RuntimeError('no such property')

        player.animation.pointer_channels.append(PointerChannel(Sampler([0.0, 1.0], [[0.0], [1.0]]), broken, '/x'))
        player.evaluate(0.2)
        player.evaluate(0.3)
        assert len(calls) == 1


class TestPlayerCost:
    @pytest.mark.serial
    @pytest.mark.performance
    def test_a_frame_of_a_hundred_channels_takes_well_under_a_millisecond(self):
        import time
        scene, _ = _doc(100)
        player = scene.player(0)
        player.evaluate(0.0)
        start = time.perf_counter()
        for k in range(200):
            player.evaluate(k * 0.0166)
        per_frame = (time.perf_counter() - start) / 200
        assert per_frame < 0.9e-3, per_frame
