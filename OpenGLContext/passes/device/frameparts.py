"""The parts of a device frame: each view, and each layer of an X3D layer stack, drawn into a rectangle through a
camera.

A frame is a list of :class:`Part`, bottom first.  A scene with no ``LayerSet``, no ``Viewport`` and one view that fills
the window is one part and :func:`frame_parts` answers None for it.  Otherwise each view of the context's
:class:`~OpenGLContext.multiview.views.ViewLayout` is the parts of its layer stack
(:func:`~OpenGLContext.multiview.layers.stack_parts`), each drawn through its layer's camera
(:class:`~OpenGLContext.multiview.layers.LayerCameras`) or its view's, and a part reads the lights, background, fog,
viewpoints and paths of its layer (:meth:`PartState.restrict`).  The same arrangement of the layers is the GL pass's
(:mod:`OpenGLContext.passes.layerpass`).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from contextlib import ExitStack
from typing import Any, NamedTuple, Optional

from OpenGLContext.multiview import layers
from OpenGLContext.multiview.views import Rect, covers, tile_of

__all__ = ['Part', 'PartCamera', 'PartState', 'area_of', 'camera_context', 'cameras', 'frame_parts', 'is_stacked']


class Part:
    """One rectangle of the target drawn through one camera.

    ``rect`` is ``(x, y, width, height)`` in window pixels from the bottom left.  ``layer`` is the
    :class:`~OpenGLContext.multiview.layers.LayerPart` it draws, None for a frame that is not a stack.  ``navigated``
    marks the part of its view that the camera navigation drives is drawn through, whose cameras, lights and shadows are
    the context's own; ``fitted`` the view the shadow cascades are fitted to.
    """

    def __init__(self, view: Any, camera: Any, rect: Rect, layer: Optional[layers.LayerPart] = None,
                 navigated: bool = True, fitted: bool = False) -> None:
        self.view = view
        self.camera = camera
        #: Whether the part is seen through the camera of its view (or the context's), as against a layer's own.
        self.driven = camera is not None
        self.rect = rect
        self.layer = layer
        self.navigated = navigated
        self.fitted = fitted
        #: Which of the frame's shapes this part draws, one flag a shape, for a layer stack; None for every shape.
        self.shape_mask: Any = None
        #: ``flipped`` for a drawing into a generated texture, whose first row is the bottom of the picture as GL's is,
        #: ``view`` otherwise.
        self.clip = 'view'
        #: The camera's matrices for this part, row-vector, set when the part is planned.
        self.model_view: Any = None
        self.projection: Any = None

    @property
    def node(self) -> Any:
        """The layer node the part draws, None for layer 0 and for a frame that is not a stack."""
        return None if self.layer is None else self.layer.plan.node

    def __repr__(self) -> str:
        return '<Part %r %s>' % (self.rect, 'layer %s' % (self.layer.plan.number,) if self.layer is not None
                                 else 'view')


def is_stacked(walked: Any) -> bool:
    """Whether the scene is drawn as a layer stack: it has a ``LayerSet``, or ``Viewport`` nodes or groups that clip
    their children.
    """
    from vrml.x3d import nodes as x3d  # noqa: PLC0415 kept with its use

    if walked.layer_sets or walked.viewports:
        return True
    return any(isinstance(getattr(path[-1], 'viewport', None), x3d.X3DViewportNode) for path in walked.placed)


class PartState:
    """What a frame's parts share between frames: the cameras of the layers navigation does not drive."""

    def __init__(self) -> None:
        self.cameras = layers.LayerCameras()

    def restrict(self, walked: Any, part: Part) -> Any:
        """``walked`` with the lights, backgrounds, fogs, viewpoints and the like of the layer ``part`` draws, and the
        image-based lights of every layer.

        A scene with no ``LayerSet`` has none to choose by, and the part reads every one of them.
        """
        if part.shape_mask is None and (part.layer is None or not walked.layer_sets):
            return walked
        node = part.node

        def of(items: Sequence[Any]) -> list[Any]:
            return [each for each in items if layers.layer_of(each[1] if isinstance(each, tuple) else each) is node]

        from OpenGLContext.passes.device.framescene import Walked  # noqa: PLC0415 framescene is imported by the pass

        found = Walked()
        found.shapes = walked.shapes if part.shape_mask is None else [
            each for each, kept in zip(walked.shapes, part.shape_mask) if kept]
        by_layer = bool(walked.layer_sets)
        found.lights = of(walked.lights) if by_layer else walked.lights
        found.backgrounds = of(walked.backgrounds) if by_layer else walked.backgrounds
        found.every_background = walked.every_background or walked.backgrounds
        found.fogs = of(walked.fogs) if by_layer else walked.fogs
        found.viewpoints = of(walked.viewpoints) if by_layer else walked.viewpoints
        found.navigations = of(walked.navigations) if by_layer else walked.navigations
        # One environment lights every layer of the frame.
        found.image_lights = walked.image_lights
        found.projectors = of(walked.projectors) if by_layer else walked.projectors
        found.layer_sets, found.viewports, found.placed = walked.layer_sets, walked.viewports, walked.placed
        found.billboards, found.local_fogs = walked.billboards, of(walked.local_fogs) if by_layer else walked.local_fogs
        found.clip_planes = of(walked.clip_planes) if by_layer else walked.clip_planes
        found.light_grids = of(walked.light_grids) if by_layer else walked.light_grids
        found.zones = of(walked.zones) if by_layer else walked.zones
        found.levelled = of(walked.levelled) if by_layer else walked.levelled
        found.ray_proxies = of(walked.ray_proxies) if by_layer else walked.ray_proxies
        found.layers = of(walked.layers) if by_layer else walked.layers
        return found


