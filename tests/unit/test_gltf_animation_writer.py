"""Animation written by the glTF writer, read back by the loader and played.

Every channel kind goes through ``write -> load_gltf -> Player.evaluate`` and is
compared with the closed form its helper stands for.
"""
import math

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.loaders.gltf import loader
from OpenGLContext.loaders.gltf.animation import vrml_to_quat_xyzw
from OpenGLContext.loaders.gltf.animationwriter import (
    Animation, AnimationChannel, bob, flicker, pulse, scroll, spin, swing,
)
from OpenGLContext.loaders.gltf.materials import khr_transform_params
from OpenGLContext.loaders.gltf.writer import GLTFWriter, PunctualLight, SceneNode, write_glb
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

TIMES = (0.0, 0.4, 1.3, 2.9, 4.4, 5.9)


def _triangle(material=None):
    return PBRMesh(positions=np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], 'f4'),
                   normals=np.array([[0, 0, 1]] * 3, 'f4'), indices=np.array([0, 1, 2], 'u4'),
                   appearance=Appearance(material=material or PhysicalMaterial()))


def _turn(axis, angle):
    axis = np.asarray(axis, 'f8') / np.linalg.norm(axis)
    return np.append(axis * math.sin(angle / 2), math.cos(angle / 2))


def _same_rotation(transform, expected):
    got = vrml_to_quat_xyzw(transform.rotation)
    return abs(float(np.dot(got, expected))) > 1 - 1e-5


def _lights(scene):
    found, stack = [], [scene.group]
    while stack:
        node = stack.pop()
        if hasattr(node, 'intensity') and hasattr(node, 'color'):
            found.append(node)
        stack.extend(getattr(node, 'children', None) or [])
    return found


def _play(writer):
    scene = loader.load_gltf(writer.to_glb(), base_url='http://example/animated.glb')
    return scene, scene.player(0)


class TestSpin:
    def test_a_full_turn_follows_the_closed_form_at_every_time(self):
        node = SceneNode(mesh=_triangle(), name='wheel')
        writer = GLTFWriter()
        index = writer.add_node(node)
        writer.add_animation(Animation('turn', [spin(node, (0, 1, 0), 3.0, duration=6.0)]))
        scene, player = _play(writer)
        for t in TIMES:
            player.evaluate(t)
            assert _same_rotation(scene.node_transforms[index], _turn((0, 1, 0), 2 * math.pi * t / 3.0)), t

    def test_the_turn_is_about_the_nodes_own_axis_from_its_placed_rotation(self):
        placed = _turn((1, 0, 0), 0.5)
        node = SceneNode(mesh=_triangle(), rotation=list(placed))
        writer = GLTFWriter()
        index = writer.add_node(node)
        writer.add_animation(Animation('turn', [spin(node, (0, 0, 1), 4.0)]))
        scene, player = _play(writer)
        player.evaluate(1.0)
        expected = _compose(placed, _turn((0, 0, 1), math.pi / 2))
        assert _same_rotation(scene.node_transforms[index], expected)

    def test_a_negative_period_turns_the_other_way(self):
        channel = spin(SceneNode(), (0, 1, 0), -4.0)
        assert np.allclose(channel.values[1][:3], [0, -math.sin(math.pi / 8), 0], atol=1e-9)

    def test_consecutive_keys_stay_on_one_side_of_the_hypersphere(self):
        channel = spin(SceneNode(), (0, 1, 0), 2.0, duration=6.0)
        assert np.all(np.sum(channel.values[1:] * channel.values[:-1], axis=1) > 0)

    def test_a_turn_with_too_few_keys_is_refused(self):
        with pytest.raises(ValueError, match='at least 3 keys'):
            spin(SceneNode(), (0, 1, 0), 2.0, keys_per_turn=2)

    def test_a_period_that_does_not_divide_the_duration_is_refused(self):
        with pytest.raises(ValueError, match='whole number'):
            spin(SceneNode(), (0, 1, 0), 4.0, duration=6.0)

    def test_the_axis_must_be_a_direction(self):
        with pytest.raises(ValueError, match='axis'):
            spin(SceneNode(), (0, 0, 0), 4.0)


def _compose(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])


