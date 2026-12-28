// The words at the start of a light grid's buffer (passes/device/raylightgrid.py writes them), before the cells' masks.
#ifndef OGLC_LIGHT_GRID
#define OGLC_LIGHT_GRID

// The corner of the grid in eye space, three floats.
static const uint GRID_ORIGIN = 0u;
// The words of a cell's mask, one for each 32 lights; 0 where the view has no grid.
static const uint GRID_WORDS = 3u;
// One over the size of a cell along each axis, three floats.
static const uint GRID_SCALE = 4u;
// The lights of the view, and the index of its first in the light buffer.
static const uint GRID_COUNT = 7u;
static const uint GRID_DIMS = 8u;
static const uint GRID_FIRST = 11u;
// The masks start here, a cell after another along x, then y, then z.
static const uint GRID_HEADER = 12u;

#endif
