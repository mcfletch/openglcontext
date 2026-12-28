"""Clips made in code: a held pose over some joints, and a swing added to the pose beneath."""
import math

import numpy as np
import pytest

from OpenGLContext.character.model import CharacterModel
from OpenGLContext.character.proclips import axis_angle_quaternion, constant_pose, swing
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from tests.helpers._character_assets import character_glb


@pytest.fixture
def model():
    return CharacterModel(load_gltf(document=parse_gltf(character_glb())))


def rotation_of(model, bone, layer_setup):
    pose = model.mixer.pose()
    weights = {}
    for layer in model.mixer.layers:
        if layer.weight and layer.tracks:
            model.mixer._apply_layer(layer, pose, weights)
    slot = model.mixer.rig.slot_of[model.humanoid.node(bone)]
    return pose[1][slot]


def same_turn(a, b):
    return abs(float(np.dot(a, b))) == pytest.approx(1.0, abs=1e-6)


def test_a_quaternion_is_made_from_an_axis_and_an_angle():
    q = axis_angle_quaternion((0.0, 0.0, 2.0), math.pi)
    assert np.allclose(q, [0.0, 0.0, 1.0, 0.0], atol=1e-12)


def test_a_constant_pose_holds_the_joint_at_its_rotation_whatever_the_time(model):
    target = axis_angle_quaternion((1.0, 0.0, 0.0), 1.1)
    constant_pose(model, 'hold', {'rightUpperArm': target})
    track = model.mixer.layer('hold', mask=model.mask('rightUpperArm')).play('hold')
    for moment in (0.0, 0.3, 5.0):
        track.time = moment
        assert same_turn(rotation_of(model, 'rightUpperArm', None), target)


def test_a_constant_pose_leaves_the_joints_it_does_not_name_to_the_clips_beneath(model):
    model.mixer.layer('base').play('raise').time = 0.5
    before = rotation_of(model, 'rightUpperLeg', None).copy()
    constant_pose(model, 'hold', {'rightUpperArm': axis_angle_quaternion((1, 0, 0), 1.1)})
    model.mixer.layer('hold', mask=model.mask('rightUpperArm')).play('hold')
    assert np.allclose(rotation_of(model, 'rightUpperLeg', None), before)


def test_a_constant_pose_is_registered_on_the_mixer_under_its_name(model):
    clip = constant_pose(model, 'hold', {'head': axis_angle_quaternion((0, 1, 0), 0.3)})
    assert model.mixer.clips['hold'] is clip and clip.duration == 1.0


def test_a_joint_the_model_does_not_have_is_a_key_error(model):
    with pytest.raises(KeyError):
        constant_pose(model, 'hold', {'tail': (0.0, 0.0, 0.0, 1.0)})


def test_a_swing_adds_nothing_at_its_reference_and_its_amplitude_a_quarter_of_a_period_on(model):
    swing(model, 'sway', {'rightUpperLeg': ((1.0, 0.0, 0.0), 0.5, 0.0)}, period=2.0)
    layer = model.mixer.layer('sway', mask=model.mask('rightUpperLeg'), additive=True)
    track = layer.play('sway', reference=0.0)
    base = rotation_of(model, 'rightUpperLeg', None).copy()
    track.time = 0.0
    assert same_turn(rotation_of(model, 'rightUpperLeg', None), base)
    track.time = 0.5
    moved = rotation_of(model, 'rightUpperLeg', None)
    turn = 2.0 * math.acos(min(1.0, abs(float(np.dot(moved, base)))))
    assert turn == pytest.approx(0.5, abs=0.02)


def test_two_joints_swing_in_the_phase_they_are_given(model):
    swing(model, 'pedal', {'leftUpperLeg': ((1, 0, 0), 0.4, 0.0), 'rightUpperLeg': ((1, 0, 0), 0.4, 0.5)}, period=1.0)
    clip = model.mixer.clips['pedal']
    values = {}
    for channel in clip.channels:
        values[channel.node_index] = channel.sampler.evaluate(0.25)
    left, right = (values[model.humanoid.node(bone)] for bone in ('leftUpperLeg', 'rightUpperLeg'))
    assert left[0] == pytest.approx(-right[0], abs=1e-6) and abs(left[0]) > 0.15