class TestSwingAndBob:
    def test_a_swing_follows_the_sine_within_the_stated_bound(self):
        node = SceneNode(mesh=_triangle())
        amplitude, period = 0.2, 2.0
        writer = GLTFWriter()
        index = writer.add_node(node)
        writer.add_animation(Animation('swing', [swing(node, (0, 0, 1), amplitude, period, phase=0.25, duration=8.0)]))
        scene, player = _play(writer)
        bound = amplitude * (math.pi / 16) ** 2 / 2 + 1e-6
        for t in np.linspace(0.0, 7.9, 40):
            player.evaluate(float(t))
            angle = amplitude * math.sin(2 * math.pi * (t / period + 0.25))
            got = vrml_to_quat_xyzw(scene.node_transforms[index].rotation)
            turned = 2 * math.atan2(got[2], got[3])
            assert abs(turned - angle) <= bound + 1e-6, t

    def test_a_swing_returns_to_where_it_began_at_the_loop(self):
        channel = swing(SceneNode(), (1, 0, 0), 0.3, 2.5, phase=0.3, duration=7.5)
        assert np.allclose(channel.values[0], channel.values[-1], atol=1e-9) or np.allclose(channel.values[0], -channel.values[-1], atol=1e-9)
        assert channel.duration == pytest.approx(7.5)

    def test_a_bob_moves_along_its_axis_from_the_placed_translation(self):
        node = SceneNode(mesh=_triangle(), translation=(1.0, 2.0, 3.0))
        writer = GLTFWriter()
        index = writer.add_node(node)
        writer.add_animation(Animation('bob', [bob(node, (0, 1, 0), 0.05, 3.0, duration=6.0)]))
        scene, player = _play(writer)
        for t in TIMES:
            player.evaluate(t)
            expected = (1.0, 2.0 + 0.05 * math.sin(2 * math.pi * t / 3.0), 3.0)
            assert tuple(scene.node_transforms[index].translation) == pytest.approx(expected, abs=0.05 * 0.02 + 1e-6), t

    def test_a_swing_needs_enough_keys_to_follow_a_sine(self):
        with pytest.raises(ValueError, match='at least 8 keys'):
            swing(SceneNode(), (0, 0, 1), 0.1, 2.0, keys_per_period=4)


