"""People and animals: pedestrians in five poses, a dog, a cyclist and a rider.

A pedestrian is one of the twelve figures of :mod:`~OpenGLContext.bin.showcase.assets.figures` (skinned glTF made by ``opengl_people``),
loaded as a :class:`~OpenGLContext.character.CharacterModel` and held in a frozen pose of one of its clips: ``Idle_Loop`` to stand,
``Walk_Loop`` mid-stride to walk, ``Sitting_Idle_Loop`` to sit, ``Idle_Talking_Loop`` to wait and ``Idle_Loop`` with the right hand brought
up to the ear for a phone call.  The model stays on the asset as ``asset.model``, so a scene that wants a figure to move calls
``context.animate(asset.model)`` and plays a clip.  Where the roster has not been generated the pedestrian is a low-poly mannequin with the
same pose, built from boxes and spheres, so the library works without the content.

The dog is built here from tubes and lofts, because the roster has no animals; its coat is a seeded pattern of colour and fur.
"""
from __future__ import annotations

import logging
import math
from typing import Any, Optional

import numpy as np

from OpenGLContext.bin.showcase.assets import figures, kit, materials, textures
from OpenGLContext.scenegraph import basenodes

log = logging.getLogger(__name__)

__all__ = ['POSES', 'cyclist', 'dog', 'pedestrian', 'rider']

POSES = ('stand', 'walk', 'sit', 'wait', 'phone')

#: The clip each pose holds, and the fraction of it the frozen frame is taken at.
CLIPS = {'stand': ('Idle_Loop', 0.35), 'walk': ('Walk_Loop', 0.15), 'sit': ('Sitting_Idle_Loop', 0.5), 'wait': ('Idle_Talking_Loop', 0.3),
         'phone': ('Idle_Loop', 0.6)}


def _fur(colour: tuple[float, float, float], pattern: float = 0.0, seed: int = 0) -> Any:
    fibre = textures.fbm2(256, 90, 6, seed, 3)
    patch = textures.fbm2(256, 3, 3, seed + 1, 4)
    shade = (0.7 + 0.5 * fibre) * (1.0 - 0.5 * pattern * (patch > 0.55))
    base = np.asarray(colour)[None, None, :] * shade[..., None]
    from OpenGLContext.scenegraph import surfaces  # noqa: PLC0415 only the fur maps need it
    return materials._textured(surfaces.Maps(np.clip(base, 0, 1), np.full((256, 256), 0.85), np.zeros((256, 256)), fibre), relief=1.5)


def _compose(a: tuple[float, ...], b: tuple[float, ...]) -> tuple[float, float, float, float]:
    """The axis-angle rotation of ``b`` then ``a``."""
    matrix = kit.rotation_matrix(a[:3], float(a[3])) @ kit.rotation_matrix(b[:3], float(b[3]))
    angle = math.acos(max(-1.0, min(1.0, (np.trace(matrix) - 1.0) / 2.0)))
    if angle < 1e-6:
        return (0.0, 1.0, 0.0, 0.0)
    axis = np.array([matrix[2, 1] - matrix[1, 2], matrix[0, 2] - matrix[2, 0], matrix[1, 0] - matrix[0, 1]])
    norm = np.linalg.norm(axis)
    if norm < 1e-9:
        return (0.0, 1.0, 0.0, 0.0)
    axis /= norm
    return (float(axis[0]), float(axis[1]), float(axis[2]), angle)


def _turn_bone(model: Any, bone: str, rotation: tuple[float, float, float, float]) -> None:
    """Turn a humanoid bone's node by ``rotation`` about its own axes, on top of the pose the clip gave it."""
    node = model.humanoid.transform(bone)
    if node is not None:
        node.rotation = _compose(tuple(float(v) for v in node.rotation), rotation)


def _bounds(model: Any) -> tuple[np.ndarray, np.ndarray]:
    names = ('head', 'leftFoot', 'rightFoot', 'leftHand', 'rightHand', 'hips', 'leftToes', 'rightToes')
    points = [model.humanoid.position(n) for n in names if model.humanoid.position(n) is not None]
    cloud = np.asarray(points, 'd')
    low = np.array([-0.3, 0.0, -0.3])
    high = np.array([0.3, 0.0, 0.3])
    low = np.minimum(low, cloud.min(axis=0) - 0.12)
    high = np.maximum(high, cloud.max(axis=0) + 0.12)
    low[1] = 0.0
    high[1] = float(cloud[:, 1].max()) + 0.12
    return low, high


