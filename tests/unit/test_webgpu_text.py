"""Text on WebGPU: the quads over an atlas of drawn lines, and the atlas on a device."""

import logging

import numpy as np
import pytest

from OpenGLContext.passes import webgputext
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.text import pillowtext
from OpenGLContext.scenegraph.text.snippetatlas import Placement
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_layer_scenes as layer_scenes
from tests.unit import webgpu_scenes as scenes


class TestLayoutQuads:
    def placed(self, page=0, x=0.0, y=0.0):
        return (Placement(page, 8, 16, 32, 10), (-0.1, 2.0, -0.3, 0.9), x, y)

    def test_a_line_is_a_quad_over_its_ink_facing_forward(self):
        found = webgputext.layout_quads([self.placed(x=1.0, y=-2.0)], size=0.5, page_size=64)
        arrays = found[0]
        positions = arrays.attributes['POSITION']
        assert positions.min(axis=0).tolist() == pytest.approx([1.0 - 0.05, -2.0 - 0.15, 0.0])
        assert positions.max(axis=0).tolist() == pytest.approx([1.0 + 1.0, -2.0 + 0.45, 0.0])
        assert (arrays.attributes['NORMAL'] == [0.0, 0.0, 1.0]).all()
        assert len(arrays.indices) == 6

    def test_the_texture_coordinates_are_the_lines_texels_on_its_page(self):
        arrays = webgputext.layout_quads([self.placed()], size=1.0, page_size=64)[0]
        uv = arrays.attributes['TEXCOORD_0']
        assert uv.min(axis=0).tolist() == pytest.approx([8 / 64, 16 / 64])
        assert uv.max(axis=0).tolist() == pytest.approx([40 / 64, 26 / 64])

    def test_lines_on_different_pages_are_different_arrays(self):
        found = webgputext.layout_quads([self.placed(0), self.placed(2), self.placed(0)], 1.0, 64)
        assert sorted(found) == [0, 2]
        assert len(found[0].attributes['POSITION']) == 8
        assert len(found[2].attributes['POSITION']) == 4

    def test_no_lines_make_no_arrays(self):
        assert webgputext.layout_quads([], 1.0, 64) == {}


@pytest.fixture
def webgpu():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


@pytest.fixture
def pages(webgpu):
    from OpenGLContext.renderapi.webgpu.device import WebGPUDevice

    device = WebGPUDevice.create()
    try:
        yield webgputext.TextPages(device, page_size=128)
    finally:
        device.close()


class TestTextPages:
    def face_of(self):
        return pillowtext.face(None)

    def test_a_line_is_written_white_with_its_coverage_as_alpha(self, pages):
        found = pages.snippet(self.face_of(), 'Hi', 24.0)
        assert found is not None
        where, _box = found
        picture = pages.device.read_texture(pages.texture(where.page))
        patch = picture[where.y:where.y + where.height, where.x:where.x + where.width]
        assert patch[..., 3].max() > 200
        assert (patch[..., :3] == 255).all()
        outside = picture.copy()
        outside[where.y:where.y + where.height, where.x:where.x + where.width] = 0
        assert not outside.any()

    def test_a_line_asked_for_again_is_where_it_was(self, pages):
        first = pages.snippet(self.face_of(), 'Hi', 24.0)
        again = pages.snippet(self.face_of(), 'Hi', 24.0)
        assert first == again

    def test_text_with_no_ink_has_no_place(self, pages):
        assert pages.snippet(self.face_of(), ' ', 24.0) is None

    def test_a_line_wider_than_a_page_has_no_place(self, pages):
        assert pages.snippet(self.face_of(), 'W' * 40, 48.0) is None


