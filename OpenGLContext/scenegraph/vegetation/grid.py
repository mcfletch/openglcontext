"""World-anchored jittered scatter for camera-following vegetation fields.

A grass field that follows the camera must not re-randomise when it recentres, or
every tuft visibly jumps ("pops"). :func:`world_grid_scatter` places instances on a
fixed world grid whose per-cell jitter, yaw and scale are a deterministic hash of
the integer cell index, so a given world location always yields the same tuft. As
the disc recentres on a walking camera, tufts stay put in the world; only those
crossing the far radius appear or disappear (handled by the billboard's distance
dissolve). Returns arrays ready for
:meth:`~OpenGLContext.scenegraph.vegetation.billboards.InstancedBillboards.update_instances`.
"""
import math
import threading
from collections.abc import Callable
from typing import Optional, Protocol, TypeVar, cast

import numpy as np


class Ground(Protocol):
    """What cover and trees are seated on: a height at ``(x, z)``.

    A :class:`~OpenGLContext.scenegraph.terrain.heightfield.HeightField` is one;
    so is any object that answers :meth:`sample`, such as land computed from a
    function with no edge.
    """

    def sample(self, x: "float | np.ndarray", z: "float | np.ndarray") -> np.ndarray: ...


# Independent per-stream seeds. Each derived value (jitter x/z, keep decision, yaw,
# scale) draws from its own integer hash so the streams are uncorrelated; distinct
# 32-bit constants give the avalanche mixer large Hamming differences to spread.
_SEED_JITTER_X = np.uint32(0x2545F491)
_SEED_JITTER_Z = np.uint32(0x9E3779B9)
_SEED_KEEP = np.uint32(0x85EBCA6B)
_SEED_YAW = np.uint32(0xC2B2AE35)
_SEED_SCALE = np.uint32(0x27D4EB2F)
_SEED_PATCH = np.uint32(0x165667B1)

_C_I = np.uint32(0x9E3779B1)
_C_J = np.uint32(0x85EBCA77)
_INV_24 = 1.0 / float(1 << 24)


#: The mixer takes a whole grid of cell indices or a single seed, and gives back
#: what it was given: one avalanche serves both.
_Mixable = TypeVar('_Mixable', np.ndarray, np.uint32)


def _mix32(h: _Mixable) -> _Mixable:
    """Finalize a uint32 array with the lowbias32 avalanche (murmur-style).

    Every input bit affects every output bit, so nearby cell indices and nearby
    stream seeds produce unrelated values.
    """
    h = h ^ (h >> np.uint32(16))
    h = h * np.uint32(0x7FEB352D)
    h = h ^ (h >> np.uint32(15))
    h = h * np.uint32(0x846CA68B)
    h = h ^ (h >> np.uint32(16))
    return cast('_Mixable', h)


def _salted(seed: np.uint32, salt: int) -> np.uint32:
    """``seed`` moved onto the stream ``salt`` names.

    Ground cover is several species at once and each wants its own grid, so the
    salt has to reach every stream: salting the cell index instead would move
    all of them together and leave two species standing in each other's places.
    The salt is avalanched before it is mixed in, so adjacent salts -- which is
    what a species index is -- give unrelated streams. Salt 0 is the seed
    itself, because ``_mix32(0)`` is 0, so a scatter with salt 0 is the
    unsalted one.
    """
    # Mixed as a one-element array: array arithmetic wraps silently, where
    # numpy's scalar arithmetic reports the wrap the hash is made of.
    mixed = _mix32(np.array([salt & 0xFFFFFFFF], np.uint32))[0]
    hashed: np.uint32 = np.uint32(seed ^ mixed)
    return hashed


def _cell_hash(I: np.ndarray, J: np.ndarray, seed: np.uint32) -> np.ndarray:
    """Uniform float in [0, 1) keyed on an integer cell index and a stream seed.

    Integer bit-mixing rather than ``sin()`` of a float index: the cell indices
    grow with world position, and ``sin`` of a large argument collapses to a few
    banded values far from the origin, which structures the jitter and keep set
    into visible stripes and gaps. An integer avalanche has no precision floor, so
    a cell at world coord 1e6 is as well-distributed as one at the origin. Indices
    wrap into uint32 (``astype``), so the same integer cell always maps to the same
    value regardless of the query origin — placement is world-anchored and pop-free.
    """
    a = I.astype(np.uint32)
    b = J.astype(np.uint32)
    h = (a * _C_I) ^ (b * _C_J) ^ seed
    h = _mix32(h)
    return (h >> np.uint32(8)).astype(np.float64) * _INV_24


