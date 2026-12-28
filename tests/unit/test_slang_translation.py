"""What :mod:`~OpenGLContext.render.slang` corrects in ``slangc``'s translations: negated vectors and invariant positions.

``slangc`` writes the negation of a vector in WGSL as ``vecN(0) - operand`` with no parentheses about the operand.
A module that says ``// invariant: position`` has invariant positions in its WGSL and SPIR-V: a pass that tests
depth for equality against the depth another pipeline wrote needs the two vertex stages to work out the same
position, which ``@invariant`` and the ``Invariant`` decoration require of the compiler.
"""
import shutil
import subprocess

import numpy as np
import pytest

from OpenGLContext.render import slang
from OpenGLContext.render.device import BindingKind, BindingLayout, BufferBinding, BufferUsage, ComputePipelineDescription, ShaderStages
from tests.helpers.slang_modules import device_of

# Negations of a vector whose operand is a sum or a difference, written out or held in a name.
NEGATIONS = """
[[vk::binding(0, 0)]] StructuredBuffer<float4> given;
[[vk::binding(1, 0)]] RWStructuredBuffer<float4> made;
float3 negated(float3 value) { return -(value * 1.0 + 2.0); }
[shader("compute")] [numthreads(1, 1, 1)] void run() {
    float3 f = given[0].xyz, g = given[1].xyz;
    float3 difference = f - 1.0;
    made[0] = float4(-difference, -(f.x + g.y));
    made[1] = float4(-(0.5 + 0.25 * f), 0.0);
    made[2] = float4(g - -(f - g), 0.0);
    made[3] = float4(-(-(f - g)) * 2.0, 0.0);
    made[4] = float4(negated(f), 0.0);
    made[5] = float4(max(-(f + g), -(g - f)), 0.0);
}
"""

BODY = """
struct Varying { float4 position : SV_Position; float4 colour : TEXCOORD0; };
[shader("vertex")] Varying place(float3 at : POSITION) {
    Varying made;
    made.position = float4(at, 1.0);
    made.colour = float4(at, 1.0);
    return made;
}
[shader("vertex")] float4 depth(float3 at : POSITION) : SV_Position { return float4(at, 1.0); }
[shader("fragment")] float4 paint(Varying found) : SV_Target { return found.colour + found.position; }
"""

BUILTIN, POSITION, INVARIANT = 11, 0, 18
OP_DECORATE, OP_MEMBER_DECORATE = 71, 72


def decorations(code):
    """``(positions, invariants)``: the targets (with the member, for a member) SPIR-V decorates as each."""
    words = np.frombuffer(code, np.uint32)
    positions, invariants, at = set(), set(), 5
    while at < len(words):
        length, op = int(words[at]) >> 16, int(words[at]) & 0xFFFF
        operands = [int(word) for word in words[at + 1:at + length]]
        if op in (OP_DECORATE, OP_MEMBER_DECORATE):
            size = 2 if op == OP_MEMBER_DECORATE else 1
            target, rest = tuple(operands[:size]), operands[size:]
            if rest[:2] == [BUILTIN, POSITION]:
                positions.add(target)
            if rest[:1] == [INVARIANT]:
                invariants.add(target)
        at += length
    return positions, invariants


def validated(code, tmp_path):
    checker = shutil.which('spirv-val')
    if checker is None:
        return
    path = tmp_path / 'module.spv'
    path.write_bytes(code)
    done = subprocess.run([checker, '--target-env', 'vulkan1.3', str(path)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.fixture
def modules(tmp_path):
    if not slang.compiler_found():
        pytest.skip('no slangc')
    (tmp_path / 'fixed.slang').write_text('// A draw two pipelines make.\n//\n// invariant: position\n' + BODY, encoding='utf-8')
    (tmp_path / 'free.slang').write_text(BODY, encoding='utf-8')
    return tmp_path


def contents(device, buffer, size):
    if device.api == 'webgpu':
        return bytes(device.wgpu.queue.read_buffer(buffer.wgpu, 0, size))
    return buffer.read(size)


@pytest.mark.parametrize('api', ['webgpu', 'vulkan'])
def test_a_negated_vector_is_the_negation_of_all_of_it(api, tmp_path, monkeypatch):
    if not slang.compiler_found():
        pytest.skip('no slangc')
    monkeypatch.setenv('OPENGLCONTEXT_WEBGPU_ADAPTER', 'software')
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
    (tmp_path / 'negate.slang').write_text(NEGATIONS, encoding='utf-8')
    f, g = np.array([3.0, -5.0, 7.0], np.float32), np.array([0.5, 2.0, -1.0], np.float32)
    expected = np.array([
        (*-(f - 1), -(f[0] + g[1])), (*-(0.5 + 0.25 * f), 0), (*(g + (f - g)), 0), (*(2 * (f - g)), 0),
        (*-(f + 2), 0), (*np.maximum(-(f + g), -(g - f)), 0)], np.float32)
    device = device_of(api)
    try:
        group = (BindingLayout(0, BindingKind.STORAGE, ShaderStages.COMPUTE),
                 BindingLayout(1, BindingKind.STORAGE_READ_WRITE, ShaderStages.COMPUTE))
        program = slang.module_program(device, 'negate', compute='run', directory=tmp_path, compiled=tmp_path / 'none')
        pipeline = device.create_compute_pipeline(ComputePipelineDescription(program, (group,)))
        given = np.array([(*f, 0), (*g, 0)], np.float32)
        made = device.create_buffer(BufferUsage.STORAGE | BufferUsage.COPY_SRC, size=expected.nbytes)
        bound = device.create_bind_group(pipeline, 0, [
            BufferBinding(0, device.create_buffer(BufferUsage.STORAGE, data=given)), BufferBinding(1, made)])
        frame = device.begin_frame()
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, bound)
            encoder.dispatch(1)
        device.submit(frame)
        found = np.frombuffer(contents(device, made, expected.nbytes), np.float32).reshape(expected.shape)
    finally:
        device.close()
    assert np.allclose(found, expected), found


def load(directory, module, language):
    return slang.load(module, language, directory=directory, compiled=directory / 'none').code


def test_every_position_of_the_wgsl_is_invariant(modules):
    code = load(modules, 'fixed', 'wgsl')
    assert code.count('@builtin(position)') >= 3
    assert code.count('@invariant @builtin(position)') == code.count('@builtin(position)')


def test_every_position_of_the_spirv_is_invariant(modules, tmp_path):
    code = load(modules, 'fixed', 'spirv')
    positions, invariants = decorations(code)
    assert positions and positions == invariants
    validated(code, tmp_path)


def test_a_module_that_does_not_ask_is_left_as_it_is_compiled(modules):
    assert '@invariant' not in load(modules, 'free', 'wgsl')
    positions, invariants = decorations(load(modules, 'free', 'spirv'))
    assert positions and not invariants


@pytest.mark.parametrize('module', ['terrain', 'vegetation'])
def test_the_layers_the_gbuffer_redraws_are_invariant(module):
    """passes/device/gbuffertargets.py draws them again testing depth for equality."""
    if not slang.compiler_found():
        pytest.skip('no slangc')
    assert '@invariant @builtin(position)' in slang.load(module, 'wgsl').code
    positions, invariants = decorations(slang.load(module, 'spirv').code)
    assert positions and positions == invariants
