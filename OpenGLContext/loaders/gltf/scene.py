"""Scene assembly: walk a parsed glTF node graph into an OpenGLContext scenegraph.

The high level of the loader. :class:`GLTFScene` is the loader's return value -- a
renderable ``Transform`` subtree plus the framing bounds, cameras, viewpoints,
DEF registry, animations and skins a caller needs. :class:`_SceneBuilder` does the
recursive walk: each glTF node becomes its own ``Transform`` (registered under a
DEF name so it is addressable), its mesh primitives are decoded through
:mod:`meshes`, its KHR_lights_punctual light and camera are placed in world space,
world-space bounds accumulate for framing, and an EXT_mesh_gpu_instancing node
becomes one :class:`~OpenGLContext.scenegraph.instancedshape.InstancedShape`
holding every placement. Cycles in the node graph are rejected with a located
error rather than overflowing the stack.

A node carrying an ``OGLC_hook`` tag passes through the hook that tag names
before it is placed, so an application can put a node of its own where the
loader's ``Transform`` would have stood; what the hooks record arrives on the
scene as ``hook_data``, and ``GLTFScene.advance`` is what moves it. See
:mod:`OpenGLContext.loaders.gltf.hooks`.

The builder leans on the lower layers -- :mod:`meshes`, :mod:`transforms`,
:mod:`animation`, :mod:`accessors` -- and hands the assembled ``GLTFScene`` back to
the public entry points in :mod:`loader`.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Collection, Sequence
from typing import TYPE_CHECKING, Any, Optional

import numpy as np
from omi_audio import model as audiomodel
from omi_audio.library import AudioLibrary

from OpenGLContext.scenegraph.basenodes import NavigationInfo
from OpenGLContext.scenegraph.scenegraph import SceneGraph
from OpenGLContext.scenegraph import audio as audionodes
from OpenGLContext.scenegraph.instancedshape import (
    InstancedLOD, InstancedShape, placement_matrices,
)
from OpenGLContext.loaders.documentvalues import DocumentValues
from OpenGLContext.loaders.resolver import Resolver

if TYPE_CHECKING:
    import pygltflib
    from OpenGLContext.loaders.gltf.animation import Player
    # These node classes are registered into basenodes dynamically (plugin entry
    # points), so mypy cannot see them there; take the types from their defining
    # modules.
    from OpenGLContext.scenegraph.transform import Transform
    from OpenGLContext.scenegraph.viewpoint import OrthoViewpoint, Viewpoint
    from OpenGLContext.scenegraph.light import DirectionalLight, PointLight, SpotLight
else:
    from OpenGLContext.scenegraph.basenodes import (
        Transform, Viewpoint, OrthoViewpoint, DirectionalLight, PointLight, SpotLight,
    )
from OpenGLContext.scenegraph.lod import ScreenCoverageLOD
from OpenGLContext.scenegraph.transform import MatrixTransform
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.loaders.gltf import lod as lodext
from OpenGLContext.loaders.gltf.accessors import (
    decode_data_uri, _read_normalized, resolver_max, view_bytes,
)
from OpenGLContext.loaders.gltf import environment_sky
from OpenGLContext.loaders.gltf import hooks as hookreg
from OpenGLContext.loaders.gltf import imagebased, zoning
from OpenGLContext.loaders.gltf.materials import _build_appearance, _double_sided
from OpenGLContext.loaders.gltf.meshes import _primitive_shape
from OpenGLContext.loaders.gltf import variants as variantsext
from OpenGLContext.loaders.gltf.notices import document_notices
from OpenGLContext.loaders.gltf.pool import TextureCache
from OpenGLContext.loaders.gltf.textures import basisu_notice
from OpenGLContext.loaders.gltf.transforms import (
    _transform_for, _local_matrix_rv, _world_box, framing_bounds,
    look_orientation,
)
from OpenGLContext.loaders.gltf.animation import (
    Player, compute_world_matrices,
    _trs_animated_nodes, _build_animations, _register_morph, _register_skin,
    PointerTargets,
)

log = logging.getLogger(__name__)

#: The ``extras`` key a node says with that its geometry is not to be drawn
#: into the shadow maps. See :func:`_casts_shadow`.
CASTS_SHADOW = 'OGLC_castsShadow'
#: The ``extras`` key that makes a node's geometry shadow-only: in the shadow maps, out of the frame. See :func:`_shadow_only`.
SHADOW_ONLY = 'OGLC_shadowOnly'
#: The ``extras`` key that lets the player and physics bodies pass through a node's geometry. See :func:`_collides`.
COLLIDES = 'OGLC_collides'
#: The ``extras`` key of a glTF scene that gives the camera exposure its baked light is shown at
#: (``lightmapcapture.metered_exposure``). See :func:`_baked_exposure`.
BAKED_EXPOSURE = 'OGLC_exposure'
#: The ``extras`` key of a glTF scene that says whether the viewer adds a headlight to it: ``false`` for a scene
#: that carries its own light (a baked one). See :func:`_headlight`.
HEADLIGHT = 'OGLC_headlight'


class GLTFScene(object):
    """Result of loading a glTF: a scenegraph subtree plus framing bounds.

    ``group`` is a ``Transform`` holding the glTF's root nodes (each glTF node is
    its own child ``Transform``); it is the renderable root a caller mounts in a
    scene. ``sceneGraph`` is its parent ``SceneGraph`` carrying the DEF registry,
    so ``getDEF(name)`` returns an individual imported node for manipulation.
    """

    def __init__(self, group: "Transform", center: Sequence[float], radius: float,
                 camera: Optional[dict] = None, cameras: Optional[list] = None,
                 viewpoints: Optional[list] = None, sceneGraph: Optional[SceneGraph] = None,
                 animations: Optional[list] = None,
                 node_transforms: Optional[dict] = None,
                 minimum: Optional[Sequence[float]] = None,
                 maximum: Optional[Sequence[float]] = None) -> None:
        self.group = group
        self.center = center      # (x, y, z) of the framing box's centre
        self.radius = radius      # bounding-sphere radius (for camera framing)
        # The framing box's corners. Without them, the cube about the centre
        # whose half-diagonal is the radius.
        half = float(radius) / np.sqrt(3.0)
        self.minimum = tuple(float(v) for v in (
            minimum if minimum is not None else np.asarray(center, 'd') - half))
        self.maximum = tuple(float(v) for v in (
            maximum if maximum is not None else np.asarray(center, 'd') + half))
        # Parts the file stranded far outside the model, which the framing box
        # above therefore leaves out, and how far the farthest of them reaches
        # in radii of that box. Both are 0 for a model that is all in one place;
        # they are what lets a viewer say why part of a file starts out of view.
        self.strays = 0
        self.stray_reach = 0.0
        # animations: list of Animation objects parsed from the file, in
        # order. node_transforms: glTF node index -> the Transform built for it, so
        # a Player can write interpolated TRS straight into the scenegraph.
        self.animations = animations if animations is not None else []
        self.node_transforms = node_transforms if node_transforms is not None else {}
        # node_morph: node index -> [weight-setter callables], one per primitive of
        # the node's morphable mesh (populated by the loader when targets exist).
        self.node_morph: dict = {}
        # sky: the OMI_environment_sky record the active scene selected, or None.
        # The Background it describes is already in `group`; this is the record
        # itself, so a caller can report a sky the engine does not draw.
        self.sky: Any = None
        # skins: Skin objects, one per skinned mesh node.
        self.skins: list = []
        # The document's node hierarchy, by node index: the scene's root nodes
        # and every node's child list. Per-frame joint assembly walks it, and so
        # does anything that needs a subtree -- the bone mask of an animation
        # layer, the descendants of an attachment point.
        self.node_roots: list = []
        self.node_children: dict = {}
        # node index -> the ``name`` the document gave it, for the nodes that
        # carry one. Joint and attachment-point lookup is by name, and a DEF is
        # not the same string: it is sanitised for VRML and made unique.
        self.node_names: dict = {}
        # The document-level ``extensions`` object, as parsed JSON. What the
        # loader itself consumes is already applied; this is what lets a
        # consumer read an extension the loader does not -- an avatar's
        # humanoid bone map, say.
        self.extensions: dict = {}
        # The copyright and licence notices the document carries, as
        # loaders.notices.Notice records: the whole file's first, then one per
        # set of parts with terms of their own (loaders/gltf/notices.py).
        self.notices: list = []
        # camera: None, or a dict with position/forward/up/fov/near/far taken from
        # the first camera the glTF defines (so a viewer can adopt its viewpoint).
        self.camera = camera
        # cameras: list of such dicts, one per camera the glTF defines, in order
        # (each also carries a 'name'). A viewer can offer next/previous cycling.
        self.cameras = cameras if cameras is not None else ([camera] if camera else [])
        # viewpoints: one root-space Viewpoint node per glTF camera (same order),
        # DEF-registered by camera name. Mount these in the rendered scenegraph to
        # switch cameras through OpenGLContext's standard bindable mechanism.
        self.viewpoints = viewpoints if viewpoints is not None else []
        # materials: the document's name -> the PhysicalMaterial built for it, for the
        # materials the scene's geometry actually uses. Repainting one of these
        # repaints the model, since the Shape, its mesh and this index all hold
        # the one material object.
        self.materials: dict = {}
        # sounds: each KHR_audio_emitter emitter's name -> the AudioEmitter node
        # built for it, so an application can play an authored sound when
        # something happens: ``scene.sounds['door'].play()``.
        self.sounds: dict = {}
        # sceneGraph: a vrml SceneGraph whose defNames registry maps each glTF
        # node's DEF (its name, or ``node<index>`` when unnamed) to the Transform
        # created for it, so a caller can grab and manipulate one node by name.
        self.sceneGraph = sceneGraph
        # Camera exposure (1.0 = neutral). Set by the loader's light meter when the
        # scene carries absolute-unit KHR_lights_punctual lights; a viewer forwards
        # it to the PBR pass so the frame doesn't clip to white.
        self.exposure = 1.0
        # The exposure the scene's own document asks for, which a baked scene's lightmaps are
        # measured to (extras ``OGLC_exposure`` of the glTF scene); None where it asks for none.
        self.baked_exposure: Optional[float] = None
        # What the OGLC_hook hooks recorded while the scene was built, keyed by
        # the kind that recorded it: the bodies of water in the file, the
        # trigger volumes, whatever a game's own kind put there. Empty for a
        # document that carries no tag, or one loaded with the mechanism off.
        self.hook_data: dict = {}
        # hook_registrations: what each kind in hook_data was bound to when the
        # document loaded, which is what advances it.
        self.hook_registrations: dict = {}
        # zones: the Zone node built for each glTF node carrying OGLC_zone, in
        # document order. They are in the scenegraph under their node's
        # transform already; this is for an application that wants to find
        # one. See OpenGLContext.scenegraph.zone.
        self.zones: list = []
        # environment: the scene's EXT_lights_image_based light, or None.
        self.environment: Any = None
        # physics: the document's OMI physics blocks (an
        # OpenGLContext.physics.omigltf.PhysicsDocument), or None. Each node carrying a
        # body is tagged with it, and a context's physics makes the body when
        # the node is in the scene; see OpenGLContext.physics.colliders.
        self.physics: Any = None
        # material_variants: the document's KHR_materials_variants and the
        # shapes a selection re-dresses; see select_variant.
        self.material_variants = variantsext.MaterialVariants()

    #: The longest side, in metres, from which a glTF asset is a place or a large object rather than a small one.
    METRIC_MINIMUM = 5.0

    @property
    def metric(self) -> bool:
        """Whether a viewer takes this asset's units as the metres glTF specifies, sizing a person against them.

        glTF's linear unit is the metre, so a town, a building or a vehicle is as big as it says. An asset whose longest side is
        under :attr:`METRIC_MINIMUM` is a small object, whose units a viewer cannot take at their word (a model of a bolt
        exported at the scale of a room); it is sized against its own extent instead.
        """
        return max(b - a for a, b in zip(self.minimum, self.maximum)) >= self.METRIC_MINIMUM

    @property
    def variants(self) -> tuple[str, ...]:
        """The names of the document's material variants, in document order."""
        return self.material_variants.names

    @property
    def variant(self) -> Optional[str]:
        """The active material variant's name, or None for none."""
        return self.material_variants.active

    def select_variant(self, variant: "str | int | None") -> None:
        """Draw the model in material variant ``variant``: a name from
        :attr:`variants`, an index into it, or None for each primitive's own
        material. A primitive the variant does not map keeps its own material.
        """
        self.material_variants.select(variant)

    def advance(self, when: float) -> bool:
        """Move whatever a hook asked to be moved to ``when``, in seconds.

        Returns whether anything changed, which is what a viewer redraws on.
        A hook says what it wants advanced by recording it -- the water hook
        records its meshes -- and a kind that registered no ``advance`` is
        walked past, so a scene with no timed hook is a return.

        Each kind is advanced by what it was bound to when the document
        loaded, which wrote its records, whatever the kind is bound to now.

        A game driving its own loop calls this itself;
        :meth:`~OpenGLContext.viewer.sceneviewer.SceneViewerMixin.advanceHooks`
        is what calls it in the viewer.
        """
        moved = False
        for kind, data in self.hook_data.items():
            entry = self.hook_registrations.get(kind)
            if entry is None or entry.advance is None:
                continue
            moved = bool(entry.advance(data, float(when))) or moved
        return moved

    def player_named(self, name: str, loop: bool = True) -> "Optional[Player]":
        """A :class:`~OpenGLContext.loaders.gltf.animation.Player` bound to the
        animation the document names ``name``, or None where no clip carries it.

        The clip an asset means is named rather than numbered: a car's rim turns
        on ``steer`` wherever that clip sits in the file. A document naming two
        clips alike binds the first. ``loop=False`` clamps at the ends, which is
        what posing a clip at a fraction of its length wants.
        """
        for index, animation in enumerate(self.animations):
            if animation.name == name:
                return self.player(index, loop=loop)
        return None

    def getDEF(self, name: str) -> Any:
        """Return the Transform node imported from the glTF node with this DEF
        name (its glTF ``name``, or ``node<index>`` if the glTF node was
        unnamed), or None. The name is looked up in the SceneGraph registry."""
        if self.sceneGraph is None:
            return None
        return self.sceneGraph.getDEF(name)

    def mark_static(self) -> int:
        """Say that each mesh of the model keeps its vertex arrays, and return how many meshes it marked.

        A static mesh is drawn from the shared mesh pool and held by the Vulkan renderer's static store, so
        the model's parts cost nothing per frame while they stand still or move as rigid bodies (a wheel
        turning, a door swinging). Call it for a model whose meshes the application does not edit.
        A mesh with skin joints or morph targets is left as it is.
        """
        from OpenGLContext.scenegraph.walk import reachable
        marked = 0
        for node in reachable(self.group):
            geometry = getattr(node, 'geometry', None)
            if (isinstance(geometry, PBRMesh) and not geometry.static
                    and geometry.skin_joints is None and not geometry.is_deformable):
                geometry.static = True
                marked += 1
        return marked

    def player(self, index: int = 0, loop: bool = True) -> "Optional[Player]":
        """A :class:`~OpenGLContext.loaders.gltf.animation.Player` bound to animation ``index``.

        Returns None when the file defines no animations. The player writes
        interpolated TRS into ``node_transforms`` and morph weights into
        ``node_morph``; call ``player.evaluate(t)`` once per frame.
        """
        if not self.animations or not (0 <= index < len(self.animations)):
            return None
        compute_worlds = None
        if self.skins:
            roots, children, nts = (self.node_roots, self.node_children,
                                    self.node_transforms)

            def compute_worlds() -> dict[int, np.ndarray]:
                return compute_world_matrices(roots, children, nts)
        return Player(self.animations[index], self.node_transforms,
                      node_morph=self.node_morph, loop=loop,
                      skins=self.skins, compute_worlds=compute_worlds)


