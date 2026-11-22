"""What makes ground *ground*, and the meshes drawn with it.

A landscape's surface is a blend of detail materials -- grass, forest floor,
rock, dirt -- placed over it by a control map and lit by a sun and a canopy
worked out once when the world was built. None of that is a property of the mesh
it is drawn on. :class:`GroundShading` holds it, once for a world; a
:class:`GroundPatch` is one mesh drawn with it.

Two meshes are drawn that way. A world that carries its landscape as a *field*
draws one of them, over the whole square, built from the height field
(:class:`~OpenGLContext.scenegraph.terrain.splat.SplatTerrain`). A world that
carries its ground in its *tiles* draws one per tile, meshed and detailed when
the world was baked and refined by the streamer as the camera comes in -- so the
close-up ground is geometry somebody made rather than a coarse surface dressed
up at draw time. The shading is the same in both, which is what makes the two
grounds one ground.

The blend is read from world XZ, so a patch is told where the world put it: a
tile is placed by the tileset's own transform, where a field sits at the origin.
"""
from collections.abc import Callable
from typing import Any, Optional

import numpy as np
from PIL import Image
from vrml.vrml97 import basenodes as vnodes

from OpenGLContext.passes import tonemapping
from OpenGLContext.render import blocks, programs, resources, uniforms
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import (
    BufferUsage, FilterMode, MipmapMode, SamplerDescription, TextureFormat, TextureKind, VertexFormat, WrapMode,
)
from OpenGLContext.scenegraph import boundingvolume
from OpenGLContext.scenegraph.instancedgl import (
    ViewPrograms,
    delete_gl,
    frame_fog,
    GLLayer,
    load_program,
    texture_rgba,
    upload_fog,
)
from OpenGLContext.scenegraph.vertexsemantics import LOC_NORMAL, LOC_POSITION
from OpenGLContext.scenegraph.walk import reachable
from OpenGLContext.render import draws
from OpenGLContext.render.device import IndexFormat, PrimitiveTopology

__all__ = ['GroundShading', 'GroundPatch', 'mount_ground', 'GROUND_MATERIAL']

#: What a baked ground primitive's material is called. A bake that means *this
#: surface is ground* says it here, because a material name is what survives
#: being written to glTF and read back -- and because it is a fact about the
#: surface rather than about the file it arrived in.
GROUND_MATERIAL = 'ground'

#: Which way the sunlight travels, from the sun down to the ground: a direction
#: with a negative y. The same figure the landscape's own shadows were baked
#: from.
DEFAULT_SUN = (-0.5, -0.72, -0.48)

# Detail-material tiling: DETAIL_SCALE repeats per world unit (crisp close-up),
# MACRO_SCALE a second, larger tiling mixed in to break the visible repeat.
DETAIL_SCALE = 0.35
MACRO_SCALE = 0.043
NORMAL_STRENGTH = 1.1

# Atmosphere. Kept in step with the vegetation nodes' lighting so the ground and
# the plants on it read under one sun: a warm key light, a hemispheric sky/ground
# ambient split. The fog is the scene's own, or the engine's aerial haze where the
# scene binds none (``instancedgl.DEFAULT_FOG``).
SUN_COLOR = (1.3, 1.22, 1.05)
SKY_COLOR = (0.42, 0.52, 0.66)
GROUND_AMBIENT = (0.18, 0.17, 0.15)

#: The texture unit each sampler of the ground's program reads.
SAMPLER_UNITS = {'layerColor': 0, 'layerNormal': 1, 'layerRough': 2, 'controlMap': 3, 'sunShadow': 4}

#: Patches a frame may draw before the block's ring starts over.
RING_RECORDS = 256


