"""What a rendering API can do: one object every pass asks.

A :class:`RenderCapabilities` is made from three strings the driver reports
(``GL_VERSION``, ``GL_SHADING_LANGUAGE_VERSION`` and the extension names) and a
dictionary of numeric limits.  Nothing in it touches a graphics API, so a test
builds an ES 3.0 device, an ES 3.2 device or a desktop 4.1 device from
literals; :meth:`RenderCapabilities.detect` asks the current
:class:`~OpenGLContext.render.backend.Backend` to read its context.

Code asks for a named **feature** (``caps.has('compute')``) and never compares
a version number.  A feature is present when the API's version reaches the
release that made it core, or when any extension that provides it is listed.
The rules are the :data:`_RULES` table, one row per feature, so a feature the
engine starts to use is one more row.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Union

log = logging.getLogger(__name__)

__all__ = [
    'DriverReport',
    'FEATURES',
    'RenderCapabilities',
    'parse_glsl_version',
    'parse_version',
    'reset_detected',
]

Version = tuple[int, int]

#: One feature's rule for one API: the first version that has it as core
#: (``None`` where no version does) and the extensions that provide it earlier.
Rule = tuple[Optional[Version], tuple[str, ...]]

_NOWHERE: Rule = (None, ())

#: ``{feature: {api: rule}}``.  An API with no entry for a feature does not have
#: it at any version and through any extension.
_RULES: dict[str, dict[str, Rule]] = {
    # -- shader stages and shader resources
    'compute': {
        'gl': ((4, 3), ('GL_ARB_compute_shader',)),
        'gles': ((3, 1), ()),
    },
    'storage_buffers': {
        'gl': ((4, 3), ('GL_ARB_shader_storage_buffer_object',)),
        'gles': ((3, 1), ()),
    },
    'image_load_store': {
        'gl': ((4, 2), ('GL_ARB_shader_image_load_store',)),
        'gles': ((3, 1), ()),
    },
    'geometry_stage': {
        # GL_ARB_geometry_shader4 is a compatibility-profile extension with its own program calls, so it does not provide the core stage.
        'gl': ((3, 2), ()),
        'gles': ((3, 2), ('GL_EXT_geometry_shader', 'GL_OES_geometry_shader')),
    },
    'vertex_layer': {
        'gl': ((4, 6), ('GL_ARB_shader_viewport_layer_array', 'GL_AMD_vertex_shader_layer')),
        'gles': (None, ('GL_EXT_shader_viewport_index_layer', 'GL_NV_viewport_array2')),
    },
    'tessellation': {
        'gl': ((4, 0), ('GL_ARB_tessellation_shader',)),
        'gles': ((3, 2), ('GL_EXT_tessellation_shader', 'GL_OES_tessellation_shader')),
    },
    'clip_distance': {
        'gl': ((3, 0), ()),
        'gles': (None, ('GL_EXT_clip_cull_distance', 'GL_APPLE_clip_distance')),
    },
    'texture_gather': {
        'gl': ((4, 0), ('GL_ARB_texture_gather',)),
        'gles': ((3, 1), ()),
    },
    # -- draws
    'indirect_draw': {
        'gl': ((4, 0), ('GL_ARB_draw_indirect',)),
        'gles': ((3, 1), ()),
    },
    'multi_draw_indirect': {
        'gl': ((4, 3), ('GL_ARB_multi_draw_indirect',)),
        'gles': (None, ('GL_EXT_multi_draw_indirect',)),
    },
    'base_vertex': {
        'gl': ((3, 2), ('GL_ARB_draw_elements_base_vertex',)),
        'gles': ((3, 2), ('GL_EXT_draw_elements_base_vertex', 'GL_OES_draw_elements_base_vertex')),
    },
    'multi_draw': {
        'gl': ((1, 4), ()),
        'gles': (None, ('GL_EXT_multi_draw_arrays',)),
    },
    # -- textures, buffers and framebuffers
    'immutable_storage': {
        'gl': ((4, 2), ('GL_ARB_texture_storage',)),
        'gles': ((3, 0), ()),
    },
    'cube_map_array': {
        'gl': ((4, 0), ('GL_ARB_texture_cube_map_array',)),
        'gles': ((3, 2), ('GL_EXT_texture_cube_map_array', 'GL_OES_texture_cube_map_array')),
    },
    'framebuffer_texture': {
        'gl': ((3, 2), ()),
        'gles': ((3, 2), ()),
    },
    'texture_buffer': {
        'gl': ((3, 1), ('GL_ARB_texture_buffer_object',)),
        'gles': ((3, 2), ('GL_EXT_texture_buffer', 'GL_OES_texture_buffer')),
    },
    'border_clamp': {
        'gl': ((1, 3), ()),
        'gles': ((3, 2), ('GL_EXT_texture_border_clamp', 'GL_OES_texture_border_clamp')),
    },
    'float_render_target': {
        'gl': ((3, 0), ('GL_ARB_color_buffer_float',)),
        'gles': ((3, 2), ('GL_EXT_color_buffer_float',)),
    },
    'srgb_framebuffer_toggle': {
        'gl': ((3, 0), ('GL_ARB_framebuffer_sRGB', 'GL_EXT_framebuffer_sRGB')),
        'gles': (None, ('GL_EXT_sRGB_write_control',)),
    },
    'buffer_map_range': {
        'gl': ((3, 0), ('GL_ARB_map_buffer_range',)),
        'gles': ((3, 0), ()),
    },
    'timer_query': {
        'gl': ((3, 3), ('GL_ARB_timer_query',)),
        'gles': (None, ('GL_EXT_disjoint_timer_query',)),
    },
    # -- state
    'depth_clamp': {
        'gl': ((3, 2), ('GL_ARB_depth_clamp',)),
        'gles': (None, ('GL_EXT_depth_clamp',)),
    },
    'anisotropic_filtering': {
        'gl': ((4, 6), ('GL_ARB_texture_filter_anisotropic', 'GL_EXT_texture_filter_anisotropic')),
        'gles': (None, ('GL_EXT_texture_filter_anisotropic',)),
    },
    # -- calls that exist on desktop GL only; the ES form is in the plan's table
    'polygon_mode': {'gl': ((1, 0), ())},
    'get_tex_image': {'gl': ((1, 0), ())},
    'get_buffer_sub_data': {'gl': ((1, 5), ())},
    'draw_buffer': {'gl': ((1, 0), ())},
    'point_size_state': {'gl': ((1, 0), ())},
    'program_point_size': {'gl': ((3, 2), ())},
    'frag_data_location': {'gl': ((3, 0), ())},
    'read_depth': {'gl': ((1, 0), ())},
    'npot_textures': {'gl': ((2, 0), ('GL_ARB_texture_non_power_of_two',)), 'gles': ((3, 0), ())},
    'seamless_cube_toggle': {'gl': ((3, 2), ('GL_ARB_seamless_cube_map',))},
}

#: Every feature name, in the order of the table.
FEATURES: tuple[str, ...] = tuple(_RULES)

_VERSION = re.compile(r'(\d+)\.(\d+)')


def _text(raw: Any) -> str:
    if isinstance(raw, bytes):
        return raw.decode('latin-1')
    return '' if raw is None else str(raw)


def parse_version(raw: Union[str, bytes, None]) -> tuple[str, Version]:
    """``('gl' | 'gles', (major, minor))`` from a ``GL_VERSION`` string.

    Desktop strings start with the number (``4.6.0 NVIDIA 550.54``); ES strings
    start with ``OpenGL ES`` and then give it (``OpenGL ES 3.2 Mesa 25.2.8``).
    Anything without a version raises :class:`ValueError`.
    """
    text = _text(raw).strip()
    es = text.startswith('OpenGL ES')
    match = _VERSION.search(text) if es else _VERSION.match(text)
    if match is None:
        raise ValueError('no version in the GL version string %r' % (text,))
    return ('gles' if es else 'gl'), (int(match.group(1)), int(match.group(2)))


def parse_glsl_version(raw: Union[str, bytes, None]) -> int:
    """The shading-language version as the number a ``#version`` line carries.

    ``GL_SHADING_LANGUAGE_VERSION`` gives ``4.60 NVIDIA`` on desktop and
    ``OpenGL ES GLSL ES 3.20`` on ES: 460 and 320.
    """
    text = _text(raw).strip()
    match = _VERSION.search(text)
    if match is None:
        raise ValueError('no version in the shading language string %r' % (text,))
    return int(match.group(1)) * 100 + int(match.group(2).ljust(2, '0')[:2])


def _default_glsl_version(api: str, version: Version) -> int:
    """The GLSL a context of this version ships, for a device with no GLSL string."""
    if api == 'gles':
        return 100 if version < (3, 0) else version[0] * 100 + version[1] * 10
    older = {(2, 0): 110, (2, 1): 120, (3, 0): 130, (3, 1): 140, (3, 2): 150}
    if version in older:
        return older[version]
    return version[0] * 100 + version[1] * 10


def _has(api: str, version: Version, extensions: frozenset[str], feature: str) -> bool:
    core, provided_by = _RULES[feature].get(api, _NOWHERE)
    if core is not None and version >= core:
        return True
    return any(name in extensions for name in provided_by)


@dataclass(frozen=True)
class RenderCapabilities:
    """The API, version, shading language, extensions, limits and features of a device."""

    #: ``'gl'`` or ``'gles'``.
    api: str
    #: ``(major, minor)`` of the context.
    version: Version
    #: The ``#version`` number the context's shading language reports.
    glsl_version: int
    #: Every extension name the context lists.
    extensions: frozenset[str] = frozenset()
    #: Numeric limits, as sorted ``(name, value)`` pairs; read through :meth:`limit`.
    limit_items: tuple[tuple[str, int], ...] = ()
    #: Whether this came from a context rather than the fallback.
    detected: bool = field(default=False, compare=False)
    #: The names of the features this device has.
    features: frozenset[str] = field(default=frozenset(), compare=False)
    #: The driver's vendor and renderer strings (``GL_VENDOR`` and ``GL_RENDERER``), empty where the context reports none.
    vendor: str = field(default='', compare=False)
    renderer: str = field(default='', compare=False)
    #: The ``GL_VERSION`` string as the driver gave it, which names the profile and the driver's own build.
    version_text: str = field(default='', compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            'features',
            frozenset(
                name
                for name in _RULES
                if _has(self.api, self.version, self.extensions, name)
            ),
        )

    # -- construction -----------------------------------------------------
    @classmethod
    def from_strings(
        cls,
        version: Union[str, bytes],
        extensions: Iterable[Union[str, bytes]] = (),
        *,
        glsl: Union[str, bytes, None] = None,
        limits: Optional[Mapping[str, int]] = None,
        detected: bool = False,
        vendor: str = '',
        renderer: str = '',
    ) -> 'RenderCapabilities':
        """A device from what the driver would report, with no GL involved."""
        api, parsed = parse_version(version)
        number = (
            parse_glsl_version(glsl)
            if glsl
            else _default_glsl_version(api, parsed)
        )
        return cls(
            api=api,
            version=parsed,
            glsl_version=number,
            extensions=frozenset(_text(name) for name in extensions),
            limit_items=tuple(sorted((limits or {}).items())),
            detected=detected,
            vendor=vendor,
            renderer=renderer,
            version_text=_text(version),
        )

    @classmethod
    def detect(cls, force: bool = False, backend: Any = None) -> 'RenderCapabilities':
        """What the current context can do, asked once per context.

        ``force`` asks the driver again whatever was kept, for a caller
        that knows the context's answers have changed.  ``backend`` is the API
        of the context being asked about, for a caller that holds the context
        (``context.backend``); without it the calling thread's current backend
        answers.

        The answer is kept under the context that gave it, so a second
        window on a different driver gets its own.  With no context current the
        desktop 3.3 baseline comes back, marked not detected and not
        kept, so a caller that asks early gets the real answer once a
        context exists.  The reading is the current backend's
        (:func:`OpenGLContext.render.backend.current`).  A backend with no
        driver report (WebGPU) raises
        :class:`~OpenGLContext.render.device.DeviceUnavailable`, which is
        not answered with a baseline.
        """
        active = backend if backend is not None else _active_backend()
        try:
            handle = active.context_key()
        except Exception:  # noqa: BLE001 asked before the API has a platform; there is no context to key on
            handle = None
        key = None if handle is None else (active.api, handle)
        if key is not None and not force:
            cached = _DETECTED.get(key)
            if cached is not None:
                return cached
        caps = _query_driver(active, quiet=key is None)
        if caps.detected and key is not None:
            _announce_loss_once()
            _DETECTED[key] = caps
        return caps

    # -- questions --------------------------------------------------------
    def has(self, feature: str) -> bool:
        """Whether the device has the named feature; an unknown name is a ``KeyError``."""
        if feature not in _RULES:
            raise KeyError(feature)
        return feature in self.features

    def has_extension(self, name: str) -> bool:
        """Whether the context lists the extension, by its full name."""
        return name in self.extensions

    def limit(self, name: str, default: Optional[int] = None) -> Optional[int]:
        """The named numeric limit, or ``default`` where the device did not report it."""
        for key, value in self.limit_items:
            if key == name:
                return value
        return default


#: What each context turned out to be able to do, keyed by the API and the context.
_DETECTED: dict[Any, RenderCapabilities] = {}


def reset_detected() -> None:
    """Forget every context's capabilities, so the next ask reaches the driver."""
    _DETECTED.clear()


