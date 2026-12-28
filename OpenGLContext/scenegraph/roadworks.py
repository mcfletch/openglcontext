"""Bridges, causeways and tunnels: what carries a road where the ground does not.

A road settled for grade and speed does not lie on the land everywhere it goes.
Where it runs high above the ground it is carried on a **deck** standing on
piers; where it runs a few metres over low ground it rides a **causeway**, which
is fill only as wide as the road with a low wall at each edge; where it runs
inside the ground it passes through a **bore** with a portal at each end. All
three are built the way the carriageway is -- a cross-section swept along the
centreline, using the same per-point frame
(:mod:`OpenGLContext.scenegraph.road`) -- so a structure stays under or over its
road through a bend and a climb instead of drifting off it.

Give :func:`bridge_meshes`, :func:`causeway_meshes` or :func:`tunnel_meshes` the
stretch of centreline the structure covers and the road profile it carries, and
each returns its parts as ``{name: mesh}`` -- ``deck``, ``parapet`` and ``piers``
for a bridge, ``body`` and ``wall`` for a causeway, ``bore`` and ``portals`` for
a tunnel. Naming the parts rather than merging them lets a caller light, cull or
write them separately; merging them is a concatenation away.

This is the runtime half, and it decides nothing. *Where* a bridge or a tunnel
belongs -- which is a question about the terrain the road crosses -- is
authoring, and lives in ``OpenGLContext_editor.world.structures``.
"""
from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from collections.abc import Callable, Sequence
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext.loaders.gltf.meshes import estimate_normals
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.road import RoadProfile, sweep_frames
from OpenGLContext.scenegraph.appearance import Appearance

__all__ = [
    'BarrierProfile', 'BridgeProfile', 'CausewayProfile', 'TunnelProfile',
    'bridge_meshes', 'causeway_meshes', 'tunnel_meshes', 'barrier_wall',
    'bore_opening', 'bore_shade', 'bore_sky', 'tunnel_lamps',
    'BORE_APPROACH_CELLS', 'BORE_INSET', 'BoreCut', 'any_opening',
    'concrete_material', 'barrier_material', 'lamp_material',
]

#: Structural concrete: grey, entirely rough, and not a metal. Weathered rather
#: than fresh -- a bridge in a landscape has been there a while, and fresh
#: concrete under a strong sun reads as a whitewashed wall rather than as
#: structure.
CONCRETE_ALBEDO = (0.19, 0.187, 0.180)
CONCRETE_ROUGHNESS = 0.85

#: A parapet is the thing closest to the camera for the whole length of a
#: viaduct, so it is a *barrier* rather than more structure: darker, and a
#: little glossier, the way galvanised steel and traffic-stained concrete are.
BARRIER_ALBEDO = (0.10, 0.105, 0.112)
BARRIER_ROUGHNESS = 0.6

HeightFn = Callable[[Any, Any], Any]

#: Which side of a swept surface is the one that gets looked at. A wall, a deck
#: and a pier are seen from outside; the lining of a bore is seen from the road
#: running through it and from nowhere else.
OUTWARD = 'outward'
INWARD = 'inward'


@dataclass
class BarrierProfile:
    """What stands on the edge of a structure to keep a car on it, in metres.

    A barrier has to be tall enough to hold a car and low enough to see past.
    The two apply to different parts of it: a solid ``kerb`` is what a wheel
    meets, and an open railing above it takes the barrier to its full
    ``height`` while being mostly holes. A driver sees down past the kerb and
    through the railing, which matters on a deck built over a view;
    :meth:`sightline` is that angle.

    The kerb's height is set by the car it has to hold. A road wheel is about
    0.33 m in radius and climbs a lower kerb, after which the bodywork rides
    over the railing, so the default of 0.5 m is half again a wheel and
    reaches the bodywork. It still leaves a driver in the near lane 12.7
    degrees of downward view past a deck's edge
    (``tests/unit/world/test_roadworks.py`` holds that at twelve or more). A deck
    that needs a stronger parapet wants a different shape rather than a taller
    kerb.

    ``rails`` is how many horizontal bars the railing has and ``rail_depth``
    how thick one is; ``post_spacing`` and ``post_width`` are the uprights
    carrying them. A ``kerb`` at or above ``height`` is a wall, and no railing
    is built: a causeway a metre over a marsh has nothing under it to see.
    """

    height: float = 1.1
    kerb: float = 0.5
    width: float = 0.28
    post_spacing: float = 2.5
    post_width: float = 0.09
    rails: int = 2
    rail_depth: float = 0.07

    @property
    def solid(self) -> bool:
        """Whether this is a wall rather than a kerb carrying a railing."""
        return self.kerb >= self.height

    def sightline(self, eye: float, offset: float) -> float:
        """How steeply a driver can look down past this, in degrees.

        ``eye`` is the driver's eye above the carriageway and ``offset`` how far
        the barrier stands to the side of it. The solid part is what blocks the
        view; an eye below the top of it sees nothing down at all.
        """
        if offset <= 0.0:
            return 90.0
        drop = float(eye) - min(float(self.kerb), float(self.height))
        return math.degrees(math.atan2(drop, float(offset))) if drop > 0 else 0.0


@dataclass
class BridgeProfile:
    """The shape of a deck and what holds it up, in metres.

    ``deck_depth`` is how far the soffit hangs below the road it carries -- the
    structural depth of the girder. ``parapet`` is the barrier standing on each
    edge (:class:`BarrierProfile`). ``pier_spacing`` is how far apart the
    supports are; ``pier_width`` is across the road and ``pier_length`` along
    it, so a pier is a blade standing square to the deck. ``abutment_width``
    widens the end supports, which carry the deck onto the ground.

    A pier shorter than ``minimum_pier`` is left out, and so is one the ground
    has risen past: a deck running into a hillside meets the ground before the
    soffit does, and a support built there is a block of concrete standing
    across the carriageway.
    """

    deck_depth: float = 1.8
    parapet: BarrierProfile = dataclass_field(default_factory=BarrierProfile)
    pier_spacing: float = 45.0
    pier_width: float = 4.5
    pier_length: float = 2.2
    abutment_width: float = 2.0
    minimum_pier: float = 2.5


@dataclass
class CausewayProfile:
    """The shape of an embankment carried at the width of its road, in metres.

    ``wall_height`` is the wall standing on each edge and ``wall_width`` how
    thick it is. The wall is deliberately low: a causeway is built to cross
    something worth seeing, and one walled to windscreen height turns the
    crossing into a corridor.

    ``batter`` is how far the fill leans out per metre of its depth. A real
    embankment is battered to the angle its material stands at, which for
    anything deep is a slope the width of a field; a causeway is a *retained*
    structure and stands very nearly vertical, so the ground either side is left
    as it was found.

    ``lip`` is how deep the fill is where the road meets the land, so the wall
    always has something under it, and ``embedment`` how far the foot is sunk
    into the ground so no seam of daylight shows along the bottom.
    """

    wall_height: float = 0.8
    wall_width: float = 0.3
    batter: float = 0.09
    lip: float = 0.35
    embedment: float = 0.3


