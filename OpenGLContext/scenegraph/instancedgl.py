"""Small GL helpers shared by the terrain and vegetation scenegraph nodes.

These nodes drive raw core-profile GL inside their ``render()`` (VAOs, instanced
draws, array textures) rather than going through the pass's
shader programs, so they need a couple of utilities the rest of the scenegraph doesn't:
compile a standalone program from files under :data:`SHADER_DIR`, upload a
2D texture, and draw with the program in a shared draw of several views
(:class:`ViewPrograms`, :func:`view_copies`). Kept here so ``terrain`` and
``vegetation`` share one copy.
"""
import os
import logging
import weakref
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np
from PIL import Image
from OpenGLContext.scenegraph.cutout import bleed_colour
from OpenGLContext.render import programs as render_programs
from OpenGLContext.render import resources
from OpenGLContext.render.device import (
    BufferHint, BufferUsage, FilterMode, MipmapMode, SamplerDescription, TextureFormat, VertexFormat, WrapMode,
)

from OpenGLContext import contextresources
from OpenGLContext.passes import frameblocks
from OpenGLContext.scenegraph.fog import FOG_DENSITY
from OpenGLContext.scenegraph.walk import reachable

log = logging.getLogger(__name__)

# OpenGLContext/shaders (this file lives in OpenGLContext/scenegraph/).
SHADER_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'shaders')


#: The fog a layer is drawn in where the scene binds no Fog node: the engine's aerial
#: haze, as a (mode, density per metre, colour in linear light).
DEFAULT_FOG: "tuple[int, float, Sequence[float]]" = (FOG_DENSITY, 0.00016, (0.46, 0.58, 0.76))


def frame_fog(mode: Any) -> "tuple[int, float, Sequence[float]]":
    """The ``(mode, density, colour)`` this frame's instanced layers are fogged by.

    The scene's bound Fog node, as the pass hands it to every other shader, or
    :data:`DEFAULT_FOG` where the scene binds none. A bound Fog with no visible range is
    no fog.
    """
    framed = getattr(mode, 'frameFog', None)
    if callable(framed):
        asked = framed()
        return DEFAULT_FOG if asked is None else asked
    current = getattr(mode, 'currentFog', None)
    path = current() if current is not None else None
    if path is None:
        return DEFAULT_FOG
    found: "tuple[int, float, Sequence[float]]" = path[-1].fogParameters(path.transformMatrix())
    return found


def upload_fog(fog: "tuple[int, float, Sequence[float]]") -> None:
    """Make ``fog``, a :func:`frame_fog` answer, the fog the programs that follow read."""
    frameblocks.commit_fog(*fog)


def load_program(vert_name: str, frag_name: str) -> int:
    """Compile a program from two shader files under :data:`SHADER_DIR`.

    The program is not validated at link. Validation reports whether the program can run against
    the *current* GL state, and every sampler uniform reads unit 0 until a draw
    assigns it: a program that mixes sampler types -- the terrain's
    ``sampler2DArray`` layers alongside its ``sampler2D`` control and shadow maps
    -- then trips "active samplers with a different type refer to the same texture
    image unit" and the whole node disables itself. The real units are set per
    draw with ``glUniform1i``, so validation only means anything right before a
    draw, not at link; a genuine link failure is still raised on ``GL_LINK_STATUS``.
    """
    from OpenGLContext.passes.shadersource import preprocess_shader
    return render_programs.build_program(
        vertex=preprocess_shader(vert_name), fragment=preprocess_shader(frag_name),
        label='%s/%s' % (vert_name, frag_name)).id


