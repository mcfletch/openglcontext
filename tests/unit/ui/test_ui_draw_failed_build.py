"""An overlay renderer that fails part way through building its GL objects deletes the ones it made."""
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import programs, resources
from OpenGLContext.ui import draw


def test_the_program_and_vertex_array_made_before_the_failure_are_deleted(gl_context, monkeypatch):
    api = render_backend.current_gl().resource_kit.api
    made = {}
    real_program = programs.build_program
    real_array = resources.create_vertex_array

    def program(*arguments, **named):
        made['program'] = real_program(*arguments, **named)
        return made['program']

    def array():
        made['array'] = real_array()
        return made['array']

    def no_buffer(*arguments, **named):
        raise RuntimeError('the driver refused the buffer')

    monkeypatch.setattr(programs, 'build_program', program)
    monkeypatch.setattr(resources, 'create_vertex_array', array)
    monkeypatch.setattr(resources, 'create_buffer', no_buffer)
    renderer = draw.OverlayRenderer(16)
    assert renderer._buildProgram() is False
    assert api.glIsProgram(made['program'].id) == 0
    assert api.glIsVertexArray(made['array'].id) == 0
    assert renderer._program is None
    assert renderer._vao is None