@dataclass
class TunnelProfile:
    """The shape of a bore and its portals, in metres.

    ``clearance`` is the height of the crown above the carriageway and
    ``margin`` how far the springing sits outside the road's total width, which
    together give the arch its radius. ``segments`` is how many facets the arch
    is drawn with.

    ``springing`` is how far below the carriageway the arch's feet sit, and
    ``floor`` closes the lining across the bottom. Both are about what is *not*
    there: the ground a bore runs through has to be cut away for the carriageway
    to pass, so the lining is all there is under the road. An arch springing at
    the crown of the road leaves a slot beside the shoulders to look out
    through, and one open underneath leaves a trench beside it for a wheel to
    drop into.

    ``portal_border`` is how far the portal's face stands out around the arch
    where the bore meets the hillside. The face is a *wall* with the arch in it
    -- a flat top and two uprights -- because the ground is dug back to it and
    meets it, and a hillside drawn from a grid metres wide comes down to a
    straight edge rather than to a curve. It follows that the border wants to be
    at least as wide as the ground's own sampling: what shows past the face is
    the cut edge of the ground, and that is resolved to a cell.

    ``daylight`` is how far into the bore the light from a portal reaches, in
    metres, and ``gloom`` how much of the lining's colour is left past that. A
    bore lit like an open hillside is a concrete tube in daylight; the shade is
    carried on the lining's own vertices, so no light source is involved and a
    driver goes into the dark and comes out the far end.

    ``lamp_spacing`` is how far apart the luminaires hang along the crown and
    ``lamp_drop`` how far below it they sit; zero spacing is an unlit bore.
    ``lamp_glow`` is how far the pool under each one lifts the lining out of the
    gloom and ``lamp_reach`` how far that pool spreads along the road. The pool
    is **baked into the lining**, so a bore is lit however far away it is and at
    whatever a renderer can afford: real lights are worth spending only on the
    few fittings a driver is actually among, and :func:`tunnel_lamps` says where
    those are.
    """

    clearance: float = 7.5
    margin: float = 0.35
    springing: float = 0.6
    floor: bool = True
    segments: int = 14
    portal_border: float = 1.6
    daylight: float = 55.0
    gloom: float = 0.14
    lamp_spacing: float = 25.0
    lamp_drop: float = 0.55
    lamp_length: float = 1.5
    lamp_width: float = 0.32
    lamp_depth: float = 0.16
    lamp_reach: float = 13.0
    lamp_glow: float = 0.3


#: A sodium luminaire: warm, and burning rather than lit -- inside a bore it is
#: the light, and nothing else is going to illuminate it.
LAMP_EMISSION = (1.0, 0.72, 0.36)
LAMP_STRENGTH = 4.0


def lamp_material() -> PhysicalMaterial:
    """What a tunnel luminaire is made of: a warm light, not a lit surface."""
    return PhysicalMaterial(baseColor=(0.05, 0.05, 0.05), metallic=0.0,
                       roughness=0.4, emissiveColor=LAMP_EMISSION,
                       emissiveStrength=LAMP_STRENGTH)


def concrete_material() -> PhysicalMaterial:
    """The material bridges and tunnels are built from."""
    return PhysicalMaterial(baseColor=CONCRETE_ALBEDO, metallic=0.0,
                       roughness=CONCRETE_ROUGHNESS)


def lining_material(concrete: PhysicalMaterial) -> PhysicalMaterial:
    """The same concrete, with the lamps that light it already on it.

    The pool each luminaire throws is worked out when the bore is built and
    written onto the lining's vertices (:func:`bore_shade`). Read as a *tint*
    that darkens the concrete, and the scene then lights the darkened concrete
    again: the handful of lamps that became real lights are counted twice, and
    the walls brighten and dim as those lights are handed from one fitting to
    the next -- which is a tunnel that flickers as it is driven through.

    Read as **baked light** it is added instead, so the lamps are on the wall at
    any distance and for nothing, and the scene's own lights still shade the
    concrete as they shade anything else. A car's headlights paint their circle
    across it, which is what a driver in a tunnel is actually looking at.
    """
    found = concrete.copy() if hasattr(concrete, "copy") else concrete
    found.bakedLight = True
    return found


def barrier_material() -> PhysicalMaterial:
    """What a parapet is made of: darker than the deck it stands on."""
    return PhysicalMaterial(baseColor=BARRIER_ALBEDO, metallic=0.0,
                       roughness=BARRIER_ROUGHNESS)


def bridge_meshes(points: Any, profile: Optional[RoadProfile] = None,
                  ground: Optional[HeightFn] = None,
                  bridge: Optional[BridgeProfile] = None,
                  material: Optional[PhysicalMaterial] = None,
                  barrier: Optional[PhysicalMaterial] = None,
                  bank: Any = None,
                  ) -> dict[str, PBRMesh]:
    """A deck, its parapets and its piers, along a stretch of centreline.

    ``points`` is (N,3) at the height the *road surface* runs at -- the same
    line the carriageway is swept along, so the deck arrives directly beneath
    it and the two need no reconciling. ``ground`` is the height of the
    undisturbed land, which is where the piers stop; without it the piers are
    left out and only the deck is built, which is what a caller wants when the
    land under the span is not its business.

    ``material`` is the structure and ``barrier`` the parapets, which are a
    different thing standing on it; giving only ``material`` puts everything in
    it, which is what a caller with one material of its own means.
   
    ``bank`` is how far the road leans at each of those points, as a fraction
    and signed the way :func:`~OpenGLContext.scenegraph.road.plan_curvature`
    is. A superelevated corner rolls everything on it about the centreline
    together, which is what keeps a structure under the carriageway rather than
    beside it.
    """
    line = _line(points, "a bridge")
    profile = profile or RoadProfile()
    bridge = bridge or BridgeProfile()
    rail_material = (barrier if barrier is not None
                     else material if material is not None
                     else barrier_material())
    material = material if material is not None else concrete_material()
    right, up = sweep_frames(line, bank)
    # Built to the road as it runs *over* a deck rather than as it runs on the
    # ground: an edge beam rather than a verge falling away to ground that is
    # not there. The carriageway over the deck is swept with the same section,
    # so the two meet along their whole length and the deck is the width of the
    # road on it rather than the width of its grass.
    carried = profile.on_structure()
    half = carried.total_width / 2.0
    edge = float(carried.section()[0, 1])

    parts: dict[str, PBRMesh] = {}
    # The deck: down the near fascia, along the soffit, up the far one. Left
    # open at the top, where the carriageway closes it.
    soffit = edge - bridge.deck_depth
    parts['deck'] = _swept(line, right, up, material,
                           [(-half, edge), (-half, soffit),
                            (half, soffit), (half, edge)], closed_ends=True)
    parts['parapet'] = _barrier(line, right, up, rail_material, half, edge,
                                bridge.parapet)
    if ground is not None:
        piers = _piers(line, right, up, ground, bridge, half, soffit, material)
        if piers is not None:
            parts['piers'] = piers
    return parts


