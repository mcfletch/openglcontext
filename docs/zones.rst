Zones
=====

.. rst-class:: introduction

A zone is a region of space with settings that hold inside it: the image-based
lighting of a room instead of the sky's, a lamp that lights only its own room,
birdsong heard only in the forest, the reverb of a tunnel, gravity inside a
volume. This page shows how to use zones, from code and from a glTF file.
:doc:`zones-internals` describes how the renderer implements them, and
:doc:`extensions/OGLC_zone` is the specification of the glTF extension.

.. contents:: On this page
   :local:
   :depth: 1

What a zone does
----------------

A ``Zone`` node is a shape -- a box, sphere, capsule or cylinder -- placed by
the transforms above it, and a list of settings. Each setting applies to its
own subject:

.. list-table::
   :header-rows: 1
   :widths: 22 20 58

   * - Setting
     - Subject
     - Inside the zone
   * - ``ZoneEnvironment``
     - each drawn fragment
     - The environment (image-based) lighting is scaled by ``intensity``, or
       taken from a probe captured inside the zone.
   * - ``ZoneLights``
     - each drawn object
     - The named lights light the object. Outside every zone naming them they
       light nothing.
   * - ``ZoneAudio``
     - the camera
     - The named emitters are heard, fading out over the zone's ``blend``.
   * - ``ZoneReverb``
     - the camera
     - Everything heard carries the zone's reverb.
   * - ``ZoneWalkPace``
     - the walking avatar
     - The avatar's walk and run speeds are ``factor`` times their outdoor value, eased in over a third of a second
       (``OGLC_zone`` ``walkPace``).
   * - ``ZoneVisibility``
     - the camera
     - The named nodes are drawn (``visible`` true) or hidden (false).
   * - ``ZoneMirrors``
     - the camera
     - The named mirrors draw their reflection. Not enabled, it stops every
       other mirror's reflection.
   * - ``ZoneGravity``
     - each physics body
     - The body feels the zone's gravity.

The environment is tested per fragment, so a wall that is one mesh with its
inside face in a room's zone and its outside face in the street is lit by the
room on one face and the sky on the other.

``priority`` decides between overlapping zones: the higher one wins, and a tie
goes to the smaller zone, the more specific one. ``blend`` is how many metres
beyond the shape a zone's effect takes to fade to nothing, so a doorway or a
tunnel's portal changes gradually. A zone with no ``blend`` has a hard edge
2 mm outside its shape (``zones.EDGE``), so a room's floor that lies on the
bottom face of the room's zone is inside it. Each kind of setting is decided
on its own, so one zone can decide an object's lighting while another decides
what the camera hears.

A setting whose ``enabled`` is false switches its kind off inside the zone:
``ZoneLights(enabled=False)`` turns off every light for what is inside,
except a light a zone names.

.. _zones-demo:

The demo
--------

.. code-block:: bash

   oglc-zones

A marble courtyard under the sky, and two roofed rooms off it, each a zone.
The west room's zone scales the sky's light to ``0.15`` and names the warm
lamp hanging in it; the east room's zone captures a probe from inside the room
and names a cool lamp. Each lamp lights its own room and nothing in the
courtyard. A gold statue in the east room is shown only from inside that room:
a ``ZoneVisibility`` in a zone covering the whole court hides it, and one in
the room, at a higher priority, shows it. ``z`` takes the rooms' zones away and
puts them back, and ``t`` shows the statue from everywhere.
``OpenGLContext.bin.zones_demo.ZoneCourt`` builds the scene, and the
:doc:`zones_demo tutorial <tutorials/world/zones_demo>` walks through it.
``oglc-audio-demo`` uses zones for its areas' ambience and reverb (see
:ref:`Sound <audio-demos>`).

Zones from code
---------------

.. code-block:: python

   from OpenGLContext.scenegraph.basenodes import (
       AudioEmitter, AudioSource, SpotLight, Transform, Zone, ZoneAudio,
       ZoneEnvironment, ZoneLights, ZoneReverb,
   )

   door_light = SpotLight(location=(22.75, 6.0, 0), direction=(-1, -0.2, 0),
                          cutOffAngle=1.2, beamWidth=0.2, shadows=True)
   fountain = AudioEmitter(type='global', sources=[
       AudioSource(url=['sounds/fountain.ogg'], loop=True, autoplay=True)])

   hall = Transform(translation=(7.3, 6.6, 0.0), children=[
       Zone(size=(29.6, 10.2, 19.06), blend=1.0, settings=[
           ZoneEnvironment(capture=True),
           ZoneLights(lights=[door_light]),
           ZoneAudio(emitters=[fountain]),
           ZoneReverb(level=0.3, decay=2.4, damping=0.35),
       ])])

   scene.children = [hall, door_light, fountain, building]

