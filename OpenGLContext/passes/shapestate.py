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
from vrml.vrml97 import nodetypes
from vrml.weaklist import WeakRefs

__all__ = ('BY_VIEW', 'depend_on_field', 'ShapeState', 'STATE_KEY', 'all_columnar', 'all_shapes', 'changed_since',
           'neutral', 'derived', 'walk_effects', 'environment_changed', 'environment_stamp', 'generation', 'has_state',
           'holder', 'sorts_by_state', 'state_of', 'stateful',
           'touched', 'volume_is_read', 'watch', 'watch_signal', 'NodeWatch', 'node_watch', 'WATCH_KEY', 'Look',
           'LOOK_KEY', 'look_of', 'PLAIN_SORT_KEY')

#: The key a shape's state is held under in vrml's cache.
STATE_KEY = 'shape.state'

#: The key a node's bounding volume is held under in vrml's cache (:mod:`OpenGLContext.scenegraph.boundingvolume`).
VOLUME_KEY = 'boundingVolume'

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

    A reader takes the generation before it reads what a state holds, so a change counted before it is made can be read
    as the state's last answer under the new number. The count is under a lock because a loader thread and the render
    thread both move it, and ``+=`` on an integer is not one step on every build of Python.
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
    """A count that moves when :func:`environment_changed` is called; what a held answer was made under is compared with
    it
    """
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

    def _counts(self) -> bool:
        """Whether clearing this holder is a change to what a table is made from; a node's volume is that where
        :func:`volume_is_read` says so
        """
        if self.key != VOLUME_KEY:
            return True
        node = self.client()
        return node is None or volume_is_read(node)

    def depend(self, node: Any, field: Any = None) -> None:
        """Depend on ``field`` of ``node`` through the node's one connection (:class:`NodeWatch`), in place of three of
        its own
        """
        if field is None:
            super().depend(node, None)
            return
        depend_on_field(self, node, field)

    def clear(self, signal: Any = None, sender: Any = None) -> None:
        super().clear(signal, sender)
        if self._counts():
            _moved(self._named())

    def __call__(self, signal: Any = None, sender: Any = None) -> Optional[int]:
        dropped = super().__call__(signal, sender)
        if self._counts():
            _moved(self._named())
        return dropped


def volume_is_read(node: Any) -> bool:
    """Whether a table of a frame is made from the bounding volume of ``node``

    The walk and the batches are made from the volumes of the shapes. The volume of a grouping node follows the matrices
    and children below it, and nothing a frame holds is read from it, so an animated Transform leaves every table as it
    was: the walk finds the shapes under it moved through their own matrices.
    """
    return not isinstance(node, nodetypes.Grouping) or isinstance(node, nodetypes.Rendering)


def depend_on_field(holder: Any, node: Any, field: Any) -> None:
    """Clear ``holder`` when ``field`` of ``node``, a field or its name, is set, deleted or routed to, through the
    node's one connection (:class:`NodeWatch`)

    A holder that depends on a node's every field, or on the fields of many nodes that many holders share, connects the
    dispatcher once for each node and not three times for each field of each holder.
    """
    if isinstance(field, bytes):
        field = field.decode('utf-8')
    if isinstance(field, str):
        try:
            field = protofunctions.getField(node, field)
        except AttributeError:
            stood = protofunctions.stands_for(node)
            if stood is node:
                raise
            node, field = stood, protofunctions.getField(stood, field)
    watching = node_watch(node)
    for signal in ('set', 'del', 'route'):
        watching.subscribe(holder, (signal, field))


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


#: The key a node's watch is held under in vrml's cache.
WATCH_KEY = 'shape.watch'

#: Held while a watch is made, settled or fired, which a loader thread and the render thread both do.
_watching = threading.RLock()


