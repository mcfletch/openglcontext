"""``draw_pixels`` takes its pixels as ``bytes`` or as an array."""
import numpy as np
import pytest

from OpenGLContext.backends.gl.compat import lists


@pytest.mark.parametrize('pixels', [
    bytes(range(12)), bytearray(range(12)), np.arange(12, dtype=np.uint8),
], ids=['bytes', 'bytearray', 'array'])
def test_the_driver_is_handed_one_value_for_each_byte(monkeypatch, pixels):
    drawn = []
    monkeypatch.setattr(lists.GL, 'glDrawPixels', lambda *args: drawn.append(args))
    lists.draw_pixels(3, 2, 2, pixels)
    data = drawn[0][-1]
    assert data.dtype == np.uint8 and data.ravel().tolist() == list(range(12))
