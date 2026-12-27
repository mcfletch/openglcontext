"""glTF tile loading and mounting for the terrain runtime.

`file_tile_loader` runs on a worker thread: it reads a tile's glTF file and parses it
into a scenegraph subtree (numpy-backed; no GL calls — VBOs are built lazily at first
render on the GL thread), returning the parsed scene and the on-disk byte size used
for the memory budget. `GLTileUploader.upload` runs on the GL thread and mounts the
parsed subtree as a drawable node; `release` calls the drawable's `dispose`, which
deletes its GL buffers and textures deterministically instead of leaving them to the
garbage collector (so real VRAM tracks the accounted budget under a tight cap).

Deterministic GL deletion needs a current context: the runtime evicts (and so
releases) inside its per-frame `update` on the GL thread, where one is current. If no
context is current, `dispose` cannot touch GL and falls back to GC reclamation, logging
once — it never leaks silently.

Our sample/bake tiles carry world-space coordinates with an identity tile transform,
so no runtime matrix is applied; non-identity tile transforms are a bake-time concern
(§7).
"""
import logging
import os
import struct
import threading
import weakref
from collections.abc import Callable, Iterator
from concurrent.futures import Future
from typing import TYPE_CHECKING, Any, Optional, Union

import numpy as np

from OpenGLContext.gpuupload import UploadThreadClosed
from OpenGLContext.loaders import gltf
from OpenGLContext.loaders.gltf.pool import MaterialPool, is_pooled
from OpenGLContext.loaders.tiles3d import fetch
from OpenGLContext.passes import priming
from OpenGLContext.scenegraph import unattached
from OpenGLContext.scenegraph.group import Group
from OpenGLContext.scenegraph.transform import MatrixTransform
from OpenGLContext.scenegraph.walk import copy_above, reachable

if TYPE_CHECKING:
    from OpenGLContext.loaders.gltf import GLTFScene
    from OpenGLContext.loaders.tiles3d.tileset import RuntimeTile

log = logging.getLogger(__name__)


def _strip_b3dm(data: bytes) -> bytes:
    """Return the embedded glTF/GLB from a b3dm (Batched 3D Model) tile.

    b3dm wraps a GLB behind a 28-byte header plus a feature table and batch table;
    the glTF renderer only needs the GLB, so skip those. Non-b3dm data passes through.
    """
    if data[:4] != b"b3dm":
        return data
    (version, byte_length, ft_json, ft_bin,
     bt_json, bt_bin) = struct.unpack_from("<6I", data, 4)
    offset = 28 + ft_json + ft_bin + bt_json + bt_bin
    return data[offset:]


class _CombinedScene:
    """One drawable subtree for a tile that carries several contents.

    Wraps each parsed content's group under a shared `Group` and exposes the same
    `group`/`center`/`radius` a single `GLTFScene` does, so the uploader and the
    viewer's auto-framing treat one- and many-content tiles identically.
    """

    def __init__(self, scenes: "list[GLTFScene]") -> None:
        self.scenes = scenes
        self.group = Group(children=[s.group for s in scenes])
        # The named materials of all of them, first content first: a name means
        # the same thing across the contents of one tile.
        self.materials: dict = {}
        for scene in reversed(scenes):
            self.materials.update(getattr(scene, "materials", None) or {})
        centers = np.array([np.asarray(s.center, "d") for s in scenes])
        self.center = centers.mean(axis=0)
        self.radius = max(
            float(np.linalg.norm(np.asarray(s.center, "d") - self.center)
                  + (s.radius or 0.0))
            for s in scenes)

    def advance(self, when: float) -> bool:
        """Move the timed hooks of each of the contents to ``when``; whether any moved."""
        moved = False
        for scene in self.scenes:
            advance = getattr(scene, "advance", None)
            if advance is not None:
                moved = bool(advance(when)) or moved
        return moved


_Scene = Union["GLTFScene", "_CombinedScene"]
_LoaderFn = Callable[["RuntimeTile"], "tuple[_Scene, int]"]


