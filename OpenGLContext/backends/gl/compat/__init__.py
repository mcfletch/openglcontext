"""The fixed-function pipeline on desktop OpenGL: the compatibility profile's verbs.

Imports ``OpenGL.GL``, and is the only place in the engine that calls the fixed-function entry points.
:data:`COMPAT` is what ``GLBackend.compat`` answers; the verbs are those of
:class:`OpenGLContext.render.compat.Compat`.  Nothing here is reachable from the ``gles`` or
``webgpu`` backends.
"""
from __future__ import annotations

from OpenGLContext.backends.gl.compat import immediate, lighting, lists, matrices, state, texturing

__all__ = ['COMPAT', 'GLCompat']


class GLCompat:
    """The fixed-function verbs over ``OpenGL.GL``, each a plain function of its module."""

    matrix_mode = staticmethod(matrices.matrix_mode)
    load_identity = staticmethod(matrices.load_identity)
    load_matrix = staticmethod(matrices.load_matrix)
    mult_matrix = staticmethod(matrices.mult_matrix)
    push_matrix = staticmethod(matrices.push_matrix)
    pop_matrix = staticmethod(matrices.pop_matrix)
    get_matrix = staticmethod(matrices.get_matrix)
    translate = staticmethod(matrices.translate)
    rotate = staticmethod(matrices.rotate)
    scale = staticmethod(matrices.scale)
    orthographic = staticmethod(matrices.orthographic)

    push_attributes = staticmethod(state.push_attributes)
    pop_attributes = staticmethod(state.pop_attributes)
    push_client_attributes = staticmethod(state.push_client_attributes)
    pop_client_attributes = staticmethod(state.pop_client_attributes)
    enable = staticmethod(state.enable)
    disable = staticmethod(state.disable)
    is_enabled = staticmethod(state.is_enabled)
    set_front_face = staticmethod(state.set_front_face)
    set_cull_face = staticmethod(state.set_cull_face)
    set_depth_function = staticmethod(state.set_depth_function)
    set_depth_mask = staticmethod(state.set_depth_mask)
    depth_mask = staticmethod(state.depth_mask)
    set_blend_function = staticmethod(state.set_blend_function)
    set_polygon_mode = staticmethod(state.set_polygon_mode)
    set_shade_model = staticmethod(state.set_shade_model)
    set_point_size = staticmethod(state.set_point_size)
    set_line_width = staticmethod(state.set_line_width)
    set_line_stipple = staticmethod(state.set_line_stipple)
    set_polygon_stipple = staticmethod(state.set_polygon_stipple)
    set_point_attenuation = staticmethod(state.set_point_attenuation)
    set_point_sprite = staticmethod(state.set_point_sprite)

    set_color = staticmethod(lighting.set_color)
    set_color_bytes = staticmethod(lighting.set_color_bytes)
    set_normal = staticmethod(lighting.set_normal)
    set_material = staticmethod(lighting.set_material)
    color_material = staticmethod(lighting.color_material)
    light_model = staticmethod(lighting.light_model)
    set_light_enabled = staticmethod(lighting.set_light_enabled)
    set_light_color = staticmethod(lighting.set_light_color)
    set_light_position = staticmethod(lighting.set_light_position)
    set_light_attenuation = staticmethod(lighting.set_light_attenuation)
    set_light_spot = staticmethod(lighting.set_light_spot)
    set_clip_plane = staticmethod(lighting.set_clip_plane)
    set_clip_plane_enabled = staticmethod(lighting.set_clip_plane_enabled)
    max_clip_planes = staticmethod(lighting.max_clip_planes)

    set_texture_function = staticmethod(texturing.set_texture_function)
    set_texture_combiners = staticmethod(texturing.set_texture_combiners)
    reset_texture_environment = staticmethod(texturing.reset_texture_environment)
    set_texture_generation = staticmethod(texturing.set_texture_generation)
    max_texture_units = staticmethod(texturing.max_texture_units)
    set_texture_clamp = staticmethod(texturing.set_texture_clamp)

    draw_immediate = staticmethod(immediate.draw_immediate)
    set_array = staticmethod(immediate.set_array)
    disable_arrays = staticmethod(immediate.disable_arrays)
    draw_arrays = staticmethod(immediate.draw_arrays)
    draw_elements = staticmethod(immediate.draw_elements)
    interleaved_arrays = staticmethod(immediate.interleaved_arrays)

    extrude_contour = staticmethod(lists.extrude_contour)
    create_list = staticmethod(lists.create_list)
    delete_list = staticmethod(lists.delete_list)
    begin_list = staticmethod(lists.begin_list)
    end_list = staticmethod(lists.end_list)
    call_list = staticmethod(lists.call_list)
    call_lists = staticmethod(lists.call_lists)
    set_raster_position = staticmethod(lists.set_raster_position)
    move_raster = staticmethod(lists.move_raster)
    draw_bitmap = staticmethod(lists.draw_bitmap)
    draw_pixels = staticmethod(lists.draw_pixels)
    set_pixel_alignment = staticmethod(lists.set_pixel_alignment)
    bitmap_font_width = staticmethod(lists.bitmap_font_width)
    draw_bitmap_font_character = staticmethod(lists.draw_bitmap_font_character)
    current_device_context = staticmethod(lists.current_device_context)
    make_outline_glyph = staticmethod(lists.make_outline_glyph)
    make_bitmap_glyph = staticmethod(lists.make_bitmap_glyph)
    glut_teapot_available = staticmethod(lists.glut_teapot_available)
    draw_solid_teapot = staticmethod(lists.draw_solid_teapot)
    draw_wire_teapot = staticmethod(lists.draw_wire_teapot)


#: The one set of verbs; the class holds no state.
COMPAT = GLCompat()
