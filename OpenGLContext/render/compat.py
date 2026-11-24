"""The fixed-function pipeline: what the legacy render paths ask of the desktop OpenGL backend.

The compatibility profile exists to keep desktop OpenGL's fixed-function drawing working.  The
engine's own paths never use it: a scene is drawn through shaders on every API.  The nodes'
legacy branches (those taken when ``mode.shader_mode`` is false) and the compatibility render
pass state what they want here, in terms of what it does: a matrix stack operation, a lit
material, a polygon sent as immediate-mode vertices, arrays drawn from client memory, a display
list, a bitmap font drawn at the raster position.  No name in this module is an API constant.

Only the ``gl`` backend implements it (``backend.compat``, in
:mod:`OpenGLContext.backends.gl.compat`).  The ``gles`` and ``webgpu`` backends have no fixed-function
pipeline, and :func:`of` raises :class:`~OpenGLContext.render.device.DeviceUnavailable` for them.
A render pass finds its backend's verbs once and keeps them (``mode.compat``), so a legacy draw
costs one attribute read to reach them; code that holds no pass calls :func:`current`.

Each verb is one call on the API, or one loop of them inside the backend where the legacy path
would have made a Python call for every vertex.  This module imports no graphics API.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Any, Optional, Protocol

from OpenGLContext.render import backend as render_backend
from OpenGLContext.render.device import DeviceUnavailable

__all__ = [
    'ArrayKind',
    'Compat',
    'Face',
    'Feature',
    'Light',
    'MatrixStack',
    'MaterialComponent',
    'Primitive',
    'StateGroup',
    'TextureGeneration',
    'TextureCombine',
    'TextureFunction',
    'TextureSource',
    'current',
    'of',
    'of_mode',
]


class Face(enum.Enum):
    """The side of a surface a material or a draw applies to."""

    FRONT = 'front'
    BACK = 'back'
    FRONT_AND_BACK = 'front-and-back'


class MatrixStack(enum.Enum):
    """The matrix stack that matrix verbs act on."""

    MODELVIEW = 'modelview'
    PROJECTION = 'projection'
    TEXTURE = 'texture'


class Primitive(enum.Enum):
    """A primitive the fixed-function pipeline draws.

    The values are the numbers glTF and the ``polygonSides`` field of ``IndexedPolygons`` use for
    the modes they share: 0 points to 6 triangle fan, then 7 quads, 8 quad strip and 9 polygon.
    """

    POINTS = 0
    LINES = 1
    LINE_LOOP = 2
    LINE_STRIP = 3
    TRIANGLES = 4
    TRIANGLE_STRIP = 5
    TRIANGLE_FAN = 6
    QUADS = 7
    QUAD_STRIP = 8
    POLYGON = 9

    @classmethod
    def of(cls, value: Any) -> Primitive:
        """The primitive named by a number (as ``polygonSides`` and glTF modes give it) or by itself; ``ValueError`` for any other."""
        if isinstance(value, cls):
            return value
        try:
            return _PRIMITIVES[int(value)]
        except (KeyError, TypeError, ValueError):
            raise ValueError('%r is not a primitive mode' % (value,)) from None


_PRIMITIVES = {primitive.value: primitive for primitive in Primitive}


class ArrayKind(enum.Enum):
    """A vertex attribute the fixed-function pipeline reads from an array."""

    VERTEX = 'vertex'
    NORMAL = 'normal'
    COLOR = 'color'
    TEXCOORD = 'texcoord'


class Feature(enum.Enum):
    """A fixed-function capability that is switched on and off."""

    LIGHTING = 'lighting'
    COLOR_MATERIAL = 'color-material'
    NORMALIZE = 'normalize'
    POLYGON_STIPPLE = 'polygon-stipple'
    LINE_STIPPLE = 'line-stipple'
    POINT_SPRITE = 'point-sprite'
    FOG = 'fog'
    TEXTURE_GEN_S = 'texture-gen-s'
    TEXTURE_GEN_T = 'texture-gen-t'
    TEXTURE_GEN_R = 'texture-gen-r'
    TEXTURE_GEN_Q = 'texture-gen-q'
    # State that fixed-function draws set around the pipeline's own: it is set here, beside it,
    # because attribute stacks restore it behind the pipeline state cache.
    DEPTH_TEST = 'depth-test'
    DEPTH_CLAMP = 'depth-clamp'
    CULL_FACE = 'cull-face'
    BLEND = 'blend'


class StateGroup(enum.Flag):
    """A group of state an attribute push saves and a pop restores."""

    ENABLE = enum.auto()
    LIGHTING = enum.auto()
    CURRENT = enum.auto()
    DEPTH = enum.auto()
    POLYGON = enum.auto()
    POLYGON_STIPPLE = enum.auto()
    ALL = ENABLE | LIGHTING | CURRENT | DEPTH | POLYGON | POLYGON_STIPPLE


class MaterialComponent(enum.Enum):
    """The material properties a colour array can drive (``color_material``)."""

    AMBIENT = 'ambient'
    DIFFUSE = 'diffuse'
    AMBIENT_AND_DIFFUSE = 'ambient-and-diffuse'


class Light(enum.Enum):
    """A property of a light that is a plain list of numbers."""

    AMBIENT = 'ambient'
    DIFFUSE = 'diffuse'
    SPECULAR = 'specular'


class TextureGeneration(enum.Enum):
    """How a texture coordinate is generated from the vertex."""

    OBJECT_LINEAR = 'object-linear'
    EYE_LINEAR = 'eye-linear'
    REFLECTION_MAP = 'reflection-map'
    NORMAL_MAP = 'normal-map'
    SPHERE_MAP = 'sphere-map'


class TextureFunction(enum.Enum):
    """What the fixed-function texture unit does with the texture and the lit colour."""

    MODULATE = 'modulate'
    REPLACE = 'replace'
    DECAL = 'decal'
    ADD = 'add'
    ADD_SIGNED = 'add-signed'
    SUBTRACT = 'subtract'


class TextureSource(enum.Enum):
    """An input of a texture combiner."""

    TEXTURE = 'texture'
    PRIMARY_COLOR = 'primary-color'
    PREVIOUS = 'previous'


@dataclass(frozen=True, slots=True)
class TextureCombine:
    """A combiner: a function of one or two sources, for the colour or the alpha channel."""

    function: TextureFunction
    sources: tuple[TextureSource, ...]


class Compat(Protocol):
    """The fixed-function verbs of one backend; see the module docstring.

    A verb that takes a matrix takes a 4 by 4 NumPy array in the layout of the API's own stack:
    the engine's row-vector order, which is a column-major array when read by column.
    """

    # -- matrix stacks

    def matrix_mode(self, stack: MatrixStack) -> None:
        """Make ``stack`` the one the following matrix verbs act on."""

    def load_identity(self) -> None: ...

    def load_matrix(self, matrix: Any) -> None:
        """Replace the current matrix with ``matrix``, single or double precision as its dtype says."""

    def mult_matrix(self, matrix: Any) -> None:
        """Multiply the current matrix by ``matrix``, single or double precision as its dtype says."""

    def push_matrix(self) -> Any:
        """Push the current stack; the token that :meth:`pop_matrix` takes.

        Where the stack is full the current matrix is saved instead and the token carries it.
        """

    def pop_matrix(self, token: Any = None) -> None:
        """Pop what :meth:`push_matrix` pushed, or reload the matrix its token carries."""

    def get_matrix(self, stack: MatrixStack, double: bool = True) -> Any:
        """The current matrix of ``stack`` in double precision, or single where ``double`` is false."""

    def translate(self, x: float, y: float, z: float) -> None: ...
    def rotate(self, degrees: float, x: float, y: float, z: float) -> None: ...
    def scale(self, x: float, y: float, z: float) -> None: ...

    def orthographic(self, left: float, right: float, bottom: float, top: float, near: float, far: float) -> None:
        """Multiply the current matrix by an orthographic projection."""

    # -- state

    def push_attributes(self, groups: StateGroup = StateGroup.ALL) -> None:
        """Save the state in ``groups``; :meth:`pop_attributes` restores it."""

    def pop_attributes(self) -> None: ...

    def push_client_attributes(self) -> None:
        """Save the client array state (which arrays are enabled and where they point)."""

    def pop_client_attributes(self) -> None: ...

    def enable(self, feature: Feature) -> None: ...
    def disable(self, feature: Feature) -> None: ...

    def is_enabled(self, feature: Feature) -> bool: ...

    def set_front_face(self, clockwise: bool) -> None:
        """Wind front faces clockwise or counter-clockwise."""

    def set_cull_face(self, face: Face) -> None:
        """Cull the ``face`` side."""

    def set_depth_function(self, function: str) -> None:
        """Pass fragments by ``function``: ``'less'``, ``'lequal'`` or ``'always'``."""

    def set_depth_mask(self, write: bool) -> None: ...

    def depth_mask(self) -> bool:
        """Whether depth writes are on."""

    def set_blend_function(self, source: str, destination: str) -> None:
        """Blend by the named factors: ``'src-alpha'``, ``'one-minus-src-alpha'``, ``'one'`` or ``'zero'``."""

    def set_polygon_mode(self, line: bool) -> None:
        """Draw both faces as outlines (``line``) or filled."""

    def set_shade_model(self, smooth: bool) -> None: ...

    def set_point_size(self, size: float) -> None: ...

    def set_line_width(self, width: float) -> None: ...

    def set_line_stipple(self, factor: int, pattern: int) -> None: ...

    def set_polygon_stipple(self, pattern: Any) -> None:
        """Stipple filled polygons by ``pattern``, a 32 by 32 bit mask as 128 bytes."""

    def set_point_attenuation(self, minimum: float, maximum: float, distance: Any) -> None:
        """Size points by distance: clamp to ``minimum`` and ``maximum``, scale by the three ``distance`` coefficients."""

    def set_point_sprite(self, enabled: bool) -> None:
        """Give points texture coordinates across their square, or take them away."""

    # -- colour, material and lights

    def set_color(self, *components: float) -> None:
        """The colour of the vertices that follow: 3 or 4 components in 0 to 1."""

    def set_color_bytes(self, rgba: Any) -> None:
        """The colour of the vertices that follow, as four unsigned bytes."""

    def set_normal(self, x: float, y: float, z: float) -> None: ...

    def set_material(
        self, face: Face, *, ambient: Any = None, diffuse: Any = None, specular: Any = None,
        emission: Any = None, shininess: Optional[float] = None,
    ) -> None:
        """Set the properties given (RGBA arrays, and the specular exponent in 0 to 128) of ``face``."""

    def color_material(self, component: MaterialComponent) -> None:
        """Make the colour array or current colour drive ``component`` while :attr:`Feature.COLOR_MATERIAL` is on."""

    def light_model(self, *, two_sided: Optional[bool] = None, local_viewer: Optional[bool] = None) -> None: ...

    def set_light_enabled(self, index: int, enabled: bool) -> None:
        """Switch light ``index`` on or off: 0 is the first light, and a desktop program's ``GL_LIGHT0 + n`` is read as light ``n``."""

    def set_light_color(self, index: int, which: Light, rgba: Any) -> None: ...

    def set_light_position(self, index: int, position: Any) -> None:
        """Place light ``index`` at ``position`` (x, y, z, w: w 0 is a direction), in the eye frame of the current model-view matrix."""

    def set_light_attenuation(self, index: int, constant: float, linear: float, quadratic: float) -> None: ...

    def set_light_spot(self, index: int, direction: Any, cutoff_degrees: float, exponent: Optional[float] = None) -> None:
        """Make light ``index`` a spot along ``direction`` with the given cone half angle (180 for none)."""

    def set_clip_plane(self, index: int, plane: Any, enabled: bool = True) -> None:
        """Clip by user plane ``index``, given as (a, b, c, d) in the current eye frame, and switch it on."""

    def set_clip_plane_enabled(self, index: int, enabled: bool) -> None: ...

    def max_clip_planes(self) -> int: ...

    # -- texture environment

    def set_texture_function(self, function: TextureFunction) -> None:
        """Make the texture unit combine the texture with the lit colour by ``function``."""

    def set_texture_combiners(self, rgb: TextureCombine, alpha: TextureCombine) -> None:
        """Make the texture unit combine by ``rgb`` for colour and ``alpha`` for alpha."""

    def reset_texture_environment(self) -> None:
        """Put the texture unit back to modulating the texture with the lit colour."""

    def set_texture_generation(self, axis: str, mode: TextureGeneration, plane: Any = None) -> None:
        """Generate texture coordinate ``axis`` (``'s'``, ``'t'``, ``'r'`` or ``'q'``) by ``mode``; ``plane`` is its (a, b, c, d) for the linear modes.

        An eye plane is specified in the eye frame whatever the model-view matrix is.
        """

    def max_texture_units(self) -> int: ...

    def set_texture_clamp(self, clamp_s: bool, clamp_t: bool) -> None:
        """Clamp the bound 2D texture's ``s`` and ``t`` coordinates by the fixed-function clamp, on the axes asked.

        The compatibility profile's clamp keeps coordinates in [0, 1] and blends the border colour in
        at the edge. Clamping to the edge texel, which a sampler description can say, is the clamp a
        core profile has.
        """

    # -- immediate mode

    def draw_immediate(
        self, primitive: Primitive, positions: Any, normals: Any = None, colors: Any = None,
        texcoords: Any = None,
    ) -> None:
        """Draw ``positions`` (N by 2 or 3) as ``primitive``, one vertex at a time inside the backend.

        ``normals``, ``colors`` (3 or 4 columns) and ``texcoords`` (2 columns) are N rows, or
        ``normals`` and ``colors`` a single row that every vertex takes.
        """

    # -- arrays in client memory

    def set_array(self, kind: ArrayKind, data: Any, components: Optional[int] = None, stride: int = 0, double: bool = False) -> None:
        """Read ``kind`` from ``data`` (a NumPy array, a buffer object, or an address) and enable the array.

        ``components`` is the values to a vertex (3 for a position or a normal, 2 for a texture
        coordinate, 3 or 4 for a colour) where ``data`` does not say.
        """

    def disable_arrays(self, *kinds: ArrayKind) -> None: ...

    def draw_arrays(self, primitive: Primitive, first: int, count: int) -> None: ...

    def draw_elements(self, primitive: Primitive, indices: Any, count: Optional[int] = None) -> None:
        """Draw ``count`` (default all) of ``indices``, an unsigned 16 or 32 bit array, a buffer object or an address."""

    def interleaved_arrays(self, layout: str, data: Any) -> None:
        """Read the arrays from ``data`` as ``layout`` names them, for example ``'T2F_N3F_V3F'``."""

    # -- GLE

    def extrude_contour(self, points: Any, normals: Any, up: Any, spine: Any) -> None:
        """Sweep the closed contour ``points`` (N by 2, with ``normals``) along ``spine`` (a path of 3-D points) with GLE, joined raw.

        ``up`` is the direction the contour's y axis starts along.  ``ImportError`` where GLE is not installed.
        """

    # -- display lists

    def create_list(self) -> int:
        """A new display list's name; ``RuntimeError`` where the context has none to give."""

    def delete_list(self, name: int) -> None: ...
    def begin_list(self, name: int, execute: bool = False) -> None:
        """Record what is drawn until :meth:`end_list` into list ``name``; it is drawn as well where ``execute`` is true."""

    def end_list(self) -> None: ...
    def call_list(self, name: int) -> None: ...

    def call_lists(self, names: Any) -> None:
        """Call each display list of ``names`` (a sequence of names) in order."""

    # -- raster text and pictures

    def set_raster_position(self, x: float, y: float, z: float) -> None: ...

    def move_raster(self, dx: float, dy: float) -> None:
        """Advance the raster position by ``dx`` and ``dy`` pixels without drawing."""

    def draw_bitmap(self, width: int, height: int, origin: tuple[float, float], advance: tuple[float, float], bits: Any) -> None:
        """Draw a one-bit-per-pixel picture at the raster position, then advance it."""

    def draw_pixels(self, width: int, height: int, channels: int, data: Any) -> None:
        """Draw ``data``, 8-bit pixels of ``channels`` values (2 is luminance and alpha, 3 RGB, 4 RGBA), at the raster position."""

    def set_pixel_alignment(self, alignment: int) -> None:
        """Take rows of pixels from memory and write them back ``alignment`` bytes apart."""

    # -- fonts of the window toolkit and the platform

    def bitmap_font_width(self, font: str, character: int) -> int:
        """Pixels GLUT's bitmap ``font`` advances for ``character``.

        ``font`` is GLUT's name for it without the prefix: ``'8_BY_13'``, ``'9_BY_15'``,
        ``'TIMES_ROMAN_10'``, ``'TIMES_ROMAN_24'``, ``'HELVETICA_10'``, ``'HELVETICA_12'``
        or ``'HELVETICA_18'``.  A GLUT context must be current.
        """

    def draw_bitmap_font_character(self, font: str, character: int) -> None:
        """Draw ``character`` of GLUT's bitmap ``font`` at the raster position and advance it."""

    def current_device_context(self) -> Any:
        """The Windows device context of the window the current context draws in (WGL)."""

    def make_outline_glyph(self, device_context: Any, character: str, list_name: int, deviation: float, extrusion: float) -> tuple[float, float]:
        """Compile the outline of ``character`` in the font selected into ``device_context`` as polygons into display list ``list_name``.

        Returns the glyph's advance and its height.  Windows only.
        """

    def make_bitmap_glyph(self, device_context: Any, character: str, list_name: int) -> None:
        """Compile ``character`` in the font selected into ``device_context`` as a bitmap into display list ``list_name``.  Windows only."""

    def glut_teapot_available(self) -> bool:
        """Whether GLUT is installed to draw its teapot."""

    def draw_solid_teapot(self, size: float) -> None:
        """Draw GLUT's filled teapot, ``size`` across its body; ``ImportError`` where GLUT is not installed."""

    def draw_wire_teapot(self, size: float) -> None: ...


def of(backend: Any) -> Compat:
    """The fixed-function verbs of ``backend``; :class:`~OpenGLContext.render.device.DeviceUnavailable` where it has none.

    Only the ``gl`` backend has them.
    """
    verbs = getattr(backend, 'compat', None)
    if verbs is None:
        raise DeviceUnavailable(
            'the %s backend has no fixed-function pipeline; the compatibility profile is the gl backend only'
            % (getattr(backend, 'api', backend),))
    return verbs  # type: ignore[no-any-return]  # a backend's attribute is Any


def of_mode(mode: Any) -> Compat:
    """The verbs the render pass ``mode`` holds (``mode.compat``), or the current backend's where ``mode`` has none."""
    verbs = getattr(mode, 'compat', None)
    return verbs if verbs is not None else current()


def current() -> Compat:
    """The fixed-function verbs of the backend the calling thread draws with."""
    return of(render_backend.current())
