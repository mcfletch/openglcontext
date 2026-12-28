"""The baked probe-grid file: irradiance and visibility records as half floats, read back checked."""
import struct

import numpy as np
import pytest

from OpenGLContext.loaders import probegridfile


def coefficients(count=6, seed=1):
    return np.random.default_rng(seed).uniform(-1.0, 2.0, (count, 9, 3)).astype('f4')


def tiles(count=6, seed=2):
    return np.random.default_rng(seed).uniform(0.0, 9.0, (count, 8, 8, 2)).astype('f4')


def test_irradiance_round_trips_to_half_precision():
    data = probegridfile.encode_irradiance((3, 2, 1), coefficients())
    found = probegridfile.decode(data)
    assert found.kind == probegridfile.IRRADIANCE
    assert found.counts == (3, 2, 1)
    assert found.values.shape == (6, 9, 3)
    assert found.values == pytest.approx(coefficients(), abs=2e-3)


def test_visibility_round_trips_to_half_precision():
    data = probegridfile.encode_visibility((3, 2, 1), tiles())
    found = probegridfile.decode(data)
    assert found.kind == probegridfile.VISIBILITY
    assert found.values.shape == (6, 8, 8, 2)
    assert found.values == pytest.approx(tiles(), abs=5e-3)


def test_the_file_is_a_header_and_half_floats():
    data = probegridfile.encode_irradiance((2, 1, 1), coefficients(2))
    assert data[:4] == b'OGPG'
    assert len(data) == 20 + 2 * 27 * 2


def test_encoding_refuses_data_that_does_not_fit_the_counts():
    with pytest.raises(ValueError):
        probegridfile.encode_irradiance((3, 2, 2), coefficients(6))
    with pytest.raises(ValueError):
        probegridfile.encode_visibility((3, 2, 1), np.zeros((6, 8, 7, 2)))


@pytest.mark.parametrize('damage', ['magic', 'version', 'kind', 'short', 'long', 'zero', 'huge'])
def test_decoding_refuses_a_damaged_file(damage):
    data = bytearray(probegridfile.encode_irradiance((3, 2, 1), coefficients()))
    if damage == 'magic':
        data[0:4] = b'NOPE'
    elif damage == 'version':
        data[4] = 9
    elif damage == 'kind':
        data[5] = 7
    elif damage == 'short':
        data = data[:-2]
    elif damage == 'long':
        data += b'\0\0'
    elif damage == 'zero':
        data[8:12] = struct.pack('<I', 0)
    elif damage == 'huge':
        data[8:20] = struct.pack('<3I', 4000, 4000, 4000)
    with pytest.raises(ValueError):
        probegridfile.decode(bytes(data))


def test_decoding_refuses_text():
    with pytest.raises(ValueError):
        probegridfile.decode(b'<X3D></X3D>')


def test_a_data_uri_carries_a_file_and_reads_back():
    data = probegridfile.encode_irradiance((3, 2, 1), coefficients())
    uri = probegridfile.data_uri(data)
    assert uri.startswith('data:application/octet-stream;base64,')
    from OpenGLContext.loaders.resolver import decode_data_uri
    assert probegridfile.decode(decode_data_uri(uri)).counts == (3, 2, 1)
