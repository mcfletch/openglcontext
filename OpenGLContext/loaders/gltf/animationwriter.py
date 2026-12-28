"""glTF animation for the writer: what an :class:`Animation` is, and the helpers that make the common ones.

An :class:`Animation` is a name and a list of :class:`AnimationChannel`. A channel
names the thing it drives, which property of it, and the keys: ``times`` in
seconds and one value per time. :meth:`GLTFWriter.add_animation
<OpenGLContext.loaders.gltf.writer.GLTFWriter.add_animation>` writes them, or
``write_glb(content, animations=[...])`` does.

What a channel drives
---------------------

``target`` is an object the document holds, and ``path`` the property of it:

========================  ============================================  =========================
target                    path                                          written as
========================  ============================================  =========================
a ``SceneNode``           ``translation``, ``rotation``, ``scale``      the node's own channel
a ``SceneNode`` with a    ``intensity``, ``color``, ``range``           ``KHR_animation_pointer``
``PunctualLight``                                                       on the light
a ``SceneNode``           any other node property,                      ``KHR_animation_pointer``
                          ``extensions/KHR_node_visibility/visible``
a material                a property of the glTF material:              ``KHR_animation_pointer``
                          ``emissiveFactor``,                           on every glTF material
                          ``extensions/KHR_materials_emissive_          written from it
                          strength/emissiveStrength``,
                          ``pbrMetallicRoughness/baseColorTexture/
                          extensions/KHR_texture_transform/offset``
None                      a JSON pointer, ``/materials/2/...``          ``KHR_animation_pointer``
========================  ============================================  =========================

The node, light or material is the object that was written to the same document;
the writer finds its index. A light two nodes share (two identical
:class:`~OpenGLContext.loaders.gltf.writer.PunctualLight` values are one glTF light)
cannot be driven for one of them alone, and the writer refuses it: give each
light that is animated a name of its own.

Looping
-------

glTF has no loop flag. :class:`~OpenGLContext.loaders.gltf.animation.Player`
wraps its time by the animation's duration, the time of the last key of the
longest channel, and a shorter channel holds its last value from its own end to the
wrap. An animation that loops therefore has every channel end at the same time,
and each channel return to its first value there. ``Animation(loop=True)``, the
default, checks the first of those when it is written; the helpers below write
the second. They take ``duration`` and write whole cycles up to it, so a
swing of period 7.5 s and a spin of 12 s share the animation of 60 s that holds
both. ``oglc-view`` and ``GLTFScene.player()`` loop an animation, and ``--anim-time``
pins one instant.

An animation holds one clock, and ``oglc-view`` plays one animation at a time:
a document that moves many things writes them as the channels of one
:class:`Animation`.

Helpers
-------

:func:`spin`, :func:`swing`, :func:`bob`, :func:`pulse`, :func:`flicker` and
:func:`scroll` return an :class:`AnimationChannel` each. A channel that moves a
node starts from the node's own translation and rotation, so the node is placed
as it is written and the motion is about that placement.

See ``docs/baking.rst#writing-animation``.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Optional, cast

import numpy as np

__all__ = [
    'EXTENSION', 'INTERPOLATIONS', 'Animation', 'AnimationChannel',
    'bob', 'flicker', 'pulse', 'scroll', 'spin', 'swing',
]

#: The extension that lets a channel drive a property other than a node's transform.
EXTENSION = 'KHR_animation_pointer'

#: The interpolations glTF defines for a sampler.
INTERPOLATIONS = ('LINEAR', 'STEP', 'CUBICSPLINE')

#: The properties of a node an animation channel drives without the extension.
TRANSFORM_PATHS = ('translation', 'rotation', 'scale')

#: The properties of a node's ``KHR_lights_punctual`` light a channel names by their own name.
LIGHT_PATHS = ('intensity', 'color', 'range')

#: A written time differs from the stated one by at most this many seconds (float32 at a minute).
_TIME_TOLERANCE = 1e-4

_UNIT_TOLERANCE = 1e-3


@dataclass
class AnimationChannel:
    """One property over time: ``times`` in seconds, increasing, and a value for each.

    ``values`` is ``(N,)`` for a scalar and ``(N, C)`` for a vector: 3 for a
    translation, scale or colour, 4 for a rotation (an xyzw quaternion of unit
    length). ``'CUBICSPLINE'`` takes ``(3N, C)``: in-tangent, value and
    out-tangent for each key, as the glTF specification defines it. ``target``
    and ``path`` say what is driven; see the table in this module's docstring.
    """

    target: Any
    path: str
    times: Any
    values: Any
    interpolation: str = 'LINEAR'

    def __post_init__(self) -> None:
        self.times = np.asarray(self.times, dtype='f8').ravel()
        values = np.asarray(self.values, dtype='f8')
        self.values = values.reshape(len(values), -1) if values.ndim else values
        label = self._label()
        if self.interpolation not in INTERPOLATIONS:
            raise ValueError("%s: interpolation %r is not one of %s"
                             % (label, self.interpolation, ', '.join(INTERPOLATIONS)))
        times = self.times
        if len(times) == 0:
            raise ValueError("%s has no keys" % label)
        if not np.all(np.isfinite(times)) or times[0] < 0.0 or np.any(np.diff(times) <= 0.0):
            raise ValueError("%s: key times must be finite, not negative and increasing" % label)
        rows = (3 if self.interpolation == 'CUBICSPLINE' else 1) * len(times)
        if values.ndim == 0 or len(self.values) != rows:
            raise ValueError("%s: %d keys of %s need %d values, not %d"
                             % (label, len(times), self.interpolation, rows,
                                0 if values.ndim == 0 else len(self.values)))
        if not np.all(np.isfinite(self.values)):
            raise ValueError("%s: a value is not finite" % label)
        width = self.values.shape[1]
        if self.path in TRANSFORM_PATHS and hasattr(self.target, 'children'):
            need = 4 if self.path == 'rotation' else 3
            if width != need:
                raise ValueError("%s: a %s is %d numbers, not %d" % (label, self.path, need, width))
        if self.is_rotation:
            keys = self.values[1::3] if self.interpolation == 'CUBICSPLINE' else self.values
            if np.any(np.abs(np.linalg.norm(keys, axis=1) - 1.0) > _UNIT_TOLERANCE):
                raise ValueError("%s: a rotation key is not a unit quaternion" % label)

    @property
    def is_rotation(self) -> bool:
        """Whether the channel drives a quaternion, which the player interpolates as one."""
        return self.path == 'rotation' or (self.path.startswith('/nodes/') and self.path.endswith('/rotation'))

    @property
    def duration(self) -> float:
        """The time of the channel's last key, in seconds."""
        return float(self.times[-1])

    def _label(self) -> str:
        name = getattr(self.target, 'name', None) or getattr(self.target, 'DEF', None)
        return 'channel %s of %s' % (self.path, repr(name) if name else type(self.target).__name__)