def _character(name: str, pose: str, seed: int) -> Optional[kit.Asset]:
    """The figure ``name`` in ``pose`` as an asset, or None where its file is not in the content directory."""
    import os  # noqa: PLC0415 only a figure load looks at the disk
    path = figures.figure_path(name)
    if not os.path.exists(path):
        return None
    from OpenGLContext.character import CharacterModel  # noqa: PLC0415 the character package pulls in the loaders
    model = CharacterModel.load(path)
    clip, fraction = CLIPS[pose]
    model.play(clip)
    model.update(fraction * float(model.clips[clip].duration) + 0.003 * (seed % 7))
    if pose == 'phone':
        _turn_bone(model, 'rightUpperArm', (0.0, 0.0, 1.0, 0.0))
    asset = kit.Asset()
    holder = basenodes.Transform(rotation=(0.0, 1.0, 0.0, math.pi), children=[model.group])
    asset.children.append(holder)
    asset.model = model                                
    asset.bounds = _bounds(model)
    asset.triangles = _count(model.group)
    asset.material_names = frozenset(_materials(model.group))
    return asset


def _count(node: Any) -> int:
    total = 0
    for child in getattr(node, 'children', []):
        geometry = getattr(child, 'geometry', None)
        indices = getattr(geometry, 'indices', None)
        if indices is not None:
            total += len(indices) // 3
        total += _count(child)
    return total


def _materials(node: Any) -> set[str]:
    found: set[str] = set()
    for child in getattr(node, 'children', []):
        look = getattr(child, 'appearance', None)
        material = getattr(look, 'material', None)
        if material is not None and type(child).__name__ == 'Shape':
            found.add(str(getattr(material, 'DEF', '') or 'figure.' + type(material).__name__))
        found |= _materials(child)
    return found


# --- the mannequin ---------------------------------------------------------------------------------------------

