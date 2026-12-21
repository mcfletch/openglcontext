"""The shader's probe-grid lookup is the NumPy one (GL).

``probeGridDiffuse`` and ``probeGridBlend`` in ``_probegrid_inc.glsl`` are drawn for points and normals,
one per pixel of a float framebuffer, over 3D and 2D textures made from
:func:`~OpenGLContext.passes.probegrid.sh_volume` and :func:`~OpenGLContext.passes.probegrid.visibility_atlas`,
and read back against :func:`~OpenGLContext.passes.probegrid.sample_irradiance`.
"""
import pathlib
import re

import numpy as np
import pytest
from OpenGL import GL
from OpenGLContext.render import shading as shaders

from OpenGLContext.passes import probegrid
from OpenGLContext.passes.shadersource import _resolve_includes
from OpenGLContext.testing.glcontext import gl_available, hidden_window
from tests.unit.test_probegrid import sphere, wall_grid

COUNT = 128

_VERTEX = '''#version 330 core
layout(location = 0) in vec3 aPosition;
layout(location = 1) in vec3 aNormal;
flat out vec3 vPosition;
flat out vec3 vNormal;
uniform int count;
void main() {
    vPosition = aPosition;
    vNormal = aNormal;
    float x = (float(gl_VertexID) + 0.5) / float(count) * 2.0 - 1.0;
    gl_Position = vec4(x, 0.0, 0.0, 1.0);
}
'''

_FRAGMENT = '''#version 330 core
#define PBR_PROBE_GRID 1
#include "_probegrid_inc.glsl"
flat in vec3 vPosition;
flat in vec3 vNormal;
uniform int mode;                 // 0 the lookup, 1 the blend over `ambient`, 2 the normalisation of `ambient` as the probe's light
uniform vec3 ambient;
uniform vec3 reflectance;
uniform vec3 direct;              // mode 3: the light local lights give the fragment, with the normalisation
out vec4 colour;
void main() {
    if (mode == 1) {
        zoneShares(vPosition, true);
        colour = vec4(probeGridBlend(ambient, vPosition, vNormal, reflectance), 1.0);
    } else if (mode == 2) {
        colour = vec4(vec3(probeGridNormalisation(vPosition, vNormal, ambient)), 1.0);
    } else if (mode == 3) {
        vec3 grid = probeGridCoverage(vPosition) > 0.0 ? probeGridDiffuse(vPosition, vNormal) : vec3(0.0);
        colour = vec4(vec3(probeGridNormalisationWith(vPosition, grid, ambient, direct)), 1.0);
    } else {
        colour = vec4(probeGridDiffuse(vPosition, vNormal), 1.0);
    }
}
'''


@pytest.fixture(scope='module')
def program():
    if not gl_available():
        pytest.skip('no GL context can be made here')
    with hidden_window('probe grid', size=(COUNT, 1)):
        linked = shaders.compileProgram(
            shaders.compileShader(_VERTEX, GL.GL_VERTEX_SHADER),
            shaders.compileShader(_resolve_includes(_FRAGMENT, set()), GL.GL_FRAGMENT_SHADER),
            validate=False)
        yield linked
        GL.glDeleteProgram(linked)


def _half(values):
    """``values`` as the half floats a texture holds, back in double precision."""
    return np.asarray(values, dtype='e').astype('d')


def _uniform(program, name):
    return GL.glGetUniformLocation(program, name)


def _texture(target, unit, internal, shape, data, filtering):
    texture = GL.glGenTextures(1)
    GL.glActiveTexture(GL.GL_TEXTURE0 + unit)
    GL.glBindTexture(target, texture)
    for parameter, value in ((GL.GL_TEXTURE_MIN_FILTER, filtering), (GL.GL_TEXTURE_MAG_FILTER, filtering),
                             (GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE), (GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)):
        GL.glTexParameteri(target, parameter, value)
    flat = np.ascontiguousarray(data, dtype='f4')
    if target == GL.GL_TEXTURE_3D:
        GL.glTexImage3D(target, 0, internal, shape[2], shape[1], shape[0], 0, GL.GL_RGB, GL.GL_FLOAT, flat)
    else:
        GL.glTexImage2D(target, 0, internal, shape[1], shape[0], 0, GL.GL_RG, GL.GL_FLOAT, flat)
    return texture


