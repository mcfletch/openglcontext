"""The regression commands print view names on a console whose encoding lacks some of their characters."""
import io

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
