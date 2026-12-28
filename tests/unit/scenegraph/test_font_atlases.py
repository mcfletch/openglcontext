"""Each font atlas of the text shader decodes to the picture its numbers describe."""
import io

import pytest
from PIL import Image

from OpenGLContext.scenegraph.text import fonts


@pytest.mark.parametrize('size', fonts.SIZES)
def test_the_picture_holds_a_cell_for_each_character(size):
    atlas = fonts.get_atlas(size)
    picture = Image.open(io.BytesIO(atlas.get_png_data()))
    rows = -(-(fonts.LAST_CHAR - fonts.FIRST_CHAR + 1) // fonts.CHARS_PER_ROW)
    assert atlas.font_size == size
    assert picture.size == (atlas.atlas_width, atlas.atlas_height)
    assert picture.width >= fonts.CHARS_PER_ROW * atlas.char_width and picture.height >= rows * atlas.char_height
    assert picture.convert('RGBA').getextrema()[3][1] > 200


def test_a_size_between_two_atlases_takes_the_nearest():
    assert fonts.get_closest_atlas(27) == (28, fonts.get_atlas(28))
    assert fonts.get_atlas(27) is None
