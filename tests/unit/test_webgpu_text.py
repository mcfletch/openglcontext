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

    def test_a_font_that_is_not_the_texture_font_is_said_not_drawn_once(self, caplog):
        shape = basenodes.Shape(geometry=basenodes.Text(
            string=['x'], fontStyle=basenodes.FontStyle(format='bitmap')))
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            with scene_context([shape], size=(32, 32), api='webgpu', ibl='off') as context:
                drawn_image(context)
                drawn_image(context)
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
        said = [r for r in caplog.records if 'font is not drawn' in r.getMessage()]
        assert len(said) == 1
