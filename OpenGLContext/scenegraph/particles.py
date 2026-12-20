"""Particles: an emitter node, and one instanced draw per system.

A particle system is a **simulation with a renderer bolted on**, and keeping
those two apart is most of the design. The simulation (the pool, where
particles start, what moves them, how they look over a life) is
:mod:`~OpenGLContext.scenegraph.particlesim`, which uses no GL. This module
draws it:

:class:`ParticleRenderer`
    The GL for one system: a program, the quad every particle reuses, and an
    instance buffer, drawn in one ``glDrawArraysInstanced`` as sprites, quads,
    lines or points (:class:`ParticleLook`).
:class:`ParticleEmitter`
    A scenegraph node holding a pool, the shape of what comes out of it, and a
    renderer.

**What varies per particle is state; what is shared is a curve.**  A particle
carries a position, a velocity, an age, a base size, a rotation, one random
number and, where the system has a colour ramp, a colour.  Its size over its
life, and the two ends of its colour, are the system's, evaluated in the shader
from the normalised age, so changing an effect's colour costs a uniform rather
than a rewrite of the pool.

The pool keeps its living particles **packed at the front** of its arrays, so
the live set is always ``[0:live]`` and the GPU upload is one contiguous slice.
That is what makes a thousand particles one ``glBufferSubData`` and one
``glDrawArraysInstanced``.

Particles are unlit: a particle effect is light and smoke, not a surface. A
blended system draws in the transparent pass with depth writes off; an opaque
one (X3D's, where nothing is translucent) draws with the opaque geometry and
writes depth. Neither enters a shadow map.
"""

from __future__ import annotations

from OpenGLContext.passes.drawingsize import output_viewport, pixel_scale
from OpenGLContext.render import immediate
import inspect
import io
import logging
import math
import operator
import types
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np
from PIL import Image
from OpenGLContext.loaders.resolver import decode_data_uri
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import BlendState, FrontFace, PrimitiveTopology
from OpenGLContext.render.state import BLEND_ADDITIVE, BLEND_ALPHA
from pydispatch import dispatcher
from vrml import field, node
from vrml.vrml97 import nodetypes

from OpenGLContext.passes import frameblocks
from OpenGLContext.render import blocks, programs, resources, uniforms
from OpenGLContext.render.device import BufferUsage, VertexFormat
from OpenGLContext.events import systemtime
from OpenGLContext.scenegraph import boundingvolume
from OpenGLContext.render import draws
from OpenGLContext.scenegraph.instancedgl import (
    GLLayer, InstanceBuffer, delete_gl, load_program, texture_rgba,
)
from OpenGLContext.scenegraph.particlesim import (
    INSTANCE_COLOR, INSTANCE_FLOATS, INSTANCE_FRAME, INSTANCE_LIFE, INSTANCE_POSITION,
    INSTANCE_RANDOM, INSTANCE_ROTATION, INSTANCE_SIZE, INSTANCE_VELOCITY,
    MAX_STEP, MIN_LIFETIME, ColorRamp, Emission, ParticleModel, ParticlePool,
    StepClock, cone_directions_rows, launch,
)

__all__ = [
    'BLEND_MODES', 'SHAPES', 'MAX_FRAMES', 'ParticleLook', 'ParticleRenderer',
    'ParticleEmitter', 'ParticlePool', 'PRESETS', 'preset', 'ramp_colors',
    'FAR_INTERVAL', 'FAR_PIXELS', 'NO_RAMP', 'cone_directions_rows', 'StepThrottle', 'screen_radius',
    'MAX_STEP', 'MIN_LIFETIME', 'INSTANCE_POSITION', 'INSTANCE_SIZE',
    'INSTANCE_ROTATION', 'INSTANCE_LIFE', 'INSTANCE_RANDOM', 'INSTANCE_FRAME',
    'INSTANCE_COLOR', 'INSTANCE_VELOCITY', 'INSTANCE_FLOATS', 'CORNERS', 'DRAWS', 'WIDE_LINE',
    'OPAQUE_CUTOFF', 'BLENDED_CUTOFF', 'PREWARM_STEP', 'SPRITE_BYTES', 'SPRITE_SIDE',
    'sheet_frames', 'sprite_source',
]

log = logging.getLogger(__name__)

#: Anything three numbers long: a tuple, a VRML field, or a numpy row.
Vector = Sequence[float] | np.ndarray

#: Blend factors by name.  Additive is the default because most effects are
#: light -- fire, sparks, explosions, muzzle flashes -- and light adds.  Alpha is
#: for the things that block light instead: smoke, dust, steam.  An opaque
#: system blends nothing and writes depth.
BLEND_MODES: dict[str, Optional[BlendState]] = {
    'additive': BLEND_ADDITIVE,
    'alpha': BLEND_ALPHA,
    'opaque': None,
}

#: What a particle can be drawn as, by name, each the shader's ``uShape``: a
#: quad facing the camera, a quad in the system's XY plane, a line along its
#: velocity, a point.
SHAPES: dict[str, int] = {'sprite': 0, 'quad': 1, 'line': 2, 'point': 3}

#: The most texture-coordinate frames a system steps through; the shader's
#: ``MAX_FRAMES``.
MAX_FRAMES = blocks.MAX_FRAMES

#: The fragments an opaque system cuts out of its texture, and the ones a
#: blended system does not bother to blend: those with no more alpha than this.
OPAQUE_CUTOFF = 0.5
BLENDED_CUTOFF = 0.002

#: The vertices every particle is drawn from: the four corners of the quad as a
#: triangle strip, the two ends of a line, and a point.
CORNERS = np.array([[-0.5, -0.5], [0.5, -0.5], [-0.5, 0.5], [0.5, 0.5],
                     [0.0, -0.5], [0.0, 0.5], [0.0, 0.0]], dtype=np.float32)
#: (primitive, first vertex, vertex count) for each shape.
DRAWS: dict[int, tuple[PrimitiveTopology, int, int]] = {
    0: (PrimitiveTopology.TRIANGLE_STRIP, 0, 4), 1: (PrimitiveTopology.TRIANGLE_STRIP, 0, 4),
    2: (PrimitiveTopology.LINE_LIST, 4, 2), 3: (PrimitiveTopology.POINT_LIST, 6, 1),
}
#: A line wider than a pixel: the quad's corners, as a strip across it.
WIDE_LINE = (PrimitiveTopology.TRIANGLE_STRIP, 0, 4)

#: Systems a frame may draw before the block's ring starts over.
_RING_RECORDS = 32

#: The step, in seconds, an emitter's :attr:`~ParticleEmitter.prewarm` is
#: simulated in.
PREWARM_STEP = 1.0 / 30.0

#: The most bytes and the longest side, in pixels, of a sprite written into an
#: emitter's ``texture`` as a ``data:`` URI.
SPRITE_BYTES = 8 * 1024 * 1024
SPRITE_SIDE = 4096

Color4 = tuple[float, float, float, float]


def sprite_source(texture: str) -> str | Image.Image:
    """What an emitter's ``texture`` is loaded from: its path, or the picture in a ``data:`` URI.

    Raises:
        ValueError: for a ``data:`` URI that does not hold a picture, or one
            larger than :data:`SPRITE_BYTES` or :data:`SPRITE_SIDE`.
    """
    if not texture.startswith('data:'):
        return texture
    if not texture.startswith('data:image/'):
        raise ValueError('a data: URI that is not an image')
    data = decode_data_uri(texture, max_bytes=SPRITE_BYTES)
    try:
        picture = Image.open(io.BytesIO(data))
        if max(picture.size) > SPRITE_SIDE:
            raise ValueError('a sprite of %dx%d pixels; the longest side allowed is %d' % (*picture.size, SPRITE_SIDE))
        picture.load()
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError('a data: URI that does not decode as a picture: %s' % error) from error
    return picture


