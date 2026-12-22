"""Clips made in code, for a pose or a motion the model's own clips do not carry: a hand held to the ear, a leg pedalling.

A clip made here is an ordinary :class:`~OpenGLContext.loaders.gltf.animation.Animation` on the model's mixer, played on a layer like
any other, so a crowd poses it on the GPU with the clips the file brought.  Joints are named as the model's
:class:`~OpenGLContext.character.humanoid.Humanoid` names them (``'rightUpperArm'``), and rotations are quaternions ``(x, y, z, w)``
in the joint's own space.

A clip made for one model is made for every figure of its build under one name, since a crowd reads the clips of its first figure.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from OpenGLContext.loaders.gltf.animation import Animation, Channel, Sampler

__all__ = ['axis_angle_quaternion', 'constant_pose', 'swing']


def axis_angle_quaternion(axis: Sequence[float], angle: float) -> np.ndarray:
    """The quaternion ``(x, y, z, w)`` of a turn of ``angle`` radians about ``axis``."""
    unit = np.asarray(axis, dtype='d')
    unit = unit / np.linalg.norm(unit)
    half = float(angle) / 2.0
    return np.array([*(unit * math.sin(half)), math.cos(half)])


def _slot_node(model: Any, bone: str) -> int:
    node = model.humanoid.node(bone) if model.humanoid is not None else None
    if node is None:
        raise KeyError('the model has no joint %r' % (bone,))
    return int(node)


def constant_pose(model: Any, name: str, rotations: Mapping[str, Sequence[float]], duration: float = 1.0) -> Animation:
    """A clip ``name`` that holds each joint of ``rotations`` at its quaternion, registered on ``model``'s mixer; the clip.

    Played over a mask of those joints at full weight, it replaces what the clips beneath it did to them.
    """
    channels = []
    for bone, quaternion in rotations.items():
        values = np.tile(np.asarray(quaternion, dtype='d'), (2, 1))
        channels.append(Channel(_slot_node(model, bone), 'rotation', Sampler(np.array([0.0, duration]), values, 'LINEAR', is_rotation=True)))
    clip = Animation(name, channels)
    model.mixer.clips[name] = clip
    return clip


def swing(model: Any, name: str, motions: Mapping[str, tuple[Sequence[float], float, float]], period: float, samples: int = 12) -> Animation:
    """A looping clip ``name`` in which each joint of ``motions`` swings about an axis, registered on ``model``'s mixer; the clip.

    ``motions`` maps a joint to ``(axis, amplitude in radians, phase in cycles)``: the joint's rotation at time ``t`` is a turn of
    ``amplitude * sin(2 pi (t / period + phase))`` about ``axis``, and the clip is ``period`` seconds long over ``samples`` keys.  The
    first key is the reference of an additive layer, which adds the swing to the pose beneath it.
    """
    times = np.linspace(0.0, period, samples + 1)
    channels = []
    for bone, (axis, amplitude, phase) in motions.items():
        angles = amplitude * np.sin(2.0 * math.pi * (times / period + phase))
        values = np.array([axis_angle_quaternion(axis, angle) for angle in angles])
        channels.append(Channel(_slot_node(model, bone), 'rotation', Sampler(times, values, 'LINEAR', is_rotation=True)))
    clip = Animation(name, channels)
    model.mixer.clips[name] = clip
    return clip