def world_noise(x: np.ndarray, z: np.ndarray, metres: float,
                salt: int = 0) -> np.ndarray:
    """A smooth world-anchored field in [0, 1], one blob every ``metres``.

    The same integer hash the scatter is placed by, read on a coarser grid and
    interpolated between its corners -- so it is smooth, it repeats nothing, and
    it is anchored to the world rather than to whoever is looking at it. That
    last part is what makes it usable for *where a thing grows*: a bed of
    nettles worked out from this is in the same place every time you walk past
    it, and no two salts agree about where the beds are.

    Smoothstep between corners rather than a straight line, because a linear
    interpolation leaves a visible crease along every coarse cell edge, and a
    bed of plants with a straight edge reads as a planted border.
    """
    u = np.asarray(x, 'd') / float(metres)
    v = np.asarray(z, 'd') / float(metres)
    i = np.floor(u).astype(np.int64)
    j = np.floor(v).astype(np.int64)
    fx = u - i
    fz = v - j
    sx = fx * fx * (3.0 - 2.0 * fx)
    sz = fz * fz * (3.0 - 2.0 * fz)
    seed = _salted(_SEED_PATCH, salt)
    low = (_cell_hash(i, j, seed) * (1.0 - sx)
           + _cell_hash(i + 1, j, seed) * sx)
    high = (_cell_hash(i, j + 1, seed) * (1.0 - sx)
            + _cell_hash(i + 1, j + 1, seed) * sx)
    value: np.ndarray = low * (1.0 - sz) + high * sz
    return value


class Patches:
    """How a species gathers itself into beds, and what that costs the scatter.

    :attr:`weight` is a mask in [0, 1] -- 1 in the middle of a bed, 0 on the
    bare ground between -- and :attr:`thinning` is the fraction of the ground
    it keeps overall.

    The two go together because a mask can only ever *remove* plants: the keep
    test is a probability, so a bed cannot be made denser than the grid it is
    drawn on. A caller that wants density to keep meaning plants per square
    metre therefore scatters on a grid :attr:`thinning` times finer and lets
    the weight take the difference back out -- which is what
    :meth:`density_for` works out. Without it, every patchy species would
    quietly thin the whole world in proportion to how clumped it was.
    """

    def __init__(self, patchiness: float, metres: float, salt: int = 0) -> None:
        self.patchiness = float(np.clip(patchiness, 0.0, 1.0))
        self.metres = float(metres)
        self.salt = int(salt)
        # Raising the field to a power is what turns a gentle rise and fall
        # into distinct beds with bare ground between them.
        self.power = 1.0 + 7.0 * self.patchiness
        self.thinning = 1.0
        if self.patchiness > 0.0:
            # Smoothed between corners, so the field's average is not a uniform
            # distribution's and cannot be written down. It is measured once,
            # here, over ground wide enough to hold many beds.
            span = np.linspace(0.0, 48.0 * self.metres, 192)
            across, along = np.meshgrid(span, span)
            self.thinning = max(float(np.mean(self.weight(across, along))),
                                1e-6)

    def weight(self, x: np.ndarray, z: np.ndarray) -> np.ndarray:
        """How much of this species belongs here, in [0, 1].

        A blend between flat -- as likely here as anywhere -- and the field
        raised to its power, rather than the raised field alone. Blended,
        because the raised field on its own is *already* strongly varying at the
        gentlest setting, so a plant asked to be a little patchy would come out
        as patchy as one asked to be very: there would be no low end.
        """
        if self.patchiness <= 0.0:
            return np.ones(np.shape(np.asarray(x)), 'd')
        clumped = world_noise(x, z, self.metres, self.salt) ** self.power
        return cast('np.ndarray', (1.0 - self.patchiness) + self.patchiness * clumped)

    def density_for(self, density: float) -> float:
        """The grid density that leaves ``density`` standing after thinning."""
        return float(density) / self.thinning


