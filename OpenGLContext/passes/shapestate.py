"""What a shape is drawn with, worked out once and kept until something it was made from changes

A frame asks the same questions of every shape: which batch it joins, which
sort key it has, whether it draws at all, where its geometry is placed from.
The answers follow from the shape, its geometry, its appearance and the nodes
those hold, so they are kept on the shape's holder in vrml's cache and read
back while nothing has set a field of any of them. A still scene's frame
makes no new answer; an edit makes one for the shape it touched.

The passes of every backend read this, and none of it names a graphics API.
A backend keeps what is its own (a WebGPU pass its uniform block bytes, a GL
pass its program variant) on a holder of its own, with :func:`watch` naming
the same fields.

What the answers also depend on and no field says is global: the quality and
lighting choices, which shapes are mirrors, what deforms a set of coordinates.
Each of those calls :func:`environment_changed` when it moves, and every held
state is made again on its next read.
"""
from __future__ import annotations

import collections
import functools
import threading
import weakref
from collections.abc import Callable, Hashable
from typing import Any, Optional

from pydispatch import dispatcher
from vrml import cache, protofunctions

__all__ = ('BY_VIEW', 'ShapeState', 'STATE_KEY', 'all_columnar', 'all_shapes', 'changed_since', 'neutral', 'derived', 'walk_effects', 'environment_changed', 'environment_stamp', 'generation', 'has_state', 'holder', 'sorts_by_state', 'state_of', 'stateful',
           'touched', 'watch', 'PLAIN_SORT_KEY')

#: The key a shape's state is held under in vrml's cache.
STATE_KEY = 'shape.state'

#: Moved by :func:`environment_changed`; a state made under another value is made again.
_environment = 0
#: Moved when any held state is cleared and when the environment changes: equal
#: values at two moments mean no answer a state holds has changed between them.
#: Moved only through :func:`_moved`, after the change it counts has been made.
_changes = 0
_lock = threading.Lock()
#: How many of the latest changes :func:`changed_since` can name.
RECENT_CHANGES = 4096
#: The latest changes, each as its count and a weak reference to the shape whose state it was, or None
#: where the change names no shape.
_recent: collections.deque[tuple[int, Optional[weakref.ref[Any]]]] = collections.deque(maxlen=RECENT_CHANGES)


def _moved(shape: Optional[weakref.ref[Any]] = None) -> None:
    """Count a change that has been made, to the state of ``shape`` (a weak reference) where it is one shape's

    A reader takes the generation before it reads what a state holds, so a change counted before it is
    made can be read as the state's last answer under the new number. The count is under a lock because
    a loader thread and the render thread both move it, and ``+=`` on an integer is not one step on every build of Python.
    """
    global _changes
    with _lock:
        _changes += 1
        _recent.append((_changes, shape))


def environment_changed() -> None:
    """Make every shape's state again on its next read

    For what the answers depend on and no field of a node says: the quality and
    lighting choices, the set of mirrors, the coordinates something deforms.
    """
    global _environment
    _environment += 1
    _moved()


def environment_stamp() -> int:
    """A count that moves when :func:`environment_changed` is called; what a held answer was made under is compared with it"""
    return _environment


def generation() -> int:
    """A count that moves whenever a held state or a bounding volume may answer differently from before

    A grouping or a walk made at one value is the same grouping or walk at that value again.
    """
    return _changes


def changed_since(count: int) -> Optional[set[Any]]:
    """The shapes whose states moved :func:`generation` on from ``count``; None where something else did

    None too where the latest :data:`RECENT_CHANGES` changes do not reach back to ``count``. A reader holding
    answers made at ``count`` makes again those of the shapes this names, and every one where it answers None.
    A shape collected since is not named, since nothing holds an answer for it.
    """
    with _lock:
        if _changes == count:
            return set()
        if not _recent or _recent[0][0] > count + 1:
            return None
        named = []
        for at, ref in reversed(_recent):
            if at <= count:
                break
            named.append(ref)
    found: set[Any] = set()
    for ref in named:
        if ref is None:
            return None
        shape = ref()
        if shape is not None:
            found.add(shape)
    return found