class ViewPrograms:
    """A node's own program, and the same program compiled for shared draws.

    A pass draws a shape once for several views by compiling the program for
    that many views (:func:`OpenGLContext.passes.shaderpass.link_program`); a
    node that brings its own program does the same with this. :meth:`for_mode`
    answers the program the draw in progress wants: the one a single view
    draws with, or the form for the views and strategy the pass's own programs
    are compiled for at the moment. Each form is compiled the first time it is
    asked for and kept. ``setup`` is called with the program whenever a form is
    made, for what is set on the program once (its sampler units). ``position`` is
    the vertex stage's eye-space position, which a geometry stage projects to each view.

    The shaders include ``_multiview_inc.glsl`` and end their vertex stage by
    calling ``routeToView`` under ``MULTIVIEW_VERTEX``.
    """

    def __init__(self, vert: str, frag: str, base: int,
                 setup: Optional[Callable[[int], None]] = None,
                 position: str = 'vEyePos') -> None:
        self.vert, self.frag = vert, frag
        self.setup = setup
        self.position = position
        self._forms: dict[tuple[str, int, bool], Optional[int]] = {('', 0, False): int(base)}

    @staticmethod
    def shared(mode: Any) -> tuple[str, int]:
        """The strategy and view count the draw in progress is shared across."""
        shader = getattr(mode, 'shader_program', None)
        views = int(getattr(shader, 'program_set', 0) or 0)
        return (str(getattr(shader, 'program_strategy', '') or ''), views) if views else ('', 0)

    def for_mode(self, mode: Any) -> Optional[int]:
        """The program to draw with now; None where it would not compile.

        While the pass writes the G-buffer the program is the one compiled with ``LAYER_GBUFFER``
        (``_layer_gbuffer_inc.glsl``).
        """
        key = (*self.shared(mode), bool(getattr(mode, '_gbuffer_active', False)))
        if key not in self._forms:
            self._forms[key] = self._build(*key)
        return self._forms[key]

    def _build(self, strategy: str, views: int, gbuffer: bool = False) -> Optional[int]:
        from OpenGLContext.passes.shaderpass import link_program
        from OpenGLContext.passes.shadersource import preprocess_shader
        defines = ['#define LAYER_GBUFFER 1'] if gbuffer else None
        try:
            program = int(link_program(preprocess_shader(self.vert),
                                       preprocess_shader(self.frag, defines), False,
                                       views, strategy, position=self.position))
        except Exception as err:
            log.error('%s/%s would not compile for %d views drawn by the %s strategy: %s',
                      self.vert, self.frag, views, strategy, err)
            return None
        if self.setup is not None:
            self.setup(program)
        return program

    @staticmethod
    def apply_views(mode: Any) -> None:
        """Say which views the draw reaches, in a shared draw."""
        shader = getattr(mode, 'shader_program', None)
        if not getattr(shader, 'program_set', 0):
            return
        frameblocks.commit_view_route(int(getattr(shader, 'view_mask', 0)),
                                      str(getattr(shader, 'program_strategy', '')))

    def programs(self) -> Iterator[int]:
        """Every form compiled, for disposal."""
        for form in self._forms.values():
            if form is not None:
                yield form


@contextmanager
def view_copies(mode: Any, locations: Sequence[int]) -> Iterator[int]:
    """How many times over to instance a draw, with its instance data made to fit.

    In a shared draw by the ``vertex`` strategy each instance is drawn once per
    view, so each per-instance attribute (at ``locations``, on the bound
    vertex array) advances once every that-many copies. Answers the
    multiplier: 1 outside such a draw.
    """
    copies = int(getattr(mode, 'viewCopies', 0) or 0)
    if copies <= 1:
        yield 1
        return
    for location in locations:
        resources.set_bound_attribute_divisor(location, copies)
    try:
        yield copies
    finally:
        for location in locations:
            resources.set_bound_attribute_divisor(location, 1)


def rgba_image(source: Any) -> Image.Image:
    """``source``, a filesystem path or a decoded ``PIL.Image``, as an RGBA picture."""
    return (source if isinstance(source, Image.Image) else Image.open(source)).convert("RGBA")


