"""A helper shader that does not compile costs its own feature and leaves the lit program drawing."""
import pytest

from OpenGLContext.passes import pbrpass


@pytest.mark.parametrize('broken, lost', [
    ('unlit.vert', ('unlit_program',)),
    ('point.vert', ('point_program',)),
    ('line.vert', ('line_program', 'wide_line_program')),
    ('vertex_color.vert', ('vertex_color_program',)),
])
def test_a_broken_helper_shader_leaves_the_other_programs(gl_context, monkeypatch, broken, lost):
    for name in ('_compile_file', '_compile_shadow_frag'):
        real = getattr(pbrpass, name)

        def compile_or_refuse(vert_name, *args, _real=real, **named):
            if vert_name == broken:
                raise RuntimeError('refused by the test')
            return _real(vert_name, *args, **named)
        monkeypatch.setattr(pbrpass, name, compile_or_refuse)
    program = pbrpass.PBRShaderProgram()
    try:
        assert program.compile()
        for attribute in ('program', 'unlit_program', 'vertex_color_program', 'point_program', 'line_program',
                          'wide_line_program', 'depth_program'):
            assert bool(getattr(program, attribute)) is (attribute not in lost), attribute
    finally:
        program.release()
