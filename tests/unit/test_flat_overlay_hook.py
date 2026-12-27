"""The screen is drawn whichever way the world was.

``renderShaderOverlay`` is how the HUD, the developer overlay and any open panel
reach the frame, and it was asked for from **one** of the render pass's paths:
the core/shader one.  So a context in the compatibility profile drew no HUD, no
developer overlay and no panels at all -- which is a viewer whose menu cannot be
seen.

The overlay renderer builds its own program and does not care which path drew
the world below it, so the hook belongs to the *frame* rather than to one way of
filling one.  Both passes have their own ``Render``, so a frame is drawn in each profile.
"""
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import scene_context

PROFILES = pytest.mark.parametrize('profile', ['core', 'compatibility'])


def frame_calls(profile, overlay=True):
    """What one frame asks its context to do, of the overlay, the presentation and the swap, in order."""
    calls = []
    scene = [basenodes.Shape(geometry=basenodes.Box())]
    with scene_context(scene, size=(32, 32), environment={'OPENGLCONTEXT_PROFILE': profile}) as context:
        context.OnDraw(force=1)
        context.renderShaderOverlay = (lambda mode: calls.append('overlay')) if overlay else None
        context.presentFrame = lambda: calls.append('present')
        context.SwapBuffers = lambda: calls.append('swap')
        context.OnDraw(force=1)
    return calls


class TestTheOverlayHook:
    @PROFILES
    def test_a_frame_draws_the_overlay_once_and_then_presents(self, profile):
        """The pass presents through the context and does not swap the buffers itself."""
        assert frame_calls(profile) == ['overlay', 'present']

    @PROFILES
    def test_a_context_with_no_screen_is_not_an_error(self, profile):
        """A plain Context has no ScreenMixin; it draws no overlay."""
        assert frame_calls(profile, overlay=False) == ['present']
