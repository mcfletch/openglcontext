"""Constructing a pygame bitmap font
(:mod:`OpenGLContext.scenegraph.text.pygamefont`).

The font is built from a TrueType file at a pixel size.  A caller that already
knows both -- an application caching its own fonts, or the provider handing on
what it matched -- passes them in; anything left out is looked up through the
provider's TTF registry, which is the part that needs fonts scanned.
"""

import pytest

pytest.importorskip('pygame')

from pygame import font as pygame_font

from OpenGLContext.scenegraph.text import fontprovider, pygamefont


@pytest.fixture
def font_file():
    path = pygame_font.match_font('dejavusans') or pygame_font.match_font('freesans')
    if not path:
        pytest.skip('no scalable system font to build a pygame font from')
    return path


@pytest.fixture
def no_registry():
    """Run with no TTF registry, as a process that never scanned fonts has."""
    saved = fontprovider.TTFFontProvider.TTFRegistry
    fontprovider.TTFFontProvider.setTTFRegistry(None)
    try:
        yield
    finally:
        fontprovider.TTFFontProvider.setTTFRegistry(saved)


class TestBuildingFromAKnownFile:
    @pytest.mark.usefixtures('no_registry')
    def test_a_file_and_size_need_no_registry(self, font_file):
        built = pygamefont.PyGameBitmapFont(filename=font_file, size=18)

        assert built.font.get_height() > 0

    @pytest.mark.usefixtures('no_registry')
    def test_the_file_it_was_built_from_is_recorded(self, font_file):
        built = pygamefont.PyGameBitmapFont(filename=font_file, size=18)

        assert built.filename == font_file

    @pytest.mark.usefixtures('no_registry')
    def test_the_size_it_was_built_at_is_recorded(self, font_file):
        built = pygamefont.PyGameBitmapFont(filename=font_file, size=18)

        assert built.size == 18

    @pytest.mark.usefixtures('no_registry')
    def test_line_height_follows_the_size(self, font_file):
        small = pygamefont.PyGameBitmapFont(filename=font_file, size=10)
        large = pygamefont.PyGameBitmapFont(filename=font_file, size=30)

        assert large.lineHeight() > small.lineHeight()


class TestWithoutARegistry:
    """Matching needs the scanned font metadata, and says so when it has none.

    The registry is loaded the first time a font asks for it; a machine where
    that produces nothing is the one left to report.
    """

    @pytest.mark.usefixtures('no_registry')
    def test_match_reports_the_missing_registry(self, monkeypatch):
        from OpenGLContext.contextconfig import ContextConfigMixin

        monkeypatch.setattr(ContextConfigMixin, 'getTTFFiles',
                            classmethod(lambda cls: None))
        with pytest.raises(RuntimeError, match='No TrueType font registry'):
            pygamefont.PyGameFontProvider.match(None)


class TestACharactersDisplayList:
    @pytest.mark.usefixtures('no_registry')
    def test_the_pixels_are_drawn_the_size_of_the_glyph(self, font_file, gl_context_compat, monkeypatch):
        """pygame's arrays run along x first, so the glyph's width is the array's first dimension."""
        from OpenGLContext.render import compat as render_compat  # noqa: PLC0415 needs the context the fixture makes

        built = pygamefont.PyGameBitmapFont(filename=font_file, size=18)
        pixels, metrics = built.createCharTexture('A')
        compat = render_compat.current()
        drawn = []
        monkeypatch.setattr(compat, 'draw_pixels', lambda *args: drawn.append(args[:3]))

        name = built.textureToList(pixels, metrics)

        compat.delete_list(name)
        assert drawn == [(metrics.width, metrics.height, 2)]
        assert metrics.width != metrics.height