def world_grid_scatter(cx: float, cz: float, radius: float, density: float,
                       height_field: Ground, scale_mul: float = 0.7,
                       jitter: float = 0.95,
                       mask: Optional[Callable[[np.ndarray, np.ndarray], np.ndarray]] = None,
                       salt: int = 0,
                       scale_range: "tuple[float, float]" = (0.5, 1.0),
                       ) -> "tuple[np.ndarray, np.ndarray, np.ndarray]":
    """Deterministic disc of instances around ``(cx, cz)`` on a world-anchored grid.

    :param cx, cz: disc centre (world XZ), typically the camera position.
    :param radius: disc radius in world units.
    :param density: instances per square world unit (grid spacing = 1/sqrt(density)).
    :param height_field: the :class:`Ground` instances are seated on, such as a :class:`HeightField`.
    :param scale_mul: multiplies the per-instance height scale.
    :param jitter: how far an instance may be displaced from its cell's centre, as a
        fraction of the cell. Above 1 an instance may land in a neighbour's ground,
        which is what breaks the lattice: at or below 1 no two instances can approach
        each other closely and the set reads as diagonals of evenly spaced tufts from
        a few tens of metres away. Clumps and gaps are what real cover looks like.
    :param mask: optional ``mask(px, pz) -> weight`` in [0, 1] (arrays in, array out),
        e.g. a terrain grass-layer weight. Each cell is kept with probability equal to
        its weight, decided by the cell's own deterministic hash — so grass thins where
        the weight falls and vanishes on non-grass ground, and the keep set is
        world-anchored (a cell's fate never changes as the disc recentres, no popping).
    :param scale_range: how far the per-instance scale spreads either side of
        ``scale_mul``, as multiples of it. A scatter of identical plants reads as a
        printed pattern, so each is scaled by its own cell's hash within this
        range. A range centred on 1 keeps the mean at ``scale_mul``, so a species
        that says it is 0.4 m tall averages 0.4 m; the default spreads from half
        to full size.
    :param salt: which grid this is. Ground cover is several species at once, each at
        its own density; a salt of its own gives each one an independent
        world-anchored grid, so no two species stand in the same places and each keeps
        the pop-free property separately. Any integer; 0 is the unsalted grid.
    :returns: ``(positions Nx3 float32, yaws N float32, scales N float32)``,
        empty where ``density`` is 0 or less.
    """
    if not density > 0.0:
        return _no_instances()
    s = 1.0 / math.sqrt(density)
    # A cell outside the disc can still place its instance inside it, by up to
    # half a cell of jitter, so the sweep is widened by that much.
    reach = radius + s * max(jitter, 1.0) / 2.0
    return _scatter_cells(
        int(math.floor((cx - reach) / s)), int(math.ceil((cx + reach) / s)),
        int(math.floor((cz - reach) / s)), int(math.ceil((cz + reach) / s)),
        s, height_field, scale_mul, jitter, mask, salt, scale_range,
        disc=(cx, cz, radius))


def _no_instances() -> "tuple[np.ndarray, np.ndarray, np.ndarray]":
    """The scatter of nothing: positions, yaws and scales, all empty."""
    return (np.zeros((0, 3), np.float32), np.zeros(0, np.float32),
            np.zeros(0, np.float32))


def _scatter_cells(i0: int, i1: int, j0: int, j1: int, s: float,
                   height_field: Ground, scale_mul: float, jitter: float,
                   mask: Optional[Callable[[np.ndarray, np.ndarray], np.ndarray]],
                   salt: int, scale_range: "tuple[float, float]",
                   disc: "Optional[tuple[float, float, float]]" = None,
                   ) -> "tuple[np.ndarray, np.ndarray, np.ndarray]":
    """The instances of the cells ``i0..i1`` by ``j0..j1``, each ``s`` wide.

    With ``disc``, ``(cx, cz, radius)``, only those landing inside it. The
    disc is tested before the mask and the ground are read, since those are
    the costly part and most of a disc's square is outside it.
    """
    Igrid, Jgrid = np.meshgrid(np.arange(i0, i1 + 1, dtype=np.int64),
                               np.arange(j0, j1 + 1, dtype=np.int64))
    I = Igrid.ravel()
    J = Jgrid.ravel()

    def hsh(seed: np.uint32) -> np.ndarray:   # deterministic per-cell [0,1)
        return _cell_hash(I, J, _salted(seed, salt))
    fx = hsh(_SEED_JITTER_X)
    fz = hsh(_SEED_JITTER_Z)
    px = I * s + (fx - 0.5) * s * jitter
    pz = J * s + (fz - 0.5) * s * jitter
    if disc is not None:
        cx, cz, radius = disc
        keep = ((px - cx) ** 2 + (pz - cz) ** 2) < radius * radius
    else:
        keep = np.ones(len(px), bool)
    if mask is not None:
        w = np.clip(np.asarray(mask(px, pz), float), 0.0, 1.0)
        keep &= w > hsh(_SEED_KEEP)     # per-cell hash: keep with prob = weight
    px = px[keep]
    pz = pz[keep]
    pos = np.stack([px, height_field.sample(px, pz), pz], 1).astype(np.float32)
    yaw = (hsh(_SEED_YAW)[keep] * 2.0 * math.pi).astype(np.float32)
    low, high = scale_range
    sca = ((low + (high - low) * hsh(_SEED_SCALE)[keep])
           * scale_mul).astype(np.float32)
    return pos, yaw, sca


