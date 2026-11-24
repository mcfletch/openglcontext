"""The OpenGL ES backend object."""
from __future__ import annotations

from typing import Any, Optional

from OpenGL import GLES3, platform
from OpenGL.error import GLError

from OpenGLContext.backends.common.driver import read_report
from OpenGLContext.backends.common.state import GLStateCache
from OpenGLContext.backends.gles import (
    depthprobe, draws, extensions, immediate, programs, resources, shaders, targets, uniforms,
)
from OpenGLContext.backends.gles.dialect import ShaderDialect
from OpenGLContext.render.capabilities import DriverReport, RenderCapabilities
from OpenGLContext.render.device import DeviceUnavailable

__all__ = ['GLESBackend']


class GLESBackend:
    """OpenGL ES 3, reached through ``OpenGL.GLES3``."""

    api = 'gles'

    #: Drawn through calls on the context current on the thread; see :class:`~OpenGLContext.render.backend.Backend`.
    drives_current_context = True

    #: The exception PyOpenGL raises for an error in a call.
    api_error = GLError

    @property
    def compat(self) -> Any:
        """Raises :class:`~OpenGLContext.render.device.DeviceUnavailable`: OpenGL ES has no fixed-function pipeline."""
        raise DeviceUnavailable(
            'OpenGL ES has no fixed-function pipeline; the compatibility profile is the gl backend only')

    compile_shader = staticmethod(shaders.compile_shader)
    compile_program = staticmethod(shaders.compile_program)

    compatibility_context = staticmethod(immediate.compatibility_context)
    depth_range = staticmethod(immediate.depth_range)
    select_no_colour = staticmethod(immediate.select_no_colour)
    draw_to_attachments = staticmethod(immediate.draw_to_attachments)
    read_buffer = staticmethod(immediate.read_buffer)
    read_pixels_rgb = staticmethod(immediate.read_pixels_rgb)
    read_depth_pixel = staticmethod(immediate.read_depth_pixel)
    read_texture_rgba = staticmethod(immediate.read_texture_rgba)
    polygon_mode = staticmethod(immediate.polygon_mode)
    disable_attachment_blend = staticmethod(immediate.disable_attachment_blend)
    set_viewport_array = staticmethod(immediate.set_viewport_array)
    set_clip_distances = staticmethod(immediate.set_clip_distances)
    set_depth_clamp = staticmethod(immediate.set_depth_clamp)
    set_patch_vertices = staticmethod(immediate.set_patch_vertices)
    set_program_point_size = staticmethod(immediate.set_program_point_size)
    set_seamless_cube_maps = staticmethod(immediate.set_seamless_cube_maps)
    set_srgb_framebuffer = staticmethod(immediate.set_srgb_framebuffer)

    list_extensions = staticmethod(extensions.list_extensions)
    read_state = staticmethod(extensions.read_state)
    list_glu_extensions = staticmethod(extensions.list_glu_extensions)

    depth_probe = staticmethod(depthprobe.DepthProbe)

    #: The resource objects' kit, over this API's binding.
    resource_kit = resources.KIT
    create_buffer = staticmethod(resources.KIT.create_buffer)
    array_buffer = staticmethod(resources.KIT.array_buffer)
    array_buffers_available = staticmethod(resources.KIT.array_buffers_available)
    new_texture = staticmethod(resources.KIT.new_texture)
    adopt_texture = staticmethod(resources.KIT.adopt_texture)
    create_texture = staticmethod(resources.KIT.create_texture)
    create_sampler = staticmethod(resources.KIT.create_sampler)
    create_vertex_array = staticmethod(resources.KIT.create_vertex_array)
    delete_buffers = staticmethod(resources.KIT.delete_buffers)
    delete_textures = staticmethod(resources.KIT.delete_textures)
    delete_vertex_arrays = staticmethod(resources.KIT.delete_vertex_arrays)
    texture_deleter = staticmethod(resources.KIT.texture_deleter)
    unbind_vertex_array = staticmethod(resources.KIT.unbind_vertex_array)
    finish = staticmethod(resources.KIT.finish)
    flush = staticmethod(resources.KIT.flush)
    point_attribute = staticmethod(resources.KIT.point_attribute)
    disable_attribute = staticmethod(resources.KIT.disable_attribute)
    unbind_buffer = staticmethod(resources.KIT.unbind_buffer)
    supports_image_copy = staticmethod(resources.KIT.supports_image_copy)
    bind_texture = staticmethod(resources.KIT.bind_texture)
    select_texture_unit = staticmethod(resources.KIT.select_texture_unit)
    texture_level_size = staticmethod(resources.KIT.texture_level_size)
    active_texture_unit = staticmethod(resources.KIT.active_texture_unit)
    bound_texture = staticmethod(resources.KIT.bound_texture)
    bind_buffer_base = staticmethod(resources.KIT.bind_buffer_base)
    set_bound_attribute_divisor = staticmethod(resources.KIT.set_bound_attribute_divisor)
    set_constant_attribute = staticmethod(resources.KIT.set_constant_attribute)
    set_fixed_function_texturing = staticmethod(resources.KIT.set_fixed_function_texturing)
    share_context = staticmethod(resources.share_context)
    context_identity = staticmethod(resources.context_identity)
    forget_context = staticmethod(resources.forget_context)
    bind_context = staticmethod(resources.bind_context)
    release_current_context = staticmethod(resources.release_current_context)

    #: The draw verbs and meshes, over this API's binding.
    draw_kit = draws.KIT
    draw_arrays = staticmethod(draws.KIT.draw_arrays)
    draw_elements = staticmethod(draws.KIT.draw_elements)
    draw_elements_from = staticmethod(draws.KIT.draw_elements_from)
    multi_draw_arrays = staticmethod(draws.KIT.multi_draw_arrays)
    multi_draw_elements = staticmethod(draws.KIT.multi_draw_elements)
    draw_indirect = staticmethod(draws.KIT.draw_indirect)
    create_mesh = staticmethod(draws.KIT.create_mesh)

    #: The program calls, over this API's binding.
    program_kit = programs.KIT
    create_program = staticmethod(programs.KIT.create_program)
    use_program = staticmethod(programs.KIT.use_program)
    current_program = staticmethod(programs.KIT.current_program)
    delete_program = staticmethod(programs.KIT.delete_program)
    uniform_location = staticmethod(programs.KIT.uniform_location)
    attribute_location = staticmethod(programs.KIT.attribute_location)
    dispatch_compute = staticmethod(programs.KIT.dispatch_compute)
    info_log = staticmethod(programs.KIT.info_log)
    attribute_names = staticmethod(programs.KIT.attribute_names)
    uniform_offsets = staticmethod(programs.KIT.uniform_offsets)
    memory_barrier = staticmethod(programs.KIT.memory_barrier)

    #: The target calls, over this API's binding.
    target_kit = targets.KIT
    create_target = staticmethod(targets.KIT.create_target)
    create_renderbuffer = staticmethod(targets.KIT.create_renderbuffer)
    window_target = staticmethod(targets.KIT.window_target)
    adopt_target = staticmethod(targets.KIT.adopt_target)
    current_target = staticmethod(targets.KIT.current_target)
    clear = staticmethod(targets.KIT.clear)
    create_fence = staticmethod(targets.KIT.create_fence)
    timer_queries_available = staticmethod(targets.KIT.timer_queries_available)
    create_timer_queries = staticmethod(targets.KIT.create_timer_queries)
    delete_timer_queries = staticmethod(targets.KIT.delete_timer_queries)

    make_uniform_buffer = staticmethod(uniforms.UniformBuffer)
    bind_uniform_blocks = staticmethod(uniforms.bind_blocks)
    set_sampler_units = staticmethod(uniforms.set_sampler_units)
    set_foreign = staticmethod(uniforms.set_foreign)
    foreign_setter = staticmethod(uniforms.foreign_setter)

    def translate_shader(self, source: str, stage: Optional[str] = None) -> str:
        """``source`` as an ES compiler takes it, for the current context's version and extensions."""
        return ShaderDialect.for_device(RenderCapabilities.detect()).translate(source, stage)

    def make_state_cache(self) -> GLStateCache:
        """A pipeline state cache for one ES context."""
        return GLStateCache(GLES3)

    def drawing_pass(self, context: Any, create: bool = True) -> None:
        """None: the render passes of a call-driven API are the engine's, cached under the current GL context."""
        return None

    def context_key(self) -> Any:
        """The handle of the ES context current on this thread, or None."""
        try:
            return platform.GetCurrentContext() or None
        except Exception:  # noqa: BLE001 asked before PyOpenGL has a platform; there is no context to name
            return None

    def read_driver(self) -> DriverReport:
        """The current context's version, shading-language version, extensions and limits."""
        return read_report(GLES3, 'ES')