class NodeWatch(cache.CacheHolder):
    """What is watching one node: the holders to clear when a field of it, or of a node it holds, is set

    A node has one watch however many holders depend on it. It is connected once to every signal the node
    sends. A holder that depends on the node and the nodes below it is added to ``holders`` (:meth:`add`), and
    one that depends on one signal of the node to ``signalled`` (:meth:`subscribe`), so a tile of
    shapes that share an appearance, its material and its textures connects those nodes once.
    A watch knows the watches of the nodes the fields of its node hold (``children``), and each of
    those knows it (``parents``): a field set on the material clears the holders of the appearance
    and of every shape that holds the appearance.

    ``stale`` says the node's fields have been set since its children were found, and ``unsettled``
    that this watch or one below it is stale; a holder is added only to a settled watch.
    """

    def __init__(self, node: Any) -> None:
        super().__init__(node, True, WATCH_KEY, cache.CACHE)
        self.holders: Optional[WeakRefs] = None
        self.signalled: Optional[dict[Hashable, WeakRefs]] = None
        self.parents: Optional[weakref.WeakSet[NodeWatch]] = None
        self.children: list[NodeWatch] = []
        self.stale = True
        self.unsettled = True
        dispatcher.connect(self.fire, dispatcher.Any, node)

    def add(self, holder: Any) -> None:
        """Clear ``holder`` when any field of the node, or of a node below it, is set"""
        with _watching:
            if self.unsettled:
                self.settle()
            if self.holders is None:
                self.holders = WeakRefs()
            self.holders.add(holder)

    def subscribe(self, holder: Any, signal: Hashable) -> None:
        """Clear ``holder`` when the node sends ``signal``, which is ``('set', field)`` when a field is set"""
        with _watching:
            if self.signalled is None:
                self.signalled = {}
            found = self.signalled.get(signal)
            if found is None:
                found = self.signalled[signal] = WeakRefs()
            found.add(holder)

    def fire(self, signal: Any = None, sender: Any = None) -> None:
        """Clear the holders subscribed to ``signal``, the holders of this node as a whole and those of the nodes that
        hold it

        Receives each signal the node sends.
        """
        cleared: list[Any] = []
        with _watching:
            self.stale = True
            if self.signalled:
                try:
                    named = self.signalled.get(signal)
                except TypeError:
                    named = None
                if named:
                    cleared.extend(held for held in (ref() for ref in named) if held is not None)
            seen: set[int] = set()
            todo = [self]
            while todo:
                each = todo.pop()
                if id(each) in seen:
                    continue
                seen.add(id(each))
                each.unsettled = True
                if each.holders:
                    cleared.extend(held for held in (ref() for ref in each.holders) if held is not None)
                if each.parents:
                    todo.extend(each.parents)
        if len(cleared) > 1:
            cleared.sort(key=_rank)
        for held in cleared:
            held.clear(signal, sender)

    def settle(self) -> None:
        """Find the watches of the nodes this node holds, where its fields have been set since, and settle those too

        Iterative, since the nodes reached are as deep as the scenegraph.
        """
        todo = [self]
        while todo:
            each = todo.pop()
            each.unsettled = False
            node = each.client()
            if node is None:
                continue
            if each.stale:
                each.stale = False
                found = [node_watch(held) for held in _held_by(node)]
                for old in each.children:
                    if old.parents is not None:
                        old.parents.discard(each)
                for new in found:
                    if new.parents is None:
                        new.parents = weakref.WeakSet()
                    new.parents.add(each)
                each.children = found
            todo.extend(child for child in each.children if child.unsettled)


def _rank(holder: Any) -> int:
    """The place of ``holder`` in the order a signal clears holders: a look first, since a state is made from it"""
    return int(getattr(holder, 'RANK', 1))


def _held_by(node: Any) -> list[Any]:
    """The nodes ``node`` stands for and holds in its fields

    A field whose name starts with a space is storage a node keeps for itself (its root scene), not
    something a scene sets, and is not followed.
    """
    found = []
    stood = protofunctions.stands_for(node)
    if stood is not node:
        found.append(stood)
    for field in protofunctions.getFields(node):
        if field.nodes and field.name[0] != ' ':
            value = getattr(node, field.name, None)
            if isinstance(value, (list, tuple)):
                found.extend(held for held in value if hasattr(held, 'PROTO'))
            elif hasattr(value, 'PROTO'):
                found.append(value)
    return found


def node_watch(node: Any) -> NodeWatch:
    """The watch of ``node``, made the first time it is asked for"""
    held = cache.CACHE.getHolder(node, WATCH_KEY)
    if held is None:
        with _watching:
            # Two threads that reach a node together, a loader thread and the render thread, make one watch.
            held = cache.CACHE.getHolder(node, WATCH_KEY) or NodeWatch(node)
    return held  # type: ignore[return-value] # the cache holds holders of every kind


def watch(holder: cache.CacheHolder, node: Any) -> None:
    """Clear ``holder`` when any field of ``node``, or of a node its fields hold, is set

    Each node reached is connected once for the whole scene, to every signal it sends, in place of
    once for each holder that depends on it (:class:`NodeWatch`).
    """
    node_watch(node).add(holder)