def _active_scene(g: "pygltflib.GLTF2") -> Any:
    """The scene being built, or None where the document declares none."""
    return g.scenes[g.scene or 0] if g.scenes else None


def _baked_exposure(g: "pygltflib.GLTF2") -> Optional[float]:
    """The camera exposure the active glTF scene's ``extras`` give its baked light, or None."""
    extras = getattr(_active_scene(g), 'extras', None)
    value = extras.get(BAKED_EXPOSURE) if isinstance(extras, dict) else None
    try:
        found = float(value) if value is not None else 0.0
    except (TypeError, ValueError):
        return None
    return found if found > 0.0 and np.isfinite(found) else None


def _headlight(g: "pygltflib.GLTF2") -> Optional[bool]:
    """What the active glTF scene's ``extras`` say of a headlight: False for none, True for the default, None where they say nothing."""
    extras = getattr(_active_scene(g), 'extras', None)
    value = extras.get(HEADLIGHT) if isinstance(extras, dict) else None
    return value if isinstance(value, bool) else None


def _extension_holder(holder: Any) -> dict:
    """A glTF node or scene in the plain shape the extension is specified against.

    ``pygltflib`` hands back objects; :mod:`omi_audio.model` reads the JSON, so
    the loader is what converts between the two.
    """
    return {'extensions': getattr(holder, 'extensions', None) or {}}


