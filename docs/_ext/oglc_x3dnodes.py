"""``.. x3d-implemented::``: the X3D nodes the engine implements, by component.

The list is written from the engine's vocabulary (``docbuild.x3dreference``),
so it is the nodes ``OpenGLContext.loaders.x3d.prototypes()`` answers, and each
name links to the page of the class that implements it.
"""

from __future__ import annotations

from typing import Any

from docbuild import x3dreference
from docutils import nodes
from docutils.parsers.rst import Directive
from docutils.statemachine import StringList
from sphinx.application import Sphinx

__all__ = ['ImplementedNodes', 'setup']


class ImplementedNodes(Directive):
    """A bullet per component, its nodes linked to their classes."""

    has_content = False

    def run(self) -> list[nodes.Node]:
        source, _line = self.state_machine.get_source_and_line(self.lineno)
        container = nodes.container()
        self.state.nested_parse(StringList(x3dreference.implemented_rst(), source=source), self.content_offset, container)
        return list(container.children)


def setup(app: Sphinx) -> dict[str, Any]:
    app.add_directive('x3d-implemented', ImplementedNodes)
    return {'version': '1.0', 'parallel_read_safe': True, 'parallel_write_safe': True}
