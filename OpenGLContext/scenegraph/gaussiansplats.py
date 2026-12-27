"""X3D's GaussianSplats: 3D Gaussians drawn as sorted, blended screen-space quads

ISO/IEC 19775-1 4.1, component GaussianSplats; the field semantics and the
colour formula are KHR_gaussian_splatting's, which a glTF primitive with that
extension loads into the same node (:mod:`OpenGLContext.loaders.gltf.splats`).
The facts followed are in ``specs/gaussian-splats.md``.

A splat set is drawn in the transparent pass with the rest of the blended
geometry: one instanced draw of four vertices per splat. The vertex stage
(``gaussian_splat.vert``) projects each splat's covariance to the screen and
spans its 3-sigma ellipse; the fragment stage applies the Gaussian falloff and
writes premultiplied colour, blended back to front. The arithmetic is
:mod:`OpenGLContext.scenegraph.splatmath`'s.

Costs, for N splats:

- The fields are packed once per change (:class:`~splatmath.SplatSet`) and
  uploaded as two buffer textures: 48 bytes a splat, and 8 to 96 bytes of
  half-float coefficients for degree 0 to 3.
- The order is a 16-bit radix sort of the splats' distances from the camera
  (eye depths under an orthographic view), linear in N (about 15 ms for a
  million splats here), and an upload of 4 bytes a splat. It is made again
  only when the camera has moved more than :data:`SORT_TOLERANCE` times its
  distance from the splats' box, or the splats change; turning the camera
  where it stands keeps it (:class:`~splatmath.DepthOrder`). Each context
  keeps :data:`ORDER_SLOTS` orders, so several views or a mirror's camera
  each find their own rather than sorting each other's away.
- A shadow map's draw keeps only the cores and depth-tests them, so it uses
  the splats in their own order and sorts nothing.
- A still frame uploads and sorts nothing.

The node's other fields: ``visible`` false draws nothing; ``castShadow``
draws the splats' cores (where opacity reaches one half) into the shadow
maps; ``pointerEvents`` false leaves the splats out of picking, and true
makes their cores pickable, with the picked point on the core;
``bboxSize``/``bboxCenter`` replace the computed bounds where given.

See ``docs/x3d.rst#x3d-gaussian-splats``.
"""
from __future__ import annotations

import itertools
import logging
import math
from collections.abc import Sequence
from typing import Any, Optional

import numpy as np
from pydispatch import dispatcher
from vrml.vrml97 import nodetypes
from vrml.x3d import nodes as x3d

from OpenGLContext import contextresources
from OpenGLContext.passes import tonemapping
from OpenGLContext.render import blocks, programs, resources, uniforms
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import BlendFactor, BlendState, FrontFace, PrimitiveTopology
from OpenGLContext.render.state import BLEND_ALPHA, ColorMask
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import BufferHint, BufferUsage, TextureFormat, TextureKind, VertexFormat
from OpenGLContext.scenegraph import boundingvolume, splatmath
from OpenGLContext.scenegraph.instancedgl import load_program
from OpenGLContext.render import draws

log = logging.getLogger(__name__)

__all__ = ['GaussianSplats', 'HARMONIC_FIELDS', 'ORDER_SLOTS', 'SEND_AT', 'SORT_TOLERANCE',
           'from_arrays']

#: The coefficient fields, degree 0 first, as X3D names them.
HARMONIC_FIELDS = tuple(
    'sphericalHarmonicsDegree%dCoef%d' % (degree, coefficient)
    for degree, count in enumerate(splatmath.SH_COEFFICIENTS)
    for coefficient in range(count))

#: The fields a splat set is packed from.
DATA_FIELDS = ('positions', 'orientations', 'scales', 'opacities') + HARMONIC_FIELDS

#: How far the camera may move before the splats are sorted again, as a
#: fraction of its distance from their box: about the angle in radians the
#: move turns the direction to the nearest splat by. Below it the order drawn
#: is the last one sorted.
SORT_TOLERANCE = math.radians(0.25)

#: Orders kept per context, each for whichever view last used it.
ORDER_SLOTS = 4

#: Attribute location of the per-instance splat index in gaussian_splat.vert.
_SPLAT_INDEX = 0

