"""The backend object of a GL-family API, built from the modules that name its binding.

Desktop OpenGL and OpenGL ES answer the same protocol (:class:`~OpenGLContext.render.backend.GLFamilyBackend`)
through the same kits, each over its own binding module.  :class:`FamilyBackend` holds that answer once:
a backend passes the modules that import its binding and the base makes the delegations, so a
backend for a third GL-family API is a subclass that names its modules and the few calls that differ.
This module imports no graphics API.
"""
from __future__ import annotations

from types import ModuleType
from typing import Any

from OpenGLContext.backends.common.driver import read_report
from OpenGLContext.backends.common.state import GLStateCache
from OpenGLContext.render.capabilities import DriverReport

__all__ = ['FamilyBackend']

#: The calls of ``immediate`` modules, each a module-level function.
_IMMEDIATE = (
    'compatibility_context', 'depth_range', 'select_no_colour', 'draw_to_attachments', 'read_buffer',
    'read_pixels_rgb', 'read_depth_pixel', 'read_texture_rgba', 'polygon_mode', 'disable_attachment_blend',
    'set_viewport_array', 'set_clip_distances', 'set_depth_clamp', 'set_patch_vertices',
    'set_program_point_size', 'set_seamless_cube_maps', 'set_srgb_framebuffer',
)

#: The calls of a ``resources`` module's ``KIT`` (:class:`~OpenGLContext.backends.common.resources.ResourceKit`).
_RESOURCE_KIT = (
    'create_buffer', 'array_buffer', 'array_buffers_available', 'new_texture', 'adopt_texture', 'create_texture',
    'create_sampler', 'create_vertex_array', 'delete_buffers', 'delete_textures', 'delete_vertex_arrays',
    'texture_deleter', 'unbind_vertex_array', 'finish', 'flush', 'point_attribute', 'disable_attribute',
    'unbind_buffer', 'supports_image_copy', 'bind_texture', 'select_texture_unit', 'texture_level_size',
    'active_texture_unit', 'bound_texture', 'bind_buffer_base', 'set_bound_attribute_divisor',
    'set_constant_attribute', 'set_fixed_function_texturing',
)

#: The context calls a ``resources`` module has as functions, because the API's binding names them differently.
_RESOURCE_CONTEXT = (
    'share_context', 'context_identity', 'forget_context', 'bind_context', 'release_current_context',
)

_DRAW_KIT = (
    'draw_arrays', 'draw_elements', 'draw_elements_from', 'multi_draw_arrays', 'multi_draw_elements',
    'draw_indirect', 'multi_draw_indirect', 'create_mesh',
)

_PROGRAM_KIT = (
    'create_program', 'use_program', 'current_program', 'delete_program', 'uniform_location',
    'attribute_location', 'dispatch_compute', 'info_log', 'attribute_names', 'uniform_offsets', 'memory_barrier',
)

_TARGET_KIT = (
    'create_target', 'create_renderbuffer', 'window_target', 'adopt_target', 'current_target', 'clear',
    'create_fence', 'timer_queries_available', 'create_timer_queries', 'delete_timer_queries',
    'occlusion_queries_available', 'create_occlusion_queries', 'delete_occlusion_queries',
)


#: The targets one query of which can be running in a context.
_QUERY_TARGETS = ('GL_TIME_ELAPSED', 'GL_SAMPLES_PASSED', 'GL_ANY_SAMPLES_PASSED',
                  'GL_ANY_SAMPLES_PASSED_CONSERVATIVE', 'GL_PRIMITIVES_GENERATED',
                  'GL_TRANSFORM_FEEDBACK_PRIMITIVES_WRITTEN')


