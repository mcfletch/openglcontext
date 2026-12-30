"""One view of a device pass's frame as the parts of the pass pass it between them: what is asked for, what the walk of
its shapes made, and what its text and shapes are compiled with."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import lightscope
from OpenGLContext.passes.device import frameparts
from OpenGLContext.passes.device.framedraws import (CasterBatch, Draw, Settled)
from OpenGLContext.passes.device import staticstore


def placed_at(matrix: Any, origin: Any) -> np.ndarray:
    """``matrix`` for a shape whose vertices are relative to ``origin``: the translation to it, then ``matrix``, in
    double precision."""
    move = np.identity(4)
    move[3, :3] = origin
    placed: np.ndarray = move @ np.asarray(matrix, dtype=np.float64)
    return placed


class TextMode:
    """What a Text node's compile and layout ask of the render pass: the context and the font providers' mode."""

    shader_mode = True

    def __init__(self, context: Any) -> None:
        self.context = context


@dataclasses.dataclass(frozen=True)
class ViewRequest:
    """One view the pass is asked to plan, and what its drawing is for."""

    #: The drawable size of the window, or of the target of a drawing that is not the window's.
    window: tuple[int, int]
    #: The NavigationInfo bound for the view, None where there is none.
    navigation: Any
    #: The part of a frame of several views or of layers; None for a frame of one part.
    part: Optional[frameparts.Part] = None
    #: Whether this is the window's one view, which is resolved over time, fogged, corrected in screen space and traced.
    main: bool = False
    #: Whether this is a drawing that is not the window's: a generated texture, a face of a probe or of a zone, a
    #: mirror.
    capturing: bool = False
    #: Whether the drawing is linear HDR whatever the window's is.
    capture_hdr: bool = False
    #: The luminance above which a light probe's capture keeps what glows.
    capture_glow: float = 0.0
    #: The view whose mirrors this one reads, None for the viewer's own.
    seen_in: Any = None
    #: The zone whose probe this view is a face of.
    zone_capturing: Any = None
    #: Whether shadow maps are planned for the view, and whether its surfaces read them.
    shadows: bool = True
    reads_shadows: bool = True


@dataclasses.dataclass(frozen=True)
class ShapeView:
    """What the draws of a view's shapes are made with: its camera and what of the frame's state reaches it."""

    request: ViewRequest
    #: The camera's model-view and its projection, the far plane not yet trimmed, and the size it draws at.
    camera: np.ndarray
    projection: np.ndarray
    size: tuple[int, int]
    #: ``'point'`` or ``'line'`` where the view draws corners or edges.
    wire: Optional[str]
    #: Which lights, and which environment light, each path is outside the scope of.
    scopes: lightscope.ScopeMasks
    environment_scope: lightscope.ScopeMasks
    #: The LocalFogs, ClipPlanes, light grid and zones of the draws; None where the view has none of them.
    sources: Optional[tuple[Any, Any, Any, bool]]
    #: The nodes whose shapes are hidden from the viewer's place.
    hidden: frozenset[Any]
    #: The planes of the camera's frustum.
    planes: np.ndarray
    #: Whether the view is drawn mirrored, as a face of a cube is.
    flip_winding: bool
    #: The layer of the environment probe a zone is given in this view.
    zone_layer: Callable[[Any], float]


@dataclasses.dataclass
class ViewShapes:
    """The draws of a view's shapes: those made for each, those of the static store and those of the crowds."""

    view: ShapeView
    draws: list[Draw] = dataclasses.field(default_factory=list)
    #: The layer nodes and the shapes whose geometry is one, with their paths.
    node_shapes: list[tuple[Any, Any, Any]] = dataclasses.field(default_factory=list)
    #: The entries of the static store the view draws, their multi-draws, their rows in the store's columns and the kept
    #: walk they were found by.
    stored: list[staticstore.Entry] = dataclasses.field(default_factory=list)
    stored_runs: list[Draw] = dataclasses.field(default_factory=list)
    stored_slots: np.ndarray = dataclasses.field(default_factory=lambda: np.zeros(0, dtype=np.int64))
    stored_snapshot: Optional[Settled] = None
    #: The instanced draws of the crowds, the batches that cast their shadows, their shapes and how many figures they
    #: are.
    crowd_draws: list[Draw] = dataclasses.field(default_factory=list)
    crowd_casters: list[CasterBatch] = dataclasses.field(default_factory=list)
    crowd_shapes: set[Any] = dataclasses.field(default_factory=set)
    crowd_used: int = 0
    #: The crowds made this walk from the shapes themselves, for
    #: :meth:`~OpenGLContext.passes.device.crowddraws.DeviceCrowds.record_crowds`.
    made_crowds: Optional[tuple] = None
    #: Whether everything drawn has bounds.
    bounded: bool = True
