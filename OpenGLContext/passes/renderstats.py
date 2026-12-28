"""What one frame cost, counted where the pass already knows the answer.

A developer looking at a slow frame wants to know how much of it is the scene
and how much is the renderer: how many shapes survived culling, how many of
them collapsed into instanced draws, and how many draw calls came out the far
end.  Those numbers exist inside the render pass for a moment each frame and
are then thrown away, so this is where they are kept.

Every field here is counted, not estimated: it is incremented at the place the
pass does the thing it counts.  Triangle counts are deliberately absent: the
pass does not know them -- a geometry node does, and instrumenting every
``render()`` in the system to find out would cost more than the answer is
worth.  A number that is not counted is not reported, rather than guessed at.

Read it through the debug overlay
(:func:`OpenGLContext.ui.debugoverlay.render_provider`), which is what turns
these into rows on screen.
"""

from __future__ import annotations

from typing import Optional

__all__ = ['RenderStats']


class RenderStats:
    """Counts for the frame currently being drawn.

    One instance per pass, reset at the top of each frame rather than made
    afresh, so a context holding a reference to it keeps reading live numbers.
    """

    __slots__ = ('shapes', 'opaque', 'transparent', 'instanceGroups',
                 'instances', 'draws', 'prepass', 'mirrorViews', 'mirrorTexels',
                 'mirrorDraws', 'mirrorMilliseconds', 'skipped', 'tested', 'qualityRung', 'renderScale')

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        """Start a new frame's counts."""
        #: Shapes that survived culling, summed over the frame's views: a shape
        #: two views see counts twice, as it is culled and drawn for each.
        #: Mirror views are not among them.
        self.shapes = 0
        #: How those divided between the two geometry passes.
        self.opaque = 0
        self.transparent = 0
        #: Instanced draws, and how many shapes they stood in for.
        self.instanceGroups = 0
        self.instances = 0
        #: Draw calls the pass issued for scene geometry -- one per shape it
        #: drew singly, plus one per instance group.
        self.draws = 0
        #: Shapes the depth pre-pass drew; each is also drawn lit, and
        #: counted in ``draws`` once.
        self.prepass = 0
        #: Static opaque shapes left undrawn because the frames before showed none of them
        #: (:mod:`OpenGLContext.passes.temporalvisibility`), and those drawn inside an occlusion query.
        self.skipped = 0
        self.tested = 0
        #: Mirror views drawn into the reflection atlas, the texels they
        #: filled, and the draws they took -- counted in ``draws`` as well.
        self.mirrorViews = 0
        self.mirrorTexels = 0
        self.mirrorDraws = 0
        #: GPU time of the mirror views, measured a frame or two late; None
        #: until a measurement is back.
        self.mirrorMilliseconds: Optional[float] = None
        #: The rung of the quality ladder the frame was drawn on (:data:`~OpenGLContext.passes.qualityladder.RUNGS`);
        #: None where the ladder is not running.
        self.qualityRung: Optional[str] = None
        #: The fraction of the window's width and height the frame is drawn at: below 1 where ``taau`` draws it smaller
        #: and resolves it up.
        self.renderScale = 1.0

    def __repr__(self) -> str:
        return ('RenderStats(shapes=%d, draws=%d, instances=%d in %d groups)'
                % (self.shapes, self.draws, self.instances,
                   self.instanceGroups))
