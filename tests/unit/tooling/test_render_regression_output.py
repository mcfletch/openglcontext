"""What a drawing process writes is read as UTF-8, whatever the console's encoding."""
import subprocess
import sys

import pytest

from OpenGLContext.testing import renderregression

#: A child that writes a name outside cp1252 through its own stream, and a byte that is no text at all.
CHILD = r'''
import sys
print('Unicode\u2764\u267bTest')
sys.stderr.flush()
sys.stderr.buffer.write(b'driver says \x9d\n')
'''


def test_the_output_is_read_whatever_bytes_it_holds(monkeypatch):
    monkeypatch.delenv('PYTHONIOENCODING', raising=False)
    proc = renderregression.run_drawing([sys.executable, '-c', CHILD], timeout=60, env={'PYTHONIOENCODING': 'cp1252:replace'})
    assert proc.returncode == 0
    assert proc.stdout.strip() == 'Unicode❤♻Test'
    assert proc.stderr.startswith('driver says ')


@pytest.mark.parametrize('asked', [renderregression.gl_renderer, renderregression.vulkan_device])
def test_the_device_named_is_the_one_the_views_are_drawn_on(monkeypatch, asked):
    """A view's process is given none of the caller's rendering settings, so the process asked is given none either."""
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_ADAPTER', 'software')
    monkeypatch.setenv('OPENGLCONTEXT_EGL_DEVICE', '1')
    given = {}

    def run(command, env, **_named):
        given.update(env)
        return subprocess.CompletedProcess(command, 0, 'a device\n', '')

    monkeypatch.setattr(renderregression.subprocess, 'run', run)
    asked()
    drawn = renderregression.capture_environment()
    names = ('OPENGLCONTEXT_VULKAN_ADAPTER', 'OPENGLCONTEXT_EGL_DEVICE')
    assert [given.get(name) for name in names] == [drawn.get(name) for name in names] == [None, None]
