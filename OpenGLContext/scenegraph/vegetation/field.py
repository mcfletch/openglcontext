"""A forest as one node: geometry near the camera, cards beyond it.

A quarter of a million trees is not a quarter of a million objects in a
scenegraph. It is a table of positions, one instanced draw per species for the
cards that stand for the far field, and one more for the real geometry within a
few tens of metres -- with both sets re-chosen from the table whenever the camera
moves far enough to change them.

:class:`VegetationField` owns that. Give it the table and a
:class:`TreeSpecies` per kind of tree, call :meth:`update` with where the camera
is and which way it is looking, and it keeps
:class:`~OpenGLContext.scenegraph.vegetation.nearmesh.InstancedMeshLOD` and the
per-species
:class:`~OpenGLContext.scenegraph.vegetation.billboards.InstancedBillboards`
fed. The two rungs cross-fade in their own shaders over a window they share, so
a tree turns from a card into branches without a step.

Selection is skipped while the camera is nearly still, because re-choosing from
a table of a quarter of a million every frame is most of what a forest would
otherwise cost.
"""
from __future__ import annotations

import functools
import math
from concurrent.futures import Future, ThreadPoolExecutor
import posixpath
from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np
from vrml import field
from vrml.node import Node

from OpenGLContext.loaders.documentvalues import DocumentValues, JSONObject, require_text
from OpenGLContext.scenegraph.group import Group
from OpenGLContext.scenegraph.varied import Varied
from OpenGLContext.scenegraph.vegetation.billboards import InstancedBillboards
from OpenGLContext.scenegraph.vegetation.patches import PlantPatches
from OpenGLContext.scenegraph.vegetation.nearmesh import InstancedMeshLOD

__all__ = ['TreeSpecies', 'VegetationField', 'NEAR_RADIUS', 'FAR_RADIUS',
           'CONE_DEGREES']

#: How far from the camera trees are drawn as real geometry, in metres. Past it
#: they are cards; the two rungs cross-fade over the window their shaders share
#: (see :mod:`OpenGLContext.scenegraph.vegetation.base`), so the radius has to
#: sit outside that window rather than inside it.
NEAR_RADIUS = 90.0

#: How far cards are drawn, in metres. Far enough to cover a world of a few
#: kilometres from anywhere in it: a radius shorter than the view leaves a
#: bare ring around the forest, and the boundary of a disc seen at a shallow
#: angle reads as a ruled line across the landscape rather than as distance.
#: What is past it should be past the haze as well.
FAR_RADIUS = 3600.0

#: The half-angle of the cone the cards are chosen in, in degrees. Comfortably
#: wider than a frustum -- a 45-degree vertical field on a wide screen spreads
#: about 36 degrees to each side -- so the edge of the cone is never inside the
#: edge of the view, and a turn of the head does not arrive before the trees do.
CONE_DEGREES = 72.0

#: How close the camera has to be to where it last chose from before the choice
#: is made again, in metres, and how far the facing may turn first, as a cosine.
#: A camera holding still costs nothing; one crawling costs nothing extra.
SETTLED_METRES = 8.0
SETTLED_COSINE = 0.995

#: Cards nearer than this are drawn whichever way the camera looks: one just off
#: the edge of the view is one turn of the head away, and a card that arrives
#: after the turn reads as a tree growing.
ALWAYS_DRAWN = 140.0

#: How far outside the view a card is still submitted when the choice is made
#: against the frustum: a fixed part in metres and a part that grows with how
#: far away the card is.
#:
#: A frustum plane meets the ground in a straight line, so a card set cut
#: exactly at the view has a ruled edge across the forest the moment anything
#: disagrees about where the view is -- a streamer's own matrix against the
#: renderer's, a frame of latency, a turn of the head. The growing part is what
#: makes the slack an *angle* rather than a distance: at a kilometre out, a
#: degree is eighteen metres, and a fixed ninety would be five degrees there and
#: a whole hemisphere close up.
VIEW_MARGIN = 60.0
VIEW_SPREAD = 0.25

#: The alpha above which a pixel of a card's picture counts as the tree.
CARD_OPAQUE = 100

