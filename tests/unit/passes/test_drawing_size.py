"""Which size a reader of the viewport gets while a frame is drawn at renderScale of the window's (no GL)."""
import types

import pytest

from OpenGLContext.passes import drawingsize, selfdraw
from OpenGLContext.passes.flateffects import _FlatEffectsMixin
from OpenGLContext.scenegraph import drawproperties
from OpenGLContext.scenegraph.text import pillowfont


class Window:
    def __init__(self, width, height):
        self.size = (width, height)

    def getViewPort(self):
        return self.size


def scaled_pass(window=(640, 360), drawing=None):
    """A pass whose frame is drawn at ``drawing`` of a window, with one view filling it."""
    found = _FlatEffectsMixin()
    found.context = Window(*window)
    found._drawing_size = drawing                      # noqa: SLF001 what a taau frame sets
    found.viewport = (0, 0, *(drawing or window))
    return found


class TestThePass:
    def test_a_frame_at_the_windows_size_reads_the_window_everywhere(self):
        found = scaled_pass()
        assert found.drawingSize() == (640, 360)
        assert found.drawingScale() == 1.0
        assert found.outputViewport() == (0, 0, 640, 360)

    def test_a_scaled_frame_draws_at_the_scene_size_and_reports_the_window_for_pixel_measures(self):
        found = scaled_pass(drawing=(320, 180))
        assert found.drawingSize() == (320, 180)
        assert found.drawingScale() == 0.5
        assert found.viewport == (0, 0, 320, 180)
        assert found.outputViewport() == (0, 0, 640, 360)

    def test_a_rectangle_of_the_scene_is_in_the_windows_pixels_in_proportion(self):
        found = scaled_pass(drawing=(320, 180))
        assert found.outputRect((160, 90, 80, 45)) == (320, 180, 160, 90)

    def test_the_windows_size_is_always_the_contexts(self):
        assert scaled_pass(window=(800, 600), drawing=(400, 300)).windowSize() == (800, 600)


class TestTheScaleOfTheLastFrame:
    def test_a_context_with_no_counts_yet_has_the_scale_it_is_set_to(self):
        context = types.SimpleNamespace(quality={'temporalAA': 'taau', 'renderScale': 0.5})
        assert drawingsize.current_scale(context) == drawingsize.configured_scale(context)

    def test_the_scale_the_last_frame_was_drawn_at_is_the_one_the_counts_hold(self):
        from OpenGLContext.passes.renderstats import RenderStats
        stats = RenderStats()
        assert stats.renderScale == 1.0
        stats.renderScale = 0.35
        context = types.SimpleNamespace(renderStats=stats, quality={'temporalAA': 'taau', 'renderScale': 1.0})
        assert drawingsize.current_scale(context) == 0.35

    def test_a_new_frame_starts_at_the_windows_size(self):
        from OpenGLContext.passes.renderstats import RenderStats
        stats = RenderStats()
        stats.renderScale = 0.25
        stats.reset()
        assert stats.renderScale == 1.0


class TestTheReaders:
    def test_a_pass_with_no_scale_answers_its_viewport_and_one(self):
        mode = types.SimpleNamespace(getViewport=lambda: (0, 0, 64, 32))
        assert drawingsize.output_viewport(mode) == (0, 0, 64, 32)
        assert drawingsize.pixel_scale(mode) == 1.0

    def test_a_scaled_pass_answers_its_own(self):
        found = scaled_pass(drawing=(320, 180))
        found.getViewport = lambda: found.viewport
        assert drawingsize.output_viewport(found) == (0, 0, 640, 360)
        assert drawingsize.pixel_scale(found) == 0.5

    def test_a_point_size_scales_every_bound_in_pixels_and_not_the_attenuation(self):
        size = drawproperties.PointSize(8.0, 2.0, 12.0, (1.0, 0.5, 0.0))
        half = size.scaled(0.5)
        assert (half.scale, half.minimum, half.maximum) == (4.0, 1.0, 6.0)
        assert half.attenuation == size.attenuation
        assert size.scaled(1.0) is size

    def test_the_glyphs_of_a_world_space_text_are_rasterised_at_the_windows_density(self):
        found = scaled_pass(window=(640, 360), drawing=(320, 180))
        found.getViewport = lambda: found.viewport
        found.shader_mode = True
        found.getProjection = lambda: [[2.0, 0, 0, 0], [0, 2.0, 0, 0], [0, 0, -1, -1], [0, 0, 0, 0]]
        found.matrix = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, -4, 1]]
        plain = scaled_pass(window=(640, 360))
        plain.getViewport = lambda: plain.viewport
        plain.shader_mode, plain.getProjection, plain.matrix = True, found.getProjection, found.matrix
        assert pillowfont.PillowTextFont._on_screen(None, found) == pytest.approx(  # noqa: SLF001 the reader under test
            pillowfont.PillowTextFont._on_screen(None, plain))                      # noqa: SLF001 the reader under test


class TestPointDraw:
    def make(self):
        return selfdraw.PointDraw('point_program', drawproperties.PointSize(8.0, 1.0, 8.0), [('hasTexture', 0, 'int')],
                                  vao=None, draw_call=lambda: None)

    def values(self, state):
        return {name: value for name, value, _kind in state.uniforms}

    def test_the_uniforms_hold_the_authored_size_at_the_windows_size(self):
        state = self.make().state_for(types.SimpleNamespace())
        assert self.values(state)['pointSizeScale'] == 8.0
        assert self.values(state)['hasTexture'] == 0

    def test_the_uniforms_follow_the_scale_of_the_frame_and_are_kept_while_it_holds(self):
        draw = self.make()
        half = scaled_pass(drawing=(320, 180))
        state = draw.state_for(half)
        assert self.values(state)['pointSizeScale'] == 4.0
        assert self.values(state)['pointSizeMaximum'] == 4.0
        assert draw.state_for(half) is state
        assert self.values(draw.state_for(scaled_pass()))['pointSizeScale'] == 8.0