class _Holder(cache.CacheHolder):
    """A holder that moves :func:`generation` as it is cleared or dropped

    A shape's state names its shape in the change (:func:`changed_since`); any other holder is a change that names none.
    """

    def _named(self) -> Optional[weakref.ref[Any]]:
        return self.client if self.key == STATE_KEY else None

    def clear(self, signal: Any = None, sender: Any = None) -> None:
        super().clear(signal, sender)
        _moved(self._named())

    def __call__(self, signal: Any = None, sender: Any = None) -> Optional[int]:
        dropped = super().__call__(signal, sender)
        _moved(self._named())
        return dropped


def touched(signal: Any = None, sender: Any = None) -> None:  # noqa: ARG001 a pydispatch receiver
    """Move :func:`generation`: something a held table was read from has changed with no field set

    A bounding volume's field, or a component written into a material's colour in place.
    """
    _moved()


def holder(client: Any, data: Any, key: Hashable) -> cache.CacheHolder:
    """A holder in vrml's cache for ``client`` that moves :func:`generation` as it is cleared

    For a value a table is read against, such as a shape's bounding volume,
    so that a table made at one generation is the same at that generation again.
    """
    return _Holder(client, data, key, cache.CACHE)


def watch(holder: cache.CacheHolder, node: Any) -> None:
    """Clear ``holder`` when any field of ``node``, or of a node its fields hold, is set

    One connection for each node reached, to every signal that node sends, in
    place of three for each field. A field whose name starts with a space is
    storage a node keeps for itself (its root scene), not something a scene
    sets, and is not followed.
    """
    reached: set[int] = set()
    todo = [node]
    while todo:
        each = todo.pop()
        if each is None or id(each) in reached:
            continue
        reached.add(id(each))
        stood = protofunctions.stands_for(each)
        if stood is not each:
            todo.append(stood)
        holder.depend_signal(dispatcher.Any, each)
        for field in protofunctions.getFields(each):
            if field.nodes and field.name[0] != ' ':
                value = getattr(each, field.name, None)
                if isinstance(value, (list, tuple)):
                    todo.extend(held for held in value if hasattr(held, 'PROTO'))
                elif hasattr(value, 'PROTO'):
                    todo.append(value)


class ShapeState:
    """The answers about one shape that hold until a field it was made from is set

    ``by_view`` says whether, where there is no ``sort_fixed``, the sort key is made from the
    shape's fields and the view alone, with no texture a pass has uploaded in it.

    ``batch`` holds a pass's answer to which instanced group the shape joins
    (:meth:`batched`); ``sort_fixed`` is the shape's whole sort key when
    nothing about the frame enters it, else None; ``drawing`` says whether the
    shape puts anything on screen, and ``origin`` is the point its geometry is
    drawn from (the geometry's ``meshOrigin()``), None for the node's own
    coordinates. ``transmissive`` says whether the appearance's material
    transmits light, which the transmission pass draws, and ``scatters``
    whether it scatters light beneath its surface, and ``casts`` whether the
    shape is drawn into the shadow maps.
    """

    __slots__ = ('batch', 'by_view', 'casts', 'drawing', 'environment', 'origin', 'probes', 'scatters', 'sort_fixed',
                 'transmissive')

    def __init__(self, shape: Any) -> None:
        self.environment = _environment
        self.batch: dict[Hashable, tuple[Any, bool]] = {}
        #: ``(ask, answer)`` pairs asked on every read: what a field does not say (an image loading).
        self.probes: list[tuple[Callable[[], Any], Any]] = []
        geometry = shape.geometry
        appearance = shape.appearance
        self.drawing = bool(_standing(geometry))
        self.origin: Any = None
        self.sort_fixed: Optional[tuple[Any, ...]] = None
        if self.drawing:
            placing = getattr(shape, 'meshOrigin', None)
            self.origin = placing() if placing is not None else None
        self._probe(geometry, appearance)
        self.sort_fixed = _fixed_sort_key(geometry, appearance)
        self.by_view = self.sort_fixed is None and _sorts_by_view(appearance)
        material = getattr(appearance, 'material', None)
        self.transmissive = material is not None and getattr(material, 'transmission', 0.0) > 0.0
        self.scatters = material is not None and _scatters(material)
        self.casts = _casts(shape)

    def _probe(self, geometry: Any, appearance: Any) -> None:
        """Ask again what no field says: a prototype instance's file being read, an image arriving

        An EXTERNPROTO instance stands for no node until its file is read, which
        sets none of its fields; an appearance whose alpha mode is ``AUTO``
        blends when its base texture has an alpha channel, which a texture
        has once its image loads.
        """
        for held in (geometry, appearance):
            if held is not None and _is_prototype(held):
                self.probes.append((functools.partial(_stands, held), _stands(held)))
        standing = _standing(appearance)
        if standing is not None and _alpha_follows_texture(standing):
            self.probes.append((functools.partial(_alpha_mode, standing), _alpha_mode(standing)))

    def batched(self, kind: Hashable, shape: Any, compute: Callable[[Any], tuple[Any, bool]]) -> tuple[Any, bool]:
        """The ``(key, instanceable)`` ``compute`` answers for ``shape``, kept under ``kind``

        ``kind`` names what the answer depends on beyond the shape: the pass
        that asks, and the batching rule it asks under.
        """
        found = self.batch.get(kind)
        if found is None:
            found = self.batch[kind] = compute(shape)
        return found

    def current(self) -> bool:
        """Whether every probe still answers as it did"""
        return all(ask() == answer for ask, answer in self.probes)