#: The array keys a species' parts are stored under, when it does not say.
SOLID_KEYS = ('oP', 'oN', 'oU', 'oI')
FOLIAGE_KEYS = ('bP', 'bN', 'bU', 'bI')


class TreeSpecies(Varied, Node):
    """One kind of tree: what it is drawn from, near and far.

    ``mesh`` is a ``.npz`` holding the geometry as named arrays. A tree is drawn
    in two parts, because they are lit and blended differently: the ``solid``
    part is the trunk and branches, opaque and textured with
    ``solidTexture``; the ``foliage`` part is the alpha-masked cards the leaves
    or needles are on, textured with ``foliageTexture``. Each is named by the
    four keys its positions, normals, texture coordinates and indices are stored
    under.

    ``impostor`` is the single card the tree becomes at a distance, and
    ``cardWidth`` how wide that card is as a fraction of its height.

    Paths are used as given, so a species can name files anywhere;
    :meth:`beside` resolves a set of them against one directory, which is how a
    baked world's own trees are found. The field names are the keys a baked
    world's JSON uses (:meth:`to_json`).
    """

    PROTO = 'TreeSpecies'

    name = field.newField('name', 'SFString', 1, '')
    mesh = field.newField('mesh', 'SFString', 1, '')
    solidTexture = field.newField('solidTexture', 'SFString', 1, '')
    foliageTexture = field.newField('foliageTexture', 'SFString', 1, '')
    impostor = field.newField('impostor', 'SFString', 1, '')
    solid = field.newField('solid', 'MFString', 1, list(SOLID_KEYS))
    foliage = field.newField('foliage', 'MFString', 1, list(FOLIAGE_KEYS))
    cardWidth = field.newField('cardWidth', 'SFFloat', 1, 0.55)

    def __repr__(self) -> str:
        return 'TreeSpecies(%s)' % (self.name,)

    def fitted_card_width(self) -> float:
        """The ``cardWidth`` at which the card shows the tree as wide as its mesh does.

        The mesh's width is that of the middle 98% of its foliage vertices, measured across
        both horizontal axes and as a fraction of the mesh's height; the card draws the tree
        across as much of its picture as the picture's opaque pixels take. Where a card's
        picture was made from a tree of other proportions than the mesh, ``cardWidth`` as
        given leaves the tree narrower or wider the moment the two cross-fade, and this is the
        width that does not. Reads the mesh and the impostor from disk.
        """
        from PIL import Image
        with np.load(self.mesh) as arrays:
            leaves = arrays[self.foliage[0]]
            height = float(np.ptp(np.concatenate([arrays[self.solid[0]][:, 1], leaves[:, 1]])))
        across = [float(np.ptp(np.percentile(leaves[:, axis], (1.0, 99.0)))) for axis in (0, 2)]
        with Image.open(self.impostor) as image:
            opaque = np.asarray(image.convert('RGBA'))[..., 3] > CARD_OPAQUE
        columns = np.flatnonzero(opaque.any(axis=0))
        drawn = (columns[-1] - columns[0] + 1) / opaque.shape[1] if len(columns) else 1.0
        return float(np.clip(sum(across) / 2.0 / height / drawn, 0.2, 2.0))

    def near_entry(self) -> dict:
        """This species as :class:`InstancedMeshLOD` wants to be told it."""
        return {'npz': self.mesh,
                'o_keys': tuple(self.solid), 'o_tex': self.solidTexture,
                'b_keys': tuple(self.foliage), 'b_tex': self.foliageTexture}

    def beside(self, directory: str) -> 'TreeSpecies':
        """A copy of this species with its files joined to ``directory``.

        posixpath, not os.path: this joins a reference rather than opening a
        file, and forward slashes are a path on every platform and a URL too.
        The names are used as the species gives them, so this is for species
        the application itself chose. Species read out of a document go
        through :meth:`located` with the document's containment.
        """
        return self.located(lambda name: posixpath.join(directory, name))

    def located(self, where: Callable[[str], str]) -> 'TreeSpecies':
        """A copy of this species with each file it names replaced by ``where(name)``.

        An empty name stays empty. ``where`` raising refuses the species.
        """
        return self.varied(**{name: where(value) if value else value
                              for name, value in (
                                  ('mesh', self.mesh),
                                  ('solidTexture', self.solidTexture),
                                  ('foliageTexture', self.foliageTexture),
                                  ('impostor', self.impostor))})

    def to_json(self) -> dict:
        """This species as a baked world carries it."""
        return {'name': self.name, 'mesh': self.mesh,
                'solidTexture': self.solidTexture,
                'foliageTexture': self.foliageTexture,
                'impostor': self.impostor,
                'solid': list(self.solid), 'foliage': list(self.foliage),
                'cardWidth': self.cardWidth}

    @classmethod
    def from_json(cls, record: JSONObject,
                  values: Optional[DocumentValues] = None) -> 'TreeSpecies':
        """A species read back out of a baked world.

        The files it names are required, and one missing is a
        :class:`~OpenGLContext.loaders.documentvalues.DocumentError`; a key
        list or card width that cannot be read is reported through ``values``
        and is the default.
        """
        values = values if values is not None else DocumentValues()
        named = {key: require_text(record.get(key), 'tree species %s' % (key,))
                 for key in ('name', 'mesh', 'solidTexture', 'foliageTexture',
                             'impostor')}
        return cls(solid=values.texts(record.get('solid'), SOLID_KEYS,
                                      'tree species solid'),
                   foliage=values.texts(record.get('foliage'), FOLIAGE_KEYS,
                                        'tree species foliage'),
                   cardWidth=values.number(record.get('cardWidth'), 0.55,
                                           'tree species cardWidth'),
                   **named)


