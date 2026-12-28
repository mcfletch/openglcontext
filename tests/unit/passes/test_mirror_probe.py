"""A mirror's probe: six faces of the surroundings seen from one point, in a file and in a store.

No GL here. The cube lookup follows the GL specification's face table, so a probe
captured by the renderer and read by a sampler answer the same direction with the
same face; the box projection is the arithmetic the shader does.
"""
import numpy as np
import pytest

from OpenGLContext.passes import mirrorprobe as mp


def _faces(size=8, seed=1):
    return np.random.RandomState(seed).rand(6, size, size, 3).astype(np.float32) * 4.0


# --- the file ---------------------------------------------------------------

def test_the_faces_come_back_from_a_file_within_the_formats_precision():
    faces = _faces()
    back = mp.decode(mp.encode(faces))
    assert back.shape == faces.shape
    assert np.all(np.abs(back - faces) <= faces.max(axis=-1, keepdims=True) / 128.0 + 1e-12)


def test_the_file_is_one_strip_of_the_six_faces_side_by_side():
    from OpenGLContext.loaders import hdr
    strip = hdr.load_hdr_bytes(mp.encode(_faces(8)))
    assert strip.shape == (8, 48, 3)


def test_the_faces_are_in_the_order_gl_numbers_them():
    faces = np.zeros((6, 4, 4, 3), np.float32)
    for index in range(6):
        faces[index] = index + 1
    back = mp.decode(mp.encode(faces))
    assert [round(float(back[index, 0, 0, 0])) for index in range(6)] == [1, 2, 3, 4, 5, 6]


@pytest.mark.parametrize('shape', [(5, 4, 4, 3), (6, 4, 5, 3), (6, 4, 4, 4), (4, 4, 3)])
def test_an_array_that_is_not_six_square_faces_is_not_encoded(shape):
    with pytest.raises(ValueError, match='six square'):
        mp.encode(np.zeros(shape, np.float32))


def test_a_strip_that_is_not_six_squares_is_not_decoded():
    from OpenGLContext.loaders import hdr
    with pytest.raises(ValueError, match='six square'):
        mp.decode(hdr.save_hdr_bytes(np.zeros((4, 20, 3), np.float32)))


def test_a_file_too_large_to_be_a_probe_is_not_decoded(monkeypatch):
    from OpenGLContext.loaders import hdr
    monkeypatch.setattr(mp, 'LARGEST', 4)
    with pytest.raises(ValueError, match='largest'):
        mp.decode(hdr.save_hdr_bytes(np.zeros((5, 30, 3), np.float32)))


# --- the store --------------------------------------------------------------

@pytest.fixture(autouse=True)
def _empty_store():
    mp.PROBES.clear()
    yield
    mp.PROBES.clear()


def test_a_registered_probe_is_found_by_its_key_as_its_latitude_longitude_picture():
    faces = _faces()
    key = mp.register(faces)
    assert np.array_equal(mp.image_for(key), mp.equirect(faces))
    assert mp.image_for(key).dtype == np.float16


def test_the_same_faces_have_the_same_key_and_other_faces_another():
    assert mp.register(_faces(8, 1)) == mp.register(_faces(8, 1))
    assert mp.register(_faces(8, 1)) != mp.register(_faces(8, 2))


def test_a_key_nothing_was_registered_under_finds_nothing():
    assert mp.image_for('probe:nothing') is None
    assert mp.image_for('') is None


def test_the_store_keeps_the_most_recently_used_probes():
    first = mp.register(_faces(4, 0))
    for seed in range(1, mp.KEPT + 1):
        mp.register(_faces(4, seed))
    assert mp.image_for(first) is None
    assert mp.image_for(mp.register(_faces(4, mp.KEPT))) is not None


def test_a_probe_in_use_is_not_the_one_the_store_lets_go():
    first = mp.register(_faces(4, 0))
    for seed in range(1, mp.KEPT):
        mp.register(_faces(4, seed))
        assert mp.image_for(first) is not None
    mp.register(_faces(4, 999))
    assert mp.image_for(first) is not None


