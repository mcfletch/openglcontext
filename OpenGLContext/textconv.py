"""Text and bytes converted for callers that accept either: event names, URLs and embedded data."""
from __future__ import annotations

from typing import Any

__all__ = ['as_bytes', 'as_str']


def as_str(value: Any, encoding: str = 'utf-8') -> str:
    """``value`` as text: bytes are decoded, text is returned as it is, anything else goes through ``str``."""
    if isinstance(value, str):
        return value
    if isinstance(value, bytes):
        return value.decode(encoding)
    return str(value)


def as_bytes(value: Any, encoding: str = 'utf-8') -> bytes:
    """``value`` as bytes: text is encoded, bytes are returned untouched, anything else goes through ``str``."""
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return value.encode(encoding)
    return str(value).encode(encoding)