def _drawn(program, grid, stored, tiles, points, normals, mode='trilinear', bias=0.2,
           blend=None, zone=None, normalise=None, direct=None):
    """The shader's answer for each point and normal, as RGB.

    ``blend`` is ``(ambient, reflectance)`` to draw ``probeGridBlend`` rather than the lookup, ``zone``
    ``(centre, half_extent)`` of a box zone with a probe of its own, and ``normalise`` the probe's diffuse light
    to draw ``probeGridNormalisation`` for; with ``direct``, the light of local lights, ``probeGridNormalisationWith``.
    """
    count = len(points)
    nx, ny, nz = grid.counts
    textures = [_texture(GL.GL_TEXTURE_3D, 0, GL.GL_RGB16F, (9 * nz, ny, nx), probegrid.sh_volume(grid, stored),
                         GL.GL_NEAREST)]
    if tiles is not None:
        textures.append(_texture(GL.GL_TEXTURE_2D, 1, GL.GL_RG16F, (8 * ny * nz, 8 * nx),
                                 probegrid.visibility_atlas(grid, tiles), GL.GL_LINEAR))
    target = GL.glGenTextures(1)
    GL.glActiveTexture(GL.GL_TEXTURE2)
    GL.glBindTexture(GL.GL_TEXTURE_2D, target)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA32F, count, 1, 0, GL.GL_RGBA, GL.GL_FLOAT, None)
    framebuffer = GL.glGenFramebuffers(1)
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, framebuffer)
    GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, target, 0)
    vao = GL.glGenVertexArrays(1)
    buffer = GL.glGenBuffers(1)
    try:
        assert GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER) == GL.GL_FRAMEBUFFER_COMPLETE
        GL.glViewport(0, 0, count, 1)
        GL.glUseProgram(program)
        GL.glUniform1i(_uniform(program, 'count'), count)
        GL.glUniform1i(_uniform(program, 'probeGridSH'), 0)
        GL.glUniform1i(_uniform(program, 'probeGridVisibility'), 1)
        GL.glUniform1i(_uniform(program, 'probeGridHasVisibility'), int(tiles is not None))
        GL.glUniform1i(_uniform(program, 'probeGridTetrahedral'), int(mode == 'tetrahedral'))
        GL.glUniform3f(_uniform(program, 'probeGridCounts'), nx, ny, nz)
        GL.glUniform3f(_uniform(program, 'probeGridMinimum'), *grid.minimum)
        GL.glUniform3f(_uniform(program, 'probeGridSpacing'), *grid.spacing)
        GL.glUniform3f(_uniform(program, 'probeGridBoxMinimum'), *grid.box_minimum)
        GL.glUniform3f(_uniform(program, 'probeGridBoxMaximum'), *grid.box_maximum)
        GL.glUniform1f(_uniform(program, 'probeGridFade'), grid.fade)
        GL.glUniform1f(_uniform(program, 'probeGridBias'), bias)
        GL.glUniform1f(_uniform(program, 'probeGridIntensity'), 1.0)
        mode_number = 1 if blend is not None else 3 if direct is not None else 2 if normalise is not None else 0
        GL.glUniform1i(_uniform(program, 'mode'), mode_number)
        if blend is not None:
            GL.glUniform3f(_uniform(program, 'ambient'), *blend[0])
            GL.glUniform3f(_uniform(program, 'reflectance'), *blend[1])
        if normalise is not None:
            GL.glUniform3f(_uniform(program, 'ambient'), *normalise)
        if direct is not None:
            GL.glUniform3f(_uniform(program, 'direct'), *direct)
        _set_zone(program, zone)
        GL.glBindVertexArray(vao)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer)
        interleaved = np.ascontiguousarray(np.concatenate([points, normals], axis=1), 'f4')
        GL.glBufferData(GL.GL_ARRAY_BUFFER, interleaved, GL.GL_STATIC_DRAW)
        for location in (0, 1):
            GL.glEnableVertexAttribArray(location)
            GL.glVertexAttribPointer(location, 3, GL.GL_FLOAT, GL.GL_FALSE, 24, GL.ctypes.c_void_p(12 * location))
        GL.glDrawArrays(GL.GL_POINTS, 0, count)
        raw = GL.glReadPixels(0, 0, count, 1, GL.GL_RGB, GL.GL_FLOAT)
        return np.frombuffer(raw, dtype='f4').reshape(-1, 3)[:count].astype('d')
    finally:
        GL.glBindVertexArray(0)
        GL.glUseProgram(0)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        GL.glDeleteBuffers(1, [buffer])
        GL.glDeleteVertexArrays(1, [vao])
        GL.glDeleteFramebuffers(1, [framebuffer])
        GL.glDeleteTextures([target, *textures])