def _mannequin(name: str, pose: str, seed: int) -> kit.Asset:
    """A pedestrian of boxes and spheres in ``pose``, for where the content has not been made."""
    def make() -> kit.Builder:
        rng = np.random.default_rng(seed)
        palette = ['#3a4a6a', '#6a3a3a', '#3a6a4a', '#5a5a5a', '#6a5a3a', '#2a2a30']
        top = 'plastic:' + palette[seed % len(palette)]
        legs = 'plastic:' + palette[(seed // 3 + 2) % len(palette)]
        skin = 'plastic:#b88a6a'
        builder = kit.Builder('pedestrian.' + pose)
        sitting = pose == 'sit'
        hip_y = 0.5 if sitting else 0.95
        stride = 0.28 if pose == 'walk' else 0.0
        for side in (-1, 1):
            foot = (side * 0.1, 0.0, side * stride * (1 if side > 0 else -1))
            knee = (side * 0.1, 0.5 if not sitting else 0.5, foot[2] * 0.5 + (0.38 if sitting else 0.0))
            hip = (side * 0.1, hip_y, 0.0)
            if sitting:
                knee = (side * 0.1, 0.5, -0.42)
                foot = (side * 0.1, 0.05, -0.45)
            builder.add(legs, kit.bar(hip, knee, 0.07, 8, 0.3, 0.055))
            builder.add(legs, kit.bar(knee, (foot[0], max(foot[1], 0.06), foot[2]), 0.055, 8, 0.3, 0.04))
            builder.add('plastic:#1c1c20', kit.box((0.1, 0.07, 0.26), 0.02, 0.3), matrix=kit.trs((foot[0], 0.04, foot[2] - 0.05)))
        builder.add(top, kit.box((0.36, 0.55, 0.22), 0.07, 0.3), matrix=kit.trs((0, hip_y + 0.32, 0)))
        builder.add(legs, kit.box((0.34, 0.2, 0.22), 0.07, 0.3), matrix=kit.trs((0, hip_y + 0.02, 0)))
        builder.add(skin, kit.sphere((0.09, 0.11, 0.1), 12), matrix=kit.trs((0, hip_y + 0.8, 0)))
        builder.add('plastic:#18181a', kit.sphere((0.095, 0.06, 0.105), 12), matrix=kit.trs((0, hip_y + 0.87, 0.005)))
        builder.add(skin, kit.bar((0, hip_y + 0.62, 0), (0, hip_y + 0.72, 0), 0.04, 6))
        for side in (-1, 1):
            shoulder = (side * 0.22, hip_y + 0.55, 0.0)
            phone_arm = pose == 'phone' and side > 0
            elbow = (side * 0.27, hip_y + 0.32, 0.03) if not phone_arm else (side * 0.28, hip_y + 0.42, -0.12)
            hand = (side * 0.27, hip_y + 0.1, 0.05) if not phone_arm else (side * 0.14, hip_y + 0.75, -0.06)
            if pose == 'walk':
                elbow = (side * 0.25, hip_y + 0.32, -side * 0.1)
                hand = (side * 0.25, hip_y + 0.12, -side * 0.2)
            builder.add(top, kit.bar(shoulder, elbow, 0.05, 8, 0.3, 0.042))
            builder.add(skin, kit.bar(elbow, hand, 0.04, 8, 0.3, 0.032))
            builder.add(skin, kit.sphere(0.04, 8), matrix=kit.trs(hand))
        del rng
        return builder
    return kit.cached(('mannequin', name, pose, seed % 6), make).instance()


# --- the API -------------------------------------------------------------------------------------------------------

def pedestrian(seed: int, pose: str = 'stand', *, clothing: Optional[str] = None) -> kit.Asset:
    """A person of the roster in ``pose``, standing on the ground with the face toward -Z.

    ``pose`` is one of :data:`POSES`.  ``seed`` chooses the figure from the roster (and the instant of its pose); ``clothing`` names one directly
    (``'woman.coat'``, see :data:`~OpenGLContext.bin.showcase.assets.figures.FIGURES`).  The asset has ``model``, its
    :class:`~OpenGLContext.character.CharacterModel`, which a scene animates with ``context.animate(asset.model)``; where the figure has not been generated
    the asset is a mannequin of the same pose with ``model`` None.  Each call loads its own copy of the figure.
    """
    if pose not in POSES:
        raise ValueError('no pose %r; the poses are %s' % (pose, ', '.join(POSES)))
    roster = [f.name for f in figures.FIGURES]
    name = clothing if clothing is not None else roster[seed % len(roster)]
    if name not in roster:
        raise ValueError('no figure %r in the roster; the figures are %s' % (name, ', '.join(roster)))
    asset = _character(name, pose, seed)
    if asset is None:
        log.info('figure %s is not in %s; using a mannequin (python -m OpenGLContext.bin.showcase.assets.figures makes them)', name, figures.figure_directory())
        asset = _mannequin(name, pose, seed)
        asset.model = None                            
    return asset


# --- the dog ----------------------------------------------------------------------------------------------------

def _dog_template(seed: int) -> kit.Builder:
    rng = np.random.default_rng(seed + 77)
    coats = [((0.45, 0.3, 0.13), 0.0), ((0.08, 0.07, 0.06), 0.0), ((0.62, 0.55, 0.42), 0.0), ((0.5, 0.32, 0.17), 0.8), ((0.55, 0.52, 0.5), 0.9)]
    colour, pattern = coats[seed % len(coats)]
    name = 'fur:%s:%s' % (','.join('%.3f' % c for c in colour), pattern)
    materials.register(name, lambda: _fur(colour, pattern, seed))
    builder = kit.Builder('dog')
    length, height = 0.95, 0.58
    stations = 18
    rings = []
    for i in range(stations):
        t = i / (stations - 1.0)
        z = -length / 2 + length * t
        chest = 0.5 + 0.5 * math.sin(math.pi * min(1.0, 0.15 + 0.8 * t)) ** 0.8
        width = 0.085 + 0.065 * chest * (1.0 - 0.3 * max(0.0, t - 0.5))
        up = 0.14 + 0.07 * chest * (1.0 - 0.4 * t)
        y0 = height - 0.04 - 0.01 * t
        taper = 1.0 if t > 0.04 and t < 0.96 else 0.5
        ring = [(width * math.cos(a) * taper, y0 + up * math.sin(a) * taper - 0.04 * max(0.0, -math.sin(a)) - 0.0, z) for a in np.linspace(0, 2 * math.pi, 14, endpoint=False)]
        rings.append(ring)
    builder.add(name, kit.loft(np.asarray(rings), True, 0.3, True, caps='fb'))
    head_down = 0.1 + 0.2 * rng.random()
    neck = kit.bezier([(0, height + 0.0, -length / 2 + 0.1), (0, height + 0.13, -length / 2 - 0.1), (0, height + 0.12 - head_down, -length / 2 - 0.26)], 8)
    builder.add(name, kit.tube(neck, np.linspace(0.075, 0.062, len(neck)), 8, 0.3))
    head_at = neck[-1]
    builder.add(name, kit.sphere((0.06, 0.06, 0.08), 10), matrix=kit.trs(head_at + (0, 0, -0.03)))
    builder.add(name, kit.box((0.06, 0.05, 0.14), 0.02, 0.3), matrix=kit.trs(head_at + (0, -0.02, -0.15), (1, 0, 0, 0.12)))
    builder.add('plastic:#0c0c0e', kit.sphere((0.022, 0.016, 0.02), 6), matrix=kit.trs(head_at + (0, -0.005, -0.225)))
    for side in (-1, 1):
        builder.add('plastic:#080808', kit.sphere(0.011, 6), matrix=kit.trs(head_at + (side * 0.04, 0.025, -0.1)))
        ear = kit.card_strip(np.array([head_at + (side * 0.045, 0.05, 0.0), head_at + (side * 0.085, 0.03, 0.02), head_at + (side * 0.1, -0.04, 0.04)]), np.array([0.05, 0.07, 0.04]), (0, 1, 0))
        builder.add(name, ear)
    tail = kit.bezier([(0, height - 0.05, length / 2 - 0.04), (0, height + 0.06, length / 2 + 0.12), (0, height + 0.02, length / 2 + 0.28)], 8)
    builder.add(name, kit.tube(tail, np.linspace(0.035, 0.012, len(tail)), 6, 0.3))
    for sz, zc in ((-1, -length / 2 + 0.14), (1, length / 2 - 0.14)):
        for sx in (-1, 1):
            hip = np.array([sx * 0.07, height - 0.12, zc])
            knee = hip + (0.0, -0.22, 0.06 * sz)
            hock = knee + (0.0, -0.18, -0.08 * sz) if sz > 0 else knee + (0.0, -0.18, 0.04)
            paw = np.array([hock[0], 0.02, hock[2] - (0.02 if sz > 0 else 0.0)])
            builder.add(name, kit.tube(np.array([hip, knee, hock, paw]), [0.055 if sz > 0 else 0.045, 0.038, 0.026, 0.024], 7, 0.3))
            builder.add(name, kit.box((0.05, 0.04, 0.09), 0.015, 0.3), matrix=kit.trs(paw + (0, 0.0, -0.015)))
    builder.add('rubber', kit.tube(kit.bezier([(0.0, height + 0.02, -length / 2 + 0.07), (0.0, height - 0.06, -length / 2 + 0.07)], 4), 0.02, 5, 0.2))
    return builder


def dog(seed: int = 0) -> kit.Asset:
    """A dog standing, nose toward -Z, about 0.9 m long and 0.6 m at the shoulder: a lofted body, a bent neck, a head with ears, four jointed legs and a tail.

    The coat is one of five (tan, black, cream, brindle, grey patched) chosen by ``seed``.
    """
    return kit.cached(('dog', seed % 5, seed), lambda: _dog_template(seed)).instance()


# --- a person on a vehicle -------------------------------------------------------------------------------------

def _mounted(name: str, vehicle: kit.Asset, pose_clip: str, seat: tuple[float, float, float], turn: float = 0.0) -> kit.Asset:
    """A figure seated at ``seat`` on ``vehicle``, a group of the two."""
    group = kit.Asset()
    group.children.append(vehicle)
    group.lights = list(vehicle.lights)
    group.named = dict(vehicle.named)
    group.wheels = list(vehicle.wheels)
    group.bounds = vehicle.bounds
    group.triangles = vehicle.triangles
    group.material_names = vehicle.material_names
    group.model = None                               
    person = _character(name, 'stand', 0)
    if person is not None:
        model = person.model                         
        model.play(pose_clip)
        model.update(0.3)
        holder = person.children[0]
        holder.translation = seat
        holder.rotation = (0.0, 1.0, 0.0, math.pi + turn)
        group.children.append(person)
        group.model = model
        group.triangles += person.triangles
        group.material_names = group.material_names | person.material_names
        low, high = group.bounds
        group.bounds = (low, np.maximum(high, np.array([high[0], 1.85, high[2]])))
    else:
        mannequin = _mannequin(name, 'sit', 3)
        mannequin.translation = (seat[0], seat[1] - 0.45, seat[2] + 0.1)
        group.children.append(mannequin)
        group.triangles += mannequin.triangles
        group.material_names = group.material_names | mannequin.material_names
        low, high = group.bounds
        group.bounds = (low, np.maximum(high, np.array([high[0], 1.7, high[2]])))
    return group


def cyclist(seed: int = 4) -> kit.Asset:
    """A person on a bicycle, riding toward -Z; the bicycle is :func:`~OpenGLContext.bin.showcase.assets.props.bicycle`, so its wheels are in ``named``."""
    from OpenGLContext.bin.showcase.assets import props  # noqa: PLC0415 props imports this module's siblings
    names = [f.name for f in figures.FIGURES]
    return _mounted(names[seed % len(names)], props.bicycle(), 'Sitting_Idle_Loop', (0.0, 0.52, 0.2))


def rider(seed: int = 9) -> kit.Asset:
    """A person on a small motorbike, riding toward -Z; the bike is :func:`~OpenGLContext.bin.showcase.assets.props.motorbike`."""
    from OpenGLContext.bin.showcase.assets import props  # noqa: PLC0415 props imports this module's siblings
    names = [f.name for f in figures.FIGURES]
    return _mounted(names[seed % len(names)], props.motorbike(), 'Driving_Loop', (0.0, 0.42, 0.18))