def causeway_meshes(points: Any, profile: Optional[RoadProfile] = None,
                    ground: Optional[HeightFn] = None,
                    causeway: Optional[CausewayProfile] = None,
                    material: Optional[PhysicalMaterial] = None,
                    bank: Any = None,
                    ) -> dict[str, PBRMesh]:
    """The fill under a causeway and the low wall along each edge.

    ``points`` is (N,3) at the height the road surface runs at. ``ground`` is
    the land the fill stands on, and is what the body is built down to; without
    it there is nothing to build a body against and only the wall is returned,
    which is what a caller drawing the crossing over its own terrain wants.

    The body is the width of the road *as carried* -- the same cut a deck gets,
    so the verge does not hang over the edge -- leaning out by the profile's
    batter as it goes down. It is open at the top, where the carriageway
    closes it.

    **The wall is the same stuff as the fill it stands on**, and takes
    ``material`` with it. It is a low solid wall rather than a railing, so
    :func:`barrier_material` -- which is dark, because a viaduct's parapet is
    the thing closest to the camera for a whole span and structural concrete
    there comes out white -- is the wrong thing on it: at a tenth albedo its
    outer face is lit by nothing but sky whichever way the sun is, and from the
    driver's seat, on both sides at once, that is a black line lying along the
    horizon for as long as the crossing lasts.

    ``bank`` is how far the road leans at each of those points, as a fraction
    and signed the way :func:`~OpenGLContext.scenegraph.road.plan_curvature`
    is. A superelevated corner rolls everything on it about the centreline
    together, which is what keeps a structure under the carriageway rather than
    beside it.
    """
    line = _line(points, "a causeway")
    profile = profile or RoadProfile()
    causeway = causeway or CausewayProfile()
    material = material if material is not None else concrete_material()
    right, up = sweep_frames(line, bank)
    carried = profile.on_structure()
    half = carried.total_width / 2.0
    edge = float(carried.section()[0, 1])

    parts: dict[str, PBRMesh] = {
        'wall': _parapet(line, right, up, material, half, edge,
                         causeway.wall_height, causeway.wall_width)}
    if ground is not None:
        parts['body'] = _fill(line, right, up, ground, causeway, half, edge,
                              material)
    return parts


def tunnel_meshes(points: Any, profile: Optional[RoadProfile] = None,
                  tunnel: Optional[TunnelProfile] = None,
                  material: Optional[PhysicalMaterial] = None,
                  bank: Any = None,
                  ) -> dict[str, PBRMesh]:
    """A bore and its two portals, along a stretch of centreline.

    ``points`` is (N,3) at the height the road surface runs at. The lining
    faces inwards, because the only place it is seen from is the carriageway
    inside it.
   
    ``bank`` is how far the road leans at each of those points, as a fraction
    and signed the way :func:`~OpenGLContext.scenegraph.road.plan_curvature`
    is. A superelevated corner rolls everything on it about the centreline
    together, which is what keeps a structure under the carriageway rather than
    beside it.
    """
    line = _line(points, "a tunnel")
    profile = profile or RoadProfile()
    tunnel = tunnel or TunnelProfile()
    material = material if material is not None else concrete_material()
    # The lining is lit *once*. The pool each luminaire throws is baked onto
    # its vertices (:func:`bore_shade`), which is what lets a bore be lit at
    # any distance for nothing; lit again by the scene's own lights the same
    # lamps are counted twice, and since only the few fittings the car is
    # among become real lights, the lining brightens and dims as they are
    # switched -- which reads as the tunnel flickering as you drive down it.
    lining = lining_material(material)
    right, up = sweep_frames(line, bank)
    # Built to the road as it runs *through* a bore rather than as it runs on
    # the ground: the grass verge is an edge beam in there, and a bore sized for
    # the verge would be metres wider than anything needs.
    half = profile.on_structure().total_width / 2.0 + tunnel.margin
    arch = _arch(half, tunnel.clearance, tunnel.segments,
                 foot=tunnel.springing, floor=tunnel.floor)
    carried, outer = _portal_face(arch, half + tunnel.portal_border,
                                  tunnel.clearance + tunnel.portal_border,
                                  tunnel.springing + tunnel.portal_border)
    bore = _swept(line, right, up, lining, arch, facing=INWARD,
                  shade=bore_shade(line, tunnel),
                  sky=bore_sky(line, tunnel))
    portals = _merge([_ring(line[at], right[at], up[at], carried, outer,
                            material, outwards=facing)
                      for at, facing in ((0, -1.0), (len(line) - 1, 1.0))],
                     material)
    parts = {'bore': bore, 'portals': portals}
    lamps = _fittings(line, right, up, tunnel)
    if lamps is not None:
        parts['lamps'] = lamps
    return parts


def barrier_wall(points: Any, profile: Optional[RoadProfile] = None,
                 barrier: Optional[BarrierProfile] = None,
                 material: Optional[PhysicalMaterial] = None,
                 bank: Any = None) -> PBRMesh:
    """The wall a car meets at the edge of a deck: **what to collide with**.

    A barrier is there to keep a car on the structure, and one that is drawn
    and not collided with keeps nothing on anything -- the car goes through the
    railing and off the deck into whatever the bridge was built over. So the
    shape here is the drawn barrier's footprint
    (:func:`bridge_meshes`, :func:`causeway_meshes`) carried to its full
    ``height``, standing on each edge of the road as it runs *over* a structure.

    **Solid**, where the drawn one is a kerb carrying a railing: what the holes
    in a railing are for is seeing through, not driving through, and a collider
    with the holes in is a barrier a car passes between the bars of.

    ``bank`` leans it with the deck, as everything swept along a road is leaned
    (:func:`~OpenGLContext.scenegraph.road.sweep_frames`), so the wall stands on
    the edge the carriageway actually has.

    It is geometry rather than a body: what to do with it is
    :class:`~OpenGLContext.physics.road.RoadColliders`'s business.
    """
    line = _line(points, "a barrier")
    profile = profile or RoadProfile()
    barrier = barrier or BarrierProfile()
    material = material if material is not None else barrier_material()
    right, up = sweep_frames(line, bank)
    carried = profile.on_structure()
    half = carried.total_width / 2.0
    edge = float(carried.section()[0, 1])
    return _parapet(line, right, up, material, half, edge,
                    float(barrier.height), float(barrier.width))


def tunnel_lamps(points: Any, tunnel: Optional[TunnelProfile] = None,
                 bank: Any = None) -> np.ndarray:
    """Where the luminaires hang in a bore, as (N,3) world points.

    The pool each throws is baked into the lining, so a bore is lit whatever a
    renderer can afford. What that cannot do is light anything *in* the bore --
    a car has no idea it is under a lamp -- so a game spends its few real lights
    on the fittings the driver is among, and this is what says where they are.

    Evenly along the bore with a half space at each end, so the first lamp is
    inside the portal rather than on it, and a bore shorter than one spacing
    still gets the one in the middle that makes it a lit bore.

    ``bank`` is the road's lean at each point, which the fittings hang from:
    they are bolted to a lining that rolls with the carriageway, so they roll
    with it too.
    """
    line = _line(points, "a tunnel")
    tunnel = tunnel or TunnelProfile()
    spacing = float(tunnel.lamp_spacing)
    if spacing <= 0.0:
        return np.zeros((0, 3), dtype='d')
    _right, up = sweep_frames(line, bank)
    station = _station(line)
    length = float(station[-1])
    count = max(1, int(round(length / spacing)))
    wanted = (np.arange(count) + 0.5) * (length / count)
    at = np.clip(np.searchsorted(station, wanted), 0, len(line) - 1)
    height = float(tunnel.clearance) - float(tunnel.lamp_drop)
    lamps: np.ndarray = line[at] + up[at] * height
    return lamps


#: How far in front of a portal the road's own space is cleared of ground, as a
#: multiple of the ground's sample spacing. The surface steps from the cutting
#: to the hillside inside one cell at a face, and the step is drawn between a
#: sample under the road and one over the hill -- a wall across the carriageway
#: that no rule about heights takes out, since neither of the two samples it is
#: drawn between is in the way. What carries a car over the hole is the road's
#: own surface, so clearing a few cells of it costs nothing.
BORE_APPROACH_CELLS = 6.0