def _is_prototype(node: Any) -> bool:
    from vrml import node as vrmlnode  # noqa: PLC0415 kept with its use
    return isinstance(node, vrmlnode.PrototypedNode)


def _stands(value: Any) -> bool:
    """Whether the prototype instance ``value`` stands for a node"""
    return bool(_standing(value))


def _standing(value: Any) -> Any:
    """``value``, or None where it is a prototype instance that stands for no node"""
    if value is not None and _is_prototype(value) and protofunctions.stands_for(value) is value:
        return None
    return value


def _casts(shape: Any) -> bool:
    from OpenGLContext.passes.shadowmath import casts_shadow_afresh  # noqa: PLC0415 shadowmath reads this module
    return casts_shadow_afresh(shape)


def _scatters(material: Any) -> bool:
    from OpenGLContext.passes.scatter import has_volume_scatter  # noqa: PLC0415 as above
    return has_volume_scatter(material)


def _alpha_mode(appearance: Any) -> str:
    from OpenGLContext.scenegraph.physicalmaterial import appearance_alpha  # noqa: PLC0415 the scenegraph imports the passes' modules
    return appearance_alpha(appearance)[0]


def _alpha_follows_texture(appearance: Any) -> bool:
    """Whether the alpha mode of ``appearance`` is read from a texture's image"""
    from OpenGLContext.scenegraph.physicalmaterial import ChannelMaterial  # noqa: PLC0415 as above

    if str(getattr(appearance, 'alphaMode', 'AUTO') or 'AUTO') != 'AUTO':
        return False
    material = getattr(appearance, 'material', None)
    return bool(getattr(appearance, 'texture', None)) or (
        isinstance(material, ChannelMaterial) and material.texture('baseColor') is not None)


def _fixed_sort_key(geometry: Any, appearance: Any) -> Optional[tuple[Any, ...]]:
    """The sort key of a shape no frame changes: opaque and drawing no texture of its own, else None

    :meth:`OpenGLContext.scenegraph.shape.Shape.sortKey` reads the texture a
    pass has uploaded and, for a blended shape, its distance, so only a
    shape whose appearance is the ordinary one and whose key has neither
    has a key that is the same every frame.
    """
    from OpenGLContext.scenegraph.appearance import Appearance  # noqa: PLC0415 the scenegraph imports the passes' modules
    from OpenGLContext.scenegraph.texturelayers import drawn_singly  # noqa: PLC0415 as above

    appearance = _standing(appearance)
    if appearance:
        appearance = protofunctions.stands_for(appearance)
        if type(appearance).sortKey is not Appearance.sortKey:
            return None
        if _alpha_mode(appearance) == 'BLEND' or appearance.blendMode:
            return None
        if appearance.texture and not drawn_singly(appearance.texture):
            return None
    if getattr(geometry, 'softEdges', False):
        return None
    return PLAIN_SORT_KEY


