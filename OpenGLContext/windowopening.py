"""Opening a context's window system, and the APIs tried where one is unavailable.

:class:`WindowOpening` decides which graphics APIs are tried, in what order, and what is reported; it
is given the calls that open and discard a window system, so it needs no window of its own.
:meth:`~OpenGLContext.context.Context.openWindowSystem` is the context's use of it.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Optional

from vrml import field, protofunctions

from OpenGLContext.render.device import APIUnavailable
from OpenGLContext.renderapi import contexts as renderapi_contexts

__all__ = ['WindowOpening', 'field_is_set']


def field_is_set(definition: Any, name: str) -> bool:
    """Whether ``name`` holds a value, as opposed to resolving to its default.

    A field default is a callable the field runs on first read, so reading the
    field to find out would settle it and destroy the answer.
    """
    declared = protofunctions.getField(definition, name)
    return isinstance(declared, field.Field) and bool(declared.fhas(definition))


class WindowOpening:
    """One context's attempt to open a window system for ``definition.api``.

    ``open_for(definition, parent)`` opens the window system for ``definition.api`` and returns whether
    ``OnInit`` can run now; ``discard()`` gives back what a failed attempt made.  ``api`` is the API a
    context class names and ``supported`` those it declares it can draw with.
    """

    def __init__(self, definition: Any, open_for: Callable[[Any, Any], bool], discard: Callable[[], None],
                 api: Optional[str] = None, supported: Sequence[str] = ()) -> None:
        self.definition = definition
        self.open_for = open_for
        self.discard = discard
        self.apis: tuple[str, ...] = (str(api),) if api else tuple(supported)

    def open(self, parent: Any = None) -> bool:
        """Open the first API that will, and return what ``open_for`` did.

        ``definition.api`` is left naming the API that opened.  Where every one is unavailable the error is an
        :class:`~OpenGLContext.render.device.APIUnavailable` giving each reason; with no ``apiFallback`` and
        an API that was named, it is the one the API raised.
        """
        definition = self.definition
        implicit = renderapi_contexts.by_default(definition)
        chosen = str(definition.api)
        chain = [chosen] + [str(named) for named in definition.apiFallback]
        fallback = renderapi_contexts.fallback_for(chosen, self.apis) if implicit else ''
        if fallback:
            if fallback not in chain:
                chain.append(fallback)
        elif not definition.apiFallback:
            return self.open_for(definition, parent)
        reasons: list[str] = []
        failure: Optional[BaseException] = None
        for index, api in enumerate(chain):
            if index:
                definition.api = api
                renderapi_contexts.settle(definition, profile_named=field_is_set(definition, 'profile'))
            try:
                unfit = renderapi_contexts.unfit_by_default(api) if fallback and not index else None
                if unfit is None:
                    ready = self.open_for(definition, parent)
                    definition.api = api
                    return ready
            except Exception as error:
                # A default nobody asked for is passed over whatever stops it: a binding
                # that will not import or a driver that raises its own error.
                if not isinstance(error, APIUnavailable) and not (fallback and not index):
                    raise
                unfit, failure = str(error), error
                self.discard()
            reasons.append('%s: %s' % (api, unfit))
            if fallback and not index:
                renderapi_contexts.report_fallback(api, chain[1], unfit)
        raise APIUnavailable('None of the graphics APIs asked for is available; %s' % ('; '.join(reasons),)) from failure