def _set_zone(program, zone):
    """One box zone with an environment probe of its own, or no zones."""
    if zone is None:
        GL.glUniform1i(_uniform(program, 'zoneLayers'), 0)
        return
    centre, half = zone
    GL.glUniform1i(_uniform(program, 'zoneLayers'), 1)
    GL.glUniform1iv(_uniform(program, 'zoneKind'), 4, np.array([1, 0, 0, 0], 'i'))
    to_local = np.zeros((4, 4, 4), 'f4')
    for i in range(4):
        to_local[i] = np.identity(4)
    to_local[0][:3, 3] = -np.asarray(centre)
    GL.glUniformMatrix4fv(_uniform(program, 'zoneToLocal'), 4, GL.GL_TRUE, to_local)
    shape = np.zeros((4, 4), 'f4')
    shape[0, :3] = half
    GL.glUniform4fv(_uniform(program, 'zoneShape'), 4, shape)
    light = np.zeros((4, 4), 'f4')
    light[0] = (1.0, 0.0, 1.0, 0.0)
    GL.glUniform4fv(_uniform(program, 'zoneLight'), 4, light)


def _scene(counts=(3, 2, 4), size=(4.0, 2.0, 6.0), center=(10.0, 1.0, -3.0), seed=7, count=COUNT):
    grid = probegrid.ProbeLayout(center, size, counts)
    rng = np.random.default_rng(seed)
    stored = rng.uniform(0.0, 1.0, (grid.count, 9, 3)) * np.array([1.0, 0.3, 0.2, 0.2, 0.1, 0.1, 0.1, 0.1, 0.1])[:, None]
    stored[:, 0] += 0.5
    stored = _half(stored)
    low = grid.box_minimum - 0.3
    high = grid.box_maximum + 0.3
    points = rng.uniform(low, high, (count, 3))
    return grid, stored, points, sphere(count, seed)


def _tiles(grid, seed=3):
    rng = np.random.default_rng(seed)
    mean = rng.uniform(1.0, 6.0, (grid.count, 8, 8, 1))
    second = mean * mean + rng.uniform(0.01, 2.0, (grid.count, 8, 8, 1))
    return _half(np.concatenate([mean, second], axis=-1))


def test_one_probe_evaluates_its_coefficients_as_numpy_does(program):
    grid = probegrid.ProbeLayout((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1, 1, 1))
    stored = np.random.default_rng(1).uniform(-0.3, 0.6, (1, 9, 3))
    stored[0, 0] += 0.4
    stored = _half(stored)
    normals = sphere(COUNT)
    points = np.zeros((COUNT, 3))
    drawn = _drawn(program, grid, stored, None, points, normals, bias=0.0)
    assert drawn == pytest.approx(probegrid.evaluate(stored[0], normals), abs=2e-5)


