"""What the overlay costs a frame that has nothing on it.

Each test counts the calls a frame makes into work that scales with the number of
shapes, so a per-shape query shows as a count that grows with the scene.
"""
from OpenGLContext.ui.hudwidgets import HUDLayer, Readout
from OpenGLContext.ui.screen import ScreenMixin
from tests.helpers.frame_costs import counting as _counting
from tests.helpers.frame_costs import sphere_field


def test_a_still_frame_with_nothing_on_the_overlay_measures_no_font(scene_context, monkeypatch):
    measured = _counting(monkeypatch, ScreenMixin, 'overlayMetrics')
    with scene_context(sphere_field(), size=(64, 64), ibl='off', shadows=False) as context:
        for _ in range(3):
            context.OnDraw(force=1)
        assert measured      # the first frame builds the font atlas the first screen measures against
        measured.clear()
        context.OnDraw(force=1)
        assert not measured
        layer = HUDLayer(children=[Readout(value='60', anchor='bottom-left')])
        context.addHUDLayer(layer)
        context.OnDraw(force=1)
        assert measured
        measured.clear()
        context.removeHUDLayer(layer)
        context.OnDraw(force=1)
        assert not measured