class GroundShading(GLLayer):
    """The materials a world's ground is made of, and the light baked into it.

    :param extent: how wide the world's square is, in metres. The control map
        and the baked light cover it, and both are read from world XZ.
    :param layers: up to four detail material names, blended by the control
        map's RGBA channels.
    :param control: the control map -- a path, an open image, or the bytes of
        one.
    :param shading: how much of the sun reaches each cell of the ground, as a
        grid over the same square. What a landscape's own relief and its canopy
        did to the light, worked out once (see
        :attr:`~OpenGLContext.scenegraph.terrain.splat.SplatTerrain.shading`).
    :param sun: which way the sunlight travels, for the direct term -- three
        numbers, in any form :func:`numpy.asarray` reads, pointing down from the
        sun (see :data:`DEFAULT_SUN`).
    :param material_fn: ``material_fn(name, res)`` resolving a layer's texture
        paths; defaults to the cc0/ambientCG fetcher.

    One of these serves a whole world: the program, the layer textures, the
    control map and the baked light are built once and every patch drawn with it
    shares them. The uniforms that are the same for every patch are set when
    each form of the program is made; a patch sends only its placement and the
    view. Build it on the GL thread, or leave it to the first draw.
    """

    def __init__(self, extent: float, layers: "list[str]", control: Any,
                 shading: Any,
                 sun: Any = DEFAULT_SUN,
                 material_fn: "Optional[Callable[..., dict[str, Any]]]" = None
                 ) -> None:
        self.extent = float(extent)
        self.layers = list(layers)
        self.control = control
        self.shading = shading
        if material_fn is None:
            from OpenGLContext.loaders import cc0
            material_fn = cc0.material
        self.material_fn = material_fn
        direction = np.asarray(sun, 'd')
        self.sun = direction / np.linalg.norm(direction)
        self._gl: Any = None

    @property
    def world_min(self) -> "tuple[float, float]":
        """The corner of the square the control map covers, in world XZ."""
        return (-self.extent / 2.0, -self.extent / 2.0)

    @property
    def world_size(self) -> "tuple[float, float]":
        """How far that square reaches, in world XZ."""
        return (self.extent, self.extent)

    def _init_gl(self) -> None:
        """Compile the program and upload the textures. GL thread."""
        prog = load_program('terrain_splat.vert', 'terrain_splat.frag')
        tex = dict(col=_array_texture('color', self.layers, self.material_fn),
                   nrm=_array_texture('normal', self.layers, self.material_fn),
                   rgh=_array_texture('roughness', self.layers, self.material_fn),
                   ctl=texture_rgba(self.control, clamp=True, mipmap=False),
                   sun=_shadow_texture(self.shading))
        uniforms.set_sampler_units(prog, SAMPLER_UNITS)
        views = ViewPrograms('terrain_splat.vert', 'terrain_splat.frag', prog,
                             setup=lambda program: uniforms.set_sampler_units(program, SAMPLER_UNITS))
        block = uniforms.BlockState(blocks.GROUND, records=RING_RECORDS)
        self._constants(block)
        self._gl = dict(prog=prog, tex=tex, views=views, block=block)

    def _constants(self, block: uniforms.BlockState) -> None:
        """Write what every patch shares into the values of ``block``."""
        block.set('numLayers', len(self.layers))
        block.set('worldMin', self.world_min)
        block.set('worldSize', self.world_size)
        block.set('detailScale', DETAIL_SCALE)
        block.set('macroScale', MACRO_SCALE)
        block.set('normalStrength', NORMAL_STRENGTH)
        block.set('sunColor', SUN_COLOR)
        block.set('skyColor', SKY_COLOR)
        block.set('groundAmbient', GROUND_AMBIENT)

    def ready(self) -> bool:
        """Whether the ground can be drawn, building its GL objects if need be."""
        return self.ensure_gl()

    def begin(self, mode: Any, model: Any) -> "Optional[int]":
        """Bind the program, the textures and everything but the geometry.

        ``model`` is where the world put the mesh about to be drawn, as a 4x4
        in the scenegraph's row-vector form (``mode.matrix``'s, translation in
        the last row): the blend is read from world XZ, and a tile is placed by
        the tileset's transform. Answers the program that was bound, for :meth:`end`, or
        None where the program for a shared draw of several views would not
        compile and nothing should be drawn.
        """
        g = self._gl
        program = g['views'].for_mode(mode)
        if program is None:
            return None
        previous = mode.current_program() if hasattr(mode, 'current_program') else 0
        programs.use_program(program)
        tonemapping.commit_display(tonemapping.frame_display(mode))
        ViewPrograms.apply_views(mode)
        upload_fog(frame_fog(mode))
        block = g['block']
        block.set('uModel', model)
        block.set('uModelView', mode.matrix)
        block.set('uProjection', mode.projection)
        # The normal matrix is the plain modelview upper-3x3, correct while that
        # block is orthonormal (rotation only). Ground carries no scale, so no
        # inverse-transpose is needed; a scaled transform would skew normals.
        block.set('uNormalMatrix', np.asarray(mode.matrix)[:3, :3])
        # The light's direction of travel in eye space; the shader lights by
        # its reverse, the direction to the sun.
        light = np.asarray(mode.matrix)[:3, :3].T @ self.sun
        light /= np.linalg.norm(light)
        block.set('sunDirEye', light)
        block.commit()
        tex = g['tex']
        # Unit 0 last, which leaves it the active unit.
        for unit, name in reversed(tuple(enumerate(('col', 'nrm', 'rgh', 'ctl', 'sun')))):
            tex[name].bind(unit)
        render_state.cache().set_depth_test(True)
        # Back-face cull the ground; through the pass's cull memo so the next
        # mesh re-issues its own winding, with no glGet of live state. Seen in a
        # mirror the winding turns over, as it does for every other mesh.
        from OpenGLContext.passes.instancing import set_cull_state
        from OpenGLContext.scenegraph.winding import front_face
        set_cull_state(mode, True, front_face(True, getattr(mode, 'matrix', None),
                                              bool(getattr(mode, 'mirroredDraw', False))))
        return int(previous)

    def end(self, previous: int) -> None:
        """Put back the program the pass had bound."""
        programs.use_program(previous)

    def dispose(self) -> None:
        """Free the program and the textures. GL thread."""
        g = self._gl
        if not g:
            return
        g['block'].release()
        delete_gl(textures=list(g['tex'].values()), programs=list(g['views'].programs()))
        self._gl = None