@dataclass
class Animation:
    """A named set of channels that share one clock.

    ``loop`` says the animation plays round and round, which is how
    ``oglc-view`` plays every one; it requires every channel to end at the same
    time, since the clock wraps at the longest and a shorter channel would hold
    still for the rest of the cycle. ``loop=False`` allows channels of any
    length, for a clip that plays once.
    """

    name: Optional[str] = None
    channels: list[AnimationChannel] = field(default_factory=list)
    loop: bool = True

    @property
    def duration(self) -> float:
        """The time of the last key of the longest channel, in seconds."""
        return max((channel.duration for channel in self.channels), default=0.0)

    def check(self) -> None:
        """Raise ``ValueError`` where the animation has no channel, drives one property twice, or loops with channels of different lengths."""
        if not self.channels:
            raise ValueError("animation %r has no channels" % (self.name,))
        driven: list[tuple[Any, str]] = []
        for channel in self.channels:
            if any(target is channel.target and path == channel.path for target, path in driven):
                raise ValueError("animation %r drives %s twice; glTF allows one channel for each property of an object"
                                 % (self.name, channel._label()))
            driven.append((channel.target, channel.path))
        if self.loop:
            length = self.duration
            for channel in self.channels:
                if abs(channel.duration - length) > _TIME_TOLERANCE:
                    raise ValueError(
                        "animation %r loops, and %s ends at %.4g s where the animation ends at %.4g s: "
                        "give every helper the same duration, or pass loop=False"
                        % (self.name, channel._label(), channel.duration, length))


# --- the helpers --------------------------------------------------------------

def _axis(axis: Sequence[float]) -> np.ndarray:
    vector = np.asarray(axis, dtype='f8').ravel()
    length = float(np.linalg.norm(vector))
    if vector.shape != (3,) or not math.isfinite(length) or length < 1e-9:
        raise ValueError("an axis is three numbers that are not all zero, not %r" % (tuple(axis),))
    return cast('np.ndarray', vector / length)