#: Scenes already parsed, by the file they came from and its size and time.  A dataset that names one content file from several
#: tiles (a prop placed many times, a glTF node carrying ``MSFT_lod``) has it parsed once; each tile then draws the same nodes
#: through a transform of its own (:class:`GLTileUploader`).  Weak, so a scene nothing draws is dropped.
_SCENES: "weakref.WeakValueDictionary[tuple, GLTFScene]" = weakref.WeakValueDictionary()
_SIZES: "weakref.WeakKeyDictionary[GLTFScene, int]" = weakref.WeakKeyDictionary()     # the bytes each was read from
_SCENE_LOCK = threading.Lock()
_PARSING: "dict[tuple, threading.Lock]" = {}


class _Holders:
    """Which contexts have drawables made from a parsed scene

    A scene is parsed once for the process, and its GL objects are made in the
    cache of each context that draws it. They are deleted from a context's cache
    when the last tile drawn from the scene in that context is released. A scene
    is known by its group, with one entry for each drawable. Contexts are held
    weakly: one closed with tiles in it holds nothing.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._contexts: "weakref.WeakKeyDictionary[Any, list[Callable[[], Any]]]" = weakref.WeakKeyDictionary()

    def _live(self, group: Any) -> "list[Callable[[], Any]]":
        """The references of ``group`` whose context is open"""
        held = [each for each in self._contexts.get(group, []) if each is _no_context or each() is not None]
        self._contexts[group] = held
        return held

    def hold(self, group: Any, context: Any) -> bool:
        """Record a drawable of ``group`` in ``context``; whether it is the only one anywhere"""
        with self._lock:
            held = self._live(group)
            held.append(_no_context if context is None else weakref.ref(context))
            return len(held) == 1

    def let_go(self, group: Any, context: Any) -> bool:
        """Drop one drawable of ``group`` in ``context``; whether it was the last there"""
        with self._lock:
            held = self._live(group)
            for index, holder in enumerate(held):
                if holder() is context:
                    del held[index]
                    break
            return not any(holder() is context for holder in held)


def _no_context() -> None:
    """The holder of a drawable made with no context current"""


_HOLDERS = _Holders()


def _content_key(uri: Any) -> tuple:
    """What names one content file's parse: the file, and for one on disk its size and time."""
    place = str(uri)
    try:
        stat = os.stat(place)
    except (OSError, ValueError):
        return (place,)
    return (place, stat.st_mtime_ns, stat.st_size)


class TileUploads:
    """The upload thread an uploader has its tiles' buffers made on, once the render thread has attached it

    Without a thread nothing is prepared and the render thread makes a tile's objects on its first draw.
    """

    def __init__(self) -> None:
        self.thread: Any = None

    def attach(self, thread: Any) -> None:
        """Make tiles on ``thread``: the context's :meth:`~OpenGLContext.context.Context.uploadThread`"""
        self.thread = thread

    def detach(self) -> None:
        """Make no more tiles on a thread of their own"""
        self.thread = None


def make_tile_loader(cache_dir: Optional[str] = None) -> _LoaderFn:
    """A tile loader that reads content from local paths or http(s) URLs.

    `cache_dir` is where remote tile payloads are cached (default: the per-user cache
    dir). Returns a `loader_fn(tile) -> (scene, nbytes)` for `TilesetRuntime`.
    """
    # the tiles of one dataset name the same few dozen materials: they are each one appearance, drawn alike and in runs
    pool = MaterialPool()

    def load(tile: "RuntimeTile") -> "tuple[_Scene, int]":
        scenes: "list[GLTFScene]" = []
        nbytes = 0
        for uri in tile.content_uris:
            key = _content_key(uri)
            with _SCENE_LOCK:
                lock = _PARSING.setdefault(key, threading.Lock())
            with lock:
                found = _SCENES.get(key)
                if found is not None:
                    scenes.append(found)
                    nbytes += _SIZES.get(found, 0)
                    continue
                data = fetch.read_bytes(uri, cache_dir=cache_dir)
                nbytes += len(data)
                # Where the tile came from, so a texture named beside the tileset
                # rather than embedded in every tile still resolves.
                base = fetch.dir_of(uri)
                # No scene holds a tile's nodes until the runtime mounts them, so nothing drawn is changed by making them.
                with unattached.building():
                    parsed = gltf.load_gltf(
                        _strip_b3dm(data),
                        base_url=base if fetch.is_url(uri) else None,
                        base_dir=None if fetch.is_url(uri) else base,
                        pool=pool)
                    _SIZES[parsed] = len(data)
                    _mark_static(parsed)
                    _decode_images(parsed)
                    priming.prime(parsed.group)
                _SCENES[key] = parsed
                scenes.append(parsed)
        scene: _Scene = scenes[0] if len(scenes) == 1 else _CombinedScene(scenes)
        return scene, nbytes
    return load


