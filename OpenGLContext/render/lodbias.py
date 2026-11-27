"""The level-of-detail bias the mipmapped textures of a context are sampled with.

A frame resolved from a smaller scene (``temporalAA='taau'``) reads each material texture at a
coarser level than the resolved image needs, unless the lookups are biased by ``log2(renderScale)``.
A texture carries that bias as its own sampling state (``GL_TEXTURE_LOD_BIAS``), so a lookup in any
shader, the lit program's, the terrain's and the vegetation's, takes it with no change to the
shader and no call in the frame.

The registry is per context, and contexts made to share objects (a background upload thread's, which
makes textures the window's context draws with) are one. It holds every mipmapped texture a context's backend has given a
sampling description to, weakly, and the bias in force. :func:`apply` writes a new bias to each of
them, with their context current; a texture that is given its sampling later takes the bias in
force. :func:`noticed` is what the backend's resource kit calls for each such texture.
"""
from __future__ import annotations

import threading
import weakref
from collections.abc import Hashable
from typing import Any, Optional

__all__ = ['apply', 'bias', 'noticed', 'forget', 'share']

_lock = threading.Lock()
#: The bias in force and the textures that take it, by the handle of the context that owns them.
_biases: dict[Hashable, float] = {}
_textures: dict[Hashable, weakref.WeakSet[Any]] = {}
#: The context a context shares its objects with, for a context made to share (a background upload thread's).
_roots: dict[Hashable, Hashable] = {}
_heard = False


def _handle() -> Optional[Hashable]:
    """The handle of the context that is current, which a context's names are keyed by."""
    from OpenGLContext import contextresources  # noqa: PLC0415 contextresources imports the backend this is installed on
    global _heard
    if not _heard:
        _heard = True
        contextresources.on_context_lost(forget)
    return contextresources.current_handle()


def _group() -> Optional[Hashable]:
    """The context whose textures the current context's are: its own, or the one it shares objects with."""
    handle = _handle()
    return _roots.get(handle, handle)


def share(handle: Hashable, with_handle: Hashable) -> None:
    """Note that the context ``handle`` shares its textures with ``with_handle``: they take one bias."""
    with _lock:
        _roots[handle] = _roots.get(with_handle, with_handle)


def bias() -> float:
    """The bias the current context's mipmapped textures take: 0 where none was applied."""
    return _biases.get(_group(), 0.0)


def noticed(texture: Any) -> float:
    """Record a mipmapped ``texture`` of the current context; answers the bias it takes."""
    key = _group()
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
    key = _group()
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


def forget(handle: Optional[Hashable] = None) -> None:
    """Drop what is held for the context ``handle``, or the current context's: it is going away.

    A context that shared its objects with another is only unlinked; the one it shared with takes
    its textures, their bias and every link to it with it.
    """
    gone = handle if handle is not None else _handle()
    with _lock:
        if gone in _roots:
            del _roots[gone]
            return
        _biases.pop(gone, None)
        _textures.pop(gone, None)
        for linked in [linked for linked, root in _roots.items() if root == gone]:
            del _roots[linked]
