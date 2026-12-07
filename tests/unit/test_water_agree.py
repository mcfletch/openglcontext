"""The shaders draw the surface ``wave_point`` and ``wave_normal`` say it is.

A boat that floats at one height on a surface drawn at another is worse than no boat.  The field is computed in four places -- NumPy
(:mod:`OpenGLContext.scenegraph.water.spectrum`), GLSL (the vertex shader of the PBR and shadow depth programs, and the fragment
shader's ripple), and Slang (the raster pass's vertex and fragment stages, the shadow caster and the traced water, which WebGPU and
Vulkan run) -- and these cases evaluate the shader code itself at sample points and compare what it answers with NumPy's.
"""
import os
import pathlib
import shutil

import numpy as np
import pytest
from OpenGL import GL as gl

from OpenGLContext.passes import shadersource
from OpenGLContext.passes.pbrpass import PBRShaderProgram
from OpenGLContext.render import slang
from OpenGLContext.scenegraph.water import BREEZE, CHOPPY, FLOWING, LAKE, spectrum
from OpenGLContext.scenegraph.water.surface import wave_normal, wave_point
from OpenGLContext.testing.glcontext import vulkan_unavailable, webgpu_unavailable

STYLES = [LAKE, CHOPPY, FLOWING, BREEZE]
#: Metres between the vertices of the mesh: 0 draws every wave, and a mesh this coarse draws the swell's short waves faded or not at all.
SPACINGS = [0.0, 1.2]
WHEN = 3.7
SAMPLES = 64

#: Metres the shaders' positions may differ from NumPy's.  The GPU adds in 32 bits what NumPy adds in 64, and the phases of a wave
#: tens of metres from the origin are hundreds of radians.
POSITION_TOLERANCE = 2e-3
NORMAL_TOLERANCE = 2e-3
RIPPLE_TOLERANCE = 2e-3


def sample_points(style):
    """Points of the sheet over a few hundred wavelengths from the origin, the same for every run."""
    rng = np.random.default_rng(11)
    reach = 40.0 * max(style.wavelength, 1.0)
    return rng.uniform(-reach, reach, (SAMPLES, 2)).astype(np.float32)


def expected(style, points, spacing):
    """What NumPy says of each sample: where the point is, its swell's normal and the ripple's slopes."""
    x, z = points[:, 0].astype(np.float64), points[:, 1].astype(np.float64)
    drawn = wave_point(style, x, z, WHEN, spacing)
    swell = spectrum.sheet_normal(style, x, z, WHEN, steepness=0.0, spacing=spacing)
    ripple = np.stack(spectrum.detail_slope(style, x, z, WHEN, None, 0.0), axis=-1)
    thinned = np.stack(spectrum.detail_slope(style, x, z, WHEN, None, 0.4), axis=-1)
    return drawn, swell, ripple, thinned


GLSL_PROBE = '''#version 330 core
#include "_wave_inc.glsl"
layout(location = 0) in vec2 aSample;
uniform float footprint;
out vec4 vDrawn;
out vec4 vNormal;
out vec4 vRipple;
out vec4 vThinned;
void main() {
    vec3 position = vec3(aSample.x, 0.0, aSample.y);
    vec3 normal = vec3(0.0, 1.0, 0.0);
    applyWave(position, normal);
    vDrawn = vec4(position, 0.0);
    vNormal = vec4(normal, 0.0);
    vRipple = vec4(waveRipple(aSample, 0.0), 0.0, 0.0);
    vThinned = vec4(waveRipple(aSample, footprint), 0.0, 0.0);
    gl_Position = vec4((float(gl_VertexID) + 0.5) / %d.0 * 2.0 - 1.0, 0.0, 0.0, 1.0);
    gl_PointSize = 1.0;
}
''' % SAMPLES

GLSL_FRAGMENT = '''#version 330 core
in vec4 vDrawn;
in vec4 vNormal;
in vec4 vRipple;
in vec4 vThinned;
layout(location = 0) out vec4 oDrawn;
layout(location = 1) out vec4 oNormal;
layout(location = 2) out vec4 oRipple;
layout(location = 3) out vec4 oThinned;
void main() { oDrawn = vDrawn; oNormal = vNormal; oRipple = vRipple; oThinned = vThinned; }
'''