def frame_parts(context: Any, walked: Any, state: PartState, window: tuple[int, int]) -> Optional[list[Part]]:
    """The parts of this frame, bottom first, or None where it is one view of the whole window with no layers.

    Each view of the layout is placed in the window; a layer stack makes each view the parts of its layers, the layer
    that navigation drives (``activeLayer``) through the view's camera and the others through their own
    (:class:`~OpenGLContext.multiview.layers.LayerCameras`).  A view whose stack draws nothing is one part of no layer,
    which clears its rectangle.
    """
    getter = getattr(context, 'getViewLayout', None)
    layout = getter() if getter is not None else None
    stacked = is_stacked(walked)
    if layout is None and not stacked:
        return None
    width, height = window
    if layout is None:
        from OpenGLContext.multiview.views import ViewLayout  # noqa: PLC0415 kept with its use

        layout = ViewLayout.single()
    shown = layout.arrange(width, height) or layout.views[:1]
    views = [(view, view.camera if view.camera is not None else context.getViewPlatform(),
              view.rect if view.visible else (0, 0, width, height), view is layout.active) for view in shown]
    if not stacked and len(views) == 1 and covers([views[0][2]], width, height):
        view, camera, rect, _active = views[0]
        return None if view.camera is None else [Part(view, camera, rect, fitted=True)]
    if not stacked:
        return [Part(view, camera, rect, fitted=active) for view, camera, rect, active in views]
    parts: list[Part] = []
    if walked.layer_sets:
        layer_set = walked.layer_sets[0][-1]
        drawn = layers.drawn_layers(layer_set)
        number = layers.active_number(layer_set, drawn)
    else:
        drawn, number = [layers.LayerPlan(0, None)], 0
    navigated = [plan for plan in drawn if plan.number == number]
    table = layers.PathLayers([path for _shape, path in walked.shapes])
    for view, camera, rect, active in views:
        shown_layers = drawn if view.style.layers else navigated
        stack = layers.stack_parts(shown_layers, table, rect)
        if not stack:
            nothing = Part(view, camera, rect, layers.LayerPart(layers.LayerPlan(-1, object()), (), rect, True, True),
                           True, active)
            nothing.shape_mask = table.mask(nothing.node, ())
            parts.append(nothing)
            continue
        for part in stack:
            driven = part.plan.number == number
            made = Part(view, camera if driven else None, part.rect, part, driven and not part.chain, active and driven)
            made.shape_mask = table.mask(part.plan.node, part.chain)
            parts.append(made)
    return parts


def camera_context(part: Part, window: tuple[int, int]) -> ExitStack:
    """A block within which ``part``'s camera projects for the part's rectangle.

    A view drawn through the context's own camera, which the context keeps told the size of the window, projects for its
    tile (:func:`~OpenGLContext.multiview.views.tile_of`); a layer's camera for the part's rectangle
    (:func:`~OpenGLContext.multiview.layers.sized`).
    """
    stack = ExitStack()
    if part.camera is not None:
        stack.enter_context(tile_of(part.view, part.camera, window))
        if part.layer is not None:
            stack.enter_context(layers.sized(part.camera, part.rect[2:]))
    return stack


class PartCamera(NamedTuple):
    """The row-vector matrices a part of the frame is seen through; ``part`` is None for a frame that is one part."""

    part: Optional[Part]
    projection: Any
    model_view: Any


def cameras(parts: Optional[Iterable[Part]], window: tuple[int, int],
            matrices: Callable[[Any], tuple[Any, Any]]) -> list[PartCamera]:
    """The camera of each of ``parts``, or of the frame that is one part where that is None.

    ``matrices`` answers the projection and model-view of a camera, and of the context's own for None.
    """
    if parts is None:
        return [PartCamera(None, *matrices(None))]
    found = []
    for part in parts:
        with camera_context(part, window):
            found.append(PartCamera(part, *matrices(part.camera)))
    return found


def area_of(part: Part, target_height: int) -> tuple[int, int, int, int]:
    """The part's rectangle as a render pass takes an area: from the top left of a target ``target_height`` pixels tall.
    """
    x, y, width, height = part.rect
    return int(x), int(target_height - y - height), int(width), int(height)
