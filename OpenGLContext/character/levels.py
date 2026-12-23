"""Giving a figure a coarser mesh to be drawn as when it is far away.

A character usually ships twice: the mesh it is seen with and a lighter one for
when it is a few dozen metres off, exported from the same armature. Both are
the same body, so what differs is only the geometry -- the skeleton, the clips
and the pose are one thing, computed once, whichever mesh is on screen.

:func:`add_level` is what says so. It reads the coarser document, checks that
its skeleton really is the same one joint for joint, hands its meshes to the
skins that are already being posed, and puts both under an
:class:`~OpenGLContext.scenegraph.lod.LOD` so the renderer draws whichever the
distance calls for::

    model = CharacterModel.load('marine.glb')
    model.add_level('marine_lod1.glb', 25.0)

Nothing else changes: the model plays and poses exactly as before, and a crowd
of figures batches by whichever level each of them is showing -- the near ones
in one instanced draw and the far ones in another.

**A level that does not match is refused**, not adapted. A coarse mesh skinned
to a different joint order would be posed by the wrong bones, and a figure
whose elbow is driven by its hip is worse than a figure drawn at full detail.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import Any, Optional

# The engine's own Group, which is what offers ``renderedChildren``: the
# renderer walks a scenegraph by asking each node for that and nothing else, so
# a level wrapped in the plain VRML97 node is a level it never descends into.
from OpenGLContext.scenegraph.group import Group
from OpenGLContext.scenegraph.lod import LOD

log = logging.getLogger(__name__)

#: What an export adds to a part's name to say which level it is.
_LEVEL_SUFFIX = re.compile(r'[._ -]?lod\d+$', re.IGNORECASE)

__all__ = ['add_level', 'levels_match']


def levels_match(fine: Any, coarse: Any) -> bool:
    """Whether ``coarse`` is the same skeleton as ``fine``, joint for joint.

    Names rather than indices: two exports of one armature agree on what a
    joint is called, and an index means nothing without the document it came
    from. The coarse level's skins are paired with the fine one's by
    :func:`pair_skins`; a part the coarse level leaves out does not mismatch
    it, and a part the fine level has no place for does.
    """
    paired = pair_skins(fine, coarse)
    if paired is None:
        return False
    return all(other is None or _joint_names(fine, one) == _joint_names(coarse, other) for one, other in paired)


def pair_skins(fine: Any, coarse: Any) -> Optional[list[tuple[Any, Any]]]:
    """Each skin of ``fine`` with the skin of ``coarse`` that is the same part of the body, None where it has none.

    A part is a skinned mesh node and its name is the node's: an export that drops or merges parts (hair painted into the scalp at
    a distance) pairs the parts it keeps by name, a level number at the end of a name (``_lod1``) set aside. Where the names do not say, the skins pair in order if the two levels have as
    many. The answer is None where the fine level has no skins, or the coarse one has a part with no counterpart.
    """
    fine_skins, coarse_skins = list(fine.skins or ()), list(coarse.skins or ())
    if not fine_skins or not coarse_skins:
        return None
    fine_names = [_part_name(fine, skin) for skin in fine_skins]
    coarse_names = [_part_name(coarse, skin) for skin in coarse_skins]
    named = all(None not in names and len(set(names)) == len(names) for names in (fine_names, coarse_names))
    if named:
        if not all(name in fine_names for name in coarse_names):
            return None
        by_name = dict(zip(coarse_names, coarse_skins, strict=True))
        return [(skin, by_name.get(name)) for skin, name in zip(fine_skins, fine_names, strict=True)]
    if len(fine_skins) == len(coarse_skins):
        return list(zip(fine_skins, coarse_skins, strict=True))
    return None


def _part_name(scene: Any, skin: Any) -> Optional[str]:
    """The name of the node a skin's meshes hang from, without a level number such as ``_lod1``."""
    name = (getattr(scene, 'node_names', None) or {}).get(int(skin.mesh_node))
    return None if name is None else _LEVEL_SUFFIX.sub('', name)


def _joint_names(scene: Any, skin: Any) -> list[Optional[str]]:
    names = getattr(scene, 'node_names', None) or {}
    return [names.get(int(joint)) for joint in skin.joints]


def add_level(model: Any, source: Any, distance: float,
              document: Any = None, **named: Any) -> bool:
    """Draw ``source``'s meshes instead of the model's own beyond ``distance``.

    ``source`` is anything :func:`~OpenGLContext.loaders.gltf.load_gltf` takes,
    or an already-loaded scene; ``document`` passes a shared parse, as
    everywhere else. Returns whether the level was taken -- False, with a
    warning, where its skeleton is not the model's.
    """
    scene = source if hasattr(source, 'skins') else _load(source, document, named)
    if not levels_match(model.scene, scene):
        log.warning(
            'level of detail refused: %s is not skinned to the same skeleton',
            getattr(scene, 'name', source))
        return False
    ranges = _ranges(model, distance)
    parts = _parts(model, pair_skins(model.scene, scene) or (), scene)
    if parts is None:
        return False
    for group in _by_place(parts):
        _adopt(group, ranges)
    return True