def texture_rgba(source: Any, clamp: bool = True, mipmap: bool = True,
                 srgb: bool = False, cutout: bool = False) -> Any:
    """Upload an RGBA texture; mipmapped + trilinear by default.

    ``source`` is a filesystem path or an already-decoded ``PIL.Image``. Accepting
    an in-memory image lets a texture embedded in an asset (e.g. a GLB's baked-in
    PNG) upload without first writing a file beside the asset -- a write that fails
    on a read-only install. ``srgb`` stores an albedo/colour texture as
    an sRGB format so the hardware decodes it to linear on sample (and filters
    and mip-averages in linear), letting the shader drop its ``pow(rgb, 2.2)``; leave
    it False for data textures (control/normal/roughness maps) that are already linear.
    ``cutout`` says the alpha cuts the picture out, and colours the transparent pixels
    so that mipmaps keep its colour (:mod:`~OpenGLContext.scenegraph.cutout`).

    Answers the texture object (:class:`~OpenGLContext.render.resources.TextureObject`),
    left bound to the active unit; its ``id`` is the GL name."""
    im = rgba_image(source)
    if cutout:
        im = bleed_colour(im)
    texture = resources.new_texture()
    texture.specify(im.width, im.height, TextureFormat.RGBA8_SRGB if srgb else TextureFormat.RGBA8_UNORM,
                    np.asarray(im))
    wrap = WrapMode.CLAMP_TO_EDGE if clamp else WrapMode.REPEAT
    if mipmap:
        texture.generate_mipmaps()
    texture.set_sampling(SamplerDescription(
        FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.LINEAR if mipmap else MipmapMode.NONE, wrap, wrap))
    return texture


#: How many floats one instance carries, and where each part of it starts. The
#: instanced vegetation nodes all pack the same row -- a ``vec4`` transform
#: (x, y, z, yaw), a ``float`` height scale, and a ``float`` shade -- so one
#: layout serves the cards, the clumps and the near meshes alike, and anything
#: that can place a plant can also say how much sun reaches it.
INSTANCE_FLOATS = 6
INSTANCE_STRIDE = INSTANCE_FLOATS * 4


def setup_instance_attribs(vao: Any, buffer: Any, loc_xform: int, loc_scale: int,
                           loc_shade: int) -> None:
    """Feed the per-instance attributes of ``vao`` from ``buffer``.

    Each attribute advances once per instance (divisor 1). See
    :data:`INSTANCE_FLOATS` for the row."""
    vao.attribute(loc_xform, buffer, VertexFormat.FLOAT32X4, INSTANCE_STRIDE, 0, 1)
    vao.attribute(loc_scale, buffer, VertexFormat.FLOAT32, INSTANCE_STRIDE, 16, 1)
    vao.attribute(loc_shade, buffer, VertexFormat.FLOAT32, INSTANCE_STRIDE, 20, 1)


def instance_rows(positions: Any, yaws: Any, scales: Any,
                  shades: Any = None) -> "np.ndarray":
    """One instanced field's per-instance data, in the shared layout.

    ``shades`` is how much of the sun reaches each instance, in [0, 1]; left
    out, every instance is in full sun, which is what a caller with nothing to
    say about the light means. Arrays that are the columns of one set of rows, as
    :func:`instance_columns` makes them, are answered with those rows and not a copy.
    """
    whole = _rows_of(positions, yaws, scales, shades)
    if whole is not None:
        return whole
    points = np.asarray(positions, np.float32).reshape(-1, 3)
    count = len(points)
    if not count:
        return np.zeros((0, INSTANCE_FLOATS), np.float32)
    parts = [points,
             np.asarray(yaws, np.float32).reshape(count, 1),
             np.asarray(scales, np.float32).reshape(count, 1)]
    if shades is None:
        parts.append(np.ones((count, 1), np.float32))
    else:
        lit = np.asarray(shades, np.float32).reshape(-1)
        if len(lit) != count:
            raise ValueError(
                "%d instances need %d shades, not %d" % (count, count, len(lit)))
        parts.append(lit[:, None])
    return np.concatenate(parts, 1).astype(np.float32)