def _scene_root_indices(g: "pygltflib.GLTF2") -> list:
    """Root node indices to build, tolerant of missing/empty scenes.

    ``scene.nodes`` may be absent or ``None`` (then there are no roots, rather than
    a ``TypeError``). With no scenes declared at all, the roots are the nodes that
    are not a child of any other node -- so a node isn't built once as a root and
    again as someone's child (the old ``range(len(nodes))`` fallback did both).
    """
    nodes = g.nodes or []
    if g.scenes:
        scene = g.scenes[g.scene or 0]
        return list(getattr(scene, 'nodes', None) or [])
    child_ids = set()
    for node in nodes:
        for c in (getattr(node, 'children', None) or []):
            child_ids.add(c)
    return [i for i in range(len(nodes)) if i not in child_ids]


# VRML forbids these in a DEF token (whitespace/controls and the reserved
# delimiters); a glTF name may contain any of them, so they're replaced by '_'.
_DEF_RESERVED = re.compile(r'[\x00-\x20"#\',.\[\]{}\\+-]')


def _def_name(raw: Optional[str], index: int) -> str:
    """DEF token for a glTF node.

    Uses the node's glTF ``name`` (characters VRML forbids in a DEF replaced by
    ``_``, a leading digit prefixed) so a caller can find the node by the name the
    asset author gave it; falls back to a stable ``node<index>`` for the many glTF
    nodes that carry no name.
    """
    raw = (raw or '').strip()
    if not raw:
        return 'node%d' % index
    tok = _DEF_RESERVED.sub('_', raw)
    if tok[0].isdigit():
        tok = '_' + tok
    return tok


def _unique_def(base: str, used: set) -> str:
    """Keep DEF names unique so duplicate glTF names stay individually
    addressable (glTF node names need not be unique); appends ``_001`` ..."""
    name = base
    i = 1
    while name in used:
        name = '%s_%03d' % (base, i)
        i += 1
    used.add(name)
    return name


def gpu_instance_placements(g: "pygltflib.GLTF2", ext_dict: Optional[dict],
                            resolver: Resolver) -> Optional[np.ndarray]:
    """The ``(N,4,4)`` placements an ``EXT_mesh_gpu_instancing`` node names.

    The extension carries optional TRANSLATION (VEC3), ROTATION (VEC4
    quaternion) and SCALE (VEC3) accessors, one entry per instance, all the same
    length. They become one
    :class:`~OpenGLContext.scenegraph.instancedshape.InstancedShape` holding the
    lot, so the whole set is one object to the render pass and one instanced
    draw to the card. Returns ``None`` when the extension names no attributes.

    ``_read_normalized`` honours ``accessor.normalized``, so a quantized
    (normalized byte/short) ROTATION quaternion is dequantized to [-1,1] rather
    than read as raw integers; float accessors pass straight through.
    """
    attrs = (ext_dict or {}).get('attributes') or {}
    read = {name: _read_normalized(g, index, resolver)
            for name, index in (('translations', attrs.get('TRANSLATION')),
                                ('rotations', attrs.get('ROTATION')),
                                ('scales', attrs.get('SCALE')))
            if index is not None}
    if not read:
        return None
    placements = placement_matrices(**read)
    return placements if len(placements) else None


def _one_camera_pose(world: np.ndarray, cam: "pygltflib.Camera") -> dict:
    """World pose and projection of a single (world_matrix, camera_def).

    World matrices are row-vector (p' = p @ M). A glTF camera looks down its
    local -Z with +Y up; we report world-space position/forward/up. An
    orthographic camera adds ``orthographic``, its ``(xmag, ymag)``; a
    perspective one its ``aspectRatio`` (None where it declares none).
    """
    pos = (np.array([0, 0, 0, 1.0]) @ world)[:3]
    forward = (np.array([0, 0, -1.0, 0.0]) @ world)[:3]
    up = (np.array([0, 1.0, 0, 0.0]) @ world)[:3]
    ortho = getattr(cam, 'orthographic', None) if getattr(cam, 'type', None) == 'orthographic' \
        else None
    persp = None if ortho is not None else getattr(cam, 'perspective', None)
    projection = ortho if ortho is not None else persp
    fov = float(persp.yfov) if (persp and persp.yfov) else np.pi / 4.0
    near = float(projection.znear) if (projection and projection.znear) else None
    far = float(projection.zfar) if (projection and getattr(projection, 'zfar', None)) else None
    pose = {
        'name': getattr(cam, 'name', None) or 'camera',
        'position': tuple(float(v) for v in pos),
        'forward': tuple(float(v) for v in (forward / (np.linalg.norm(forward) or 1))),
        'up': tuple(float(v) for v in (up / (np.linalg.norm(up) or 1))),
        'fov': fov, 'near': near, 'far': far,
        'aspectRatio': float(persp.aspectRatio) if (persp and persp.aspectRatio) else None,
    }
    if ortho is not None:
        pose['orthographic'] = (float(ortho.xmag if ortho.xmag is not None else 1.0),
                                float(ortho.ymag if ortho.ymag is not None else 1.0))
    return pose


def _camera_poses(cameras: list) -> list:
    """World poses for every (world_matrix, camera_def), in node order."""
    return [_one_camera_pose(world, cam) for world, cam in cameras]


def _viewpoints_for_poses(poses: list, scene_graph: SceneGraph, used_defs: set) -> list:
    """Build one root-space viewpoint node per camera pose, in order.

    Each is authored in world space (the loader already resolved the camera's
    world pose), so mounted directly under the scene root it reproduces the
    glTF camera exactly. It is DEF-registered under the camera's name (made
    unique) so it is addressable. A perspective camera is a ``Viewpoint``
    carrying ``near``/``far`` beside its fields for :meth:`Viewpoint.moveTo`
    to apply, and ``aspectRatio``, which the projection does not follow: it
    takes the viewport's shape, as X_ITE does. An orthographic camera is an
    ``OrthoViewpoint`` whose window is ``(-xmag, -ymag, xmag, ymag)``.
    """
    viewpoints: list = []
    for i, pose in enumerate(poses):
        position = tuple(pose['position'])
        orientation = look_orientation(pose['forward'], pose['up'])
        description = str(pose.get('name') or 'camera')
        vp: Any
        if 'orthographic' in pose:
            xmag, ymag = pose['orthographic']
            vp = OrthoViewpoint(fieldOfView=[-xmag, -ymag, xmag, ymag],
                                nearDistance=pose.get('near') or -1.0,
                                farDistance=pose.get('far') or -1.0, position=position,
                                orientation=orientation, description=description)
        else:
            vp = Viewpoint(fieldOfView=pose['fov'], position=position,
                           orientation=orientation, description=description)
            _beside_fields(vp, near=pose.get('near'), far=pose.get('far'),
                           aspectRatio=pose.get('aspectRatio'))
        scene_graph.regDefName(
            _unique_def(_def_name(pose.get('name'), i), used_defs), vp)
        viewpoints.append(vp)
    return viewpoints


def _camera_pose(cameras: list) -> Optional[dict]:
    """World pose of the first glTF camera, or None (back-compat helper)."""
    poses = _camera_poses(cameras)
    return poses[0] if poses else None


def _meter_exposure(light_meter: list, center: Sequence[float]) -> float:
    """A camera exposure that stops absolute-unit punctual scenes down, else 1.0.

    glTF KHR_lights_punctual intensities are physical (point/spot candela,
    directional lux); a scene authored with real values (hundreds to thousands)
    clips to white without a camera exposure, exactly the job a light meter does.
    Estimate the illuminance the lights deliver near the scene centre --
    directional is illuminance directly, point/spot is intensity / d^2 -- and expose
    so that it maps to a fixed target. Never brightens (result <= 1.0), so
    normalized test scenes (intensity ~1) and IBL/analytic-lit scenes stay at 1.0.

    The contributions are added, as illuminance adds: a hall with twenty lamps
    down it is brighter than the same hall with one, and the exposure brings
    both to the same target.
    """
    if not light_meter:
        return 1.0
    c = np.asarray(center, dtype='d')
    key = 0.0
    for light, wpos in light_meter:
        intensity = float(light.intensity)
        if wpos is None:                      # directional: illuminance == intensity
            key += intensity
        else:
            d2 = float(np.sum((np.asarray(wpos, dtype='d') - c) ** 2))
            key += intensity / max(d2, 1e-3)
    # Only stop down scenes whose lights genuinely overexpose. Modestly-lit scenes
    # (a few lux -- e.g. the Parthenon rig, IridescenceSuzanne) already read right at
    # neutral exposure and must stay at 1.0 so their baselines don't shift; only the
    # absolute-unit test scenes (hundreds+ of lux/candela) cross this threshold.
    TARGET = 6.0
    return min(1.0, TARGET / max(key, TARGET))


