"""What a GL context owns, and letting go of it when the context goes.

A GL object is a *name*, and the context that issued it is the only place that
name means anything.  So a cache holding one has to be keyed by the context --
which every cache here does.

Keying is not sufficient on its own.  The key is the context's handle, the
handle is an address, and a driver hands the same address out again for the
next context: a cache that keys on it and is never told the old context died
answers the new one with the dead one's names.  That is a black window, or a
GL_INVALID_OPERATION from a draw, and it happens only when an address is reused
-- which is to say occasionally, and nowhere near the code that caused it.

So a backend says when it is tearing a context down, with the context still
current, by calling :func:`context_lost`; anything holding that context's GL
objects registers a callback with :func:`on_context_lost` to hear about it.

    from OpenGLContext import contextresources

    contextresources.on_context_lost(drop_my_cached_objects)

The engine's own caches -- the render pass, the VRML97 programs, the text
renderers, the teapot's vertex arrays -- register themselves as they are
imported, so a backend only has to make the announcement.

Names that belong to an object rather than to a module -- a geometry node's
vertex array objects, a font's display lists -- are kept in a
:class:`ContextNames`, which holds each owner's names per context and deletes
them in the context that issued them, both when the owner is collected and
when the context is torn down.

A context made to share another's objects (a background upload thread's) ends
without taking them with it.  Whoever destroys it calls
:func:`shared_context_ended`, and the textures it made are the other
context's to delete from then on.
"""
from __future__ import annotations

import contextlib
import logging
import threading
import weakref
from collections.abc import Callable, Hashable, Iterable, Iterator
from typing import Any, Optional, cast

from OpenGLContext.render import backend as render_backend

log = logging.getLogger(__name__)

__all__ = [
    'ContextKey',
    'on_context_lost',
    'forget_context_lost',
    'context_lost',
    'shared_context_ended',
    'context_key',
    'current_handle',
    'deletable',
    'key_for',
    'ContextNames',
]

#: Callables to run as a context is destroyed, in the order they registered.
_callbacks: list[Callable[[], None]] = []

#: What :func:`context_key` hands :class:`ContextKey`, and nothing else does.
_ASKED = object()

#: On each thread, the context :func:`context_lost` is announcing by key while
#: it runs its callbacks, or None.
_announcing = threading.local()

#: The key a frame on this thread is drawing in, as it was when the frame began.
_frame = threading.local()

_UNSET = object()


class ContextKey:
    """The GL context that was current when :func:`context_key` was asked.

    What a per-context table is keyed on. It is made only by
    :func:`context_key`, so a table typed ``Dict[ContextKey, ...]`` cannot be
    handed an ``id()`` or a handle from somewhere else; the
    ``openglcontext_checks`` mypy plugin reports a construction written
    anywhere but here. Two keys are equal when they are for the same context.
    ``handle`` is the platform's own handle, unique only among live contexts,
    which is why a table keyed on it lets go as the context dies
    (:func:`on_context_lost`).
    """

    __slots__ = ('handle',)

    def __init__(self, handle: Hashable, key: object) -> None:
        if key is not _ASKED:
            raise TypeError('a ContextKey is made by contextresources.context_key, '
                            'not directly')
        self.handle = handle

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ContextKey) and other.handle == self.handle

    def __hash__(self) -> int:
        return hash((ContextKey, self.handle))

    def __repr__(self) -> str:
        return 'ContextKey(%r)' % (self.handle,)


def current_handle() -> Optional[Hashable]:
    """The platform's own handle for the GL context that is current, or ``None``.

    What PyOpenGL's dispatch is told a context by (``Context.bindContextResources``);
    a table keys on :func:`context_key` instead.
    """
    key = context_key()
    return None if key is None else key.handle


def context_key() -> Optional[ContextKey]:
    """The key of the GL context that is current, or ``None`` where none is.

    What every cache here keys on, and what a callback compares against to know
    whether the context going away is the one it holds objects for.  While
    :func:`context_lost` announces a context that is not current, the key of
    that context, so its callbacks find the entries to forget.
    """
    gone: Optional[ContextKey] = getattr(_announcing, 'gone', None)
    if gone is not None:
        return gone
    held = getattr(_frame, 'key', _UNSET)
    if held is not _UNSET:
        return cast('Optional[ContextKey]', held)     # a ContextKey or None, whichever the frame began with
    return _current_key()


@contextlib.contextmanager
def frame_key() -> Iterator[None]:
    """Answer :func:`context_key` from memory for the length of a frame.

    The key comes from a call into the driver's platform library, and a draw
    looks the context's entries up by it; a frame is drawn in one context, so
    the pass asks as the frame begins. A context announced as lost is still
    named by its own key.
    """
    previous = getattr(_frame, 'key', _UNSET)
    _frame.key = _current_key()
    try:
        yield
    finally:
        if previous is _UNSET:
            del _frame.key
        else:
            _frame.key = previous