def sheet_frames(columns: int, rows: int) -> np.ndarray:
    """The texture coordinates of each cell of a sheet of ``columns`` by ``rows`` pictures.

    An ``(n, 4, 2)`` array, the cells counted along the rows from the top of
    the picture and at most :data:`MAX_FRAMES` of them, each as its lower left,
    lower right, upper right and upper left corners. The first row of a
    texture is ``t = 0``, so the bottom of a cell has the larger ``t``.
    """
    columns, rows = max(1, int(columns)), max(1, int(rows))
    frames = []
    for cell in range(min(columns * rows, MAX_FRAMES)):
        row, column = divmod(cell, columns)
        left, right = column / columns, (column + 1) / columns
        top, bottom = row / rows, (row + 1) / rows
        frames.append(((left, bottom), (right, bottom), (right, top), (left, top)))
    return np.array(frames, dtype=np.float32)


def _length(vector: np.ndarray) -> float:
    """The length of a short vector, without the argument handling of ``np.linalg.norm``."""
    return math.sqrt(float(vector @ vector))


@dataclass(frozen=True)
class ParticleLook:
    """How a system's particles are drawn, shared by all of them.

    ``shape`` is a key of :data:`SHAPES`. ``size`` is the width and height in
    world units, multiplied over a particle's life from ``size_range[0]`` to
    ``size_range[1]``; the colour likewise goes from ``start_color`` to
    ``end_color``, multiplied by each particle's own. ``texture`` is a texture
    object, None for none; a particle with no texture is a soft dot where
    ``round`` and its flat colour otherwise. ``frames`` holds four texture
    coordinates per frame, at most :data:`MAX_FRAMES` frames. ``blending`` is
    a key of :data:`BLEND_MODES`. A point is ``point_size`` pixels (scale,
    least and most) divided by ``point_attenuation`` (constant, linear and
    quadratic in the distance from the eye), and a line ``line_width``
    pixels across. ``texture_matrix`` is the rows for s and t of a 2x3
    transform of the texture coordinates. A ``lit`` sprite or quad is shaded
    by X3D's Phong equation with its colour as the diffuse colour and
    ``material``'s emissive colour, specular colour, ambient intensity and
    shininess, a sprite facing the viewer and a quad along its +z.
    """

    shape: str = 'sprite'
    size: tuple[float, float] = (1.0, 1.0)
    size_range: tuple[float, float] = (1.0, 1.0)
    start_color: Color4 = (1.0, 1.0, 1.0, 1.0)
    end_color: Color4 = (1.0, 1.0, 1.0, 1.0)
    texture: Optional[resources.TextureObject] = None
    round: bool = True
    frames: Optional[np.ndarray] = None
    blending: str = 'additive'
    point_size: tuple[float, float, float] = (1.0, 1.0, 1.0)
    point_attenuation: tuple[float, float, float] = (1.0, 0.0, 0.0)
    line_width: float = 1.0
    texture_matrix: tuple[float, ...] = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    lit: bool = False
    material: tuple[float, ...] = (0.0,) * 8

    @property
    def opaque(self) -> bool:
        """Whether the system draws with the opaque geometry, writing depth"""
        return self.blending == 'opaque'


def blend_factors(name: str) -> Optional[BlendState]:
    """The blend state for a blending name; None for an opaque system.

    An unrecognised name falls back to additive rather than raising: a
    misspelled string in a scene file should cost the effect its look, not
    the whole frame.
    """
    if name not in BLEND_MODES:
        log.warning('unknown particle blending %r; using additive', name)
        return BLEND_MODES['additive']
    return BLEND_MODES[name]


#: What an emitter with no colour ramp answers: the same empty ramp each time, since a ramp is read and never written.
NO_RAMP = ColorRamp([], [])


def ramp_colors(keys: Any, colorNode: Any) -> ColorRamp:
    """A ramp of the colours of a ``Color`` or ``ColorRGBA`` node at ``keys``

    An empty ramp where there is no node or no colours.
    """
    values = getattr(colorNode, 'color', None) if colorNode else None
    if values is None or not len(values):
        return NO_RAMP
    return ColorRamp(np.asarray(keys, dtype=np.float64), np.asarray(values, dtype=np.float64))


#: A system whose sphere has a radius under this many pixels on screen is stepped every :data:`FAR_INTERVAL` draws.
FAR_PIXELS = 150.0
#: The draws between the steps of a system small on screen; its particles are drawn where the last step left them in between.
FAR_INTERVAL = 3


def screen_radius(centre: np.ndarray, radius: float, view: np.ndarray, projection: np.ndarray, height: float) -> float:
    """The radius in pixels of the sphere of ``radius`` about ``centre`` (world) as the row-vector ``view`` and ``projection`` show it in a picture ``height`` pixels tall."""
    depth = max(-float(centre @ view[:3, 2] + view[3, 2]), float(radius), 1e-6)
    return float(radius * abs(float(projection[1][1])) * height / 2.0 / depth)


class StepThrottle:
    """Which draws of a system step it: every one, except that a system small on screen steps every :data:`FAR_INTERVAL`-th.

    :meth:`due` is asked once for each draw with the radius of the system's sphere in pixels (None where it is not known) and answers
    whether this draw steps the system.
    """

    def __init__(self) -> None:
        #: Draws since the last step less one; a system's first draw steps it.
        self.skipped = FAR_INTERVAL - 1

    def due(self, pixels: Optional[float]) -> bool:
        if pixels is None or pixels >= FAR_PIXELS or self.skipped >= FAR_INTERVAL - 1:
            self.skipped = 0
            return True
        self.skipped += 1
        return False


#: The fields two emitters share when their particles can be one :class:`~OpenGLContext.scenegraph.particleswarm.Swarm`'s: everything
#: that decides how a particle moves, ages and looks. Where an emitter is, which way it points and how fast it emits are its own.
SWARM_FIELDS = (
    'lifetime', 'lifetimeVariation', 'speed', 'speedVariation', 'spread', 'gravity', 'drag', 'size', 'endSize', 'sizeVariation',
    'spin', 'spinVariation', 'color', 'endColor', 'alpha', 'endAlpha', 'texture', 'upright', 'sheetColumns', 'sheetRows',
    'shape', 'blending',
)


#: The fields of :data:`SWARM_FIELDS` that two emitters of one look at different scales differ in, each by the same factor: how fast a
#: particle starts, how hard it is pulled and how large it is at each end of its life.
SCALED_FIELDS = ('speed', 'gravity', 'size', 'endSize')

#: Whether :class:`~OpenGLContext.scenegraph.particlesim.ParticlePool` keeps a ``scale`` for each particle (``emit_many(scale=...)``),
#: which lets emitters of one look at different scales be one swarm.
POOL_SCALES = 'scale' in inspect.signature(ParticlePool.emit_many).parameters