# Default loader: local files (and remote, cached under the per-user cache dir). Runs
# on worker threads; no GL calls here.
file_tile_loader = make_tile_loader()


def _drawable_shapes(root: Any) -> Iterator[Any]:
    """Yield the Shape-like nodes (those with a `geometry`) in a drawable subtree.

    Depth-first and cycle-safe, so a malformed subtree can't loop forever.
    """
    for node in reachable(root):
        if getattr(node, 'geometry', None) is not None:
            yield node


def _draws_material(shape: Any, material: Any) -> bool:
    """Whether a node has a mesh, drawn with ``material``"""
    geometry = getattr(shape, 'geometry', None)
    if geometry is None:
        return False
    return any(
        getattr(getattr(node, 'appearance', None), 'material', None) is material
        for node in (shape, geometry))


def _dispose_ground(drawable: Any) -> None:
    """Delete the GL objects of the ground meshes a drawable was given"""
    from OpenGLContext.context import getCurrentContext
    if getCurrentContext() is None:
        return                              # reclaimed by the collector instead
    from OpenGLContext.scenegraph.terrain.ground import GroundPatch
    for shape in _drawable_shapes(drawable):
        if isinstance(shape.geometry, GroundPatch):
            shape.geometry.dispose()


def _mark_static(scene: Any) -> None:
    """Say that each mesh of a tile's scene never changes, and that no other node repeats it

    A static mesh may be drawn from a shared pool; a unique one is not read to look for a copy to batch it with,
    which is the work of hashing every array of a tile's meshes the first frame they are drawn. Its bounds are worked out here too. A mesh
    posed by a skeleton or deformed by morph targets is left as it is.
    """
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
    for shape in _drawable_shapes(scene.group):
        geometry = shape.geometry
        if isinstance(geometry, PBRMesh) and geometry.skin_joints is None and not geometry.is_deformable:
            geometry.static = True
            geometry.unique = True
            # from every vertex, and asked for the first frame the shape is drawn: made here instead
            geometry.boundingVolume()


def _texture_nodes(scene: Any) -> Iterator[Any]:
    """The texture nodes of a tile's materials and appearances, each once"""
    seen: set[int] = set()
    for shape in _drawable_shapes(scene.group):
        appearance = getattr(shape, 'appearance', None)
        material = getattr(appearance, 'material', None)
        textures = list((getattr(material, 'textures', None) or {}).values())
        textures.append(getattr(appearance, 'texture', None))
        for texture in textures:
            if texture and id(texture) not in seen:         # an unset field is None or the NULL node, both false
                seen.add(id(texture))
                yield texture


def _decode_images(scene: Any) -> None:
    """Decode the images of a tile's materials now, on the loading thread

    An image is read from its file when it is first used, which is the first frame the tile is drawn.
    """
    seen: set[int] = set()
    for texture in _texture_nodes(scene):
        image = getattr(texture, 'image', None)
        load = getattr(image, 'load', None)
        if callable(load) and id(image) not in seen:
            seen.add(id(image))
            load()


def _mesh_vbos(gpu: Any) -> list[Any]:
    """The distinct vertex/index/instance VBOs a `_MeshGPU` holds."""
    bufs: dict[int, Any] = {}
    for buf in (getattr(gpu, 'idx_vbo', None), getattr(gpu, '_instance_vbo', None)):
        if buf is not None:
            bufs[id(buf)] = buf
    for entry in getattr(gpu, 'attr_layout', None) or ():
        buf = entry[0]
        if buf is not None:
            bufs[id(buf)] = buf
    for buf in (getattr(gpu, 'dyn', None) or {}).values():
        if buf is not None:
            bufs[id(buf)] = buf
    return list(bufs.values())