def _cycles(period: float, duration: Optional[float], what: str) -> tuple[float, int]:
    """The duration and the whole number of periods in it."""
    if not (math.isfinite(period) and period > 0.0):
        raise ValueError("%s: the period is a positive number of seconds, not %r" % (what, period))
    total = float(period if duration is None else duration)
    cycles = total / period
    if not (math.isfinite(total) and total > 0.0) or abs(cycles - round(cycles)) > 1e-6 or round(cycles) < 1:
        raise ValueError("%s: a period of %.6g s does not fit a whole number of times in %.6g s, "
                         "so the animation would jump where it loops" % (what, period, total))
    return total, int(round(cycles))


def _rest(node: Any, key: str) -> np.ndarray:
    value = getattr(node, key, None)
    if value is None:
        return np.array([0.0, 0.0, 0.0, 1.0] if key == 'rotation' else [0.0, 0.0, 0.0])
    return np.asarray(value, dtype='f8').ravel()


def _axis_angle(axis: np.ndarray, angles: np.ndarray) -> np.ndarray:
    """``(N, 4)`` xyzw quaternions turning by ``angles`` about the unit ``axis``."""
    half = np.asarray(angles, dtype='f8') / 2.0
    return np.column_stack([np.outer(np.sin(half), axis), np.cos(half)])


def _compose(rest: np.ndarray, turns: np.ndarray) -> np.ndarray:
    """``rest`` followed by each of ``turns`` about the node's own axes, hemisphere-continuous.

    The product is the node's rotation with each turn applied in the node's own frame.
    Consecutive quaternions are kept on one side of the hypersphere, so the
    player's shortest-arc interpolation runs along the path the keys describe.
    """
    ax, ay, az, aw = rest
    x, y, z, w = turns.T
    out = np.column_stack([
        aw * x + ax * w + ay * z - az * y,
        aw * y - ax * z + ay * w + az * x,
        aw * z + ax * y - ay * x + az * w,
        aw * w - ax * x - ay * y - az * z])
    for index in range(1, len(out)):
        if float(np.dot(out[index], out[index - 1])) < 0.0:
            out[index] = -out[index]
    return out


def _keys(per_period: int, cycles: int, period: float) -> np.ndarray:
    return np.arange(per_period * cycles + 1) * (period / per_period)


def spin(node: Any, axis: Sequence[float], period: float, *, duration: Optional[float] = None,
         phase: float = 0.0, keys_per_turn: int = 8) -> AnimationChannel:
    """A uniform turn of ``node`` about ``axis`` in its own frame, one turn every ``period`` seconds.

    A negative ``period`` turns the other way. ``phase`` is the fraction of a turn
    the node has made at time 0. Between two keys the player's slerp turns about
    the axis at a steady rate, so a turn of any ``keys_per_turn`` of at least 3
    is exact; the default of 8 keeps each step well under half a turn.
    ``duration`` is the animation's, a whole number of periods; None writes one.
    """
    if keys_per_turn < 3:
        raise ValueError("a turn needs at least 3 keys, so that no step is half a turn or more")
    sign = -1.0 if period < 0 else 1.0
    _total, cycles = _cycles(abs(period), duration, 'spin')
    times = _keys(keys_per_turn, cycles, abs(period))
    angles = sign * 2.0 * math.pi * (times / abs(period) + phase)
    values = _compose(_rest(node, 'rotation'), _axis_angle(_axis(axis), angles))
    return AnimationChannel(node, 'rotation', times, values)


def swing(node: Any, axis: Sequence[float], amplitude: float, period: float, *,
          phase: float = 0.0, duration: Optional[float] = None, keys_per_period: int = 16) -> AnimationChannel:
    """A pendulum: ``node`` turns about ``axis`` in its own frame by up to ``amplitude`` radians each side of where it is placed.

    The angle is ``amplitude * sin(2 pi (t / period + phase))``. Linear
    interpolation between ``keys_per_period`` keys departs from the sine by at most
    ``amplitude * (pi / keys_per_period) ** 2 / 2``, 2 per cent of the amplitude at 16.
    """
    if keys_per_period < 8:
        raise ValueError("a swing needs at least 8 keys a period to follow its sine")
    _total, cycles = _cycles(period, duration, 'swing')
    times = _keys(keys_per_period, cycles, period)
    angles = amplitude * np.sin(2.0 * math.pi * (times / period + phase))
    values = _compose(_rest(node, 'rotation'), _axis_angle(_axis(axis), angles))
    return AnimationChannel(node, 'rotation', times, values)