#: How wide a block of :class:`ScatterBlocks` is, in metres: whole cells, and
#: never fewer than :data:`BLOCK_CELLS_LEAST` of them along a side. Wide enough
#: that the fixed cost of scattering a block is small beside its plants.
BLOCK_METRES = 32.0
BLOCK_CELLS_LEAST = 16


def _spatially(parts: tuple) -> tuple:
    """A block's per-instance arrays, positions first, in Morton order of the positions."""
    if len(parts[0]) < 2:
        return parts
    # Imported here: the passes package imports the scenegraph.
    from OpenGLContext.passes.instancing import morton_order
    order = np.asarray(morton_order(parts[0]))
    return tuple(part[order] for part in parts)


class ScatterBlocks:
    """:func:`world_grid_scatter` kept by the block, so each place is scattered once.

    The world's grid is cut into square blocks of whole cells, about
    ``metres`` wide (:data:`BLOCK_METRES` by default); a caller asking for
    wide discs asks for wide blocks, so a disc is a few dozen of them. :meth:`disc` answers the scatter of a disc from the blocks it
    reaches, scattering a block the first time it is reached and keeping it,
    so a camera moving over the ground pays for the ground it newly reaches
    and nothing it has already passed over. The answer is the same set of
    instances :func:`world_grid_scatter` gives for that disc, in block order
    rather than row order.

    ``finish(points, yaws, scales)`` runs on each block as it is made and
    returns the per-instance arrays to keep, positions first: whatever a
    caller works out per instance from where it stands -- how much sun
    reaches it -- is worked out once with the rest. A block keeps its plants in
    Morton order of their places, so a disc's plants lie in memory in compact
    runs, which is what lets a draw stream only those in view
    (:class:`~OpenGLContext.scenegraph.vegetation.viewcull.CulledRows`).

    A block further than :attr:`keep` disc radii from the centre of the last
    disc asked for is let go, so what is held follows the camera rather than
    growing with everywhere it has been. :meth:`clear` lets go of everything,
    which is what a caller does when its mask or ground change.

    A ``density`` of 0 or less holds no plants: every disc is empty.

    A thread making discs and a thread making blocks ahead of them (:meth:`warm`) may
    share one. A block is scattered outside the lock, so a thread waits only for a block
    that another thread is scattering at that moment, and two threads asking for one make it
    once.
    """

    #: How far out, in radii of the last disc, a block is kept.
    keep = 2.0

    def __init__(self, density: float, height_field: Ground,
                 scale_mul: float = 0.7, jitter: float = 0.95,
                 mask: Optional[Callable[[np.ndarray, np.ndarray], np.ndarray]] = None,
                 salt: int = 0,
                 scale_range: "tuple[float, float]" = (0.5, 1.0),
                 finish: Optional[Callable[..., tuple]] = None,
                 metres: float = BLOCK_METRES) -> None:
        self.density = float(density)
        # With no density there are no cells; one block of one cell stands
        # for the whole world and holds nothing.
        self.cell = (1.0 / math.sqrt(self.density) if self.density > 0.0
                     else math.inf)
        #: How many cells along a side a block holds, and how wide that is.
        self.cells = max(BLOCK_CELLS_LEAST, int(round(float(metres) / self.cell)))
        self.span = self.cells * self.cell
        self.height_field = height_field
        self.scale_mul = scale_mul
        self.jitter = jitter
        self.mask = mask
        self.salt = salt
        self.scale_range = scale_range
        self.finish = finish
        #: How many blocks have been scattered, over the whole life of this.
        self.built = 0
        self._blocks: "dict[tuple[int, int], tuple]" = {}
        #: The blocks being scattered now, each with the event its scatterer sets when done.
        self._making: "dict[tuple[int, int], threading.Event]" = {}
        #: How many times the blocks have been cleared.
        self._generation = 0
        self._lock = threading.RLock()

    def __len__(self) -> int:
        return len(self._blocks)

    def clear(self) -> None:
        """Let go of every block, so each is scattered again when next reached."""
        with self._lock:
            self._blocks.clear()
            self._generation += 1

    def _block(self, bi: int, bj: int) -> tuple:
        """The block ``(bi, bj)``, scattered by this call unless it is kept or another thread
        is scattering it, which is waited for.

        A block is scattered outside the lock, so a thread reading blocks that are kept never
        waits on one being made, and two threads asking for the same block make it once.
        """
        key = (bi, bj)
        while True:
            found = self._blocks.get(key)
            if found is not None:
                return found
            with self._lock:
                found = self._blocks.get(key)
                if found is not None:
                    return found
                making = self._making.get(key)
                if making is None:
                    making = self._making[key] = threading.Event()
                    generation = self._generation
                    break
            making.wait()
        made: Optional[tuple] = None
        try:
            i0, j0 = bi * self.cells, bj * self.cells
            scattered = _scatter_cells(
                i0, i0 + self.cells - 1, j0, j0 + self.cells - 1, self.cell,
                self.height_field, self.scale_mul, self.jitter, self.mask,
                self.salt, self.scale_range)
            if self.finish is not None:
                scattered = tuple(self.finish(*scattered))
            made = _spatially(scattered)
        finally:
            # The block is held before a thread that waits for it looks again.
            with self._lock:
                if made is not None:
                    # A block made while the blocks were cleared is for the mask and ground they had.
                    if generation == self._generation:
                        self._blocks[key] = made
                    self.built += 1
                del self._making[key]
                making.set()
        return made

    def _reaching(self, cx: float, cz: float, radius: float) -> "list[tuple[int, int]]":
        """The blocks a disc of ``radius`` about ``(cx, cz)`` touches."""
        span = self.span
        # A cell's instance lands up to half a cell of jitter from the cell.
        reach = radius + self.cell * max(self.jitter, 1.0) / 2.0
        return [(bi, bj)
                for bj in range(int(math.floor((cz - reach) / span)),
                                int(math.floor((cz + reach) / span)) + 1)
                for bi in range(int(math.floor((cx - reach) / span)),
                                int(math.floor((cx + reach) / span)) + 1)]

    def warm(self, cx: float, cz: float, radius: float) -> int:
        """Scatter the blocks a disc here would need, and make no disc; the number made.

        A later :meth:`disc` over the same ground is only put together. A block is let go
        again by the first disc made far enough from it, as any other.
        """
        if not self.density > 0.0:
            return 0
        before = self.built
        for bi, bj in self._reaching(cx, cz, radius):
            self._block(bi, bj)
        return self.built - before

    def disc(self, cx: float, cz: float, radius: float) -> tuple:
        """The instances within ``radius`` of ``(cx, cz)``, as the scatter gives them."""
        if not self.density > 0.0:
            found = _no_instances()
            return tuple(self.finish(*found)) if self.finish is not None else found
        span = self.span
        wanted = [self._block(bi, bj) for bi, bj in self._reaching(cx, cz, radius)]
        self._forget(cx, cz, radius, span)
        joined = [np.concatenate(parts) for parts in zip(*wanted, strict=True)]
        points = joined[0]
        inside = ((points[:, 0] - cx) ** 2 + (points[:, 2] - cz) ** 2
                  < radius * radius)
        return tuple(part[inside] for part in joined)

    def _forget(self, cx: float, cz: float, radius: float, span: float) -> None:
        far = self.keep * radius + span
        with self._lock:
            for bi, bj in list(self._blocks):
                x = (bi + 0.5) * span
                z = (bj + 0.5) * span
                if abs(x - cx) > far or abs(z - cz) > far:
                    del self._blocks[(bi, bj)]