# --- the faces as one picture -----------------------------------------------

def _direction(picture, row, column):
    high, wide = picture.shape[:2]
    colatitude = (row + 0.5) / high * np.pi
    longitude = ((column + 0.5) / wide - 0.5) * 2.0 * np.pi
    return (np.sin(colatitude) * np.cos(longitude), np.cos(colatitude), np.sin(colatitude) * np.sin(longitude))


def test_the_picture_is_twice_as_wide_as_high_and_four_faces_wide():
    assert mp.equirect(_faces(8)).shape == (16, 32, 3)
    assert mp.equirect(_faces(8), width=64).shape == (32, 64, 3)


def test_each_texel_of_the_picture_is_the_colour_of_the_face_its_direction_meets():
    faces = np.zeros((6, 8, 8, 3), np.float32)
    for index in range(6):
        faces[index] = index + 1
    picture = mp.equirect(faces)
    for row in range(picture.shape[0]):
        for column in range(picture.shape[1]):
            assert picture[row, column, 0] == mp.cube_lookup(faces, _direction(picture, row, column))[0]


def test_a_texel_of_a_face_is_seen_in_the_picture_where_its_direction_is():
    faces = np.zeros((6, 4, 4, 3), np.float32)
    faces[4, 2, 3] = (9.0, 0.0, 0.0)
    picture = mp.equirect(faces, width=128)
    high, wide = picture.shape[:2]
    direction = np.array((0.75, -0.25, 1.0))
    direction /= np.linalg.norm(direction)
    row = int(np.arccos(direction[1]) / np.pi * high)
    column = int((np.arctan2(direction[2], direction[0]) / (2 * np.pi) + 0.5) * wide)
    assert float(picture[row, column, 0]) > 5.0


def test_the_top_of_the_picture_is_the_face_that_looks_up():
    faces = np.zeros((6, 4, 4, 3), np.float32)
    faces[2] = 1.0
    picture = mp.equirect(faces)
    assert float(picture[0].min()) == 1.0 and float(picture[-1].max()) == 0.0


def test_a_value_a_half_float_cannot_hold_is_kept_at_the_most_it_can():
    faces = np.full((6, 2, 2, 3), 1.0e6, np.float32)
    assert np.isfinite(mp.equirect(faces)).all()


# --- looking a direction up -------------------------------------------------

AXES = {0: (1, 0, 0), 1: (-1, 0, 0), 2: (0, 1, 0), 3: (0, -1, 0), 4: (0, 0, 1), 5: (0, 0, -1)}


@pytest.mark.parametrize('face', range(6))
def test_each_axis_reads_the_face_gl_assigns_it(face):
    faces = np.zeros((6, 4, 4, 3), np.float32)
    faces[face] = 1.0
    assert mp.cube_lookup(faces, AXES[face]).min() == 1.0
    assert sum(float(mp.cube_lookup(faces, axis).max()) for other, axis in AXES.items() if other != face) == 0.0


def test_a_direction_is_read_from_the_texel_it_points_at():
    """On the +Z face, s runs along +X and t along -Y, as the GL specification has it."""
    faces = np.zeros((6, 4, 4, 3), np.float32)
    faces[4, 2, 3] = (9.0, 0.0, 0.0)         # row 2 (t is 0.625 for y of -0.25), column 3 (s is 0.875 for x of 0.75)
    seen = mp.cube_lookup(faces, (0.75, -0.25, 1.0))
    assert seen[0] == 9.0


def test_the_length_of_a_direction_does_not_matter():
    faces = _faces()
    assert np.array_equal(mp.cube_lookup(faces, (0.3, 0.6, -0.2)), mp.cube_lookup(faces, (3.0, 6.0, -2.0)))


# --- the box a probe is projected on ----------------------------------------

def test_a_ray_from_the_centre_keeps_its_direction():
    found = mp.box_direction((0, 0, 0), (0.0, 1.0, 0.0), (0, 0, 0), (10, 4, 10))
    assert np.allclose(found, (0.0, 4.0, 0.0))