def _current_key() -> Optional[ContextKey]:
    """The key of the context current on this thread, or ``None``."""
    try:
        handle = render_backend.current().context_key()
    except Exception:
        return None
    return None if handle is None else ContextKey(handle, _ASKED)


def key_for(handle: Hashable) -> ContextKey:
    """The key of the context whose platform handle is ``handle``, current or not.

    What a window system records while its context is current, for announcing
    its loss once it cannot be made current again.
    """
    return ContextKey(handle, _ASKED)


def deletable() -> bool:
    """Whether a cache may delete the GL names of the context being lost.

    False while :func:`context_lost` announces a context that is not current:
    a name deleted then is deleted in whichever context is current instead, so
    the cache forgets the entry and leaves the name to the dying context.
    """
    return getattr(_announcing, 'gone', None) is None


def on_context_lost(callback: Callable[[], None]) -> Callable[[], None]:
    """Call ``callback`` as each GL context is torn down.

    ``callback`` takes no arguments and is run with the dying context current,
    so it may delete GL objects as well as forget them, and
    :func:`context_key` tells it which context that is.  Registering the same
    callable twice registers it once.  Returns ``callback``, so this reads as a
    decorator where that suits.

    The registry holds a strong reference for the life of the process, which is
    right for the module-level caches that register at import.  A callback bound
    to an object that does not live that long has to be handed back with
    :func:`forget_context_lost`.
    """
    if callback not in _callbacks:
        _callbacks.append(callback)
    return callback


def forget_context_lost(callback: Callable[[], None]) -> bool:
    """Stop calling ``callback``; True if it was registered.

    Safe to call for one that was not, so an object tearing itself down need
    not remember whether it got as far as registering.
    """
    try:
        _callbacks.remove(callback)
    except ValueError:
        return False
    return True


def context_lost(gone: Optional[ContextKey] = None) -> None:
    """Tell every registered cache that a GL context is going away.

    With no argument it is the current context, and the caches delete its
    names: a backend calls it that way while the context is still current and
    its window still whole.  ``gone`` names a context that is not current (its
    window system could not make it current again): while the callbacks run,
    :func:`context_key` answers ``gone`` and :func:`deletable` False, so each
    cache forgets that context's entries without deleting a name in the
    context that is current.

    One cache raising must not stop the rest from being told, since what is
    left holding a dead context's names is what the next window will draw with,
    so a failure is logged and the round continues.
    """
    previous = getattr(_announcing, 'gone', None)
    _announcing.gone = gone
    try:
        for callback in list(_callbacks):
            try:
                callback()
            except Exception as err:
                log.warning(
                    "Releasing GL resources for a closing context failed in %r: %s",
                    getattr(callback, '__qualname__', callback), err,
                )
    finally:
        _announcing.gone = previous


def shared_context_ended(gone: ContextKey, survivor: Optional[ContextKey]) -> None:
    """``gone``, a context that shared its objects with ``survivor``, has been destroyed

    The names a :class:`ContextNames` made with ``shared=True`` holds for it
    become ``survivor``'s.  The rest are forgotten, as are all of them where
    ``survivor`` is None.  No GL call is made.  Nothing may be left under
    ``gone``: the driver gives its handle to a context made later, which would
    delete its own objects by the same names.
    """
    for names in list(_names):
        names.context_ended(gone, survivor if names.shared else None)


def _itself(entry: Any) -> Iterable[Any]:
    """An entry that is a GL name on its own."""
    return (entry,)


class _Held:
    """What one owner holds: for each context, its entries by key."""

    def __init__(self) -> None:
        self.by_context: dict[Optional[ContextKey], dict[Hashable, Any]] = {}


#: Every :class:`ContextNames`, which :func:`shared_context_ended` is passed to.
_names: 'weakref.WeakSet[ContextNames]' = weakref.WeakSet()


