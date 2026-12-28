"""What each shape is drawn with on a device: its mesh, its material's blocks, maps and layers, and the state of its
pipeline.

:class:`DeviceStatics` makes a shape's :class:`~OpenGLContext.passes.device.framedraws.Static` when the shape is first
drawn and keeps it while no field it was made from has been set.  It holds the meshes the statics share and the table of
textures their runs read.
"""

from __future__ import annotations

import time
import hashlib
import operator
import logging
import weakref
from typing import Any, Optional, cast

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import shapestate
from OpenGLContext.passes.device import (
    glassdraws, layerplan, materialextensions, nodedrawers, framescene, jointpalette, statetable,
)
from OpenGLContext.passes.device.framedraws import (BuildBudget, Layers, Mesh, Resources, Static)
from OpenGLContext.passes.device.sharedstate import FrameState
from OpenGLContext.passes.device.texturestage import DeviceTextures, Map, picture_texture
from OpenGLContext.scenegraph.movietexture import MovieTexture
from OpenGLContext.render.device import (
    Device, Sampler, Texture,
)
from OpenGLContext.passes.device import maptables, meshpools, readahead, changewatch
from OpenGLContext.scenegraph import drawproperties, rendermodes, texturemapping
from OpenGLContext.scenegraph.texturelayers import (
    COORD_SET, COORD_VOLUME, KIND_2D, KIND_3D, KIND_CUBE, MAX_LAYERS, texture_layers,
)
from OpenGLContext.scenegraph.physicalmaterial import two_sided
from OpenGLContext.scenegraph.lightmap import lightmap_strength
from OpenGLContext.scenegraph.meshdata import geometry_arrays
from OpenGLContext.scenegraph.meshgeometry import DrawnAs
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.strictfailures import reraise_if_strict
from vrml.x3d import nodes as x3dnodes

log = logging.getLogger(__name__)


#: A shape whose static was made again :data:`RESTLESS_AFTER` times, each within :data:`RESTLESS_WITHIN` frames of the
#: last, has a look that is being animated (a scrolling texture, a pulsing colour).  It is drawn by itself until its
#: static has been left alone for :data:`RESTLESS_FRAMES` frames, since holding it anew makes the runs, the kept walks
#: and what is made from them again each time.
RESTLESS_AFTER = 4


RESTLESS_WITHIN = 8


RESTLESS_FRAMES = 120


STATIC_KEY = 'webgpu.shape'