class TestInThePass:
    @pytest.fixture(autouse=True)
    def available(self, webgpu):
        return None

    def test_a_texts_lines_are_laid_out_once_and_uploaded_once(self, monkeypatch):
        uploads = []
        real = webgputext.TextPages.snippet

        def counting(self, face, text, em):
            found = real(self, face, text, em)
            uploads.append((text, found))
            return found

        monkeypatch.setattr(webgputext.TextPages, 'snippet', counting)
        with scene_context(scenes.text(), size=(64, 64), api='webgpu', ibl='off') as context:
            first = drawn_image(context)
            second = drawn_image(context)
        assert (first == second).all()
        assert first.any()
        assert {text for text, _ in uploads} == {'Engine'}

    def test_a_texts_quads_are_kept_between_frames(self, monkeypatch):
        made = []
        real = webgputext.layout_quads

        def counting(*args, **kwargs):
            made.append(1)
            return real(*args, **kwargs)

        monkeypatch.setattr(webgputext, 'layout_quads', counting)
        with scene_context(scenes.text(), size=(64, 64), api='webgpu', ibl='off') as context:
            for _ in range(4):
                drawn_image(context)
        assert len(made) == 1

    def test_a_font_of_a_format_the_pass_does_not_draw_is_said_not_drawn_once(self, caplog, monkeypatch):
        from types import SimpleNamespace

        from OpenGLContext.scenegraph.text import fontprovider

        class Stub:
            def toLines(self, value, mode=None):
                return [value]

        monkeypatch.setattr(fontprovider.FontProvider, 'getProviderFont',
                            classmethod(lambda cls, style, mode=None: (SimpleNamespace(format='stub'), Stub())))
        shape = basenodes.Shape(geometry=basenodes.Text(string=['x']))
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            with scene_context([shape], size=(32, 32), api='webgpu', ibl='off') as context:
                drawn_image(context)
                drawn_image(context)
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
        said = [r for r in caplog.records if "'stub' font is not drawn" in r.getMessage()]
        assert len(said) == 1

    def test_a_solid_text_is_laid_out_once_and_its_mesh_kept(self, monkeypatch):
        made = []
        real = webgputext.solid_arrays

        def counting(rows):
            made.append(len(rows))
            return real(rows)

        monkeypatch.setattr(webgputext, 'solid_arrays', counting)
        with scene_context(layer_scenes.solid_text(), size=(96, 64), api='webgpu', ibl='off') as context:
            images = [drawn_image(context) for _ in range(4)]
        assert len(made) == 1 and made[0] > 0
        assert images[0].any() and all((each == images[0]).all() for each in images)

    def test_a_solid_text_follows_its_string(self):
        text = layer_scenes.solid_text()
        node = text[2].children[0].geometry
        with scene_context(text, size=(96, 64), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            node.string = ['Hello again']
            after = drawn_image(context).astype(int)
        assert np.abs(before - after).max() > 50

    def test_a_bitmap_text_follows_its_string_and_its_node(self):
        children = layer_scenes.bitmap_text()
        node = children[1].children[0].geometry
        with scene_context(children, size=(96, 64), api='webgpu', ibl='off') as context:
            before = drawn_image(context).astype(int)
            node.string = ['Bitmap 123', 'changed']
            after = drawn_image(context).astype(int)
            children[1].translation = (-1.0, 1.5, 0)
            moved = drawn_image(context).astype(int)
        assert before.any() and np.abs(before - after).max() > 100
        assert np.abs(after - moved).max() > 100

    def test_a_bitmap_text_behind_the_eye_is_not_drawn(self):
        children = layer_scenes.bitmap_text()
        children[1].translation = (0, 0, 20)
        with scene_context(children, size=(96, 64), api='webgpu', ibl='off') as context:
            assert not drawn_image(context).any()


class TestSolidArrays:
    def test_a_row_is_a_normal_then_a_position(self):
        rows = np.array([[0, 0, 1, 1, 2, 3], [0, 0, 1, 4, 5, 6], [0, 0, 1, 7, 8, 9]], np.float32)
        arrays = webgputext.solid_arrays(rows)
        assert arrays.attributes['POSITION'].tolist() == [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
        assert arrays.attributes['NORMAL'].tolist() == [[0, 0, 1]] * 3
        assert arrays.indices.tolist() == [0, 1, 2]

    def test_no_rows_make_no_arrays(self):
        assert webgputext.solid_arrays(np.zeros((0, 6), np.float32)) is None


class TestPlacedVertices:
    """The glyph triangles of a solid font, where the GL renderer draws them."""

    def font_and_lines(self, text, **named):
        from types import SimpleNamespace

        from OpenGLContext.scenegraph.text import fontprovider, toolsfont  # noqa: F401 toolsfont registers the solid provider

        style = basenodes.FontStyle3D(size=1.0, **named)
        mode = SimpleNamespace(shader_mode=True, context=None)
        provider, font = fontprovider.FontProvider.getProviderFont(style, mode=mode)
        assert provider.format == 'solid'
        return font, font.toLines(text, mode=mode), style, mode

    def test_each_glyph_follows_the_last_by_its_advance(self):
        font, lines, style, mode = self.font_and_lines('II')
        rows = font.placed_vertices(lines, style, mode=mode)
        half = len(rows) // 2
        assert half * 2 == len(rows) and half > 0
        advance = font._shader_glyph_index['I']['advance']
        assert rows[half:, 3] - rows[:half, 3] == pytest.approx(advance, abs=1e-5)
        assert (rows[half:, [0, 1, 2, 4, 5]] == rows[:half, [0, 1, 2, 4, 5]]).all()

    def test_the_lines_are_where_the_layout_puts_them(self):
        font, lines, style, mode = self.font_and_lines('I\nI')
        rows = font.placed_vertices(lines, style, mode=mode)
        (_first, _x0, y0), (_second, _x1, y1) = list(font.layout(lines, style, mode=mode))
        half = len(rows) // 2
        assert rows[half:, 4].min() - rows[:half, 4].min() == pytest.approx(y1 - y0, abs=1e-5)
        assert y1 < y0

    def test_a_space_takes_its_advance_and_makes_no_triangle(self):
        font, lines, style, mode = self.font_and_lines('I I')
        rows = font.placed_vertices(lines, style, mode=mode)
        first = font.placed_vertices(font.toLines('I', mode=mode), style, mode=mode)
        assert len(rows) == 2 * len(first)
        space = font._shader_glyph_index[' ']
        assert space['count'] == 0
        assert rows[len(first):, 3].min() - rows[:len(first), 3].min() == pytest.approx(
            space['advance'] + font._shader_glyph_index['I']['advance'], abs=1e-5)

    def test_a_string_with_no_ink_has_no_rows(self):
        font, lines, style, mode = self.font_and_lines(' ')
        assert font.placed_vertices(lines, style, mode=mode).shape == (0, 6)


class TestBitmapGlyphs:
    class Atlas:
        char_width, char_height = 8, 16

        @staticmethod
        def glyph_uv(char):
            return (0.25 if char == 'a' else 0.5, 0.5, 0.75 if char == 'a' else 1.0, 0.25)

    def test_a_character_is_two_triangles_of_its_cell(self):
        rows = webgputext.bitmap_vertices(self.Atlas, 'a', 10.0, 20.0)
        assert rows.shape == (6, 9)
        assert rows[:, 0].min() == 10.0 and rows[:, 0].max() == 18.0
        assert rows[:, 1].min() == 20.0 and rows[:, 1].max() == 36.0
        assert (rows[:, 4:] == 1.0).all()
        bottom_left = rows[0]
        assert bottom_left[2:4].tolist() == [0.25, 0.5]

    def test_each_character_is_a_cell_to_the_right(self):
        rows = webgputext.bitmap_vertices(self.Atlas, 'ab', 0.0, 0.0)
        assert rows.shape == (12, 9)
        assert rows[6:, 0].min() == 8.0 and rows[6:, 0].max() == 16.0

    def test_a_newline_starts_a_line_a_cell_and_a_fifth_lower(self):
        rows = webgputext.bitmap_vertices(self.Atlas, 'a\nb', 4.0, 40.0)
        assert rows[6:, 0].min() == 4.0
        assert rows[6:, 1].min() == pytest.approx(40.0 - 16 * 1.2)

    def test_no_text_has_no_vertices(self):
        assert webgputext.bitmap_vertices(self.Atlas, '', 0.0, 0.0).shape == (0, 9)


class TestAnchor:
    def test_the_origin_of_a_node_ahead_is_its_pixel(self):
        from OpenGLContext.passes.webgputext import anchor_of

        projection = np.eye(4)
        projection[3, 3] = 1.0
        model_view = np.eye(4)
        model_view[3, :3] = (0.5, -0.5, 0.0)
        assert anchor_of(model_view, projection, 100, 50) == pytest.approx((75.0, 12.5))

    def test_the_origin_of_a_node_behind_the_eye_has_none(self):
        from OpenGLContext.passes.webgputext import anchor_of

        projection = np.zeros((4, 4))
        projection[0, 0] = projection[1, 1] = 1.0
        projection[2, 3] = -1.0
        projection[3, 2] = -0.1
        model_view = np.eye(4)
        model_view[3, 2] = 5.0
        assert anchor_of(model_view, projection, 100, 50) is None