class TestLightsAndMaterials:
    def _lit(self):
        lamp = SceneNode(name='lamp', light=PunctualLight('point', (1.0, 0.6, 0.3), 20.0, name='lamp'))
        writer = GLTFWriter()
        writer.add_node(lamp)
        return writer, lamp

    def test_a_light_pulse_drives_its_intensity(self):
        writer, lamp = self._lit()
        writer.add_animation(Animation('pulse', [pulse(lamp, 'intensity', 20.0, 0.25, 4.0, duration=8.0)]))
        document = writer.document()
        assert 'KHR_animation_pointer' in document['extensionsUsed']
        assert 'KHR_animation_pointer' not in document.get('extensionsRequired', ())
        scene, player = _play(writer)
        light, = _lights(scene)
        for t in TIMES:
            player.evaluate(t)
            expected = 20.0 * (1 + 0.25 * math.sin(2 * math.pi * t / 4.0))
            assert light.intensity == pytest.approx(expected, abs=20 * 0.25 * 0.04), t

    def test_a_light_colour_is_a_vector_channel(self):
        writer, lamp = self._lit()
        writer.add_animation(Animation('colour', [pulse(lamp, 'color', (0.5, 0.3, 0.15), 0.2, 4.0)]))
        scene, player = _play(writer)
        light, = _lights(scene)
        player.evaluate(1.0)
        assert tuple(light.color) == pytest.approx((0.6, 0.36, 0.18), abs=0.01)

    def test_a_flicker_is_the_same_for_the_same_seed_and_loops(self):
        first = flicker(SceneNode(), 'intensity', 10.0, 0.4, seed=5, duration=12.0)
        again = flicker(SceneNode(), 'intensity', 10.0, 0.4, seed=5, duration=12.0)
        other = flicker(SceneNode(), 'intensity', 10.0, 0.4, seed=6, duration=12.0)
        assert np.array_equal(first.values, again.values) and np.array_equal(first.times, again.times)
        assert not np.array_equal(first.values, other.values)
        assert first.values[0] == first.values[-1]
        assert first.duration == 12.0
        assert 6.0 <= 10 * 1.0 * 0.6 and first.values.min() >= 6.0 - 1e-9 and first.values.max() <= 14.0 + 1e-9

    def test_a_flicker_changes_at_the_rate_asked_for(self):
        channel = flicker(SceneNode(), 'intensity', 1.0, 0.3, seed=2, duration=30.0, rate=(3.0, 6.0))
        steps = np.diff(channel.times)[:-1]
        assert steps.min() >= 1 / 12 - 1e-9 and steps.max() <= 1 / 6 + 1e-9
        assert 3.0 <= len(channel.times) / 30.0 <= 12.0

    def test_a_flicker_drives_a_light_through_the_loader(self):
        writer, lamp = self._lit()
        channel = flicker(lamp, 'intensity', 20.0, 0.3, seed=1, duration=10.0)
        writer.add_animation(Animation('flicker', [channel]))
        scene, player = _play(writer)
        light, = _lights(scene)
        for t in (0.37, 3.3, 9.9):
            player.evaluate(t)
            assert light.intensity == pytest.approx(float(np.interp(t, channel.times, channel.values.ravel())), rel=1e-5)

    def test_two_nodes_sharing_a_light_cannot_be_driven_apart(self):
        writer = GLTFWriter()
        one = SceneNode(name='one', light=PunctualLight('point', intensity=5.0))
        two = SceneNode(name='two', light=PunctualLight('point', intensity=5.0))
        writer.add_node(one)
        writer.add_node(two)
        with pytest.raises(ValueError, match='name of its own'):
            writer.add_animation(Animation('x', [pulse(one, 'intensity', 5.0, 0.2, 2.0)]))

    def test_a_named_light_is_driven_alone(self):
        writer = GLTFWriter()
        one = SceneNode(name='one', light=PunctualLight('point', intensity=5.0, name='a'))
        writer.add_node(one)
        writer.add_node(SceneNode(name='two', light=PunctualLight('point', intensity=5.0, name='b')))
        writer.add_animation(Animation('x', [pulse(one, 'intensity', 5.0, 0.2, 2.0)]))
        pointers = [c['target']['extensions']['KHR_animation_pointer']['pointer']
                    for c in writer.document()['animations'][0]['channels']]
        assert pointers == ['/extensions/KHR_lights_punctual/lights/0/intensity']

    def test_a_material_emissive_pulse_drives_the_material(self):
        material = PhysicalMaterial(emissiveColor=(0.6, 0.3, 0.08))
        node = SceneNode(mesh=_triangle(material), name='coil')
        writer = GLTFWriter()
        writer.add_node(node)
        writer.add_animation(Animation('glow', [pulse(material, 'emissiveFactor', (0.6, 0.3, 0.08), 0.5, 2.0, duration=4.0)]))
        pointers = [c['target']['extensions']['KHR_animation_pointer']['pointer']
                    for c in writer.document()['animations'][0]['channels']]
        assert pointers == ['/materials/0/emissiveFactor']
        scene, player = _play(writer)
        shape = _shapes(scene)[0]
        player.evaluate(0.5)
        expected = np.array([0.6, 0.3, 0.08]) * (1 + 0.5 * math.sin(2 * math.pi * 0.5 / 2.0))
        assert np.allclose(shape.appearance.material.emissiveColor, expected, atol=0.02)

    def test_an_emissive_factor_past_one_is_refused(self):
        material = PhysicalMaterial(emissiveColor=(0.8, 0.4, 0.1))
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=_triangle(material), name='coil'))
        with pytest.raises(ValueError, match='emissiveStrength'):
            writer.add_animation(Animation('glow', [pulse(material, 'emissiveFactor', (0.8, 0.4, 0.1), 0.5, 2.0)]))

    def test_a_material_that_was_never_written_is_refused(self):
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=_triangle(), name='x'))
        with pytest.raises(ValueError, match='not in this document'):
            writer.add_animation(Animation('x', [pulse(PhysicalMaterial(), 'emissiveFactor', (1, 1, 1), 0.2, 2.0)]))


def _shapes(scene):
    found, stack = [], [scene.group]
    while stack:
        node = stack.pop()
        if hasattr(node, 'appearance') and hasattr(node, 'geometry'):
            found.append(node)
        stack.extend(getattr(node, 'children', None) or [])
    return found