def bob(node: Any, axis: Sequence[float], amplitude: float, period: float, *,
        phase: float = 0.0, duration: Optional[float] = None, keys_per_period: int = 16) -> AnimationChannel:
    """``node`` moves along ``axis``, in its parent's frame, up to ``amplitude`` metres either side of where it is placed.

    The offset is ``amplitude * sin(2 pi (t / period + phase))``, followed by
    :func:`swing`'s interpolation.
    """
    if keys_per_period < 8:
        raise ValueError("a bob needs at least 8 keys a period to follow its sine")
    _total, cycles = _cycles(period, duration, 'bob')
    times = _keys(keys_per_period, cycles, period)
    offsets = amplitude * np.sin(2.0 * math.pi * (times / period + phase))
    values = _rest(node, 'translation') + np.outer(offsets, _axis(axis))
    return AnimationChannel(node, 'translation', times, values)


def _property(base: Any, scale: np.ndarray) -> np.ndarray:
    """``base`` (a number or a vector) times each of ``scale``: ``(N,)`` or ``(N, C)``."""
    base_array = np.asarray(base, dtype='f8')
    if base_array.ndim == 0:
        return cast('np.ndarray', float(base_array) * scale)
    return np.outer(scale, base_array.ravel())


def pulse(target: Any, path: str, base: Any, depth: float, period: float, *,
          phase: float = 0.0, duration: Optional[float] = None, keys_per_period: int = 16) -> AnimationChannel:
    """A slow rise and fall of a property: ``base * (1 + depth * sin(2 pi (t / period + phase)))``.

    ``base`` is the property's value, a number or a vector (a light's ``color``,
    a material's ``emissiveFactor``), and ``depth`` the fraction it varies by,
    under 1 for a property that stays positive.
    """
    if keys_per_period < 8:
        raise ValueError("a pulse needs at least 8 keys a period to follow its sine")
    _total, cycles = _cycles(period, duration, 'pulse')
    times = _keys(keys_per_period, cycles, period)
    return AnimationChannel(target, path, times,
                            _property(base, 1.0 + depth * np.sin(2.0 * math.pi * (times / period + phase))))


def flicker(target: Any, path: str, base: Any, depth: float, seed: int, duration: float, *,
            rate: tuple[float, float] = (3.0, 6.0)) -> AnimationChannel:
    """An uneven flicker of a property about ``base``, written as keys, the same for the same ``seed``.

    The value is ``base * (1 + depth * u)`` with ``u`` drawn from -1 to 1 at each
    key. Keys fall between ``1 / (2 * rate[1])`` and ``1 / (2 * rate[0])`` seconds
    apart, so the light changes ``rate[0]`` to ``rate[1]`` times a second in a
    mix that has no period. The last key repeats the first, and the keys end at
    ``duration``, so the flicker loops without a jump.
    """
    low, high = rate
    if not (0.0 < low <= high) or not (math.isfinite(duration) and duration > 0.0):
        raise ValueError("flicker: rate is (low, high) in Hz with 0 < low <= high, and duration is positive seconds")
    generator = np.random.default_rng(seed)
    times = [0.0]
    while True:
        step = float(generator.uniform(1.0 / (2.0 * high), 1.0 / (2.0 * low)))
        if duration - times[-1] - step < 1.0 / (2.0 * high):
            break
        times.append(times[-1] + step)
    times.append(duration)
    noise = generator.uniform(-1.0, 1.0, len(times))
    noise[-1] = noise[0]
    return AnimationChannel(target, path, times, _property(base, 1.0 + depth * noise))


def scroll(material: Any, texture: str, velocity: Sequence[float], duration: float, *,
           offset: Sequence[float] = (0.0, 0.0)) -> AnimationChannel:
    """A texture of ``material`` slides by ``velocity`` (u, v) texture widths a second, from ``offset``.

    ``texture`` is the glTF texture-info key, ``'pbrMetallicRoughness/baseColorTexture'``
    or ``'emissiveTexture'`` among them, and the channel drives its
    ``KHR_texture_transform`` offset. The texture repeats, and the offset
    returns to where it began across ``duration`` only where each component of
    ``velocity * duration`` is a whole number; any other loops with a jump.
    """
    moved = np.asarray(velocity, dtype='f8').ravel() * float(duration)
    if moved.shape != (2,) or np.any(np.abs(moved - np.round(moved)) > 1e-6):
        raise ValueError("scroll: moving %s texture widths in %.6g s does not return to the start, so the "
                         "animation would jump where it loops; choose a velocity of whole widths over the duration"
                         % (tuple(float(v) for v in moved), duration))
    start = np.asarray(offset, dtype='f8').ravel()
    values = np.array([start, start + moved])
    return AnimationChannel(material, texture.strip('/') + '/extensions/KHR_texture_transform/offset',
                            [0.0, float(duration)], values)