def watch_signal(holder: Any, node: Any, signal: Hashable) -> None:
    """Clear ``holder`` when ``node`` sends ``signal``, which is ``('set', field)`` when a field is set"""
    node_watch(node).subscribe(holder, signal)


#: The key an appearance's look is held under in vrml's cache.
LOOK_KEY = 'shape.look'


class Look:
    """The answers about an appearance that every shape holding it shares

    A tile of shapes wears a few dozen appearances, so what follows from the appearance alone is
    worked out once for the appearance. ``fixed`` is the sort key of a shape with this appearance whose
    geometry does not blend its edges, None where the appearance blends or draws a texture of its own;
    ``by_view`` says whether, where there is no ``fixed``, the key is made from the shape's fields and the
    view alone. ``transmissive`` and ``scatters`` say whether the material transmits light and scatters it
    beneath its surface. ``alpha`` is the texture whose alpha channel decides whether the appearance
    blends, with the answer it gave, where an image that arrives sets no field.
    """

    __slots__ = ('alpha', 'by_view', 'environment', 'fixed', 'scatters', 'transmissive')

    def __init__(self, appearance: Any) -> None:
        self.environment = _environment
        self.fixed = _fixed_sort_key(appearance)
        self.by_view = _sorts_by_view(appearance)
        material = getattr(appearance, 'material', None)
        self.transmissive = material is not None and getattr(material, 'transmission', 0.0) > 0.0
        self.scatters = material is not None and _scatters(material)
        self.alpha: Optional[_AlphaProbe] = _alpha_probe(_standing(appearance))

    def current(self) -> bool:
        """Whether the image of the texture that sets the alpha mode still has the alpha channel it had"""
        return self.alpha is None or self.alpha.current()


class _AlphaProbe:
    """A texture that decides whether an appearance blends, and whether its image had an alpha channel"""

    __slots__ = ('had', 'texture')

    def __init__(self, texture: Any) -> None:
        self.texture = weakref.ref(texture)
        self.had = bool(texture.hasAlpha())

    def current(self) -> bool:
        texture = self.texture()
        return texture is None or bool(texture.hasAlpha()) == self.had


class _LookHolder(cache.CacheHolder):
    """The holder of a :class:`Look`, cleared before the states made from it"""

    #: Holders are cleared in the order of their ranks, so a state is never remade from a look that is about to be.
    RANK = 0


#: The look of a shape with no appearance node, made again when the environment changes.
_BARE_LOOK: Optional[Look] = None


