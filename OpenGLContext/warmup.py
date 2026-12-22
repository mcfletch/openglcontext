"""Frames drawn with options in the other state, so that the key that switches them draws no first frame of its own

A pass builds what an option needs on the first frame that draws with the option: the pipelines of the rasterised shadows when traced shadows
go off, the structures of traced reflections when they come on, the caster bounds of every shape.  A toggle that is pressed after the scene
has been drawn for minutes costs that first frame as a stall of 50 to 150 ms.  :class:`OptionWarmup` sets boolean options of a context
definition to the opposite of what they are for a few frames, once the scene has loaded, and sets them back; the toggle's first use then
finds what it needs built.

The object holds no graphics state and takes the frame as its step.  :meth:`OptionWarmup.attach` runs it from a context's animation
list and takes it off the list when the options are back::

    OptionWarmup(context.contextDefinition, ('rayTracedShadows', 'rayTracedReflections'),
                 ready=lambda: not context.shapesPreparing()).attach(context)
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Optional

__all__ = ['OptionWarmup']


class OptionWarmup:
    """Draws ``frames`` frames with each of ``options`` of ``definition`` flipped, then puts each back as it was.

    ``ready`` is asked on every :meth:`update` until it answers true, which is when the flipped frames begin; a scene that is still
    loading draws nothing the options would build.  The options are the attribute names of boolean fields.  An option the definition does
    not have, or that is not a boolean, is left alone.
    """

    def __init__(self, definition: Any, options: Sequence[str], frames: int = 2, ready: Optional[Callable[[], bool]] = None) -> None:
        if frames < 1:
            raise ValueError('warming takes at least one frame, not %d' % frames)
        self.definition = definition
        self.options = tuple(name for name in options if isinstance(getattr(definition, name, None), bool))
        self.frames = frames
        self.ready = ready
        #: What each flipped option was, while the frames are drawn.
        self.held: dict[str, bool] = {}
        self.remaining = frames
        self.done = not self.options

    @property
    def flipped(self) -> bool:
        """Whether the options are flipped now."""
        return bool(self.held)

    def update(self, _step: float = 0.0) -> None:
        """One frame: flip the options on the first ready frame, put them back after ``frames`` frames."""
        if self.done:
            return
        if not self.held:
            if self.ready is not None and not self.ready():
                return
            for name in self.options:
                self.held[name] = getattr(self.definition, name)
                setattr(self.definition, name, not self.held[name])
            return
        self.remaining -= 1
        if self.remaining <= 0:
            self.restore()

    def attach(self, context: Any) -> Any:
        """Step the warming each frame of ``context``'s clock, and end the step when the warming is done; the :class:`~OpenGLContext.events.animations.Animated`."""
        running: list[Any] = []

        def step(dt: float) -> None:
            self.update(dt)
            if self.done:
                running[0].stop()

        running.append(context.animate(step))
        return running[0]

    def restore(self) -> None:
        """Put every flipped option back as it was and end the warming; nothing where none is flipped."""
        for name, was in self.held.items():
            setattr(self.definition, name, was)
        self.held.clear()
        self.done = True