#: How far inside the portal's face a bore's mouth is opened, in metres. The
#: ground at a mouth steps from the cutting to the hillside inside one cell, and
#: what a grid makes of that is a row of teeth: cut to the face's own edge they
#: show along it, and cut to a little inside it the face stands in front of
#: them. A cell is metres and this is centimetres, because what it has to clear
#: is how exactly the earthwork and the face agree rather than the grid.
BORE_INSET = 0.3


def bore_opening(points: Any, ground: HeightFn,
                 profile: Optional[RoadProfile] = None,
                 tunnel: Optional[TunnelProfile] = None,
                 inset: float = 0.0,
                 approach: float = 0.0,
                 chunk: int = 4096) -> "Callable[[Any, Any], np.ndarray]":
    """Where a bore breaks the surface of the ground it runs through.

    A height field is a surface, so the hill a road passes *inside* is drawn as
    a hill and collided with as one -- which at the portal puts the hillside
    where the carriageway is. The mouth is what has to come out of it, and this
    is that shape: ``holes(x, z) -> mask``, true where the ground stands inside
    the bore, to hand to
    :meth:`~OpenGLContext.scenegraph.terrain.heightfield.HeightField.mesh` and
    to :class:`~OpenGLContext.physics.heightfield.HeightFieldColliders`.

    Inside the bore means standing where the portal's face and the tube behind
    it stand: over the carriageway, within the face's own width, and under its
    top. So the answer is the mouth and not a trench down the length of the
    tunnel -- the ground under the road is ground the road is laid on, and the
    hillside that has closed over the face is hillside. Where the hill covers
    the bore from end to end -- which is where a bore belongs -- nothing is open
    at all.

    ``points`` is (N,3) at the height the road surface runs at, the same
    stretch of centreline :func:`tunnel_meshes` lines; ``ground(x, z)`` is the
    surface being cut, which is the field's own
    :meth:`~OpenGLContext.scenegraph.terrain.heightfield.HeightField.sample`.

    ``inset`` draws the opening *inside* the face by that much, which is what
    leaves the face covering the edge of the cut: the ground at a mouth steps
    from the cutting to the hillside inside one cell, and what a grid makes of
    that is a row of teeth. Cut to the face's own edge they show along it; cut
    to a little inside, the face stands in front of them.

    ``approach`` clears the road's own space for that far in front of each face,
    whatever the ground there is doing. The same step the teeth come from is
    drawn *across the carriageway* between the last sample of the cutting and
    the first of the hillside -- a wall the car meets at speed, and one no rule
    about heights removes, since the two samples it is drawn between are one
    under the road and one over the hill. It is cleared under the road's own
    width and no wider, so the surface drawn for the road covers the hole and
    the collider built for it carries the car over. A few of the ground's own
    cells is enough, and it costs nothing to give it more.

    The face is measured in plan, from the nearest point of the centreline: a
    bore banks and bends, and the difference that makes to where its mouth
    reaches is under the metre an inset is given in.
    """
    line = _line(points, "a tunnel")
    laid = profile or RoadProfile()
    profile = laid.on_structure()
    tunnel = tunnel or TunnelProfile()
    # The portal's face rather than the arch in it: the face is what holds the
    # cut, so ground standing anywhere across it is ground the face replaces.
    reach = (profile.total_width / 2.0 + tunnel.margin + tunnel.portal_border
             - float(inset))
    crown = tunnel.clearance + tunnel.portal_border - float(inset)
    # The road's own width on the approach: what the surface drawn for it
    # covers, verge to verge, so a hole cleared under it is one nothing sees.
    paved = laid.total_width / 2.0
    faces, inward = _faces_of(line)
    span = reach + float(approach)
    low = line[:, [0, 2]].min(axis=0) - span
    high = line[:, [0, 2]].max(axis=0) + span

    return functools.partial(_in_bore, _Bore(line, ground, profile, reach, crown, paved, float(approach),
                                             faces, inward, low, high, int(chunk)))


class _Bore(NamedTuple):
    """What :func:`bore_opening` measures a place against."""
    line: np.ndarray
    ground: HeightFn
    profile: RoadProfile
    reach: float
    crown: float
    paved: float
    approach: float
    faces: np.ndarray
    inward: np.ndarray
    low: np.ndarray
    high: np.ndarray
    chunk: int


def _in_bore(bore: _Bore, x: Any, z: Any) -> np.ndarray:
    """Where the ground stands inside ``bore``."""
    shape = np.broadcast_shapes(np.shape(np.asarray(x)),
                                np.shape(np.asarray(z)))
    across_x = np.broadcast_to(np.asarray(x, dtype='d'), shape).ravel()
    across_z = np.broadcast_to(np.asarray(z, dtype='d'), shape).ravel()
    found = np.zeros(len(across_x), dtype=bool)
    # Only what is over the bore can be in it, and on a landscape that is
    # nearly nothing: four comparisons rule out the rest of the world.
    maybe = np.flatnonzero((across_x >= bore.low[0]) & (across_x <= bore.high[0])
                           & (across_z >= bore.low[1]) & (across_z <= bore.high[1]))
    for start in range(0, len(maybe), bore.chunk):
        batch = maybe[start:start + bore.chunk]
        here_x, here_z = across_x[batch], across_z[batch]
        away, road = _beside(bore.line, np.stack([here_x, here_z], axis=-1))
        surface = np.asarray(bore.ground(here_x, here_z), 'd')
        inside = ((away <= bore.reach)
                  & (surface > road + bore.profile.section_offset(away))
                  & (surface < road + bore.crown))
        found[batch] = inside | _cleared(here_x, here_z, bore.faces, bore.inward,
                                         bore.paved, bore.approach)
    return found.reshape(shape)


def any_opening(openings: Sequence[Callable[[Any, Any], np.ndarray]]) -> "Optional[Callable[[Any, Any], np.ndarray]]":
    """Several ``holes(x, z) -> mask`` as one, open where any of them is; None for no openings."""
    return functools.partial(_in_any, tuple(openings)) if len(openings) else None


def _in_any(openings: tuple[Callable[[Any, Any], np.ndarray], ...], x: Any, z: Any) -> np.ndarray:
    """Where any of ``openings`` is open."""
    shape = np.broadcast_shapes(np.shape(np.asarray(x, dtype='d')),
                                np.shape(np.asarray(z, dtype='d')))
    found = np.zeros(shape, dtype=bool)
    for opened in openings:
        found |= opened(x, z)
    return found


