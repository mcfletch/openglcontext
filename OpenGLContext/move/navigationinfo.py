"""What a scene's bound NavigationInfo asks of the context -- no GL

X3D's ``NavigationInfo`` (ISO/IEC 19775-1, 23.4.4) is bound as viewpoints are
(:mod:`vrml.x3d.binding`). The engine reads these of its fields:

A document with no NavigationInfo has X3D's default one
(:func:`document_default`): the headlight, and ``EXAMINE`` as its type. A
scene built in code with none has the headlight only where it has no lights,
and keeps the context's own navigation. Each field below is applied when the
NavigationInfo is bound and again when it changes.

- ``headlight``: true adds a headlight to the scene's own lights, false leaves
  it off (:func:`headlight`).
- ``type``: the navigation types the document asks for, in order of
  preference, as the engine's movement modes (:data:`MODES`). When a
  NavigationInfo is bound, or its ``type`` changes, the first of them the
  context's declared navigation offers is selected (:func:`apply`); ``ANY``
  and the types with no engine mode leave the choice with the player. A
  context with no declared movement modes keeps its own navigation.
- ``visibilityLimit``, where positive, is the far clipping distance, and
  half of ``avatarSize``'s collision radius the near one (:func:`clip`).
- ``speed`` scales the declared modes' speeds, and the distance the
  free-fly manager steps for a key press, relative to X3D's default of 1, so
  1 leaves the engine's own speeds and 2 doubles them (:func:`speed_factor`);
  a speed the application sets on a mode, or a step the player changes with
  the free-fly manager's keys, is the one scaled from then.
- ``avatarSize`` (radius, eye height, step height) sizes the walking avatar
  (:func:`avatar_of`, ``context.navigationAvatar``).
- ``transitionType`` and ``transitionTime`` say how the camera moves to a
  viewpoint bound after the first (:func:`transition_of`,
  :class:`OpenGLContext.passes.viewpointbinding.ViewpointTransition`), and
  ``transitionComplete`` is sent when it arrives.
"""
from __future__ import annotations

import weakref
from collections.abc import Sequence
from typing import Any, Optional

__all__ = ['HEADLIGHTS', 'MODES', 'TRANSITIONS', 'apply', 'avatar_of', 'chosen_mode', 'clip',
           'document_default', 'headlight', 'requested_modes', 'speed_factor', 'transition_of']

#: The engine's movement modes for each of X3D's navigation types, by name.
MODES: dict[str, tuple[str, ...]] = {
    'WALK': ('walk', 'fps'),
    'FLY': ('fly',),
    'EXAMINE': ('examine',),
    'LOOKAT': ('examine',),
    'EXPLORE': ('examine',),
    'NONE': (),
}

#: X3D's transition types, the first the engine knows of being used.
TRANSITIONS = ('TELEPORT', 'LINEAR', 'ANIMATE')

#: The fields each mode's speeds are held in.
SPEEDS = ('walkSpeed', 'runSpeed', 'flySpeed', 'boostSpeed', 'swimSpeed')

#: What the free-fly manager's speed is held in: the distance a key press steps.
STEP = ('STEPDISTANCE',)

#: X3D's avatarSize default: collision radius, eye height, step height.
AVATAR = (0.25, 1.6, 0.75)

#: Each mode's and each free-fly manager's own speeds, and the factor they
#: were last scaled by.
_base_speeds: weakref.WeakKeyDictionary[Any, tuple[dict[str, float], float]] = (
    weakref.WeakKeyDictionary())

#: The NavigationInfo last applied to each context, the values of the fields
#: applied from it, the viewpoint's scale and the free-fly manager scaled.
_applied: weakref.WeakKeyDictionary[Any, tuple[Any, Any, float, Any]] = (
    weakref.WeakKeyDictionary())

#: X3D's default NavigationInfo, which a document that binds none has.
_DOCUMENT_DEFAULT: list[Any] = []


def document_default() -> Any:
    """X3D's default NavigationInfo: what a document that binds none has"""
    if not _DOCUMENT_DEFAULT:
        from vrml.x3d import nodes as x3d  # noqa: PLC0415 the X3D declarations, first asked for here
        _DOCUMENT_DEFAULT.append(x3d.NavigationInfo())
    return _DOCUMENT_DEFAULT[0]


def _values(info: Any) -> tuple[Any, ...]:
    """The values of `info`'s fields apply() reads: visibilityLimit, avatarSize, speed, type"""
    return (float(info.visibilityLimit), tuple(float(value) for value in info.avatarSize),
            float(info.speed), tuple(str(value) for value in info.type))


def requested_modes(info: Any) -> Optional[list[str]]:
    """The engine's mode names `info`'s types ask for, in order; None for ``ANY`` first

    Types are read without case or quotes. ``NONE`` asks for no mode; a
    type with no engine mode is passed over. ``ANY`` after other types ends
    the list.
    """
    found: list[str] = []
    for value in info.type:
        name = str(value).strip().strip('"').upper()
        if name == 'ANY':
            return found if found else None
        for mode in MODES.get(name, ()):
            if mode not in found:
                found.append(mode)
    return found


def chosen_mode(info: Any, offered: Sequence[str]) -> Optional[str]:
    """The first mode `info` asks for that is among `offered`, or None"""
    for name in requested_modes(info) or ():
        if name in offered:
            return name
    return None


#: The values of ``ContextDefinition.headlight``: the headlight where the scene binds no NavigationInfo.
HEADLIGHTS = ('auto', 'on', 'off')


