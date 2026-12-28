"""The directional lightmap's texels: round trip error bounds and the packing (NumPy only)."""
import numpy as np
import pytest

from OpenGLContext.passes import lightmapcoding, normalcoding


def light(count=4000, seed=7):
    """Ambient and directional irradiance across the range, and directions over the sphere."""
    rng = np.random.default_rng(seed)
    ambient = rng.uniform(0.0, lightmapcoding.RANGE, (count, 3)) * rng.uniform(0, 1, (count, 1)) ** 2
    directional = rng.uniform(0.0, lightmapcoding.RANGE, (count, 3)) * rng.uniform(0, 1, (count, 1)) ** 2
    direction = rng.normal(size=(count, 3))
    direction /= np.linalg.norm(direction, axis=1, keepdims=True)
    return ambient, direction, directional


def round_trip(ambient, direction, directional):
    first, second = lightmapcoding.encode(ambient, direction, directional)
    return lightmapcoding.decode(first, second)


def test_the_images_are_rgba_bytes_of_the_light_arrays_shape():
    first, second = lightmapcoding.encode(np.zeros((5, 3)), np.tile([0.0, 1.0, 0.0], (5, 1)), np.zeros((5, 3)))
    assert first.shape == second.shape == (5, 4)
    assert first.dtype == second.dtype == np.uint8


def test_ambient_comes_back_within_the_step_of_its_square_root_code():
    ambient, direction, directional = light()
    found, _, _ = round_trip(ambient, direction, directional)
    s = np.sqrt(ambient / lightmapcoding.RANGE)
    bound = lightmapcoding.RANGE * (s / 255 + 1 / (4 * 255 ** 2))
    assert np.all(np.abs(found - ambient) <= bound + 1e-12)


@pytest.mark.parametrize('least, share', [(0.25, 0.03), (1.5, 0.01)])
def test_ambient_error_is_a_share_of_the_value_once_it_passes_a_floor(least, share):
    ambient = np.full((40, 3), 1.0) * np.linspace(least, lightmapcoding.RANGE, 40)[:, None]
    found, _, _ = round_trip(ambient, np.tile([0.0, 1.0, 0.0], (40, 1)), np.zeros((40, 3)))
    assert np.all(np.abs(found - ambient) / ambient < share)


def test_the_largest_ambient_is_held_at_the_range():
    found, _, _ = round_trip(np.full((1, 3), 50.0), [[0.0, 1.0, 0.0]], np.zeros((1, 3)))
    assert found == pytest.approx(np.full((1, 3), lightmapcoding.RANGE))


def test_direction_is_within_the_angle_its_vector_length_allows():
    ambient, direction, directional = light()
    _, found, _ = round_trip(ambient, direction, directional)
    length = np.sqrt(directional.mean(axis=1) / lightmapcoding.RANGE)
    keep = length > 0.2
    error = normalcoding.angular_error_degrees(direction[keep], found[keep])
    assert np.all(error <= np.degrees(0.0069 / length[keep]) + 1e-9)


def test_a_strong_directional_term_keeps_its_direction_within_half_a_degree():
    direction = np.random.default_rng(2).normal(size=(500, 3))
    directional = np.full((500, 3), lightmapcoding.RANGE)
    _, found, _ = round_trip(np.zeros((500, 3)), direction, directional)
    assert normalcoding.angular_error_degrees(direction, found).max() < 0.5


def test_directional_colour_keeps_its_hue_and_strength():
    ambient, direction, directional = light()
    _, _, found = round_trip(ambient, direction, directional)
    strength = directional.mean(axis=1, keepdims=True)
    length = np.sqrt(strength / lightmapcoding.RANGE)
    step = lightmapcoding.RANGE * (2 * length * 0.0069 + 0.0069 ** 2)
    assert np.all(np.abs(found - directional) <= 0.006 * 3 * strength + 3 * step + 1e-9)


def test_no_direction_and_no_directional_light_decode_to_up_and_black():
    first, second = lightmapcoding.encode(np.ones((1, 3)), np.zeros((1, 3)), np.zeros((1, 3)))
    ambient, direction, directional = lightmapcoding.decode(first, second)
    assert direction[0] == pytest.approx(lightmapcoding.DEFAULT_DIRECTION)
    assert np.all(directional == 0.0)


def test_a_coloured_directional_light_keeps_its_ratio_between_channels():
    warm = np.array([[3.0, 2.0, 1.0]])
    _, _, found = round_trip(np.zeros((1, 3)), [[0.0, 1.0, 0.0]], warm)
    assert found[0] / found[0].sum() == pytest.approx(warm[0] / warm[0].sum(), abs=0.006)


def test_irradiance_is_ambient_plus_directional_by_the_cosine_and_never_negative():
    ambient = np.array([[0.2, 0.3, 0.4]])
    directional = np.array([[1.0, 0.5, 0.25]])
    up = np.array([[0.0, 1.0, 0.0]])
    assert lightmapcoding.irradiance(ambient, up, directional, up) == pytest.approx(ambient + directional)
    assert lightmapcoding.irradiance(ambient, up, directional, -up) == pytest.approx(ambient)
    slant = np.array([[0.6, 0.8, 0.0]])
    assert lightmapcoding.irradiance(ambient, up, directional, slant) == pytest.approx(ambient + 0.8 * directional)


def test_the_atlas_holds_the_direction_image_beside_the_ambient_one_and_unpacks_to_both():
    first = np.arange(2 * 3 * 4, dtype=np.uint8).reshape(2, 3, 4)
    second = first[::-1] + 1
    atlas = lightmapcoding.pack(first, second)
    assert atlas.shape == (2, 6, 4)
    got_first, got_second = lightmapcoding.unpack(atlas)
    assert np.array_equal(got_first, first) and np.array_equal(got_second, second)


def test_images_of_different_sizes_are_not_packed():
    with pytest.raises(ValueError):
        lightmapcoding.pack(np.zeros((2, 2, 4), np.uint8), np.zeros((2, 3, 4), np.uint8))


def test_decode_reads_floats_as_a_sampler_returns_them():
    ambient, direction, directional = light(50)
    first, second = lightmapcoding.encode(ambient, direction, directional)
    from_bytes = lightmapcoding.decode(first, second)
    from_floats = lightmapcoding.decode(first / 255.0, second / 255.0)
    for a, b in zip(from_bytes, from_floats):
        assert a == pytest.approx(b)
