"""Shader text handling that every backend's text step shares.

Nothing here depends on which API the text is for: how the preprocessor's own lines
are read (``#version``, ``#extension``, ``#line``, ``#define`` and the
conditionals), which lines the preprocessor keeps, and the line number the
compiler gives the line after some text.
"""
from __future__ import annotations

import re
from typing import Any

__all__ = ['EXTENSION', 'VERSION', 'active_text', 'directive', 'next_number', 'source_text']

VERSION = re.compile(r'^[ \t]*#version[ \t]+\d+(?:[ \t]+\w+)?[ \t]*$', re.MULTILINE)
EXTENSION = re.compile(
    r'^[ \t]*#extension[ \t]+(GL_\w+)[ \t]*:[ \t]*(\w+)[ \t]*$', re.MULTILINE
)

_LINE = re.compile(r'^\s*#\s*line\s+(\d+)')
#: The name a ``#define`` gives and the text it stands for, without a trailing comment.
_DEFINE = re.compile(r'^\s*#\s*define\s+(\w+)((?:(?!//|/\*).)*)')
_UNDEF = re.compile(r'^\s*#\s*undef\s+(\w+)')
_IFDEF = re.compile(r'^\s*#\s*ifdef\s+(\w+)')
_IFNDEF = re.compile(r'^\s*#\s*ifndef\s+(\w+)')
_IF = re.compile(r'^\s*#\s*if\b(.*)$')
_ELIF = re.compile(r'^\s*#\s*elif\b')
_ELSE = re.compile(r'^\s*#\s*else\b')
_ENDIF = re.compile(r'^\s*#\s*endif\b')
_SIMPLE_IF = re.compile(r'^\s*(!?)\s*defined\s*\(?\s*(\w+)\s*\)?\s*$')
_NAME_IF = re.compile(r'^\s*(\w+)\s*(?://.*|/\*.*)?$')


def active_text(source: str) -> str:
    """The lines of ``source`` the preprocessor keeps, by the ``#define`` lines in it.

    Follows ``#ifdef``, ``#ifndef``, ``#else``, ``#endif``, a lone
    ``defined(NAME)`` or ``!defined(NAME)``, and ``#if`` of one integer or one
    name defined as an integer (0 where nothing defines it).  A condition it does not evaluate
    (``#if A && B``, an ``#elif``, a name of the compiler's own) counts as taken, so a name inside one is
    reported: the scan errs towards refusing a shader over compiling one the
    device would reject.
    """
    defined: dict[str, str] = {}
    #: One entry per open conditional: (this branch is kept, an earlier one was).
    stack: list[list[bool]] = []
    kept: list[str] = []

    def live() -> bool:
        return all(branch[0] for branch in stack)

    for line in source.split('\n'):
        if (m := _IFDEF.match(line)):
            stack.append([m.group(1) in defined, m.group(1) in defined])
            continue
        if (m := _IFNDEF.match(line)):
            stack.append([m.group(1) not in defined, m.group(1) not in defined])
            continue
        if (m := _IF.match(line)):
            simple = _SIMPLE_IF.match(m.group(1))
            if simple:
                taken = (simple.group(2) in defined) != bool(simple.group(1))
            else:
                taken = _holds(m.group(1), defined)
            stack.append([taken, taken])
            continue
        if _ELIF.match(line) and stack:
            stack[-1] = [True, stack[-1][1] or True]
            continue
        if _ELSE.match(line) and stack:
            stack[-1] = [not stack[-1][1], True]
            continue
        if _ENDIF.match(line) and stack:
            stack.pop()
            continue
        if not live():
            continue
        if (m := _DEFINE.match(line)):
            defined[m.group(1)] = m.group(2).strip()
        elif (m := _UNDEF.match(line)):
            defined.pop(m.group(1), None)
        kept.append(line)
    return '\n'.join(kept)


def _holds(condition: str, defined: dict[str, str]) -> bool:
    """Whether an ``#if`` of ``condition`` is taken; True where it is not one integer or one name."""
    match = _NAME_IF.match(condition)
    if match is None:
        return True
    word = match.group(1)
    if not word.isdigit():
        if word not in defined:
            # The compiler's own macros are not in the text, so they are unknown here.
            return word.startswith(('GL_', '__'))
        word = defined[word]
        if not word.isdigit():
            return True
    return int(word) != 0


def next_number(lines: list[str], start: int) -> int:
    """The number the compiler gives the line after ``lines``, whose first is numbered ``start``.

    A ``#line N`` in the text makes the line after it number ``N``, so a count
    of physical lines is wrong for text that carries its own.
    """
    current = start
    for line in lines:
        match = _LINE.match(line)
        current = int(match.group(1)) if match else current + 1
    return current


def directive(name: str) -> str:
    """The line that requires extension ``name``."""
    return '#extension %s : require' % (name,)


def source_text(source: Any) -> Any:
    """Shader source as one string where it is text, bytes or a sequence of either.

    A VRML97 ``GLSLShader`` hands its source over as a list of byte strings, which
    a driver concatenates into one shader.  Anything else is returned as it is.
    """
    if isinstance(source, (list, tuple)):
        return ''.join(_text(part) for part in source)
    if isinstance(source, bytes):
        return _text(source)
    return source


def _text(part: str | bytes) -> str:
    return part.decode('utf-8') if isinstance(part, bytes) else part