class VegetationField(Group):
    """Every tree in a world, drawn near as geometry and far as cards.

    ``species`` is a field holding the :class:`TreeSpecies` the forest is
    grown from, one per kind of tree, read when the field is built.

    ``positions``, ``yaws`` and ``heights`` are the whole forest -- (N,3) world
    positions of the trunk bases, yaw in radians, and height in metres, which is
    also the instance's scale. ``species_id`` says which kind each tree is, and
    defaults to dealing them round-robin.

    ``shade(x, z) -> sun`` says how much of the sun reaches each tree, in
    [0, 1] -- the terrain's own canopy shading, so a tree in the middle of a
    stand is not lit like one on the edge of it.

    ``near_radius`` is how far real geometry reaches and ``far_radius`` how far
    the cards do. ``cone_degrees`` is the half-angle of the cone the cards are
    chosen in: submitting every card in a four-kilometre forest every frame is
    most of what a forest costs, and what is behind the camera is not seen.
    The trees drawn as geometry (``near_radius``) cast shadows into the sun's shadow
    maps, ``shadows`` false leaves them out; the cards cast none.

    ``background`` true chooses each new set on a worker thread, so that a large
    forest does not hold up the frame that asks for it: the last set stays drawn
    and the next one is shown by the first :meth:`update` after it is ready. The
    first set, and the one after :meth:`replant` or :meth:`lit_by`, are chosen
    at once. A capture that has to come out the same twice leaves it false.
    """

    species = field.newField('species', 'MFNode', 1, list)

    def __init__(self, positions: Any, yaws: Any, heights: Any,
                 species: Sequence[TreeSpecies],
                 species_id: Any = None,
                 shade: Any = None,
                 near_radius: float = NEAR_RADIUS,
                 far_radius: float = FAR_RADIUS,
                 cone_degrees: float = CONE_DEGREES,
                 shadows: bool = True,
                 background: bool = False,
                 **named: Any) -> None:
        super().__init__(**named)
        if not species:
            raise ValueError("a vegetation field needs at least one species")
        self.species = list(species)
        self.positions, self.yaws, self.heights, self.species_id = self._table(
            positions, yaws, heights, species_id)
        #: How much of the sun reaches each tree, or None for full sun.
        self.shades: Optional[np.ndarray] = None
        self.near_radius = float(near_radius)
        self.far_radius = max(float(far_radius), float(near_radius))
        self.cone_cosine = math.cos(math.radians(float(cone_degrees)))
        #: Whether a new set is chosen on a worker thread.
        self.background = bool(background)
        self._choosing: Optional[Future[Any]] = None
        #: Whether the card nodes hold every tree, for the GPU to choose from.
        self._whole = False
        #: How many times the forest has been re-chosen from, which is the cost
        #: a caller is watching when it wonders what a field is spending.
        self.selections = 0
        self._chosen_at: Optional[np.ndarray] = None
        self._chosen_facing: Optional[np.ndarray] = None
        self._chosen_planes: Optional[np.ndarray] = None

        self.near = InstancedMeshLOD(
            self.positions, self.yaws, self.heights,
            [entry.near_entry() for entry in self.species],
            species_id=self.species_id)
        #: One card node per species that has had trees, and the tables each chooses from.
        #: A species with none would be an instanced draw of nothing.
        self.impostors: list[InstancedBillboards] = []
        self._cards: dict[int, InstancedBillboards] = {}
        self._card_tables: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, PlantPatches]] = {}
        self._tabulate_cards()
        self.children = ([_drawn(self.near, casts=bool(shadows))]
                         + [_drawn(node) for node in self.impostors])
        if shade is not None:
            self.lit_by(shade)

    def _table(self, positions: Any, yaws: Any, heights: Any,
               species_id: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """The arrays of a table of trees, checked: one yaw, height and species for each tree,
        and each species one the forest has. ``species_id`` defaults to dealing them round-robin."""
        positions = np.asarray(positions, np.float32).reshape(-1, 3)
        yaws = np.asarray(yaws, np.float32).reshape(-1)
        heights = np.asarray(heights, np.float32).reshape(-1)
        count = len(positions)
        if not count == len(yaws) == len(heights):
            raise ValueError(
                "a forest of %d trees needs %d yaws and %d heights, not %d and %d"
                % (count, count, count, len(yaws), len(heights)))
        if species_id is None:
            species_id = np.arange(count) % len(self.species)
        kinds = np.asarray(species_id, int).reshape(-1)
        if len(kinds) != count or (count and (kinds.min() < 0 or kinds.max() >= len(self.species))):
            raise ValueError(
                "a forest of %d trees needs a species for each, from the %d it has"
                % (count, len(self.species)))
        return positions, yaws, heights, kinds

    def _tabulate_cards(self) -> list[InstancedBillboards]:
        """Work out which trees each species' cards are chosen from, making a card node for a
        species that has trees and has had none; returns the nodes made."""
        made = []
        self._card_tables = {}
        for index, entry in enumerate(self.species):
            mine = np.flatnonzero(self.species_id == index)
            if not len(mine):
                continue
            if index not in self._cards:
                node = InstancedBillboards(
                    self.positions[mine], self.yaws[mine], self.heights[mine],
                    entry.impostor, width=entry.cardWidth, near_fade=True)
                self._cards[index] = node
                self.impostors.append(node)
                made.append(node)
            points = self.positions[mine]
            self._card_tables[index] = (points, self.yaws[mine], self.heights[mine], mine, PlantPatches(points))
        return made

    def replant(self, positions: Any, yaws: Any, heights: Any, species_id: Any = None,
                shade: Any = None) -> None:
        """Replace every tree with another table, keeping the models and textures.

        The arguments are those of the constructor. The nodes that draw the trees, and what
        they have made on the GPU, stay as they are; what is drawn is chosen from the new
        trees at the next :meth:`update`. A table that does not fit is refused and the forest
        is left as it was.
        """
        table = self._table(positions, yaws, heights, species_id)
        self._drop_choosing()
        self.positions, self.yaws, self.heights, self.species_id = table
        positions, yaws, heights = self.positions, self.yaws, self.heights
        self.shades = None
        near = self.near
        near.all_pos, near.all_yaw, near.all_scale = positions, yaws, heights
        near.all_sp, near.all_shade = self.species_id, None
        self._whole = False
        made = self._tabulate_cards()
        if made:
            self.children = list(self.children) + [_drawn(node) for node in made]
        self._chosen_at = None
        if shade is not None:
            self.lit_by(shade)

    def lit_by(self, shade: Any) -> None:
        """Say how much of the sun reaches each tree: ``shade(x, z) -> sun``.

        Separate from the constructor because the answer usually depends on the
        forest itself -- a terrain's canopy shading is worked out *from* these
        trunks -- so the field has to exist before it can be told.
        """
        self._drop_choosing()
        self.shades = np.asarray(
            shade(self.positions[:, 0], self.positions[:, 2]),
            np.float32).reshape(-1)
        self.near.all_shade = self.shades
        self._chosen_at = None
        self._whole = False

    @property
    def tree_count(self) -> int:
        """How many trees the forest holds."""
        return len(self.positions)

    def update(self, position: Any, facing: Any = None,
               view: Any = None) -> None:
        """Choose what each rung draws, for a camera here looking that way.

        ``view`` is the camera's view-projection matrix and is the best thing to
        give: the cards are then chosen against the frustum itself, widened by
        :data:`VIEW_MARGIN` so a turn of the head does not arrive before the
        trees do.

        ``facing`` is the direction the camera looks, and is the fallback when
        there is no matrix. It is a *cone*, which is the wrong shape for a
        frustum: a camera pitched down at a valley has the trees near it inside
        the cone and the ones along its own view outside, which draws a hard
        edge across the forest.

        With neither, the cards are chosen by distance alone -- what an
        orbiting or top-down view wants.
        """
        at = np.asarray(position, dtype='d').reshape(-1)[:3].copy()
        planes = _planes(view)
        way = (None if facing is None or planes is not None
               else _unit(np.asarray(facing, dtype='d').reshape(-1)[:3]))
        if self._choosing is not None:
            if not self._choosing.done():
                return
            chosen, self._choosing = self._choosing, None
            self._show(*chosen.result())
        self._stage_whole(at)
        if self._settled(at, way, planes):
            return
        first = self._chosen_at is None
        self.selections += 1
        self._chosen_at = at
        self._chosen_facing = way
        self._chosen_planes = planes
        if self.background and not first:
            self._choosing = _worker().submit(self._choose, at, way, planes)
        else:
            self._show(*self._choose(at, way, planes))

    def _stage_whole(self, at: np.ndarray) -> None:
        """Where the GPU culls every card layer, give each all of its trees once and move its disc to ``at``.

        A layer says who culls it once it has been drawn, so the first set is always chosen here.
        """
        whole = bool(self._cards) and all(node.culledOnGPU and node.cull for node in self._cards.values())
        if whole and not self._whole:
            for index in self._cards:
                self._cards[index].update_instances(*self._cards_of(index, None))
        elif self._whole and not whole:
            self._chosen_at = None
        self._whole = whole
        disc = (float(at[0]), float(at[2]), self.far_radius) if whole else None
        for node in self._cards.values():
            node.disc = disc

    def _cards_of(self, index: int, keep: Optional[np.ndarray]) -> tuple[Any, ...]:
        """The arrays of a species' trees: those at ``keep`` of its table, or all of them for None."""
        if index not in self._card_tables:
            return np.zeros((0, 3), np.float32), np.zeros(0, np.float32), np.zeros(0, np.float32), None
        points, yaws, heights, mine, _patches = self._card_tables[index]
        rows = slice(None) if keep is None else keep
        return points[rows], yaws[rows], heights[rows], None if self.shades is None else self.shades[mine[rows]]

    def wait(self) -> None:
        """Wait for a set being chosen on the worker; the next :meth:`update` shows it."""
        if self._choosing is not None:
            self._choosing.exception()

    def _drop_choosing(self) -> None:
        """Finish with the worker and discard what it chose, before the tables change."""
        self.wait()
        self._choosing = None

    def _choose(self, at: np.ndarray, way: Optional[np.ndarray], planes: Optional[np.ndarray]
                ) -> tuple[dict[int, np.ndarray], dict[int, tuple[Any, ...]]]:
        """The near set and each species' cards for a camera at ``at``; reads the tables and writes nothing."""
        near = self.near.compute_pending(float(at[0]), float(at[2]), radius=self.near_radius)
        cards: dict[int, tuple[Any, ...]] = {}
        for index in (() if self._whole else self._cards):
            table = self._card_tables.get(index)
            keep = None if table is None else self._cards_in_view(table[4], at, way, planes)
            cards[index] = self._cards_of(index, keep)
        return near, cards

    def _show(self, near: dict[int, np.ndarray], cards: dict[int, tuple[Any, ...]]) -> None:
        """Stage a set for the next draw, on the thread that draws."""
        self.near.stage(near)
        if self._whole:
            return
        for index, chosen in cards.items():
            self._cards[index].update_instances(*chosen)

    def _settled(self, at: np.ndarray, way: Optional[np.ndarray],
                 planes: Optional[np.ndarray]) -> bool:
        """Whether the camera has moved or turned enough to change the choice."""
        if self._chosen_at is None:
            return False
        if float(np.hypot(at[0] - self._chosen_at[0],
                          at[2] - self._chosen_at[2])) > SETTLED_METRES:
            return False
        if planes is not None or self._chosen_planes is not None:
            if planes is None or self._chosen_planes is None:
                return False
            # The plane normals are the view's own axes; if they have not
            # turned, neither has the camera.
            turned = np.einsum('ij,ij->i', planes[:, :3],
                               self._chosen_planes[:, :3])
            return bool(float(turned.min()) > SETTLED_COSINE)
        if way is None or self._chosen_facing is None:
            return way is None and self._chosen_facing is None
        return bool(float(way @ self._chosen_facing) > SETTLED_COSINE)

    def _cards_in_view(self, patches: PlantPatches, at: np.ndarray,
                       way: Optional[np.ndarray],
                       planes: Optional[np.ndarray]) -> np.ndarray:
        """Which rows of a species' cards are worth submitting this frame.

        Reach is measured in plan, because that is how far away a tree reads as
        being. What is *in view* is the frustum where there is one and a cone
        about the heading where there is not.
        """
        if planes is not None:
            return patches.in_view(at, self.far_radius, planes, VIEW_MARGIN, VIEW_SPREAD, ALWAYS_DRAWN)
        rows = patches.within(float(at[0]), float(at[2]), self.far_radius)
        if way is None or not float(np.abs(way).sum()):
            return rows
        points = patches.positions[rows]
        dx, dy, dz = points[:, 0] - at[0], points[:, 1] - at[1], points[:, 2] - at[2]
        flat = dx * dx + dz * dz
        ahead = dx * way[0] + dy * way[1] + dz * way[2]
        in_cone = (ahead > 0.0) & (ahead * ahead
                                   > self.cone_cosine ** 2 * (flat + dy * dy))
        found: np.ndarray = rows[in_cone | (flat <= ALWAYS_DRAWN ** 2)]
        return found


@functools.cache
def _worker() -> ThreadPoolExecutor:
    """The one thread every field chooses on."""
    return ThreadPoolExecutor(max_workers=1, thread_name_prefix='vegetation')


def _planes(view: Any) -> Optional[np.ndarray]:
    """The six inward-facing planes of a view-projection, or None for no view."""
    if view is None:
        return None
    from OpenGLContext.loaders.tiles3d.frustum import Frustum
    matrix = np.asarray(view, dtype='d')
    if matrix.shape != (4, 4):                   # pragma: no cover - defensive
        return None
    return np.asarray(Frustum.from_matrix(matrix).planes, dtype='d')


def _unit(direction: np.ndarray) -> np.ndarray:
    """A heading as a unit vector, or nothing at all if it has no length.

    A zero heading is not an error to raise: it means the caller does not know
    which way the camera looks, and every card within reach is then the right
    answer.
    """
    length = float(np.linalg.norm(direction))
    return direction / length if length > 1e-9 else np.zeros(3, dtype='d')


def _drawn(geometry: Any, casts: bool = False) -> Any:
    """A vegetation node wrapped so the scenegraph will render it.

    The instanced nodes drive their own program and need no material, but the
    pass reaches geometry through a Shape and would not otherwise see them. The
    shape casts no shadow unless ``casts``, which is for a node bounded by what it
    draws (the near trees): a bound wide enough for a forest would stretch every
    cascade of a sun's shadows over all of it.
    """
    from OpenGLContext.scenegraph.appearance import Appearance
    from OpenGLContext.scenegraph.material import Material
    from OpenGLContext.scenegraph.shape import Shape
    return Shape(geometry=geometry,
                 appearance=Appearance(material=Material()), castShadow=casts)
