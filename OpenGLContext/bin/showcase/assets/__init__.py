"""The content library of the Vulkan showcase scene: cars, vegetation, people, street furniture and signs.

Every function returns an :class:`~OpenGLContext.bin.showcase.assets.kit.Asset`, a ``Transform`` in metres with y up
whose origin is on the ground at the middle of the footprint and whose front faces -Z.  An asset carries

``lights``
    the light nodes it contains (a car's headlamps, a street lamp's luminaire), also in ``named`` by role;
``named``
    every named part: ``car.named['wheel.front.left']`` is a ``Transform`` that can be spun;
``bounds``, ``size``
    the corners of its box in its own space and the extent of it;
``triangles``
    its triangle count;
``material_names``
    the registry names of its materials (``neon:#ff2030``, ``glass.dark``, ``steel.galvanized``), so the scene can
    mark some of them wettable and others not.

The meshes of a kind are made once and shared by every instance: the shapes of two cars of one kind and seed
share their geometry and their appearances, and the renderer draws them as one batch.  Opaque meshes are marked
``static`` for the Vulkan pass's pooled store.

========================  ====================================================================================
module                    functions
========================  ====================================================================================
:mod:`.cars`              ``car(kind, *, paint, seed=0, lights_on=True, underglow=None)`` with kinds
                          ``'lowrider'``, ``'suv'``, ``'pickup'``, ``'sedan'``, ``'police'``
:mod:`.vegetation`        ``palm(seed, height=9.0)``, ``shrub(seed, radius)``, ``hedge(length)``,
                          ``grass_edge(length)``, ``tree(seed)``
:mod:`.people`            ``pedestrian(seed, pose='stand', *, clothing=None)``, ``dog(seed)``, ``cyclist()``,
                          ``rider()``
:mod:`.props`             ``gas_pump(seed)``, ``trash_can()``, ``traffic_cone()``, ``tyre_stack(n)``,
                          ``bollard()``, ``bench()``, ``bus_shelter()``, ``vending_machine()``,
                          ``newspaper_box()``, ``fire_hydrant()``, ``air_conditioner_unit()``,
                          ``traffic_light(arms=2)``, ``road_sign(kind)``, ``cable_span(a, b, sag)``,
                          ``pole_with_wires()``, ``street_lamp(style='cobra', height=8.5, lit=True)``,
                          ``security_floodlight()``, ``shop_window(width, height, lit=True)``,
                          ``bicycle()``, ``motorbike()``, ``dumpster()``, ``pallet_stack()``
:mod:`.signs`             ``lattice_mast(height)``, ``tyre_sign()``, ``price_sign()``, ``neon_sign(text)``
========================  ====================================================================================

:mod:`.sheet` renders contact sheets of them; :mod:`.materials` holds the shared materials and
:mod:`.kit` the geometry tools they are built with.
"""
from __future__ import annotations

from OpenGLContext.bin.showcase.assets import cars, materials, people, props, signs, vegetation
from OpenGLContext.bin.showcase.assets.kit import Asset

__all__ = ['Asset', 'cars', 'materials', 'people', 'props', 'signs', 'vegetation']