class TestScroll:
    def _textured(self):
        material = PhysicalMaterial()
        material.baseTexture = ImageDataTexture(image=Image.new('RGBA', (4, 4), (10, 200, 30, 255)))
        return material

    def test_a_scroll_is_a_texture_transform_offset_pointer(self):
        material = self._textured()
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=_triangle(material), name='water'))
        writer.add_animation(Animation('flow', [scroll(material, 'pbrMetallicRoughness/baseColorTexture', (0.0, 0.1), 20.0)]))
        document = writer.document()
        pointer = document['animations'][0]['channels'][0]['target']['extensions']['KHR_animation_pointer']['pointer']
        assert pointer == '/materials/0/pbrMetallicRoughness/baseColorTexture/extensions/KHR_texture_transform/offset'
        assert 'KHR_texture_transform' in document['extensionsUsed']
        info = document['materials'][0]['pbrMetallicRoughness']['baseColorTexture']
        assert 'KHR_texture_transform' in info['extensions']

    def test_the_loader_moves_the_texture(self):
        material = self._textured()
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=_triangle(material), name='water'))
        writer.add_animation(Animation('flow', [scroll(material, 'pbrMetallicRoughness/baseColorTexture', (0.0, 0.1), 20.0)]))
        scene, player = _play(writer)
        assert len(scene.animations[0].pointer_channels) == 1
        player.evaluate(5.0)
        appearance = _shapes(scene)[0].appearance
        transform, = appearance.textureTransform.textureTransform
        assert khr_transform_params(transform.matrix)['offset'] == pytest.approx([0.0, 0.5], abs=1e-6)

    def test_a_scroll_that_does_not_end_on_a_whole_width_is_refused(self):
        with pytest.raises(ValueError, match='would jump'):
            scroll(PhysicalMaterial(), 'emissiveTexture', (0.0, 0.03), 20.0)

    def test_a_scroll_of_whole_widths_is_accepted(self):
        channel = scroll(PhysicalMaterial(), 'emissiveTexture', (0.05, -0.1), 20.0)
        assert np.allclose(channel.values, [[0, 0], [1, -2]])


class TestAnimationsTogether:
    def test_two_animations_are_two_clips(self):
        node = SceneNode(mesh=_triangle(), name='a')
        other = SceneNode(mesh=_triangle(), name='b', translation=(1, 0, 0))
        writer = GLTFWriter()
        a, b = writer.add_node(node), writer.add_node(other)
        writer.add_animation(Animation('turn', [spin(node, (0, 1, 0), 4.0)]))
        writer.add_animation(Animation('rise', [bob(other, (0, 1, 0), 1.0, 2.0)]))
        scene = loader.load_gltf(writer.to_glb(), base_url='http://example/two.glb')
        assert [clip.name for clip in scene.animations] == ['turn', 'rise']
        turn, rise = scene.player(0), scene.player(1)
        turn.evaluate(1.0)
        rise.evaluate(0.5)
        assert _same_rotation(scene.node_transforms[a], _turn((0, 1, 0), math.pi / 2))
        assert scene.node_transforms[b].translation[1] == pytest.approx(1.0, abs=0.02)

    def test_many_channels_of_one_animation_play_at_once(self):
        nodes = [SceneNode(mesh=_triangle(), name='n%d' % i, translation=(i, 0, 0)) for i in range(5)]
        writer = GLTFWriter()
        indices = [writer.add_node(node) for node in nodes]
        writer.add_animation(Animation('all', [swing(node, (0, 0, 1), 0.1, 2.0, phase=(0.0, 0.1, 0.2, 0.6, 0.7)[i], duration=4.0)
                                                for i, node in enumerate(nodes)]))
        scene, player = _play(writer)
        player.evaluate(0.0)
        angles = [2 * math.atan2(vrml_to_quat_xyzw(scene.node_transforms[i].rotation)[2],
                                 vrml_to_quat_xyzw(scene.node_transforms[i].rotation)[3]) for i in indices]
        assert len(set(round(a, 3) for a in angles)) == 5

    def test_channels_that_share_keys_share_accessors(self):
        nodes = [SceneNode(mesh=_triangle(), name='n%d' % i) for i in range(4)]
        writer = GLTFWriter()
        for node in nodes:
            writer.add_node(node)
        writer.add_animation(Animation('all', [swing(node, (0, 0, 1), 0.1, 2.0) for node in nodes]))
        document = writer.document()
        inputs = {s['input'] for s in document['animations'][0]['samplers']}
        outputs = {s['output'] for s in document['animations'][0]['samplers']}
        assert len(inputs) == 1 and len(outputs) == 1

    def test_write_glb_takes_the_animations(self):
        node = SceneNode(mesh=_triangle(), name='a')
        data = write_glb(node, animations=[Animation('turn', [spin(node, (0, 1, 0), 4.0)])])
        scene = loader.load_gltf(data, base_url='http://example/glb.glb')
        assert scene.animations[0].name == 'turn'

    def test_two_writes_of_the_same_animation_are_the_same_bytes(self):
        def make():
            node = SceneNode(mesh=_triangle(), name='a')
            lamp = SceneNode(name='l', light=PunctualLight('point', intensity=3.0, name='l'))
            return write_glb([node, lamp], animations=[Animation('m', [
                spin(node, (0, 1, 0), 4.0, duration=8.0), flicker(lamp, 'intensity', 3.0, 0.3, seed=9, duration=8.0)])])
        assert make() == make()