def _dispose_mesh_gpu(cache: Any, geometry: Any) -> None:
    """Delete the per-context VAO/VBOs cached for `geometry`, then drop the entry.

    The mesh's GL resources hang off the context cache keyed on the node; deleting
    them here (rather than waiting for the node to be collected) is what keeps real
    VRAM in step with the residency budget.
    """
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
    key = PBRMesh._GPU_CACHE_KEY
    gpu = cache.getData(geometry, key=key)
    if gpu is None:
        return
    try:
        gpu.release()          # deletes the VAO(s)
    except Exception:
        pass
    for buf in _mesh_vbos(gpu):
        try:
            buf.delete()       # deletes the GL buffer now, not on GC
        except Exception:
            pass
    holder = cache.getHolder(geometry, key=key)
    if holder is not None:
        holder()               # de-register so the freed GPU handle is never reused


def _dispose_material_textures(material: Any, cache: Any) -> None:
    """Delete the GL textures of a material's texture maps from the context's cache.

    A tile's maps are built from its own images; they are not shared with
    other tiles, so deleting them on eviction frees texture memory without
    disturbing anything still resident. The materials of a
    :class:`~OpenGLContext.loaders.gltf.pool.MaterialPool` are shared, and
    :func:`_make_dispose` does not pass them here.
    """
    from OpenGLContext.render import resources  # noqa: PLC0415 resources are made on a context
    for texture_node in (getattr(material, 'textures', None) or {}).values():
        holder = cache.getHolder(texture_node)
        if holder is None:
            continue
        tex = holder.data
        holder.clear()
        tid = getattr(tex, 'texture', None)
        if not tid:
            continue
        try:
            resources.delete_textures([tid])
        except Exception:
            pass
        tex.texture = 0        # already-freed guard for any later cleanup


_warned_no_context = False


def _warn_no_context_once() -> None:
    global _warned_no_context
    if not _warned_no_context:
        _warned_no_context = True
        log.warning("Tile GL resources cannot be freed deterministically: no GL "
                    "context is current at release; falling back to GC reclamation.")


def _make_dispose(drawable: Any, own_materials: bool = True) -> Callable[[], None]:
    """Build the drawable's `dispose`: delete its GL buffers/textures, once.

    `own_materials` is whether the textures of the drawable's materials belong
    to it. Tiles generated from shared materials leave them to their owner.

    Idempotent (a second call is a no-op) and guarded against there being no current
    context and against resources that were never uploaded or are already freed.
    """
    state = {'done': False}

    def dispose() -> None:
        if state['done']:
            return
        from OpenGLContext.context import getCurrentContext
        context = getCurrentContext()
        cache = getattr(context, 'cache', None)
        if context is None or cache is None:
            _warn_no_context_once()
            return
        state['done'] = True
        seen_materials: set[int] = set()
        for shape in _drawable_shapes(drawable):
            geometry = shape.geometry
            _dispose_mesh_gpu(cache, geometry)
            if not own_materials:
                continue
            for appearance in (getattr(geometry, 'appearance', None),
                               getattr(shape, 'appearance', None)):
                material = getattr(appearance, 'material', None)
                if material is not None and id(material) not in seen_materials and not is_pooled(material):
                    seen_materials.add(id(material))
                    _dispose_material_textures(material, cache)

    return dispose


