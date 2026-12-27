"""Frames drawn with options in the other state, so that the key that switches them draws no first frame of its own

A pass builds what an option needs on the first frame that draws with the option: the pipelines of the rasterised shadows when traced shadows
go off, the structures of traced reflections when they come on, the caster bounds of every shape.  A toggle that is pressed after the scene
has been drawn for minutes costs that first frame as a stall of 50 to 150 ms.  :class:`OptionWarmup` sets options of a context definition to
their other state for a few frames, once the scene has loaded, and sets them back; the toggle's first use then finds what it needs built.

The object holds no graphics state and takes the frame as its step.  :meth:`OptionWarmup.attach` runs it from a context's animation
list and takes it off the list when the options are back::

    OptionWarmup(context.contextDefinition, (('shadowing.method', ('rays', 'maps')), 'water.traced'),
                 ready=lambda: not context.shapesPreparing()).attach(context)
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Optional

__all__ = ['OptionWarmup']


class OptionWarmup:
    """Draws ``frames`` frames with each of ``options`` of ``definition`` in its other state, then puts each back as it was.

    ``ready`` is asked on every :meth:`update` until it answers true, which is when the flipped frames begin; a scene that is still
    loading draws nothing the options would build.  An option is the name of a boolean field, ``group.field`` for one of a settings node,
    which is negated; or ``(name, (first, second))`` for a field of choices, the two states its toggle moves between: the field is set
    to ``second`` where it holds ``first``, and to ``first`` otherwise.  A name the definition does not have, or a lone name whose field
    is not a boolean, is left alone.
    """

    def __init__(self, definition: Any, options: Sequence[str | tuple[str, tuple[str, str]]], frames: int = 2,
                 ready: Optional[Callable[[], bool]] = None) -> None:
        if frames < 1:
            raise ValueError('warming takes at least one frame, not %d' % frames)
        self.definition = definition
        #: ``(node, field, pair)`` for each option the definition has; ``pair`` is None for a boolean.
        self._targets: dict[str, tuple[Any, str, Optional[tuple[str, str]]]] = {}
        for option in options:
            name, pair = (option, None) if isinstance(option, str) else option
            group, dot, leaf = name.rpartition('.')
            node = getattr(definition, group, None) if dot else definition
            value = getattr(node, leaf, None)
            if isinstance(value, bool) if pair is None else value is not None:
                self._targets[name] = (node, leaf, pair)
        self.options = tuple(self._targets)
        self.frames = frames
        self.ready = ready
        #: What each flipped option was, while the frames are drawn.
        self.held: dict[str, Any] = {}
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
            for name, (node, leaf, pair) in self._targets.items():
                was = self.held[name] = getattr(node, leaf)
                setattr(node, leaf, not was if pair is None else pair[1] if was == pair[0] else pair[0])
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
            node, leaf, _pair = self._targets[name]
            setattr(node, leaf, was)
        self.held.clear()
        self.done = True
