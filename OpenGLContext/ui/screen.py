"""The screen-space layers a context draws over its finished frame.

Two kinds of thing end up in front of the world, and they behave differently
enough that keeping them apart is the whole point of this module:

* **HUD layers** (:mod:`OpenGLContext.ui.hudwidgets`) are non-interactive.  A
  health bar, a reticule, the developer overlay.  They are drawn every frame,
  they never take an event, and they never stop the world hearing one.
* **Overlay panels** (:mod:`OpenGLContext.ui.overlay`) are screens.  Settings,
  key bindings, a question.  The top one takes the input and a modal one stops
  everything below it hearing anything at all.

Every context has both: this mix-in for the first, and
:class:`~OpenGLContext.ui.overlay.OverlayStackMixin` for the second.  Both are
drawn by one renderer in one batch, HUD first and panels over it, so a dialog
opened over a game covers its HUD instead of fighting with it.

**HUD layers are laid out every frame; panels are not.**  A panel is a few
dozen widgets whose text has to be measured, and it changes only when something
happens to it.  A HUD is a handful of elements whose *values* change constantly
-- and a debug overlay's plate changes size as the numbers in it do -- so
measuring it per frame is both necessary and cheap.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from OpenGLContext.events import systemtime
from OpenGLContext.ui.metrics import FontMetrics, font_size_for, metrics_for

log = logging.getLogger(__name__)

__all__ = ['ScreenMixin']



def _blank(layer: Any) -> bool:
    """Whether ``layer`` says it has nothing to paint; a layer that cannot say has something."""
    asked = getattr(layer, 'blank', None)
    return bool(asked()) if callable(asked) else False


class ScreenMixin(object):
    """Gives a context its HUD layers, its debug overlay and their drawing."""

    # Supplied by the context this is mixed into (annotations only, so the
    # real methods are still found at run time).
    getViewPort: Any
    getViewPlatform: Any
    triggerRedraw: Any

    #: Whether the developer overlay is on screen when the context opens.  A
    #: program that opens on its content alone says False; the overlay is
    #: then one :kbd:`Alt+f` away.  ``OPENGLCONTEXT_DISABLE_FPS_DISPLAY``
    #: hides it whatever this says.
    debugOverlayStartsVisible: bool = True

    _hudLayers: Optional[list[Any]] = None
    _debugOverlay: Optional[Any] = None

    # -- the layers -------------------------------------------------------
    @property
    def hudLayers(self) -> list[Any]:
        """The HUD trees drawn over this context's frames, back to front."""
        if self._hudLayers is None:
            self._hudLayers = []
        return self._hudLayers

    def addHUDLayer(self, layer: Any) -> Any:
        """Draw a HUD layer over this context, in front of the ones already there."""
        self.hudLayers.append(layer)
        self.triggerRedraw(1)
        return layer

    def removeHUDLayer(self, layer: Any) -> None:
        """Stop drawing a layer.  Removing one that is not there does nothing."""
        if layer in self.hudLayers:
            self.hudLayers.remove(layer)
            self.triggerRedraw(1)

    # -- the developer overlay --------------------------------------------
    @property
    def debugOverlay(self) -> Any:
        """This context's developer overlay, made and installed on first use.

        Lazily, because most of the cost of it is the providers it registers
        and a context that never shows one should never pay for them.  It goes
        in **behind** any HUD the application adds later, so a game's own
        screen furniture is drawn over it rather than under it.
        """
        if self._debugOverlay is None:
            from OpenGLContext.ui.debugoverlay import (
                DebugOverlay, install_default_providers,
            )
            overlay = DebugOverlay(visible=(
                self.debugOverlayStartsVisible and DebugOverlay.startsVisible()))
            install_default_providers(overlay, self)
            self._debugOverlay = overlay
            self.hudLayers.insert(0, overlay)
        return self._debugOverlay

    def toggleDebugOverlay(self, event: Any = None) -> bool:
        """Show the developer overlay if it is hidden, hide it if it is up.

        Takes an optional event so it can be bound to a key directly.
        """
        shown = bool(self.debugOverlay.toggle())
        self.triggerRedraw(1)
        return shown

    # -- measurement ------------------------------------------------------
    def interfaceScale(self) -> float:
        """How much larger than usual the player wants the interface.

        The window's own height is *not* in here: that is answered by
        :func:`~OpenGLContext.ui.metrics.font_size_for` and applies whether or
        not anyone has a preference.  This is the preference on top of it --
        eyesight and viewing distance rather than resolution.
        """
        scale = getattr(getattr(self, 'contextDefinition', None), 'uiScale', 1.0)
        return float(scale) or 1.0

    def overlayFontSize(self) -> int:
        """The atlas size the overlay measures and draws with right now.

        A method rather than a setting, because the answer changes with the
        window: a screen that was comfortable in a 1080p window is half the
        size it should be when that window is dragged onto a 4K display.
        """
        return font_size_for(self.getViewPort()[1], self.interfaceScale())

    def overlayMetrics(self) -> Optional[FontMetrics]:
        """Measurements for the font the overlay draws with, or None.

        None until there is a GL context with a built font atlas: measuring
        against a zero-sized character would collapse every widget in the tree.
        """
        if not getattr(getattr(self, 'windowsystem', None), 'drawsWithGL', True):
            from OpenGLContext.ui.draw import OverlayRenderer

            drawn = OverlayRenderer.forContext(self, self.overlayFontSize())
            return None if drawn is None else drawn.metrics
        from OpenGLContext.scenegraph.text.shadertext import get_text_renderer
        renderer = get_text_renderer(self.overlayFontSize())
        try:
            if not renderer.initialize():
                return None
        except Exception:                       # pragma: no cover - broken driver
            log.warning("could not build the overlay font atlas", exc_info=True)
            return None
        if not renderer.char_width or not renderer.char_height:
            return None
        return metrics_for(renderer)

    # -- drawing ----------------------------------------------------------
    def screenTrees(self, metrics: FontMetrics,
                    now: Optional[float] = None) -> list[Any]:
        """Everything to paint over this frame, in the order it is painted.

        The HUD layers, advanced to ``now`` and laid out for the window they
        are about to be drawn in.  ``OverlayStackMixin`` adds the open panels after
        these, which is what puts a screen over the HUD rather than under it.
        """
        if now is None:
            now = systemtime.systemTime()
        viewport = self.getViewPort()
        trees = []
        for layer in list(self.hudLayers):
            if not layer.visible or _blank(layer):
                continue
            layer.tick(now)
            layer.layout(viewport, metrics)
            trees.append(layer)
        return trees

    def redrawWhileAnimating(self, trees: list[Any], now: float) -> None:
        """Ask for another frame while anything in ``trees`` is still moving at ``now``.

        A ripple spreading across a control is drawn over several frames, and
        a window that draws only when something happens would otherwise show
        its first and nothing after.
        """
        for tree in trees:
            animating = getattr(tree, 'animating', None)
            if animating is not None and animating(now):
                self.triggerRedraw()
                return

    def overlayShown(self) -> bool:
        """Whether any HUD layer is visible: what there is to lay out and draw"""
        return any(layer.visible and not _blank(layer) for layer in self.hudLayers)

    #: Whether the overlay's font was measured once, which builds its atlas.
    _overlayMeasured = False

    def renderShaderOverlay(self, pass_: Any) -> None:
        """Draw the HUD and any screens over the finished frame.

        Called by the shader render pass once everything else is done, with its
        program current.  Everything is drawn through one
        :class:`~OpenGLContext.ui.draw.OverlayRenderer`, so a whole HUD and the
        screen over it are two or three draw calls rather than one per element.

        A frame with nothing shown measures nothing, after the first frame has built the font
        atlas that the first screen to open measures against.
        """
        if self._overlayMeasured and not self.overlayShown():
            return
        metrics = self.overlayMetrics()
        self._overlayMeasured = True
        if metrics is None:
            return
        now = systemtime.systemTime()
        trees = self.screenTrees(metrics, now)
        if not trees:
            return
        from OpenGLContext.ui.draw import OverlayRenderer
        renderer = OverlayRenderer.forContext(self, self.overlayFontSize())
        if renderer is not None:
            attach = getattr(renderer, 'attach', None)
            if attach is not None:
                attach(pass_)
            renderer.drawTrees(trees, self.getViewPort(), now=now)
            self.redrawWhileAnimating(trees, now)
