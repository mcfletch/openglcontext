"""Checks that a graphics API's backend answers the render protocols the way the passes rely on.

A backend author subclasses the ``*Conformance`` classes in a test module, and the
``conformance`` fixture of :mod:`OpenGLContext.testing.plugin` runs every case against each
registered API with a real context behind it:

.. code-block:: python

    from OpenGLContext.testing import conformance

    class TestResources(conformance.ResourceConformance): pass
    class TestPrograms(conformance.ProgramConformance): pass

A case takes the fixture's :class:`ConformanceTarget` and reads the API's backend from it.  A case
that applies to one kind of API skips on the others with the reason: the calls on a current
context belong to the GL family (desktop OpenGL and OpenGL ES), and the device interface belongs
to WebGPU and other APIs that make a device.  A case that needs an optional feature names it with
:func:`requires`, and the skip says which feature the context lacks.

The classes are:

- :class:`BackendConformance`: the name, the context key, the driver report, the capability
  report, and that every method of the GL-family protocols is present.
- :class:`ResourceConformance`: buffers, textures, samplers and vertex arrays made, written,
  read back and deleted.
- :class:`ProgramConformance`: programs linked, introspected and refused with the stage named.
- :class:`TargetConformance`: targets, passes, readback orientation, fences and timers.
- :class:`DrawConformance`: a triangle drawn and read back, every topology, the draws a context
  may lack.
- :class:`StateConformance`: the pipeline state cache applies a change once and reapplies after
  ``forget``.
- :class:`ErrorConformance`: which class each kind of failure raises.
- :class:`DeviceConformance`: the device interface of :mod:`OpenGLContext.render.device`.

:data:`CONFORMANCE` lists them.  Each case is an ordinary method, so a test calls one directly on
a target it built itself.
"""
from __future__ import annotations

import contextlib
import functools
import inspect
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np
import pytest

from OpenGLContext.render import api as render_api, backend as render_backend
from OpenGLContext.render.backend import GLFamilyBackend
from OpenGLContext.render.capabilities import FEATURES, DriverReport, RenderCapabilities
from OpenGLContext.render.device import (
    APIUnavailable, BufferHint, BufferUsage, ColorOps, DepthOps, DeviceClosed, DeviceUnavailable, IndexFormat, LoadOp,
    PipelineDescription, PrimitiveTopology, ProgramDescription, SamplerDescription, ShaderStage, ShaderStageSource,
    SourceProgram, TargetIncomplete, TextureDescription, TextureFormat, TextureTarget, TextureUsage, VertexAttribute,
    VertexFormat, VertexLayout,
)
from OpenGLContext.render.draws import DrawBackend
from OpenGLContext.render.programs import MemoryBarrier, ProgramBackend, ProgramError, stage_description
from OpenGLContext.render.resources import ResourceBackend
from OpenGLContext.render.state import ColorMask, PipelineState
from OpenGLContext.render.targets import TargetBackend
from OpenGLContext.testing.glcontext import api_unavailable, glsl_compiler_unavailable, hidden_window, webgpu_device, webgpu_unavailable

__all__ = [
    'BackendConformance',
    'CONFORMANCE',
    'ConformanceTarget',
    'DeviceConformance',
    'DrawConformance',
    'ErrorConformance',
    'ProgramConformance',
    'ResourceConformance',
    'StateConformance',
    'TargetConformance',
    'open_target',
    'protocol_methods',
    'registered_apis',
    'requires',
]

#: The protocols whose methods a backend that makes resources by calls provides, in the order they are checked.
FAMILY_PROTOCOLS = (ResourceBackend, ProgramBackend, TargetBackend, DrawBackend, GLFamilyBackend)

#: Methods only a backend of the GL family has; one of them present says the backend claims the family.
_FAMILY_SIGNS = ('create_buffer', 'create_program', 'create_target', 'draw_arrays')


def registered_apis() -> tuple[str, ...]:
    """The names of the graphics APIs a context definition accepts: ``gl``, ``gles``, ``webgpu`` and any added to the registry."""
    return render_api.names()


def protocol_methods(protocol: type) -> dict[str, inspect.Signature]:
    """The public methods ``protocol`` declares itself, by name, with each signature minus ``self``."""
    found: dict[str, inspect.Signature] = {}
    for name, member in vars(protocol).items():
        if name.startswith('_') or not inspect.isfunction(member):
            continue
        parameters = list(inspect.signature(member).parameters.values())[1:]
        found[name] = inspect.Signature(parameters)
    return found


@dataclass
class ConformanceTarget:
    """One API under test: its backend, with a context current, and its device where it makes one.

    ``backend`` is what :func:`OpenGLContext.render.backend.current` answers while the context is current.
    ``device`` is a :class:`~OpenGLContext.render.device.Device` for an API that is driven through one, and None otherwise.
    """

    api: str
    backend: Any
    device: Any = None
    #: Makes another device of the API as a context manager, for a case that closes one; None for an API with no device.
    new_device: Optional[Callable[[], Any]] = None

    @property
    def call_driven(self) -> bool:
        """Whether the backend claims the GL family: it makes resources through calls on the current context."""
        return any(hasattr(self.backend, name) for name in _FAMILY_SIGNS)

    def family(self) -> GLFamilyBackend:
        """The backend as a :class:`~OpenGLContext.render.backend.GLFamilyBackend`; the case skips for an API that is not one."""
        if not self.call_driven:
            pytest.skip('the %s backend is driven through a device and has no calls on the current context' % (self.api,))
        return self.backend  # type: ignore[no-any-return]  # a family backend is checked to have every method by the first case

    def the_device(self) -> Any:
        """The device of an API that makes one; the case skips for an API that has none."""
        if self.device is None:
            pytest.skip('the %s backend makes no device; it is driven by calls on the current context' % (self.api,))
        return self.device

    def capabilities(self) -> RenderCapabilities:
        """What the current context reports of itself, asked of this target's backend."""
        return RenderCapabilities.detect(backend=self.backend)

    def require(self, feature: str) -> None:
        """Skip the case unless the context has the named capability feature."""
        if not self.capabilities().has(feature):
            pytest.skip('this %s context has no %s' % (self.api, feature.replace('_', ' ')))


