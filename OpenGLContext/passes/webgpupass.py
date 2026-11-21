"""The render pass of a ``api='webgpu'`` context.

:class:`WebGPUPass` draws a context's scenegraph through its WebGPU device.  It
takes everything it can from the GL pass's own Python so a scene means the same
here: the camera is the context's view platform, the lights are recorded by
:func:`~OpenGLContext.passes.shaderpass.configure_light_from_node`, a material's
factors are :func:`~OpenGLContext.passes.pbrpass._material_factors`, and the
display settings are :func:`~OpenGLContext.passes.tonemapping.display`.

What it draws: the triangles of every shape whose geometry answers
``meshArrays()``, lit by the engine's directional, point and spot lights and the
headlight over a flat ambient fill, with metallic/roughness materials, a base
colour texture from a PixelTexture, vertex colours, exposure and the tone curve.
Opaque shapes are drawn in scene order and blended ones after them, back to
front.

What it does not draw: backgrounds and fog, lines and points and text, shadows,
image-based light, bloom, transmission, order-independent transparency,
instancing, normal and other material maps, and the overlay UI.  A shape that
needs one of these is drawn without it.
"""
from __future__ import annotations

import logging
import os
import collections
import weakref
from typing import Any, Optional, Union

import numpy as np

from OpenGLContext.passes import tonemapping, webgpuscene
from OpenGLContext.passes.shadersource import SHADER_DIR
from OpenGLContext.renderapi import rhi
from OpenGLContext.passes import webgputext
from OpenGLContext.scenegraph import drawproperties
from OpenGLContext.scenegraph.meshdata import geometry_arrays
from vrml.x3d import binding

log = logging.getLogger(__name__)

__all__ = ['WebGPUPass']

_SHADER: Optional[str] = None


def shader_source() -> str:
    """The WGSL of the lit surface, read once."""
    global _SHADER
    if _SHADER is None:
        with open(os.path.join(SHADER_DIR, 'pbr_lit.wgsl'), encoding='utf-8') as handle:
            _SHADER = handle.read()
    return _SHADER


FRAME_GROUP = (rhi.BindingLayout(0, 'uniform', 'both'),)
OBJECT_GROUP = (
    rhi.BindingLayout(0, 'uniform', 'both', dynamic=True),
    rhi.BindingLayout(1, 'texture', 'fragment'),
    rhi.BindingLayout(2, 'sampler', 'fragment'),
)


class _Mesh:
    """A geometry's vertices on the device, with the arrays they were made from."""

    def __init__(self, device: rhi.Device, arrays: Any, packed: Optional[tuple] = None) -> None:
        self.arrays = arrays
        data, self.vertex_count, self.indices = packed or webgpuscene.vertex_data(arrays)
        self.index_count = 0 if self.indices is None else len(self.indices)
        self.vertices = device.create_buffer(rhi.BufferUsage.VERTEX, data=data)
        self.index_buffer = (None if self.indices is None
                             else device.create_buffer(rhi.BufferUsage.INDEX, data=self.indices))

    def matches(self, arrays: Any) -> bool:
        """Whether ``arrays`` are the ones this was made from: every attribute and every index."""
        held = self.arrays
        if held.attributes.keys() != arrays.attributes.keys():
            return False
        if any(not np.array_equal(held.attributes[k], arrays.attributes[k]) for k in held.attributes):
            return False
        if (held.indices is None) != (arrays.indices is None):
            return False
        return held.indices is None or bool(np.array_equal(held.indices, arrays.indices))


class _TextMode:
    """What a Text node's compile and layout ask of the render pass: the context and the font providers' mode."""

    shader_mode = True

    def __init__(self, context: Any) -> None:
        self.context = context


class _Draw:
    """One shape ready to draw this frame."""

    def __init__(self, mesh: _Mesh, block: bytes, texture: Any, sampler: Any,
                 cull: str, front_face: str, blended: bool, depth: float,
                 background: bool = False, kind: str = 'mesh') -> None:
        #: ``mesh``, ``background``, ``line`` or ``point``.
        self.kind = 'background' if background else kind
        self.background = background
        self.mesh = mesh
        self.block = block
        self.texture = texture
        self.sampler = sampler
        self.cull = cull
        self.front_face = front_face
        self.blended = blended
        self.depth = depth


