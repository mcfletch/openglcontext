"""A body's pose between the world's quaternions and a scene ``Transform``'s axis and angle.

The physics world holds orientations as glTF quaternions ``(x, y, z, w)``; a
VRML97 ``Transform`` holds an axis and an angle in radians. The service converts
with :func:`vrml_rotation_to_quat` and :func:`quat_to_vrml_rotation`, and writes
each frame's poses onto the nodes with :func:`write_poses` (or one at a time with
:func:`write_pose`, as the debug overlay does).  :func:`write_rotations` turns
nodes that stay where they are, as the wind does.
"""
import math
from typing import Any

import numpy as np

__all__ = ['quat_to_vrml_rotation', 'vrml_rotation_to_quat', 'vrml_rotations_to_quats', 'write_pose', 'write_poses', 'write_rotations']

_ROT_FIELD_CACHE: dict[type, Any] = {}


def vrml_rotation_to_quat(rotation: Any) -> np.ndarray:
    """VRML axis-angle ``(x, y, z, angle)`` as a glTF quaternion ``(x, y, z, w)``."""
    x, y, z, a = (float(v) for v in rotation)
    length = max((x * x + y * y + z * z) ** 0.5, 1e-12)
    s = np.sin(0.5 * a) / length
    return np.array([x * s, y * s, z * s, np.cos(0.5 * a)])


def vrml_rotations_to_quats(rotations: Any) -> np.ndarray:
    """Each ``(x, y, z, angle)`` row of ``rotations`` as the row :func:`vrml_rotation_to_quat` makes of it."""
    rows = np.asarray(rotations, dtype='d').reshape(-1, 4)
    half = 0.5 * rows[:, 3]
    length = np.maximum(np.sqrt((rows[:, :3] ** 2).sum(axis=1)), 1e-12)
    return np.concatenate([rows[:, :3] * (np.sin(half) / length)[:, None], np.cos(half)[:, None]], axis=1)


def quat_to_vrml_rotation(quat: Any) -> np.ndarray:
    """A glTF quaternion ``(x, y, z, w)`` as VRML axis-angle ``(x, y, z, angle)``.

    A rotation of nothing has no axis of its own and answers ``(0, 1, 0, 0)``.
    """
    x, y, z, w = (float(v) for v in quat)
    length = max(math.sqrt(x * x + y * y + z * z + w * w), 1e-12)
    w = min(max(w / length, -1.0), 1.0)
    s = math.sqrt(max(1.0 - w * w, 0.0))
    if s < 1e-9:
        return np.array([0.0, 1.0, 0.0, 0.0])
    s *= length
    return np.array([x / s, y / s, z / s, 2.0 * math.acos(w)])


def write_pose(transform: Any, pos_row: Any, aa_row: Any) -> None:
    """Write a pose onto a scene ``Transform``: ``pos_row`` its translation, ``aa_row`` its axis and angle.

    Pass numpy rows, which the fields take on their array path. The rotation
    is announced only where something listens for it (a route or an
    observer): the dispatch on ``translation`` already invalidates the node's
    cached matrix, which depends on every translation, rotation and scale
    field.
    """
    from pydispatch.dispatcher import Any as anyone, getReceivers  # noqa: PLC0415 the scenegraph's event machinery

    transform.translation = pos_row
    kind = type(transform)
    rotation = _ROT_FIELD_CACHE.get(kind)
    if rotation is None:
        from vrml import field, protofunctions  # noqa: PLC0415 the scenegraph's field machinery, found once per class

        declared = protofunctions.getField(transform, 'rotation')
        if not isinstance(declared, field.Field):
            raise TypeError('%s.rotation is an event, which holds no pose' % (kind.__name__,))
        rotation = _ROT_FIELD_CACHE[kind] = declared
    turned = ('set', rotation)
    rotation.fset(transform, aa_row,
                  bool(getReceivers(transform, turned) or getReceivers(anyone, turned)))


#: Each node class's translation and rotation fields, and whether both store a
#: value as the base field does, so a float32 row can be stored as it is.
_POSE_FIELDS: dict[type, tuple[Any, Any, bool]] = {}


def _pose_fields(kind: type, sample: Any) -> tuple[Any, Any, bool]:
    found = _POSE_FIELDS.get(kind)
    if found is None:
        from vrml import field, protofunctions  # noqa: PLC0415 the scenegraph's field machinery, found once per class

        translation = protofunctions.getField(sample, 'translation')
        rotation = protofunctions.getField(sample, 'rotation')
        plain = all(isinstance(one, field.Field) and type(one).fset is field.Field.fset
                    for one in (translation, rotation))
        found = _POSE_FIELDS[kind] = (translation, rotation, plain)
    return found


def write_poses(transforms: Any, positions: Any, axis_angles: Any) -> None:
    """Write row ``i`` of ``positions`` ``(n, 3)`` and ``axis_angles`` ``(n, 4)`` onto ``transforms[i]``.

    The rows are made float32 once, which is what the fields hold, and each
    node is told of its new translation as :func:`write_pose` tells it. Its
    rotation is announced as well where something listens for it, a route
    from it or an observer of it, from that node or from any. A node whose
    fields store values in a way of their own is set through them.
    """
    from pydispatch.dispatcher import Any as anyone, getReceivers  # noqa: PLC0415 the scenegraph's event machinery
    from vrml.event import announce  # noqa: PLC0415 the scenegraph's event machinery

    places = np.ascontiguousarray(positions, dtype=np.float32)
    turns = np.ascontiguousarray(axis_angles, dtype=np.float32)
    heard_anywhere: dict[Any, bool] = {}
    for node, place, turn in zip(transforms, places, turns):
        translation, rotation, plain = _pose_fields(type(node), node)
        if not plain:
            write_pose(node, place, turn)
            continue
        held = node.__dict__
        held['translation'] = place
        held['rotation'] = turn
        announce(('set', translation), node, value=place)
        turned = ('set', rotation)
        anywhere = heard_anywhere.get(rotation)
        if anywhere is None:
            anywhere = heard_anywhere[rotation] = bool(getReceivers(anyone, turned))
        if anywhere or getReceivers(node, turned):
            announce(turned, node, value=turn)


def write_rotations(transforms: Any, axis_angles: Any) -> None:
    """Write row ``i`` of ``axis_angles`` ``(n, 4)`` onto ``transforms[i]`` as its ``rotation``, each announced as the field set by hand is.

    The rows are made float32 once, which is what the field holds. A node whose field stores its value in a way of its own is set through it.
    """
    from vrml.event import announce  # noqa: PLC0415 the scenegraph's event machinery

    turns = np.ascontiguousarray(axis_angles, dtype=np.float32)
    for node, turn in zip(transforms, turns, strict=True):
        _translation, rotation, plain = _pose_fields(type(node), node)
        if plain:
            node.__dict__['rotation'] = turn
            announce(('set', rotation), node, value=turn)
        else:
            node.rotation = turn