class _Uniforms:
    """The three setters ``PBRShaderProgram.set_wave`` writes the wave through, over a bare program."""

    def __init__(self, program):
        self.program = program

    def _where(self, name):
        return gl.glGetUniformLocation(self.program, name)

    def _set_uniform1i(self, name, value, program=None):  # noqa: ARG002 the signature of the setter it stands in for
        gl.glUniform1i(self._where(name), int(value))

    def _set_uniform1f(self, name, value, program=None):  # noqa: ARG002 the signature of the setter it stands in for
        gl.glUniform1f(self._where(name), float(value))

    def _set_uniform2f(self, name, value, program=None):  # noqa: ARG002 the signature of the setter it stands in for
        gl.glUniform2f(self._where(name), *value)


def run_glsl(style, points, spacing=0.0, footprint=0.4):
    """The probe's four answers for each of ``points``, as ``(4, SAMPLES, 4)``."""
    vertex = gl.glCreateShader(gl.GL_VERTEX_SHADER)
    fragment = gl.glCreateShader(gl.GL_FRAGMENT_SHADER)
    program = gl.glCreateProgram()
    for shader, text in ((vertex, shadersource._resolve_includes(GLSL_PROBE, set())), (fragment, GLSL_FRAGMENT)):
        gl.glShaderSource(shader, text)
        gl.glCompileShader(shader)
        assert gl.glGetShaderiv(shader, gl.GL_COMPILE_STATUS), gl.glGetShaderInfoLog(shader)
        gl.glAttachShader(program, shader)
    gl.glLinkProgram(program)
    assert gl.glGetProgramiv(program, gl.GL_LINK_STATUS), gl.glGetProgramInfoLog(program)
    textures = gl.glGenTextures(4)
    framebuffer = gl.glGenFramebuffers(1)
    gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, framebuffer)
    for index, texture in enumerate(textures):
        gl.glBindTexture(gl.GL_TEXTURE_2D, texture)
        gl.glTexImage2D(gl.GL_TEXTURE_2D, 0, gl.GL_RGBA32F, SAMPLES, 1, 0, gl.GL_RGBA, gl.GL_FLOAT, None)
        gl.glTexParameteri(gl.GL_TEXTURE_2D, gl.GL_TEXTURE_MIN_FILTER, gl.GL_NEAREST)
        gl.glFramebufferTexture2D(gl.GL_FRAMEBUFFER, gl.GL_COLOR_ATTACHMENT0 + index, gl.GL_TEXTURE_2D, texture, 0)
    gl.glDrawBuffers(4, [gl.GL_COLOR_ATTACHMENT0 + index for index in range(4)])
    assert gl.glCheckFramebufferStatus(gl.GL_FRAMEBUFFER) == gl.GL_FRAMEBUFFER_COMPLETE
    vao = gl.glGenVertexArrays(1)
    gl.glBindVertexArray(vao)
    buffer = gl.glGenBuffers(1)
    gl.glBindBuffer(gl.GL_ARRAY_BUFFER, buffer)
    gl.glBufferData(gl.GL_ARRAY_BUFFER, points.astype(np.float32).tobytes(), gl.GL_STATIC_DRAW)
    gl.glEnableVertexAttribArray(0)
    gl.glVertexAttribPointer(0, 2, gl.GL_FLOAT, gl.GL_FALSE, 0, None)
    gl.glViewport(0, 0, SAMPLES, 1)
    gl.glDisable(gl.GL_BLEND)
    gl.glUseProgram(program)
    PBRShaderProgram.set_wave(_Uniforms(program), style, WHEN, program, spacing)
    gl.glUniform1f(gl.glGetUniformLocation(program, 'footprint'), footprint)
    gl.glDrawArrays(gl.GL_POINTS, 0, SAMPLES)
    found = []
    for index in range(4):
        gl.glReadBuffer(gl.GL_COLOR_ATTACHMENT0 + index)
        raw = gl.glReadPixels(0, 0, SAMPLES, 1, gl.GL_RGBA, gl.GL_FLOAT)
        found.append(np.asarray(raw, dtype=np.float32).reshape(SAMPLES, 4))
    gl.glBindFramebuffer(gl.GL_FRAMEBUFFER, 0)
    gl.glDeleteFramebuffers(1, [framebuffer])
    gl.glDeleteTextures(textures)
    gl.glDeleteVertexArrays(1, [vao])
    gl.glDeleteBuffers(1, [buffer])
    gl.glDeleteProgram(program)
    return np.stack(found)