The zone goes anywhere in the scenegraph; its transform places it. The lights
and emitters it names stay where they are in the scene. A zone moved at
runtime, or with a field of it or of one of its settings set, is placed again
on the next frame, and the lighting, lights, sound, visibility and mirrors
follow it from that frame; only the objects near the zone are classified
again. Gravity follows it too where the physics world is kept in step with
the render pass's zones (see `Gravity`_). Change a setting by setting its field (``setting.intensity = 0.5``) or
by giving the zone a new ``settings`` list; appending to the list is seen too.

Zones in a glTF file
--------------------

A glTF node carrying ``OGLC_zone`` loads as a ``Zone`` under that node's
``Transform``. The shape comes from the document's shape table:
``KHR_implicit_shapes`` in a glTF 2.0 file, or the core ``shapes`` array in
glTF 2.1.

.. code-block:: json

   {"name": "naos-interior", "translation": [7.3, 6.6, 0.0],
    "extensions": {"OGLC_zone": {
      "shape": 0, "blend": 1.0,
      "environment": {"capture": true},
      "reverb": {"level": 0.3, "decay": 2.4},
      "extensions": {"KHR_lights_punctual": {"nodes": [5]}}}}}

Each entry of ``extensions`` is that extension's scene-level block, or
``false`` to switch the extension off inside the zone. The loaded scene lists
its zones in ``GLTFScene.zones``. The specification, with complete 2.0 and 2.1
examples, is :doc:`extensions/OGLC_zone`.

The extensions the loader reads in a zone are ``KHR_lights_punctual``,
``KHR_audio_emitter``, ``KHR_node_visibility``, ``OGLC_hook`` (the ``mirror``
kind), ``OMI_physics_gravity`` and ``EXT_lights_image_based``. A name nothing reads is logged once and the
zone's other settings still apply. An application reads another extension in
zones by registering a reader:

.. code-block:: python

   from OpenGLContext.loaders.gltf import zoning
   from OpenGLContext.scenegraph.zone import ZoneReverb

   @zoning.register_scoped('GAME_acoustics')
   def acoustics(block, reading):
       return ZoneReverb(level=float(block.get('wet', 0.4)))

A reader returns a setting node, or None. ``reading`` gives it the document,
the zone, and the scenegraph nodes built for the document's node, light and
emitter indices. ``reading.values`` is a
``loaders.documentvalues.DocumentValues`` for reading the block's numbers,
flags and vectors: a value it cannot use is logged once for the document and
the reader's default is used. An exception out of a reader is logged and that
extension is left out of the zone.

A value in the zone's own block that is no number of the right kind is logged
once and left at its default -- ``priority`` 0, ``blend`` 0, an
``environment`` ``intensity`` of 1, the reverb's 0.4, 1.5 s and 0.4 -- and a
value outside its range is the nearer end of it: a ``blend`` or an
``intensity`` below 0 is 0, and a reverb ``level`` or ``damping`` is held
between 0 and 1. A shape that is not a zone's -- a box without three sizes, a
negative or non-finite dimension -- is logged, and the node is no zone. The
document loads either way.

Environment lighting
--------------------

``ZoneEnvironment(intensity=0.12)`` scales the scene's environment inside the
zone. It is the cheap way to darken a roofed room, and it works with any
environment mode, including ``analytic`` and ``off`` (where it scales the flat
ambient).

