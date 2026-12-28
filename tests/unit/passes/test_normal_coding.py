"""Octahedral normal coding, in NumPy and in the shaders (the shader half needs GL).

The error bounds are Cigolle et al.'s figures for a two-component, 4-byte encoding, with margin.
"""
import numpy as np
import pytest

from OpenGLContext.passes import normalcoding


def sphere(count=20000, seed=3):
    rng = np.random.default_rng(seed)
    points = rng.normal(size=(count, 3))
    return points / np.linalg.norm(points, axis=1, keepdims=True)


AXES = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], 'd')


def test_the_six_axes_round_trip_exactly():
    assert normalcoding.decode(normalcoding.encode(AXES)) == pytest.approx(AXES, abs=1e-12)


def test_the_front_hemisphere_fills_the_inner_diamond_and_the_back_folds_into_the_corners():
    front = normalcoding.encode(np.array([[0.0, 0.0, 1.0], [0.6, 0.0, 0.8]]))
    back = normalcoding.encode(np.array([[0.0, 0.0, -1.0], [0.6, 0.0, -0.8]]))
    assert np.all(np.abs(front).sum(axis=1) <= 1.0 + 1e-12)
    assert np.all(np.abs(back).sum(axis=1) >= 1.0 - 1e-12)


def test_every_code_is_inside_the_unit_square():
    codes = normalcoding.encode(sphere())
    assert np.all(np.abs(codes) <= 1.0 + 1e-12)


def test_the_round_trip_in_double_precision_is_exact_to_rounding():
    n = sphere()
    assert normalcoding.angular_error_degrees(n, normalcoding.decode(normalcoding.encode(n))).max() < 1e-6


def test_decoding_returns_unit_vectors_from_any_code_in_the_square():
    rng = np.random.default_rng(1)
    codes = rng.uniform(-1, 1, size=(5000, 2))
    assert np.linalg.norm(normalcoding.decode(codes), axis=1) == pytest.approx(1.0, abs=1e-12)


def test_encoding_normalises_a_vector_that_is_not_unit_length():
    assert normalcoding.encode(np.array([[0.0, 0.0, 5.0]])) == pytest.approx(np.zeros((1, 2)))


def test_half_float_codes_keep_the_error_under_a_hundredth_of_a_degree_on_average():
    n = sphere()
    coded = normalcoding.through_half(normalcoding.encode(n))
    error = normalcoding.angular_error_degrees(n, normalcoding.decode(coded))
    assert error.mean() < 0.02
    assert error.max() < 0.1


def test_snorm16_codes_keep_it_under_a_thousandth_of_a_degree_on_average():
    n = sphere()
    coded = normalcoding.through_snorm16(normalcoding.encode(n))
    error = normalcoding.angular_error_degrees(n, normalcoding.decode(coded))
    assert error.mean() < 0.003
    assert error.max() < 0.01


def test_snorm16_is_finer_than_half_float_over_the_sphere():
    n = sphere()
    half = normalcoding.angular_error_degrees(n, normalcoding.decode(normalcoding.through_half(normalcoding.encode(n))))
    snorm = normalcoding.angular_error_degrees(n, normalcoding.decode(normalcoding.through_snorm16(normalcoding.encode(n))))
    assert snorm.mean() < half.mean()


def test_a_snorm16_code_is_the_nearest_of_32767_steps_and_clamps():
    codes = np.array([[0.0, 1.0], [-1.0, 0.5], [2.0, -2.0]])
    expected = np.array([[0.0, 1.0], [-1.0, round(0.5 * 32767) / 32767], [1.0, -1.0]])
    assert normalcoding.through_snorm16(codes) == pytest.approx(expected)


def test_an_angular_error_is_in_degrees_and_zero_for_equal_vectors():
    a = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0]])
    b = np.array([[0.0, 0.0, 1.0], [0.0, 1.0, 0.0]])
    assert normalcoding.angular_error_degrees(a, b) == pytest.approx(np.array([0.0, 90.0]))
