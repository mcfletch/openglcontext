"""The sliders of the people editor, as the fields of one node.

A node's fields are what ``OpenGLContext.ui.generate.page_for`` builds a page
from, and the ``UI_HINTS`` beside them say how each is presented. The engine's
character customiser would declare its fields the same way, so this module
holds no widget code: a page is whatever ``page_for`` makes of a subset of the
fields.
"""

from __future__ import annotations

from vrml import field, node

from bodyshape import DETAILS, Macros

__all__ = ['PersonControls', 'PAGES']

#: Page name -> the fields it shows, in order.
PAGES: dict[str, list[str]] = {
    'Basics': ['gender', 'age', 'height', 'weight', 'muscle', 'proportions',
               'african', 'asian', 'caucasian'],
    **{name: [detail.key for detail in details] for name, details in DETAILS.items()},
}

_MACRO_HINTS = {
    'gender': ('Gender', 0.0, 1.0),
    'age': ('Age', 0.0, 1.0),
    'height': ('Height', 0.0, 1.0),
    'weight': ('Weight', 0.0, 1.0),
    'muscle': ('Muscle', 0.0, 1.0),
    'proportions': ('Proportions', 0.0, 1.0),
    'african': ('Ancestry: African', 0.0, 1.0),
    'asian': ('Ancestry: Asian', 0.0, 1.0),
    'caucasian': ('Ancestry: Caucasian', 0.0, 1.0),
}


def _declare() -> dict:
    """The class body of PersonControls: a field and a hint for each slider."""
    body: dict = {'PROTO': 'PersonControls'}
    hints: dict = {}
    defaults = Macros()
    for name in Macros.names():
        body[name] = field.newField(name, 'SFFloat', 1, float(getattr(defaults, name)))
        label, low, high = _MACRO_HINTS[name]
        hints[name] = {'label': label, 'minimum': low, 'maximum': high, 'step': 0.01}
    for details in DETAILS.values():
        for detail in details:
            body[detail.key] = field.newField(detail.key, 'SFFloat', 1, 0.0)
            hints[detail.key] = {'label': detail.label, 'minimum': -1.0, 'maximum': 1.0,
                                 'step': 0.02}
    body['turntable'] = field.newField('turntable', 'SFBool', 1, False)
    hints['turntable'] = {'label': 'Turntable'}
    body['UI_HINTS'] = hints
    return body


class _Base(node.Node):
    """Reads the sliders back as the shaper's arguments."""

    def macros(self) -> Macros:
        return Macros(**{name: float(getattr(self, name)) for name in Macros.names()})

    def details(self) -> dict[str, float]:
        return {detail.category: float(getattr(self, detail.key))
                for details in DETAILS.values() for detail in details}

    def signature(self) -> tuple:
        """Everything the shape depends on, to tell whether it changed."""
        return (tuple(getattr(self, name) for name in Macros.names()),
                tuple(getattr(self, detail.key)
                      for details in DETAILS.values() for detail in details))

    def reset(self) -> None:
        defaults = Macros()
        for name in Macros.names():
            setattr(self, name, float(getattr(defaults, name)))
        for details in DETAILS.values():
            for detail in details:
                setattr(self, detail.key, 0.0)


PersonControls = type('PersonControls', (_Base,), _declare())