@dataclass(frozen=True)
class BoreCut:
    """How a road's bores are cut out of the ground it runs through.

    ``tunnel`` is the bore's shape (its ``clearance``, ``margin`` and
    ``portal_border`` are what a mouth is measured by), ``inset`` how far
    inside the face the opening is drawn and ``approach`` how far in front of
    each face the road's own width is cleared, in metres
    (:func:`bore_opening`). A baked world records these with its road
    (:meth:`to_json`), so the bake that cut the tiles and the game that cuts
    the collider build the same mouths (:meth:`openings`); each cuts the
    surface it has, the bake its height function and the game its field.
    """

    tunnel: TunnelProfile = dataclass_field(default_factory=TunnelProfile)
    inset: float = BORE_INSET
    approach: float = 0.0

    def to_json(self) -> dict[str, float]:
        """This cut as a baked road carries it."""
        return {'clearance': float(self.tunnel.clearance),
                'margin': float(self.tunnel.margin),
                'portalBorder': float(self.tunnel.portal_border),
                'inset': float(self.inset),
                'approach': float(self.approach)}

    @classmethod
    def from_json(cls, record: Any, values: Any = None) -> 'BoreCut':
        """The cut a road record states; the defaults where it states none.

        A figure that is no number is its default and one below nought is
        nought, each reported once through ``values`` (a
        :class:`~OpenGLContext.loaders.documentvalues.DocumentValues`).
        """
        from OpenGLContext.loaders.documentvalues import DocumentValues
        values = values if values is not None else DocumentValues()
        record = record if isinstance(record, dict) else {}
        plain = TunnelProfile()
        return cls(
            tunnel=TunnelProfile(
                clearance=values.number(record.get('clearance'), plain.clearance,
                                        'bore clearance', minimum=0.0),
                margin=values.number(record.get('margin'), plain.margin,
                                     'bore margin', minimum=0.0),
                portal_border=values.number(record.get('portalBorder'),
                                            plain.portal_border,
                                            'bore portalBorder', minimum=0.0)),
            inset=values.number(record.get('inset'), BORE_INSET, 'bore inset',
                                minimum=0.0),
            approach=values.number(record.get('approach'), 0.0,
                                   'bore approach', minimum=0.0))

    def openings(self, runs: Sequence[Any], ground: HeightFn,
                 profile: Optional[RoadProfile] = None
                 ) -> "Optional[Callable[[Any, Any], np.ndarray]]":
        """Every mouth of every bore in ``runs`` as one ``holes(x, z) -> mask``,
        or None where there is none.

        ``runs`` are the centreline under each bore, (N, 3) at the road
        surface's height; a run of one point has no direction to build a mouth
        along and is passed over. ``ground`` and ``profile`` are as for
        :func:`bore_opening`.
        """
        mouths = [bore_opening(run, ground, profile=profile,
                               tunnel=self.tunnel, inset=self.inset,
                               approach=self.approach)
                  for run in runs if len(np.asarray(run)) > 1]
        return any_opening(mouths)


def _faces_of(line: np.ndarray) -> "tuple[np.ndarray, np.ndarray]":
    """A bore's two faces, and the way each of them looks out of the hill."""
    faces = np.stack([line[0], line[-1]])
    inward = np.stack([line[1] - line[0], line[-2] - line[-1]])
    inward[:, 1] = 0.0
    length = np.linalg.norm(inward, axis=1, keepdims=True)
    return faces, inward / np.where(length > 0.0, length, 1.0)


def _cleared(x: np.ndarray, z: np.ndarray, faces: np.ndarray,
             inward: np.ndarray, paved: float, approach: float) -> np.ndarray:
    """Which points stand in the road's own space on the run up to a face.

    The ground steps from the cutting to the hillside inside one cell at a
    portal, and a step drawn across the carriageway is a wall the car meets at
    speed -- whatever height the two samples it is drawn between happen to have,
    which is why this asks nothing about height. Under the road's own width and
    no wider, so what carries the car over the hole is the road, and what a
    player sees there is the road as well.
    """
    found = np.zeros(len(x), dtype=bool)
    if approach <= 0.0:
        return found
    for face, way in zip(faces, inward):
        away_x, away_z = x - face[0], z - face[2]
        ahead = away_x * way[0] + away_z * way[2]
        beside = np.abs(away_x * way[2] - away_z * way[0])
        found |= (ahead <= 0.0) & (ahead >= -approach) & (beside <= paved)
    return found


def _beside(line: np.ndarray, points: np.ndarray
            ) -> "tuple[np.ndarray, np.ndarray]":
    """How far each point is from the line in plan, and how high the line is there.

    Measured to the nearest point *of the nearest segment*, so a centreline
    written every eight metres answers about the road between its points rather
    than about a chain of circles around them.
    """
    start = line[:-1]
    delta = line[1:] - start
    span = np.einsum('ij,ij->i', delta[:, [0, 2]], delta[:, [0, 2]])
    # A segment of no length has no direction to project onto; a divisor of one
    # leaves everything pinned to its start.
    span = np.where(span > 0.0, span, 1.0)
    gap = points[:, None, :] - start[None, :, [0, 2]]
    along = np.clip(np.einsum('ijk,jk->ij', gap, delta[:, [0, 2]]) / span,
                    0.0, 1.0)
    on = start[None, :, [0, 2]] + along[:, :, None] * delta[None, :, [0, 2]]
    away = points[:, None, :] - on
    distance = np.einsum('ijk,ijk->ij', away, away)
    at = distance.argmin(axis=1)
    rows = np.arange(len(points))
    height = (start[at, 1] + along[rows, at] * delta[at, 1])
    return np.sqrt(distance[rows, at]), height


def bore_shade(points: Any, tunnel: Optional[TunnelProfile] = None) -> np.ndarray:
    """How bright the lining is at each point along a bore, from 0 to 1.

    Daylight at the portals, falling to :attr:`TunnelProfile.gloom` inside, and
    lifted again under each luminaire. Baked onto the lining's vertices, so it
    costs nothing to draw and is right at any distance -- which is what lets the
    real lights be spent on the few fittings the driver is among.
    """
    line = _line(points, "a tunnel")
    tunnel = tunnel or TunnelProfile()
    station = _station(line)
    daylight = _daylight(station, tunnel)
    pool = _lamp_pool(line, station, tunnel)
    lit: np.ndarray = np.clip(daylight + float(tunnel.lamp_glow) * pool, 0.0, 1.0)
    return lit


def bore_sky(points: Any, tunnel: Optional[TunnelProfile] = None) -> np.ndarray:
    """How much of the outdoors reaches each point along a bore, from 0 to 1.

    A tunnel is a hole in the ground and no sky arrives in the middle of it.
    Baked alongside the lamps (:func:`bore_shade`) and carried in the fourth
    channel of the same vertex colour, where a renderer reads it as occlusion
    of the light that has no direction: without it the sky lights the inside
    of a bore as evenly as it lights the hillside over it, and no amount of
    dimming the lamps makes the interior read as an interior.

    One at either portal, falling to nothing :attr:`TunnelProfile.daylight`
    metres in -- the same reach the daylight itself carries, because they are
    the same fact about the same hole.
    """
    line = _line(points, "a tunnel")
    tunnel = tunnel or TunnelProfile()
    station = _station(line)
    from_end = np.minimum(station, station[-1] - station)
    reach = max(float(tunnel.daylight), 1e-6)
    sky: np.ndarray = np.clip(1.0 - from_end / reach, 0.0, 1.0)
    return sky


def _station(line: np.ndarray) -> np.ndarray:
    """How far along the line each of its points is, in metres."""
    steps = np.linalg.norm(np.diff(line, axis=0), axis=1)
    return np.concatenate([[0.0], np.cumsum(steps)])


def _daylight(station: np.ndarray, tunnel: TunnelProfile) -> np.ndarray:
    """What the portals reach: full at either end, the gloom in the middle."""
    from_end = np.minimum(station, station[-1] - station)
    reach = max(float(tunnel.daylight), 1e-6)
    lit = np.clip(1.0 - from_end / reach, 0.0, 1.0)
    return np.asarray(tunnel.gloom + (1.0 - tunnel.gloom) * lit, dtype='d')