def look_of(appearance: Any) -> Look:
    """The look of ``appearance``: the one held while no field it was made from has been set

    A look is held on the appearance node, so every shape that has the appearance reads it from there.
    """
    global _BARE_LOOK
    if appearance is None:
        held = _BARE_LOOK
        if held is None or held.environment != _environment:
            held = _BARE_LOOK = Look(None)
        return held
    held = cache.CACHE.getData(appearance, LOOK_KEY)
    if held is not None and held.environment == _environment and (held.alpha is None or held.alpha.current()):
        return held       # type: ignore[no-any-return] # a holder's data is untyped
    made = Look(appearance)
    watch(_LookHolder(appearance, made, LOOK_KEY, cache.CACHE), appearance)
    return made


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
    shape is drawn into the shadow maps, ``shadow_only`` whether it is in them
    and out of the frame (``Shape.shadowOnly``), ``rays`` whether it is in a
    ray scene (``Shape.visibleToRays``) and ``proxied`` whether a ``RayProxy`` casts its
    traced shadow (``Shape.shadowByProxy``). ``look`` is what its appearance
    answers for every shape that holds it (:class:`Look`).
    """

    __slots__ = ('batch', 'by_view', 'casts', 'drawing', 'environment', 'look', 'origin', 'probes', 'proxied', 'rays',
                 'scatters',
                 'shadow_only', 'sort_fixed', 'transmissive')

    def __init__(self, shape: Any) -> None:
        self.environment = _environment
        self.batch: dict[Hashable, tuple[Any, bool]] = {}
        #: What a field does not say, asked on every read: an EXTERNPROTO instance's file being read.
        self.probes: list[tuple[Callable[[], Any], Any]] = []
        geometry = shape.geometry
        appearance = shape.appearance
        self.drawing = bool(_standing(geometry))
        self.origin: Any = None
        if self.drawing:
            placing = getattr(shape, 'meshOrigin', None)
            self.origin = placing() if placing is not None else None
        for held in (geometry, appearance):
            if held is not None and _is_prototype(held):
                self.probes.append((functools.partial(_stands, held), _stands(held)))
        look = self.look = look_of(appearance)
        self.sort_fixed = None if getattr(geometry, 'softEdges', False) else look.fixed
        self.by_view = self.sort_fixed is None and look.by_view
        self.transmissive = look.transmissive
        self.scatters = look.scatters
        self.casts = _casts(shape)
        self.shadow_only = bool(getattr(shape, 'shadowOnly', False))
        self.rays = bool(getattr(shape, 'visibleToRays', True))
        self.proxied = bool(getattr(shape, 'shadowByProxy', False))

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
        """Whether every probe still answers as it did, and the look the state was made from is still the one held"""
        if not self.look.current():
            return False
        return not self.probes or all(ask() == answer for ask, answer in self.probes)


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


def _alpha_probe(appearance: Any) -> Optional[_AlphaProbe]:
    """The probe of the texture that sets whether ``appearance`` blends, where its alpha mode is read from one"""
    from OpenGLContext.scenegraph.physicalmaterial import alpha_texture  # noqa: PLC0415 the scenegraph imports the passes' modules

    if appearance is None or str(getattr(appearance, 'alphaMode', 'AUTO') or 'AUTO') != 'AUTO':
        return None
    texture = alpha_texture(appearance)
    if not texture or not callable(getattr(texture, 'hasAlpha', None)):
        return None
    return _AlphaProbe(texture)


def _fixed_sort_key(appearance: Any) -> Optional[tuple[Any, ...]]:
    """The sort key of a shape with ``appearance`` that no frame changes: opaque and drawing no texture of its own, else
    None

    :meth:`OpenGLContext.scenegraph.shape.Shape.sortKey` reads the texture a
    pass has uploaded and, for a blended shape, its distance, so only a
    shape whose appearance is the ordinary one and whose key has neither
    has a key that is the same every frame. A geometry that blends its edges is
    keyed by its distance as well, which :class:`ShapeState` adds.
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
        found = _NEUTRAL[kind] = (
            not has_state(node) and not hasattr(kind, 'appearance') and not hasattr(kind, 'geometry')
        )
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
    if walked is not None and walked.derive('columnar', lambda: all(has_state(node) or neutral(node)
                                                                    for node in walked.nodes)):
        return True
    found: bool = derive('columnar', lambda: all(has_state(record[5]) or neutral(record[5]) for record in records))
    return found


def all_shapes(records: Any) -> bool:
    """Whether every record of ``records`` has a shape for its node, whose answers a state holds

    Held with the records where they are a :class:`~OpenGLContext.passes.renderset.RenderSet`: that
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
    """Whether any shape of a walk's table transmits light, and whether any scatters it, as ``(shapes, transmits,
    scatters)``

    ``shapes`` is whether every node of the table is a shape or a neutral node, which transmits and scatters
    nothing; where it is not, the other two are True, since a node that is not a shape has no state to say.
    Held with the table as a column of each (:meth:`~OpenGLContext.passes.scenewalk.GatheredPaths.column`), which
    a change of one shape's state makes again for that shape alone.
    """
    if not walked.derive('columnar', lambda: all(has_state(node) or neutral(node) for node in walked.nodes)):
        return False, True, True
    transmits = walked.column('transmissive', lambda node: has_state(node) and state_of(node).transmissive)
    scatters = walked.column('scatters', lambda node: has_state(node) and state_of(node).scatters)
    return True, bool(transmits.any()), bool(scatters.any())


def derived(records: Any, key: Hashable, make: Callable[[], Any], neutral_nodes: bool = True) -> Any:
    """What ``make()`` answers from ``records``, kept with them while they are held and all shapes

    The answer to ``key`` for a :class:`~OpenGLContext.passes.renderset.RenderSet` of shapes is worked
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
    if held is not None and held.environment == _environment and held.current():
        return held       # type: ignore[no-any-return] # a holder's data is untyped
    first = cache.CACHE.getHolder(shape, STATE_KEY) is None
    made = ShapeState(shape)
    holder = _Holder(shape, made, STATE_KEY, cache.CACHE)
    watch(holder, shape)
    if not first:
        # A probe that answered differently from what was held is the state's own change. A shape that
        # had no state has nothing held from it to be told.
        _moved(weakref.ref(shape))
    return made