_announced = False


def _announce_loss_once() -> None:
    """Have :func:`_forget_lost` told when a context goes, at the first answer kept.

    Registered here and not at import: :mod:`OpenGLContext.contextresources` imports the backend module,
    which imports this one.
    """
    global _announced
    if not _announced:
        from OpenGLContext import contextresources

        contextresources.on_context_lost(_forget_lost)
        _announced = True


def _forget_lost() -> None:
    """Drop the answers kept for the context being torn down.

    A driver hands the handle of a destroyed context to the next one, which would otherwise be
    given the dead context's capabilities.
    """
    from OpenGLContext import contextresources

    key = contextresources.context_key()
    if key is None:
        return
    for kept in [kept for kept in _DETECTED if kept[1] == key.handle]:
        _DETECTED.pop(kept, None)


@dataclass(frozen=True)
class DriverReport:
    """What a context says about itself: the strings and numbers a backend reads from its driver.

    ``version`` is the ``GL_VERSION`` string, ``glsl`` the shading-language string where
    the context answers one, and ``limits`` the numeric limits by name (``max_texture_units``,
    ``max_texture_size`` and the rest ``limit()`` answers, and ``video_memory_kb`` where the
    driver reports its memory).  ``vendor`` and ``renderer`` are the driver's identifying strings.
    """

    version: Union[str, bytes]
    extensions: tuple[str, ...] = ()
    glsl: Union[str, bytes, None] = None
    limits: Mapping[str, int] = field(default_factory=dict)
    vendor: Union[str, bytes] = ''
    renderer: Union[str, bytes] = ''