class TestStepAndCubic:
    def test_a_step_channel_holds_each_value_until_the_next_key(self):
        node = SceneNode(mesh=_triangle(), name='a')
        writer = GLTFWriter()
        index = writer.add_node(node)
        writer.add_animation(Animation('hop', [AnimationChannel(
            node, 'translation', [0.0, 1.0, 2.0], [[0, 0, 0], [0, 1, 0], [0, 0, 0]], 'STEP')]))
        scene, player = _play(writer)
        player.evaluate(0.9)
        assert scene.node_transforms[index].translation[1] == 0.0
        player.evaluate(1.5)
        assert scene.node_transforms[index].translation[1] == 1.0

    def test_a_cubic_channel_takes_a_tangent_either_side_of_each_value(self):
        node = SceneNode(mesh=_triangle(), name='a')
        writer = GLTFWriter()
        index = writer.add_node(node)
        values = [[0, 0, 0], [0, 0, 0], [0, 2, 0],
                  [0, 2, 0], [0, 1, 0], [0, 0, 0]]
        writer.add_animation(Animation('ease', [AnimationChannel(node, 'translation', [0.0, 1.0], values, 'CUBICSPLINE')]))
        scene, player = _play(writer)
        player.evaluate(0.25)
        h = 0.25
        out_tangent, in_tangent, end = 2.0, 2.0, 1.0
        expected = (h**3 - 2 * h**2 + h) * out_tangent + (-2 * h**3 + 3 * h**2) * end + (h**3 - h**2) * in_tangent
        assert scene.node_transforms[index].translation[1] == pytest.approx(expected, abs=1e-4)

    def test_cubic_values_need_three_rows_a_key(self):
        with pytest.raises(ValueError, match='need 6 values'):
            AnimationChannel(SceneNode(), 'translation', [0.0, 1.0], [[0, 0, 0], [0, 1, 0]], 'CUBICSPLINE')


