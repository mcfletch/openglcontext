"""Which graphics APIs a demo script can run on, read from its source.

The script suite runs under the API ``OPENGLCONTEXT_API`` names.
:func:`script_api_reason` answers why a script cannot run there: it asks for
the compatibility profile or calls desktop OpenGL itself, which only ``gl``
has, or it draws with GLSL shader nodes, which only ``gl`` and ``gles`` run.
The source is parsed and never imported. The modules beside a script that it
imports count as part of it, and so do the documents an ``OpenGLContext.bin``
demo it imports names.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Iterator, Optional

__all__ = ['script_api_reason']

#: The APIs whose drivers compile the GLSL a shader node carries
_GLSL_APIS = ('gl', 'gles')
#: The engine's GLSL shader nodes
_GLSL_NODES = frozenset({'GLSLObject', 'GLSLShader'})
#: The demos kept in the engine, which a script may be a few lines around
_ENGINE_DEMOS = 'OpenGLContext.bin.'

#: Packages whose calls go to desktop OpenGL
_DESKTOP_PACKAGES = ('OpenGL.GL', 'OpenGL.GLU', 'OpenGL.GLUT', 'OpenGL.arrays.vbo')
#: A GL, GLU or GLUT function, or one of ``OpenGL.GL.shaders``' two, called by
#: the name ``import *`` gives it
_GL_FUNCTION = re.compile(r'^((gl|glu|glut)[A-Z]|compile(Shader|Program)$)')


def script_api_reason(path: Path, api: str) -> Optional[str]:
    """Why the script at ``path`` cannot run on ``api``, or None where it can."""
    if api == 'gl':
        return None
    trees = list(_sources(path))
    if any(_asks_for_compatibility(tree) for tree in trees):
        return (
            'asks for the compatibility profile, which api=%r does not have' % api
        )
    if any(_calls_desktop_gl(tree) for tree in trees):
        return 'calls desktop OpenGL itself, so it cannot run on api=%r' % api
    if api not in _GLSL_APIS and any(_draws_with_glsl(tree) for tree in trees):
        return 'draws with GLSL shader nodes, which api=%r does not run' % api
    return None


def _sources(path: Path) -> Iterator[ast.Module]:
    """The syntax tree of ``path`` and of each module beside it that it imports."""
    waiting, seen = [path], {path}
    while waiting:
        current = waiting.pop()
        tree = ast.parse(current.read_bytes(), str(current))
        yield tree
        for name in _imported(tree):
            beside = current.parent / (name.split('.')[0] + '.py')
            if beside not in seen and beside.is_file():
                seen.add(beside)
                waiting.append(beside)


def _imported(tree: ast.Module) -> Iterator[str]:
    """Each dotted name an import statement of ``tree`` names."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.module
            for alias in node.names:
                yield '%s.%s' % (node.module, alias.name)


def _draws_with_glsl(tree: ast.Module) -> bool:
    """Whether ``tree`` makes GLSL shader nodes, or imports a demo whose document has them."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in _GLSL_NODES:
            return True
    return any(
        _document_has_glsl(name) for name in _imported(tree)
        if name.startswith(_ENGINE_DEMOS)
    )


def _document_has_glsl(module: str) -> bool:
    """Whether an X3D document the engine demo ``module`` names carries GLSL."""
    package = Path(__file__).resolve().parent.parent
    source = package.joinpath(*module.split('.')[1:]).with_suffix('.py')
    if not source.is_file():
        return False
    for node in ast.walk(ast.parse(source.read_bytes(), str(source))):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                and node.value.endswith('.x3d'):
            document = source.parent / node.value
            if document.is_file() and b"language='GLSL'" in document.read_bytes():
                return True
    return False


def _asks_for_compatibility(tree: ast.Module) -> bool:
    """Whether ``tree`` sets ``profile`` to ``'compatibility'``."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            named = any(
                isinstance(target, ast.Name) and target.id == 'profile'
                for target in node.targets
            )
        elif isinstance(node, ast.keyword):
            named = node.arg == 'profile'
        else:
            continue
        value = node.value
        if named and isinstance(value, ast.Constant) and value.value == 'compatibility':
            return True
    return False


def _calls_desktop_gl(tree: ast.Module) -> bool:
    """Whether ``tree`` calls into a desktop OpenGL package.

    Importing a package for its enums calls nothing, and every API reads those.
    """
    modules = {
        name for name in _imported(tree)
        if any(name == p or name.startswith(p + '.') for p in _DESKTOP_PACKAGES)
    }
    if not modules:
        return False
    # The names a call through a module starts with: ``gl``, ``shaders``, ``OpenGL``
    prefixes: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            prefixes.update(
                alias.asname or alias.name.split('.')[0]
                for alias in node.names if alias.name in modules
            )
        elif isinstance(node, ast.ImportFrom) and node.module:
            prefixes.update(
                alias.asname or alias.name
                for alias in node.names
                if '%s.%s' % (node.module, alias.name) in modules
                and (alias.name in ('GL', 'GLU', 'GLUT') or alias.name.islower())
            )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if isinstance(function, ast.Name) and _GL_FUNCTION.match(function.id):
            return True
        while isinstance(function, ast.Attribute):
            function = function.value
        if isinstance(node.func, ast.Attribute) and isinstance(function, ast.Name) \
                and function.id in prefixes:
            return True
    return False
