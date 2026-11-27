"""The level-of-detail bias the mipmapped textures of a context are sampled with.

A frame resolved from a smaller scene (``temporalAA='taau'``) reads each material texture at a
coarser level than the resolved image needs, unless the lookups are biased by ``log2(renderScale)``.
A texture carries that bias as its own sampling state (``GL_TEXTURE_LOD_BIAS``), so a lookup in any
shader, the lit program's, the terrain's and the vegetation's, takes it with no change to the
shader and no call in the frame.

The registry is per context. It holds every mipmapped texture a context's backend has given a
sampling description to, weakly, and the bias in force. :func:`apply` writes a new bias to each of
them, with their context current; a texture that is given its sampling later takes the bias in
force. :func:`noticed` is what the backend's resource kit calls for each such texture.
"""
from __future__ import annotations

import threading
import weakref
from collections.abc import Hashable
from typing import Any, Optional

__all__ = ['apply', 'bias', 'noticed', 'forget']

_lock = threading.Lock()
#: The bias in force and the textures that take it, by the key of the context they belong to.
_biases: dict[Hashable, float] = {}
_textures: dict[Hashable, weakref.WeakSet[Any]] = {}


def _key() -> Optional[Hashable]:
    from OpenGLContext import contextresources  # noqa: PLC0415 contextresources imports the backend this is installed on
    _hear_of_lost_contexts(contextresources)
    return contextresources.context_key()


_heard = False


def _hear_of_lost_contexts(contextresources: Any) -> None:
    """Have :func:`forget` called as a context is destroyed, once."""
    global _heard
    if not _heard:
        _heard = True
        contextresources.on_context_lost(forget)


def bias() -> float:
    """The bias the current context's mipmapped textures take: 0 where none was applied."""
    return _biases.get(_key(), 0.0)


def noticed(texture: Any) -> float:
    """Record a mipmapped ``texture`` of the current context; answers the bias it takes."""
    key = _key()
    with _lock:
        held = _textures.get(key)
        if held is None:
            held = _textures[key] = weakref.WeakSet()
        held.add(texture)
        return _biases.get(key, 0.0)


def apply(value: float) -> int:
    """Give every mipmapped texture of the current context the LOD bias ``value``; how many were written.

    Nothing is written where ``value`` is the bias already in force. The context is current, and
    the textures are left bound to the active unit one after another, so this is called where no
    draw has bound them for its own use: between frames.
    """
    key = _key()
    value = float(value)
    with _lock:
        if _biases.get(key, 0.0) == value:
            return 0
        _biases[key] = value
        held = list(_textures.get(key, ()))
    for texture in held:
        if texture.lod_bias != value:
            texture.set_lod_bias(value)
    return len(held)


def forget(key: Optional[Hashable] = None) -> None:
    """Drop what is held for the context ``key``, or the current context's: it is going away."""
    found = key if key is not None else _key()
    with _lock:
        _biases.pop(found, None)
        _textures.pop(found, None)
