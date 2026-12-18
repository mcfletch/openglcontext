"""What a pass works out for a path, kept for as long as the path is

A path (:class:`~OpenGLContext.scenegraph.nodepath.NodePath`) is a list, so it cannot key a dict,
and two paths along the same route compare equal, so an answer for one is not the answer for the
other. :class:`PathAnswers` finds an answer by the identity of the path it was made for. The entry
holds the path weakly, so it does not keep the nodes and geometry of a path that a streamed world
has dropped, and it goes when the path is freed.
"""
from __future__ import annotations

import weakref
from collections.abc import Callable
from typing import Any, Generic, Optional, TypeVar

from vrml import cache

__all__ = ['PathAnswers', 'matrix_holder']

Answer = TypeVar('Answer')

#: Where vrml's node paths keep the matrix `transformMatrix()` answers (vrml.vrml97.nodepath).
_MATRIX_KEY = ('matrix', True, True, True)


def matrix_holder(path: Any) -> Any:
    """The cache holder of ``path``'s world matrix, whose ``data`` is the matrix while it is current

    The holder is cleared when a transform above the path changes, so the matrix
    the path answers is the one it answered before while ``holder.data`` is it.
    None where the path has not been asked for its matrix.
    """
    found = cache.CACHE.get(id(path))  # noqa: OGC131 vrml's cache is keyed by id and the caller holds the path
    return None if found is None else found.get(_MATRIX_KEY)


class _Held:
    """Stands for a path that cannot be weakly referenced, which an entry then holds"""

    __slots__ = ('path',)

    def __init__(self, path: Any) -> None:
        self.path = path

    def __call__(self) -> Any:
        return self.path


class PathAnswers(Generic[Answer]):
    """Answers kept by the identity of the path each was made for"""

    __slots__ = ('__weakref__', '_held')

    def __init__(self) -> None:
        #: ``id`` of a path -> (a reference to the path, the answer). The reference is how an entry
        #: says it is for the path asked about, and its callback removes the entry before the
        #: path's address can be given to another path.
        self._held: dict[int, tuple[Callable[[], Any], Answer]] = {}

    def __len__(self) -> int:
        return len(self._held)

    def get(self, path: Any) -> Optional[Answer]:
        """The answer kept for ``path``, None where there is none"""
        found = self._held.get(id(path))  # noqa: OGC131 the entry's reference says whether it is for this path
        if found is not None and found[0]() is path:
            return found[1]
        return None

    def set(self, path: Any, answer: Answer) -> None:
        """Keep ``answer`` for ``path``, in place of one it had"""
        key = id(path)
        try:
            reference: Callable[[], Any] = weakref.ref(path, self._forgetting(key))
        except TypeError:
            reference = _Held(path)
        self._held[key] = (reference, answer)  # noqa: OGC131 the entry holds the path, weakly, and goes when it does

    def clear(self) -> None:
        """Forget every answer"""
        self._held.clear()

    def _forgetting(self, key: int) -> Callable[[Any], None]:
        """The callback of the reference to the path at ``key``: it removes the entry, and does not keep the table alive

        An entry that is not the one the reference belongs to has been made for a path given the freed
        path's address, and stays.
        """
        table = weakref.ref(self)

        def forget(reference: Any) -> None:
            owner = table()
            if owner is not None:
                held = owner._held.get(key)  # noqa: SLF001 the table's own callback
                if held is not None and held[0] is reference:
                    del owner._held[key]  # noqa: SLF001 as above
        return forget