``ZoneEnvironment(capture=True)`` lights the zone by what can be seen from
inside it. The renderer draws the scene into a cube from ``captureCentre``
(in the zone's own frame, its centre by default) and convolves it into a probe,
which replaces the scene's environment inside the zone. A room lit through one
door is then dark with a bright doorway, and its metals and water reflect the
room rather than the sky. ``intensity`` scales the captured probe.
``captureSize`` is the width in texels of each face of the capture, 0 taking the
probe's own 128; a request is rounded down to a power of two from 32 to 512, and
a face of 64 costs a quarter of the memory of one of 128. A
:doc:`light-probe grid <probegrid>` lights what a zone's capture leaves.

A probe is captured at one point, so a surface cannot read it by the direction it reflects alone: that would put
everything the room holds at infinity, and a ball standing by a wall would reflect the room as the centre sees it.
Where a zone is a box or a sphere and holds a probe of its own, a surface inside it follows its reflected ray to where
the ray leaves the zone's shape (the walls the capture saw) and reads the probe towards that point from
``captureCentre``. The shape should be the room, so that its faces are the walls. Reflections of what is inside the room,
the balls on a hall's floor, are small objects in the probe and are not put in the right place by this: they are what
``screenSpaceReflections`` draws. The diffuse light of the probe is read by direction, and the WebGPU pass reads both by
direction.

A captured zone is drawn:

- when something it lights is first drawn, twice: the first capture draws the
  zone's own surfaces with no environment light, only direct light and what is
  seen through its openings, and the second draws them lit by the first, one
  bounce more;
- once more the first time the camera is inside it, since a streamed world may
  not have loaded what surrounds a zone until the camera is near it.

At most one zone is captured a frame, nearest to the camera first. Each
capture is six draws of the scene into a cube of ``captureSize`` texels a face (128 by default); ``zoneCaptureFaces``
(``OPENGLCONTEXT_ZONE_CAPTURE_FACES``) spreads one capture over several
frames, from 6 faces a frame down to 1.

Captures need the ``full`` environment probe and a GL 4.0 driver (or
``ARB_texture_cube_map_array``), since a zone's probe is a layer of the
cube-map array the scene's probe is kept in. Elsewhere a capturing zone scales
the scene's environment by its ``intensity`` instead.

A zone can also be lit by a probe the file ships already convolved: an
``EXT_lights_image_based`` light, named in the zone's ``extensions`` block as
``{"light": n}`` (``ZoneEnvironment(light=...)`` from code), which the
loader makes an :ref:`ImageBasedLight <image-based-light-node>` node of. It is uploaded
into its layer the first time the zone is needed and nothing is drawn, which
is how a baked world should carry its places' environments (see
:ref:`Baking zone lights <zone-bake>`). A scene's own
``{"light": n}`` lights everything no zone covers. A four-channel PNG face is
read as RGBD HDR, other images as the values they hold.

Lightmaps and light grids are not scaled by a zone: a bake already holds its
own occlusion.

Lights
------

A light a ``ZoneLights`` names lights an object only where the object is
inside or crossing a zone that names it, so a room's lamp does not light the
far side of its wall. The decision is per object: a floor that runs from one
room into another is lit by both rooms' lights. Copies of one mesh that are lit
by different lamps are drawn in different instanced draws. ``ZoneLights(enabled=False)``
turns the other lights off only for an object wholly inside the zone; one that
crosses its surface keeps them.

A shadow-casting light that zones name draws its shadow map only while one of
those zones -- its shape and its blend band -- is inside some view's
frustum, so a level with a lamp in every room pays for the shadows of the
rooms in view. Every light keeps its shadow map on a frame that may draw
planar reflections, since a mirror can show a room no view does.

Sound
-----

An emitter a ``ZoneAudio`` names is heard only while the camera is in a zone
naming it, and fades out over the zone's ``blend``. Several zones can name one
emitter -- birdsong in every stretch of forest along a road -- and it plays at
the share of those zones the camera is in. An emitter no zone names is heard
as it would be in a scene with no zones.

``ZoneReverb`` gives everything heard the reverb of the place: ``level`` from
0 to 1, ``decay`` in seconds (the time a sound takes to fall by 60 dB) and
``damping`` from 0 to 1. The reverb fades in over the zone's ``blend``; see
:ref:`audio-areas` for background sound in general, and
``omi_audio.reverb`` for the reverb itself.

Visibility and mirrors
----------------------

``ZoneVisibility(nodes=[...], visible=True)`` draws the nodes only for a
camera inside the zone: the contents of a room nobody can see from outside.
With ``visible`` false the nodes are hidden from a camera inside. Each view
decides for its own camera.

A hidden node is not drawn, casts no shadow and chooses no level of detail, so
a room nobody can see costs close to nothing. Name one group per room or per
area that is out of sight together, and leave out of it whatever casts the
shadows seen from elsewhere, such as the walls that keep the sun off a floor.

``ZoneMirrors(nodes=[...])`` lets the named mirrors draw their reflection
only for a camera inside the zone, which saves a mirror's scene draw while no
one can see it. ``ZoneMirrors(enabled=False)`` stops every other mirror's
reflection for a camera inside. A mirror seen in another mirror is judged by
where the viewer stands, not by the reflected camera behind the mirror. A
mirror with no reflection reflects the environment probe. See
:doc:`reflections`.