def instance_columns(positions: Any, yaws: Any, scales: Any, shades: Any
                     ) -> "tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]":
    """The four arrays as columns of the rows :func:`instance_rows` makes of them.

    For a thread that prepares a set: the thread that stages these columns finds the rows made.
    """
    rows = instance_rows(positions, yaws, scales, shades)
    return rows[:, :3], rows[:, 3], rows[:, 4], rows[:, 5]


def _rows_of(*columns: Any) -> "Optional[np.ndarray]":
    """The rows ``columns`` are positions, yaws, scales and shades of; None where they are not all the columns of one set."""
    rows = getattr(columns[0], 'base', None)
    if not isinstance(rows, np.ndarray) or rows.dtype != np.float32 or rows.ndim != 2 or rows.shape[1] != INSTANCE_FLOATS \
            or not rows.flags.c_contiguous or not len(rows):
        return None
    start = rows.__array_interface__['data'][0]
    for column, at, shape in zip(columns, (0, 3, 4, 5), ((len(rows), 3), *((len(rows),),) * 3), strict=True):
        if not isinstance(column, np.ndarray) or column.dtype != np.float32 or column.shape != shape \
                or column.strides[0] != rows.strides[0] or column.strides[-1] != (4 if at == 0 else rows.strides[0]) \
                or column.__array_interface__['data'][0] != start + 4 * at:
            return None
    return rows


class InstanceBuffer:
    """A GL array buffer that restreams per-instance data without per-frame reallocation.

    A camera-following field restreams its instances every frame. Reallocating the
    store to a new size each time churns driver memory, so the store grows only when a
    frame's instance count exceeds capacity; otherwise the live prefix is rewritten.

    A buffer rewritten every frame is also read by the previous frame's still-in-flight
    draw, so a plain ``glBufferSubData`` into it blocks until that draw drains (an
    implicit sync — visible as a per-frame stall). The rewrite therefore *orphans*
    first: ``glBufferData(capacity, None)`` hands back fresh storage for the new frame
    and lets the driver retire the old storage when the draw reading it finishes, so
    the write never waits. :attr:`id` is stable so it can be wired into a VAO once at
    setup, and :attr:`count` is the live instance count for the instanced draw."""
    def __init__(self) -> None:
        self.buffer = resources.create_buffer(BufferUsage.VERTEX | BufferUsage.STORAGE, hint=BufferHint.DYNAMIC)
        self.id = self.buffer.id
        self.capacity = 0   # allocated bytes
        self.count = 0      # live instances

    def upload(self, rows: Any) -> None:
        """Stream ``rows`` (an (N, k) float32 instance array, possibly empty)."""
        rows = np.ascontiguousarray(rows, np.float32)
        self.count = len(rows)
        if rows.nbytes > self.capacity:
            self.buffer.replace(rows)
            self.capacity = rows.nbytes
        elif rows.nbytes:
            self.buffer.replace(size=self.capacity)  # orphan
            self.buffer.write(rows)

    def delete(self) -> None:
        delete_gl(buffers=[self.id])


