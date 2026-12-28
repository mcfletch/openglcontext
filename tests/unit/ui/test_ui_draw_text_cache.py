"""The overlay batch: a line of text keeps its vertices from one frame to the next, and the batch comes out in the order it was drawn."""
import numpy as np
import pytest

from OpenGLContext.ui import draw
from OpenGLContext.ui.geometry import Rect

CELL = (8.0, 16.0)


class Font:
    """The glyph table of a font atlas: ``glyph_uv`` of a character is its cell of a 16 by 16 grid."""

    char_width, char_height = CELL
    texture = object()

    @staticmethod
    def glyph_uv(character):
        column, row = ord(character) % 16, ord(character) // 16
        return column / 16.0, row / 16.0, (column + 1) / 16.0, (row + 1) / 16.0


@pytest.fixture
def renderer():
    made = draw.OverlayRenderer()
    made._text = Font()
    return made


def reference(text, x, y, colour):
    """The vertices of ``text`` one character at a time, six to a cell, as the batch is documented to hold them."""
    vertices = []
    cursor = float(x)
    for character in text:
        u0, v0, u1, v1 = Font.glyph_uv(character)
        right, high = cursor + CELL[0], y + CELL[1]
        for corner_x, corner_y, u, v in ((cursor, y, u0, v0), (right, y, u1, v0), (right, high, u1, v1),
                                         (cursor, y, u0, v0), (right, high, u1, v1), (cursor, high, u0, v1)):
            vertices.extend((corner_x, corner_y, u, v, *colour, 1.0))
        cursor = right
    return np.array(vertices, dtype='f')


def test_a_line_drawn_at_two_places_has_the_vertices_of_each():
    renderer = draw.OverlayRenderer()
    renderer._text = Font()
    colour = (1.0, 0.5, 0.25, 1.0)
    renderer.text('frame 60', 10, 20, colour)
    first = renderer.gathered()
    renderer.text('frame 60', 300, 44, colour)
    second = renderer.gathered()
    assert np.array_equal(first, reference('frame 60', 10, 20, colour))
    assert np.array_equal(second, reference('frame 60', 300, 44, colour))


def test_the_batch_comes_out_in_the_order_it_was_drawn(renderer):
    colour = (1.0, 1.0, 1.0, 1.0)
    renderer.quad(Rect(0, 0, 4, 4), colour, texture=Font.texture)
    renderer.text('ab', 5, 6, colour)
    renderer.text('c', 40, 6, colour)
    found = renderer.gathered()
    assert len(found) == 9 * 6 * 4
    assert (found[:54].reshape(6, 9)[:, 8] == 0.0).all()
    assert np.array_equal(found[54:54 + 108], reference('ab', 5, 6, colour))
    assert np.array_equal(found[54 + 108:], reference('c', 40, 6, colour))
    assert renderer.gathered() is None


def test_a_line_drawn_again_reuses_what_it_made(renderer):
    colour = (1.0, 1.0, 1.0, 1.0)
    renderer.text('same', 0, 0, colour)
    held = next(iter(renderer._lines.values()))
    renderer.gathered()
    renderer.text('same', 7, 9, colour)
    assert len(renderer._lines) == 1 and next(iter(renderer._lines.values())) is held


def test_a_changed_colour_is_another_line(renderer):
    renderer.text('same', 0, 0, (1.0, 1.0, 1.0, 1.0))
    renderer.text('same', 0, 0, (1.0, 0.0, 0.0, 1.0))
    assert len(renderer._lines) == 2


def test_the_lines_kept_are_bounded_and_the_oldest_goes_first(renderer):
    colour = (1.0, 1.0, 1.0, 1.0)
    for number in range(draw.LINE_CACHE + 5):
        renderer.text('line %d' % number, 0, 0, colour)
    assert len(renderer._lines) == draw.LINE_CACHE
    assert ('line 0',) + (1.0, 1.0, 1.0, 1.0, *CELL) not in renderer._lines
    assert ('line %d' % (draw.LINE_CACHE + 4),) + (1.0, 1.0, 1.0, 1.0, *CELL) in renderer._lines


def test_a_line_drawn_where_it_was_drawn_gives_the_array_it_gave(renderer):
    colour = (1.0, 1.0, 1.0, 1.0)
    renderer.text('same', 3, 4, colour)
    first = renderer.gathered()
    renderer.text('same', 3, 4, colour)
    assert renderer.gathered() is first


def test_lines_kept_where_they_were_drawn_are_bounded_by_their_bytes(renderer, monkeypatch):
    colour = (1.0, 1.0, 1.0, 1.0)
    monkeypatch.setattr(draw, 'PLACED_BYTES', 40000)
    for column in range(50):
        renderer.text('0123456789', column, 0, colour)
    assert sum(each.nbytes for each in renderer._placed.values()) <= 40000
    assert renderer._placed_bytes == sum(each.nbytes for each in renderer._placed.values())
    assert len(renderer._placed) < 50