_current_backend: Any = None


def _active_backend() -> Any:
    """The current backend; its module imports this one, so it is found at the first ask."""
    global _current_backend
    if _current_backend is None:
        from OpenGLContext.render.backend import current

        _current_backend = current
    return _current_backend()


def _query_driver(active: Any, quiet: bool = False) -> RenderCapabilities:
    """Read the current context through ``active``; the baseline where that cannot be done.

    ``quiet`` is for a thread with no context, where the baseline is the ordinary answer and is
    logged at debug level.  A :class:`~OpenGLContext.render.device.DeviceUnavailable` is raised.
    """
    try:
        report = active.read_driver()
        caps = RenderCapabilities.from_strings(
            report.version, report.extensions, glsl=report.glsl,
            limits=report.limits, detected=True,
            vendor=_text(report.vendor), renderer=_text(report.renderer),
        )
        log.info(
            'Render capabilities: %s %s.%s, GLSL %s, %d extensions, %d features',
            caps.api, caps.version[0], caps.version[1], caps.glsl_version,
            len(caps.extensions), len(caps.features),
        )
        return caps
    except Exception as err:  # noqa: BLE001 detection must not stop a frame; the baseline is the documented answer
        from OpenGLContext.render.device import DeviceUnavailable  # noqa: PLC0415 device imports this module

        if isinstance(err, DeviceUnavailable):
            raise
        log.log(logging.DEBUG if quiet else logging.WARNING,
                'Capability detection failed (%s); using the desktop 3.3 baseline', err)
        return RenderCapabilities.from_strings('3.3', limits={'max_texture_units': 16})
