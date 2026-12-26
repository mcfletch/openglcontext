"""The rows an instanced layer is drawn from, and columns that are already the columns of such rows."""
import numpy as np
import pytest

from OpenGLContext.scenegraph.instancedgl import INSTANCE_FLOATS, instance_columns, instance_rows


def _arrays(count=20):
    rng = np.random.default_rng(3)
    return rng.uniform(-9, 9, (count, 3)), rng.uniform(0, 6, count), rng.uniform(1, 2, count), rng.uniform(0, 1, count)


def test_columns_hold_what_they_were_made_from():
    given = _arrays()
    for column, array in zip(instance_columns(*given), given, strict=True):
        np.testing.assert_array_equal(column, array.astype(np.float32))


def test_the_columns_of_rows_are_put_together_without_a_copy():
    columns = instance_columns(*_arrays())
    rows = instance_rows(*columns)
    assert rows.shape == (20, INSTANCE_FLOATS)
    assert all(np.shares_memory(rows, column) for column in columns)
    np.testing.assert_array_equal(rows, instance_rows(*_arrays()))


@pytest.mark.parametrize('change', [
    lambda p, y, s, l: (p[:10], y[:10], s[:10], l[:10]),
    lambda p, y, s, l: (p[10:], y[10:], s[10:], l[10:]),
    lambda p, y, s, l: (p[::-1], y[::-1], s[::-1], l[::-1]),
    lambda p, y, s, l: (p[::2], y[::2], s[::2], l[::2]),
    lambda p, y, s, l: (p, s, y, l),
    lambda p, y, s, l: (p, y, s, None),
    lambda p, y, s, l: (p, y * 2, s, l),
    lambda p, y, s, l: (p.astype('d'), y, s, l),
    lambda p, y, s, l: (p, y, s, instance_columns(*_arrays())[3] * 0.5),
])
def test_other_arrangements_of_them_are_read_as_given(change):
    given = change(*instance_columns(*_arrays()))
    apart = [None if one is None else np.array(one) for one in given]
    np.testing.assert_array_equal(instance_rows(*given), instance_rows(*apart))


def test_no_instances():
    assert instance_rows(*instance_columns(np.zeros((0, 3)), (), (), ())).shape == (0, INSTANCE_FLOATS)