class TestRefusals:
    def test_times_must_increase(self):
        with pytest.raises(ValueError, match='increasing'):
            AnimationChannel(SceneNode(), 'translation', [0.0, 1.0, 1.0], [[0, 0, 0]] * 3)

    def test_a_value_for_every_key(self):
        with pytest.raises(ValueError, match='need 3 values'):
            AnimationChannel(SceneNode(), 'translation', [0.0, 1.0, 2.0], [[0, 0, 0]] * 2)

    def test_a_translation_is_three_numbers(self):
        with pytest.raises(ValueError, match='3 numbers'):
            AnimationChannel(SceneNode(), 'translation', [0.0, 1.0], [[0, 0], [1, 1]])

    def test_a_rotation_key_is_a_unit_quaternion(self):
        with pytest.raises(ValueError, match='unit quaternion'):
            AnimationChannel(SceneNode(), 'rotation', [0.0, 1.0], [[0, 0, 0, 2], [0, 0, 0, 1]])

    def test_an_unknown_interpolation_is_refused(self):
        with pytest.raises(ValueError, match='interpolation'):
            AnimationChannel(SceneNode(), 'translation', [0.0], [[0, 0, 0]], 'SMOOTH')

    def test_a_value_must_be_finite(self):
        with pytest.raises(ValueError, match='not finite'):
            AnimationChannel(SceneNode(), 'translation', [0.0], [[0, float('nan'), 0]])

    def test_an_animation_with_no_channels_is_refused(self):
        with pytest.raises(ValueError, match='no channels'):
            GLTFWriter().add_animation(Animation('empty'))

    def test_a_looping_animation_whose_channels_end_apart_is_refused(self):
        a, b = SceneNode(name='a'), SceneNode(name='b')
        writer = GLTFWriter()
        writer.add_node(a)
        writer.add_node(b)
        with pytest.raises(ValueError, match='same duration'):
            writer.add_animation(Animation('x', [spin(a, (0, 1, 0), 2.0), spin(b, (0, 1, 0), 3.0)]))

    def test_an_animation_that_plays_once_may_have_channels_of_any_length(self):
        a, b = SceneNode(name='a'), SceneNode(name='b')
        writer = GLTFWriter()
        writer.add_node(a)
        writer.add_node(b)
        writer.add_animation(Animation('x', [spin(a, (0, 1, 0), 2.0), spin(b, (0, 1, 0), 3.0)], loop=False))
        ends = {round(float(writer._buffer.accessors[s['input']]['max'][0]), 6)
                for s in writer.document()['animations'][0]['samplers']}
        assert ends == {2.0, 3.0}

    def test_one_property_is_not_driven_twice(self):
        node = SceneNode(name='a')
        writer = GLTFWriter()
        writer.add_node(node)
        with pytest.raises(ValueError, match='twice'):
            writer.add_animation(Animation('x', [spin(node, (0, 1, 0), 2.0), swing(node, (0, 0, 1), 0.1, 2.0)]))

    def test_a_node_that_was_not_written_is_refused(self):
        writer = GLTFWriter()
        with pytest.raises(ValueError, match='not a node of this document'):
            writer.add_animation(Animation('x', [spin(SceneNode(name='stray'), (0, 1, 0), 2.0)]))

    def test_a_channel_with_no_target_is_refused(self):
        writer = GLTFWriter()
        with pytest.raises(ValueError, match='no target'):
            writer.add_animation(Animation('x', [AnimationChannel(None, 'intensity', [0.0], [1.0])]))


class TestPointers:
    def test_a_json_pointer_names_its_own_target(self):
        writer = GLTFWriter()
        writer.add_node(SceneNode(mesh=_triangle(), name='a'))
        writer.add_animation(Animation('x', [AnimationChannel(
            None, '/materials/0/emissiveFactor', [0.0, 1.0], [[0, 0, 0], [1, 1, 1]])]))
        channel = writer.document()['animations'][0]['channels'][0]
        assert channel['target']['extensions']['KHR_animation_pointer']['pointer'] == '/materials/0/emissiveFactor'

    def test_a_json_pointer_with_a_target_is_refused(self):
        node = SceneNode(name='a')
        writer = GLTFWriter()
        writer.add_node(node)
        with pytest.raises(ValueError, match='names its own target'):
            writer.add_animation(Animation('x', [AnimationChannel(node, '/nodes/0/scale', [0.0], [[1, 1, 1]])]))

    def test_a_node_property_other_than_a_transform_is_a_pointer(self):
        node = SceneNode(mesh=_triangle(), name='a')
        writer = GLTFWriter()
        index = writer.add_node(node)
        writer.add_animation(Animation('show', [AnimationChannel(
            node, 'extensions/KHR_node_visibility/visible', [0.0, 1.0], [1.0, 0.0], 'STEP')]))
        channel = writer.document()['animations'][0]['channels'][0]
        assert channel['target']['extensions']['KHR_animation_pointer']['pointer'] == (
            '/nodes/%d/extensions/KHR_node_visibility/visible' % index)

    def test_a_document_with_only_transform_channels_does_not_list_the_extension(self):
        node = SceneNode(mesh=_triangle(), name='a')
        writer = GLTFWriter()
        writer.add_node(node)
        writer.add_animation(Animation('x', [spin(node, (0, 1, 0), 2.0)]))
        assert 'extensionsUsed' not in writer.document()


class TestNodesThatAreNotPlain:
    def test_a_node_carrying_levels_of_detail_is_turned_as_one(self):
        fine, coarse = SceneNode(mesh=_triangle(), name='fine'), SceneNode(mesh=_triangle(), name='coarse')
        fine.lod = [coarse]
        writer = GLTFWriter()
        index = writer.add_node(fine)
        writer.add_animation(Animation('turn', [spin(fine, (0, 1, 0), 4.0)]))
        scene, player = _play(writer)
        player.evaluate(1.0)
        assert _same_rotation(scene.node_transforms[index], _turn((0, 1, 0), math.pi / 2))