Gravity
-------

A ``ZoneGravity`` is an ``OMI_physics_gravity`` volume over the zone's shape:
``type`` ``directional`` (along ``direction``) or ``point`` (towards
``center``), both in the zone's own frame, with ``gravity`` in metres per
second squared and ``replace`` and ``stop`` as the extension defines them.
:func:`OpenGLContext.physics.zones.gravity_zones` turns placed zones into the
service's ``GravityZone`` records, and
:func:`~OpenGLContext.physics.zones.scene_zones` places the zones of a scene as
it is when called, following the children a node draws: a ``Switch``'s chosen
node and each of an LOD's levels.

``Physics.zones_changed(zones)``, which the render pass calls each frame with
the zones as placed now, replaces the world's zone gravity when a zone carrying
gravity has moved, been edited, come or gone, and leaves zones the application
added itself (``add_gravity_zone``). Walking (``PhysicsWalkMixin``) gives it
the scene's zones when the avatar is made.

.. _zone-bake:

Baking zone lights
------------------

``OpenGLContext.passes.zonebake.bake_zone_lights(context)`` captures every
capturing zone once and returns what it captured, so a world can ship its
zones' environments as ``EXT_lights_image_based`` lights instead of drawing
them while it is played. It stands the camera at each zone's capture point and
draws frames until the zone's captures are finished, 40 frames at most
(``frames_per_zone``), then reads the probe layer back. Each result is a
``BakedZoneLight``: the ``Zone`` node, the six irradiance faces and the
prefiltered mips, in linear light.

.. code-block:: python

   from OpenGLContext.context import Context
   from OpenGLContext.passes.zonebake import bake_zone_lights

   class Baker(Context):
       api = 'gl'                            # baking draws with the OpenGL pass
       windowSystemName = 'offscreen'
       renderer = 'pbr'
       def OnInit(self):
           self.sg = sceneGraph(children=[sky, sun, world])

   with Baker(size=(256, 256), ibl='full') as context:
       lights = bake_zone_lights(context, before_frame=stream_around)

The context needs the PBR renderer and the ``full`` probe, asked for on the
class and the definition as above. ``before_frame(eye)`` is called before
every frame, which is where a streamed world loads what surrounds the camera.
A capturing zone placed on the way, once its tiles have loaded, is baked after
the ones already planned. The scheduling is ``ZoneBakePlan``, which holds no GL.
OpenGLContext-editor's ``bake_probes`` writes the results into a baked world's
zones document.

Zones in a streamed world
-------------------------

A 3D Tiles world carries its zones as a glTF document beside its tileset,
named in the tileset's extras:

.. code-block:: json

   "extras": {"zones": {"document": "zones.gltf"}}

``TilesTerrain`` loads the document once and keeps it mounted beside the
tiles, so a zone that runs through many tiles is never unloaded with one of
them. The name must resolve under the tileset's directory, or on its origin
for a served world. A document that is outside that reach, or does not load,
is logged as a warning and the world is built without zones. ``TilesTerrain.zones`` is the loaded scene. ``OpenGLContext_editor``'s
``ZonesLayer`` writes the document when a world is baked; see :doc:`baking`.

Writing zones
-------------

``GLTFWriter.add_zone`` writes a zone node; ``to_gltf`` gives the document as
JSON text when it holds no mesh data:

.. code-block:: python

   from OpenGLContext.loaders.gltf.writer import (
       GLTFWriter, GlobalSound, ZoneNode, zone_box)

   birds = GlobalSound('birdsong', 'audio/birdsong.wav', gain=0.45)
   writer = GLTFWriter()
   writer.add_zone(ZoneNode('forest-1', zone_box((40.0, 12.0, 80.0)),
                            translation=(10.0, 2.0, -5.0), blend=3.0,
                            reverb={'level': 0.2, 'decay': 0.8},
                            sounds=(birds,)))
   open('zones.gltf', 'wb').write(writer.to_gltf())

The shape joins the document's ``KHR_implicit_shapes`` table, and each
``GlobalSound`` is written once as a global ``KHR_audio_emitter`` emitter,
however many zones play it. The audio files themselves are the caller's to
write beside the document; ``omi_audio``'s ``Clip.wav_bytes()`` makes one from
samples.