#: A draw of at least this many splats is sent to the GPU as soon as it is issued: it keeps the GPU busy for longer
#: than the CPU takes to finish the frame, which the driver would otherwise hold back until the frame ends.
SEND_AT = 4096

#: Draws of splats a frame may make before the block's ring starts over.
_RING_RECORDS = 16

#: The texture unit each sampler of the program reads.
_SAMPLER_UNITS = {'uGeometry': 0, 'uHarmonics': 1}

#: The object-id attachment of the picking framebuffer
#: (OpenGLContext.passes._flat.OBJECT_ID_ATTACHMENT).
_ID_ATTACHMENT = 1


def _first(entry: Any) -> tuple[Any]:
    return (entry[0],)


def _delete_object(held: Any) -> None:
    held.delete()


def _entries(table: contextresources.ContextNames, node: Any) -> dict[Any, Any]:
    """``node``'s entries of ``table`` for the current context; a node that cannot hold them is a ``RuntimeError``."""
    found = table.entries(node)
    if found is None:
        raise RuntimeError('%s cannot hold GL names' % (type(node).__name__,))
    return found


#: Each node's buffers per context: 'geometry' and 'harmonics' as (buffer,
#: generation, splat count), each order slot as (name, DepthOrder, when it
#: was last drawn by :data:`_CLOCK`), and 'unordered' as (buffer, splat count).
_BUFFERS = contextresources.ContextNames('_splat_buffers', _delete_object, _first, shared=True)
#: Each node's texel-buffer textures per context, by the buffer they read.
_TEXTURES = contextresources.ContextNames('_splat_textures', _delete_object, shared=True)
#: Each node's vertex arrays per context, by order slot or 'unordered', as (vertex array,).
_ARRAYS = contextresources.ContextNames('_splat_arrays', _delete_object, _first)
#: The program per context, as (name, uniform locations, texel limit).
_PROGRAMS = contextresources.ContextNames('_splat_programs', programs.delete_program, _first, shared=True)


#: Ticks once per ordered draw: which order slot was drawn longest ago.
_CLOCK = itertools.count(1)


#: Premultiplied alpha: the splat's colour already carries its opacity.
PREMULTIPLIED = BlendState.same(BlendFactor.ONE, BlendFactor.ONE_MINUS_SRC_ALPHA)

class _Programs:
    """What :data:`_PROGRAMS` hangs each context's program on"""


_PROGRAM_OWNER = _Programs()