class WebGPUPass:
    """Draws a frame of a context's scene through its WebGPU device."""

    def __init__(self, context: Any) -> None:
        self.context = context
        self._device: Optional[rhi.Device] = None
        self._pipelines: dict[tuple, rhi.Pipeline] = {}
        self._meshes: 'weakref.WeakKeyDictionary[Any, _Mesh]' = weakref.WeakKeyDictionary()
        self._textures: 'weakref.WeakKeyDictionary[Any, tuple[np.ndarray, rhi.Texture]]' = (
            weakref.WeakKeyDictionary())
        self._skies: 'weakref.WeakKeyDictionary[Any, tuple[np.ndarray, _Mesh]]' = (
            weakref.WeakKeyDictionary())
        #: Line and point vertices on the device, with the bytes they were made from.
        self._streams: 'weakref.WeakKeyDictionary[Any, tuple[bytes, _Mesh]]' = (
            weakref.WeakKeyDictionary())
        self._samplers: dict[str, rhi.Sampler] = {}
        self._white: Optional[rhi.Texture] = None
        self._frame_buffer: Optional[rhi.Buffer] = None
        #: Every draw's object block, one per ``stride`` bytes, in one buffer.
        self._objects: Optional[rhi.Buffer] = None
        self._groups: dict[tuple, rhi.BindGroup] = {}
        self._noted: set[str] = set()
        #: The atlas of drawn lines, and the quads of texts already laid out.
        self._pages: Optional[webgputext.TextPages] = None
        self._layouts: 'collections.OrderedDict[tuple, list[tuple[int, _Mesh]]]' = collections.OrderedDict()
        self._frames = 0
        self._projection = np.identity(4)

    # -- the frame ----------------------------------------------------------
    def __call__(self, context: Any) -> bool:
        system = context.windowsystem
        device = system.device
        if device is not self._device:
            self._forget(device)
        draws, frame_block = self.prepare(context)
        frame = device.begin_frame()
        with frame.render_pass(system.color, system.depth, clear=(0.0, 0.0, 0.0, 1.0)) as encoder:
            self.encode(device, encoder, draws, frame_block)
        device.submit(frame)
        context.presentFrame()
        return True

    def _forget(self, device: rhi.Device) -> None:
        """Drop what was made on another device: a context that was given a new one starts again."""
        self._device = device
        self._pipelines.clear()
        self._meshes = weakref.WeakKeyDictionary()
        self._textures = weakref.WeakKeyDictionary()
        self._skies = weakref.WeakKeyDictionary()
        self._streams = weakref.WeakKeyDictionary()
        self._samplers.clear()
        self._white = None
        self._frame_buffer = None
        self._objects = None
        self._groups.clear()
        self._pages = None
        self._layouts.clear()

    def note(self, key: str, message: str) -> None:
        """Say once that something the scene asks for is not drawn."""
        if key not in self._noted:
            self._noted.add(key)
            log.info(message)

    # -- working out the frame ---------------------------------------------
    def camera(self, context: Any) -> tuple[np.ndarray, np.ndarray]:
        """``(projection, model_view)`` of the context's view platform, row-vector."""
        getter = getattr(context, 'getViewPlatform', None)
        if getter is None:
            width, height = context.windowsystem.drawableSize()
            from OpenGLContext.move import viewplatform

            platform = viewplatform.ViewPlatform(aspect=width / float(height or 1))
        else:
            platform = getter()
        return (np.asarray(platform.viewMatrix(), dtype=np.float64),
                np.asarray(platform.modelMatrix(), dtype=np.float64))

    def prepare(self, context: Any) -> tuple[list[_Draw], bytes]:
        """The draws of this frame, in order, and the frame's uniform block."""
        device = self._device
        assert device is not None
        projection, model_view = self.camera(context)
        self._projection = projection
        self._frames += 1
        scene = context.getSceneGraph()
        nodes = scene.renderedChildren() if scene is not None else context.renderedChildren()
        walked = webgpuscene.walk(nodes)

        shown = tonemapping.display(context, scene)
        ambient = webgpuscene.scene_ambient(context, shown.document)
        lamps = [(node, path, np.dot(np.asarray(path.transformMatrix()), model_view))
                 for node, path in walked.lights][:webgpuscene.MAX_LIGHTS]
        headlight = (webgpuscene.has_headlight(len(lamps), shown.document)
                     and len(lamps) < webgpuscene.MAX_LIGHTS)
        lights = webgpuscene.light_records(lamps, headlight)
        if str(getattr(context.contextDefinition, 'ibl', 'off')) != 'off':
            self.note('ibl', 'image-based light is not drawn on WebGPU; the flat ambient fill stands in')
        fog = webgpuscene.fog_parameters(binding.current_path([p for _n, p in walked.fogs]))
        frame_block = webgpuscene.pack_frame(
            webgpuscene.webgpu_clip(projection), lights, ambient, shown.exposure,
            tonemapping.operator_code(shown.operator),
            tonemapping.color_space_code(shown.color_space) != 0,
            document=shown.document, fog=fog, viewport=context.windowsystem.drawableSize())
        sky = self.sky_draw(device, walked, model_view)

        draws = []
        for shape, path in walked.shapes:
            try:
                made = self.draw_for(device, shape, np.dot(np.asarray(path.transformMatrix()), model_view))
            except Exception:  # noqa: BLE001 one shape's failure must not take the frame with it
                log.exception('the shape %r could not be prepared for WebGPU', shape)
                continue
            if isinstance(made, list):
                draws.extend(made)
            elif made is not None:
                draws.append(made)
        opaque = [d for d in draws if not d.blended]
        blended = sorted((d for d in draws if d.blended), key=lambda d: d.depth)
        return ([sky] if sky is not None else []) + opaque + blended, frame_block

    def sky_draw(self, device: rhi.Device, walked: Any, model_view: np.ndarray) -> Optional[_Draw]:
        """The draw of the bound gradient Background, or None where there is none."""
        path = binding.current_path([p for _n, p in walked.backgrounds])
        if path is None:
            return None
        node = path[-1]
        if not hasattr(node, 'buildSphere'):
            self.note('background:%s' % type(node).__name__,
                      '%s is not drawn on WebGPU; only gradient backgrounds are' % type(node).__name__)
            return None
        if float(getattr(node, 'transparency', 0.0) or 0.0) > 0.0:
            self.note('background:transparent', 'a transparent Background is drawn opaque on WebGPU')
        colours = np.asarray(node.colorSet(), dtype=np.float64)
        held = self._skies.get(node)
        if held is None or not np.array_equal(held[0], colours):
            built = webgpuscene.background_mesh(node)
            if built is None:
                return None
            positions, shades, corners = built
            data = np.concatenate([positions, shades], axis=1).astype(np.float32).tobytes()
            held = self._skies[node] = (colours.copy(), _Mesh(device, None, (data, len(positions), corners)))
        factors = {'base_color': (1.0, 1.0, 1.0), 'emissive': (0.0, 0.0, 0.0), 'metallic': 0.0, 'roughness': 1.0}
        block = webgpuscene.pack_object(
            webgpuscene.without_translation(model_view), factors, 1.0, False, False)
        return _Draw(held[1], block, self.white(device), self.sampler_for(device, None),
                     'none', 'ccw', False, 0.0, background=True)

    def draw_for(self, device: rhi.Device, shape: Any,
                 model_view: np.ndarray) -> Union[_Draw, list[_Draw], None]:
        """The draw for ``shape`` under ``model_view``: a list for text, one for each atlas page; None where it draws nothing."""
        from OpenGLContext.passes import pbrpass

        geometry = shape.geometry
        if hasattr(geometry, 'effectiveFontStyle'):
            return self.text_draws(device, shape, model_view)
        arrays = geometry_arrays(geometry)
        if arrays is None:
            stream = self.stream_draw(device, shape, model_view)
            if stream is not None:
                return stream
            self.note('geometry:%s' % type(geometry).__name__,
                      '%s draws no triangles and is not drawn on WebGPU' % type(geometry).__name__)
            return None
        mesh = self._meshes.get(geometry)
        if mesh is None or not mesh.matches(arrays):
            mesh = self._meshes[geometry] = _Mesh(device, arrays)

        appearance = shape.appearance or None
        factors = pbrpass._material_factors(pbrpass.drawn_material(appearance, geometry))
        opacity = self.opacity(appearance)
        texture_node = getattr(appearance, 'texture', None) if appearance is not None else None
        texels = webgpuscene.texture_texels(texture_node) if texture_node else None
        texture = self.texture_for(device, texture_node, texels) if texels is not None else self.white(device)
        sampler = self.sampler_for(device, texture_node if texels is not None else None)
        block = webgpuscene.pack_object(
            model_view, factors, opacity, texels is not None, 'COLOR_0' in arrays.attributes)
        solid = bool(getattr(geometry, 'solid', True))
        ccw = bool(getattr(geometry, 'ccw', True))
        centre = np.append(np.asarray(arrays.attributes['POSITION'], dtype=np.float64).mean(axis=0), 1.0)
        depth = float((centre @ model_view)[2])
        return _Draw(mesh, block, texture, sampler, 'back' if solid else 'none',
                     'ccw' if ccw else 'cw',
                     blended=opacity < 1.0 or (texels is not None and bool((texels[..., 3] < 255).any())),
                     depth=depth)

    def text_draws(self, device: rhi.Device, shape: Any, model_view: np.ndarray) -> list[_Draw]:
        """A Text node's draws, one for each atlas page its lines are on; none where it has no ink."""
        from OpenGLContext.passes import pbrpass
        from OpenGLContext.scenegraph import layout
        from OpenGLContext.scenegraph.text import pillowfont, pillowtext

        geometry = shape.geometry
        mode = _TextMode(self.context)
        cached = self.context.cache.getData(geometry)
        provider, font, lines = cached or geometry.compile(mode=mode)
        if not (provider and font and lines):
            return []
        if not isinstance(font, pillowfont.PillowTextFont):
            self.note('font:%s' % provider.format,
                      'the %r font is not drawn on WebGPU; only the texture font is' % provider.format)
            return []
        style = geometry.effectiveFontStyle()
        width, height = self.context.windowsystem.drawableSize()
        if getattr(style, 'screen', False):
            model_view = layout.screen_modelview(model_view, self._projection, (width, height))
        if self._pages is None:
            self._pages = webgputext.TextPages(device)
        pages = self._pages
        pages.begin(self._frames)
        em = pillowtext.em_pixels(
            pillowtext.pixels_per_unit(model_view, self._projection, height) * font.size)
        placed = []
        for line, x, y in font.layout(lines, style, mode=mode):
            found = pages.snippet(font.face, line.base, em)
            if found is not None:
                placed.append((found[0], found[1], x, y))
        if not placed:
            return []
        key = (font.size,) + tuple((where, x, y) for where, _box, x, y in placed)
        quads = self._layouts.get(key)
        if quads is None:
            quads = [(page, _Mesh(device, arrays)) for page, arrays in
                     webgputext.layout_quads(placed, font.size, pages.page_size).items()]
            self._layouts[key] = quads
            while len(self._layouts) > webgputext.KEPT_LAYOUTS:
                self._layouts.popitem(last=False)
        else:
            self._layouts.move_to_end(key)
        appearance = shape.appearance or None
        factors = pbrpass._material_factors(pbrpass.drawn_material(appearance, geometry))
        opacity = self.opacity(appearance)
        block = webgpuscene.pack_object(model_view, factors, opacity, True, False)
        depth = float((np.array((0.0, 0.0, 0.0, 1.0)) @ model_view)[2])
        sampler = self.sampler_for(device, None)
        return [_Draw(mesh, block, pages.texture(page), sampler, 'none', 'ccw', True, depth)
                for page, mesh in quads]

    def stream_draw(self, device: rhi.Device, shape: Any, model_view: np.ndarray) -> Optional[_Draw]:
        """The draw of a shape's lines or points, or None where its geometry is neither."""
        geometry = shape.geometry
        solid = webgpuscene.solid_colour(shape)
        if getattr(geometry, '_expand_line_vertices', None) is not None:
            made = webgpuscene.line_vertices(geometry, solid)
            kind = 'line'
            appearance = shape.drawnAppearance
            if made is not None and not drawproperties.line_style(
                    getattr(appearance, 'lineProperties', None)).plain:
                self.note('lines:wide', 'line width and style are not drawn on WebGPU; lines are one pixel')
        elif getattr(geometry, 'hasPointColours', None) is not None:
            made = webgpuscene.point_vertices(geometry, solid)
            kind = 'point'
        else:
            return None
        if made is None:
            return None
        data, count = made
        held = self._streams.get(geometry)
        if held is None or held[0] != data:
            held = self._streams[geometry] = (data, _Mesh(device, None, (data, count, None)))
        if kind == 'line':
            factors = {'base_color': (1.0, 1.0, 1.0), 'emissive': (0.0, 0.0, 0.0),
                       'metallic': 0.0, 'roughness': 1.0}
            block = webgpuscene.pack_object(model_view, factors, 1.0, False, False)
        else:
            size = webgpuscene.point_size_of(geometry, getattr(shape.drawnAppearance, 'pointProperties', None))
            block = webgpuscene.pack_point_object(model_view, size)
        centre = np.append(np.asarray(held[1].vertex_count and np.frombuffer(
            data, np.float32).reshape(-1, 6)[:, :3].mean(axis=0), dtype=np.float64), 1.0)
        return _Draw(held[1], block, self.white(device), self.sampler_for(device, None),
                     'none', 'ccw', False, float((centre @ model_view)[2]), kind=kind)

    @staticmethod
    def opacity(appearance: Any) -> float:
        """1 minus the appearance's material's ``transparency``; opaque where it has none."""
        material = getattr(appearance, 'material', None) if appearance is not None else None
        if material is None or not hasattr(material, 'transparency'):
            return 1.0
        return float(min(max(1.0 - float(material.transparency), 0.0), 1.0))

    def white(self, device: rhi.Device) -> rhi.Texture:
        """The 1x1 white texture an untextured draw binds."""
        if self._white is None:
            self._white = device.create_texture(
                1, 1, 'rgba8unorm', rhi.TextureUsage.SAMPLED | rhi.TextureUsage.COPY_DST)
            self._white.write(np.full((1, 1, 4), 255, dtype=np.uint8))
        return self._white

    def texture_for(self, device: rhi.Device, node: Any, texels: np.ndarray) -> rhi.Texture:
        """``node``'s texture on the device, made again when its texels change."""
        held = self._textures.get(node)
        if held is not None and np.array_equal(held[0], texels):
            return held[1]
        height, width = texels.shape[:2]
        made = device.create_texture(
            width, height, 'rgba8unorm', rhi.TextureUsage.SAMPLED | rhi.TextureUsage.COPY_DST)
        made.write(texels)
        self._textures[node] = (texels.copy(), made)
        return made

    def sampler_for(self, device: rhi.Device, node: Any) -> rhi.Sampler:
        """A linear sampler that repeats where the texture node says it does."""
        repeats = node is None or (bool(getattr(node, 'repeatS', True)) and bool(getattr(node, 'repeatT', True)))
        key = 'repeat' if repeats else 'clamp'
        if key not in self._samplers:
            self._samplers[key] = device.create_sampler(filter='linear', wrap=key)
        return self._samplers[key]

    # -- drawing ------------------------------------------------------------
    def pipeline(self, device: rhi.Device, system: Any, draw: _Draw) -> rhi.Pipeline:
        key = (draw.kind, draw.blended, draw.cull, draw.front_face)
        if key not in self._pipelines:
            from OpenGLContext.windowsystem.webgpu import COLOR_FORMAT, DEPTH_FORMAT

            topology = 'triangle-list'
            depth = rhi.DepthState(write=not draw.blended, compare='less')
            if draw.kind == 'background':
                entries = ('background_vertex', 'background_fragment')
                layouts = (webgpuscene.BACKGROUND_LAYOUT,)
                depth = rhi.DepthState(write=False, compare='always')
            elif draw.kind == 'line':
                entries = ('line_vertex', 'line_fragment')
                layouts = (webgpuscene.BACKGROUND_LAYOUT,)
                topology = 'line-list'
            elif draw.kind == 'point':
                entries = ('point_vertex', 'line_fragment')
                layouts = (webgpuscene.POINT_LAYOUT,)
            else:
                entries = ('vertex_main', 'fragment_main')
                layouts = (webgpuscene.VERTEX_LAYOUT,)
            self._pipelines[key] = device.create_pipeline(rhi.PipelineDescription(
                shader=shader_source(), vertex_entry=entries[0], fragment_entry=entries[1],
                vertex_layouts=layouts,
                bind_groups=(FRAME_GROUP, OBJECT_GROUP),
                topology=topology, cull=draw.cull, front_face=draw.front_face,
                blend=rhi.BlendState.alpha_over() if draw.blended else None,
                depth=depth, color_format=COLOR_FORMAT, depth_format=DEPTH_FORMAT))
        return self._pipelines[key]

    def group_for(self, device: rhi.Device, pipeline: rhi.Pipeline, index: int,
                  key: tuple, entries: list[Any], used: dict[tuple, rhi.BindGroup]) -> rhi.BindGroup:
        """The bind group of ``key``: the one made for an earlier frame where there is one.

        What a frame does not ask for is let go: ``used`` is the next frame's
        table, so a texture that has been replaced is not held by a group.
        """
        group = self._groups.get(key)
        if group is None:
            group = device.create_bind_group(pipeline, index, entries)
        used[key] = group
        return group

    def encode(self, device: rhi.Device, encoder: rhi.RenderPassEncoder,
               draws: list[_Draw], frame_block: bytes) -> None:
        """Record every draw into ``encoder``.

        The draws' object blocks go into one buffer, a block to each
        ``uniform_alignment`` step, in a single write; each draw is given the
        offset of its own block.
        """
        if not draws:
            return
        system = self.context.windowsystem
        stride = -(-webgpuscene.OBJECT_BYTES // device.uniform_alignment) * device.uniform_alignment
        needed = stride * len(draws)
        if self._objects is None or self._objects.size < needed:
            capacity = max(needed, 2 * (self._objects.size if self._objects else 0))
            self._objects = device.create_buffer(rhi.BufferUsage.UNIFORM, size=capacity)
            self._groups.clear()
        blocks = bytearray(needed)
        for index, draw in enumerate(draws):
            blocks[index * stride:index * stride + len(draw.block)] = draw.block
        self._objects.write(bytes(blocks))
        if self._frame_buffer is None:
            self._frame_buffer = device.create_buffer(
                rhi.BufferUsage.UNIFORM, size=webgpuscene.FRAME_BYTES)
            self._groups.clear()
        self._frame_buffer.write(frame_block)

        used: dict[tuple, rhi.BindGroup] = {}
        current: Optional[rhi.Pipeline] = None
        for index, draw in enumerate(draws):
            pipeline = self.pipeline(device, system, draw)
            kind = (draw.kind, draw.blended, draw.cull, draw.front_face)
            if pipeline is not current:
                encoder.set_pipeline(pipeline)
                encoder.set_bind_group(0, self.group_for(
                    device, pipeline, 0, ('frame', kind),
                    [rhi.BufferBinding(0, self._frame_buffer)], used))
                current = pipeline
            encoder.set_bind_group(1, self.group_for(
                device, pipeline, 1, ('object', kind, draw.texture, draw.sampler),
                [rhi.BufferBinding(0, self._objects, size=webgpuscene.OBJECT_BYTES),
                 rhi.TextureBinding(1, draw.texture),
                 rhi.SamplerBinding(2, draw.sampler)], used),
                offsets=(index * stride,))
            encoder.set_vertex_buffer(0, draw.mesh.vertices)
            if draw.kind == 'line':
                encoder.draw(draw.mesh.vertex_count)
            elif draw.kind == 'point':
                encoder.draw(6, draw.mesh.vertex_count)
            else:
                assert draw.mesh.index_buffer is not None
                encoder.set_index_buffer(draw.mesh.index_buffer)
                encoder.draw_indexed(draw.mesh.index_count)
        self._groups = used
