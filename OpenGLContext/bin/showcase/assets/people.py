"""People and animals: pedestrians in five poses, a dog, a cyclist and a rider.

A pedestrian is one of the twelve figures of :mod:`~OpenGLContext.bin.showcase.assets.figures` (skinned glTF made by ``opengl_people``),
loaded as a :class:`~OpenGLContext.character.CharacterModel` and held in a frozen pose of one of its clips: ``Idle_Loop`` to stand,
``Walk_Loop`` mid-stride to walk, ``Sitting_Idle_Loop`` to sit, ``Idle_Talking_Loop`` to wait and ``Idle_Loop`` with the right hand brought
up to the ear for a phone call.  The model stays on the asset as ``asset.model`` and what the figure is doing as ``asset.activity``; a scene gives its people to a
:class:`~OpenGLContext.bin.showcase.cast.Cast`, which plays their clips and walks the ones that walk.  Where the roster has not been generated the pedestrian is a
low-poly mannequin with the same pose, built from boxes and spheres, so the library works without the content.

The dog is built here from tubes and lofts, because the roster has no animals; its coat is a seeded pattern of colour and fur, and its legs and tail are parts that turn.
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


#: The turns of the right upper and lower arm that bring the hand to the ear, found once on the first figure; every figure has the one rig.
_PHONE: Optional[tuple[tuple[float, ...], tuple[float, ...]]] = None


def _hold_to_ear(model: Any) -> None:
    """Raise the right hand to the side of the head: a search over turns of the upper and lower arm about each axis for the pair that puts the hand nearest the ear, made on the first figure and reused."""
    global _PHONE
    human = model.humanoid
    upper, lower = human.transform('rightUpperArm'), human.transform('rightLowerArm')
    if upper is None or lower is None:
        return
    base = (tuple(float(v) for v in upper.rotation), tuple(float(v) for v in lower.rotation))
    if _PHONE is None:
        head = np.asarray(human.position('head'))
        axes = [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]
        best = (1e9, ((0.0, 1.0, 0.0, 0.0), (0.0, 1.0, 0.0, 0.0)))
        for axis_u in axes:
            for angle_u in np.linspace(-2.8, 2.8, 17):
                turn_u = (*axis_u, float(angle_u))
                upper.rotation = _compose(base[0], turn_u)
                for axis_l in axes:
                    for angle_l in np.linspace(-2.8, 2.8, 17):
                        turn_l = (*axis_l, float(angle_l))
                        lower.rotation = _compose(base[1], turn_l)
                        hand = np.asarray(human.position('rightHand'))
                        elbow = np.asarray(human.position('rightLowerArm'))
                        # the hand at the ear, the elbow tucked in below it
                        distance = float(np.linalg.norm(hand - (head + (-0.09, 0.0, 0.03))) + 0.6 * np.linalg.norm(elbow - (head + (-0.19, -0.27, 0.0))))
                        if distance < best[0]:
                            best = (distance, (turn_u, turn_l))
        _PHONE = best[1]
    _pose_with(model, {upper: _PHONE[0], lower: _PHONE[1]})


def _quaternion(turn: tuple[float, ...]) -> np.ndarray:
    axis = np.asarray(turn[:3], 'd')
    axis = axis / max(float(np.linalg.norm(axis)), 1e-12)
    half = float(turn[3]) / 2.0
    return np.array([*(axis * math.sin(half)), math.cos(half)])


def _product(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The quaternion product ``a`` then ``b`` as (x, y, z, w) rows."""
    av, aw, bv, bw = a[:3], a[3], b[:3], b[3]
    return np.array([*(aw * bv + bw * av + np.cross(av, bv)), aw * bw - float(np.dot(av, bv))])


def _pose_with(model: Any, turns: dict[Any, tuple[float, ...]]) -> None:
    """Pose the model as its clips say, with each joint node in ``turns`` turned on top, and skin it: the skin reads the mixer's pose arrays, not the nodes."""
    mixer = model.mixer
    pose = mixer.pose()
    weights: dict[int, np.ndarray] = {}
    for layer in mixer.layers:
        if layer.weight and layer.tracks:
            mixer._apply_layer(layer, pose, weights)
    for node, turn in turns.items():
        slot = next(i for i, transform in enumerate(mixer.rig.transforms) if transform is node)
        pose[1][slot] = _product(pose[1][slot], _quaternion(turn))
    mixer._write(pose, weights)
    mixer._reskin(pose)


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