class ContextNames:
    """GL names objects hold in each context, deleted in the context that issued them.

    A name is an integer, or any object ``delete`` takes to delete one GL object (a resource
    object of :mod:`OpenGLContext.render.resources`, whose ``delete`` is the call).

    An owner keeps its entries per context, since a name means nothing outside
    the context that issued it: :meth:`entries` answers the owner's entries for
    the context current now, and ``names(entry)`` lists the GL names one entry
    holds (by default the entry is a name). The entries hang off the owner as
    its attribute ``attribute``.

    When an owner is collected its names are queued by context, since a
    finaliser runs on whichever thread the collector does and with whatever
    context is current there; ``delete(name)`` deletes each of them the next
    time :meth:`entries` or :meth:`collect` runs with that context current.
    When a context is torn down (:func:`context_lost`) every owner's names for
    it are deleted and forgotten.

    ``shared`` says the names are of objects that contexts made to share hold
    in common (textures and buffers; not vertex arrays or framebuffers), so
    they outlive a sharing context that made them
    (:func:`shared_context_ended`).

    Made once per kind of name, at module level: it registers with
    :func:`on_context_lost`, which holds it for the life of the process.

        _LISTS = ContextNames('_displayLists', lambda name: glDeleteLists(name, 1))

        lists = _LISTS.entries(font)          # this context's, made on first use
    """

    def __init__(self, attribute: str, delete: Callable[[Any], None],
                 names: Callable[[Any], Iterable[Any]] = _itself, shared: bool = False) -> None:
        self.attribute = attribute
        self.shared = shared
        self._delete = delete
        self._names = names
        #: Every owner's entries, so a lost context's can be found and deleted.
        self._holders: 'weakref.WeakSet[_Held]' = weakref.WeakSet()
        #: Names whose owner was collected, by the context that issued them,
        #: waiting for that context to be current. Appended from a finaliser,
        #: which may run on any thread, so guarded.
        self._orphans: dict[Optional[ContextKey], list[Any]] = {}
        self._lock = threading.Lock()
        _names.add(self)
        on_context_lost(self._context_lost)

    def entries(self, owner: Any) -> Optional[dict[Hashable, Any]]:
        """``owner``'s entries for the current context; None where it cannot hold any.

        Made on first use. The names collected owners left in this context are
        deleted first.
        """
        held: Optional[_Held] = getattr(owner, self.attribute, None)
        if held is None:
            held = _Held()
            try:
                setattr(owner, self.attribute, held)
                weakref.finalize(owner, self._orphaned, held)
            except (AttributeError, TypeError):
                return None
            self._holders.add(held)
        context = context_key()
        self.collect(context)
        return held.by_context.setdefault(context, {})

    def in_every_context(self, owner: Any) -> list[dict[Hashable, Any]]:
        """``owner``'s entries in every context that has some, the current one or not

        For a change to what the owner's entries were made from, which every
        context's entries then have to answer. Nothing is made for a context
        that has none, and no GL name is touched.
        """
        held: Optional[_Held] = getattr(owner, self.attribute, None)
        return [] if held is None else list(held.by_context.values())

    def collect(self, context: Optional[ContextKey] = None) -> None:
        """Delete the names collected owners left in ``context``, which is current.

        ``context`` defaults to :func:`context_key`.
        """
        if context is None:
            context = context_key()
        if not self._orphans.get(context):
            return
        with self._lock:
            names = self._orphans.pop(context, [])
        self._delete_all(names)

    def context_ended(self, gone: ContextKey, survivor: Optional[ContextKey]) -> None:
        """Move what is held for ``gone`` to ``survivor``, or forget it where that is None

        An owner that already has an entry of its own for ``survivor`` keeps
        that one, and the other's names are queued to be deleted there.
        """
        with self._lock:
            orphans = self._orphans.pop(gone, [])
            if survivor is not None and orphans:
                self._orphans.setdefault(survivor, []).extend(orphans)
        for held in list(self._holders):
            entries = held.by_context.pop(gone, None)
            if not entries or survivor is None:
                continue
            kept = held.by_context.setdefault(survivor, {})
            for key, entry in entries.items():
                if key not in kept:
                    kept[key] = entry
                    continue
                with self._lock:
                    self._orphans.setdefault(survivor, []).extend(self._names(entry))

    def _orphaned(self, held: _Held) -> None:
        """Queue a collected owner's names for deletion in their own contexts."""
        with self._lock:
            for context, entries in held.by_context.items():
                self._orphans.setdefault(context, []).extend(
                    name for entry in entries.values() for name in self._names(entry))
        held.by_context.clear()

    def _context_lost(self) -> None:
        """Forget every owner's names in the context going away, deleting them
        where that context is current (:func:`deletable`)."""
        context = context_key()
        delete = deletable()
        if delete:
            self.collect(context)
        else:
            with self._lock:
                self._orphans.pop(context, None)
        for held in list(self._holders):
            entries = held.by_context.pop(context, None)
            if entries and delete:
                self._delete_all(
                    [name for entry in entries.values() for name in self._names(entry)])

    def _delete_all(self, names: Iterable[Any]) -> None:
        for name in names:
            try:
                self._delete(name)
            except Exception:                   # pragma: no cover - a dying driver
                log.debug("Deleting GL name %r failed", name, exc_info=True)