def check(style, drawn, normal, ripple, thinned, points, spacing):
    want_point, want_normal, want_ripple, want_thinned = expected(style, points, spacing)
    assert np.abs(drawn[:, :3] - want_point).max() < POSITION_TOLERANCE, 'where the point of the sheet is drawn'
    assert np.abs(normal[:, :3] - want_normal).max() < NORMAL_TOLERANCE, 'the normal of the swell'
    assert np.abs(ripple[:, :2] - want_ripple).max() < RIPPLE_TOLERANCE, 'the ripple'
    assert np.abs(thinned[:, :2] - want_thinned).max() < RIPPLE_TOLERANCE, 'the ripple filtered by the size of a pixel'


@pytest.mark.parametrize('spacing', SPACINGS)
@pytest.mark.parametrize('style', STYLES, ids=lambda style: style.name)
def test_the_glsl_draws_the_surface_numpy_describes(gl_context, style, spacing):
    points = sample_points(style)
    drawn, normal, ripple, thinned = run_glsl(style, points, spacing)
    check(style, drawn, normal, ripple, thinned, points, spacing)


def test_a_crest_moves_the_point_the_shader_draws(gl_context):
    """The comparison above has to be one where the plan moves, or it holds for a field that only rises and falls."""
    points = sample_points(CHOPPY)
    drawn = run_glsl(CHOPPY, points)[0]
    assert np.abs(drawn[:, 0] - points[:, 0]).max() > 0.05


SLANG_PROBE = '''
#include "_lit_waves.slang"
struct Probe { float4 wave0; float4 wave1; float4 wave2; float4 wave3; float4 samples[%d]; float4 extra; };
[[vk::binding(0, 0)]] ConstantBuffer<Probe> probe;
struct Varying { float4 position : SV_Position; };
[shader("vertex")] Varying place(uint vertex : SV_VulkanVertexID) {
    uint corner = vertex - 3u;
    float2 at = float2(float((corner << 1u) & 2u), float(corner & 2u));
    Varying made;
    made.position = float4(at * 2.0 - 1.0, 0.0, 1.0);
    return made;
}
[shader("fragment")] float4 paint(Varying found) : SV_Target {
    uint column = uint(found.position.x);
    uint row = uint(found.position.y);
    float2 at = probe.samples[column].xy;
    Waved moved = waved(float3(at.x, 0.0, at.y), float3(0.0, 1.0, 0.0), probe.wave0, probe.wave1, probe.wave2, probe.wave3);
    if (row == 0u) return float4(moved.position, moved.fold);
    if (row == 1u) return float4(moved.normal, 0.0);
    if (row == 2u) return float4(wave_ripple(at, 0.0, probe.wave0, probe.wave1, probe.wave2), 0.0, 0.0);
    if (row == 3u) return float4(wave_ripple(at, probe.extra.x, probe.wave0, probe.wave1, probe.wave2), 0.0, 0.0);
    if (row == 4u) return float4(swell_terms(at, probe.wave0, probe.wave1, probe.wave2, probe.wave3).curvature, 0.0);
    return float4(ripple_terms(at, 0.0, probe.wave0, probe.wave1, probe.wave2).curvature, 0.0);
}
''' % SAMPLES


def device_of(api):
    if api == 'webgpu':
        reason = webgpu_unavailable('software')
        if reason:
            pytest.skip(reason)
        from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

        return WebGPUDevice.create('software')
    pytest.importorskip('OpenGL.vk')
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    from OpenGLContext.backends.vulkan.device import VulkanDevice

    return VulkanDevice.create('software', validation=True)


@pytest.fixture(params=['webgpu', 'vulkan'])
def device(request, monkeypatch):
    monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'software')
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
    made = device_of(request.param)
    yield made
    made.close()


