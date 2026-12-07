"""Channel letters: outlines read from a TrueType face, filled and extruded."""
import numpy as np
import pytest

from OpenGLContext.scenegraph import lettering


@pytest.fixture(scope='module')
def font():
    try:
        return lettering.find_font()
    except FileNotFoundError:
        pytest.skip('no TrueType face installed')


def test_a_letter_with_a_hole_has_two_rings(font):
    rings, advance, units = lettering.glyph_contours(font, 'O')
    assert len(rings) == 2 and advance > 0 and units > 0
    areas = sorted(lettering_area(r) for r in rings)
    assert areas[0] < 0 < areas[1], 'the outer ring counter-clockwise, the hole clockwise'


def lettering_area(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def test_letters_are_as_tall_as_asked_and_centred(font):
    run = lettering.channel_letters('ORRIN', height=1.0, depth=0.2, font=font)
    top = run.face.positions[:, 1].max()
    assert top == pytest.approx(1.0, abs=0.06)
    assert run.glyphs == 5
    x = run.face.positions[:, 0]
    assert abs((x.max() + x.min()) / 2.0) < 0.05
    assert run.width == pytest.approx(x.max() - x.min(), rel=0.1)


def test_face_is_in_front_and_walls_span_the_depth(font):
    run = lettering.channel_letters('A', height=1.0, depth=0.3, font=font)
    assert np.allclose(run.face.positions[:, 2], 0.15)
    assert np.allclose(run.back.positions[:, 2], -0.15)
    assert run.walls.positions[:, 2].min() == pytest.approx(-0.15)
    assert run.walls.positions[:, 2].max() == pytest.approx(0.15)


def test_wall_normals_point_away_from_the_letter(font):
    run = lettering.channel_letters('O', height=1.0, depth=0.2, font=font)
    walls = run.walls
    centre = np.array([walls.positions[:, 0].mean(), walls.positions[:, 1].mean()])
    outer = np.linalg.norm(walls.positions[:, :2] - centre, axis=1) > 0.4
    towards = np.sum(walls.normals[outer, :2] * (walls.positions[outer, :2] - centre), axis=1)
    assert (towards > 0).all(), 'the outer wall faces out'
    inner = ~outer
    towards = np.sum(walls.normals[inner, :2] * (walls.positions[inner, :2] - centre), axis=1)
    assert (towards < 0).all(), 'the counter faces into the hole, away from the metal'


def test_face_triangles_wind_toward_the_viewer(font):
    run = lettering.channel_letters('I', height=1.0, depth=0.1, font=font)
    p, i = run.face.positions, run.face.indices.reshape(-1, 3)
    a, b, c = (p[i[:, k]] for k in range(3))
    assert (np.cross(b - a, c - a)[:, 2] > 0).all()


def test_same_text_makes_the_same_arrays(font):
    one = lettering.channel_letters('GAS 24', font=font)
    two = lettering.channel_letters('GAS 24', font=font)
    assert np.array_equal(one.face.positions, two.face.positions)
    assert np.array_equal(one.walls.indices, two.walls.indices)


def test_a_space_draws_no_glyph_and_advances(font):
    assert lettering.channel_letters('A A', font=font).glyphs == 2
    assert lettering.text_width('A A', 1.0, font) > lettering.text_width('AA', 1.0, font)


def test_no_depth_gives_no_walls(font):
    assert len(lettering.channel_letters('A', depth=0.0, font=font).walls.positions) == 0


