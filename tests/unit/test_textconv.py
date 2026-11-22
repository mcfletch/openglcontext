"""Text and bytes conversion for callers that accept either."""
import pytest

from OpenGLContext.textconv import as_bytes, as_str


@pytest.mark.parametrize('value, expected', [
    ('text', 'text'), (b'bytes', 'bytes'), (b'\xc3\xa9', 'é'), (12, '12'), (None, 'None'),
])
def test_as_str(value, expected):
    assert as_str(value) == expected


def test_as_str_decodes_with_the_encoding_asked_for():
    assert as_str(b'\xe9', 'latin-1') == 'é'


@pytest.mark.parametrize('value, expected', [
    (b'raw\xff', b'raw\xff'), ('é', b'\xc3\xa9'), (12, b'12'),
])
def test_as_bytes(value, expected):
    assert as_bytes(value) == expected


def test_as_bytes_keeps_bytes_that_are_not_in_the_encoding():
    data = b'\xff\xfe'
    assert as_bytes(data) is data