class GaussianSplats(nodetypes.Rendering, x3d.GaussianSplats):
    """X3D's GaussianSplats, drawn with the transparent geometry

    An application sets :attr:`drawn` false to leave the node undrawn.
    :attr:`failed` is set where the draw could not be made, after which the
    node draws nothing and the failure has been logged once.
    """

    #: Whether the node draws; false leaves it undrawn.
    drawn: bool = True
    #: Whether making or issuing the draw failed; the node then draws nothing.
    failed: bool = False

    def __init__(self, *args: Any, **named: Any) -> None:
        super().__init__(*args, **named)
        self._generation = 0
        self._packed: Optional[splatmath.SplatSet] = None
        self._warned: set[str] = set()
        cls = type(self)
        for name in DATA_FIELDS:
            dispatcher.connect(self._onDataChange, signal=('set', getattr(cls, name)),
                               sender=self)

    def _onDataChange(self, value: Any = None) -> None:
        self._generation += 1
        self._packed = None

    @property
    def generation(self) -> int:
        """A count bumped whenever a field the splats are packed from is set"""
        return self._generation

    @property
    def pickable(self) -> bool:
        """Whether a pick reaches the splats: ``pointerEvents``"""
        return bool(self.pointerEvents)

    def splats(self) -> splatmath.SplatSet:
        """The fields, packed: made on first use and again after a field is set"""
        packed = self._packed
        if packed is None:
            packed = self._packed = splatmath.SplatSet.from_fields(
                self.positions, self.orientations, self.scales, self.opacities,
                [getattr(self, name) for name in HARMONIC_FIELDS])
            self._report(packed)
        return packed

    def _report(self, packed: splatmath.SplatSet) -> None:
        """Warn, once per kind, of fields that left splats out"""
        found = []
        if packed.short:
            found.append('short fields (%s) give %d of %d splats' % (
                ', '.join('%s %d' % item for item in sorted(packed.short.items())),
                packed.count + packed.dropped, len(self.positions)))
        if packed.dropped:
            found.append('%d splats with values that are not finite are left out'
                         % packed.dropped)
        for message in found:
            kind = message.split(' ')[0]
            if kind not in self._warned:
                self._warned.add(kind)
                log.warning('GaussianSplats %s: %s', self.DEF or '', message)

    # ------------------------------------------------------------------
    # What the pass asks of a renderable
    # ------------------------------------------------------------------

    def drawsNothing(self) -> bool:
        """Whether nothing is drawn: not ``visible``, switched off, or no splats"""
        return (not self.visible or not self.drawn or self.failed
                or not self.splats().count)

    def sortKey(self, mode: Any, matrix: Any) -> tuple[Any, ...]:
        """Transparent, sorted with the other blended geometry by its origin"""
        return (True, [], 0.0, None)

    def boundingVolume(self, mode: Any = None) -> Any:
        """``bboxSize``/``bboxCenter`` where given, else every splat's 3-sigma box"""
        current = boundingvolume.getCachedVolume(self)
        if current is not None:
            return current
        size = np.asarray(self.bboxSize, np.float64)
        volume: Any
        if np.all(size >= 0.0):
            volume = boundingvolume.AABoundingBox(
                size=tuple(float(value) for value in size),
                center=tuple(float(value) for value in self.bboxCenter))
        else:
            extent = self.splats().bounds()
            if extent is None:
                volume = boundingvolume.BoundingVolume()
            else:
                low, high = extent
                volume = boundingvolume.AABoundingBox(
                    size=tuple(float(value) for value in high - low),
                    center=tuple(float(value) for value in (low + high) * 0.5))
        return boundingvolume.cacheVolume(
            self, volume, [(self, name) for name in DATA_FIELDS + ('bboxSize', 'bboxCenter')])

    def Render(self, mode: Any = None) -> int:
        """The shadow pass's draw: the cores, into the depth map; nothing otherwise"""
        if getattr(mode, 'shadow_pass', False) and self.castShadow:
            self._guarded(mode, shadow=True)
        return 1

    def RenderTransparent(self, mode: Any = None) -> int:
        """The splats, back to front, blended over what is drawn"""
        if getattr(mode, 'visible', True) and not getattr(mode, 'shadow_pass', False):
            self._guarded(mode, shadow=False)
        return 1

    # ------------------------------------------------------------------
    # The draw
    # ------------------------------------------------------------------

    def _guarded(self, mode: Any, shadow: bool) -> None:
        """Draw, and switch the node off at its first failure, reported once"""
        if not self.drawn or self.failed:
            return
        try:
            self._draw(mode, shadow)
        except Exception as err:
            self.failed = True
            log.error('GaussianSplats %s not drawn: %s', self.DEF or '', err, exc_info=err)

    def _program(self) -> tuple[int, int]:
        """This context's program and its texel limit"""
        held = _PROGRAMS.entries(_PROGRAM_OWNER)
        if held is None:
            raise RuntimeError('no GL context is current')
        found = held.get('program')
        if found is None:
            program = load_program('gaussian_splat.vert', 'gaussian_splat.frag')
            uniforms.set_sampler_units(program, _SAMPLER_UNITS)
            limit = RenderCapabilities.detect().limit('max_texture_buffer_size')
            if limit is None:
                raise RuntimeError('this context reports no texel buffer size')
            found = held['program'] = (program, limit)
        return found

    def _upload(self, packed: splatmath.SplatSet, limit: int) -> tuple[int, int]:
        """Upload the packed splats where this context's copy is older; (count, texels)"""
        buffers = _entries(_BUFFERS, self)
        textures = _entries(_TEXTURES, self)
        generation = self._generation
        held = buffers.get('geometry')
        harmonic_texels = packed.harmonic_texels
        count = min(packed.count, limit // 3, limit // max(harmonic_texels, 1))
        if count < packed.count and 'limit' not in self._warned:
            self._warned.add('limit')
            log.warning('GaussianSplats %s: %d splats; this driver holds %d',
                        self.DEF or '', packed.count, count)
        if held is not None and held[1] == generation:
            return held[2], harmonic_texels
        for key, rows, layout in (
                ('geometry', packed.geometry_rows()[:count], TextureFormat.RGBA32_FLOAT),
                ('harmonics', packed.harmonic_rows()[:count].astype(np.float16), TextureFormat.RGBA16_FLOAT)):
            entry = buffers.get(key)
            buffer = resources.create_buffer(BufferUsage.TEXEL) if entry is None else entry[0]
            buffer.replace(np.ascontiguousarray(rows) if len(rows) else np.zeros(4, rows.dtype))
            buffers[key] = (buffer, generation, count)
            texture = textures.get(key)
            if texture is None:
                texture = textures[key] = resources.new_texture(TextureKind.TEXEL_BUFFER)
            texture.attach_buffer(buffer, layout)
            texture.unbind()
        return count, harmonic_texels

    def _ordered(self, packed: splatmath.SplatSet, modelview: Any, perspective: bool,
                 count: int) -> Any:
        """The vertex array whose order is back to front for `modelview`

        The slot whose order is still good for this view, or else the one used
        longest ago, sorted again.
        """
        buffers = _entries(_BUFFERS, self)
        slots = [buffers.get(('order', slot)) for slot in range(ORDER_SLOTS)]
        generation = (self._generation, count)
        held = next(((slot, entry) for slot, entry in enumerate(slots)
                     if entry is not None and entry[1].holds(modelview, generation, perspective)),
                    None)
        if held is not None:
            chosen, (buffer, keeper, _drawn) = held
        else:
            chosen = min(range(ORDER_SLOTS),
                         key=lambda slot: -1 if (entry := slots[slot]) is None else entry[2])
            entry = slots[chosen]
            if entry is None:
                buffer = resources.create_buffer(BufferUsage.VERTEX, hint=BufferHint.DYNAMIC)
                keeper = splatmath.DepthOrder(SORT_TOLERANCE)
            else:
                buffer, keeper, _drawn = entry
            order, _sorted = keeper.update(packed.centres[:count], modelview, generation,
                                           perspective)
            self._fill_order(buffer, order)
        buffers[('order', chosen)] = (buffer, keeper, next(_CLOCK))
        return self._array(chosen, buffer)

    def _unordered(self, count: int) -> Any:
        """The vertex array drawing the splats in their own order, for a depth-tested draw"""
        buffers = _entries(_BUFFERS, self)
        entry = buffers.get('unordered')
        if entry is None or entry[1] != count:
            buffer = (resources.create_buffer(BufferUsage.VERTEX, hint=BufferHint.DYNAMIC)
                      if entry is None else entry[0])
            self._fill_order(buffer, np.arange(count, dtype=np.uint32))
            buffers['unordered'] = (buffer, count)
        return self._array('unordered', buffers['unordered'][0])

    @staticmethod
    def _fill_order(buffer: Any, order: np.ndarray) -> None:
        """Upload `order` into `buffer`"""
        buffer.replace(order if len(order) else np.zeros(1, np.uint32))

    def _array(self, key: Any, buffer: Any) -> Any:
        """The vertex array reading splat indices from `buffer`, made on first use"""
        arrays = _entries(_ARRAYS, self)
        if key not in arrays:
            vao = resources.create_vertex_array()
            vao.attribute(_SPLAT_INDEX, buffer, VertexFormat.UINT32, 4, 0, divisor=1)
            vao.unbind()
            arrays[key] = (vao,)
        return arrays[key][0]

    def _draw(self, mode: Any, shadow: bool) -> None:
        packed = self.splats()
        if not packed.count:
            return
        program, limit = self._program()
        count, harmonic_texels = self._upload(packed, limit)
        modelview = np.asarray(mode.matrix, np.float64)
        projection = np.asarray(mode.projection, np.float64)
        shader = getattr(mode, 'shader_program', None)
        previous = mode.current_program() if hasattr(mode, 'current_program') else 0
        programs.use_program(program)
        if shadow:
            # A depth map's draw keeps the cores and depth-tests them, which
            # writes the same map in any order. The map's size is whichever
            # the pass bound: the cascades', a spot light's or a cube face's.
            vao = self._unordered(count)
            viewport = tuple(float(value) for value in render_state.viewport()[2:4])
        else:
            vao = self._ordered(packed, modelview, bool(projection[3, 3] == 0.0), count)
            viewport = tuple(float(value) for value in mode.viewport[2:4])
        block = uniforms.shared_blocks().state(blocks.SPLAT, _RING_RECORDS)
        block.set('uModelView', modelview)
        block.set('uProjection', projection)
        block.set('uTurn', splatmath.turn_of(modelview[:3, :3].T).T)
        block.set('uViewport', viewport)
        block.set('uDegree', packed.degree)
        block.set('uHarmonicTexels', harmonic_texels)
        block.set('uLinearColour', int(self.colorSpace == 'LIN_REC709_DISPLAY'))
        block.set('uHdrOutput', int(bool(getattr(shader, 'hdr_output', False))))
        block.set('uObjectId', int(getattr(shader, '_current_object_id', 0)))
        tonemapping.commit_display(tonemapping.frame_display(mode))
        textures = _entries(_TEXTURES, self)
        # Unit 0 last, which leaves it the active unit.
        textures['harmonics'].bind(1)
        textures['geometry'].bind(0)
        from OpenGLContext.passes.instancing import set_cull_state  # noqa: PLC0415 passes import scenegraph
        set_cull_state(mode, False, FrontFace.CCW)
        vao.bind()
        try:
            if shadow:
                block.set('uShadeColour', 0)
                block.commit()
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_STRIP, 4, 0, count)
            else:
                self._drawBlended(mode, block, count)
        finally:
            vao.unbind()
            textures['harmonics'].unbind(1)
            textures['geometry'].unbind(0)
            programs.use_program(previous)

    def _drawBlended(self, mode: Any, block: uniforms.BlockState, count: int) -> None:
        """The colour draw, and in a picking frame the cores' id draw after it

        The transparent phase's blend factors and depth mask are put back
        afterwards, for the blended shapes drawn after this one.
        """
        shader = getattr(mode, 'shader_program', None)
        picking = bool(getattr(shader, '_pick_active', False)) and self.pickable
        pipeline = render_state.cache()
        pipeline.set_depth_test(True)
        pipeline.set_depth_write(False)
        pipeline.set_blend(PREMULTIPLIED)
        if picking:
            from OpenGLContext.passes._flat import disable_object_id_blend  # noqa: PLC0415 passes import scenegraph
            disable_object_id_blend()
            pipeline.set_color_mask(ColorMask.NONE, _ID_ATTACHMENT)
        try:
            block.set('uShadeColour', 1)
            block.commit()
            draws.draw_arrays(PrimitiveTopology.TRIANGLE_STRIP, 4, 0, count)
            if count >= SEND_AT:
                resources.flush()
            if picking:
                pipeline.set_color_mask(ColorMask.ALL, _ID_ATTACHMENT)
                pipeline.set_color_mask(ColorMask.NONE, 0)
                pipeline.set_depth_write(True)
                block.set('uShadeColour', 0)
                block.commit()
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_STRIP, 4, 0, count)
        finally:
            if picking:
                pipeline.set_color_mask(ColorMask.ALL, 0)
                pipeline.set_color_mask(ColorMask.ALL, _ID_ATTACHMENT)
            pipeline.set_depth_write(False)
            pipeline.set_blend(BLEND_ALPHA)


def from_arrays(positions: Any, rotations: Any, scales: Any, opacities: Any,
                harmonics: Sequence[Any], color_space: str = 'SRGB_REC709_DISPLAY',
                **fields: Any) -> GaussianSplats:
    """A GaussianSplats node of per-splat arrays: KHR_gaussian_splatting's attributes

    `harmonics` are the coefficient arrays in order, degree 0 first.
    `color_space` is the node's ``colorSpace`` value; `fields` set others.
    """
    named = dict(positions=np.asarray(positions, np.float32).reshape(-1, 3),
                 orientations=np.asarray(rotations, np.float32).reshape(-1, 4),
                 scales=np.asarray(scales, np.float32).reshape(-1, 3),
                 opacities=np.asarray(opacities, np.float32).ravel(),
                 colorSpace=color_space)
    for name, values in zip(HARMONIC_FIELDS, harmonics):
        named[name] = np.asarray(values, np.float32).reshape(-1, 3)
    named.update(fields)
    return GaussianSplats(**named)