class FamilyBackend:
    """The shared half of a GL-family backend: its verbs are those of its API's kits, and it names its context.

    A subclass sets ``api`` and passes, to ``__init__``, ``binding`` (the module its API's calls are made through),
    ``platform`` (PyOpenGL's platform module, which names the context current on a thread),
    ``report_kind`` (the prefix of the version string its API reports: ``'GL'`` or ``'ES'``),
    ``api_error`` and the API's modules, each of which has the names the base reads:

    - ``immediate``: the module-level functions of :mod:`OpenGLContext.render.immediate`.
    - ``extensions``: ``list_extensions`` and ``list_glu_extensions``.
    - ``shaders``: ``compile_shader`` and ``compile_program``.
    - ``resources``, ``draws``, ``programs``, ``targets``: a ``KIT`` of the matching ``common`` kit, and for
      ``resources`` the five context functions.
    - ``uniforms``: ``UniformBuffer``, ``bind_blocks``, ``set_sampler_units``, ``set_foreign`` and ``foreign_setter``.
    - ``depthprobe``: ``DepthProbe``.

    What differs between APIs stays in the subclass: ``translate_shader``, ``read_state`` and ``compat``.
    """

    api: str

    #: Drawn through calls on the context current on the thread; see :class:`~OpenGLContext.render.backend.Backend`.
    drives_current_context = True

    def __init__(
        self, *, binding: Any, platform: Any, report_kind: str, api_error: type[Exception],
        immediate: ModuleType, extensions: ModuleType, shaders: ModuleType, resources: ModuleType,
        draws: ModuleType, programs: ModuleType, targets: ModuleType, uniforms: ModuleType,
        depthprobe: ModuleType,
    ) -> None:
        self._binding = binding
        self._platform = platform
        self._report_kind = report_kind
        #: The exception PyOpenGL raises for an error in a call.
        self.api_error = api_error
        self.compile_shader = shaders.compile_shader
        self.compile_program = shaders.compile_program
        self.list_extensions = extensions.list_extensions
        self.list_glu_extensions = extensions.list_glu_extensions
        self.depth_probe = depthprobe.DepthProbe
        #: The kits, which name the binding module as ``kit.api``.
        self.resource_kit = resources.KIT
        self.draw_kit = draws.KIT
        self.program_kit = programs.KIT
        self.target_kit = targets.KIT
        self.make_uniform_buffer = uniforms.UniformBuffer
        self.bind_uniform_blocks = uniforms.bind_blocks
        self.set_sampler_units = uniforms.set_sampler_units
        self.set_foreign = uniforms.set_foreign
        self.foreign_setter = uniforms.foreign_setter
        for names, source in ((_IMMEDIATE, immediate), (_RESOURCE_CONTEXT, resources), (_RESOURCE_KIT, resources.KIT),
                              (_DRAW_KIT, draws.KIT), (_PROGRAM_KIT, programs.KIT), (_TARGET_KIT, targets.KIT)):
            for name in names:
                setattr(self, name, getattr(source, name))

    def make_state_cache(self) -> GLStateCache:
        """A pipeline state cache for one context of this API."""
        return GLStateCache(self._binding)

    def drawing_pass(self, context: Any, create: bool = True) -> None:
        """None: the render passes of a call-driven API are the engine's, cached under the current GL context."""
        return None

    def context_key(self) -> Any:
        """The handle of the context of this API that is current on the calling thread, or None."""
        try:
            return self._platform.GetCurrentContext() or None
        except Exception:  # noqa: BLE001 asked before PyOpenGL has a platform; there is no context to name
            return None

    def end_queries(self) -> None:
        """End the queries running in the current context, which is about to be destroyed.

        A window closed from within a frame can be destroyed between a query's
        begin and end, and Mesa's radeonsi driver faults on destroying a
        context in that state.
        """
        binding = self._binding
        current = binding.GLint()
        for name in _QUERY_TARGETS:
            target = getattr(binding, name, None)
            if target is None:
                continue
            try:
                binding.glGetQueryiv(target, binding.GL_CURRENT_QUERY, current)
                if current.value:
                    binding.glEndQuery(target)
            except self.api_error:          # a target this context has no queries of
                continue

    def read_driver(self) -> DriverReport:
        """The current context's version, shading-language version, extensions and limits."""
        return read_report(self._binding, self._report_kind, self.api_error)