def headlight(info: Any, lights: int, document: bool = False, setting: str = 'auto') -> bool:
    """Whether a frame with `lights` of the scene's own lights has the headlight

    `info` is the bound NavigationInfo, or None where the scene has none;
    `document` says the scene was read from a VRML97 or X3D document.
    `setting` is the context's ``headlight`` (:data:`HEADLIGHTS`), which
    decides where no NavigationInfo is bound: ``auto`` gives a document the
    headlight of X3D's default NavigationInfo and a scene built in code the
    headlight where it has no lights.
    """
    if setting not in HEADLIGHTS:
        raise ValueError('headlight is one of %s, not %r' % (HEADLIGHTS, setting))
    if info is not None:
        return bool(info.headlight)
    if setting != 'auto':
        return setting == 'on'
    return document or lights == 0


def speed_factor(info: Any) -> float:
    """What `info`'s speed multiplies the modes' speeds by: speed over X3D's default 1"""
    return max(float(info.speed), 0.0)


def avatar_of(info: Any) -> tuple[float, float, float]:
    """(collision radius, eye height, step height) from `info`'s avatarSize, X3D's defaults filling in"""
    given = [float(value) for value in info.avatarSize][:3]
    radius, eye, step = given + list(AVATAR[len(given):])
    return (radius, eye, step)


def transition_of(info: Any) -> tuple[str, float]:
    """(type, seconds) of the move to a newly bound viewpoint

    The first of `info`'s transition types that is one of
    :data:`TRANSITIONS`, LINEAR where none is; a TELEPORT, or a time of 0 or
    less, is a jump. None for no NavigationInfo: LINEAR over a second.
    """
    if info is None:
        return ('LINEAR', 1.0)
    kind = 'LINEAR'
    for value in info.transitionType:
        name = str(value).strip().strip('"').upper()
        if name in TRANSITIONS:
            kind = name
            break
    seconds = float(info.transitionTime)
    if kind == 'TELEPORT' or seconds <= 0:
        return ('TELEPORT', 0.0)
    return (kind, seconds)


def _scale_own(holder: Any, names: Sequence[str], factor: float) -> None:
    """Set each of `holder`'s speeds in `names` to its own times `factor`

    A speed's own value is the one it had before it was first scaled, or one
    set since: a speed that is no longer the one this last set is taken as
    its own, scaled by the last factor.
    """
    held = _base_speeds.get(holder)
    base, last = held if held is not None else ({}, 1.0)
    for name in names:
        if not hasattr(holder, name):
            continue
        current = float(getattr(holder, name))
        if name not in base or abs(current - base[name] * last) > 1e-9:
            base[name] = current / last if last else current
        setattr(holder, name, base[name] * factor)
    _base_speeds[holder] = (base, factor)


def _scale_speeds(manager: Any, factor: float) -> None:
    """Set each declared mode's speeds to its own times `factor`"""
    for mode in manager.modes():
        _scale_own(mode, SPEEDS, factor)


def clip(platform: Any, info: Any) -> None:
    """Give `platform` `info`'s clipping distances

    The near plane at half the avatar's collision radius, as 19775-1 23.4.4
    recommends, and `info`'s visibilityLimit as the far plane where positive.
    """
    if info is None:
        return
    radius = avatar_of(info)[0]
    far = float(info.visibilityLimit)
    platform.setClipping(near=radius * 0.5 if radius > 0 else None,
                         far=far if far > 0 else None)


def apply(context: Any, info: Any, document: bool = False, scale: float = 1.0) -> None:
    """Apply `info` to `context` as it is bound, and as its fields change

    The clipping distances of the context's ``platform`` (:func:`clip`),
    the avatar size (``context.navigationAvatar``) and the speeds, each time
    one of those fields has changed; and the movement mode `info` asks for,
    when it is bound or its ``type`` changes. `info` is None where the scene
    binds none, and `document` says the scene was read from a VRML97 or X3D
    document, which then has X3D's default NavigationInfo. `scale`
    multiplies the speeds further: the bound viewpoint's
    (:meth:`~OpenGLContext.scenegraph.viewpoint.Placing.speedScale`), which
    applies with or without a NavigationInfo.

    The speeds are those of each declared movement mode, where `context`
    answers a navigation manager from ``getNavigation()``, and the distance
    its free-fly manager (``context.movementManager``) steps for a key
    press, which is what moves the camera of a context that declares no
    modes.
    """
    if info is None and document:
        info = document_default()
    fields = None if info is None else _values(info)
    free = getattr(context, 'movementManager', None)
    last = _applied.get(context)
    if (last is not None and last[0] is info and last[1] == fields
            and last[2] == float(scale) and (last[3] and last[3]()) is free):
        return
    # The manager refers to its context, so it is held weakly here.
    _applied[context] = (info, fields, float(scale),
                         None if free is None else weakref.ref(free))
    platform = getattr(context, 'platform', None)
    if platform is not None:
        clip(platform, info)
    context.navigationAvatar = None if info is None else avatar_of(info)
    factor = (1.0 if info is None else speed_factor(info)) * float(scale)
    if free is not None:
        _scale_own(free, STEP, factor)
    manager = context.getNavigation()
    if manager is None:
        return
    _scale_speeds(manager, factor)
    if info is None or fields is None:
        return
    if last is not None and last[0] is info and last[1] is not None and last[1][3] == fields[3]:
        return
    name = chosen_mode(info, [mode.name for mode in manager.selectable()])
    if name is not None:
        manager.select(name)