def layer_images(kind: str, layers: "list[str]", material_fn: "Callable[..., dict[str, Any]]",
                 size: int = 1024) -> "list[np.ndarray]":
    """The ``kind`` (color/normal/roughness) picture of each layer, as ``(size, size, 4)`` uint8 arrays.

    ``material_fn(name, res)`` returns a dict with at least a ``color`` path and
    optionally ``normal``/``roughness`` paths (the ambientCG/cc0 material API)."""
    images = []
    for name in layers:
        m = material_fn(name, "1K")
        p = m.get(kind) or m["color"]
        im = Image.open(p).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        images.append(np.asarray(im))
    return images


def _array_texture(kind: str, layers: "list[str]",
                   material_fn: "Callable[..., dict[str, Any]]",
                   size: int = 1024) -> Any:
    """A 2D array texture of ``kind`` (color/normal/roughness) for each layer (:func:`layer_images`)."""
    texture = resources.new_texture(TextureKind.TEXTURE_2D_ARRAY)
    texture.specify(size, size, TextureFormat.RGBA8_UNORM, None, depth=len(layers))
    for i, image in enumerate(layer_images(kind, layers, material_fn, size)):
        texture.write(image, layer=i)
    texture.generate_mipmaps()
    texture.set_sampling(SamplerDescription(FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.LINEAR))
    return texture


