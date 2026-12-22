"""The room atlas: every room a block of four cells, painted from a seed (no GL)."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import interiors


@pytest.fixture(scope='module')
def atlas():
    return interiors.room_atlas(4, 3, 32, seed=2)


def test_the_image_is_the_size_the_atlas_says(atlas):
    image, rooms = atlas
    assert image.dtype == np.uint8
    assert image.shape == (rooms.size[1], rooms.size[0], 3) == (3 * 2 * 32, 4 * 2 * 32, 3)
    assert rooms.variants == 12


def test_the_same_seed_makes_the_same_atlas_and_another_makes_another(atlas):
    image, _ = atlas
    assert np.array_equal(image, interiors.room_atlas(4, 3, 32, seed=2)[0])
    assert not np.array_equal(image, interiors.room_atlas(4, 3, 32, seed=3)[0])


def test_each_part_of_a_room_has_a_cell_inside_the_room_s_block_and_no_two_share_one(atlas):
    _, rooms = atlas
    seen = []
    for variant in range(rooms.variants):
        for part in interiors.PARTS:
            u0, v0, u1, v1 = (float(x) for x in rooms.uv(variant, part))
            assert 0.0 <= u0 < u1 <= 1.0 and 0.0 <= v0 < v1 <= 1.0
            seen.append((round(u0, 4), round(v0, 4)))
    assert len(set(seen)) == len(seen)


def test_a_variant_past_the_end_wraps(atlas):
    _, rooms = atlas
    assert float(rooms.uv(rooms.variants + 2, 'back')[0]) == float(rooms.uv(2, 'back')[0])


def test_uv_answers_arrays_of_variants(atlas):
    _, rooms = atlas
    u0, v0, u1, v1 = rooms.uv(np.arange(5), 'side')
    assert u0.shape == v1.shape == (5,)


def test_the_rooms_differ_in_brightness_and_some_are_dim(atlas):
    image, rooms = atlas
    means = []
    for variant in range(rooms.variants):
        u0, v0, u1, v1 = (float(x) for x in rooms.uv(variant, 'back'))
        width, height = rooms.size
        means.append(image[int(v0 * height):int(v1 * height), int(u0 * width):int(u1 * width)].mean())
    assert max(means) > 2.0 * min(means)


def test_the_far_end_of_a_side_wall_is_lighter_than_the_end_at_the_window(atlas):
    image, rooms = atlas
    lighter = 0
    for variant in range(rooms.variants):
        u0, v0, u1, v1 = (float(x) for x in rooms.uv(variant, 'side'))
        width, height = rooms.size
        cell = image[int(v0 * height):int(v1 * height), int(u0 * width):int(u1 * width)].astype('f4')
        lighter += int(cell[:, -4:].mean() >= cell[:, :4].mean())
    assert lighter == rooms.variants


def test_a_cell_s_border_repeats_its_edge_so_a_filtered_read_does_not_find_the_next_cell(atlas):
    image, rooms = atlas
    cell = rooms.cell
    edge = image[0:cell, 0:cell]
    assert np.array_equal(edge[0], edge[2]) and np.array_equal(edge[:, 0], edge[:, 2])
