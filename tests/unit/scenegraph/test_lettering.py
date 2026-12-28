"""Channel letters: outlines read from a TrueType face, filled and extruded."""
from pathlib import Path

import numpy as np
import pytest

from OpenGLContext.contextconfig import ContextConfigMixin
from OpenGLContext.scenegraph import lettering
from OpenGLContext.scenegraph.text.fontprovider import TTFFontProvider
from OpenGLContext.scenegraph.text.ttfregistry import TTFRegistry


@pytest.fixture(scope='module')
def font():
    try:
        found = lettering.find_font()
    except FileNotFoundError:
        found = None
    if found is None:
        pytest.skip('no TrueType face installed')
    return found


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




def test_an_outline_is_extruded_like_a_letter():
    arrow = [(-2.0, 0.0), (-1.0, 1.0), (-1.0, 0.4), (2.0, 0.4), (2.0, -0.4), (-1.0, -0.4), (-1.0, -1.0)]
    solid = lettering.extrude_outline(arrow, 0.3)
    assert solid.width == pytest.approx(4.0) and solid.height == pytest.approx(2.0)
    assert np.allclose(solid.face.positions[:, 2], 0.15)
    assert solid.walls.positions[:, 2].max() == pytest.approx(0.15)
    p, i = solid.face.positions, solid.face.indices.reshape(-1, 3)
    area = 0.5 * np.abs(np.cross(p[i[:, 1]] - p[i[:, 0]], p[i[:, 2]] - p[i[:, 0]])[:, 2]).sum()
    assert area == pytest.approx(1.0 + 3.0 * 0.8, rel=0.02)


def test_an_outline_with_a_hole_leaves_the_hole_open():
    square = [(0, 0), (4, 0), (4, 4), (0, 4)]
    hole = np.array([(1, 1), (3, 1), (3, 3), (1, 3)], float)
    solid = lettering.extrude_outline(square, 0.1, holes=[hole])
    p, i = solid.face.positions, solid.face.indices.reshape(-1, 3)
    area = 0.5 * np.abs(np.cross(p[i[:, 1]] - p[i[:, 0]], p[i[:, 2]] - p[i[:, 0]])[:, 2]).sum()
    assert area == pytest.approx(16.0 - 4.0, rel=0.01)


class TestOneFaceForAWord:
    def test_a_word_opens_its_font_once(self, monkeypatch):
        from fontTools import ttLib

        opened = []
        real = ttLib.TTFont

        def counting(*args, **kwargs):
            opened.append(args)
            return real(*args, **kwargs)
        monkeypatch.setattr(ttLib, 'TTFont', counting)
        lettering.channel_letters('ORRIN MART', height=0.5, depth=0.12)
        assert len(opened) == 1

    def test_a_glyph_asked_alone_still_opens_its_font(self):
        contours, advance, units = lettering.glyph_contours(lettering.find_font(), 'O')
        assert contours and advance > 0 and units > 0


class TestAFaceFoundByName:
    """A name is looked for in the registry of the system's fonts."""

    @pytest.fixture
    def faces(self, tmp_path, monkeypatch):
        """A registry of one family in two weights, each a file of its own"""
        registry = TTFRegistry()
        files = {}
        for specific, weight in (('Plain Serif Bold', 700), ('Plain Serif', 400)):
            path = tmp_path / (specific.replace(' ', '') + '.ttf')
            path.write_bytes(b'')
            registry.register(str(path), (weight, 0), specific, 'Plain Serif', ('SERIF', 'TRANSITIONAL'))
            files[specific] = path
        monkeypatch.setattr(ContextConfigMixin, 'ttfFileRegistry', registry)
        # Reading the registry gives it to the font providers, which would keep it after the test.
        monkeypatch.setattr(TTFFontProvider, 'TTFRegistry', registry)
        return files

    @pytest.mark.parametrize('name', ['Plain Serif', 'plain serif'])
    def test_a_family_name_finds_its_upright_regular_face(self, faces, name):
        assert lettering.find_font(name) == faces['Plain Serif']

    def test_a_faces_own_name_finds_that_face(self, faces):
        assert lettering.find_font('Plain Serif Bold') == faces['Plain Serif Bold']

    def test_a_name_the_registry_does_not_know_falls_back(self, faces, monkeypatch):
        fallback = str(faces['Plain Serif Bold'])
        monkeypatch.setattr(lettering, 'CANDIDATES', (fallback,))
        assert lettering.find_font('No Such Face') == Path(fallback)