@pytest.mark.parametrize('mode', probegrid.MODES)
def test_the_blend_of_probes_by_position_is_numpys(program, mode):
    grid, stored, points, normals = _scene()
    drawn = _drawn(program, grid, stored, None, points, normals, mode=mode)
    expected = probegrid.sample_irradiance(grid, stored, None, points, normals, mode=mode)
    assert drawn == pytest.approx(expected, abs=1e-4)


@pytest.mark.parametrize('mode', probegrid.MODES)
def test_the_blend_with_visibility_records_is_numpys(program, mode):
    grid, stored, points, normals = _scene()
    tiles = _tiles(grid)
    drawn = _drawn(program, grid, stored, tiles, points, normals, mode=mode)
    expected = probegrid.sample_irradiance(grid, stored, tiles, points, normals, mode=mode)
    assert drawn == pytest.approx(expected, rel=5e-3, abs=2e-3)


def test_an_axis_with_one_probe_is_read_as_numpy_reads_it(program):
    grid, stored, points, normals = _scene(counts=(3, 1, 2), size=(4.0, 0.0, 2.0))
    drawn = _drawn(program, grid, stored, None, points, normals)
    expected = probegrid.sample_irradiance(grid, stored, None, points, normals)
    assert drawn == pytest.approx(expected, abs=1e-4)


def test_a_probe_behind_a_wall_is_left_out_by_the_shader_as_by_numpy(program):
    grid, stored, tiles = wall_grid()
    tiles = _half(tiles)
    points = np.array([[-0.3, 0.0, 0.0]] * 4 + [[0.3, 0.0, 0.0]] * 4)
    normals = np.array([[-1.0, 0.0, 0.0]] * 4 + [[1.0, 0.0, 0.0]] * 4)
    drawn = _drawn(program, grid, stored, tiles, points, normals, bias=0.0)
    expected = probegrid.sample_irradiance(grid, stored, tiles, points, normals, bias=0.0)
    assert drawn == pytest.approx(expected, abs=5e-3)
    assert drawn[0, 0] > 0.97 and drawn[0, 2] < 0.03
    assert drawn[-1, 2] > 0.97 and drawn[-1, 0] < 0.03


def _blend(program, grid, stored, points, normals, ambient, reflectance, zone):
    return _drawn(program, grid, stored, None, points, normals, blend=(ambient, reflectance), zone=zone)


def test_the_grid_replaces_the_environment_light_inside_its_box(program):
    grid, stored, _points, normals = _scene(count=16)
    points = np.tile(grid.center, (16, 1)) + np.random.default_rng(1).uniform(-0.5, 0.5, (16, 3))
    ambient, reflectance = (0.7, 0.7, 0.7), (0.5, 0.25, 1.0)
    drawn = _blend(program, grid, stored, points, normals, ambient, reflectance, None)
    expected = probegrid.sample_irradiance(grid, stored, None, points, normals) * reflectance
    assert drawn == pytest.approx(expected, abs=2e-4)


def test_outside_the_box_the_environment_light_is_left_alone(program):
    grid, stored, _points, normals = _scene(count=8)
    far = np.tile(grid.box_maximum + 10.0, (8, 1))
    drawn = _blend(program, grid, stored, far, normals, (0.7, 0.6, 0.5), (1.0, 1.0, 1.0), None)
    assert drawn == pytest.approx(np.tile([0.7, 0.6, 0.5], (8, 1)), abs=1e-6)


