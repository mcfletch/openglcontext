"""What every GL-family backend reads from its driver, and the names it reads it by."""
from __future__ import annotations

from typing import Any

__all__ = ['LIMITS', 'text']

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