def test_a_ray_is_taken_to_where_it_leaves_the_box_as_seen_from_the_centre():
    found = mp.box_direction((-5.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0, 0, 0), (10, 10, 10))
    assert np.allclose(found, (10.0, 0.0, 0.0))


def test_a_point_off_the_centre_is_given_another_direction_than_the_ray():
    """The parallax correction: the same ray from two points of the box reads two places of the probe."""
    box = ((0, 0, 0), (20, 20, 20))
    near = mp.box_direction((-10.0, 0.0, 0.0), (0.6, 0.8, 0.0), *box)
    far = mp.box_direction((10.0, 0.0, 0.0), (0.6, 0.8, 0.0), *box)
    assert not np.allclose(near / np.linalg.norm(near), far / np.linalg.norm(far))


def test_a_box_of_no_size_leaves_the_direction_alone():
    found = mp.box_direction((3.0, 1.0, 2.0), (0.0, 0.6, 0.8), (0, 0, 0), (0, 0, 0))
    assert np.allclose(found, (0.0, 0.6, 0.8))


def test_a_ray_along_an_axis_has_no_division_by_nothing():
    found = mp.box_direction((1.0, 2.0, 3.0), (0.0, 0.0, 1.0), (0, 0, 0), (10, 10, 10))
    assert np.isfinite(found).all()
    assert np.allclose(found, (1.0, 2.0, 10.0))


def test_a_point_outside_the_box_keeps_its_direction():
    found = mp.box_direction((50.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0, 0, 0), (10, 10, 10))
    assert np.allclose(found, (1.0, 0.0, 0.0))


# --- a mirror and its probe -------------------------------------------------

from OpenGLContext.scenegraph.reflector import PlanarReflector


def _record(translation=(0.0, 0.0, 0.0), scale=1.0, turn=0.0):
    """A draw record with the placing matrix in the slot the pass reads it from, a point as a row vector"""
    cos, sin = np.cos(turn), np.sin(turn)
    matrix = np.identity(4)
    matrix[:3, :3] = scale * np.array([[cos, 0, -sin], [0, 1, 0], [sin, 0, cos]])
    matrix[3, :3] = translation
    return (None, None, matrix, None, None, None)


def test_a_reflector_names_no_probe_unless_told_to():
    assert PlanarReflector().probe == ''
    assert mp.lookup_for(_record(), PlanarReflector()) is None
    assert not mp.is_probed(PlanarReflector())


def test_a_probe_is_placed_in_the_world_by_the_shapes_matrix():
    key = mp.register(_faces())
    reflector = PlanarReflector(probe=key, probeCentre=(1.0, 2.0, 3.0), probeExtent=(10.0, 2.0, 4.0))
    lookup = mp.lookup_for(_record(translation=(100.0, 0.0, -50.0)), reflector)
    assert lookup.key == key
    assert np.allclose(lookup.centre, (101.0, 2.0, -47.0))
    assert np.allclose(lookup.extent, (10.0, 2.0, 4.0))
    assert lookup.reflectance == pytest.approx(0.97)


def test_a_probes_box_is_the_box_that_holds_the_one_the_shape_turned():
    reflector = PlanarReflector(probe=mp.register(_faces()), probeExtent=(10.0, 2.0, 4.0))
    lookup = mp.lookup_for(_record(turn=np.pi / 2, scale=2.0), reflector)
    assert np.allclose(lookup.extent, (8.0, 4.0, 20.0))


def test_a_probe_is_not_looked_up_by_a_mirror_that_replaces_its_surface():
    reflector = PlanarReflector(probe=mp.register(_faces()), replace=True)
    assert mp.lookup_for(_record(), reflector) is None
    assert not mp.is_probed(reflector)


def test_a_mirror_is_probed_while_its_probe_is_held_and_not_once_it_is_gone():
    reflector = PlanarReflector(probe=mp.register(_faces()))
    assert mp.is_probed(reflector)
    mp.PROBES.clear()
    assert not mp.is_probed(reflector)
    assert mp.lookup_for(_record(), reflector) is not None
