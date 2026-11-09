"""How much of a frame may go to making GL objects, so a world arriving does not stop the frame it arrives in.

A tile of a streamed world is a few dozen meshes and a few dozen images, and the first frame that draws it makes
every GL buffer and texture for them: tens of milliseconds, in one frame. With a budget, a frame makes objects until
the time it has spent doing so reaches the budget and then leaves the shapes whose objects are not yet made out of
the frame. They are drawn in a later frame, so a tile that arrives appears over a few frames and none of them is long.
At least one object is made in every frame that needs one, so every shape is drawn eventually.

``ContextDefinition.uploadMilliseconds`` (env: ``OPENGLCONTEXT_UPLOAD_MS``) is the budget; 0, the default, has no
limit. A tile that arrives over several frames is drawn with holes until its objects are made, which shows geometry
beneath it, so a budget suits a world that draws nothing it hides under.
"""
from __future__ import annotations

from time import perf_counter
from typing import Any, Optional

__all__ = ['DEFAULT_MILLISECONDS', 'UploadBudget']

#: Milliseconds a frame spends making GL objects before it leaves the rest for the next; 0 for no limit.
DEFAULT_MILLISECONDS = 0.0


class UploadBudget:
    """The time a frame has spent making GL objects, against the time it may spend"""

    def __init__(self, milliseconds: float = DEFAULT_MILLISECONDS) -> None:
        self.milliseconds = milliseconds
        self.spent = 0.0
        #: Shapes left out of a frame for want of time, counted over the life of the pass.
        self.deferred = 0

    def begin_frame(self, milliseconds: Optional[float] = None) -> None:
        """Start a frame's account"""
        if milliseconds is not None:
            self.milliseconds = milliseconds
        self.spent = 0.0

    @property
    def over(self) -> bool:
        """Whether this frame has spent what it may; never where there is no limit"""
        return self.milliseconds > 0.0 and self.spent * 1000.0 >= self.milliseconds

    def start(self) -> float:
        """The time to give to :meth:`charge` when the work is done"""
        return perf_counter()

    def charge(self, started: float) -> None:
        """Count the time since ``started`` as spent"""
        self.spent += perf_counter() - started


def needs_objects(shape: Any, mode: Any) -> bool:
    """Whether drawing ``shape`` would make a GL object that does not exist yet

    The geometry's, where it says so (``needsGPU``), and the images of its material.
    """
    geometry = getattr(shape, 'geometry', None)
    needs = getattr(geometry, 'needsGPU', None)
    if needs is not None and needs(mode):
        return True
    appearance = getattr(shape, 'appearance', None)
    material = getattr(appearance, 'material', None)
    textures = list((getattr(material, 'textures', None) or {}).values())
    textures.append(getattr(appearance, 'texture', None))
    cache = mode.cache
    for texture in textures:
        if texture is not None and getattr(texture, 'image', None) is not None and not cache.getData(texture):
            return True
    return False