def shading_texels(shading: Any) -> np.ndarray:
    """The baked light as ``(rows, columns)`` uint8, 255 where the sun reaches the ground."""
    # Eight bits a texel, written as bytes: ES takes an R8 texture from bytes
    # only, and the driver's float to byte conversion is this rounding.
    return np.ascontiguousarray(
        np.rint(np.clip(np.asarray(shading, np.float32), 0.0, 1.0) * 255.0), np.uint8)


def _shadow_texture(shading: Any) -> Any:
    """The baked light as a single-channel texture over the world's square."""
    lit = shading_texels(shading)
    found = resources.new_texture()
    found.specify(lit.shape[1], lit.shape[0], TextureFormat.R8_UNORM, lit[..., None])
    found.set_sampling(SamplerDescription(
        FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE, WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    return found


class GroundPatch(vnodes.PointSet, GLLayer):
    """One mesh drawn as ground.

    :param shading: the world's :class:`GroundShading`, shared with every other
        patch of the same ground.
    :param vertices: ``(V, 6)`` float32 rows of position and normal, which is
        what :meth:`~OpenGLContext.scenegraph.terrain.heightfield.HeightField.mesh`
        produces and what a baked tile's ground primitive is read into.
    :param indices: the triangles, as a flat array of uint32.
    :param model: where the world puts this mesh, as a 4x4 in the scenegraph's
        row-vector form: a point ``p`` is at ``[*p, 1] @ model``, translation in
        the last row, as ``MatrixTransform.localMatrix`` holds it. A tile is
        placed by the tileset's transform; a field sits at the origin.

    Subclasses ``PointSet`` only to inherit the scenegraph render hook: it draws
    an indexed triangle mesh through the ground's program, not points. One draw
    serves every view of a shared draw that sees it.
    """

    #: One draw serves every view that sees the patch.
    multiviewShared = True

    def __init__(self, shading: GroundShading, vertices: Any, indices: Any,
                 model: Any = None) -> None:
        super(GroundPatch, self).__init__()
        self.shading = shading
        self.vertices = np.ascontiguousarray(
            np.asarray(vertices, np.float32).reshape(-1, 6))
        self.indices = np.ascontiguousarray(
            np.asarray(indices, np.uint32).ravel())
        self.model = np.eye(4, dtype='d') if model is None \
            else np.asarray(model, dtype='d')
        self._gl: Any = None

    def _init_gl(self) -> None:
        """Upload this patch's own vertex array. GL thread."""
        vao = resources.create_vertex_array()
        vb = resources.create_buffer(BufferUsage.VERTEX, data=self.vertices)
        ib = resources.create_buffer(BufferUsage.INDEX, data=self.indices)
        vao.set_index_buffer(ib)
        # The ground's program and the shadow pass's depth-only program read
        # the position and the normal from the same locations, so one vertex
        # array serves both -- and the ground is the largest mesh in a world.
        vao.attribute(LOC_POSITION, vb, VertexFormat.FLOAT32X3, 24, 0)
        vao.attribute(LOC_NORMAL, vb, VertexFormat.FLOAT32X3, 24, 12)
        vao.unbind()
        self._gl = dict(vao=vao, vb=vb, ib=ib, count=len(self.indices))

    def render(self, mode: Any = None, **named: Any) -> int:
        """Draw the patch, or hand its geometry to the shadow pass."""
        if not len(self.indices):
            return 1
        if getattr(mode, 'shadow_pass', False):
            return self.render_depth(mode)
        if not getattr(mode, 'visible', True):
            return 1
        if not self.ensure_gl() or not self.shading.ready():
            return 1
        from OpenGLContext.multiview.strategy import draw_elements
        previous = self.shading.begin(mode, self.model)
        if previous is None:
            return 1
        self._gl['vao'].bind()
        draw_elements(mode, PrimitiveTopology.TRIANGLE_LIST.mode, self._gl['count'], IndexFormat.UINT32.component_type, None)
        resources.unbind_vertex_array()
        self.shading.end(previous)
        return 1

    def render_depth(self, mode: Any) -> int:
        """Write the ground's depth for a shadow map.

        **The ground casts.** A hill shades the valley behind it, a cutting
        shades its own floor, and the rock over a bore is what keeps the sun out
        of it -- none of which happens for ground that only receives. The baked
        light this ground carries shades *itself*; it says nothing to anything
        standing on it or running through it.

        The shadow pass has bound its own depth program and set its matrices, so
        all this does is hand over the geometry.

        The ground's own program and textures are built here too, though this
        draw uses neither: what a world pays for its ground is then paid once,
        in the first pass that asks for any of it, rather than split across two.
        """
        if not self.ensure_gl() or not self.shading.ready():
            return 1
        self._gl['vao'].bind()
        draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, self._gl['count'])
        resources.unbind_vertex_array()
        return 1

    def dispose(self) -> None:
        """Free this patch's GL objects. The shading is shared and is not one."""
        g = self._gl
        if not g:
            return
        delete_gl(vaos=[g['vao']], buffers=[g['vb'], g['ib']])
        self._gl = None

    def boundingVolume(self, mode: Any) -> "boundingvolume.AABoundingBox":
        if not len(self.vertices):
            return boundingvolume.AABoundingBox(size=(0, 0, 0), center=(0, 0, 0))
        low = self.vertices[:, :3].min(axis=0)
        high = self.vertices[:, :3].max(axis=0)
        return boundingvolume.AABoundingBox(
            size=tuple(float(v) for v in (high - low)),
            center=tuple(float(v) for v in (low + high) / 2.0))


def mount_ground(root: Any, shading: GroundShading, material: Any,
                 model: Any = None) -> int:
    """Draw every primitive of ``material`` under ``root`` as ground.

    What a bake puts in a tile is an ordinary glTF primitive whose material is
    named :data:`GROUND_MATERIAL`; what draws it is the world's own
    :class:`GroundShading`, shared with every other tile and with the field the
    world is collided against. So the mesh is what the bake made -- meshed at the
    level's own spacing, detailed and cut when the world was built -- and the
    renderer adds nothing to it at draw time.

    ``material`` is that material as the loaded document indexes it,
    ``scene.materials.get(GROUND_MATERIAL)``: glTF keeps material names in a
    namespace of their own, so the name a bake meant is looked up there rather
    than read off a DEF, which yields to the names a scene's nodes have taken.
    None -- a tile that carries no ground -- mounts nothing.

    ``model`` is where the world puts this subtree, which is the tile's own
    transform, in the row-vector form :class:`GroundPatch` takes: the blend is
    read from world XZ.

    A primitive with no normals is left as it was. Ground is shaded from its own
    normals, and one that arrives without them is not ground this can draw.

    :returns: how many primitives were mounted.
    """
    if material is None:
        return 0
    swapped = 0
    for shape in _shapes(root):
        mesh = shape.geometry
        own = getattr(getattr(mesh, 'appearance', None), 'material', None)
        if own is not material and getattr(shape.appearance, 'material', None) is not material:
            continue
        positions = getattr(mesh, 'positions', None)
        normals = getattr(mesh, 'normals', None)
        if positions is None or normals is None or not len(normals):
            continue
        vertices = np.concatenate(
            [np.asarray(positions, np.float32).reshape(-1, 3),
             np.asarray(normals, np.float32).reshape(-1, 3)], axis=1)
        indices = getattr(mesh, 'indices', None)
        if indices is None or not len(indices):
            indices = np.arange(len(vertices), dtype=np.uint32)
        shape.geometry = GroundPatch(shading, vertices, indices, model=model)
        swapped += 1
    return swapped


def _shapes(root: Any) -> "list[Any]":
    """Every node with geometry under this one, depth first and cycle safe."""
    return [node for node in reachable(root)
            if getattr(node, 'geometry', None) is not None]