def _sorts_by_view(appearance: Any) -> bool:
    """Whether the sort key of a shape with ``appearance`` is its fields' and the view's alone

    The conditions of :func:`_fixed_sort_key` that read a texture a pass has uploaded, or an appearance that
    makes the key itself, are the ones that leave it to the frame.
    """
    from OpenGLContext.scenegraph.appearance import Appearance  # noqa: PLC0415 the scenegraph imports the passes' modules
    from OpenGLContext.scenegraph.texturelayers import drawn_singly  # noqa: PLC0415 as above

    appearance = _standing(appearance)
    if appearance:
        appearance = protofunctions.stands_for(appearance)
        if type(appearance).sortKey is not Appearance.sortKey:
            return False
        if appearance.texture and not drawn_singly(appearance.texture):
            return False
    return True


#: What a walk holds for a shape whose sort key is made from its fields and the view alone: a record set
#: of such shapes is the same one while the view is.
BY_VIEW: Any = object()

#: The sort key of every opaque shape that draws no texture of its own: the one object, so a run of
#: records is known to be in order by a comparison of identities. Its lists are the type the keys of
#: other shapes hold in those places, which a comparison of two keys needs, and are never changed.
PLAIN_SORT_KEY: tuple[Any, ...] = (False, [], 0.0, [], None)

_STATEFUL: dict[type, bool] = {}
_HAS_STATE: dict[type, bool] = {}
_NEUTRAL: dict[type, bool] = {}


def has_state(node: Any) -> bool:
    """Whether ``node`` is a shape, which has a state to read"""
    kind = type(node)
    found = _HAS_STATE.get(kind)
    if found is None:
        from OpenGLContext.scenegraph.shape import Shape  # noqa: PLC0415 the scenegraph imports this module
        found = _HAS_STATE[kind] = issubclass(kind, Shape)
    return found


def neutral(node: Any) -> bool:
    """Whether ``node`` is no shape and has no appearance or geometry to be drawn with

    A grid, a splat cloud and a volume are drawn by the pass and have no material, so nothing the pass
    orders, batches, blends or lets through light by is in them: they join the first group of every
    order, are never batched and transmit and scatter nothing. A class that declares an ``appearance``
    or a ``geometry`` is not neutral, whatever it is derived from.

    The walk of the scene keeps a neutral node's entry while its volume is the one it had, as it keeps a
    shape's, so a node that answers a new volume object for each frame is walked again each frame. A node
    whose sort key never changes names it as ``fixedSortKey``; the records of a scene that has only such
    keys are kept for the frames that follow.
    """
    kind = type(node)
    found = _NEUTRAL.get(kind)
    if found is None:
        found = _NEUTRAL[kind] = not has_state(node) and not hasattr(kind, 'appearance') and not hasattr(kind, 'geometry')
    return found


def all_columnar(records: Any) -> bool:
    """Whether every record of ``records`` has a shape for its node, or a neutral node

    What a stage that reads the walk's columns asks: a shape's answers are held by its state and those of
    a neutral node are the same for every neutral node. Held with the records as :func:`all_shapes` is.
    """
    derive = getattr(records, 'derive', None)
    if derive is None:
        return False
    walked = getattr(records, 'walked', None)
    if walked is not None and walked.derive('columnar', lambda: all(has_state(node) or neutral(node) for node in walked.nodes)):
        return True
    found: bool = derive('columnar', lambda: all(has_state(record[5]) or neutral(record[5]) for record in records))
    return found