def _load(source: Any, document: Any, named: dict) -> Any:
    from OpenGLContext.loaders.gltf import load_gltf
    if document is not None:
        return load_gltf(document=document, **named)
    return load_gltf(source, **named)


def _ranges(model: Any, distance: float) -> Sequence[float]:
    """The distance list an LOD of this model's levels wants."""
    return [float(distance)]


class _Part:
    """One skinned part of the figure: its node, the node its coarse level hangs from, and the two skins."""

    def __init__(self, node: Any, other: Any, fine: Any, coarse: Any) -> None:
        self.node, self.other, self.fine, self.coarse = node, other, fine, coarse


def _parts(model: Any, paired: Sequence[tuple[Any, Any]], scene: Any) -> Optional[list[_Part]]:
    """The parts of the figure with a level to take, or None where one cannot be (the level is refused whole)."""
    parts = []
    for fine, coarse in paired:
        node = model.scene.node_transforms.get(int(fine.mesh_node))
        other = None if coarse is None else scene.node_transforms.get(int(coarse.mesh_node))
        if node is None or (coarse is not None and other is None):
            log.warning('level of detail refused: a skinned mesh has no node')
            return None
        # The joint matrices cancel the mesh node's own transform, so a coarse
        # mesh drawn under the fine node has to have been modelled about the
        # same origin. Two exports of one rig are; anything else would be drawn
        # displaced.
        if other is not None and not _placed_alike(node, other):
            log.warning('level of detail refused: the meshes are placed differently')
            return None
        if not node.children or (other is not None and not other.children):
            return None
        parts.append(_Part(node, other, fine, coarse))
    return parts


def _by_place(parts: Sequence[_Part]) -> list[list[_Part]]:
    """The parts that stand where the first one stands, then each of the rest on its own.

    Parts placed alike are one body at one distance, so one LOD node chooses
    for all of them; the renderer asks each LOD node of a frame which level it
    shows, and a figure of five parts would otherwise be asked five times.
    """
    first = parts[0]
    together = [part for part in parts if _placed_alike(first.node, part.node)]
    rest = [[part] for part in parts if part not in together]
    return [together, *rest]


def _adopt(parts: Sequence[_Part], ranges: Sequence[float]) -> None:
    """Put the parts' meshes behind one LOD under the first part's node.

    The far level holds the coarse meshes of the parts that have one; a part
    the coarse level leaves out draws nothing there.
    """
    host = parts[0].node
    near = [child for part in parts for child in part.node.children]
    far = [child for part in parts if part.other is not None for child in part.other.children]
    for part in parts[1:]:
        part.node.children = []
    host.children = [LOD(level=[Group(children=near), Group(children=far)], range=list(ranges))]
    # Both levels are posed by the skin that was already being posed, so the
    # pose is computed once however many levels a figure carries -- and they
    # read one joint palette between them, since what they are handed is the
    # same matrices.
    for part in parts:
        if part.coarse is None:
            continue
        peer = part.fine.meshes[0] if part.fine.meshes else None
        for mesh in part.coarse.meshes:
            mesh._palette_peer = peer
        part.fine.meshes = list(part.fine.meshes) + list(part.coarse.meshes)


def _placed_alike(one: Any, other: Any, tolerance: float = 1e-5) -> bool:
    for field in ('translation', 'scale'):
        first = [float(v) for v in getattr(one, field, (0.0, 0.0, 0.0))]
        second = [float(v) for v in getattr(other, field, (0.0, 0.0, 0.0))]
        if any(abs(a - b) > tolerance for a, b in zip(first, second, strict=True)):
            return False
    return _same_rotation(getattr(one, 'rotation', None),
                          getattr(other, 'rotation', None), tolerance)


def _same_rotation(one: Any, other: Any, tolerance: float) -> bool:
    if one is None or other is None:
        return one is other
    from OpenGLContext.loaders.gltf.animation import vrml_to_quat_xyzw
    first, second = vrml_to_quat_xyzw(one), vrml_to_quat_xyzw(other)
    # A quaternion and its negation are one rotation.
    same = max(abs(a - b) for a, b in zip(first, second, strict=True))
    opposite = max(abs(a + b) for a, b in zip(first, second, strict=True))
    return bool(same <= tolerance or opposite <= tolerance)