def _casts_shadow(node: Any) -> bool:
    """Whether this node's own geometry goes into the depth pass.

    glTF has no flag for it, so the answer is an ``extras`` key,
    ``OGLC_castsShadow``. An interior is what it is for: a room's shell stands
    between every light and everything in the room, so a hall whose walls cast
    is a hall with the lights switched off. Such a shell is still lit and still
    *receives* shadows -- not casting is not being absent.

    It says what *one* node does and does not reach that node's children, which
    is how the tools that author it treat shadow visibility -- a group is not a
    decision about what stands inside it. It does carry to a node's
    ``MSFT_lod`` alternatives, since those are the same object drawn instead: a
    shadow appearing as a viewer walks closer would be the level switch made
    visible.
    """
    extras = getattr(node, 'extras', None)
    if not isinstance(extras, dict) or CASTS_SHADOW not in extras:
        return True
    return bool(extras[CASTS_SHADOW])


def _collides(node: Any) -> bool:
    """Whether this node's own geometry is solid to physics; true unless ``OGLC_collides`` says false.

    A card of grass or a weed is drawn and walked through. Like ``OGLC_castsShadow`` it says what one node does and does not reach
    its children.
    """
    extras = getattr(node, 'extras', None)
    if not isinstance(extras, dict) or COLLIDES not in extras:
        return True
    return bool(extras[COLLIDES])


def _shadow_only(node: Any) -> bool:
    """Whether this node's own geometry is drawn into the shadow maps and not into the frame.

    The key is ``OGLC_shadowOnly``. A node of one merged mesh of a whole tile's triangles, with every node of the same tile marked
    ``OGLC_castsShadow: false``, is a shadow drawn in one call instead of one for each material. Like ``OGLC_castsShadow`` it says
    what one node does and does not reach its children.
    """
    extras = getattr(node, 'extras', None)
    return isinstance(extras, dict) and bool(extras.get(SHADOW_ONLY, False))


def _beside_fields(node: Any, **values: Any) -> None:
    """Attach glTF-only values to *node* as plain attributes.

    A camera's ``near``/``far`` and a punctual light's ``range`` have no VRML97
    field to land in, and what reads them -- the render pass, and
    :meth:`~OpenGLContext.scenegraph.viewpoint.Viewpoint.moveTo` -- reaches for
    them with ``getattr`` and a default. Writing them through here says in one
    place that they travel beside a node's fields rather than in them.
    """
    for name, value in values.items():
        setattr(node, name, value)


def _light_node(light_def: Any, world: np.ndarray, casts: bool = True
                ) -> "Optional[DirectionalLight | PointLight | SpotLight]":
    """Build a scenegraph light from a KHR_lights_punctual light + world matrix.

    Intensities/colours are passed through as authored. Directional lights cast
    shadows by default (the usual key light); point/spot lights do not, so a
    scene can add fill lights without multiplying the shadow cost. ``casts`` is
    the node's own ``OGLC_castsShadow`` (:func:`_casts_shadow`), which is how a
    file says that *this* light is a fill: a bounce light standing in for the
    light a room's own surfaces would throw back has nothing to shadow, and a
    shadow map for it is a map's worth of cost for nothing.
    """
    if not isinstance(light_def, dict):
        return None
    values = DocumentValues(logger=log)
    kind = (light_def.get('type') or 'point').lower()
    color = values.vector(light_def.get('color'), (1.0, 1.0, 1.0), 'light color')
    intensity = values.number(light_def.get('intensity'), 1.0, 'light intensity',
                              minimum=0.0)
    # The light is mounted as a child of its glTF node's Transform, so the render
    # pass applies that node's world matrix to these coordinates. Keep them LOCAL
    # -- the KHR light sits at its node origin (0,0,0) pointing down local -Z.
    # (Baking the world position here as well would transform the light twice, which
    # left off-centre lights displaced past their targets.)
    pos = (0.0, 0.0, 0.0)
    direction = (0.0, 0.0, -1.0)
    shadows = casts and values.flag(light_def.get('castShadows'), kind == 'directional',
                                    'light castShadows')
    if kind == 'directional':
        # Directional intensity is illuminance (lux); no distance falloff.
        return DirectionalLight(direction=direction, color=color,
                                intensity=intensity, shadows=shadows)
    # KHR_lights_punctual point/spot intensity is luminous intensity (candela) and
    # falls off inverse-square, windowed by an optional `range`. VRML attenuation
    # (constant, linear, quadratic) expresses that as pure quadratic (0,0,1); the
    # `range` is stashed for the shader's range-window (`_gltf_range` -> lightRange)
    # and is the light's radius; a light with no range reaches everywhere.
    # An explicit `attenuation` (non-standard bake field) still overrides.
    atten = values.vector(light_def.get('attenuation'), (0.0, 0.0, 1.0), 'light attenuation')
    rng = values.number(light_def.get('range'), 0.0, 'light range', minimum=0.0)
    reach = rng if rng > 0 else float('inf')
    if kind == 'spot':
        # KHR spot.*ConeAngle are half-angles measured from the axis, which is
        # exactly the VRML SpotLight.cutOffAngle/beamWidth convention (the outer
        # bound of the cone). Store them as-is; the shader's spot attenuation reads
        # cos(cutOffAngle) directly and the shadow projection uses the full cone FOV
        # = 2*cutOffAngle.
        spot = light_def.get('spot') or {}
        outer = values.number(spot.get('outerConeAngle'), np.pi / 4.0,
                              'spot outerConeAngle', minimum=0.0, maximum=np.pi / 2.0)
        inner = values.number(spot.get('innerConeAngle'), 0.0, 'spot innerConeAngle',
                              minimum=0.0, maximum=outer)
        light: PointLight | SpotLight = SpotLight(
            location=pos, direction=direction, color=color,
            intensity=intensity, shadows=shadows, attenuation=atten,
            cutOffAngle=outer, beamWidth=inner, radius=reach)
    else:
        light = PointLight(location=pos, color=color, intensity=intensity,
                           shadows=shadows, attenuation=atten, radius=reach)
    _beside_fields(light, _gltf_range=rng)
    return light


#: The extensions this loader reads, by name: what a document may list in
#: ``extensionsRequired`` without a report. ``KHR_draco_mesh_compression``
#: needs the optional DracoPy as well, and ``KHR_texture_basisu`` the optional
#: opengl_basisu, whose absence is reported by
#: :func:`~OpenGLContext.loaders.gltf.textures.basisu_notice`.
SUPPORTED_EXTENSIONS = frozenset((
    'EXT_lights_image_based', 'EXT_mesh_gpu_instancing', 'EXT_meshopt_compression',
    'EXT_texture_avif', 'EXT_texture_video', 'EXT_texture_webp', 'KHR_accessor_float16',
    'KHR_accessor_float64', 'KHR_animation_pointer', 'KHR_audio_emitter',
    'KHR_draco_mesh_compression', 'KHR_gaussian_splatting', 'KHR_implicit_shapes',
    'KHR_lights_punctual', 'KHR_materials_anisotropy', 'KHR_materials_clearcoat',
    'KHR_materials_diffuse_transmission', 'KHR_materials_dispersion',
    'KHR_materials_emissive_strength', 'KHR_materials_ior',
    'KHR_materials_iridescence', 'KHR_materials_pbrSpecularGlossiness',
    'KHR_materials_sheen', 'KHR_materials_specular', 'KHR_materials_transmission',
    'KHR_materials_unlit', 'KHR_materials_variants', 'KHR_materials_volume',
    'KHR_mesh_quantization', 'KHR_meshopt_compression', 'KHR_node_visibility',
    'KHR_texture_basisu', 'KHR_texture_transform', 'KHR_xmp_json_ld', 'MSFT_lod', 'MSFT_screencoverage',
    'OGLC_hook', 'OGLC_materials_baked_light', 'OGLC_materials_lightmap', 'OGLC_zone', 'OMI_environment_sky',
    'OMI_physics_body', 'OMI_physics_gravity', 'OMI_physics_shape',
))


def unread_required(g: "pygltflib.GLTF2") -> list[str]:
    """The extensions a document requires that this loader does not read."""
    required = getattr(g, 'extensionsRequired', None) or []
    return sorted(str(name) for name in required if name not in SUPPORTED_EXTENSIONS)