``mirrors`` on a ``ZoneNode`` names the nodes, already written to the same
document, whose mirrors draw their reflection only for a camera inside the
zone (``ZoneMirrors``). ``write_glb`` takes the nodes and the zones together
and writes the zones after the nodes, so a zone may name any of them:

.. code-block:: python

   from OpenGLContext.loaders.gltf.writer import SceneNode, ZoneNode, write_glb, zone_box

   river = SceneNode(mesh=water_mesh, name='river-0')
   bank = ZoneNode('river-bank', zone_box((60.0, 8.0, 30.0)), translation=(0.0, 1.0, 20.0),
                   mirrors=(river,))
   write_glb([river, bank], path='river.glb')

A mirror drawn for a camera in no zone that names it reflects the environment
probe instead, so a river in a trench draws the town a second time only where
a viewer can see its surface.

``shows`` and ``hides`` on a ``ZoneNode`` name nodes (``KHR_node_visibility``
in the zone's block) that are drawn only for a camera inside the zone, or drawn
except for one; ``lights`` names nodes carrying a ``PunctualLight`` that light
what is inside the zone. The nodes are named by identity and given their
indices when the document is made, so they may be written after the zone. A
zone shows or hides, not both.

A zone can be placed inside a hierarchy: a ``SceneNode`` with ``zone`` set is
that zone, placed by the node's own transform and its parents'. A
``SceneNode`` with ``visible=False`` starts hidden, and a zone under it is not
in force until the node is shown. A building whose door opens writes its
interior as nodes the zones show, and the zones that show it from the street
as children of the door-open node:

.. code-block:: python

   from OpenGLContext.loaders.gltf.writer import (
       GLTFWriter, PunctualLight, SceneNode, ZoneNode, zone_box)

   interior = SceneNode(mesh=rooms, name='interior')
   street_view = SceneNode(name='street-view', translation=(0, 1.5, 9), zone=ZoneNode(
       'street-view', zone_box((6, 3, 16)), priority=2, shows=(interior,)))
   door_open = SceneNode(name='door-open', visible=False, children=[street_view])
   hearth = SceneNode(name='hearth', translation=(0, 1, 0), light=PunctualLight(
       'point', (1.0, 0.6, 0.3), 60.0, range=12.0))
   writer = GLTFWriter()
   writer.add_node(SceneNode(name='tavern', children=[interior, hearth, door_open]))

``SceneNode.lod`` lists a node's coarser levels as ``MSFT_lod`` alternatives, with
``lod_coverage`` giving the share of the window's height at which each level (the
node's own first) takes over, so a node inside a hierarchy can carry a chain of
levels as ``GLTFWriter.add_lod`` writes one at the top.

Showing ``door-open`` (``KHR_animation_pointer`` on its ``visible``, or the
application) puts the street-view zone in force; the interior is drawn for a
camera standing in the zone and for no other. Meshes of several primitives
that two nodes share are written once.

Limits
------

- One object can be reached by at most four zones' environments at once (the
  one it is wholly inside, and three whose edges it crosses). A larger object
  keeps the zones nearest the camera, and says so once in the log at
  ``INFO``. Split a model at a zone boundary where that matters.
- A sphere under an uneven scale becomes an ellipsoid. A capsule or cylinder
  takes its length from the scale along its axis and its radii from the mean of
  the other two scales. An uneven zone is best authored as a box.
- A zone's lights are decided per object, and its environment per fragment.
- A zone's environment applies to what the PBR program draws, which is the one
  program that reads the environment probe. The VRML97 programs read no probe,
  and the splat terrain, vegetation and water shaders light with a sun and a
  hemispheric ambient of their own; a zone's environment does not change them.
- A zone's lights apply to the PBR program and to the VRML97 lighting programs
  (material and per-vertex colour), in the PBR pass and the flat core pass
  alike. The terrain, vegetation and water shaders read no punctual lights, so
  a ``ZoneLights`` changes nothing they draw, and neither does the
  compatibility-profile pass, whose fixed-function lights are switched per
  draw only by their scope and radius.
- Audio has one listener, at the main view's camera.

Examples
--------

The Parthenon model (``parthenon/`` in the workspace) has a zone in each room
of the cella: a captured environment, the room's door light and a stone
reverb. Glisteel's baked worlds carry a zone for every tunnel, causeway, bridge
and wooded stretch of their circuit, each with a captured environment, and
birdsong, surf or a tunnel's reverb; see :doc:`glisteel`.