class GLTileUploader:
    """Mounts parsed tile scenes as drawable scenegraph nodes.

    ``ground`` is the world's own ground shading, when it has one
    (:class:`~OpenGLContext.scenegraph.terrain.ground.GroundShading`): a tile
    that carries ground is then drawn with it, so the ground a bake meshed into
    the tiles has the blend, the control map and the baked light of the
    landscape it is part of. Settable after the uploader is built, and it has to
    be: a world reads its tileset to stand the streamer up and reads it again to
    find the landscape.

    ``own_materials`` is whether releasing a tile deletes the textures of its
    materials. A baked tile's maps come from its own images, so they go with it;
    tiles made from materials the generator shares keep them for the next tile.
    """

    ground: Any = None

    def __init__(self, own_materials: bool = True) -> None:
        self.own_materials = own_materials
        #: The thread the tiles' GL objects are made on, once attached (:meth:`prepare`).
        self.uploads = TileUploads()

    def upload(self, tile: "RuntimeTile",
               payload: "tuple[_Scene, int]") -> "tuple[Any, int]":
        scene, nbytes = payload
        # content_transform, not world_transform: it carries the rotation from the
        # content's own up axis into the tile's Z-up frame as well as the placement.
        m = tile.content_transform
        root = scene.group
        if self.ground is not None:
            from OpenGLContext.scenegraph.terrain.ground import (
                GROUND_MATERIAL,
                mount_ground,
            )
            material = getattr(scene, 'materials', {}).get(GROUND_MATERIAL)
            if material is not None:
                # The parsed nodes belong to every tile and world that names this
                # file, so the ground is mounted on copies of the nodes above it.
                root = copy_above(root, lambda node: _draws_material(node, material))
                # The tile's own transform, not the wrapper's: which layer is on
                # the ground here is read from world XZ. Row-vector, as the wrapper's.
                mount_ground(root, self.ground, material=material, model=m.T)
        from OpenGLContext.context import getCurrentContext
        context = getCurrentContext()
        groups = [part.group for part in getattr(scene, 'scenes', None) or [scene]]
        alone = all([_HOLDERS.hold(group, context) for group in groups])   # a list, so that each is held
        # content_transform is column-vector (M·p); MatrixTransform is row-vector (p·M).
        # The nodes are drawn bare for one tile of the process at a time. Another tile
        # or world holding them draws them through a transform of its own: what is set
        # on a drawable is its uploader's, and the same nodes cannot stand in two places bare.
        drawable: Any
        if alone and np.allclose(m, np.identity(4)):
            drawable = root
        else:
            drawable = MatrixTransform(localMatrix=m.T, children=[root])
        drawable.dispose = self._releaser(groups, context, drawable)
        drawable.shared_scene = scene          # holds the scene, and so its entry in the parse table, while the tile is drawn
        drawable.tile_root = root              # what this tile draws: the scene's group, or its copy with the ground mounted
        return drawable, nbytes

    def prepare(self, tile: "RuntimeTile", drawable: Any) -> "Optional[Future[Any]]":
        """Start making the buffers of a mounted tile's static meshes on the upload thread; the future of that, or None

        The runtime draws the tile when the future is done, with its buffers filled, so the frame it appears in
        makes only its vertex arrays. None where no thread is attached, which leaves the render thread to make
        them on the first draw. A thread that is closed is let go quietly; one that fails is given up, with one
        warning, and the render thread makes the rest.

        The tile's textures stay with the render thread. Stored and mipmapped through the upload thread's context
        they stall the render thread's draw calls, for a second or more at times, where the buffers do not.
        """
        from OpenGLContext.scenegraph.pbrmesh import PBRMesh
        thread = self.uploads.thread
        scene = getattr(drawable, 'shared_scene', None)
        if thread is None or scene is None:
            return None
        root = getattr(drawable, 'tile_root', scene.group)
        job = PBRMesh.prepare_job(
            [shape.geometry for shape in _drawable_shapes(root) if isinstance(shape.geometry, PBRMesh)])
        try:
            future: "Future[Any]" = thread.submit(job)
        except UploadThreadClosed:
            self.uploads.detach()
            return None
        future.add_done_callback(lambda done: self._finished(thread, done))
        return future

    def _finished(self, thread: Any, future: "Future[Any]") -> None:
        """Give up the upload thread, once, if the job that was given it failed"""
        if future.cancelled():
            return
        error = future.exception()
        if error is not None and self.uploads.thread is thread:
            self.uploads.detach()
            log.warning('Tiles will be uploaded on the render thread: the upload thread failed: %s', error)

    def _releaser(self, groups: "list[Any]", context: Any, drawable: Any) -> Callable[[], None]:
        """A drawable's ``dispose``

        The ground meshes are the drawable's own and are deleted with it. A
        parsed scene's GL objects are deleted when the last tile drawn from it
        in ``context`` is released.
        """
        released = {'done': False}

        def dispose() -> None:
            if released['done']:
                return
            released['done'] = True
            _dispose_ground(drawable)
            for group in groups:
                if _HOLDERS.let_go(group, context):
                    _make_dispose(group, self.own_materials)()

        return dispose

    def release(self, drawable: Any) -> None:
        dispose = getattr(drawable, 'dispose', None)
        if dispose is not None:
            dispose()