def test_the_blend_eases_out_across_the_fade_band(program):
    grid, stored, _points, normals = _scene(count=3)
    edge = np.array([grid.box_maximum[0], grid.center[1], grid.center[2]])
    points = np.stack([edge, edge + [0.5 * grid.fade, 0, 0], edge + [grid.fade, 0, 0]])
    normals = np.tile([0.0, 1.0, 0.0], (3, 1))
    ambient = np.array([5.0, 5.0, 5.0])
    drawn = _blend(program, grid, stored, points, normals, ambient, (1.0, 1.0, 1.0), None)
    covered = probegrid.sample_irradiance(grid, stored, None, points, normals)
    share = grid.coverage(points)
    expected = ambient + (covered - ambient) * share[:, None]
    assert drawn == pytest.approx(expected, abs=2e-4)
    assert share[1] == pytest.approx(0.5)


def test_a_zone_capture_wins_where_it_covers_the_fragment_and_the_grid_fills_the_rest(program):
    grid, stored, _points, normals = _scene(count=2)
    centre = np.array(grid.center)
    zone = (centre + [1.0, 0.0, 0.0], (0.5, 5.0, 5.0))
    inside = centre + [1.0, 0.0, 0.0]
    outside = centre + [-1.0, 0.0, 0.0]
    points = np.stack([inside, outside])
    normals = np.tile([0.0, 1.0, 0.0], (2, 1))
    ambient = np.array([0.7, 0.7, 0.7])
    drawn = _blend(program, grid, stored, points, normals, ambient, (1.0, 1.0, 1.0), zone)
    assert drawn[0] == pytest.approx(ambient, abs=1e-6)
    expected = probegrid.sample_irradiance(grid, stored, None, points[1:], normals[1:])[0]
    assert drawn[1] == pytest.approx(expected, abs=2e-4)


def test_the_normalisation_is_numpys_inside_the_box_and_none_outside(program):
    grid, stored, points, normals = _scene(count=32)
    probe = (0.6, 0.5, 0.4)
    drawn = _drawn(program, grid, stored, None, points, normals, normalise=probe)[:, 0]
    lit = probegrid.sample_irradiance(grid, stored, None, points, normals)
    expected = probegrid.specular_normalisation(lit, np.tile(probe, (32, 1)), grid.coverage(points))
    assert drawn == pytest.approx(expected, abs=2e-4)
    assert drawn.min() < 1.0


def test_the_light_of_local_lights_counts_in_the_normalisation_as_in_numpy(program):
    grid, stored, points, normals = _scene(count=32)
    probe, direct = (2.0, 1.8, 1.6), (0.3, 0.2, 0.1)
    drawn = _drawn(program, grid, stored, None, points, normals, normalise=probe, direct=direct)[:, 0]
    lit = probegrid.sample_irradiance(grid, stored, None, points, normals)
    expected = probegrid.specular_normalisation(lit, np.tile(probe, (32, 1)), grid.coverage(points), direct=np.tile(direct, (32, 1)))
    assert drawn == pytest.approx(expected, abs=2e-4)
    without = _drawn(program, grid, stored, None, points, normals, normalise=probe)[:, 0]
    assert (drawn > without + 1e-3)[grid.coverage(points) > 0.5].all()


def test_a_probe_with_no_light_is_not_normalised(program):
    grid, stored, points, normals = _scene(count=4)
    drawn = _drawn(program, grid, stored, None, points, normals, normalise=(0.0, 0.0, 0.0))
    assert drawn[:, 0] == pytest.approx(1.0)


def test_the_probe_slots_are_indexed_by_constants_so_they_stay_in_registers():
    """A slot read at a computed index sends the eight probes to private memory, which costs the lookup about a quarter of its time."""
    source = (pathlib.Path(probegrid.__file__).parents[1] / 'shaders' / '_probegrid_inc.glsl').read_text()
    indices = re.findall(r'probeGrid(?:Cell|Weight)\[([^\]]+)\]', source)
    used = set(indices) - {'8'}                  # the declarations' length
    assert used and used <= {'slot', *map(str, range(8))}
    calls = re.findall(r'probeGrid(?:Take|Corner|Add)\((\w+),', source)
    assert {each for each in calls if not each.isdigit()} <= {'slot', 'corner'}