def _lamp_pool(line: np.ndarray, station: np.ndarray,
               tunnel: TunnelProfile) -> np.ndarray:
    """How much of a luminaire's pool falls on each point, from 0 to 1.

    A triangle falling off over ``lamp_reach``, and the strongest of the lamps
    rather than their sum: two pools that overlap make a brighter *floor*, not a
    surface twice as bright as the lamp itself.
    """
    lamps = tunnel_lamps(line, tunnel)
    if not len(lamps):
        return np.zeros(len(station))
    at = np.array([station[int(np.argmin(np.linalg.norm(line - one, axis=1)))]
                   for one in lamps])
    reach = max(float(tunnel.lamp_reach), 1e-6)
    near = np.abs(station[:, None] - at[None, :]).min(axis=1)
    return np.asarray(np.clip(1.0 - near / reach, 0.0, 1.0))


def _fittings(line: np.ndarray, right: np.ndarray, up: np.ndarray,
              tunnel: TunnelProfile) -> Optional[PBRMesh]:
    """The luminaires themselves: a box on the crown at each lamp position."""
    spacing = float(tunnel.lamp_spacing)
    if spacing <= 0.0:
        return None
    material = lamp_material()
    boxes = []
    for where in tunnel_lamps(line, tunnel):
        at = int(np.argmin(np.linalg.norm(line - where, axis=1)))
        soffit = float(tunnel.clearance) - float(tunnel.lamp_drop)
        boxes.append(_upright(
            line[at], right[at], up[at], 0.0, float(tunnel.lamp_width),
            soffit, soffit + float(tunnel.lamp_depth), material,
            along=float(tunnel.lamp_length)))
    return _merge(boxes, material) if boxes else None


def _parapet(line: np.ndarray, right: np.ndarray, up: np.ndarray,
             material: PhysicalMaterial, half: float, edge: float,
             height: float, width: float) -> PBRMesh:
    """A wall standing on each edge of the road, along its whole length."""
    inner = half - width
    top = edge + height
    return _merge([
        _swept(line, right, up, material,
               [(side * half, edge), (side * half, top),
                (side * inner, top), (side * inner, edge)], closed_ends=True)
        for side in (-1.0, 1.0)], material)


def _barrier(line: np.ndarray, right: np.ndarray, up: np.ndarray,
             material: PhysicalMaterial, half: float, edge: float,
             barrier: BarrierProfile) -> PBRMesh:
    """A kerb along each edge, and the railing standing on it.

    The kerb is swept the whole length; the railing is bars swept the same way
    with posts at intervals holding them up. A solid barrier is the kerb alone.
    """
    parts = [_parapet(line, right, up, material, half, edge,
                      barrier.kerb, barrier.width)]
    if not barrier.solid:
        parts.append(_rails(line, right, up, material, half, edge, barrier))
        posts = _posts(line, right, up, material, half, edge, barrier)
        if posts is not None:
            parts.append(posts)
    return _merge(parts, material)


def _rail_heights(barrier: BarrierProfile) -> list:
    """Where each bar of the railing runs, above the carriageway.

    Evenly from just above the kerb to the top of the barrier, the topmost bar
    landing exactly on the height the barrier is built to.
    """
    span = float(barrier.height) - float(barrier.kerb)
    count = max(1, int(barrier.rails))
    return [float(barrier.kerb) + span * (at + 1) / count for at in range(count)]


def _rails(line: np.ndarray, right: np.ndarray, up: np.ndarray,
           material: PhysicalMaterial, half: float, edge: float,
           barrier: BarrierProfile) -> PBRMesh:
    """The horizontal bars, swept along the line the way the kerb is."""
    thick = float(barrier.rail_depth)
    middle = half - float(barrier.width) / 2.0
    bars = []
    for height in _rail_heights(barrier):
        low, high = edge + height - thick / 2.0, edge + height + thick / 2.0
        for side in (-1.0, 1.0):
            near, far = side * (middle - thick / 2.0), side * (middle + thick / 2.0)
            bars.append(_swept(line, right, up, material,
                               [(far, low), (far, high), (near, high), (near, low)],
                               closed_ends=True))
    return _merge(bars, material)


def _posts(line: np.ndarray, right: np.ndarray, up: np.ndarray,
           material: PhysicalMaterial, half: float, edge: float,
           barrier: BarrierProfile) -> Optional[PBRMesh]:
    """The uprights the bars are carried on, every ``post_spacing`` along."""
    spacing = float(barrier.post_spacing)
    if spacing <= 0.0:
        return None
    steps = np.linalg.norm(np.diff(line, axis=0), axis=1)
    station = np.concatenate([[0.0], np.cumsum(steps)])
    wanted = np.arange(0.0, float(station[-1]) + spacing, spacing)
    at = np.unique(np.clip(np.searchsorted(station, wanted), 0, len(line) - 1))
    middle = half - float(barrier.width) / 2.0
    width = float(barrier.post_width)
    standing = []
    for index in at:
        for side in (-1.0, 1.0):
            standing.append(_upright(
                line[index], right[index], up[index], side * middle, width,
                edge + float(barrier.kerb), edge + float(barrier.height),
                material))
    if not standing:
        return None
    return _merge(standing, material)


def _upright(centre: np.ndarray, right: np.ndarray, up: np.ndarray,
             lateral: float, width: float, low: float, high: float,
             material: PhysicalMaterial, along: Optional[float] = None) -> PBRMesh:
    """A small box in the road's own frame, ``lateral`` out and ``low`` to
    ``high`` up.

    A barrier post and a tunnel luminaire are the same shape of thing: something
    small placed against the road rather than against the world's axes, so it
    leans with a banked deck instead of standing out of it. ``along`` is how
    long it is in the road's direction, and defaults to square.
    """
    forward = np.cross(right, up)
    length = float(np.linalg.norm(forward))
    forward = forward / length if length > 1e-9 else np.array([0.0, 0.0, 1.0])
    edge = width / 2.0
    reach = (width if along is None else float(along)) / 2.0
    plan = [(-edge, -reach), (edge, -reach), (edge, reach), (-edge, reach)]
    positions = np.asarray([
        centre + right * (lateral + across) + forward * ahead + up * height
        for height in (high, low)
        for across, ahead in plan])
    sides = []
    for i in range(4):
        j = (i + 1) % 4
        sides += [i, j, i + 4, j, j + 4, i + 4]
    sides += [0, 2, 1, 0, 3, 2]                  # the cap
    sides += [4, 5, 6, 4, 6, 7]                  # and the foot
    return _mesh(positions, np.asarray(sides, dtype=np.uint32), material)