class ParticleRenderer:
    """The GL objects that draw one particle system, made with a context current.

    :meth:`draw` uploads the instance rows (:meth:`ParticlePool.instances`)
    and draws them all in one call, in the look given. The pass's program, its
    phase's blending and depth writes, and the face culling are put back as the
    pass keeps them.
    """

    def __init__(self) -> None:
        self.program = load_program('particle.vert', 'particle.frag')
        uniforms.set_sampler_units(self.program, {'uTexture': 0})
        self.block = uniforms.BlockState(blocks.PARTICLE, records=_RING_RECORDS)
        self.vao = resources.create_vertex_array()
        self.corners = resources.create_buffer(BufferUsage.VERTEX, data=CORNERS)
        self.vao.attribute(0, self.corners, VertexFormat.FLOAT32X2, 8, 0)
        self.instances = InstanceBuffer()
        stride = INSTANCE_FLOATS * 4
        for location, fmt, offset in (
                (1, VertexFormat.FLOAT32X4, INSTANCE_POSITION),     # position, size
                (2, VertexFormat.FLOAT32X4, INSTANCE_ROTATION),     # spin, life, random, frame
                (3, VertexFormat.FLOAT32X4, INSTANCE_COLOR),
                (4, VertexFormat.FLOAT32X3, INSTANCE_VELOCITY)):
            self.vao.attribute(location, self.instances.buffer, fmt, stride, offset * 4, 1)
        self.vao.unbind()

    def dispose(self) -> None:
        """Delete the GL objects, with their context current"""
        self.instances.delete()
        self.block.release()
        delete_gl(vaos=[self.vao], buffers=[self.corners], programs=[self.program])

    def draw(self, rows: np.ndarray, look: ParticleLook, mode: Any,
             modelview: Any) -> None:
        """Draw ``rows`` in ``look``, placed by ``modelview``"""
        from OpenGLContext.passes.instancing import set_cull_state
        block = self.block
        shape = SHAPES.get(look.shape, 0)
        previous = mode.current_program() if hasattr(mode, 'current_program') else 0
        programs.use_program(self.program)
        self.vao.bind()
        self.instances.upload(rows)
        block.set('uModelView', modelview)
        block.set('uProjection', mode.projection)
        block.set('uShape', shape)
        block.set('uSize', look.size)
        block.set('uSizeRange', look.size_range)
        block.set('uStartColor', look.start_color)
        block.set('uEndColor', look.end_color)
        frames = look.frames if shape in (0, 1) else None
        count = 0 if frames is None else min(len(frames), MAX_FRAMES)
        block.set('uFrameCount', count)
        if count:
            block.set('uFrames', np.asarray(frames, np.float32)[:count].reshape(-1, 2))
        scale = pixel_scale(mode)
        block.set('uPointSize', tuple(float(size) * scale for size in look.point_size))
        block.set('uPointAttenuation', look.point_attenuation)
        wide = shape == 2 and look.line_width > 1.0
        block.set('uLineWidth', float(look.line_width))
        viewport = output_viewport(mode) if getattr(mode, 'viewport', None) is not None else (0, 0, 1, 1)
        block.set('uViewport', (float(max(viewport[2], 1)), float(max(viewport[3], 1))))
        block.set('uTexRows', np.asarray(look.texture_matrix, np.float32))
        self._light(look, mode, modelview)
        self._clip(mode)
        block.set('uRound', 1 if look.round else 0)
        block.set('uHasTexture', 1 if look.texture else 0)
        if look.texture:
            look.texture.bind(0)
        factors = blend_factors(look.blending)
        block.set('uCutoff', OPAQUE_CUTOFF if factors is None else BLENDED_CUTOFF)
        block.commit()
        pipeline = render_state.cache()
        pipeline.set_depth_test(True)
        if factors is not None:
            # Depth *tested* so particles disappear behind walls, depth *writes*
            # off so they never occlude each other -- which is what makes a
            # cloud read as a cloud instead of as a pile of squares.
            pipeline.set_blend(factors)
            pipeline.set_depth_write(False)
        else:
            pipeline.set_blend(None)
            pipeline.set_depth_write(True)
        # Only the cull disable is ours, so it goes through the pass's cull memo
        # (a particle quad is seen from both sides) rather than a glGet snapshot.
        set_cull_state(mode, False, FrontFace.CCW)
        primitive, first, vertices = WIDE_LINE if wide else DRAWS[shape]
        if shape == 3:
            immediate.set_program_point_size(True)
        try:
            draws.draw_arrays(primitive, vertices, first, self.instances.count)
        finally:
            if shape == 3:
                immediate.set_program_point_size(False)
            _restore_phase(mode)
            self.vao.unbind()
            programs.use_program(previous)


    def _light(self, look: ParticleLook, mode: Any, modelview: Any) -> None:
        """The frame's lights and the material, for a lit look"""
        from OpenGLContext.passes.shaderpass import normal_matrix  # noqa: PLC0415 GL module
        from OpenGLContext.passes.volumepass import upload_frame_lights  # noqa: PLC0415 GL module
        block = self.block
        block.set('uLit', 1 if look.lit else 0)
        if not look.lit:
            return
        block.set('uNormalMatrix', normal_matrix(np.asarray(modelview, np.float64))[:3, :3])
        emissive, specular = look.material[:3], look.material[3:6]
        block.set('uEmissive', emissive)
        block.set('uSpecular', specular)
        block.set('uAmbientIntensity', float(look.material[6]))
        block.set('uShininess', float(look.material[7]))
        upload_frame_lights(mode)

    def _clip(self, mode: Any) -> None:
        """The clip planes reaching the system, in eye space (X3D's ClipPlane)"""
        planes = clip_planes_in_eye(mode)
        frameblocks.commit_clip_planes(planes)
        shader = getattr(mode, 'shader_program', None)
        enable = getattr(shader, 'enable_clip_distances', None)
        if enable is not None:
            enable(len(planes))


def clip_planes_in_eye(mode: Any) -> np.ndarray:
    """The clip planes reaching the node `mode` draws now, in eye space; (n, 4)

    The pass's ``clipPlanes`` reaching its ``renderPath``, placed by the
    inverse of the view the pass draws through (``shaderViewMatrix``). None
    where the pass has no planes.
    """
    found = getattr(mode, 'clipPlanes', None)
    path = getattr(mode, 'renderPath', None)
    view = getattr(mode, 'shaderViewMatrix', None)
    if not found or path is None or view is None:
        return np.zeros((0, 4), np.float32)
    planes: np.ndarray = found.object_planes(path, np.linalg.inv(np.asarray(view, np.float64)))
    return planes


def _restore_phase(mode: Any) -> None:
    """Put back the blending and depth writes of the phase ``mode`` is drawing

    The transparent phase blends straight alpha over without writing depth;
    the opaque phase does neither. A particle system draws in its own blend
    and leaves the shapes after it the phase's.
    """
    pipeline = render_state.cache()
    if getattr(mode, 'transparent', False):
        pipeline.set_blend(BLEND_ALPHA)
        pipeline.set_depth_write(False)
    else:
        pipeline.set_blend(None)
        pipeline.set_depth_write(True)


def models_of(nodes: Any, **named: Any) -> list[ParticleModel]:
    """The simulation models of physics-model nodes, in order

    Each node answers ``particleModel(**named)``; a node without one, or one
    switched off (its ``enabled`` False), contributes nothing.
    """
    found: list[ParticleModel] = []
    for entry in nodes or ():
        answer = getattr(entry, 'particleModel', None)
        if answer is None or not getattr(entry, 'enabled', True):
            continue
        model = answer(**named)
        if model is not None:
            found.append(model)
    return found