@contextlib.contextmanager
def open_target(api: str) -> Iterator[ConformanceTarget]:
    """A :class:`ConformanceTarget` for ``api`` with its context current for the body, gone afterwards.

    Skips the calling test where the machine will not make a context or device of that API, saying why.
    A GL-family context is a small hidden or offscreen one (see :func:`~OpenGLContext.testing.glcontext.hidden_window`),
    and WebGPU's device is on the software adapter unless ``OPENGLCONTEXT_WEBGPU_ADAPTER`` names another.
    Another registered API is tested through the device its backend's ``create_device()`` makes, and the case skips
    for a backend that has no such call.
    """
    if api == 'webgpu':
        reason = webgpu_unavailable('software')
        if reason:
            pytest.skip(reason)
        with webgpu_device() as device:
            yield ConformanceTarget(api, render_api.for_api(api), device, webgpu_device)
        return
    if api not in ('gl', 'gles'):
        backend = render_api.for_api(api)
        make_device = getattr(backend, 'create_device', None)
        if make_device is None or backend.drives_current_context:
            pytest.skip(
                'no context to make for the %s API: this fixture opens a hidden window for gl and gles and asks '
                'a device-driven backend for create_device(); give the project its own conformance fixture '
                '(docs/adding-a-graphics-api.rst)' % (api,))
        try:
            device = make_device()
        except APIUnavailable as err:
            pytest.skip(str(err))

        @contextlib.contextmanager
        def another() -> Iterator[Any]:
            other = make_device()
            try:
                yield other
            finally:
                other.close()

        try:
            yield ConformanceTarget(api, backend, device, another)
        finally:
            device.close()
        return
    reason = api_unavailable(api)
    if reason:
        pytest.skip(reason)
    with hidden_window('conformance %s' % (api,), size=(32, 32), api=api):
        yield ConformanceTarget(api, render_backend.current(), None)


