"""What every GL-family backend reads from its driver, and the names it reads it by."""
from __future__ import annotations

from typing import Any

from OpenGLContext.render.capabilities import DriverReport, parse_version

__all__ = ['LIMITS', 'extension_names', 'read_report', 'software_renderer', 'text', 'video_memory_kb']

#: The limits a context is asked for, each with the name of the constant that asks for it.
LIMITS: tuple[tuple[str, str], ...] = (
    ('max_texture_units', 'GL_MAX_TEXTURE_IMAGE_UNITS'),
    ('max_texture_size', 'GL_MAX_TEXTURE_SIZE'),
    ('max_combined_texture_units', 'GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS'),
    ('max_array_texture_layers', 'GL_MAX_ARRAY_TEXTURE_LAYERS'),
    ('max_uniform_block_size', 'GL_MAX_UNIFORM_BLOCK_SIZE'),
    ('max_color_attachments', 'GL_MAX_COLOR_ATTACHMENTS'),
    ('max_draw_buffers', 'GL_MAX_DRAW_BUFFERS'),
    ('max_samples', 'GL_MAX_SAMPLES'),
    ('max_vertex_attribs', 'GL_MAX_VERTEX_ATTRIBS'),
    ('max_texture_buffer_size', 'GL_MAX_TEXTURE_BUFFER_SIZE'),
)


def text(raw: Any) -> str:
    """A driver string as text: bytes decoded as Latin-1, None as the empty string."""
    if isinstance(raw, bytes):
        return raw.decode('latin-1')
    return '' if raw is None else str(raw)


def extension_names(api: Any, api_error: type[Exception]) -> list[str]:
    """Every extension the current context lists, by the indexed query where it exists and the single string otherwise.

    ``api_error`` is the class the binding raises for an error in a call."""
    try:
        count = int(api.glGetIntegerv(api.GL_NUM_EXTENSIONS))
        listed = [text(api.glGetStringi(api.GL_EXTENSIONS, i)) for i in range(count)]
    except api_error:  # a context without indexed extension names lists them in one string
        listed = text(api.glGetString(api.GL_EXTENSIONS)).split()
    return [name for name in listed if name]


def software_renderer(renderer: str) -> bool:
    """Whether the ``GL_RENDERER`` string names one of Mesa's CPU rasterisers, llvmpipe or softpipe."""
    name = renderer.lower()
    return 'llvmpipe' in name or 'softpipe' in name


def video_memory_kb(api: Any, extensions: Any, api_error: type[Exception]) -> int:
    """The driver's total video memory in kilobytes, or 0 where it has none to report.

    ``GL_NVX_gpu_memory_info`` and ``GL_ATI_meminfo`` answer it.  A CPU rasteriser has no video
    memory and is not asked: Mesa 26.2's llvmpipe lists both extensions and fills in only the
    staging fields of their answer, so the totals read back are whatever was on its stack.
    """
    if software_renderer(_string(api, 'GL_RENDERER', api_error)):
        return 0
    try:
        if 'GL_NVX_gpu_memory_info' in extensions:
            kilobytes = int(api.glGetIntegerv(0x9048))  # GPU_MEMORY_INFO_TOTAL_AVAILABLE_MEMORY_NVX
            if kilobytes > 0:
                return kilobytes
        if 'GL_ATI_meminfo' in extensions:
            values = api.glGetIntegerv(0x87FC)  # TEXTURE_FREE_MEMORY_ATI: total first
            kilobytes = int(values[0]) if hasattr(values, '__len__') else int(values)
            if kilobytes > 0:
                return kilobytes
    except api_error:  # a driver that lists the extension and fails the query reports no memory
        pass
    return 0


def read_report(api: Any, label: str, api_error: type[Exception]) -> DriverReport:
    """What the current context of the binding ``api`` reports about itself.

    ``label`` names the API in the error raised where no context is current, and ``api_error``
    is the class the binding raises for an error in a call.  The numeric limits
    are those of :data:`LIMITS`, with ``max_viewports`` where the context has viewport arrays and
    ``video_memory_kb`` where the driver reports its memory.
    """
    version = api.glGetString(api.GL_VERSION)
    if not version:
        raise ValueError('no %s context is current' % (label,))
    limits: dict[str, int] = {}
    for name, constant in LIMITS:
        try:
            limits[name] = int(api.glGetIntegerv(getattr(api, constant)))
        except (api_error, AttributeError):  # a limit the API does not define stays unreported
            continue
    try:
        glsl = api.glGetString(api.GL_SHADING_LANGUAGE_VERSION)
    except api_error:  # older contexts do not answer; the version implies it
        glsl = None
    names = extension_names(api, api_error)
    memory = video_memory_kb(api, names, api_error)
    if memory:
        limits['video_memory_kb'] = memory
    if hasattr(api, 'GL_MAX_VIEWPORTS') and (
            parse_version(version)[1] >= (4, 1) or 'GL_ARB_viewport_array' in names):
        limits['max_viewports'] = int(api.glGetIntegerv(api.GL_MAX_VIEWPORTS))
    return DriverReport(
        version, tuple(names), glsl, limits,
        _string(api, 'GL_VENDOR', api_error), _string(api, 'GL_RENDERER', api_error))


def _string(api: Any, name: str, api_error: type[Exception]) -> str:
    try:
        return text(api.glGetString(getattr(api, name)))
    except api_error:  # a context that cannot name its driver reports an empty string
        return ''
