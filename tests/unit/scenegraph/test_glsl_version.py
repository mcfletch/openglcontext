"""``glsl_version`` reports what the driver's shading language is.

``glGetString`` answers bytes, and a driver is free to put its own text after
the version number -- "3.30 NVIDIA via Cg compiler" -- so both have to be dealt
with before the digits can be read.
"""

import pytest

from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.scenegraph.shaders import glsl_version
from OpenGLContext.scenegraph import shaders


@pytest.mark.usefixtures('gl_context')
def test_the_running_driver_reports_a_major_and_a_minor():
    major, minor = glsl_version()
    assert isinstance(major, int) and isinstance(minor, int)
    # The engine's shaders are #version 330 core, which an ES driver gets as
    # 300 es or later.
    floor = (3, 30) if RenderCapabilities.detect().api == 'gl' else (3, 0)
    assert (major, minor) >= floor


@pytest.mark.parametrize(
    'reported, expected',
    [
        (b'4.60', [4, 60]),
        (b'3.30', [3, 30]),
        (b'3.30 NVIDIA via Cg compiler', [3, 30]),
        ('4.10 - Build 27.20', [4, 10]),
        (b'OpenGL ES GLSL ES 3.20', [3, 20]),
    ],
)
def test_a_vendor_suffix_is_not_part_of_the_version(monkeypatch, reported, expected):

    device = RenderCapabilities.from_strings('4.6', glsl=reported, detected=True)
    monkeypatch.setattr(RenderCapabilities, 'detect', classmethod(lambda cls, *a, **k: device))
    assert shaders.glsl_version() == expected