class ParticleEmitter(nodetypes.Rendering, nodetypes.Children, node.Node, GLLayer):
    """A source of particles in the scene, drawn in one instanced call.

    Put it under a ``Transform`` and the particles come from there.  It is a
    *rendering* node in its own right rather than a geometry inside a ``Shape``:
    an effect has no material and no surface, and pretending it does would mean
    an ``Appearance`` whose every field is ignored.

    The fields divide into three groups, and it helps to read them that way:
    **how many and how often** (``rate``, ``burst``, ``maxParticles``,
    ``lifetime``), **where from, which way and how fast** (``source``,
    ``direction``, ``speed``, ``spread``, ``gravity``, ``drag``, ``physics``),
    and **what it looks like** (``size``, ``color``, ``alpha``, their ``end*``
    counterparts, ``colorKey`` and ``colorRamp``, ``texture``, ``shape``,
    ``blending``).
    """

    PROTO = 'ParticleEmitter'

    #: An emitter is left out of the shadow maps. Its bounding volume follows its living particles, so
    #: were it a caster, every frame would give the shadow pass a new caster set and redraw every map.
    castShadow = False

    #: Particles born per second.  Fractions accumulate, so a rate below one a
    #: frame still emits.
    rate = field.newField('rate', 'SFFloat', 1, 50.0)
    #: Particles released in one go when the emitter starts or :meth:`fire` is
    #: called.  An explosion is a burst with a rate of zero.
    burst = field.newField('burst', 'SFInt32', 1, 0)
    #: The pool's capacity.  Size it from ``rate * lifetime``, which is how many
    #: can be alive at once.
    maxParticles = field.newField('maxParticles', 'SFInt32', 1, 500)
    #: Seconds a particle lives, and the fraction that is scattered.
    lifetime = field.newField('lifetime', 'SFFloat', 1, 1.5)
    lifetimeVariation = field.newField('lifetimeVariation', 'SFFloat', 1, 0.3)

    #: Where particles start and which way they are thrown, in the emitter's own
    #: frame: one of X3D's emitter nodes (``ConeEmitter``, ``PolylineEmitter``,
    #: ``SurfaceEmitter``, ...). Without one they start at the emitter's origin
    #: and are thrown within ``spread`` of ``direction``.
    source = field.newField('source', 'SFNode', 1, node.NULL)
    #: Which way particles are thrown, in the emitter's own frame.
    direction = field.newField('direction', 'SFVec3f', 1, [0.0, 1.0, 0.0])
    #: How fast, in units per second, and the fraction that is scattered.
    speed = field.newField('speed', 'SFFloat', 1, 2.0)
    speedVariation = field.newField('speedVariation', 'SFFloat', 1, 0.3)
    #: Half-angle of the emission cone, radians.  0 is a laser, pi is a sphere.
    spread = field.newField('spread', 'SFFloat', 1, 0.4)
    #: Constant acceleration.  Negative Y falls; positive Y is what makes smoke
    #: rise.
    gravity = field.newField('gravity', 'SFVec3f', 1, [0.0, -1.0, 0.0])
    #: Fraction of velocity lost per second.  Air.
    drag = field.newField('drag', 'SFFloat', 1, 0.0)
    #: Physics-model nodes acting on the particles after gravity and drag, in
    #: order: X3D's ``ForcePhysicsModel``, ``WindPhysicsModel`` and
    #: ``BoundedPhysicsModel``. Their geometry is in the frame the particles
    #: live in.
    physics = field.newField('physics', 'MFNode', 1, list)
    #: The mass and surface area of a particle, which a force and the wind act
    #: on; a mass of 0 takes a force as an acceleration.
    mass = field.newField('mass', 'SFFloat', 1, 0.0)
    surfaceArea = field.newField('surfaceArea', 'SFFloat', 1, 0.0)

    #: Size at birth and at death, in world units.
    size = field.newField('size', 'SFFloat', 1, 0.3)
    endSize = field.newField('endSize', 'SFFloat', 1, 0.0)
    sizeVariation = field.newField('sizeVariation', 'SFFloat', 1, 0.3)
    #: Radians per second each particle turns about the view axis.
    spin = field.newField('spin', 'SFFloat', 1, 0.0)
    spinVariation = field.newField('spinVariation', 'SFFloat', 1, 1.0)

    #: Colour and opacity at birth and at death.
    color = field.newField('color', 'SFColor', 1, [1.0, 0.7, 0.3])
    endColor = field.newField('endColor', 'SFColor', 1, [0.6, 0.1, 0.0])
    alpha = field.newField('alpha', 'SFFloat', 1, 1.0)
    endAlpha = field.newField('endAlpha', 'SFFloat', 1, 0.0)
    #: A colour ramp over a particle's life, in place of the two ends: the
    #: colours of a ``Color`` or ``ColorRGBA`` node, each at the fraction of
    #: the life in ``colorKey`` of the same index.
    colorKey = field.newField('colorKey', 'MFFloat', 1, list)
    colorRamp = field.newField('colorRamp', 'SFNode', 1, node.NULL)

    #: A sprite for each particle: the path of a picture, or the picture itself
    #: as a ``data:image/...`` URI.  Without one, particles are soft round dots
    #: computed in the shader, which is enough for sparks, glows and embers and
    #: costs no asset.
    texture = field.newField('texture', 'SFString', 1, '')
    #: Whether particles are born unturned, with the top of the sprite upward,
    #: for a picture that has a top, such as a flame.  Otherwise each starts at
    #: a random turn.
    upright = field.newField('upright', 'SFBool', 1, False)
    #: The pictures across and down a sprite sheet.  Each particle shows one
    #: cell, chosen at birth, so a sheet of different flames or puffs gives a
    #: system that does not repeat itself.  At most :data:`MAX_FRAMES` cells.
    sheetColumns = field.newField('sheetColumns', 'SFInt32', 1, 1)
    sheetRows = field.newField('sheetRows', 'SFInt32', 1, 1)
    #: Seconds the system has already been running when it is first drawn, so a
    #: fire in a scene is burning in the first frame.
    prewarm = field.newField('prewarm', 'SFFloat', 1, 0.0)
    #: ``sprite`` for a quad facing the camera, ``line`` for a streak along the
    #: particle's velocity as long as its size.
    shape = field.newField('shape', 'SFString', 1, 'sprite')
    #: ``additive`` for light, ``alpha`` for smoke.
    blending = field.newField('blending', 'SFString', 1, 'additive')

    #: Whether particles keep moving once the emitter has moved on.  True is
    #: right for a rocket trail; False for a torch flame, which should travel
    #: with the torch.
    worldSpace = field.newField('worldSpace', 'SFBool', 1, True)
    #: A disabled emitter emits nothing but still ages what is already out, so
    #: switching it off lets the smoke clear rather than freezing it.
    enabled = field.newField('enabled', 'SFBool', 1, True)
    #: Whether the first :attr:`burst` is released as soon as the emitter is
    #: drawn.  True is what a firework or a one-shot puff in an authored scene
    #: wants.  **False is what an emitter that exists to be fired later wants**:
    #: an explosion put in a scene and driven by events would otherwise go off
    #: at its own origin the moment the level was first drawn.
    burstOnStart = field.newField('burstOnStart', 'SFBool', 1, True)
    #: Fixes the sequence of an emitter, for a reproducible reference image.
    seed = field.newField('seed', 'SFInt32', 1, -1)

    UI_HINTS = {
        'rate': {'label': 'Particles per second', 'minimum': 0.0,
                 'maximum': 2000.0, 'step': 10.0},
        'maxParticles': {'label': 'Budget', 'minimum': 1, 'maximum': 20000,
                         'step': 100},
        'lifetime': {'label': 'Lifetime', 'minimum': 0.05, 'maximum': 30.0,
                     'step': 0.05, 'suffix': 's'},
        'speed': {'label': 'Speed', 'minimum': 0.0, 'maximum': 100.0, 'step': 0.5},
        'spread': {'label': 'Cone half-angle', 'minimum': 0.0,
                   'maximum': math.pi, 'step': 0.05},
        'drag': {'label': 'Air drag', 'minimum': 0.0, 'maximum': 10.0, 'step': 0.1},
        'size': {'label': 'Size at birth', 'minimum': 0.0, 'maximum': 20.0,
                 'step': 0.05},
        'endSize': {'label': 'Size at death', 'minimum': 0.0, 'maximum': 20.0,
                    'step': 0.05},
        'shape': {'label': 'Drawn as', 'options': ('sprite', 'line'),
                  'optionLabels': ('Sprites', 'Streaks')},
        'blending': {'label': 'Blending', 'options': ('additive', 'alpha'),
                     'optionLabels': ('Light (additive)', 'Smoke (alpha)')},
        'enabled': {'label': 'Emitting'},
        'burstOnStart': {'label': 'Burst on start'},
        'upright': {'label': 'Keep the sprite upright'},
        'sheetColumns': {'label': 'Sheet columns', 'minimum': 1,
                         'maximum': MAX_FRAMES, 'step': 1},
        'sheetRows': {'label': 'Sheet rows', 'minimum': 1,
                      'maximum': MAX_FRAMES, 'step': 1},
        'prewarm': {'label': 'Already running for', 'minimum': 0.0,
                    'maximum': 30.0, 'step': 0.5, 'suffix': 's'},
    }

    def __init__(self, **named: Any) -> None:
        super(ParticleEmitter, self).__init__(**named)
        self._pool: Optional[ParticlePool] = None
        self._gl: Any = None
        self._texture: Optional[resources.TextureObject] = None
        self.restart()
        dispatcher.connect(self._noticeSet, signal=dispatcher.Any, sender=self)

    #: How many times a field of the emitter was set, or a burst or a restart made it start over; what
    #: :meth:`swarmKey` and a swarm's arrays are kept against.
    _sets = 0
    #: How many restarts, fires and bursts any emitter made, which change what a swarm emits from without a signal.
    touched = 0
    _keyed: Optional[tuple[int, Optional[tuple[Any, ...]]]] = None

    def _noticeSet(self) -> None:
        self._sets += 1

    def _touch(self) -> None:
        """Count a change no signal reports."""
        self._sets += 1
        ParticleEmitter.touched += 1

    def restart(self) -> None:
        """Start the system over from the fields as they are now.

        The particles in the air are dropped. The next step releases the
        opening :attr:`burst`, where :attr:`burstOnStart` says to, and the next
        frame drawn runs the :attr:`prewarm`. A loader that sets fields on a
        new emitter calls this once it has set them.
        """
        self._touch()
        self._pool = None
        boundingvolume.dropVolume(self)
        self._emission = Emission()
        if self.burstOnStart:
            self._emission.burst(self.burst)
        self._clock = StepClock(longest=math.inf)
        self._warm = False
        self._throttle = StepThrottle()
        #: The sphere last measured with the world matrix and the step count it was measured at; it holds while neither changes.
        self._sphere: Optional[tuple[Any, int, np.ndarray, float]] = None
        self._steps = 0
        #: The world matrix last posed from, with the origin and direction it gave.
        self._posed: Optional[tuple[Any, np.ndarray, Optional[np.ndarray]]] = None

    # ------------------------------------------------------------------
    # Simulation
    # ------------------------------------------------------------------

    @property
    def pool(self) -> ParticlePool:
        """The particle store, made on first use and resized with the budget."""
        if self._pool is None or self._pool.capacity != self.maxParticles:
            seed = None if self.seed < 0 else int(self.seed)
            self._pool = ParticlePool(capacity=self.maxParticles, seed=seed)
        return self._pool

    @property
    def particleCount(self) -> int:
        """How many particles are alive, for a debug overlay."""
        return self.pool.live

    def fire(self) -> None:
        """Release another burst on the next step.  An explosion, a muzzle flash."""
        self._touch()
        self._emission.burst(self.burst)

    def burst_at(self, position: Vector, direction: Optional[Vector] = None,
                 count: Optional[int] = None) -> int:
        """Release a burst at a point, without moving the emitter.  Returns how many.

        **One emitter, many places.**  A shotgun's eight pellets land eight
        metres apart and each wants its own puff; :meth:`fire` would give all
        eight the emitter's single position, and a node per impact would mean
        allocating scenegraph nodes in a firefight.  So the styling — colour,
        size, life, gravity, drag — stays with this one emitter and the *place*
        arrives per burst.

        ``position`` is in the frame the particles live in: world space for a
        ``worldSpace`` emitter, and the emitter's own space otherwise.
        ``direction`` is what the particles are thrown along, which for an
        impact is the surface normal; without one the emitter's own
        :attr:`direction` is used.  ``count`` overrides :attr:`burst`.

        A disabled emitter bursts nothing, so an effects setting that switches
        a kind off switches it off however it is asked.
        """
        if not self.enabled:
            return 0
        wanted = int(self.burst if count is None else count)
        if wanted <= 0:
            return 0
        self._touch()
        released = self._emit(wanted, position, direction)
        self._fit_volume()
        return released

    def _emit(self, count: int, position: Vector,
              direction: Optional[Vector], frame: Optional[np.ndarray] = None) -> int:
        """Bring ``count`` particles into being, styled by this emitter.

        The one place the node's fields are read into a pool emission, so
        :meth:`simulate` and :meth:`burst_at` cannot drift apart about what a
        particle of this emitter looks like when it is born. A ``source``
        node's positions are about ``position``, and turned by the rotation of
        ``frame`` where one is given.
        """
        # A particle's own size is the *deviation* from the emitter's, mean
        # 1.0.  The absolute size, and how it changes over a life, are the
        # emitter's two uniforms -- so editing `size` on a live emitter resizes
        # the particles already in the air rather than only the next ones.
        style = dict(lifetime=self.lifetime, lifetime_variation=self.lifetimeVariation,
                     size=1.0, size_variation=self.sizeVariation,
                     spin=self.spin, spin_variation=self.spinVariation,
                     turned=not self.upright)
        sampler = getattr(self.source, 'particleSource', None) if self.source else None
        source = sampler() if sampler is not None else None
        if source is None:
            return self.pool.emit(
                count, position=position,
                velocity=np.asarray(direction if direction is not None else self.direction,
                                    dtype=np.float64)[:3] * self.speed,
                spread=self.spread, speed_variation=self.speedVariation, **style)
        if source.empty:
            return 0
        pool = self.pool
        count = min(count, pool.capacity - pool.live)
        positions, velocities = launch(source, pool.rng, count, self.speed, self.speedVariation)
        if frame is not None:
            turn = _rotation(frame)
            positions = positions @ turn
            velocities = velocities @ turn
        return pool.spawn(positions + np.asarray(position, dtype=np.float64)[:3],
                          velocities, **style)

    def models(self) -> list[ParticleModel]:
        """The simulation models of the :attr:`physics` nodes, in order"""
        return models_of(self.physics, mass=float(self.mass),
                         surfaceArea=float(self.surfaceArea))

    def simulate(self, dt: float, origin: Vector = (0.0, 0.0, 0.0),
                 direction: Optional[Vector] = None,
                 frame: Optional[np.ndarray] = None) -> None:
        """Emit, then advance, by ``dt`` seconds.

        ``origin`` and ``direction`` are where the emitter is in the frame the
        particles live in -- world space when ``worldSpace`` is set, and the
        emitter's own local origin when it is not; ``frame`` is the emitter's
        world matrix, which turns a ``source`` node's positions into world
        space.  The render pass supplies them from the node's accumulated
        transform.
        """
        if dt < 0.0:
            return
        dt = min(dt, MAX_STEP)
        pool = self.pool
        self._emission.rate = float(self.rate)
        count = self._emission.due(dt)
        if self.enabled and count > 0:
            self._emit(count, origin if self.worldSpace else (0.0, 0.0, 0.0),
                       direction, frame if self.worldSpace else None)
        pool.step(dt, gravity=self.gravity, drag=self.drag, models=self.models())
        self._fit_volume()

    def _advance(self, origin: Vector, direction: Optional[Vector],
                 frame: Optional[np.ndarray] = None) -> None:
        """Step the simulation by however long it is since the last frame.

        Driven from the draw rather than from a clock of its own, because the
        draw is the only per-frame hook a scenegraph node has.  A scene rendered
        twice in one frame -- a shadow pass, a selection pass -- therefore steps
        by nearly zero the second time, which is harmless, rather than twice.

        The engine's clock, not the wall clock: a capture advances it a frame's
        worth per frame drawn and a recording steps it the same way, and a
        simulation that read real time would be the one thing in the scene not
        following.  See OpenGLContext.events.systemtime.

        The first step runs the :attr:`prewarm` seconds, from where the emitter
        then stands.
        """
        self._steps += 1
        elapsed = self._clock.step(systemtime.systemTime())
        self._run_prewarm(origin, direction, frame)
        self.simulate(elapsed, origin=origin, direction=direction, frame=frame)

    def _run_prewarm(self, origin: Vector, direction: Optional[Vector],
                     frame: Optional[np.ndarray] = None) -> None:
        """Run the :attr:`prewarm` seconds into the pool, once, from where the emitter stands."""
        if self._warm:
            return
        self._warm = True
        steps = math.ceil(max(float(self.prewarm), 0.0) / PREWARM_STEP)
        for _ in range(steps):
            self.simulate(float(self.prewarm) / steps, origin=origin, direction=direction, frame=frame)

    # ------------------------------------------------------------------
    # Appearance over a particle's life
    # ------------------------------------------------------------------

    def sizeAt(self, fraction: float) -> float:
        """A particle's size multiplier ``fraction`` of the way through its life."""
        return float(self.size + (self.endSize - self.size) * fraction)

    def colorAt(self, fraction: float) -> tuple[float, float, float]:
        """A particle's colour ``fraction`` of the way through its life."""
        ramp = self.colorRampAt()
        if ramp:
            red, green, blue = (float(value) for value in ramp.at(np.array([fraction]))[0, :3])
            return red, green, blue
        start = np.asarray(self.color, dtype='d')
        end = np.asarray(self.endColor, dtype='d')
        return tuple(start + (end - start) * fraction)

    def alphaAt(self, fraction: float) -> float:
        """A particle's opacity ``fraction`` of the way through its life."""
        ramp = self.colorRampAt()
        if ramp:
            return float(ramp.at(np.array([fraction]))[0, 3])
        return float(self.alpha + (self.endAlpha - self.alpha) * fraction)

    def colorRampAt(self) -> ColorRamp:
        """The colour ramp of :attr:`colorKey` and :attr:`colorRamp`; empty without"""
        return ramp_colors(self.colorKey, self.colorRamp)

    def lifeUniforms(self) -> dict[str, Any]:
        """The life curves as the two ends the shader interpolates between.

        Two ends and a lerp rather than a gradient texture: it covers every
        effect this system is for, it costs two uniforms instead of a texture
        unit, and it can be edited from a settings screen. With a colour ramp
        the ends are white and each particle carries its colour from the ramp.
        """
        if self.colorRampAt():
            white = (1.0, 1.0, 1.0, 1.0)
            return {'sizeRange': (float(self.size), float(self.endSize)),
                    'startColor': white, 'endColor': white}
        return {
            'sizeRange': (float(self.size), float(self.endSize)),
            'startColor': tuple(self.color) + (float(self.alpha),),
            'endColor': tuple(self.endColor) + (float(self.endAlpha),),
        }

    def blendMode(self) -> BlendState:
        """The blend state for this emitter's ``blending``.

        An unrecognised name, or ``opaque``, which an effect does not take,
        falls back to additive rather than raising: a misspelled string in a
        scene file should cost the effect its look, not the whole frame.
        """
        factors = blend_factors(self.blending)
        if factors is None:
            return BLEND_MODES['additive'] or BLEND_ADDITIVE
        return factors

    def look(self) -> ParticleLook:
        """How this emitter's particles are drawn"""
        life = self.lifeUniforms()
        shape = self.shape if self.shape in ('sprite', 'line') else 'sprite'
        blending = self.blending if self.blending in ('additive', 'alpha') else 'additive'
        return ParticleLook(shape=shape, size_range=life['sizeRange'],
                            start_color=life['startColor'], end_color=life['endColor'],
                            texture=self._texture, blending=blending, frames=self._sheet())

    def _sheet(self) -> Optional[np.ndarray]:
        """The frames of the sprite, for an upright or sheeted one; None for the whole picture as it lies."""
        if not self.upright and self.sheetColumns <= 1 and self.sheetRows <= 1:
            return None
        return sheet_frames(self.sheetColumns, self.sheetRows)

    def frameOf(self) -> np.ndarray:
        """The cell of the sprite sheet each living particle shows."""
        frames = self._sheet()
        count = 1 if frames is None else len(frames)
        pool = self.pool
        return np.minimum((pool.random[:pool.live] * count).astype(np.int32), count - 1)

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def sortKey(self, mode: Any, matrix: Any) -> tuple[Any, ...]:
        """Always transparent, and sorted by depth like any other blended thing.

        Shape's key is ``(transparent, textures, distance, ...)``; this matches
        it so the pass needs no special case for an effect.
        """
        return (True, [], 0.0, None)

    def _reach(self) -> float:
        """How far from where it starts a particle of this emitter gets, its own size included."""
        reach = float(self.speed) * float(self.lifetime) * (1.0 + self.speedVariation)
        reach += math.sqrt(sum(float(g) * float(g) for g in self.gravity)) * self.lifetime ** 2 * 0.5
        return float(max(reach, float(self.size)) + float(self.size))

    def worldSphere(self, matrix: np.ndarray) -> tuple[np.ndarray, float]:
        """A sphere in the world's frame holding the emitter's reach and its living particles: ``(centre, radius)``.

        ``matrix`` is the emitter's world matrix (row vectors).
        """
        matrix = np.asarray(matrix, dtype=np.float64)
        centre = matrix[3, :3].copy()
        axes = matrix[:3, :3]
        scale = math.sqrt(float(np.einsum('ij,ij->i', axes, axes).max()))
        radius = self._reach() * scale
        sampler = getattr(self.source, 'particleSource', None) if self.source else None
        source = sampler() if sampler is not None else None
        if source is not None and not source.empty:
            start, stop = source.extent()
            radius += max(_length(start), _length(stop)) * scale
        extent = self.pool.extent()
        if extent is not None:
            low, high = extent
            middle = (low + high) * 0.5
            half = _length(high - low) * 0.5 + max(float(self.size), float(self.endSize))
            if not self.worldSpace:
                middle = middle @ matrix[:3, :3] + matrix[3, :3]
                half *= scale
            radius = max(radius, _length(middle - centre) + half)
        return centre, radius

    #: How much of its own size a held volume is grown by when it is made again, on each side: particles that drift
    #: a little past the box a frame ago do not ask for a new one.
    VOLUME_SLACK = 0.25
    #: How many times larger than the particles' reach a held volume may be before it is made again.
    VOLUME_SHRINK = 4.0

    def _volume_extent(self) -> tuple[list[float], list[float]]:
        """The lowest and highest corner of the emitter's reach and its living particles, in the emitter's frame."""
        reach = self._reach()
        low = [-reach] * 3
        high = [reach] * 3
        sampler = getattr(self.source, 'particleSource', None) if self.source else None
        source = sampler() if sampler is not None else None
        if source is not None and not source.empty:
            start, stop = source.extent()
            low = [min(held, float(value) - reach) for held, value in zip(low, start)]
            high = [max(held, float(value) + reach) for held, value in zip(high, stop)]
        extent = self.pool.extent()
        if extent is not None:
            # The particles' own size counts: a sprite is drawn about its
            # centre, so a burst exactly on the frustum edge is still visible.
            margin = max(float(self.size), float(self.endSize))
            low = [min(held, float(value) - margin) for held, value in zip(low, extent[0])]
            high = [max(held, float(value) + margin) for held, value in zip(high, extent[1])]
        return low, high

    @staticmethod
    def _volume_holds(volume: Any, low: list[float], high: list[float], shrink: float) -> bool:
        """Whether ``volume``, a box, covers ``low`` to ``high`` without being more than ``shrink`` times its size."""
        for bottom, top, middle, size in zip(low, high, volume.center, volume.size):
            half = float(size) * 0.5
            if bottom < float(middle) - half or top > float(middle) + half or float(size) > shrink * (top - bottom) + 1e-9:
                return False
        return True

    def boundingVolume(self, mode: Any) -> Any:
        """A box covering both this emitter's reach and its living particles.

        **Where the particles are, not where the node is.**  An emitter driven
        by :meth:`burst_at` never moves -- the styling stays on one node and
        the *place* arrives per burst -- so a bound around the node is a bound
        around wherever that node happens to sit, and the frustum filter throws
        the whole system away whenever that point is off screen.  In a level
        that is almost always, and the effect is then born, never stepped and
        never drawn.

        The emitter's own reach is always included, so an emitter with a
        ``rate`` and an empty pool is still visited and still starts emitting.
        Beyond that the box is the living particles' own extent, which is one
        pass of numpy over a packed array and shrinks again as they die.

        The box is the node's cached volume, made with :data:`VOLUME_SLACK` of
        room about what it covers, and it is the same object while the particles
        stay inside it: a scene walked each frame finds the same volume and keeps
        what it made of the node.  Where the pool leaves it, :meth:`_fit_volume`
        drops it and the next ask makes another.
        """
        low, high = self._volume_extent()
        held = boundingvolume.getCachedVolume(self)
        if held is not None and self._volume_holds(held, low, high, math.inf):
            return held
        room = [(top - bottom) * self.VOLUME_SLACK for bottom, top in zip(low, high)]
        low = [bottom - extra for bottom, extra in zip(low, room)]
        high = [top + extra for top, extra in zip(high, room)]
        volume = boundingvolume.AABoundingBox(
            size=tuple(top - bottom for bottom, top in zip(low, high)),
            center=tuple((bottom + top) * 0.5 for bottom, top in zip(low, high)))
        dependencies: list[Any] = [(self, None)]
        if isinstance(self.source, node.Node):
            dependencies.append((self.source, None))
        return boundingvolume.cacheVolume(self, volume, dependencies)

    def _fit_volume(self) -> None:
        """Drop the cached volume where the particles have left it or fill a small part of it.

        What a scene walked each frame keeps of an emitter is read against the volume it was made with, so the
        volume answers for the pool only for as long as it is dropped when the pool outgrows it.
        """
        held = boundingvolume.getCachedVolume(self)
        if held is not None and not self._volume_holds(held, *self._volume_extent(), self.VOLUME_SHRINK):
            boundingvolume.dropVolume(self)

    def Render(self, mode: Any = None) -> int:
        """Nothing: an effect is blended, so it is drawn in the transparent pass."""
        return 1

    def RenderTransparent(self, mode: Any = None) -> int:
        """Step the simulation and draw every living particle in one call."""
        if getattr(mode, 'shadow_pass', False) or not getattr(mode, 'visible', True):
            return 1
        if self._throttle.due(self._pixels(mode)):
            origin, direction = self._pose(mode)
            frame = self._worldMatrix(mode) if self.worldSpace else None
            self._advance(origin, direction, frame)
        if not self.pool.live or not self.ensure_gl():
            return 1
        self._draw(mode)
        return 1

    def _pixels(self, mode: Any) -> Optional[float]:
        """The radius in pixels of :meth:`worldSphere` in the view ``mode`` draws; None before the first step and where the pass names no path or view."""
        path = getattr(mode, 'renderPath', None)
        view = mode.getModelView() if hasattr(mode, 'getModelView') else None
        projection = getattr(mode, 'projection', None)
        if not self._warm or path is None or view is None or projection is None or getattr(mode, 'viewport', None) is None:
            return None
        matrix = path.transformMatrix()
        held = self._sphere
        if held is not None and held[0] is matrix and held[1] == self._steps:
            centre, radius = held[2], held[3]
        else:
            centre, radius = self.worldSphere(matrix)
            self._sphere = (matrix, self._steps, centre, radius)
        return screen_radius(centre, radius, np.asarray(view, np.float64), projection, float(output_viewport(mode)[3]))

    def swarmKey(self) -> Optional[tuple[Any, ...]]:
        """What this emitter's particles share with those of another emitter drawn in the same frame, or None for an emitter that
        keeps its own.

        Two emitters with equal keys have particles that are made, moved and drawn alike, so their particles can be one pool
        stepped and drawn once (:mod:`~OpenGLContext.scenegraph.particleswarm`). An emitter that is off, simulates in its own
        space, takes its positions from a ``source`` node or its forces from ``physics`` nodes, or colours its particles by a
        ramp, keeps its own.
        """
        if not self.drawn or self.failed:
            return None
        held = self._keyed
        if held is None or held[0] != self._sets:
            held = self._keyed = (self._sets, self._look_key())
        return held[1]

    def _look_key(self) -> Optional[tuple[Any, ...]]:
        """:meth:`swarmKey` from the fields as they are now."""
        if not self.enabled or not self.worldSpace or self.source or self.physics or self.colorRamp:
            return None
        found = self.swarmFields()
        if POOL_SCALES:
            # Emitters of one look at two scales have fields that differ by that factor, which the rounding keeps from the
            # last place of a division.
            for name in SCALED_FIELDS:
                found[name] = np.round(found[name], 6)
        return tuple(value.tobytes() if type(value) is np.ndarray else value for value in found.values())

    def swarmScale(self) -> float:
        """The factor this emitter's look is of the unit look of its swarm: its ``size`` where particles keep a scale, else 1.

        The scaled fields (:data:`SCALED_FIELDS`) of the swarm are this emitter's divided by it, and each particle it makes is
        born at that scale.
        """
        size = float(self.size)
        return size if POOL_SCALES and size > 0.0 else 1.0

    def swarmFields(self) -> dict[str, Any]:
        """The values of :data:`SWARM_FIELDS`, those of :data:`SCALED_FIELDS` as they are at a scale of 1."""
        found = {name: getattr(self, name) for name in SWARM_FIELDS}
        scale = self.swarmScale()
        if scale != 1.0:
            for name in SCALED_FIELDS:
                found[name] = found[name] / scale
        return found

    def swarmPose(self, path: Any) -> tuple[np.ndarray, Optional[np.ndarray]]:
        """Where the emitter emits from and the way it throws, in world space; made again only when the path's matrix changes."""
        matrix = path.transformMatrix()
        held = self._posed
        if held is not None and held[0] is matrix:
            return held[1], held[2]
        origin, direction = self._pose(types.SimpleNamespace(renderPath=path))
        self._posed = (matrix, origin, direction)
        return origin, direction

    def _worldMatrix(self, mode: Any) -> Optional[np.ndarray]:
        """This node's accumulated model matrix, without the camera.

        The pass hands a node its *model-view*; the model half is on the node
        path it also publishes, and a ``NodePath`` caches it, so asking costs
        nothing per frame.
        """
        path = getattr(mode, 'renderPath', None)
        if path is None:
            return None
        return np.asarray(path.transformMatrix())

    def _pose(self, mode: Any) -> tuple[np.ndarray, Optional[np.ndarray]]:
        """Where the emitter is, in the frame its particles live in.

        A world-space system emits at the node's world position, with its
        emission direction rotated into world space, and thereafter ignores the
        node entirely -- which is what lets a rocket's trail stay behind the
        rocket.  A local-space system emits at its own origin and is carried
        along by the transform like any other geometry.

        The direction keeps the length the field gives it. Size and gravity are
        world units the transform does not reach, so a direction stretched by a
        scaled parent would throw the particles faster and leave them the size
        and weight they were.
        """
        matrix = self._worldMatrix(mode) if self.worldSpace else None
        if matrix is None:
            return np.zeros(3), None
        authored = np.asarray(self.direction, dtype='d')[:3]
        direction = np.dot(np.append(authored, 0.0), matrix)[:3]
        turned = float(np.linalg.norm(direction))
        if turned > 0.0:
            direction *= float(np.linalg.norm(authored)) / turned
        return matrix[3, :3], direction

    def _init_gl(self) -> None:
        """Make the renderer, and load the sprite texture where there is one."""
        renderer = ParticleRenderer()
        texture = None
        if self.texture:
            try:
                texture = texture_rgba(sprite_source(self.texture), clamp=True)
            except Exception as error:
                log.warning('particle texture %r not loaded: %s', self.texture[:64], error)
        self._texture = texture
        self._gl = renderer

    def _draw(self, mode: Any) -> None:
        """Upload this frame's particles and issue the instanced draw."""
        pool = self.pool
        ramp = self.colorRampAt()
        colors = ramp.at(pool.life_fraction()) if ramp else None
        # World-space particles already carry the emitter's transform in their
        # positions, so only the camera part may be applied to them; local-space
        # ones have not, and want the whole model-view. Choosing the matrix here
        # keeps the shader free of a branch it would take per vertex.
        view = mode.getModelView() if self.worldSpace else mode.matrix
        look = self.look()
        frames = self.frameOf() if look.frames is not None else None
        self._gl.draw(pool.instances(colors=colors, frames=frames), look, mode, view)

    def dispose(self) -> None:
        """Release the GL objects this emitter owns."""
        renderer, self._gl = self._gl, None
        if renderer is not None:
            renderer.dispose()
        if self._texture is not None:
            self._texture.delete()
            self._texture = None