class GLLayer:
    """A node that draws through GL objects it makes itself, at its first draw.

    The terrain, vegetation and particle nodes are layers of this kind. Two
    attributes decide whether one draws:

    :attr:`drawn` is the application's switch. Set it False and the node draws
    nothing and casts nothing, and makes no GL objects it has not already made;
    set it True again and it draws from the next frame. A profiling run leaves
    one layer out this way, and a settings screen hides one.

    :attr:`failed` says the node's GL objects could not be made -- a shader this
    driver will not compile, a texture format it does not have. The failure is
    logged once and the node draws nothing from then on, so the layer goes
    missing on hardware that cannot draw it instead of taking the frame down.

    A subclass implements :meth:`_init_gl`, which makes its GL objects and sets
    ``_gl`` to something other than None, and calls :meth:`ensure_gl` before
    each draw.

    The objects belong to the context they were made in. :meth:`dispose` is called
    as that context is lost, while it is current; where the context is lost without
    being current its objects are dropped without being deleted, since a name deleted
    in another context is somebody else's. A node drawn in a second context is made
    there again, and the first context's objects are not deleted until that context
    is lost.
    """

    #: Whether the node draws; the application's switch.
    drawn: bool = True
    #: Whether making the node's GL objects failed, after which it never draws.
    failed: bool = False
    #: The node's GL objects, None until :meth:`_init_gl` has made them.
    _gl: Any = None
    #: The context they were made in.
    _gl_context: Any = None

    def _init_gl(self) -> None:
        """Make the node's GL objects and set ``_gl``. GL thread."""
        raise NotImplementedError

    def dispose(self) -> None:
        """Delete the node's GL objects, with its context current.

        The next draw makes them again.  Calling it twice is calling it once.
        """
        raise NotImplementedError

    def ensure_gl(self) -> bool:
        """Whether the node is to draw now, making its GL objects if need be."""
        if not self.drawn or self.failed:
            return False
        context = contextresources.context_key()
        if self._gl is not None and self._gl_context != context:
            # Made in another context, where its names mean nothing, or are somebody
            # else's: drawn here, they are made again, and the old ones are left to
            # the context they belong to.
            self._gl = None
        if self._gl is None:
            self._gl_context = context
            try:
                self._init_gl()
            except Exception as err:
                self.failed = True
                log.warning("%s not drawn: GL init failed: %s", type(self).__name__, err,
                            exc_info=err)
                return False
            _LAYERS.add(self)
        return True

    def _context_lost(self) -> None:
        """Delete the node's objects if their context is current, and forget them either way."""
        if self._gl is not None and contextresources.deletable():
            try:
                self.dispose()
            except Exception as err:
                log.debug("%s not disposed as its context was lost: %s", type(self).__name__, err, exc_info=err)
        self._gl = None
        self._gl_context = None


#: The layers holding GL objects, so the loss of their context reaches them.
_LAYERS: "weakref.WeakSet[GLLayer]" = weakref.WeakSet()


def _layers_lost() -> None:
    """Tell each layer made in the context being lost that it is gone."""
    gone = contextresources.context_key()
    for layer in list(_LAYERS):
        if layer._gl_context == gone:
            layer._context_lost()


contextresources.on_context_lost(_layers_lost)


def dispose_subtree(root: Any) -> None:
    """Delete the GL objects of every node under ``root`` that makes its own.

    Through ``children`` and a Shape's ``geometry``, where the terrain and
    vegetation nodes sit.  With the context they were drawn in current: a
    world taken out of a scene that goes on being drawn leaves them allocated
    otherwise, since no pass owns them.
    """
    for node in reachable(root, ('children', 'geometry')):
        dispose = getattr(node, 'dispose', None)
        if callable(dispose):
            dispose()


def _delete(item: Any, by_name: Any) -> None:
    """Delete a resource object, or a GL name through ``by_name``; a failure is logged and not raised."""
    try:
        if hasattr(item, 'delete'):
            item.delete()
        else:
            by_name([item])
    except Exception as err:
        log.debug("Deleting %r failed: %s", item, err)


def delete_gl(vaos: Iterable[Any] = (), buffers: Iterable[Any] = (),
              textures: Iterable[Any] = (), programs: Iterable[int] = ()) -> None:
    """Delete GL objects, tolerating already-freed handles / no current context.

    A vertex array, buffer or texture is a resource object or a GL name."""
    for vao in vaos:
        _delete(vao, resources.delete_vertex_arrays)
    for buf in buffers:
        _delete(buf, resources.delete_buffers)
    for tex in textures:
        _delete(tex, resources.delete_textures)
    for prog in programs:
        try:
            render_programs.delete_program(prog)
        except Exception as err:
            log.debug("Deleting program %r failed: %s", prog, err)