@pytest.fixture
def probe_directory(tmp_path):
    if not slang.compiler_found():
        pytest.skip('no slangc')
    (tmp_path / 'wave_probe.slang').write_text(SLANG_PROBE, encoding='utf-8')
    shutil.copy(pathlib.Path(slang.SLANG_DIR) / '_lit_waves.slang', tmp_path / '_lit_waves.slang')
    return tmp_path


def run_slang(device, directory, style, points, spacing=0.0, footprint=0.4):
    from OpenGLContext.passes import webgpustate
    from OpenGLContext.render.device import (
        BindingKind, BindingLayout, BufferBinding, BufferUsage, PipelineDescription, ShaderStages, TextureFormat, TextureUsage,
    )

    program = slang.module_program(
        device, 'wave_probe', vertex='place', fragment='paint', directory=directory, compiled=directory / 'none')
    pipeline = device.create_pipeline(PipelineDescription(
        program=program, bind_groups=((BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS),),),
        color_formats=(TextureFormat.RGBA32_FLOAT,)))
    rows = webgpustate.wave_rows(_mesh_of(style, spacing))
    samples = np.zeros((SAMPLES, 4), np.float32)
    samples[:, :2] = points
    block = np.concatenate([rows.ravel(), samples.ravel(), np.array([footprint, 0, 0, 0], np.float32)]).astype(np.float32)
    group = device.create_bind_group(pipeline, 0, [BufferBinding(0, device.create_buffer(BufferUsage.UNIFORM, data=block.tobytes()))])
    target = device.create_texture(SAMPLES, 6, TextureFormat.RGBA32_FLOAT, TextureUsage.RENDER | TextureUsage.COPY_SRC)
    frame = device.begin_frame()
    with frame.render_pass(target) as pass_:
        pass_.set_pipeline(pipeline)
        pass_.set_bind_group(0, group)
        pass_.draw(3, 1, first_vertex=3)
    device.submit(frame)
    return device.read_texture(target)


def _mesh_of(style, spacing):
    """A mesh that is water of ``style`` at the probe's time: what ``wave_rows`` reads the wave from."""
    from OpenGLContext.scenegraph.water import water_surface

    mesh = water_surface(-1.0, 1.0, -1.0, 1.0, style=style, when=WHEN, on_gpu=True)
    mesh.wave_spacing = spacing
    return mesh


@pytest.mark.parametrize('spacing', SPACINGS)
@pytest.mark.parametrize('style', STYLES, ids=lambda style: style.name)
def test_the_slang_draws_the_surface_numpy_describes(device, probe_directory, style, spacing):
    points = sample_points(style)
    image = run_slang(device, probe_directory, style, points, spacing)
    check(style, image[0], image[1], image[2], image[3], points, spacing)


def curvature_by_differences(style, points, spacing, step=1e-3):
    """The second derivatives of the swell's height, and of the ripple's, along the sheet, by central differences of NumPy's slopes."""
    x, z = points[:, 0].astype(np.float64), points[:, 1].astype(np.float64)
    out = []
    for slope in (lambda px, pz: np.stack([spectrum._terms(style, px, pz, WHEN, spacing).slope_x, spectrum._terms(style, px, pz, WHEN, spacing).slope_z]),
                  lambda px, pz: np.stack(spectrum.detail_slope(style, px, pz, WHEN, None, 0.0))):
        along_x = (slope(x + step, z) - slope(x - step, z)) / (2 * step)
        along_z = (slope(x, z + step) - slope(x, z - step)) / (2 * step)
        out.append(np.stack([along_x[0], 0.5 * (along_x[1] + along_z[0]), along_z[1]], axis=-1))
    return out


@pytest.mark.parametrize('style', [LAKE, CHOPPY], ids=lambda style: style.name)
def test_the_slang_curvature_is_the_derivative_of_its_slope(device, probe_directory, style):
    """The caustics read the bend of the slope as these closed forms: the swell's exactly, and the ripple's but for how its gusts vary its strength."""
    points = sample_points(style)
    image = run_slang(device, probe_directory, style, points)
    swell, ripple = curvature_by_differences(style, points, 0.0)
    assert np.abs(image[4][:, :3] - swell).max() < 0.01 * np.abs(swell).max()
    assert np.abs(image[5][:, :3] - ripple).max() < 0.2 * np.abs(ripple).max()