def _fill(line: np.ndarray, right: np.ndarray, up: np.ndarray,
          ground: HeightFn, causeway: CausewayProfile, half: float,
          edge: float, material: PhysicalMaterial) -> PBRMesh:
    """The body of a causeway: down one face, under the road, up the other.

    The section is not constant, because the depth is not: each point is taken
    down to whatever the land is doing beneath it, and leans out with that
    depth. So the sweep is built row by row rather than from one profile.
    """
    depth = np.maximum(
        line[:, 1] + edge + causeway.embedment
        - np.asarray(ground(line[:, 0], line[:, 2]), dtype='d').ravel(),
        causeway.lip)
    out = half + causeway.batter * depth
    #: Left top, left foot, right foot, right top -- open where the road closes it.
    lateral = np.stack([np.full(len(line), -half), -out, out,
                        np.full(len(line), half)], axis=-1)
    vertical = np.stack([np.full(len(line), edge), edge - depth,
                         edge - depth, np.full(len(line), edge)], axis=-1)
    positions = (line[:, None, :] + right[:, None, :] * lateral[:, :, None]
                 + up[:, None, :] * vertical[:, :, None]).reshape(-1, 3)
    indices = np.concatenate([
        _strip(len(line), 4),
        _cap(np.arange(4), flip=True),
        _cap(np.arange(4) + (len(line) - 1) * 4, flip=False)])
    # The section runs left top, left foot, right foot, right top, which turns
    # the same way :func:`_swept` has to correct for: wound as written, the
    # flanks of the fill face into it and a renderer lights them from behind.
    indices = _wound(indices, _turns_left(
        np.stack([lateral[0], vertical[0]], axis=-1)))
    return _mesh(positions, indices, material)


def _line(points: Any, what: str) -> np.ndarray:
    line = np.asarray(points, dtype='d').reshape(-1, 3)
    if len(line) < 2:
        raise ValueError("%s needs a centreline of at least two points" % (what,))
    return line


def _swept(line: np.ndarray, right: np.ndarray, up: np.ndarray,
           material: PhysicalMaterial, section: Any,
           closed_ends: bool = False,
           shade: Optional[np.ndarray] = None,
           sky: Optional[np.ndarray] = None,
           facing: str = OUTWARD) -> PBRMesh:
    """Sweep a (K,2) lateral/vertical section along a framed centreline.

    ``shade`` is an optional per-point brightness the whole ring takes, which is
    how a bore carries its own darkness, and ``sky`` how much of the outdoors
    still reaches each point -- the fourth channel of the same vertex colour,
    read as occlusion.

    ``facing`` is which side of the surface is the one that will be looked at:
    :data:`OUTWARD` for a wall, a deck or a pier, :data:`INWARD` for the lining
    of a bore, which is only ever seen from the carriageway running through it.
    The triangles are wound to suit, so a section written in whichever order
    reads best -- and mirrored to build the other side of the road, which
    reverses it -- still comes out facing the way it is meant to. Wound the
    other way it is given normals pointing into the solid and a renderer lights
    it from behind, so the surface is unlit whatever the sun is doing.
    """
    section = np.asarray(section, dtype='d').reshape(-1, 2)
    ring = len(section)
    lateral = section[:, 0][None, :, None]
    vertical = section[:, 1][None, :, None]
    positions = (line[:, None, :] + right[:, None, :] * lateral
                 + up[:, None, :] * vertical).reshape(-1, 3)
    indices = _strip(len(line), ring)
    if closed_ends:
        indices = np.concatenate([
            indices,
            _cap(np.arange(ring), flip=True),
            _cap(np.arange(ring) + (len(line) - 1) * ring, flip=False)])
    indices = _wound(indices, _turns_left(section) == (facing == OUTWARD))
    colors = None
    if shade is not None:
        colors = np.ones((len(line) * ring, 4), dtype='f')
        colors[:, :3] = np.repeat(shade, ring)[:, None]
        if sky is not None:
            colors[:, 3] = np.repeat(sky, ring)
    return _mesh(positions, indices, material, colors=colors)


def _turns_left(section: np.ndarray) -> bool:
    """Whether a section is written anticlockwise in its own plane.

    The shoelace area of the section, closed back to its first point. A sweep's
    faces come out pointing away from the solid when the section runs the other
    way, which is what :func:`_swept` uses this to settle.
    """
    lateral, vertical = section[:, 0], section[:, 1]
    return bool(float(np.dot(lateral, np.roll(vertical, -1))
                      - np.dot(vertical, np.roll(lateral, -1))) > 0.0)


def _wound(indices: np.ndarray, other_way: bool) -> np.ndarray:
    """The same triangles, wound the other way round when asked."""
    if not other_way:
        return indices
    found: np.ndarray = indices.reshape(-1, 3)[:, ::-1].ravel()
    return found


def _strip(rows: int, ring: int) -> np.ndarray:
    """Triangles joining consecutive rings of a sweep."""
    row = np.arange(rows - 1)[:, None] * ring
    column = np.arange(ring - 1)[None, :]
    a = (row + column).ravel()
    b, c = a + 1, a + ring
    d = c + 1
    return np.stack([a, b, c, b, d, c], axis=-1).ravel().astype(np.uint32)


def _cap(loop: np.ndarray, flip: bool) -> np.ndarray:
    """A fan closing one end of a sweep, over a section of three or more."""
    if len(loop) < 3:                            # pragma: no cover - degenerate
        return np.zeros(0, dtype=np.uint32)
    fan = np.stack([np.full(len(loop) - 2, loop[0]), loop[1:-1], loop[2:]],
                   axis=-1)
    if flip:
        fan = fan[:, ::-1]
    return fan.ravel().astype(np.uint32)


def _arch(half_width: float, clearance: float, segments: int,
          foot: float = 0.0, floor: bool = False) -> list:
    """A bore's section: up one springing, over the crown, down the other.

    A half-ellipse of ``half_width`` by ``clearance``, which gives a bore that
    is as wide as it needs at the road and as tall as it needs at the crown
    without either dimension driving the other, with ``foot`` of straight wall
    under each springing so the lining meets the carriageway rather than
    stopping at it, and ``floor`` closing it across the bottom.
    """
    angle = np.linspace(np.pi, 0.0, max(int(segments), 3) + 1)
    curve = [(float(half_width * np.cos(t)), float(clearance * np.sin(t)))
             for t in angle]
    if foot <= 0.0:
        return curve
    walled = [(-half_width, -foot)] + curve + [(half_width, -foot)]
    # Closed by returning to where it started, which makes the sweep a tube
    # rather than a vault.
    return walled + [walled[0]] if floor else walled


def _portal_face(section: list, half: float, crown: float,
                 foot: float) -> "tuple[list, list]":
    """The arch, and the rectangle a portal's face carries it in.

    A portal stands in a **cut face**: the ground is dug back to it, and the
    wall is what holds the cut and carries the arch. So the outside of the face
    is a rectangle -- a flat top and two uprights -- and not a larger arch. It
    is also what makes the mouth meet the ground cleanly: a hillside sampled on
    a grid metres wide cannot come down to a curve, and a band that follows the
    arch leaves the cut face of the ground showing in slivers either side of it.

    Each point of the arch goes out along its own ray to the wall's edge, so the
    face is one quad per facet of the arch and meets it exactly. Where two
    facets land on different edges of the rectangle the corner between them is
    carried too, against the arch point they share.

    :returns: ``(inner, outer)`` -- the arch as the face carries it, and the
        wall's own outline, point for point.
    """
    inner: list = []
    outer: list = []
    for point in section:
        placed, edge = _onto_face(point, half, crown, foot)
        if inner:
            corner = _corner_between(outer[-1], placed, half, crown, foot)
            if corner is not None:
                inner.append(inner[-1])
                outer.append(corner)
        inner.append(point)
        outer.append(placed)
    return inner, outer


def _onto_face(point: "tuple[float, float]", half: float, crown: float,
               foot: float) -> "tuple[tuple[float, float], tuple[int, int]]":
    """One section point pushed out to the wall, and which edge it landed on."""
    lateral, vertical = point
    across = half / abs(lateral) if lateral else math.inf
    along = (crown / vertical if vertical > 0
             else foot / abs(vertical) if vertical < 0 else math.inf)
    reach = min(across, along)
    edge = ((int(math.copysign(1, lateral)), 0) if across <= along
            else (0, int(math.copysign(1, vertical))))
    return (lateral * reach, vertical * reach), edge


