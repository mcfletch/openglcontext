"""Places the ``LayoutLayer``, ``LayoutGroup`` and ``ScreenGroup`` nodes of a device frame"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Optional

from OpenGLContext.multiview import layers
from OpenGLContext.passes.device.frameparts import Part, PartCamera
from OpenGLContext.scenegraph import layout
from vrml.x3d import nodes as x3dnodes

__all__ = ['place']


def place(placed: Sequence[Any], parts: Optional[Sequence[Part]], cameras: Callable[[], Sequence[PartCamera]],
          window: tuple[int, int]) -> None:
    """Place the nodes the paths ``placed`` lead to, each for the camera and rectangle of the part that draws it.

    A frame of one part (``parts`` None) places them all for the context's camera and the whole target.  ``cameras``
    answers the cameras of ``parts``, asked only where there is a node to place.
    """
    if not placed:
        return
    if parts is None:
        (only,) = cameras()
        whole = layout.LayoutEye(only.model_view, only.projection, (int(window[0]), int(window[1])))
        layout.place_layouts(placed, lambda path: whole)
        return
    eyes = [layout.LayoutEye(each.model_view, each.projection, (int(part.rect[2]), int(part.rect[3])))
            for part, each in zip(parts, cameras(), strict=True)]

    def eye_of(path: Any) -> Any:
        node = path[-1]
        chain = layers.clip_chain(path)
        if isinstance(node, x3dnodes.LayoutGroup) and isinstance(node.viewport, x3dnodes.X3DViewportNode):
            chain = chain + (node.viewport,)
        wanted = node if isinstance(node, x3dnodes.X3DLayerNode) else layers.layer_of(path)
        index = layers.part_of([part.layer for part in parts if part.layer is not None], wanted, chain)
        if index is None:
            return next((eye for eye, part in zip(eyes, parts) if part.navigated),
                        eyes[0]) if parts[0].layer is None else None
        return eyes[index]

    layout.place_layouts(placed, eye_of)