def requires(feature: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Mark a case that runs only on a context with the capability feature ``feature``.

    The case's ``conformance`` argument is the target; where the target lacks the feature the case skips and
    the report says which.
    """
    def wrap(case: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(case)
        def guarded(*args: Any, **named: Any) -> Any:
            target = named['conformance'] if 'conformance' in named else args[1]
            target.family()
            target.require(feature)
            return case(*args, **named)
        return guarded
    return wrap


# -- what the cases draw ---------------------------------------------------------------------------

VERTEX = """#version 330 core
layout(location = 0) in vec2 aPosition;
void main() { gl_Position = vec4(aPosition, 0.0, 1.0); }
"""

FRAGMENT = """#version 330 core
out vec4 colour;
void main() { colour = vec4(1.0, 0.0, 0.0, 1.0); }
"""

#: One triangle that covers the whole of clip space.
COVERING = np.array([-1.0, -1.0, 3.0, -1.0, -1.0, 3.0], dtype=np.float32)
POSITIONS = VertexLayout(8, (VertexAttribute(VertexFormat.FLOAT32X2, 0, 0),))
RENDERABLE = TextureUsage.SAMPLED | TextureUsage.RENDER | TextureUsage.COPY_SRC | TextureUsage.COPY_DST
SIZE = 8


def rgba(width: int, height: int, seed: int = 1) -> np.ndarray:
    """A ``(height, width, 4)`` uint8 array that differs at every texel."""
    return (np.arange(width * height * 4, dtype=np.uint32) * seed % 251).astype(np.uint8).reshape(height, width, 4)


class Scene:
    """A target of one RGBA8 texture and the program that draws it red, on a GL-family backend."""

    def __init__(self, family: GLFamilyBackend, size: int = SIZE) -> None:
        self.family = family
        self.size = size
        self.texture = family.create_texture(TextureDescription(size, size, TextureFormat.RGBA8_UNORM, RENDERABLE))
        self.target = family.create_target([TextureTarget(self.texture)], label='conformance')
        self.program = family.create_program(stage_description((ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, FRAGMENT)))
        self.vertices = family.create_buffer(BufferUsage.VERTEX, data=COVERING)
        self.mesh = family.create_mesh(PrimitiveTopology.TRIANGLE_LIST, [(self.vertices, POSITIONS)], 3)

    def draw(self, draw: Optional[Callable[[], None]] = None) -> np.ndarray:
        """Clear to black, draw (the covering triangle unless ``draw`` says how), and the picture read back."""
        with self.target.begin([ColorOps(clear=(0.0, 0.0, 0.0, 1.0))]):
            self.family.use_program(self.program.id)
            (draw or self.mesh.draw)()
        return self.target.read_color(0, 0, self.size, self.size)


# -- the backend object -------------------------------------------------------------------------------


class BackendConformance:
    """The name, context key, driver report and capability report of a backend."""

    def test_the_api_is_a_registered_name(self, conformance: ConformanceTarget) -> None:
        assert conformance.backend.api == conformance.api
        assert conformance.api in registered_apis()

    def test_the_context_key_is_none_or_names_the_current_context(self, conformance: ConformanceTarget) -> None:
        key = conformance.backend.context_key()
        hash(key)
        if conformance.call_driven:
            assert key is not None, 'a context is current, so it has a key'
            assert conformance.backend.context_key() == key
        else:
            assert key is None, 'a device-driven API has no current context to name'

    def test_the_driver_report_has_a_version_or_the_api_says_it_has_none(self, conformance: ConformanceTarget) -> None:
        try:
            report = conformance.backend.read_driver()
        except DeviceUnavailable:
            assert not conformance.call_driven, 'a call-driven backend reports its context'
            return
        assert isinstance(report, DriverReport)
        assert report.version
        assert all(isinstance(name, str) for name in report.extensions)

    def test_the_capability_report_answers_every_feature_with_a_bool(self, conformance: ConformanceTarget) -> None:
        conformance.family()
        caps = conformance.capabilities()
        assert caps.api == conformance.api
        assert caps.detected
        assert all(isinstance(caps.has(name), bool) for name in FEATURES)

    def test_the_limits_are_positive_integers(self, conformance: ConformanceTarget) -> None:
        conformance.family()
        limits = dict(conformance.capabilities().limit_items)
        assert limits, 'the context reports limits'
        assert all(isinstance(value, int) and value > 0 for value in limits.values()), limits

    def test_a_call_driven_backend_has_every_method_of_the_protocols(self, conformance: ConformanceTarget) -> None:
        backend = conformance.family()
        wrong: list[str] = []
        for protocol in FAMILY_PROTOCOLS:
            for name, declared in protocol_methods(protocol).items():
                member = getattr(backend, name, None)
                if not callable(member):
                    wrong.append('%s.%s is missing' % (protocol.__name__, name))
                    continue
                try:
                    found = inspect.signature(member)
                except (TypeError, ValueError):
                    continue
                if any(p.kind is p.VAR_POSITIONAL for p in found.parameters.values()):
                    continue
                if list(found.parameters) != list(declared.parameters):
                    wrong.append('%s.%s takes (%s), the protocol says (%s)' % (
                        protocol.__name__, name, ', '.join(found.parameters), ', '.join(declared.parameters)))
        assert not wrong, wrong


# -- resources ----------------------------------------------------------------------------------------


class ResourceConformance:
    """Buffers, textures, samplers and vertex arrays: made, written, read back and deleted."""

    def test_a_buffer_made_of_data_reads_it_back(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        data = np.arange(16, dtype=np.float32)
        buffer = family.create_buffer(BufferUsage.VERTEX, data=data)
        assert buffer.size == data.nbytes
        assert buffer.id
        assert np.array_equal(np.frombuffer(buffer.read(), dtype=np.float32), data)

    def test_a_write_changes_its_range_and_leaves_the_rest(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        buffer = family.create_buffer(BufferUsage.VERTEX, data=np.zeros(8, dtype=np.float32))
        buffer.write(np.array([1.0, 2.0], dtype=np.float32), offset=8)
        assert np.frombuffer(buffer.read(), dtype=np.float32).tolist() == [0, 0, 1, 2, 0, 0, 0, 0]

    def test_a_write_past_the_end_raises_value_error(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        buffer = family.create_buffer(BufferUsage.VERTEX, size=8)
        with pytest.raises(ValueError):
            buffer.write(np.zeros(4, dtype=np.float32), offset=4)

    def test_replace_keeps_the_name_and_gives_new_storage(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        buffer = family.create_buffer(BufferUsage.VERTEX, data=np.ones(4, dtype=np.float32), hint=BufferHint.STREAM)
        name = buffer.id
        buffer.replace(np.full(8, 7.0, dtype=np.float32))
        assert buffer.id == name
        assert buffer.size == 32
        assert np.frombuffer(buffer.read(), dtype=np.float32).tolist() == [7.0] * 8

    def test_a_copy_moves_a_range_between_buffers_on_the_device(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        source = family.create_buffer(BufferUsage.VERTEX, data=np.arange(8, dtype=np.float32))
        target = family.create_buffer(BufferUsage.VERTEX, data=np.zeros(8, dtype=np.float32))
        target.copy_from(source, size=12, source_offset=8, offset=16)
        assert np.frombuffer(target.read(), dtype=np.float32).tolist() == [0, 0, 0, 0, 2, 3, 4, 0]
        target.copy_from(source)
        assert np.frombuffer(target.read(), dtype=np.float32).tolist() == list(range(8))

    def test_a_copy_past_either_end_raises_value_error(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        source = family.create_buffer(BufferUsage.VERTEX, size=16)
        target = family.create_buffer(BufferUsage.VERTEX, size=8)
        with pytest.raises(ValueError):
            target.copy_from(source)
        with pytest.raises(ValueError):
            target.copy_from(source, size=8, source_offset=12)
        with pytest.raises(ValueError):
            target.copy_from(source, size=4, offset=6)

    def test_a_buffer_deleted_twice_is_deleted_once(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        buffer = family.create_buffer(BufferUsage.VERTEX, size=16)
        buffer.delete()
        assert buffer.id == 0
        buffer.delete()

    def test_a_deleted_buffer_binds_no_buffer(self, conformance: ConformanceTarget) -> None:
        family: Any = conformance.family()
        api = family.resource_kit.api
        buffer = family.create_buffer(BufferUsage.VERTEX, size=16)
        buffer.bind()
        assert int(api.glGetIntegerv(api.GL_ARRAY_BUFFER_BINDING)) == buffer.id
        buffer.delete()
        buffer.bind()
        assert int(api.glGetIntegerv(api.GL_ARRAY_BUFFER_BINDING)) == 0
        buffer.unbind()

    def test_deleting_by_name_ignores_zero_and_names_that_are_nothing(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        family.delete_buffers([])
        family.delete_buffers([0, 99999])
        family.delete_textures([0, 99999])
        family.delete_vertex_arrays([0, 99999])

    def test_a_texture_written_reads_back_as_written(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        texels = rgba(4, 4)
        texture = family.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, RENDERABLE))
        assert texture.format is TextureFormat.RGBA8_UNORM and (texture.width, texture.height) == (4, 4)
        texture.write(texels)
        assert np.array_equal(texture.read(floats=False), texels)

    def test_a_write_at_an_offset_changes_that_region_only(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        texture = family.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, RENDERABLE))
        texture.write(np.zeros((4, 4, 4), np.uint8))
        patch = np.full((2, 2, 4), 200, np.uint8)
        texture.write(patch, x=1, y=2)
        found = texture.read(floats=False)
        assert np.array_equal(found[2:4, 1:3], patch)
        assert found[0].sum() == 0 and found[:, 0].sum() == 0

    def test_a_float_texture_keeps_floats(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        conformance.require('float_render_target')
        texels = (np.arange(16, dtype=np.float32) / 7.0).reshape(2, 2, 4)
        texture = family.create_texture(TextureDescription(2, 2, TextureFormat.RGBA32_FLOAT, RENDERABLE))
        texture.write(texels)
        assert np.allclose(texture.read(floats=True), texels)

    def test_a_one_channel_texture_reads_its_channel(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        texture = family.create_texture(TextureDescription(4, 4, TextureFormat.R8_UNORM, RENDERABLE))
        texels = (np.arange(16, dtype=np.uint8) * 9).reshape(4, 4, 1)
        texture.write(texels)
        assert np.array_equal(texture.read(floats=False)[..., 0], texels[..., 0])

    def test_a_write_that_does_not_fit_the_format_raises_value_error(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        texture = family.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, RENDERABLE))
        with pytest.raises(ValueError):
            texture.write(np.zeros((4, 4, 3), np.uint8))
        with pytest.raises(ValueError):
            texture.write(np.zeros((4, 4, 4), np.int64))

    def test_mipmaps_of_a_flat_texture_are_the_same_flat_colour(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        texture = family.create_texture(TextureDescription(8, 8, TextureFormat.RGBA8_UNORM, RENDERABLE, mip_levels=4))
        texture.write(np.full((8, 8, 4), 90, np.uint8))
        texture.generate_mipmaps()
        assert texture.mip_levels == 4
        assert np.all(texture.read(level=3, floats=False) == 90)

    def test_a_texture_deleted_twice_is_deleted_once(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        texture = family.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, RENDERABLE))
        texture.delete()
        assert texture.id == 0
        texture.delete()

    def test_a_texture_copy_on_the_gpu_matches_its_source(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        if not family.supports_image_copy():
            texture = family.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, RENDERABLE))
            with pytest.raises(DeviceUnavailable):
                texture.copy_to(texture, 1, 1)
            return
        texels = rgba(4, 4, 3)
        source = family.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, RENDERABLE))
        copy = family.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, RENDERABLE))
        source.write(texels)
        source.copy_to(copy, 4, 4)
        assert np.array_equal(copy.read(floats=False), texels)

    def test_a_sampler_has_a_name_and_is_deleted_once(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        description = SamplerDescription()
        sampler = family.create_sampler(description)
        assert sampler.id and sampler.description == description
        sampler.bind(0)
        sampler.delete()
        assert sampler.id == 0
        sampler.delete()

    def test_the_texture_unit_and_binding_are_read_back(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        kind = TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, RENDERABLE).kind
        texture = family.create_texture(TextureDescription(2, 2, TextureFormat.RGBA8_UNORM, RENDERABLE))
        family.select_texture_unit(3)
        assert family.active_texture_unit() == 3
        family.bind_texture(kind, texture.id)
        assert family.bound_texture(kind) == texture.id
        family.bind_texture(kind, 0)
        assert family.bound_texture(kind) == 0
        family.select_texture_unit(0)

    def test_the_level_size_is_the_size_the_driver_holds(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        kind = TextureDescription(6, 4, TextureFormat.RGBA8_UNORM, RENDERABLE).kind
        texture = family.create_texture(TextureDescription(6, 4, TextureFormat.RGBA8_UNORM, RENDERABLE))
        assert family.texture_level_size(kind, texture.id) == (6, 4)

    def test_the_context_has_an_identity_that_holds_still(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        first = family.context_identity()
        assert first is not None
        hash(first)
        assert family.context_identity() == first

    def test_an_array_buffer_is_made_with_no_context_call_until_it_is_bound(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        if not family.array_buffers_available():
            with pytest.raises(DeviceUnavailable):
                family.array_buffer(np.zeros(4, np.float32))
            return
        held = family.array_buffer(np.arange(4, dtype=np.float32))
        assert held.size == 16 and not held.copied
        held.bind()
        assert held.copied
        held.unbind()


# -- programs -----------------------------------------------------------------------------------------


class ProgramConformance:
    """Programs linked, introspected and refused with the stage named."""

    def test_a_program_links_and_lists_its_inputs(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        program = family.create_program(
            stage_description((ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, FRAGMENT)), attributes={'aPosition': 0})
        assert program.id
        assert program.stages == (ShaderStage.VERTEX, ShaderStage.FRAGMENT)
        assert program.attributes()['aPosition'].kind == 'vec2'
        assert program.attributes()['aPosition'].location == 0
        assert family.attribute_names(program.id) == ['aPosition']
        assert family.attribute_location(program.id, 'aPosition') == 0

    def test_a_uniform_has_a_location_and_a_missing_one_is_minus_one(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        program = family.create_program(stage_description(
            (ShaderStage.VERTEX, VERTEX),
            (ShaderStage.FRAGMENT, '#version 330 core\nuniform vec4 tint;\nout vec4 c;\nvoid main() { c = tint; }\n')))
        found = program.uniforms()['tint']
        assert (found.kind, found.size, found.array) == ('vec4', 1, False)
        assert program.uniform_location('tint') == found.location >= 0
        assert family.uniform_location(program.id, 'tint') == found.location
        assert program.uniform_location('absent') == -1
        assert family.uniform_location(program.id, 'absent') == -1

    def test_a_block_member_has_the_byte_offset_the_driver_gave_it(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        fragment = ('#version 330 core\nlayout(std140) uniform Block { vec4 first; float second; };\n'
                    'out vec4 colour;\nvoid main() { colour = first * second; }\n')
        program = family.create_program(stage_description((ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, fragment)))
        assert family.uniform_offsets(program.id, ['first', 'second', 'absent']) == {'first': 0, 'second': 16}
        assert family.uniform_offsets(program.id, ['absent']) == {}

    def test_a_stage_the_compiler_refuses_names_the_stage_the_log_and_the_line(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        broken = '#version 330 core\nout vec4 colour;\nvoid main() { colour = vec4(1.0) + ; }\n'
        with pytest.raises(ProgramError) as refused:
            family.create_program(stage_description(
                (ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, broken), label='broken'))
        error = refused.value
        assert error.stage == 'fragment'
        assert error.log.strip()
        assert error.source == broken
        assert error.label == 'broken'
        assert any(number == 3 for number, _text in error.lines), error.lines

    def test_a_link_the_driver_refuses_is_a_program_error_of_stage_link(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        # A function declared and never defined compiles, and every driver refuses it at the link
        fragment = '#version 330 core\nfloat missing();\nout vec4 colour;\nvoid main() { colour = vec4(missing()); }\n'
        with pytest.raises(ProgramError) as refused:
            family.create_program(stage_description((ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, fragment)))
        assert refused.value.stage == 'link'
        assert refused.value.log.strip()

    def test_a_refused_program_leaves_the_program_in_use_as_it_was(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        working = family.create_program(stage_description((ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, FRAGMENT)))
        family.use_program(working.id)
        with pytest.raises(ProgramError):
            family.create_program(stage_description((ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, 'void main() {')))
        assert family.current_program() == working.id
        family.use_program(0)

    def test_a_program_is_used_and_deleted_by_name_and_by_object(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        program = family.create_program(stage_description((ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, FRAGMENT)))
        family.use_program(program.id)
        assert family.current_program() == program.id
        family.use_program(0)
        assert family.current_program() == 0
        program.use()
        assert family.current_program() == program.id
        family.use_program(0)
        program.delete()
        assert program.id == 0
        program.delete()
        family.delete_program(0)

    def test_the_driver_log_of_a_linked_program_is_text(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        program = family.create_program(stage_description((ShaderStage.VERTEX, VERTEX), (ShaderStage.FRAGMENT, FRAGMENT)))
        assert isinstance(family.info_log(program.id), str)

    @requires('compute')
    def test_a_compute_program_writes_a_storage_buffer(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        source = ('#version 430\nlayout(local_size_x = 4) in;\nlayout(std430, binding = 0) buffer Out { uint values[]; };\n'
                  'void main() { values[gl_GlobalInvocationID.x] = gl_GlobalInvocationID.x + 1u; }\n')
        program = family.create_program(stage_description((ShaderStage.COMPUTE, source)))
        buffer = family.create_buffer(BufferUsage.STORAGE, data=np.zeros(8, np.uint32))
        buffer.bind_base(0)
        program.use()
        family.dispatch_compute(2)
        family.memory_barrier(MemoryBarrier.STORAGE_BUFFER | MemoryBarrier.BUFFER_UPDATE)
        assert np.frombuffer(buffer.read(), dtype=np.uint32).tolist() == [1, 2, 3, 4, 5, 6, 7, 8]
        family.use_program(0)


# -- targets ------------------------------------------------------------------------------------------


class TargetConformance:
    """Targets, passes, readback orientation, fences and timers."""

    def test_a_pass_clears_every_texel_to_the_clear_value(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        with scene.target.begin([ColorOps(clear=(0.0, 1.0, 0.0, 1.0))]):
            pass
        picture = scene.target.read_color(0, 0, SIZE, SIZE)
        assert picture.shape == (SIZE, SIZE, 4) and picture.dtype == np.uint8
        assert np.all(picture == [0, 255, 0, 255])

    def test_the_first_row_read_is_the_bottom_row(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        with scene.target.begin([ColorOps(clear=(0.0, 0.0, 0.0, 1.0))]) as encoder:
            encoder.set_scissor(0, 0, SIZE, SIZE // 2)
            encoder.clear(color=(1.0, 0.0, 0.0, 1.0))
        picture = scene.target.read_color(0, 0, SIZE, SIZE)
        assert np.all(picture[0] == [255, 0, 0, 255]), 'row 0 is the bottom of the target'
        assert np.all(picture[-1] == [0, 0, 0, 255])

    def test_a_pass_puts_back_the_framebuffer_and_viewport_it_found(self, conformance: ConformanceTarget) -> None:
        from OpenGLContext.render import state

        family = conformance.family()
        cache = state.cache()
        scene = Scene(family)
        window = family.window_target()
        with window.begin([ColorOps(load=LoadOp.LOAD)], viewport=(1, 2, 3, 4)):
            before = (cache.framebuffer(), cache.viewport())
            with scene.target.begin([ColorOps()], viewport=(0, 0, 4, 4)):
                assert cache.framebuffer() == scene.target.framebuffer
            assert (cache.framebuffer(), cache.viewport()) == before

    def test_a_target_of_no_attachments_is_incomplete_with_a_status(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        empty = family.create_target()
        with pytest.raises(TargetIncomplete) as refused:
            empty.check()
        assert refused.value.status

    def test_the_window_target_is_one_object_for_the_context(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        assert family.window_target() is family.window_target()

    def test_a_renderbuffer_is_drawn_into_and_deleted_once(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        storage = family.create_renderbuffer(4, 4, TextureFormat.RGBA8_UNORM)
        target = family.create_target([TextureTarget(storage)])
        with target.begin([ColorOps(clear=(1.0, 0.0, 0.0, 1.0))]):
            pass
        assert np.all(target.read_color(0, 0, 4, 4) == [255, 0, 0, 255])
        target.delete()
        storage.delete()
        storage.delete()

    def test_a_fence_is_reached_once_the_commands_before_it_finish(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        fence = family.create_fence()
        assert fence.wait(timeout=5.0)
        assert fence.ready()
        fence.delete()
        fence.delete()

    def test_timer_queries_measure_or_the_api_says_it_cannot(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        if not family.timer_queries_available():
            with pytest.raises(DeviceUnavailable):
                family.create_timer_queries(1)
            return
        (query,) = family.create_timer_queries(1)
        query.begin()
        scene = Scene(family)
        scene.draw()
        query.end()
        family.finish()
        assert query.ready()
        assert query.nanoseconds() >= 0
        family.delete_timer_queries([query])

    def test_occlusion_queries_say_whether_a_draw_passed_a_sample_or_the_api_says_it_cannot(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        if not family.occlusion_queries_available():
            with pytest.raises(DeviceUnavailable):
                family.create_occlusion_queries(1)
            return
        drawn, empty = family.create_occlusion_queries(2)
        scene = Scene(family)

        def draw() -> None:
            drawn.begin()
            scene.mesh.draw()
            drawn.end()
            empty.begin()
            empty.end()
        scene.draw(draw)
        family.finish()
        assert drawn.ready() and empty.ready()
        assert drawn.passed() and not empty.passed()
        family.delete_occlusion_queries([drawn, empty])
        family.delete_occlusion_queries([])

    def test_a_depth_attachment_is_cleared_and_read_back(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        color = family.create_texture(TextureDescription(4, 4, TextureFormat.RGBA8_UNORM, RENDERABLE))
        depth = family.create_texture(TextureDescription(4, 4, TextureFormat.DEPTH24, TextureUsage.SAMPLED | TextureUsage.RENDER))
        target = family.create_target([TextureTarget(color)], TextureTarget(depth))
        with target.begin([ColorOps()], DepthOps(clear=0.25)):
            pass
        assert np.allclose(target.read_depth(0, 0, 4, 4), 0.25, atol=1e-3)

    def test_a_clear_writes_the_bound_framebuffer(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        with scene.target.begin([ColorOps()]):
            family.clear(color=(0.0, 0.0, 1.0, 1.0))
        assert np.all(scene.target.read_color(0, 0, SIZE, SIZE) == [0, 0, 255, 255])


# -- draws --------------------------------------------------------------------------------------------


class DrawConformance:
    """A triangle drawn and read back, every topology, and the draws a context may lack."""

    def test_a_triangle_that_covers_the_target_makes_every_texel_red(self, conformance: ConformanceTarget) -> None:
        scene = Scene(conformance.family())
        assert np.all(scene.draw() == [255, 0, 0, 255])

    def test_draw_arrays_draws_the_bound_inputs(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)

        def draw() -> None:
            scene.mesh.bind()
            family.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
            scene.mesh.unbind()
        assert np.all(scene.draw(draw) == [255, 0, 0, 255])

    def test_an_indexed_draw_reads_its_index_buffer(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        indices = family.create_buffer(BufferUsage.INDEX, data=np.array([0, 1, 2], dtype=np.uint16))
        mesh = family.create_mesh(PrimitiveTopology.TRIANGLE_LIST, [(scene.vertices, POSITIONS)], 3, indices, IndexFormat.UINT16)
        assert np.all(scene.draw(mesh.draw) == [255, 0, 0, 255])

    def test_a_draw_of_no_vertices_leaves_the_target_as_cleared(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)

        def draw() -> None:
            scene.mesh.bind()
            family.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 0)
            scene.mesh.unbind()
        assert np.all(scene.draw(draw) == [0, 0, 0, 255])

    def test_every_topology_but_patches_draws_or_raises_device_unavailable(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        for topology in PrimitiveTopology:
            if topology is PrimitiveTopology.PATCH_LIST:
                continue

            def draw(topology: PrimitiveTopology = topology) -> None:
                scene.mesh.bind()
                try:
                    family.draw_arrays(topology, 3)
                except DeviceUnavailable as unavailable:
                    assert topology.value in str(unavailable), 'the refusal names the topology'
                finally:
                    scene.mesh.unbind()
            scene.draw(draw)

    def test_multi_draws_with_lists_of_different_lengths_raise_value_error(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        with pytest.raises(ValueError):
            family.multi_draw_arrays(PrimitiveTopology.TRIANGLE_LIST, [0], [3, 3])
        with pytest.raises(ValueError):
            family.multi_draw_elements(PrimitiveTopology.TRIANGLE_LIST, [3, 3], [0])

    def test_a_multi_draw_makes_each_of_its_draws(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)

        def draw() -> None:
            scene.mesh.bind()
            family.multi_draw_arrays(PrimitiveTopology.TRIANGLE_LIST, [0, 0], [3, 3])
            scene.mesh.unbind()
        assert np.all(scene.draw(draw) == [255, 0, 0, 255])

    def test_a_base_vertex_draws_where_the_context_has_it_and_raises_device_unavailable_where_not(
            self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        shifted = family.create_buffer(BufferUsage.VERTEX, data=np.concatenate([np.zeros(2, np.float32), COVERING]))
        indices = family.create_buffer(BufferUsage.INDEX, data=np.array([0, 1, 2], dtype=np.uint32))
        mesh = family.create_mesh(PrimitiveTopology.TRIANGLE_LIST, [(shifted, POSITIONS)], 3, indices)
        has = conformance.capabilities().has('base_vertex')

        def draw() -> None:
            mesh.bind()
            try:
                if has:
                    family.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, IndexFormat.UINT32, 0, 1, 1)
                else:
                    with pytest.raises(DeviceUnavailable):
                        family.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 3, IndexFormat.UINT32, 0, 1, 1)
            finally:
                mesh.unbind()
        assert np.all(scene.draw(draw) == ([255, 0, 0, 255] if has else [0, 0, 0, 255]))

    def test_a_mesh_draws_with_a_base_vertex_whether_or_not_the_context_has_the_call(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        shifted = family.create_buffer(BufferUsage.VERTEX, data=np.concatenate([np.zeros(2, np.float32), COVERING]))
        indices = family.create_buffer(BufferUsage.INDEX, data=np.array([0, 1, 2], dtype=np.uint32))
        mesh = family.create_mesh(PrimitiveTopology.TRIANGLE_LIST, [(shifted, POSITIONS)], 3, indices)
        assert np.all(scene.draw(lambda: mesh.draw(base_vertex=1)) == [255, 0, 0, 255])

    def test_a_first_instance_draws_or_raises_device_unavailable(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)

        def draw() -> None:
            scene.mesh.bind()
            try:
                family.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3, 0, 1, 1)
            except DeviceUnavailable:
                pass
            finally:
                scene.mesh.unbind()
        scene.draw(draw)

    @requires('indirect_draw')
    def test_an_indirect_draw_reads_its_arguments_from_a_buffer(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        arguments = family.create_buffer(
            BufferUsage.INDIRECT, data=np.array([3, 1, 0, 0], dtype=np.uint32))

        def draw() -> None:
            scene.mesh.bind()
            family.draw_indirect(PrimitiveTopology.TRIANGLE_LIST, buffer=arguments)
            scene.mesh.unbind()
        assert np.all(scene.draw(draw) == [255, 0, 0, 255])

    def test_a_mesh_keeps_its_topology_and_count_and_is_deleted(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        scene = Scene(family)
        mesh = family.create_mesh(PrimitiveTopology.TRIANGLE_STRIP, [(scene.vertices, POSITIONS)], 3)
        assert mesh.topology is PrimitiveTopology.TRIANGLE_STRIP and mesh.count == 3
        mesh.delete()


# -- pipeline state -----------------------------------------------------------------------------------


class StateConformance:
    """The pipeline state cache applies a change once and reapplies after ``forget``."""

    def _cache(self, conformance: ConformanceTarget) -> Any:
        """A new state cache, and the binding module that changes the context behind its back.

        A GL-family backend names its binding as ``resource_kit.api``; that is not part of the protocols.
        """
        family: Any = conformance.family()
        return family.make_state_cache(), family.resource_kit.api

    def test_a_state_applied_is_the_state_the_cache_reports(self, conformance: ConformanceTarget) -> None:
        cache, _api = self._cache(conformance)
        wanted = PipelineState(color_mask=ColorMask.RED | ColorMask.ALPHA)
        cache.apply(wanted)
        assert cache.snapshot() == wanted

    def test_applying_a_state_twice_changes_the_context_once(self, conformance: ConformanceTarget) -> None:
        cache, _api = self._cache(conformance)
        changes = []
        cache.before_change = lambda: changes.append(1)
        wanted = PipelineState(color_mask=ColorMask.GREEN)
        cache.apply(wanted)
        made = len(changes)
        assert made >= 1
        cache.apply(wanted)
        assert len(changes) == made

    def test_forget_makes_the_next_apply_reach_the_context_again(self, conformance: ConformanceTarget) -> None:
        cache, api = self._cache(conformance)
        wanted = PipelineState(color_mask=ColorMask.ALL)
        cache.apply(wanted)
        api.glColorMask(False, False, False, False)
        cache.apply(wanted)
        assert not bool(np.ravel(api.glGetBooleanv(api.GL_COLOR_WRITEMASK))[0]), 'the cache believes the context is as applied'
        cache.forget()
        cache.apply(wanted)
        assert all(bool(value) for value in np.ravel(api.glGetBooleanv(api.GL_COLOR_WRITEMASK)))

    def test_a_scoped_state_is_put_back_however_the_block_ends(self, conformance: ConformanceTarget) -> None:
        cache, _api = self._cache(conformance)
        outside = PipelineState(color_mask=ColorMask.ALL)
        cache.apply(outside)
        with pytest.raises(RuntimeError):
            with cache.scoped(PipelineState(color_mask=ColorMask.NONE)):
                assert cache.snapshot().color_mask == ColorMask.NONE
                raise RuntimeError('the block ends badly')
        assert cache.snapshot().color_mask == ColorMask.ALL

    def test_the_viewport_set_is_the_viewport_read(self, conformance: ConformanceTarget) -> None:
        cache, _api = self._cache(conformance)
        cache.set_viewport(1, 2, 3, 4)
        assert cache.viewport() == (1, 2, 3, 4)

    def test_a_scissor_block_puts_the_test_and_box_back(self, conformance: ConformanceTarget) -> None:
        cache, _api = self._cache(conformance)
        cache.set_scissor(None)
        assert not cache.scissor_test()
        with cache.scissor(0, 0, 2, 2):
            assert cache.scissor_test()
        assert not cache.scissor_test()


# -- errors -------------------------------------------------------------------------------------------


class ErrorConformance:
    """Which class each kind of failure raises."""

    def test_the_api_error_is_an_exception_class_the_api_raises_for_a_refused_call(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        assert isinstance(family.api_error, type) and issubclass(family.api_error, Exception)
        try:
            family.select_texture_unit(10 ** 6)
        except family.api_error:
            return
        pytest.skip('the binding does not check for errors in this process')

    def test_the_failures_are_the_documented_classes(self, conformance: ConformanceTarget) -> None:
        assert issubclass(DeviceUnavailable, RuntimeError)
        assert issubclass(ProgramError, RuntimeError)
        assert issubclass(TargetIncomplete, RuntimeError)

    def test_a_feature_the_context_lacks_raises_device_unavailable_and_not_the_api_error(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        if not conformance.capabilities().limit('max_viewports'):
            with pytest.raises(DeviceUnavailable):
                family.set_viewport_array(np.array([[0, 0, 4, 4]]))
        if not family.timer_queries_available():
            with pytest.raises(DeviceUnavailable):
                family.create_timer_queries(1)
        if not family.occlusion_queries_available():
            with pytest.raises(DeviceUnavailable):
                family.create_occlusion_queries(1)

    def test_a_caller_mistake_the_backend_checks_is_a_value_error(self, conformance: ConformanceTarget) -> None:
        family = conformance.family()
        with pytest.raises(ValueError):
            family.draw_to_attachments()
        buffer = family.create_buffer(BufferUsage.VERTEX, size=8)
        with pytest.raises(ValueError):
            buffer.read(4, 16)


# -- the device interface -----------------------------------------------------------------------------

#: Draws a triangle that covers the target in red, in each device's shading language: a text holding the
#: entry points ``vs`` and ``fs``, or a program of separate stages.
DEVICE_SHADERS: dict[str, Any] = {
    'webgpu': """
@vertex fn vs(@location(0) pos: vec2<f32>) -> @builtin(position) vec4<f32> { return vec4<f32>(pos, 0.0, 1.0); }
@fragment fn fs() -> @location(0) vec4<f32> { return vec4<f32>(1.0, 0.0, 0.0, 1.0); }
""",
    'vulkan': SourceProgram(ProgramDescription((
        ShaderStageSource(ShaderStage.VERTEX, """#version 450
layout(location = 0) in vec2 pos;
void main() { gl_Position = vec4(pos, 0.0, 1.0); }
"""),
        ShaderStageSource(ShaderStage.FRAGMENT, """#version 450
layout(location = 0) out vec4 colour;
void main() { colour = vec4(1.0, 0.0, 0.0, 1.0); }
""")))),
}


class DeviceConformance:
    """The device interface of :mod:`OpenGLContext.render.device`, for the APIs that make a device."""

    #: The shader text of the API under test, by API name; an API adds its own.
    shaders = DEVICE_SHADERS

    def test_a_device_names_its_api_and_its_limits(self, conformance: ConformanceTarget) -> None:
        device = conformance.the_device()
        assert device.api == conformance.api
        assert device.description
        assert device.uniform_alignment > 0 and device.storage_limit > 0
        assert device.storage_stage_limit > 0 and device.texture_stage_limit > 0
        assert device.lost is None

    def test_a_texture_written_reads_back_as_written(self, conformance: ConformanceTarget) -> None:
        device = conformance.the_device()
        texels = rgba(4, 4)
        texture = device.create_texture(4, 4, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST | TextureUsage.COPY_SRC)
        assert (texture.width, texture.height, texture.format) == (4, 4, TextureFormat.RGBA8_UNORM)
        texture.write(texels)
        assert np.array_equal(device.read_texture(texture), texels)

    def test_a_write_that_does_not_fit_raises_value_error(self, conformance: ConformanceTarget) -> None:
        device = conformance.the_device()
        texture = device.create_texture(2, 2, TextureFormat.RGBA8_UNORM, TextureUsage.SAMPLED | TextureUsage.COPY_DST)
        with pytest.raises(ValueError):
            texture.write(np.zeros((3, 3, 4), np.uint8))

    def test_a_buffer_has_the_size_it_was_made_with(self, conformance: ConformanceTarget) -> None:
        device = conformance.the_device()
        buffer = device.create_buffer(BufferUsage.VERTEX, data=np.zeros(8, np.float32))
        assert buffer.size == 32
        buffer.write(np.ones(2, np.float32), offset=8)

    def test_a_triangle_drawn_into_a_texture_reads_back_red(self, conformance: ConformanceTarget) -> None:
        device = conformance.the_device()
        shader = self.shaders.get(conformance.api)
        if shader is None:
            pytest.skip('no shader of the %s device is given to the conformance suite' % (conformance.api,))
        if conformance.api == 'vulkan':
            reason = glsl_compiler_unavailable()
            if reason:
                pytest.skip(reason)
        color = device.create_texture(SIZE, SIZE, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER | TextureUsage.COPY_SRC)
        pipeline = device.create_pipeline(PipelineDescription(
            program=SourceProgram.of(shader, 'vs', 'fs') if isinstance(shader, str) else shader,
            vertex_layouts=(VertexLayout(8, (VertexAttribute(VertexFormat.FLOAT32X2, 0, 0),)),),
            color_formats=(TextureFormat.RGBA8_UNORM,)))
        frame = device.begin_frame()
        with frame.render_pass(color, None, clear=(0.0, 0.0, 0.0, 1.0)) as encoder:
            encoder.set_pipeline(pipeline)
            encoder.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=COVERING))
            encoder.draw(3)
        device.submit(frame)
        assert np.all(device.read_texture(color) == [255, 0, 0, 255])

    def test_a_closed_device_raises_device_closed(self, conformance: ConformanceTarget) -> None:
        conformance.the_device()
        assert conformance.new_device is not None
        with conformance.new_device() as other:
            other.close()
            with pytest.raises(DeviceClosed):
                other.create_buffer(BufferUsage.VERTEX, size=16)


#: Every conformance class, for a test that runs them all against a target it built.
CONFORMANCE: tuple[type, ...] = (
    BackendConformance, ResourceConformance, ProgramConformance, TargetConformance, DrawConformance,
    StateConformance, ErrorConformance, DeviceConformance,
)