def _corner_between(before: "tuple[float, float]",
                    after: "tuple[float, float]", half: float, crown: float,
                    foot: float) -> "Optional[tuple[float, float]]":
    """The corner of the wall two points cross, or None where they share an edge.

    Read off the points themselves rather than carried along: a point is on an
    upright where it stands at the wall's own half-width, and on the top or the
    bottom where it stands at the wall's height.
    """
    def edges(point: "tuple[float, float]") -> set:
        lateral, vertical = point
        found = set()
        if abs(abs(lateral) - half) < 1e-9:
            found.add(('x', math.copysign(1, lateral)))
        if abs(vertical - crown) < 1e-9:
            found.add(('y', 1.0))
        elif abs(vertical + foot) < 1e-9:
            found.add(('y', -1.0))
        return found

    first, second = edges(before), edges(after)
    if first & second:
        return None
    upright = next((one for one in first | second if one[0] == 'x'), None)
    level = next((one for one in first | second if one[0] == 'y'), None)
    if upright is None or level is None:
        return None
    return (upright[1] * half, crown if level[1] > 0 else -foot)


def _ring(centre: np.ndarray, right: np.ndarray, up: np.ndarray,
          inner: list, outer: list, material: PhysicalMaterial,
          outwards: float) -> PBRMesh:
    """A flat band between two sections, standing square across the road.

    The portal's face: the hillside side of the bore, standing round the arch
    as a headwall rather than as the cut edge of a hole.
    """
    def place(section: list) -> np.ndarray:
        lateral = np.asarray([p[0] for p in section])[:, None]
        vertical = np.asarray([p[1] for p in section])[:, None]
        placed: np.ndarray = (centre[None, :] + right[None, :] * lateral
                              + up[None, :] * vertical)
        return placed

    positions = np.concatenate([place(inner), place(outer)])
    count = len(inner)
    a = np.arange(count - 1)
    b, c = a + 1, a + count
    d = c + 1
    quads = (np.stack([a, c, b, b, c, d], axis=-1) if outwards > 0
             else np.stack([a, b, c, b, d, c], axis=-1))
    triangles = quads.reshape(-1, 3)
    # A corner of the face is carried against one point of the arch, repeated
    # in its own slot, so the quad that turns it has two corners in the same
    # place: half of it is a triangle and the other half has no area.
    corners = positions[triangles]
    area = np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0],
                                   corners[:, 2] - corners[:, 0]), axis=1)
    return _mesh(positions, triangles[area > 1e-9].ravel().astype(np.uint32),
                 material)


def _piers(line: np.ndarray, right: np.ndarray, up: np.ndarray,
           ground: HeightFn, bridge: BridgeProfile, half: float,
           soffit: float, material: PhysicalMaterial) -> Optional[PBRMesh]:
    """A blade of concrete every ``pier_spacing`` from the soffit to the ground.

    The two ends are abutments -- wider, because that is where the deck is
    carried onto the land, and kept however short they are. Between them a pier
    is placed at each interval and dropped to whatever the ground is doing
    beneath it, so a span over a sloping valley has piers of the lengths that
    valley calls for.

    Nothing at all is built where the ground has come up past the soffit: a deck
    landing into a hillside is carried by the hill, and the alternative is a
    block standing in the road.
    """
    steps = np.linalg.norm(np.diff(line, axis=0), axis=1)
    station = np.concatenate([[0.0], np.cumsum(steps)])
    length = float(station[-1])
    wanted = list(np.arange(bridge.pier_spacing, length, bridge.pier_spacing))
    at = np.searchsorted(station, [0.0] + wanted + [length])
    at = np.unique(np.clip(at, 0, len(line) - 1))

    blades = []
    for index in at:
        ends = index in (0, len(line) - 1)
        width = bridge.pier_width + (bridge.abutment_width if ends else 0.0)
        top = float(line[index, 1] + soffit)
        floor = float(np.asarray(ground(np.array([line[index, 0]]),
                                        np.array([line[index, 2]]))).ravel()[0])
        standing = top - floor
        if standing <= 0.0 or (not ends and standing < bridge.minimum_pier):
            continue
        blades.append(_blade(line[index], right[index], up[index],
                             min(width, half * 2.0), bridge.pier_length,
                             top, floor, material))
    if not blades:
        return None
    return _merge(blades, material)


def _blade(centre: np.ndarray, right: np.ndarray, up: np.ndarray,
           width: float, length: float, top: float, floor: float,
           material: PhysicalMaterial) -> PBRMesh:
    """One pier: a box across the road, from the soffit down to the ground."""
    along = np.cross(right, (0.0, 1.0, 0.0))
    norm = float(np.linalg.norm(along))
    along = along / norm if norm > 1e-9 else np.array([0.0, 0.0, 1.0])
    half_w, half_l = width / 2.0, length / 2.0
    corners = [(-half_w, -half_l), (half_w, -half_l),
               (half_w, half_l), (-half_w, half_l)]
    plan = np.array([centre + right * u + along * v for u, v in corners])
    upper = plan.copy()
    upper[:, 1] = top
    lower = plan.copy()
    lower[:, 1] = floor
    positions = np.concatenate([upper, lower])
    sides = []
    for i in range(4):
        j = (i + 1) % 4
        sides += [i, j, i + 4, j, j + 4, i + 4]
    sides += [0, 2, 1, 0, 3, 2]                  # the top, closing the box
    sides += [4, 5, 6, 4, 6, 7]                  # and the foot
    return _mesh(positions, np.asarray(sides, dtype=np.uint32), material)


def _merge(meshes: list, material: PhysicalMaterial) -> PBRMesh:
    """Several parts of one structure as a single mesh."""
    positions, indices, offset = [], [], 0
    for mesh in meshes:
        positions.append(mesh.positions)
        indices.append(np.asarray(mesh.indices) + offset)
        offset += len(mesh.positions)
    return _mesh(np.concatenate(positions),
                 np.concatenate(indices).astype(np.uint32), material)


def _gloom(line: np.ndarray, tunnel: TunnelProfile, ring: int) -> np.ndarray:
    """How bright the lining is at each point along a bore.

    Full daylight at either portal, falling to ``gloom`` ``daylight`` metres in.
    A bore shorter than twice that never goes fully dark, because the light from
    each end meets in the middle -- which is what a short one looks like.
    """
    steps = np.linalg.norm(np.diff(line, axis=0), axis=1)
    station = np.concatenate([[0.0], np.cumsum(steps)])
    from_end = np.minimum(station, station[-1] - station)
    reach = max(float(tunnel.daylight), 1e-6)
    lit = np.clip(1.0 - from_end / reach, 0.0, 1.0)
    return np.asarray(tunnel.gloom + (1.0 - tunnel.gloom) * lit, dtype='d')


def _mesh(positions: np.ndarray, indices: np.ndarray,
          material: PhysicalMaterial, colors: Optional[np.ndarray] = None) -> PBRMesh:
    points = np.ascontiguousarray(positions, dtype='f')
    return PBRMesh(positions=points, normals=estimate_normals(points, indices),
                   indices=indices, appearance=Appearance(material=material), colors=colors)
