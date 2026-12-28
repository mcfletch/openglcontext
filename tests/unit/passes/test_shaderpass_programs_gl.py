"""Every scene sub-program links, and its shadow samplers get their own unit.

Two things a driver will not let slide, and which only a real link shows:

* ``glValidateProgram`` answers against *current* GL state, so a program whose
  differently-targeted shadow samplers still all read texture unit 0 -- which
  is where they sit until the units are assigned -- validates as a failure.
  A driver that answers leniently hides it; this one does not.
* Those samplers have to be given distinct units whether or not shadows are
  switched on, because a draw with two active samplers of different targets on
  one unit is GL_INVALID_OPERATION either way.
"""

import ctypes

import pytest

from OpenGL.GL import (
    GL_LINK_STATUS,
    glGetProgramiv,
    glGetUniformiv,
    glGetUniformLocation,
)

from OpenGLContext.passes.pbrpass import PBRShaderProgram
from OpenGLContext.passes.shaderpass import SceneShaderProgram

#: The handles compile() fills in, by the attribute each is kept on.
SUB_PROGRAMS = (
    'program',
    'unlit_program',
    'vertex_color_program',
    'point_program',
    'line_program',
    'wide_line_program',
    'depth_program',
)

#: The programs that draw the scene's shapes, which the fog reaches.
FOGGED = tuple(name for name in SUB_PROGRAMS if name != 'depth_program')


@pytest.fixture
def compiled(gl_context):  # noqa: ARG001 requested for its effect: the GL context the programs compile in
    program = PBRShaderProgram()
    assert program.compile(), 'the lit program did not compile'
    return program


@pytest.mark.parametrize('attribute', SUB_PROGRAMS)
def test_every_sub_program_links(compiled, attribute):
    handle = getattr(compiled, attribute)
    assert handle is not None, '%s did not compile' % attribute
    assert glGetProgramiv(handle, GL_LINK_STATUS), '%s did not link' % attribute


def test_each_shadow_receiver_has_its_samplers_on_distinct_units(compiled):
    """Including when shadows are off -- compile() is what assigns them."""
    receivers = compiled.shadow_receiver_programs()
    assert compiled.vertex_color_program in receivers, (
        'the vertex-colour program samples shadows, so it is a receiver'
    )
    for handle in receivers:
        units = {}
        for name in ('shadowArray', 'shadowArrayRaw'):
            location = glGetUniformLocation(handle, name)
            if location == -1:
                continue  # optimised out of this program
            value = ctypes.c_int(0)
            glGetUniformiv(handle, location, value)
            units[name] = value.value
        assert len(set(units.values())) == len(units), (
            'program %r has shadow samplers sharing a texture unit: %r'
            % (handle, units)
        )
        assert 0 not in units.values(), (
            'program %r leaves a shadow sampler on unit 0, where the material '
            'texture lives: %r' % (handle, units)
        )


def test_the_fog_is_one_block_every_program_reads_and_binds_no_program(compiled, monkeypatch):
    """A LocalFog sets the frame's fog before each of its draws: the values go to the shared
    block, and no program is bound to carry them"""
    from OpenGLContext.passes import shaderpass  # noqa: PLC0415 kept with its use
    from OpenGLContext.render import blocks, uniforms  # noqa: PLC0415 kept with its use
    bound = []
    real = shaderpass.glstate.program

    def counting(name):
        bound.append(name)
        return real(name)

    monkeypatch.setattr(shaderpass.glstate, 'program', counting)
    compiled.set_fog(0.05, (1.0, 0.5, 0.25), 2)
    held = uniforms.shared_blocks().state(blocks.FOG).values
    assert held.get('fogColor').tolist() == [1.0, 0.5, 0.25]
    assert float(held.get('fogDensity')[0]) == pytest.approx(0.05)
    assert int(held.get('fogMode')[0]) == 2
    compiled.set_fog(0.05, (1.0, 1.0, 1.0), 2)
    assert held.get('fogColor').tolist() == [1.0, 1.0, 1.0]
    assert bound == []


def test_release_frees_every_program_after_a_geometry_stage_was_bound(compiled):
    """Mesa (radeonsi and llvmpipe alike) keeps a program alive after it is
    deleted where it was bound after one with a geometry stage, until a
    geometry-stage program is bound again"""
    from OpenGL.GL import glIsProgram, glUseProgram  # noqa: PLC0415 kept with its use
    held = {name: getattr(compiled, name) for name in compiled._PROGRAM_ATTRS}
    for program in (compiled.wide_line_program, compiled.program, 0):
        glUseProgram(program)
    compiled.release()
    assert [name for name, program in held.items() if program and glIsProgram(program)] == []
