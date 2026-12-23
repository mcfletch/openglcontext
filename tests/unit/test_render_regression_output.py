"""What a drawing process writes is read as UTF-8, whatever the console's encoding."""
import sys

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
