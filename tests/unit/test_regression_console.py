"""The regression commands print view names on a console whose encoding lacks some of their characters."""
import io

import pytest

from OpenGLContext.bin import gltf_regression
from OpenGLContext.testing import glcontext
from OpenGLContext.testing.renderregression import print_any_name


def test_a_name_outside_the_consoles_encoding_is_printed_escaped():
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding='cp1252')
    print_any_name(console)
    print('Unicode\u2764', file=console)
    console.flush()
    assert raw.getvalue().rstrip() == b'Unicode\\u2764'


def test_a_stream_that_cannot_be_reconfigured_is_left_alone():
    stream = io.StringIO()
    print_any_name(stream)
    assert stream.errors is None


def test_a_ray_traced_run_on_a_device_without_ray_tracing_stops_with_the_reason(monkeypatch, capsys):
    monkeypatch.setattr(glcontext, 'vulkan_unavailable', lambda ray_tracing=False: 'no ray queries here')
    monkeypatch.setattr(gltf_regression, 'run', lambda args: pytest.fail('views were drawn'))
    with pytest.raises(SystemExit) as stopped:
        gltf_regression.main(['--rays'])
    assert stopped.value.code == 2
    assert 'no ray queries here' in capsys.readouterr().err