class DeviceStatics:
    """The statics of a pass's shapes and the meshes they draw, kept from frame to frame on one device."""

    def __init__(self, state: FrameState, textures: DeviceTextures, changes: changewatch.Changes) -> None:
        self.state = state
        self.context = state.context
        self.textures = textures
        self._changes = changes
        self.layers_bound = True
        self.meshes: 'weakref.WeakKeyDictionary[Any, Mesh]' = weakref.WeakKeyDictionary()
        #: The static each shape was last made, which is drawn while the frame's budget defers the shape's rebuild after
        #: a field of it was set.
        self._last_statics: 'weakref.WeakKeyDictionary[Any, Static]' = weakref.WeakKeyDictionary()
        #: The frame each shape's static was last made again in, and how many times in a row it was within
        #: :data:`RESTLESS_WITHIN` frames.
        self._remade: 'weakref.WeakKeyDictionary[Any, tuple[int, int]]' = weakref.WeakKeyDictionary()
        #: The table of textures the static store's draws read their maps from, on a device that has one.
        self.map_table: Optional[maptables.MapTable] = None
        #: Meshes by what they hold (:func:`~OpenGLContext.passes.device.framescene.content_key`), so geometries
        #: with the same triangles draw from one, and the tables of every instance's record the frame uploads.
        self._contents: 'weakref.WeakValueDictionary[tuple, Mesh]' = weakref.WeakValueDictionary()
        #: Arrays of extension maps by the digest of their pictures, held while a draw's resources hold them.
        self._extension_arrays: 'weakref.WeakValueDictionary[tuple, Texture]' = weakref.WeakValueDictionary()
        #: The shared pages of the static meshes, and the frame's indirect records, on a device that makes multi-draws.
        self.pool: Optional[meshpools.DeviceMeshPool] = None
        self.ahead: Optional[readahead.Ahead] = None
        #: How transmissive draws are drawn (resolved once), the backdrop of the target's size,
        #: and the one-texel stand-in for a pass with none.
        self._transmission_mode: Optional[str] = None

    def read_ahead(self, shapes: list, seconds: float) -> None:
        """Have the pictures and triangles of a loading view's ``shapes`` made on worker threads
        (:class:`~OpenGLContext.passes.device.readahead.Ahead`), spending ``seconds`` on asking them what they read."""
        if self.ahead is None:
            self.ahead = readahead.Ahead()
        self.ahead.start(map(operator.itemgetter(0), shapes), self.meshes.__contains__, seconds)

    def stop_reading_ahead(self) -> None:
        if self.ahead is not None:
            self.ahead.close()
            self.ahead = None

    def tabling(self, device: Device) -> bool:
        """Whether the static store's draws read their maps from a table of textures on ``device``."""
        return (device.texture_table_size >= maptables.MAP_TABLE_SIZE + 64 and device.multi_draw
                and renderoptions.env_flag_once('OPENGLCONTEXT_MAP_TABLE', True))

    def run_resources(self, device: Device, static: Static) -> Resources:
        """What the run of the stored ``static`` binds: its own textures and samplers, or on a device with a table of
        textures the shell of its samplers, extension maps and layers, its maps being places of the table.

        A static with extension maps or texture layers, or one the table has no room for, binds its own.  Shapes of one
        shell, whatever their textures, are one run.
        """
        held = static.shell
        resources = static.resources
        assert resources is not None
        if held is not None:
            return held
        if (not self.tabling(device) or resources.layers is not self.textures.no_layers(device)
                or resources.extension[0] is not self.textures.white_array(device)):
            return resources
        if self.map_table is None:
            self.map_table = maptables.MapTable(device, self.textures.white(device))
        row = self.map_table.row_for(resources, resources.textures)
        if row is None:
            return resources
        key = ('shell', *resources.samplers, *resources.extension, *resources.layers.textures,
            *resources.layers.samplers,
               resources.layers.cube, resources.layers.volume)
        shell = self.textures.resources.get(key)
        if shell is None:
            shell = self.textures.resources[key] = Resources((), resources.samplers, resources.extension,
                resources.layers)
            shell.tabled = True
        static.shell = shell
        static.stored_tail = maptables.with_row(static.tail, row)
        return shell

    @staticmethod
    def is_mirror(shape: Any) -> bool:
        """Whether ``shape``'s surface mirrors the scene: its material carries a reflector, or it is water."""
        from OpenGLContext.passes import reflection  # noqa: PLC0415 kept with its use

        return reflection.shape_reflector(shape) is not None

    def static_for(self, device: Device, shape: Any, budget: Optional['BuildBudget'] = None) -> Optional[Static]:
        """What ``shape`` draws with: the one made for an earlier frame while no field it was made from has been set.

        A shape that cannot be built is logged once and answers a static that draws nothing, which a field set on the
        shape clears. With a ``budget`` that is spent, the static the shape had before a field of it was set, and None
        for a shape that has had none: the frame draws the shape as it was, or without it, and the next makes it.
        """
        cache = self.context.cache
        held = cache.getData(shape, STATIC_KEY)
        if held is not None and held.device is device and held.current():
            return cast(Static, held)
        last = self._last_statics.get(shape)
        if last is not None and not (last.device is device and last.mesh is self.meshes.get(getattr(shape, 'geometry',
            None))):
            last = None
        if budget is not None and not budget.allows(last is not None):
            return last
        began = time.perf_counter()
        if budget is not None and self.ahead is not None and not self.ahead.ready(shape,
            budget.patience(last is not None)):
            budget.waited(time.perf_counter() - began, last is not None)
            return last
        try:
            made = self.complete_static(device, shape)
        except Exception:  # noqa: BLE001 one shape's failure must not take the frame with it
            reraise_if_strict()
            log.exception('the shape %r could not be prepared for %s and is left out until a field of it is set',
                shape, device.api)
            made = Static(device, 'none')
        self.note_remade(shape)
        self._last_statics[shape] = made
        holder = changewatch.StaticHolder(shape, made, STATIC_KEY, self._changes, cache)
        shapestate.watch(holder, shape)
        if budget is not None:
            budget.spend(time.perf_counter() - began, last is not None)
        return made

    def complete_static(self, device: Device, shape: Any) -> Static:
        """:meth:`build_static`'s static with what the shape itself says of it: its bounds, its shadows and its place in
        the ray scene."""
        made = self.build_static(device, shape)
        made.volume = self.volume_of(shape)
        made.bounded = made.volume is not None
        state = shapestate.state_of(shape)
        # A PBRMesh's arrays are relative to its origin; a geometry that draws through one answers them with the origin
        # added.
        geometry = shape.geometry
        made.placed = isinstance(geometry, PBRMesh) and geometry.meshOrigin() is not None
        made.casts, made.shadow_only = state.casts, state.shadow_only
        made.rays, made.proxied = state.rays, state.proxied
        # The ray scene holds triangles where their arrays put them, and a skinned mesh's are where its pose puts them.
        made.posed_rays = made.rays and made.skin is not None
        made.rays = made.rays and made.skin is None
        return made

    def note_remade(self, shape: Any) -> None:
        """Count the static of ``shape`` being made again, where it had one; not while a world loads, whose pictures
        arrive one after another."""
        if self.state.loading or shape not in self._last_statics:
            return
        frame, times = self._remade.get(shape, (self.state.frames, 0))
        self._remade[shape] = (self.state.frames, times + 1 if self.state.frames - frame <= RESTLESS_WITHIN else 1)

    def restless(self, shape: Any) -> bool:
        """Whether the look of ``shape`` is being animated (:data:`RESTLESS_AFTER`), so that it is drawn by itself."""
        found = self._remade.get(shape)
        return found is not None and found[1] >= RESTLESS_AFTER and self.state.frames - found[0] < RESTLESS_FRAMES

    def volume_of(self, shape: Any) -> Any:
        """``shape``'s bounding volume where it has one with points, else None."""
        from OpenGLContext.scenegraph import boundingvolume  # noqa: PLC0415 kept with its use

        try:
            volume = shape.boundingVolume(self)
            volume.getPoints()
        except (AttributeError, boundingvolume.UnboundedObject):
            return None
        return volume

    def has_bounds(self, shape: Any) -> bool:
        """Whether ``shape`` has a bounding volume with points, which is what the GL pass asks of each shape before it
        trims its projection."""
        from OpenGLContext.scenegraph import boundingvolume  # noqa: PLC0415 kept with its use

        if hasattr(shape, 'worldSphere'):
            return True     # an emitter always has a reach, and asking its box every frame costs as much as drawing it
        try:
            shape.boundingVolume(self).getPoints()
        except (AttributeError, boundingvolume.UnboundedObject):
            return False
        return True

    def bounds_of(self, shape: Any) -> Any:
        """``shape``'s bounding volume, or None for a shape with none."""
        from OpenGLContext.scenegraph import boundingvolume  # noqa: PLC0415 kept with its use

        try:
            return shape.boundingVolume(self)
        except (AttributeError, boundingvolume.UnboundedObject):
            return None

    def mesh_pool(self, device: Device) -> meshpools.DeviceMeshPool:
        """The pages of ``device`` that pooled meshes are on, made with the first."""
        if self.pool is None:
            self.pool = meshpools.DeviceMeshPool(device)
        return self.pool

    def build_static(self, device: Device, shape: Any) -> Static:
        geometry = shape.geometry
        if hasattr(geometry, 'effectiveFontStyle'):
            return Static(device, 'text')
        if nodedrawers.drawer_class(geometry) is not None:
            return Static(device, 'node')
        # A mesh whose vertices are written in place: its arrays are the ones the last upload was made from.
        written = None if not isinstance(geometry, PBRMesh) or geometry.is_static else geometry.deform_version
        ready = readahead.take_triangles(geometry)
        if written is not None:
            ready = None        # packed from the vertices the mesh had before they were written
        arrays = geometry_arrays(geometry) if ready is None else ready.arrays
        if arrays is None:
            built = self.stream_static(device, shape)
            if built is not None:
                return built
            self.state.note('geometry:%s' % type(geometry).__name__,
                      '%s draws no triangles and is not drawn on a render device' % type(geometry).__name__)
            return Static(device, 'none')
        mesh = self.meshes.get(geometry)
        if mesh is not None and written is not None and mesh.written != written:
            mesh = None
        fog = statetable.fog_depths_of(geometry)
        estimate = not isinstance(geometry, PBRMesh)
        pools = device.multi_draw and isinstance(geometry, PBRMesh) and geometry.is_static
        skin = jointpalette.skin_vertex_data(geometry) if jointpalette.is_skinned(geometry) else None
        if mesh is None or not mesh.matches(arrays, fog, estimate, skin):
            if fog is not None:
                # Fog depths belong to the geometry, so its mesh is not shared with one that has the same triangles.
                mesh = self.meshes[geometry] = Mesh(device, arrays, skin=skin, fog=fog, estimate=estimate)
            else:
                # Figures of one build have the same triangles, joints and weights, and share one mesh.
                content = None if written is not None and skin is None else framescene.content_key(geometry, arrays)
                if content is None and skin is None and pools:
                    mesh = self.meshes[geometry] = Mesh.in_pool(device, self.mesh_pool(device), arrays, ready)
                elif content is None and skin is not None and device.multi_draw:
                    # A skinned mesh's vertices are those of its rest pose for as long as it lives, so it is on a page
                    # of skinned meshes, which the static store draws figures from in runs.
                    mesh = self.meshes[geometry] = Mesh.in_pool(device, self.mesh_pool(device), arrays, None,
                        skin=skin, estimate=estimate)
                elif content is None and ready is not None:
                    mesh = self.meshes[geometry] = Mesh.of(device, ready)
                elif content is None:
                    mesh = self.meshes[geometry] = Mesh(device, arrays, skin=skin, estimate=estimate)
                else:
                    key = (content, estimate, None if skin is None else jointpalette.skin_digest(skin))
                    shared = self._contents.get(key)
                    if shared is None and skin is not None and device.multi_draw:
                        shared = self._contents[key] = Mesh.in_pool(device, self.mesh_pool(device), arrays, None,
                            skin=skin, estimate=estimate)
                    elif shared is None and skin is None and pools:
                        # The shapes of equal triangles draw from the one range of a page, and those that differ from
                        # ranges of the same pages.
                        shared = self._contents[key] = Mesh.in_pool(device, self.mesh_pool(device), arrays, ready)
                    elif shared is None:
                        shared = self._contents[key] = Mesh(device, arrays, skin=skin, estimate=estimate)
                    mesh = self.meshes[geometry] = shared
            mesh.written = written
        appearance = shape.appearance or None
        static = self.mesh_static(device, shape, mesh, arrays, back=False)
        static.mirror = self.is_mirror(shape)
        if (static.group_key is not None and not (static.blended or static.glass or static.scatters or static.mirror
            or static.fog_depths)
                and static.card is None and not hasattr(shape, 'instancePlacements')
                    and not getattr(shape, 'shadowOnly', False)):
            static.crowd_key = static.group_key
        if static.transmissive:
            static.captured = self.mesh_static(device, shape, mesh, arrays, back=False, transmission='off')
        if two_sided(appearance) and not getattr(geometry, 'solid', True):
            # The front faces with the material, then the back faces with the back material, each culling the other.
            static.back = self.mesh_static(device, shape, mesh, arrays, back=True)
            if static.back.transmissive:
                static.back.captured = self.mesh_static(device, shape, mesh, arrays, back=True, transmission='off')
            static.pictures.extend(static.back.pictures)
            static.generated.extend(static.back.generated)
        return static

    def mesh_static(self, device: Device, shape: Any, mesh: Mesh, arrays: Any, back: bool,
                    transmission: Optional[str] = None) -> Static:
        """The static of a shape's triangles drawn with the material of its front faces, or of its back faces where
        ``back``.

        ``transmission`` is the mode its glass is drawn under, the definition's where it is None.
        """
        from OpenGLContext.passes import pbrpass

        geometry = shape.geometry
        static = Static(device, 'mesh')
        static.mesh = mesh
        if isinstance(geometry, PBRMesh) and not geometry.is_static:
            static.deformed = (geometry, geometry.deform_version)
        appearance = shape.appearance or None
        material = pbrpass.drawn_material(appearance, geometry, back)
        factors = readahead.factors_of(material)
        # A geometry node whose desktop draw lights it by terms of its own says which.
        own_factors = getattr(geometry, 'drawnFactors', None)
        if own_factors is not None:
            factors = own_factors(factors, arrays.attributes)
        opacity = self.opacity(appearance)
        maps = self.map_textures(device, material, static)
        mapping = texturemapping.texture_mapping(appearance, geometry)
        layers, extension = self.extension_maps(device, material, static)
        chain = texture_layers(appearance, geometry, back)
        plan, held_layers = self.layer_resources(device, chain, static, arrays, geometry)
        static.resources = self.textures.resources_for(device, maps, extension, held_layers)
        alpha_mode, cutoff = pbrpass.appearance_alpha(appearance)
        routed = glassdraws.route(self.transmission_of(material), transmission or self.transmission_mode(),
            alpha_mode == 'BLEND')
        static.transmissive = self.transmission_of(material) > 0.0 and (transmission
            or self.transmission_mode()) != 'off'
        if routed.opacity is not None:
            opacity = routed.opacity
        # A shape with a back material draws a side at a time, each culling the other.
        sides = two_sided(appearance) and not getattr(geometry, 'solid', True)
        solid = bool(getattr(geometry, 'solid', True))
        static.cull = 'front' if back else ('back' if solid or sides else 'none')
        static.front_face = 'ccw'  # whatever the node's ccw says, which its arrays follow (scenegraph.meshdata)
        fill = drawproperties.fill_style(getattr(appearance, 'fillProperties', None))
        static.mapping = framescene.mapping_bytes(
            mapping, glassdraws.glass_bytes(factors, routed.transmission),
            materialextensions.pack_extension(factors, layers, fill,
                materialextensions.wire_winding(static.cull, static.front_face)),
            plan.block)
        mask = framescene.map_bits(channel for channel, found in maps.items() if found is not None)
        reads_more = chain is not None and any(
            kind and (layer.coordinate == COORD_VOLUME or (layer.coordinate == COORD_SET and layer.set == 1))
            for layer, kind in zip(chain.layers, plan.kinds))
        static.extras = framescene.wants_extras(mask, mapping, materialextensions.wants_tangents(factors, layers),
            reads_more)
        if mesh.skin_data is not None:
            # A posed vertex turns its tangent too, so the second buffer is always bound; the draw reads the palette.
            static.skin, static.extras = geometry, True
        if mesh.fog is not None:
            # The fog depths are in the second buffer.
            static.fog_depths, static.extras = True, True
        lightmap = lightmap_strength(material)
        if maps.get('lightmap') and getattr((getattr(material, 'textures', None) or {}).get('lightmap'), 'directional',
            False):
            mask |= framescene.LIGHTMAP_DIRECTIONAL
        static.tail = framescene.object_tail(
            factors, opacity, mask, 'COLOR_0' in arrays.attributes, lightmap,
            alpha_cutoff=cutoff if alpha_mode == 'MASK' else 0.0)
        static.cutout = alpha_mode == 'MASK'
        static.discards = static.cutout or not (fill is None or fill.filled)
        static.blended = routed.blended
        static.glass = routed.glass
        static.scatters = bool(int(factors['flags']) & pbrpass.VOLUME_SCATTER_BIT)
        static.weighted = bool(shape.drawsWeighted())
        if getattr(geometry, 'waveStyle', None):
            static.wave = geometry
        atlas = maps.get('baseColor') or maps.get('emissive')
        static.card = statetable.card_row(material, atlas.width if atlas is not None and atlas.width else 1)
        # Glass that blends draws alone, in the order of its origins; so does water, which each draw moves by a wave of
        # its own.  Shapes of one skinned mesh are in one pose, so they group.
        static.group_key = None if (routed.glass and routed.blended) or sides or static.wave is not None else (
            static.mesh, static.resources, static.mapping, static.extras, static.cull, static.front_face)
        self.with_modes(static, appearance, shape)
        return static

    def with_modes(self, static: Static, appearance: Any, shape: Any) -> None:
        """Give ``static`` the blending and depth state of ``appearance``'s BlendMode and DepthMode.

        A BlendMode makes the shape blended.  A shape with either is drawn by itself; one that stands for placements
        keeps them as the one instanced draw of its own.
        """
        static.modes = rendermodes.device_modes(appearance)
        if static.modes is None:
            return
        static.blended = static.blended or static.modes[0] is not None
        if not hasattr(shape, 'instancePlacements'):
            static.group_key = None
        depth = getattr(appearance, 'depthMode', None)
        if depth and rendermodes.depth_state(depth).near_far != (0.0, 1.0):
            self.state.note('modes:depthRange', 'DepthMode.depthRange is not drawn on a render device or Vulkan')

    def transmission_mode(self) -> str:
        """How transmissive draws are drawn: ``full``, ``blend`` or ``off``, as
        :func:`~OpenGLContext.passes.transmission.resolve_mode` chooses for the definition's ``transmission``.

        ``auto`` is ``full`` on a hardware adapter and ``blend`` on a software one.  The answer is
        kept for the life of the device, as the GL pass keeps its own.
        """
        if self._transmission_mode is None:
            from OpenGLContext.passes import transmission  # noqa: PLC0415 the GL pass's module imports GL

            device = self.state.device
            assert device is not None
            renderer = device.description + (' software' if device.software else '')
            self._transmission_mode = transmission.resolve_mode(
                renderer, requested=renderoptions.option_choice(self.context, 'transmission'))
        return self._transmission_mode

    @staticmethod
    def transmission_of(material: Any) -> float:
        """The transmission factor of a PhysicalMaterial, 0 for any other material."""
        from OpenGLContext.scenegraph.physicalmaterial import (  # noqa: PLC0415 kept with its use
            ChannelMaterial, source_of,
        )

        source = source_of(material)
        if not isinstance(source, ChannelMaterial):
            return 0.0
        return float(getattr(source, 'transmission', 0.0) or 0.0)

    def map_textures(self, device: Device, material: Any, static: Static) -> dict[str, Optional[Map]]:
        """For each of the material's maps, its device texture, its sampler and its texels; None where it has no map.

        A map whose node has no pixels (an image still loading, a texture that is not a picture) is left
        out as GL leaves it out.  The pictures the textures were made from go to ``static``, which is made
        again when one changes.
        """
        held = getattr(material, 'textures', None) or {}
        found: dict[str, Optional[Map]] = {}
        for channel in framescene.MAP_CHANNELS:
            node = held.get(channel)
            movie = isinstance(node, MovieTexture)
            picture = self.textures.movie_of(device, node, static) if movie else self.textures.picture_of(device,
                node) if node else None
            if picture is not None:
                texture, state, width = picture
                found[channel] = Map(texture, self.textures.sampler_for(device, state), width)
                if not movie:
                    static.pictures.append((node, getattr(node, 'image', None)))
            elif isinstance(node, x3dnodes.RenderedTexture):
                target = self.textures.generated_target(device, node, static)
                state = framescene.sampler_state(node, target.size)
                found[channel] = Map(target.texture, self.textures.sampler_for(device,
                    self.textures.depth_sampler(state) if target.depth_map else state))
            else:
                found[channel] = None
                if node and not movie:
                    # A picture that comes to a node that has none is found when the node's ``image`` is no longer what
                    # it was.
                    static.pictures.append((node, getattr(node, 'image', None)))
        return found

    def layer_resources(self, device: Device, table: Any, static: Static, arrays: Any, geometry: Any
                        ) -> tuple[layerplan.LayerPlan, Layers]:
        """The layer fields and the textures of the chain ``table``
        (:func:`~OpenGLContext.scenegraph.texturelayers.texture_layers`).

        Each 2D layer has the texture and sampler of its own place in the chain, the first cube map layer a
        cube and the first 3D layer a volume, each read with the sampler of the layer's place.  A layer whose
        texture has no pixels yet is left out.  What the textures were made from goes to ``static``, which is
        made again when it changes.
        """
        generator = getattr(geometry, 'texGen', None)
        if not self.layers_bound:
            table = None
        if table is None or not table.layers:
            return layerplan.plan_layers(None, (), generator=generator), self.textures.no_layers(device)
        blank = self.textures.no_layers(device)
        textures, samplers = list(blank.textures), list(blank.samplers)
        cube, volume = blank.cube, blank.volume
        present = []
        for index, layer in enumerate(table.layers[:MAX_LAYERS]):
            node = layer.texture
            made = False
            if layer.kind == KIND_2D:
                movie = isinstance(node, MovieTexture)
                picture = self.textures.movie_of(device, node, static) if movie else self.textures.picture_of(device,
                    node)
                if picture is not None:
                    textures[index], state, _width = picture
                    samplers[index] = self.textures.sampler_for(device, state)
                    if not movie:
                        static.pictures.append((node, getattr(node, 'image', None)))
                    made = True
                elif isinstance(node, x3dnodes.RenderedTexture):
                    target = self.textures.generated_target(device, node, static)
                    textures[index] = target.texture
                    state = framescene.sampler_state(node, target.size)
                    samplers[index] = self.textures.sampler_for(device, self.textures.depth_sampler(state)
                        if target.depth_map else state)
                    made = True
            elif layer.kind == KIND_CUBE and cube is blank.cube and isinstance(node, x3dnodes.GeneratedCubeMapTexture):
                target = self.textures.generated_target(device, node, static)
                cube = target.color
                samplers[index] = self.textures.sampler_for(device,
                    framescene.sampler_state(node, (target.size, target.size)))
                made = True
            elif layer.kind == KIND_CUBE and cube is blank.cube:
                faces = node.faceImages() if hasattr(node, 'faceImages') else None
                if hasattr(node, 'faceImages'):
                    static.sources.append((node.faceImages, faces))
                if faces is not None:
                    state = framescene.sampler_state(node, faces[0].shape[:2])
                    cube = self.textures.cube_texture(device, node, faces, state.mips)
                    samplers[index] = self.textures.sampler_for(device, state)
                    made = True
            elif layer.kind == KIND_3D and volume is blank.volume:
                data = node.volumeData() if hasattr(node, 'volumeData') else None
                if hasattr(node, 'volumeData'):
                    static.sources.append((node.volumeData, data))
                if data is not None:
                    depth, height, width = data.shape[:3]
                    state = framescene.sampler_state(node, (width, height, depth))
                    volume = self.textures.volume_texture(device, node, data)
                    samplers[index] = self.textures.sampler_for(device, state._replace(mips=False))
                    made = True
            present.append(made)
        positions = arrays.attributes['POSITION'] if table.needs_box else None
        bounds = layerplan.bounds_of(positions) if positions is not None else ((0.0,) * 3, (1.0,) * 3)
        plan = layerplan.plan_layers(table, present, bounds, generator)
        return plan, Layers(tuple(textures), tuple(samplers), cube, volume)

    def extension_maps(self, device: Device, material: Any, static: Static
                       ) -> tuple[dict[str, int], Optional[tuple[Texture, Sampler]]]:
        """The layers of a material's extension maps, and the array and sampler that hold them.

        The array has a layer for each map the material has among
        :data:`~OpenGLContext.passes.device.materialextensions.EXTENSION_CHANNELS`, all resampled to the largest, with
        every mip level; the sampler is the first map's, so the maps of one material share their filters and
        edge rules.  Both are None where the material has no such map.  A map whose node has no pixels is left out.
        """
        from OpenGLContext.passes import pbrpass  # noqa: PLC0415 kept with its use

        held = getattr(material, 'textures', None) or {}
        found: dict[str, tuple[Any, np.ndarray]] = {}
        for channel in materialextensions.EXTENSION_CHANNELS:
            node = held.get(channel)
            texels = framescene.texture_texels(node) if node else None
            if texels is not None:
                found[channel] = (node, texels)
                static.pictures.append((node, getattr(node, 'image', None)))
        # The GL pass reads a retroreflection or multiscatter colour map through the sampler of a map it shares it with,
        # and so reads it only where the material has no map for that sampler.
        for guest, host in pbrpass.PBR_SHARED_CHANNELS.items():
            if guest in found and host in found:
                del found[guest]
        if not found:
            return {}, None
        layers = materialextensions.extension_layers(list(found))
        first = next(iter(found.values()))[0]
        pictures = materialextensions.extension_images({channel: texels for channel, (_, texels) in found.items()})
        key = tuple((channel, texels.shape, hashlib.blake2b(texels.tobytes(), digest_size=16).digest())
                    for channel, (_, texels) in found.items())
        held_array = self._extension_arrays.get(key)
        if held_array is None:
            made = picture_texture(device, pictures, True, layers=len(pictures))
            held_array = self._extension_arrays[key] = made
        state = framescene.sampler_state(first, tuple(pictures[0].shape[1::-1]))
        return layers, (held_array, self.textures.sampler_for(device, state))

    def stream_static(self, device: Device, shape: Any) -> Optional[Static]:
        """The static of a shape's lines or points, or None where its geometry is neither.

        The lines and points of a ``PBRMesh`` are lit (:meth:`mesh_stream_static`); an X3D line set or point set, and a
        node drawn as one (``DrawnAs``: a ``LineSet``, a ``NurbsCurve``, the arcs of Geometry2D), is drawn in its own
        colours.
        """
        geometry = shape.geometry
        if isinstance(geometry, PBRMesh):
            return self.mesh_stream_static(device, shape)
        if isinstance(geometry, DrawnAs):
            geometry = geometry.drawn()
        solid = framescene.solid_colour(shape)
        if getattr(geometry, '_expand_line_vertices', None) is not None:
            made = framescene.line_vertices(geometry, solid)
            kind = 'line'
            appearance = shape.drawnAppearance
            if made is not None and not drawproperties.line_style(
                    getattr(appearance, 'lineProperties', None)).plain:
                self.state.note(
                    'lines:wide', 'line width and style are not drawn on a render device; lines are one pixel'
                )
        elif getattr(geometry, 'hasPointColours', None) is not None:
            made = framescene.point_vertices(geometry, solid)
            kind = 'point'
        else:
            return None
        if made is None:
            return Static(device, 'none')
        data, count = made
        static = Static(device, kind)
        static.mesh = Mesh(device, None, (data, count, None))
        if kind == 'line':
            factors = {'base_color': (1.0, 1.0, 1.0), 'emissive': (0.0, 0.0, 0.0),
                       'metallic': 0.0, 'roughness': 1.0}
            static.tail = framescene.object_tail(factors, 1.0, False, False)
        else:
            static.tail = framescene.point_tail(framescene.point_size_of(geometry,
                getattr(shape.drawnAppearance, 'pointProperties', None)))
        self.with_modes(static, shape.drawnAppearance, shape)
        return static

    def mesh_stream_static(self, device: Device, shape: Any) -> Optional[Static]:
        """The static of a ``PBRMesh``'s lines or points (glTF's primitive modes), None for a mesh that has none.

        They are shaded as the mesh's triangles are, with its material, its maps and the light that reaches them; glass
        is drawn opaque.  A point is a square of the size its ``PointProperties`` gives, or
        :data:`~OpenGLContext.scenegraph.drawproperties.MESH_POINT_SIZE`.
        """
        found = framescene.mesh_stream_arrays(shape.geometry)
        if found is None:
            return None
        kind, arrays = found
        mesh = Mesh(device, arrays, estimate=False)
        mesh.shaded_stream = True
        static = self.mesh_static(device, shape, mesh, arrays, back=False, transmission='off')
        static.kind = kind
        static.cull = 'none'
        static.group_key = None
        if kind == 'point':
            size = drawproperties.point_size(getattr(shape.drawnAppearance, 'pointProperties', None),
                drawproperties.MESH_POINT_SIZE)
            assert static.mapping is not None
            static.mapping = framescene.with_point_size(static.mapping, size)
            static.square_tail = framescene.point_tail(size)
        return static

    @staticmethod
    def opacity(appearance: Any) -> float:
        """1 minus the appearance's material's ``transparency``; opaque where it has none."""
        material = getattr(appearance, 'material', None) if appearance is not None else None
        if material is None or not hasattr(material, 'transparency'):
            return 1.0
        return float(min(max(1.0 - float(material.transparency), 0.0), 1.0))
