"""Draw buffers are named without handing PyOpenGL a list.

``OpenGL.ERROR_ON_COPY`` makes a list argument an error, since turning it into
an array copies it.  A framebuffer of several colour attachments names them to
``glDrawBuffers`` as a ``GLenum`` array, so a program that sets the switch gets
its selection buffer and every other multi-target framebuffer.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import OpenGLContext

LIST_DRAW_BUFFERS = re.compile(r"glDrawBuffers\([^,]+,\s*\[")


def test_no_draw_buffers_call_passes_a_list():
    root = Path(OpenGLContext.__file__).parent
    found = [
        f'{path.relative_to(root)}:{number}'
        for path in root.rglob('*.py')
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1)
        if LIST_DRAW_BUFFERS.search(line)
    ]
    assert not found


CHILD = """
from OpenGLContext.testing.glcontext import hidden_window
from OpenGLContext.passes import selectionbuffers

with hidden_window('draw-buffers', size=(32, 32)):
    buffers = selectionbuffers.SelectionBufferFBO()
    print('selection buffer', buffers.ensure_size(32, 32))
"""


def test_the_selection_buffer_is_made_where_copies_are_errors(gl_context):
    """Run in a process that sets the switch before PyOpenGL reads its configuration"""
    environment = dict(os.environ, PYOPENGL_ERROR_ON_COPY='1', OPENGLCONTEXT_HIDDEN='1')
    done = subprocess.run([sys.executable, '-c', CHILD], env=environment,
                          capture_output=True, text=True, timeout=120, check=False)
    assert done.returncode == 0, done.stderr
    assert 'selection buffer True' in done.stdout, done.stdout + done.stderr