#: The parsed document of each figure, read once and shared by every instance of it: the instances then share their vertex and keyframe data.
_DOCUMENTS: dict[str, Any] = {}


def _load(name: str, path: str) -> Any:
    """A new :class:`~OpenGLContext.character.CharacterModel` of the figure ``name`` read from ``path``, over a document that every instance of the figure shares."""
    from OpenGLContext.character import CharacterModel  # noqa: PLC0415 the character package pulls in the loaders
    from OpenGLContext.loaders.gltf import load_gltf, parse_gltf  # noqa: PLC0415 only a figure load needs them
    if name not in _DOCUMENTS:
        _DOCUMENTS[name] = parse_gltf(path)
    return CharacterModel(load_gltf(document=_DOCUMENTS[name]))


def _character(name: str, pose: str, seed: int) -> Optional[kit.Asset]:
    """The figure ``name`` in ``pose`` as an asset, or None where its file is not in the content directory."""
    import os  # noqa: PLC0415 only a figure load looks at the disk
    path = figures.figure_path(name)
    if not os.path.exists(path):
        return None
    model = _load(name, path)
    clip, fraction = CLIPS[pose]
    model.play(clip)
    phase = (fraction + (0.23 * seed if pose == 'walk' else 0.11 * seed)) % 1.0
    model.update(phase * float(model.clips[clip].duration))
    if pose == 'phone':
        _hold_to_ear(model)
    elif pose in ('stand', 'wait', 'walk'):
        # no two figures hold the same stance: the trunk and head are turned by a different amount each
        rng = np.random.default_rng(seed + 31)
        yaw = float(rng.uniform(-0.35, 0.35))
        turns: dict[Any, tuple[float, ...]] = {}
        assert model.humanoid is not None
        for bone, share in (('spine', 0.5), ('chest', 0.5), ('head', 0.9)):
            node = model.humanoid.transform(bone)
            if node is not None:
                turns[node] = (0.0, 1.0, 0.0, yaw * share)
        if pose != 'walk':
            hips = model.humanoid.transform('hips')
            if hips is not None:
                turns[hips] = (0.0, 0.0, 1.0, float(rng.uniform(-0.06, 0.06)))
        _pose_with(model, turns)
    asset = kit.Asset()
    holder = basenodes.Transform(rotation=(0.0, 1.0, 0.0, math.pi), children=[model.group])
    asset.children.append(holder)
    asset.model = model
    asset.activity, asset.figure = pose, name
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

#: The three breeds' coats: (back colour, belly colour, fur length 0 to 1, ear droop, tail curl).
DOG_BREEDS = (
    ((0.30, 0.17, 0.07), (0.55, 0.38, 0.2), 0.0, 1.0, 0.2),      # a short-haired tan dog
    ((0.07, 0.065, 0.06), (0.2, 0.17, 0.14), 0.15, 0.9, 0.45),    # a black one with a tan belly
    ((0.42, 0.33, 0.2), (0.7, 0.62, 0.46), 1.0, 0.7, 0.9),        # a shaggy one
)


def _fur_material(back: tuple[float, float, float], length: float, seed: int, belly: bool) -> Any:
    from OpenGLContext.scenegraph import surfaces  # noqa: PLC0415 only the fur maps need it
    fibre = textures.fbm2(256, int(120 - 60 * length), 8, seed, 3)
    patch = textures.fbm2(256, 4, 4, seed + 1, 3)
    shade = (0.65 + 0.55 * fibre) * (0.9 + 0.2 * patch)
    base = np.asarray(back)[None, None, :] * shade[..., None]
    height = fibre * (1.0 + 2.0 * length)
    material = materials._textured(surfaces.Maps(np.clip(base, 0, 1), np.full((256, 256), 0.78 - 0.1 * length), np.zeros((256, 256)), height), relief=2.5 + 2.0 * length)
    material.sheenColor = tuple(min(1.0, 0.6 * c + 0.3) for c in back)
    material.sheenRoughness = 0.5
    return material