def all_shapes(records: Any) -> bool:
    """Whether every record of ``records`` has a shape for its node, whose answers a state holds

    Held with the records where they are a :class:`~OpenGLContext.passes._flat.RenderSet`: that
    answer is the one a stage may read ``derive()`` against. A walk of nothing but shapes answers for
    every set of records made from it.
    """
    derive = getattr(records, 'derive', None)
    if derive is None:
        return False
    walked = getattr(records, 'walked', None)
    if walked is not None and walked.derive('shapes', lambda: all(has_state(node) for node in walked.nodes)):
        return True
    found: bool = derive('shapes', lambda: all(has_state(record[5]) for record in records))
    return found


def walk_effects(walked: Any) -> tuple[bool, bool, bool]:
    """Whether any shape of a walk's table transmits light, and whether any scatters it, as ``(shapes, transmits, scatters)``

    ``shapes`` is whether every node of the table is a shape or a neutral node, which transmits and scatters
    nothing; where it is not, the other two are True, since a node that is not a shape has no state to say.
    Held with the table as a column of each (:meth:`~OpenGLContext.passes._flat.GatheredPaths.column`), which
    a change of one shape's state makes again for that shape alone.
    """
    if not walked.derive('columnar', lambda: all(has_state(node) or neutral(node) for node in walked.nodes)):
        return False, True, True
    transmits = walked.column('transmissive', lambda node: has_state(node) and state_of(node).transmissive)
    scatters = walked.column('scatters', lambda node: has_state(node) and state_of(node).scatters)
    return True, bool(transmits.any()), bool(scatters.any())


def derived(records: Any, key: Hashable, make: Callable[[], Any], neutral_nodes: bool = True) -> Any:
    """What ``make()`` answers from ``records``, kept with them while they are held and all shapes

    The answer to ``key`` for a :class:`~OpenGLContext.passes._flat.RenderSet` of shapes is worked
    out once for as long as that set is the one answered; any other list of records is worked out each time.
    Neutral nodes (:func:`neutral`) are among the shapes unless ``neutral_nodes`` is False, which an
    answer that reads a field of them each time it is asked says.
    """
    if all_columnar(records) if neutral_nodes else all_shapes(records):
        return records.derive(key, make)
    return make()


def stateful(node: Any) -> bool:
    """Whether the state of ``node`` says whether it draws and where its geometry is placed from

    A shape that settles either for itself, as a particle system or an
    instanced shape does, from more than its fields, is asked directly.
    """
    kind = type(node)
    found = _STATEFUL.get(kind)
    if found is None:
        from OpenGLContext.scenegraph.shape import Shape  # noqa: PLC0415 the scenegraph imports this module
        found = _STATEFUL[kind] = (issubclass(kind, Shape) and kind.drawsNothing is Shape.drawsNothing
                                   and kind.meshOrigin is Shape.meshOrigin)
    return found


_SORTS_BY_STATE: dict[type, bool] = {}


def sorts_by_state(node: Any) -> bool:
    """Whether the sort key of ``node`` is its state's ``sort_fixed`` where that is not None

    True of a shape that answers :meth:`~OpenGLContext.scenegraph.shape.Shape.sortKey` as
    ``Shape`` does and has no declared set of placements to ask the frustum about.
    """
    kind = type(node)
    found = _SORTS_BY_STATE.get(kind)
    if found is None:
        from OpenGLContext.scenegraph.shape import Shape  # noqa: PLC0415 the scenegraph imports this module
        found = _SORTS_BY_STATE[kind] = (issubclass(kind, Shape) and kind.sortKey is Shape.sortKey
                                         and not hasattr(kind, 'visiblePlacements'))
    return found


def state_of(shape: Any) -> ShapeState:
    """The state of ``shape``: the one held while no field it was made from has been set"""
    held = cache.CACHE.getData(shape, STATE_KEY)
    if held is not None and held.environment == _environment and (not held.probes or held.current()):
        return held       # type: ignore[no-any-return] # a holder's data is untyped
    made = ShapeState(shape)
    holder = _Holder(shape, made, STATE_KEY, cache.CACHE)
    watch(holder, shape)
    # A probe that answered differently from what was held is the state's own change.
    _moved(weakref.ref(shape))
    return made