class _SceneBuilder:
    """Builds a :class:`GLTFScene` from a parsed glTF document.

    ``build`` walks the node graph recursively, accumulating the render Transform
    tree, world-space bounds, cameras, lights, morph/skin registries and the DEF
    registry as explicit instance state.

    KHR_animation_pointer is driven LIVE by the Player, so ``pointer_time`` is
    accepted for API compatibility and ignored -- the Player, pinned to the
    capture time, reproduces a posed still.
    """

    def __init__(self, g: "pygltflib.GLTF2", resolver: Resolver,
                 pointer_time: Optional[float] = None, pool: Any = None,
                 clips: Optional[Collection[str]] = None) -> None:
        self.g = g
        self.clips = clips
        unread = unread_required(g)
        if unread:
            log.warning("glTF document lists in extensionsRequired %s, which this "
                        "loader does not read; what depends on them is drawn "
                        "without them", ', '.join(unread))
        notice = basisu_notice(g)
        if notice is not None:
            log.warning(notice)
        self.resolver = resolver
        #: One Appearance per glTF material index, shared by its primitives.
        self.appearances: dict = {}
        self.tex_cache: dict = TextureCache(pool)
        # decoded mesh shapes + local bounds, per mesh index and whether the
        # node referencing it casts a shadow (that is a property of the Shape)
        self.mesh_cache: dict[tuple[int, bool, bool, bool], list] = {}
        # SceneGraph holds the DEF registry; every node's Transform is registered
        # under a DEF so a caller can grab it by name (see _def_name).
        self.scene_graph = SceneGraph()
        self.used_defs: set = set()
        # One (world box minimum, maximum, vertex count) per drawn primitive.
        # Kept apart rather than merged into a single box so the framing can
        # tell the model from anything the file stranded outside it -- see
        # :func:`~OpenGLContext.loaders.gltf.transforms.framing_bounds`.
        self.parts: list[tuple[np.ndarray, np.ndarray, int]] = []
        self.cameras: list = []       # (world_matrix, camera_def)
        self.light_meter: list = []   # (light_node, world_position or None) for auto-exposure
        self.node_transforms: dict = {}   # node index -> the Transform built for it
        # node index -> what a node hook put in that node's slot, where one did
        self.node_slots: dict = {}
        self.node_light: dict = {}        # node index -> the light node built for it
        self.node_morph: dict = {}        # node index -> [morph-weight setter callables]
        self.skins: list = []             # Skin, one per skinned mesh node
        # TRS-animated nodes must be plain Transforms (glTF forbids a ``matrix`` on
        # an animated node) so a Player's TRS writes drive the localMatrix.
        self.trs_animated = _trs_animated_nodes(g)
        # KHR_lights_punctual light defs (raw dicts), or [] if the ext is absent.
        top_ext = getattr(g, 'extensions', None) or {}
        self.light_defs: list = []
        if isinstance(top_ext, dict):
            self.light_defs = (top_ext.get('KHR_lights_punctual', {}) or {}).get('lights', []) or []
        # KHR_audio_emitter: the document's audio/sources/emitters arrays, read
        # into the native model so nodes and scenes can name emitters by index.
        self.audio_document = audiomodel.from_gltf(
            (top_ext.get(audiomodel.EXTENSION) or {}) if isinstance(top_ext, dict) else {})
        self._audio_library: Optional[AudioLibrary] = None
        #: Each AudioEmitter node built, with its emitter's glTF name, in the
        #: order built; named once every node has its DEF (see _name_sounds).
        self.built_emitters: list = []
        # OMI_environment_sky: the document's skies[], from which the active
        # scene picks one. None where the document declares none.
        self.skies: list = environment_sky.read_skies(top_ext)
        # MSFT_lod: the node indices that are somebody's coarser level, so one
        # is built where it belongs and nowhere else, and how deep the walk
        # currently is inside such a level.
        # What values from extensions and custom properties are read through:
        # one for the whole load, so a value repeated on every node is
        # reported once.
        self.values = DocumentValues(logger=log)
        self.lod_alternatives: set = lodext.alternative_ids(g, self.values)
        self._coarser_levels = 0
        # How many hidden (KHR_node_visibility) nodes the walk is inside: what
        # is built there is not counted in the framing.
        self._hiding = 0
        # KHR_animation_pointer's targets beyond nodes and materials: the light
        # nodes built for each punctual light, and each camera node's camera.
        self.light_nodes: dict[int, list] = {}
        self.camera_indices: list[int] = []
        # The OGLC_hook kinds this document's materials and nodes name, and the
        # hook_data they write. One runner for the whole load, so an unknown
        # kind is reported once rather than once per primitive.
        self.hooks = hookreg.HookRunner(g, resolver, values=self.values)
        # OGLC_zone: the regions this document declares, and what each emitter
        # index was built as, so a zone can name the emitters it plays.
        self.zoning = zoning.ZoneReader(g)
        # EXT_lights_image_based: the document's prefiltered environments, for
        # its scene and its zones to name.
        self.image_lights = imagebased.ImageLights(g, resolver)
        # KHR_materials_variants: the names here, and each shape that maps one
        # as mesh_shapes builds it.
        self.material_variants = variantsext.MaterialVariants(
            variantsext.variant_names(top_ext))
        self.emitter_nodes: dict = {}
        self._emitter_index: Optional[dict] = None
        self._zone_placed: list = []

    def mesh_shapes(self, mesh_index: int,
                    world: Optional[np.ndarray] = None,
                    casts: bool = True, shadow_only: bool = False,
                    collides: bool = True) -> list:
        # Keyed by the casting flags as well as the mesh, because the flags are a
        # property of the node and the shape is what carries them: a box used for
        # a wall that does not cast and a plinth that does is two shapes.
        key = (mesh_index, bool(casts), bool(shadow_only), bool(collides))
        if key in self.mesh_cache:
            return self.mesh_cache[key]
        shapes = []
        dynamic = False
        for prim in self.g.meshes[mesh_index].primitives:
            shape, bounds = _primitive_shape(
                self.g, prim, self.resolver, self.appearances, self.tex_cache,
                self.hooks, world)
            if shape is not None:
                self._dress_variants(prim, shape)
                shapes.append((shape, bounds))
                if not casts and hasattr(shape, 'castShadow'):
                    shape.castShadow = False
                if shadow_only and hasattr(shape, 'shadowOnly'):
                    shape.shadowOnly = True
                if not collides and hasattr(shape, 'collides'):
                    shape.collides = False
                # A hook may have put something else here entirely, which has
                # no geometry of its own to ask about.
                geo = getattr(shape, 'geometry', None)
                if getattr(geo, 'morph_targets', None) or \
                        getattr(geo, 'skin_joints', None) is not None or \
                        getattr(shape, '_gltf_unshareable', False):
                    dynamic = True
        # A morphed/skinned mesh carries its own deformed vertex state, and so
        # does a hook's result that stands for one node rather than for a mesh,
        # so nodes that reference it must each get their own copy (independent
        # weights / joint matrices / wave clock) -- never share it via the cache.
        if not dynamic:
            self.mesh_cache[key] = shapes
        return shapes

    def _dress_variants(self, primitive: Any, shape: Any) -> None:
        """Give a primitive's mesh its material variants, and the scene its shape.

        Only a Shape holding a PBRMesh is re-dressed; a hook's result is
        whatever the hook made it, and keeps the material it was given.
        """
        mesh = getattr(shape, 'geometry', None)
        if not self.material_variants.names or not isinstance(mesh, PBRMesh):
            return
        mapped = variantsext.primitive_mappings(
            primitive, len(self.material_variants.names), len(self.g.materials or []))
        if not mapped:
            return
        dressed = variantsext.PrimitiveVariants(default=(shape.appearance, bool(mesh.solid)))
        for variant, material in mapped.items():
            appearance = self.appearances.get(material)
            if appearance is None:
                appearance = self.appearances[material] = _build_appearance(
                    self.g, material, self.resolver, self.tex_cache)
            dressed.by_name[self.material_variants.names[variant]] = (
                appearance, not _double_sided(self.g, material))
        mesh.materialVariants = dressed
        self.material_variants.add(shape)

    def _record_part(self, world: np.ndarray, shape: Any,
                     bounds: tuple[np.ndarray, np.ndarray]) -> None:
        """Note where one drawn primitive ended up, and how much of it there is.

        A coarser level of an object already recorded is not another part of
        the model: it is the same part, drawn instead. Recording it would frame
        the camera on a scene counted several times over.
        """
        if self._coarser_levels or self._hiding:
            return
        minimum, maximum = _world_box(world, bounds)
        positions = getattr(getattr(shape, 'geometry', None), 'positions', None)
        self.parts.append(
            (minimum, maximum, 0 if positions is None else len(positions)))

    def build(self, node_index: int, parent_world: np.ndarray,
              ancestry: tuple[int, ...] = (), parent_visible: bool = True,
              replacing: bool = False, parent_casts: bool = True) -> Any:
        # Any rather than Transform: a node carrying an OGLC_hook tag may end
        # up as whatever its hook made of it -- see _place.
        # A glTF node graph is meant to be a forest, but nothing in the format
        # prevents a node from listing an ancestor as a child. Walking that with
        # plain recursion stack-overflows; track the current path and reject a
        # revisit with a located error instead.
        if node_index in ancestry:
            raise ValueError(
                "glTF node graph has a cycle: node %d is its own ancestor via %s"
                % (node_index, list(ancestry)))
        ancestry = ancestry + (node_index,)
        node = self.g.nodes[node_index]
        # A node named as a coarser level stands *in place of* the node that
        # named it, so where it is drawn is where that node is. Its own
        # transform is in the same parent space as that node's, not underneath
        # it, and applying both puts the level at twice the translation and
        # twice the turn -- a bust two metres down a hall drawn four metres
        # down it, and facing the other way.
        group = (Transform() if replacing else
                 _transform_for(node, force_trs=node_index in self.trs_animated))
        self.node_transforms[node_index] = group
        # regDefName stamps group.DEF and registers it in scene_graph.defNames.
        self.scene_graph.regDefName(
            _unique_def(_def_name(getattr(node, 'name', None), node_index), self.used_defs),
            group)
        # row-vector world matrix, identical to what the Transform node applies
        # at render time (p_world = p_local @ local @ parent), so bounds match.
        world = _local_matrix_rv(group) @ parent_world
        # Accumulate children into one list and assign once: repeatedly rebuilding
        # ``group.children`` was O(n^2) in the node/primitive count.
        children = list(group.children)
        node_ext = getattr(node, 'extensions', None) or {}
        # KHR_node_visibility: a hidden node is built with X3D's `visible` false
        # on its Transform, which leaves it and everything under it, lights
        # included, out of the frame until something shows it (an animation
        # pointer, or the application). A node is drawn only where it and every
        # ancestor is visible, so `node_visible` threads down the recursion;
        # what is not drawn is not counted in the framing bounds.
        node_visible = parent_visible
        node_casts = parent_casts and _casts_shadow(node)   # parent_casts: an MSFT_lod alternative of a marked node
        placements: Optional[np.ndarray] = None
        if isinstance(node_ext, dict):
            nv = node_ext.get('KHR_node_visibility')
            if isinstance(nv, dict) and not self.values.flag(
                    nv.get('visible'), True, 'KHR_node_visibility visible'):
                group.visible = False
                node_visible = False
            gi_ext = node_ext.get('EXT_mesh_gpu_instancing')
            if gi_ext:
                placements = gpu_instance_placements(
                    self.g, gi_ext, self.resolver)
        lod_ids = lodext.level_ids(
            node_ext.get(lodext.EXTENSION) if isinstance(node_ext, dict) else None,
            self.values, own=node_index)
        hidden_here = parent_visible and not node_visible
        self._hiding += hidden_here
        if lod_ids and node.mesh is not None and placements is None:
            children.append(self._lod_node(node, node_index, lod_ids, world,
                                           ancestry, node_visible, group,
                                           node_casts))
        elif (lod_ids and node.mesh is not None and placements is not None
              and self._instanceable(node, lod_ids)):
            children.append(self._instanced_lod(node, lod_ids, placements, world, node_casts))
        elif (node.mesh is not None and placements is not None
              and not self._mesh_shareable(node.mesh)):
            # A hook whose result stands for one copy is run for each
            # placement, and each copy is placed on its own.
            copies = []
            for placement in placements:
                placed = placement @ world
                for shape, bounds in self.mesh_shapes(node.mesh, placed, node_casts, _shadow_only(node), _collides(node)):
                    children.append(MatrixTransform(localMatrix=placement,
                                                    children=[shape]))
                    self._record_part(placed, shape, bounds)
                    copies.append((shape, bounds))
            self._register_deformation(node, node_index, copies)
        elif node.mesh is not None:
            shapes = self.mesh_shapes(node.mesh, world, node_casts, _shadow_only(node), _collides(node))
            if placements is not None:
                # One node per mesh primitive holding every placement, sharing
                # the mesh's geometry and appearance -> one render record, and
                # one instanced draw that other tiles' copies batch into. The
                # shared geometry is what a morph or a skin deforms, so every
                # copy moves with it.
                for shape, bounds in shapes:
                    children.append(self._instanced(node, shape, placements))
                    for placement in placements:
                        self._record_part(placement @ world, shape, bounds)
            else:
                for shape, bounds in shapes:
                    children.append(shape)
                    self._record_part(world, shape, bounds)
            self._register_deformation(node, node_index, shapes)
        if getattr(node, 'camera', None) is not None and self.g.cameras:
            self.cameras.append((world, self.g.cameras[node.camera]))
            self.camera_indices.append(node.camera)
        if isinstance(node_ext, dict) and self.light_defs:
            li = (node_ext.get('KHR_lights_punctual', {}) or {}).get('light')
            if li is not None and 0 <= li < len(self.light_defs):
                light = _light_node(self.light_defs[li], world, node_casts)
                if light is not None:
                    children.append(light)
                    self.node_light[node_index] = light
                    self.light_nodes.setdefault(li, []).append(light)
                    wpos = (None if isinstance(light, DirectionalLight) else
                            tuple(float(v) for v in (np.array([0, 0, 0, 1.0]) @ world)[:3]))
                    if node_visible:
                        self.light_meter.append((light, wpos))
        if self.audio_document.emitters:
            children.extend(self._audio_emitters(node))
        zone = self.zoning.zone_for(node, node_index)
        if zone is not None:
            children.append(zone)
        for child in (node.children or []):
            children.append(self.build(child, world, ancestry, node_visible))
        self._hiding -= hidden_here
        return self._place(node, node_index, group, children, world)

    def _place(self, node: Any, node_index: int, group: "Transform",
               children: list, world: np.ndarray) -> Any:
        """What stands in this glTF node's slot, once its hook has had its say.

        A node carrying no ``OGLC_hook`` tag, or one whose hook returned
        ``None``, keeps the ``Transform`` the loader built and the children it
        gathered. A hook returning ``(node, False)`` stands **under** that
        transform, so the node's own TRS still places it; one returning
        ``(node, True)`` stands in the transform's place, having been handed
        that TRS as ``ctx.local_matrix`` to apply itself.

        Either way the node's DEF moves to whatever ends up in the slot, so
        :meth:`GLTFScene.getDEF` finds the same name it would have found.
        ``node_transforms`` keeps the loader's own ``Transform``, because that
        is where the document says the node is -- which is what a skin's joint
        walk and an animation channel are written against, and a hook that took
        the slot took the placement rather than the document's word for it.
        ``node_slots`` records what took the slot, and a zone naming the node
        controls that (:meth:`_in_slot`), since it is what is drawn.
        """
        made = self.hooks.node(node, group, children,
                               _local_matrix_rv(group), world)
        if made is None:
            group.children = children
            return group
        placed, replacing = made
        if not replacing:
            group.children = [placed]
            return group
        self.scene_graph.regDefName(group.DEF, placed)
        self.node_slots[node_index] = placed
        return placed

    def _tag_physics_bodies(self) -> Any:
        """The document's OMI physics, with each node that carries a body tagged with it.

        Returns the :class:`OpenGLContext.physics.omigltf.PhysicsDocument`, or None for a
        document with no ``OMI_physics_body`` block on any node.
        """
        used = set(getattr(self.g, 'extensionsUsed', None) or ())
        if not used & {'OMI_physics_body', 'OMI_physics_shape'}:
            return None
        from OpenGLContext.physics import omigltf  # noqa: PLC0415 only a document with bodies needs it

        top = getattr(self.g, 'extensions', None)
        nodes = [{'extensions': getattr(node, 'extensions', None) or {}}
                 for node in (self.g.nodes or [])]
        document = omigltf.load_document({
            'extensions': top if isinstance(top, dict) else {}, 'nodes': nodes})
        tagged = 0
        for index, body in document.node_bodies.items():
            transform = self.node_transforms.get(index)
            if transform is not None and (body.motion or body.collider or body.trigger):
                transform.omiPhysics = (document, body)
                tagged += 1
        return document if tagged else None

    def _in_slot(self, node_index: int) -> Any:
        """What stands in a glTF node's slot in the scene: what its hook put
        there, or the loader's own ``Transform``. What a zone controls."""
        placed = self.node_slots.get(node_index)
        return placed if placed is not None else self.node_transforms.get(node_index)

    def _mesh_shareable(self, mesh_index: int) -> bool:
        """Whether every hooked material of a mesh may share its hook's result."""
        materials = self.g.materials or []
        for primitive in self.g.meshes[mesh_index].primitives:
            index = primitive.material
            if index is not None and 0 <= index < len(materials) \
                    and not self.hooks.shareable(materials[index]):
                return False
        return True

    def _register_deformation(self, node: Any, node_index: int, shapes: list) -> None:
        """Bind the node's morph weights and skin to the geometry of ``shapes``."""
        _register_morph(node, node_index, shapes, self.g, self.node_morph)
        _register_skin(node, node_index, shapes, self.g, self.resolver, self.skins)

    def _instanced(self, node: Any, shape: Any, placements: np.ndarray) -> Any:
        """Every placement of one primitive as a single instanced draw.

        A material hook that put something else in the primitive's place has no
        geometry to instance, so its result is placed once per instance
        instead -- which draws the same scene and costs what the instancing was
        there to avoid, so it is said out loud.
        """
        geometry = getattr(shape, 'geometry', None)
        if geometry is None:
            log.warning(
                'the hook on mesh %r made something that is not a shape, so '
                'its %d EXT_mesh_gpu_instancing placements are drawn one at a '
                'time rather than instanced',
                getattr(node, 'name', None) or node.mesh, len(placements))
            return Transform(children=[
                MatrixTransform(localMatrix=placement, children=[shape])
                for placement in placements])
        return InstancedShape(
            geometry=geometry,
            appearance=shape.appearance,
            pickable=shape.pickable,
            placements=placements,
        )

    def _lod_node(self, node: Any, node_index: int, ids: list,
                  world: np.ndarray, ancestry: tuple[int, ...],
                  node_visible: bool, carrier: Any = None,
                  node_casts: bool = True) -> Any:
        """One switching node for a node that carries ``MSFT_lod``.

        The node's own mesh is the finest level and the nodes ``ids`` names are
        the coarser ones, each built as the subtree it is. Anything else the
        node holds -- its children, a light, an emitter -- stays outside the
        switch, because the extension offers alternatives for the geometry and
        not for the rest of what a node is.

        The switch sits under the carrying node's transform, so every level is
        drawn where that node is and an alternative's own transform is not
        applied a second time on top of it. An alternative that asks to be
        somewhere else is drawn here and said so, because the extension offers
        another *version* of a node rather than another place for it.

        The finest level is the node's own mesh, so the node's morph weights
        and skin drive it as they would without the extension.
        """
        # Asked for once: a mesh the cache does not hold is decoded, and its
        # hooks run, on every call.
        finest = self.mesh_shapes(node.mesh, world, node_casts, _shadow_only(node), _collides(node))
        levels: list = [Transform(children=[shape for shape, _bounds in finest])]
        for shape, bounds in finest:
            self._record_part(world, shape, bounds)
        _register_morph(node, node_index, finest, self.g, self.node_morph)
        _register_skin(node, node_index, finest, self.g, self.resolver, self.skins)
        kept = [0]
        for position, index in enumerate(ids, start=1):
            if not 0 <= index < len(self.g.nodes or []):
                log.warning(
                    'MSFT_lod names node %d as a coarser level, which this file '
                    'does not have; that level is left out', index)
                continue
            self._warn_if_displaced(node, index, carrier)
            self._coarser_levels += 1
            try:
                levels.append(self.build(index, world, ancestry, node_visible,
                                         replacing=True, parent_casts=node_casts))
            finally:
                self._coarser_levels -= 1
            kept.append(position)
        measured = lodext.mesh_bounds(self.g, node.mesh)
        centre, radius = measured if measured else ((0.0, 0.0, 0.0), 0.0)
        return ScreenCoverageLOD(
            level=levels,
            screenCoverage=lodext.screen_coverage(node, len(ids) + 1,
                                                  self.values, kept=kept),
            center=centre,
            radius=radius,
        )

    def _instanceable(self, node: Any, ids: list) -> bool:
        """Whether the meshes of a node and of its coarser levels can each be drawn as instances."""
        nodes = self.g.nodes or []
        meshes = [node.mesh] + [nodes[index].mesh for index in ids
                                if 0 <= index < len(nodes) and nodes[index].mesh is not None]
        return all(self._mesh_shareable(mesh) for mesh in meshes)

    def _instanced_lod(self, node: Any, ids: list, placements: np.ndarray,
                       world: np.ndarray, node_casts: bool) -> Any:
        """A node with both ``EXT_mesh_gpu_instancing`` and ``MSFT_lod``: each instance at its own level.

        The node's placements are every level's, whatever placements a level's
        node states. A level with no mesh, or one the file does not have, is
        left out with its coverage figure.
        """
        meshes, kept = [node.mesh], [0]
        nodes = self.g.nodes or []
        for position, index in enumerate(ids, start=1):
            if not 0 <= index < len(nodes) or nodes[index].mesh is None:
                log.warning('MSFT_lod names node %d as a coarser level of an instanced node, '
                            'which has no mesh there; that level is left out', index)
                continue
            meshes.append(nodes[index].mesh)
            kept.append(position)
        levels = []
        for level, mesh in enumerate(meshes):
            shapes = []
            for shape, bounds in self.mesh_shapes(mesh, world, node_casts, _shadow_only(node), _collides(node)):
                shapes.append(self._instanced(node, shape, placements))
                if not level:
                    for placement in placements:
                        self._record_part(placement @ world, shape, bounds)
            levels.append(shapes)
        measured = lodext.mesh_bounds(self.g, node.mesh)
        centre, radius = measured if measured else ((0.0, 0.0, 0.0), 1.0)
        coverage = lodext.screen_coverage(node, len(ids) + 1, self.values, kept=kept)
        return InstancedLOD(levels=levels, placements=placements, screenCoverage=coverage,
                            center=centre, radius=radius)

    def _warn_if_displaced(self, node: Any, index: int, carrier: Any) -> None:
        """Say so where an alternative asks to stand somewhere of its own.

        An alternative usually repeats the placement of the node that named it,
        or states none at all; either way it is drawn where that node is. One
        that states a *different* placement means something this switch cannot
        express, and drawing it at the node's place without a word would be a
        model quietly in the wrong spot.
        """
        if carrier is None:
            return
        alternative = _local_matrix_rv(_transform_for(self.g.nodes[index]))
        if np.allclose(alternative, np.identity(4), atol=1e-6):
            return
        if np.allclose(alternative, _local_matrix_rv(carrier), atol=1e-6):
            return
        log.warning(
            'MSFT_lod: node %d, a coarser level of %r, has a placement of its '
            'own; it is drawn at the placement of the node it is a level of',
            index, getattr(node, 'name', None) or '<unnamed>')

    @property
    def audio_library(self) -> AudioLibrary:
        """What this document's audio references resolve to, made once.

        `omi_audio` never interprets a ``uri``; the policy about what a document
        may reach lives in :class:`~OpenGLContext.loaders.resolver.Resolver`,
        alongside the one every texture and buffer goes through.
        """
        if self._audio_library is None:
            self._audio_library = AudioLibrary(self.audio_document,
                                               fetch=self._fetch_audio)
        return self._audio_library

    def _audio_bytes(self, audio: audiomodel.Audio) -> Optional[bytes]:
        """The encoded bytes of one audio entry, from wherever glTF put them."""
        if audio.bufferView is not None:
            views = self.g.bufferViews or []
            if not (0 <= audio.bufferView < len(views)):
                return None
            return bytes(view_bytes(self.g, audio.bufferView, self.resolver))
        if not audio.uri:
            return None
        if audio.uri.startswith('data:'):
            return decode_data_uri(audio.uri, resolver_max(self.resolver))
        return self.resolver.fetch(audio.uri)

    def _fetch_audio(self, library: AudioLibrary, index: int,
                     audio: audiomodel.Audio) -> None:
        """Hand the audio library the bytes for one entry, or say why not."""
        try:
            data = self._audio_bytes(audio)
        except (OSError, ValueError) as error:
            library.fail(index, str(error))
            return
        if data is None:
            library.fail(index, 'the document gives it no uri and no bufferView')
        else:
            library.supply_bytes(index, data)

    def _audio_emitters(self, holder: Any, scene: bool = False) -> list:
        """AudioEmitter nodes for the emitters a glTF node or scene names.

        Resolving the reference is the audio model's job, and so is the rule
        that a scene -- which has no transform for a sound to come from -- may
        carry only global emitters.
        """
        document = self.audio_document
        container = _extension_holder(holder)
        emitters = (document.emitters_for_scene(container) if scene
                    else document.emitters_for_node(container))
        if not emitters:
            return []
        built = audionodes.emitters_from_document(
            document, emitters, library=self.audio_library,
            resolve=self.resolver.resolve)
        self.built_emitters.extend(
            (emitter.name, node) for emitter, node in zip(emitters, built))
        self._index_emitters(emitters, built)
        return built

    def _index_emitters(self, emitters: list, built: list) -> None:
        """Note which emitter index each built node plays, for the zones."""
        if self._emitter_index is None:
            # Each entry holds its emitter, so the id it is keyed on is that
            # object's for as long as the entry is here.
            self._emitter_index = {
                id(declared): (declared, index)
                for index, declared in enumerate(self.audio_document.emitters)}
        for emitter, node in zip(emitters, built):
            found = self._emitter_index.get(id(emitter))
            if found is not None and found[0] is emitter:
                self.emitter_nodes.setdefault(found[1], []).append(node)

    def _image_light(self, index: int) -> Any:
        """The ``EXT_lights_image_based`` light at ``index``, or None."""
        return self.image_lights.light(index)

    def _zone_emitters(self, index: int) -> list:
        """The emitter nodes a zone naming emitter ``index`` controls.

        Those the document places on its nodes or scene, or, for a global
        emitter the document places nowhere, one built at the root of the
        scene for the zone to play.
        """
        found = self.emitter_nodes.get(index)
        if found:
            return list(found)
        declared = self.audio_document.emitters
        if not 0 <= index < len(declared):
            return []
        emitter = declared[index]
        if emitter.type != audiomodel.GLOBAL:
            return []
        built = audionodes.emitters_from_document(
            self.audio_document, [emitter], library=self.audio_library,
            resolve=self.resolver.resolve)
        self.built_emitters.extend((emitter.name, node) for node in built)
        self._index_emitters([emitter], built)
        self._zone_placed.extend(built)
        return list(built)

    def _name_sounds(self) -> dict:
        """Register every named emitter under a DEF, and index it by its glTF name.

        The same rule as :meth:`_name_materials`: the index keeps the
        document's own name, and the DEF yields to the names already taken, so
        an emitter called ``Fountain`` on a node called ``Fountain`` is
        ``Fountain_001`` to :meth:`GLTFScene.getDEF` and ``Fountain`` in
        :attr:`GLTFScene.sounds`.  An emitter placed on several nodes is built
        once for each; the index holds the first built, and each is registered
        under its own DEF.  An unnamed emitter is placed and not indexed.
        """
        found: dict = {}
        for index, (name, node) in enumerate(self.built_emitters):
            if not name:
                continue
            self.scene_graph.regDefName(
                _unique_def(_def_name(name, index), self.used_defs), node)
            found.setdefault(name, node)
        return found

    def _name_materials(self) -> dict:
        """Name every material the scene uses, and index it by that name.

        Two namespaces meet here. glTF names nodes and materials separately, so
        a vehicle may have a node called ``glass`` made of a material called
        ``glass``; VRML has one DEF namespace and a material is a node in it. So
        the index keeps the document's own name, and the DEF stamped on the
        material yields to the names the scene's nodes have taken --
        ``glass_001`` for the material where ``glass`` is a node -- so that a
        material cannot displace a node in the registry of whatever scenegraph
        it ends up in. The node stays addressable through
        :meth:`GLTFScene.getDEF` and the material through
        :attr:`GLTFScene.materials`.

        A repeated name indexes the first material carrying it, in document
        order; a material the document left unnamed is drawn and not indexed.
        """
        found: dict = {}
        declared = getattr(self.g, 'materials', None) or []
        for index in sorted(key for key in self.appearances if key is not None):
            if not 0 <= index < len(declared):      # pragma: no cover - malformed
                continue
            name = getattr(declared[index], 'name', None)
            if not name:
                continue
            material = self.appearances[index].material
            material.DEF = _unique_def(_def_name(name, index), self.used_defs)
            found.setdefault(name, material)
        return found

    def run(self) -> GLTFScene:
        g = self.g
        # SceneGraph -> Transform -> [glTF root nodes]. The Transform is the single
        # renderable container (GLTFScene.group); the SceneGraph is its parent and
        # carries the DEF registry for by-name lookup.
        root = Transform()
        root_children = [self.build(ni, np.eye(4)) for ni in _scene_root_indices(g)
                         if ni not in self.lod_alternatives]
        # Scene-level emitters are global by definition -- music and ambience --
        # so they hang off the root, where no transform reaches them.
        active = _active_scene(g)
        if self.audio_document.emitters and active is not None:
            root_children.extend(self._audio_emitters(active, scene=True))
        # Zones name lights, emitters and nodes anywhere in the document, so
        # their borrowed blocks are read once every node has been built.
        self.zoning.finish(node_transform=self._in_slot,
                           light=self.node_light.get,
                           emitters=self._zone_emitters,
                           place=self._zone_placed.append,
                           image_light=self._image_light)
        root_children.extend(self._zone_placed)
        # The scene's own image-based light is mounted at the root, where the
        # render pass finds it and lights everything no zone covers with it.
        environment = None if active is None else imagebased.scene_light(
            _extension_holder(active)['extensions'], self.image_lights)
        if environment is not None:
            root_children.append(environment)
        # The scene's OMI_environment_sky, as a Background beside the model. The
        # ordinary Background pass finds and binds it, and a viewer that adds a
        # backdrop when a scene brought none leaves this one alone.
        sky = None if active is None else environment_sky.scene_sky(
            _extension_holder(active)['extensions'], self.skies)
        backdrop = environment_sky.background_for(sky, g, self.resolver)
        if backdrop is not None:
            root_children.append(backdrop)
        # A scene that carries its own light has the NavigationInfo a document brings to say so; without one the
        # lit pass adds a headlight to a scene with no lights, which lights what faces the camera more than
        # what the light of the scene left dark.
        if _headlight(g) is False:
            root_children.append(NavigationInfo(headlight=False, type=['ANY']))
        # children is a VRML ChildrenTypedField descriptor that coerces a node list.
        root.children = root_children
        self.scene_graph.children = [root]

        framed = framing_bounds(self.parts)
        box: tuple[Any, Any] = (None, None)
        if framed is None:
            center, radius = (0.0, 0.0, 0.0), 1.0
        else:
            box = (framed.minimum, framed.maximum)
            center = tuple((framed.minimum + framed.maximum) / 2.0)
            radius = float(np.linalg.norm(framed.maximum - framed.minimum) / 2.0) or 1.0
        poses = _camera_poses(self.cameras)
        viewpoints = _viewpoints_for_poses(poses, self.scene_graph, self.used_defs)
        by_camera: dict[int, list] = {}
        for camera, viewpoint in zip(self.camera_indices, viewpoints):
            by_camera.setdefault(camera, []).append(viewpoint)
        animations = _build_animations(g, self.resolver, PointerTargets(
            g, node_transforms=self.node_transforms, node_morph=self.node_morph,
            appearances=self.appearances, lights=self.light_nodes,
            viewpoints=by_camera, image_lights=self.image_lights), self.clips)
        scene = GLTFScene(root, center, radius,
                          camera=(poses[0] if poses else None), cameras=poses,
                          viewpoints=viewpoints, sceneGraph=self.scene_graph,
                          animations=animations, node_transforms=self.node_transforms,
                          minimum=box[0], maximum=box[1])
        scene.node_morph = self.node_morph
        scene.exposure = _meter_exposure(self.light_meter, center)
        scene.baked_exposure = _baked_exposure(g)
        scene.skins = self.skins
        scene.sky = sky
        if framed is not None:
            scene.strays, scene.stray_reach = framed.strays, framed.reach
        # Node hierarchy for per-frame joint world-matrix assembly.
        scene.node_roots = _scene_root_indices(g)
        scene.node_children = {i: list(getattr(n, 'children', None) or [])
                               for i, n in enumerate(g.nodes or [])}
        scene.node_names = {i: n.name for i, n in enumerate(g.nodes or [])
                            if getattr(n, 'name', None)}
        scene.materials = self._name_materials()
        scene.sounds = self._name_sounds()
        scene.hook_data = self.hooks.scene_data
        scene.hook_registrations = dict(self.hooks.registrations)
        scene.zones = list(self.zoning.zones)
        scene.physics = self._tag_physics_bodies()
        scene.environment = environment
        scene.material_variants = self.material_variants
        top = getattr(g, 'extensions', None) or {}
        scene.extensions = top if isinstance(top, dict) else {}
        scene.notices = document_notices(g)
        if self.skins:
            # Deform to the rest/bind pose once so a static (unanimated) skinned
            # model renders posed, not in raw undeformed vertices.
            worlds = compute_world_matrices(scene.node_roots, scene.node_children,
                                            self.node_transforms)
            for skin in self.skins:
                skin.apply(worlds)
        return scene


def _build_scene(g: "pygltflib.GLTF2", resolver: Resolver,
                 pointer_time: Optional[float] = None, pool: Any = None,
                 clips: Optional[Collection[str]] = None) -> GLTFScene:
    return _SceneBuilder(g, resolver, pointer_time, pool, clips).run()
