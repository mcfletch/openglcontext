"""Camera-driven traversal of a runtime tileset.

Each frame `select_tiles` walks the bounding-volume hierarchy, converting geometric
error to screen-space error against the camera, and returns the tiles to render plus
the tiles to keep resident. Streaming is what these two sets *decide*: the want set
drives loads, and residency evicts anything no longer wanted.

Refinement follows the 3D Tiles rule: a tile refines when its screen-space error
exceeds the pixel threshold and it has children. REPLACE refinement hides the parent
(children stand in for it); ADD keeps the parent and layers children on top. The want
set is the render set unioned with a deeper selection at a lower (prefetch) threshold,
so finer tiles the camera is approaching load before they are strictly needed while
the coarse ancestor stays resident as a fallback.
"""
from collections.abc import Callable
from typing import TYPE_CHECKING, Optional

import numpy as np

from OpenGLContext.loaders.tiles3d.screenspaceerror import (
    screen_space_error,
    should_refine,
)

if TYPE_CHECKING:
    from OpenGLContext.loaders.tiles3d.tileset import RuntimeTile, RuntimeTileset


class SelectionResult:
    """Outcome of one traversal.

    `render` is the draw list and `want` the keep-resident set. `fallbacks` are
    the coarser tiles the wanted ones stand in for until they arrive: worth
    loading when there is room, and the first to go when there is not.
    """

    def __init__(
        self, render: "list[RuntimeTile]", want: "list[RuntimeTile]",
        fallbacks: "Optional[list[RuntimeTile]]" = None,
    ) -> None:
        self.render = render
        self.want = want
        self.fallbacks: "list[RuntimeTile]" = [] if fallbacks is None else fallbacks


def _select(
    tile: "RuntimeTile",
    camera: np.ndarray,
    viewport_height: float,
    fovy: float,
    max_sse: float,
    visible: "Optional[Callable[[RuntimeTile], bool]]",
    out: "list[RuntimeTile]",
    hysteresis: float,
    refined_state: "Optional[dict[RuntimeTile, bool]]",
) -> None:
    if visible is not None and not visible(tile):
        return
    distance = tile.bounding_volume.distance_to(camera)
    sse = screen_space_error(tile.geometric_error, distance, viewport_height, fovy)
    if tile.children:
        # Sticky refinement: a tile already refined last frame keeps refining until
        # its error drops below a lower band, so LOD does not flicker at the threshold.
        threshold = max_sse
        if (refined_state is not None and hysteresis > 0.0
                and refined_state.get(tile)):
            threshold = max_sse * (1.0 - hysteresis)
        refine = should_refine(sse, threshold)
        if refined_state is not None:
            refined_state[tile] = refine
    else:
        refine = False
    if not refine:
        if tile.has_content:
            out.append(tile)
        return
    if tile.refine == "ADD" and tile.has_content:
        out.append(tile)
    for child in tile.children:
        _select(child, camera, viewport_height, fovy, max_sse, visible, out,
                hysteresis, refined_state)


def select_tiles(
    tileset: "RuntimeTileset",
    camera: np.ndarray,
    viewport_height: float,
    fovy: float,
    max_sse: float,
    prefetch_factor: float = 1.0,
    visible: "Optional[Callable[[RuntimeTile], bool]]" = None,
    hysteresis: float = 0.0,
    refined_state: "Optional[dict[RuntimeTile, bool]]" = None,
    fallbacks: bool = False,
    surround: float = 0.0,
) -> SelectionResult:
    """Select render and want sets for `tileset` from `camera`.

    `prefetch_factor` >= 1 lowers the effective threshold for the want set
    (`max_sse / prefetch_factor`), so a factor above 1 speculatively pulls in finer
    tiles than are currently rendered. `visible`, if given, is a predicate used to
    prune whole subtrees (frustum culling). `hysteresis` (0..1) with a persistent
    `refined_state` dict, keyed by tile, makes refinement sticky across frames to
    prevent LOD flicker; only the render traversal updates that state (the prefetch
    pass does not).

    `surround`, in metres, keeps the tiles within that distance of the camera in the
    want set whether or not `visible` accepts them, so what lies beside or behind
    the camera is already loaded when it turns.

    `fallbacks` lists the content of every ancestor of a wanted tile that is
    not itself wanted, nearest first. A tile whose bounds hold the camera always
    refines, so its own content is never in the render set; loaded all the same,
    it is what the runtime draws while the finer tiles beneath it arrive.
    """
    render: "list[RuntimeTile]" = []
    _select(tileset.root, camera, viewport_height, fovy, max_sse, visible, render,
            hysteresis, refined_state)
    want = list(render)
    if prefetch_factor > 1.0 or surround > 0.0:
        around = visible
        if visible is not None and surround > 0.0:
            def around(tile: "RuntimeTile") -> bool:
                return (visible(tile)
                        or tile.bounding_volume.distance_to(camera) <= surround)
        deep: "list[RuntimeTile]" = []
        _select(tileset.root, camera, viewport_height, fovy,
                max_sse / max(prefetch_factor, 1.0), around, deep, 0.0, None)
        seen = set(render)
        want.extend(t for t in deep if t not in seen)
    return SelectionResult(render=render, want=want,
                           fallbacks=_fallbacks(want) if fallbacks else [])


def _fallbacks(wanted: "list[RuntimeTile]") -> "list[RuntimeTile]":
    """The ancestors of `wanted` that have content and are not wanted already."""
    seen = set(wanted)
    found: "list[RuntimeTile]" = []
    for tile in wanted:
        for ancestor in tile.ancestors():
            if ancestor in seen:
                break
            seen.add(ancestor)
            if ancestor.has_content:
                found.append(ancestor)
    return found
