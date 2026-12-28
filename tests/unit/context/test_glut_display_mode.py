"""The GLUT display mode a default context asks for.

Every field of :class:`~OpenGLContext.contextdefinition.ContextDefinition`
uses -1 for "choose the default", and for the optional buffers the default the
other window systems take is *not to ask*: GLFW, pygame and wx all read
``accumulationBuffer > -1`` before they request one.  GLUT asking for an
accumulation buffer nobody requested costs the whole window system on a driver
that publishes no accumulation-buffer framebuffer config -- freeglut finds no
matching config and aborts the process before any window exists, under either
profile.
"""
from unittest import mock

import pytest

pytest.importorskip('OpenGL.GLUT')

from OpenGL.GLUT import (
    GLUT_ACCUM, GLUT_DEPTH, GLUT_DOUBLE, GLUT_RGB, GLUT_STENCIL,
)

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.windowsystem import glut as glutsystem
from OpenGLContext.windowsystem.glut import displayModeFromDefinition


def flags(**named):
    return displayModeFromDefinition(ContextDefinition(**named))


def test_a_default_context_asks_for_no_accumulation_buffer():
    assert not (flags() & GLUT_ACCUM)


def test_asking_for_one_still_gets_one():
    assert flags(accumulationBuffer=16) & GLUT_ACCUM


def test_asking_for_none_explicitly_gets_none():
    assert not (flags(accumulationBuffer=0) & GLUT_ACCUM)


def test_the_buffers_a_default_context_does_want_are_untouched():
    default = flags()
    for bit in (GLUT_DOUBLE, GLUT_DEPTH, GLUT_RGB, GLUT_STENCIL):
        assert default & bit == bit


def test_a_compatibility_context_is_asked_for_by_name(monkeypatch):
    """GLUT names the profile it wants, as the other window systems do.

    A version hint with no profile hint leaves the profile to the driver, which
    for GL 3.2 and above may answer with a core context -- so a request for the
    fixed-function pipeline has to say so rather than say nothing.
    """
    made = {}
    for name in [name for name in vars(glutsystem) if name.startswith('glut')]:
        monkeypatch.setattr(glutsystem, name, lambda *args, name=name: made.setdefault(name, []).append(args) or 1)
    monkeypatch.setattr(glutsystem, 'ensureGlutInitialised', lambda: False)
    monkeypatch.setattr(glutsystem, 'available', lambda function: True)
    system = glutsystem.GLUTWindowSystem.__new__(glutsystem.GLUTWindowSystem)
    system.context = mock.MagicMock()
    system.applyVSync = lambda definition: None
    system.open(ContextDefinition(profile='compatibility'))
    assert made['glutInitContextProfile'] == [(glutsystem.GLUT_COMPATIBILITY_PROFILE,)]
    assert made['glutInitContextFlags'] == [(0,)]