def _rotation(matrix: np.ndarray) -> np.ndarray:
    """The rotation of a row-vector matrix, with its scale divided out"""
    turn = np.asarray(matrix, dtype=np.float64)[:3, :3]
    lengths = np.linalg.norm(turn, axis=1, keepdims=True)
    return np.asarray(turn / np.where(lengths > 0.0, lengths, 1.0))


#: Starting points for the effects this system exists to draw.  A preset is a
#: set of field values and nothing more, so anything it does can be done by hand
#: -- but an explosion should be one line, not twenty, and these are what the
#: numbers for one actually look like.
PRESETS: dict[str, dict[str, Any]] = {
    'explosion': dict(
        rate=0.0, burst=180, maxParticles=256, lifetime=0.9, lifetimeVariation=0.5,
        direction=(0.0, 1.0, 0.0), speed=9.0, speedVariation=0.7, spread=math.pi,
        gravity=(0.0, -3.0, 0.0), drag=2.5,
        size=0.9, endSize=0.05, sizeVariation=0.5,
        color=(1.0, 0.9, 0.5), endColor=(0.8, 0.15, 0.0),
        alpha=1.0, endAlpha=0.0, blending='additive'),
    'fire': dict(
        rate=140.0, burst=0, maxParticles=400, lifetime=1.1, lifetimeVariation=0.4,
        direction=(0.0, 1.0, 0.0), speed=1.6, speedVariation=0.4, spread=0.35,
        gravity=(0.0, 1.4, 0.0), drag=1.2,
        size=0.5, endSize=0.05, sizeVariation=0.4, spin=1.5,
        color=(1.0, 0.85, 0.35), endColor=(0.7, 0.08, 0.0),
        alpha=0.9, endAlpha=0.0, blending='additive'),
    'smoke': dict(
        rate=28.0, burst=0, maxParticles=200, lifetime=4.0, lifetimeVariation=0.4,
        direction=(0.0, 1.0, 0.0), speed=0.7, speedVariation=0.5, spread=0.5,
        gravity=(0.0, 0.35, 0.0), drag=0.6,
        size=0.4, endSize=2.4, sizeVariation=0.4, spin=0.5,
        color=(0.35, 0.35, 0.38), endColor=(0.12, 0.12, 0.14),
        alpha=0.45, endAlpha=0.0, blending='alpha'),
    'sparks': dict(
        rate=0.0, burst=60, maxParticles=128, lifetime=0.7, lifetimeVariation=0.6,
        direction=(0.0, 1.0, 0.0), speed=6.0, speedVariation=0.8, spread=math.pi / 2,
        gravity=(0.0, -12.0, 0.0), drag=0.3,
        size=0.09, endSize=0.01, sizeVariation=0.5,
        color=(1.0, 0.95, 0.7), endColor=(1.0, 0.4, 0.05),
        alpha=1.0, endAlpha=0.0, blending='additive'),
    'trail': dict(
        rate=90.0, burst=0, maxParticles=200, lifetime=1.0, lifetimeVariation=0.3,
        direction=(0.0, 0.0, 0.0), speed=0.0, spread=0.0,
        gravity=(0.0, 0.4, 0.0), drag=1.5,
        size=0.25, endSize=0.9, sizeVariation=0.4,
        color=(0.7, 0.7, 0.75), endColor=(0.2, 0.2, 0.22),
        alpha=0.5, endAlpha=0.0, blending='alpha'),
    # Stylised rather than realistic, on purpose: bright, brief and readable
    # across a room at speed is what this feedback is for.
    'impact': dict(
        rate=0.0, burst=40, maxParticles=96, lifetime=0.45, lifetimeVariation=0.5,
        direction=(0.0, 1.0, 0.0), speed=4.5, speedVariation=0.7, spread=1.2,
        gravity=(0.0, -9.0, 0.0), drag=1.0,
        size=0.18, endSize=0.02, sizeVariation=0.6,
        color=(1.0, 0.35, 0.3), endColor=(0.45, 0.02, 0.02),
        alpha=1.0, endAlpha=0.0, blending='additive'),
}


def preset(name: str, **overrides: Any) -> ParticleEmitter:
    """A :class:`ParticleEmitter` from a named preset, with fields overridden.

    Raises:
        KeyError: for a name that is not a preset.  Falling back to a default
            would give an effect that silently looks nothing like what was
            asked for, which is harder to notice than an exception.
    """
    if name not in PRESETS:
        raise KeyError('no particle preset named %r; have %s'
                       % (name, ', '.join(sorted(PRESETS))))
    fields = dict(PRESETS[name])
    fields.update(overrides)
    return ParticleEmitter(**fields)