def _dog_body(spec: tuple[Any, ...], rng: np.random.Generator, builder: kit.Builder, names: tuple[str, str]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The dog's torso, neck and head as one lofted tube along a spine curve: elliptical sections, deep at the chest, tucked at the waist, round at the haunch, narrowing through the neck, skull and muzzle."""
    back_name, belly_name = names
    length = spec[2]
    spine = kit.bezier([(0, 0.42, 0.5), (0, 0.45, 0.15), (0, 0.45, -0.2), (0, 0.56, -0.38), (0, 0.56, -0.52), (0, 0.44, -0.66), (0, 0.4, -0.74)], 48)
    count = len(spine)
    t = np.linspace(0.0, 1.0, count)
    # half width and half height at each station: haunch, waist, chest, neck, skull, muzzle
    keys_t = [0.0, 0.05, 0.16, 0.34, 0.5, 0.62, 0.7, 0.82, 0.9, 0.97, 1.0]
    rx = np.interp(t, keys_t, [0.01, 0.1, 0.115, 0.09, 0.105, 0.085, 0.065, 0.07, 0.04, 0.034, 0.01])
    ry = np.interp(t, keys_t, [0.01, 0.12, 0.13, 0.105, 0.15, 0.1, 0.075, 0.075, 0.045, 0.035, 0.01])
    rings = []
    angles = np.linspace(0, 2 * math.pi, 16, endpoint=False)
    for i in range(count):
        tangent = spine[min(i + 1, count - 1)] - spine[max(i - 1, 0)]
        tangent /= np.linalg.norm(tangent)
        side = np.cross(tangent, (0.0, 1.0, 0.0))
        side /= np.linalg.norm(side)
        up = np.cross(side, tangent)
        # fur length roughens the outline
        ring = [spine[i] + side * rx[i] * math.cos(a) + up * (ry[i] * math.sin(a) - 0.015 * max(0.0, -math.sin(a))) for a in angles]
        rings.append(ring)
    grid = kit.Grid(np.asarray(rings), closed=True, repeat=0.4)
    belly = np.zeros((count - 1, 16), bool)
    belly[:, 9:15] = True
    builder.add(back_name, grid.select(~belly))
    builder.add(belly_name, grid.select(belly))
    builder.add(back_name, kit.fan(np.asarray(rings[0]), (0, 0.0, 1.0)), kit.fan(np.asarray(rings[-1]), (0, 0, -1.0)))
    del length, rng
    return spine, rx, ry


def _dog_template(seed: int) -> kit.Builder:
    rng = np.random.default_rng(seed + 77)
    spec = DOG_BREEDS[seed % len(DOG_BREEDS)]
    back, belly, length_fur, droop, curl = spec
    back_name = 'fur:back:%d' % (seed % 3)
    belly_name = 'fur:belly:%d' % (seed % 3)
    materials.register(back_name, lambda: _fur_material(back, length_fur, seed, False))
    materials.register(belly_name, lambda: _fur_material(belly, length_fur, seed + 5, True))
    builder = kit.Builder('dog')
    spine, rx, ry = _dog_body((0, 0, 0.9), rng, builder, (back_name, belly_name))
    eye_at = int(0.74 * (len(spine) - 1))
    ear_at = int(0.62 * (len(spine) - 1))
    # nose, eyes and ears
    builder.add('plastic:#09090a', kit.sphere((0.024, 0.02, 0.026), 8), matrix=kit.trs((0.0, 0.405, -0.745)))
    for side in (-1, 1):
        eye = spine[eye_at] + (side * rx[eye_at] * 0.82, ry[eye_at] * 0.35, -0.01)
        builder.add('plastic:#050505', kit.sphere(0.011, 6), matrix=kit.trs(eye))
        ear = spine[ear_at] + (side * rx[ear_at] * 0.9, ry[ear_at] * 0.55 - 0.03 * droop, 0.03)
        flap = kit.sphere((0.012, 0.045, 0.08 + 0.03 * length_fur), 8)
        builder.add(back_name, flap, matrix=kit.trs(ear + (side * 0.02, -0.035, 0.0), (0, 0, 1, side * (0.25 + 0.5 * droop))) @ kit.trs(rotation=(1, 0, 0, 0.2)))
    # tail, set high at the haunch and carried in a curve; a part of its own that turns about its root
    tail = kit.bezier([(0, 0.42, 0.48), (0, 0.5 + 0.1 * curl, 0.62), (0, 0.52 + 0.28 * curl, 0.7 + 0.1 * curl), (0, 0.45 + 0.35 * curl, 0.78)], 10)
    root = np.asarray(tail[0])
    builder.child('tail', tuple(root)).add(back_name, kit.tube(tail - root, np.linspace(0.045 + 0.02 * length_fur, 0.014, len(tail)), 7, 0.3))
    # legs: shoulder and thigh masses, then tapered tubes to the paws with the weight straight down them; each leg is a part that swings about its top
    for index, (z, hind) in enumerate(((-0.2, False), (-0.2, False), (0.33, True), (0.33, True))):
        sx = -1 if index % 2 == 0 else 1
        top = np.array([sx * 0.085, 0.4, z])
        joints: list[Any]
        if hind:
            joints = [top + (0, 0.0, 0.03), top + (0.0, -0.14, 0.07), top + (0.0, -0.26, 0.1), (top[0], 0.04, top[2] + 0.1)]
            radii = [0.075, 0.05, 0.03, 0.024]
        else:
            joints = [top, top + (0.0, -0.16, 0.0), top + (0.0, -0.3, 0.0), (top[0], 0.04, z)]
            radii = [0.06, 0.04, 0.03, 0.025]
        leg = builder.child('leg.%d' % index, tuple(top))
        leg.add(back_name, kit.tube(np.array(joints) - top, radii, 8, 0.3))
        builder.add(back_name, kit.sphere((0.07, 0.11, 0.1) if hind else (0.06, 0.1, 0.09), 10), matrix=kit.trs(top + (sx * 0.0, -0.02, 0.0)))
        leg.add(belly_name, kit.sphere((0.035, 0.02, 0.05), 8), matrix=kit.trs(np.array((joints[-1][0], 0.02, joints[-1][2] - 0.02)) - top))
        leg.add('rubber', kit.sphere((0.012, 0.008, 0.012), 4), matrix=kit.trs(np.array((joints[-1][0], 0.012, joints[-1][2] - 0.07)) - top))
    builder.add('plastic:#8a1c1c', kit.tube(kit.bezier([(-0.075, 0.5, -0.38), (0.0, 0.47, -0.4), (0.075, 0.5, -0.38)], 6), 0.012, 5, 0.2))
    return builder


def dog(seed: int = 0) -> kit.Asset:
    """A dog standing, nose toward -Z, about 1.4 m from nose to tail and 0.5 m at the shoulder.

    ``seed`` chooses one of three: a short-haired tan dog, a black one with a tan belly and a shaggy one.  The body, neck and head are
    one lofted tube along the spine with a chest, a waist and a haunch; ears hang, the tail is carried in a curve, the legs take the weight
    straight down, and the coat is a fur material with a darker back and lighter belly, a fine strand normal map and a soft sheen.
    The four legs (``named['leg.0']`` to ``'leg.3'``, the front pair then the hind pair, left then right) and the tail (``named['tail']``)
    are parts that turn about x and about their roots.
    """
    asset = kit.cached(('dog', seed % 3, seed), lambda: _dog_template(seed)).instance()
    asset.activity = 'dog'
    return asset


# --- a person on a vehicle -------------------------------------------------------------------------------------

def _mounted(name: str, vehicle: kit.Asset, pose_clip: str, seat: tuple[float, float, float], activity: str, turn: float = 0.0) -> kit.Asset:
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
        group.activity, group.figure = activity, name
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
    return _mounted(names[seed % len(names)], props.bicycle(), 'Sitting_Idle_Loop', (0.0, 0.52, 0.2), 'cycle')


def rider(seed: int = 9) -> kit.Asset:
    """A person on a small motorbike, riding toward -Z; the bike is :func:`~OpenGLContext.bin.showcase.assets.props.motorbike`."""
    from OpenGLContext.bin.showcase.assets import props  # noqa: PLC0415 props imports this module's siblings
    names = [f.name for f in figures.FIGURES]
    return _mounted(names[seed % len(names)], props.motorbike(), 'Driving_Loop', (0.0, 0.42, 0.18), 'ride')
