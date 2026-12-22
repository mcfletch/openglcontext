OGLC_hook
=========

.. rst-class:: introduction

A glTF material and node extension that names a *kind* - water, a mirror, a
fire - which the loading application makes something of. A material tagged
``water`` loads as a moving water surface; an object tagged ``fire`` loads
with a flame standing where it stands. The same payload may be written as a
custom property in ``extras``, which is what a Blender custom property
exports as.

This page is the specification: where the tag goes, how it is read, and every
kind OpenGLContext ships with its parameters. :ref:`Engine hooks <hooks>` on
the glTF page is the guide to using and registering kinds, and the pages for
:doc:`water <../water>`, :doc:`reflections <../reflections>` and
:doc:`particles <../particles>` describe what each kind draws.

Status
------

Vendor extension, implemented by OpenGLContext. A kind is a name an
application registers; the kinds below are the ones the engine registers
itself.

Where the tag goes
------------------

On a **material**, the tag says every surface drawn with that material is of
the kind: water, or a mirror. It is called once for each primitive using the
material.

On a **node**, the tag says the object is of the kind: a fire, or an object
that shows only its reflection. It is called once for the node.

Each kind below says which of the two it reads. A kind tagged in a place it
does not read loads as it stands.

Spellings
---------

The value is an object with a ``kind`` and that kind's parameters, or a string
that is the kind alone with every parameter at its default:

.. code-block:: javascript

   // in the holder's extensions -- what a tool writes
   "extensions": {"OGLC_hook": {"kind": "water", "style": "choppy", "depth": 6.0}}

   // in the holder's extras -- what a Blender custom property exports as
   "extras": {"OGLC_hook": {"kind": "water", "style": "choppy"}}

   // either place, the kind alone
   "extras": {"OGLC_hook": "water"}

Where a holder carries both, the ``extensions`` block is read and ``extras``
is not. An object with no ``kind``, or an empty string, is no tag. A document
using the ``extensions`` form lists ``OGLC_hook`` in ``extensionsUsed``; it
does not need to list it in ``extensionsRequired``, since a reader that does
not know it loads the holder as ordinary geometry.

Reading a tag
-------------

- A ``kind`` nothing is registered for loads as ordinary geometry.
- A document names a kind and never names code: an application chooses which
  kinds exist, and the engine's own are a fixed table of names.
  ``OPENGLCONTEXT_GLTF_HOOKS=0`` leaves every tag unread.
- A parameter that is not a finite number where a number is wanted, or is not
  one of a parameter's names, is reported once for the document and takes its
  default. A number outside its range is reported and is the nearer end of
  the range. A misspelled parameter never stops a document loading.
- A kind that fails while loading is logged with the holder it was loading,
  and that holder loads as ordinary geometry; the rest of the document loads.

``water``
---------

Read on a material. Every primitive drawn with the material becomes a surface
whose waves move with the engine clock, and bounds a volume a camera can be
inside. See :doc:`../water`.

.. list-table::
   :header-rows: 1
   :widths: 16 16 14 54

   * - Parameter
     - Type
     - Default
     - Meaning
   * - ``style``
     - string or object
     - ``"still"``
     - ``still``, ``breeze``, ``flowing``, ``choppy`` or ``lake``; or an
       object with ``style`` naming one of those and any of ``amplitude``
       (metres, at least 0), ``wavelength`` (metres, at least 0.01),
       ``speed`` (metres a second), ``steepness`` (at least 0), ``ripple``
       (metres, at least 0.01), ``caustics`` (0 to 1) and ``flow`` (two numbers, the drift in
       metres a second along x and z) over it. An unknown name is ``still``.
   * - ``material``
     - string
     - ``"keep"``
     - ``keep`` shades the surface with the document's material; ``engine``
       replaces it with the engine's water material.
   * - ``medium``
     - string
     - ``"water"``
     - What being inside the volume is like: ``water``, ``slime`` or
       ``lava``.
   * - ``depth``
     - number
     - 0
     - Metres below the surface's lowest point that the volume reaches; at
       least 0.
   * - ``reflect``
     - boolean
     - true
     - Whether the water mirrors the shore. False switches its reflection
       off: the water shows the sky, and the scene is not drawn again for it.
       Each reflection is a draw of the scene, so water beside a large scene
       is a large part of the frame.
   * - ``reflectionInterval``
     - integer
     - 1
     - The most frames the reflection goes without being drawn again, 1 to
       30. A frame with room in its reflection budget draws it sooner.
   * - ``reflectionRest``
     - integer
     - 0
     - The fewest frames a reflection that is still good goes without being
       drawn again, 0 to 30. The lookup is reprojected for the camera
       meanwhile; a camera that has moved too far has it drawn at once. Each
       draw is a draw of the scene, so 3 spends a third of the cost. The
       interval is raised to it where it is less.
   * - ``reflectionRange``
     - number
     - 0
     - How far from the viewer, in metres, the water's bounds may be for its
       reflection to be drawn; beyond it the water is flat and costs no scene
       draw. 0 sets no limit. A river written as segments of about 100 m has
       its reflection only near the viewer.
   * - ``reflectionProbe``
     - string
     - none
     - A file beside the document holding a probe of the water's
       surroundings (``.hdr``, :ref:`mirror-probes`). The water reflects it
       and the scene is not drawn again for it.
   * - ``reflectionProbeCentre``
     - 3 numbers
     - 0, 0, 0
     - The point the probe was captured from, in the primitive's own
       coordinates.
   * - ``reflectionProbeExtent``
     - 3 numbers
     - 0, 0, 0
     - Half the size of the box the reflected ray is read from, in the
       primitive's own coordinates; 0 reads the probe by direction alone.

``mirror``
----------

Read on a material and on a node. On a material, every surface drawn with it
is a planar mirror in its own plane, shaded by the material. On a node, every
surface of the object shows only the reflection. A surface reflects the scene
only where it is flat to within 1% of its size. See :doc:`../reflections`.

.. list-table::
   :header-rows: 1
   :widths: 16 12 12 60

   * - Parameter
     - Type
     - Default
     - Meaning
   * - ``scale``
     - number
     - 0.5
     - Resolution as a share of the mirror's rectangle on screen, each way;
       0.05 to 1.
   * - ``interval``
     - integer
     - 3
     - The most frames the reflection goes without being drawn again; at
       least 1.
   * - ``rest``
     - integer
     - 0
     - The fewest frames a reflection that is still good goes without being
       drawn again; at least 0. It cannot rest longer than ``interval``.
   * - ``priority``
     - number
     - 1
     - Weight against the other mirrors in view when a frame's budget is
       short; at least 0.
   * - ``distortion``
     - number
     - 0
     - Offset per unit of the surface normal's tilt from the plane, in widths
       (and heights) of the mirror's view, which is how far a normal map
       breaks the reflection up; 0 to 1.
   * - ``reflectance``
     - number
     - 0.97
     - The share of the light the mirror reflects; 0 to 1.
   * - ``replace``
     - boolean
     - false on a material, true on a node
     - Whether the surface shows only the reflection.

``cloth``
---------

Read on a node. The node becomes a ``Cloth`` (:ref:`x3d-cloth-ragdoll`)
holding its mesh: the mesh's vertices are welded by position and simulated as
a soft body on the context's physics service, placed where the node is. The
vertices are drawn in world coordinates, so a node tagged ``cloth`` sits at
the top of the scene. See :doc:`../physics`.

.. list-table::
   :header-rows: 1
   :widths: 16 12 12 60

   * - Parameter
     - Type
     - Default
     - Meaning
   * - ``mass``
     - number
     - 1
     - Kilograms, shared among the welded vertices; at least 0.
   * - ``compliance``
     - number
     - 0
     - Metres a newton of the edges, 0 for edges that do not stretch.
   * - ``bendCompliance``
     - number
     - 0.01
     - Metres a newton of the bend constraints.
   * - ``pressure``
     - number
     - 0
     - Pa m3 holding a closed mesh round.
   * - ``linearDamping``
     - number
     - 0.1
     - 1/s.
   * - ``friction``
     - number
     - 0.2
     - Against the bodies the cloth meets.
   * - ``vertexRadius``
     - number
     - 0
     - Metres the vertices keep from the surfaces they meet.
   * - ``pinned``
     - array of integers
     - none
     - Vertex indices of the mesh, held where they start.
   * - ``wind``
     - three numbers
     - 0 0 0
     - A force in newtons shared among the vertices every step.

``probegrid``
-------------

Read on a node. The node gains a ``LightProbeGrid`` (:doc:`../probegrid`) centred on its origin, beside the
node's own content, so the node's translation places the box. Rotation and scale of the node and its parents do
not turn or resize it.

.. list-table::
   :header-rows: 1
   :widths: 16 12 12 60

   * - Parameter
     - Type
     - Default
     - Meaning
   * - ``size``
     - three numbers
     - 8 4 8
     - The box in metres along x, y and z.
   * - ``resolution``
     - three numbers
     - 5 3 5
     - Probes along each axis, whole numbers of at least 1.
   * - ``bias``
     - number
     - 0.2
     - Metres a surface is moved along its normal before its lookup; at least 0.
   * - ``intensity``
     - number
     - 1
     - A multiplier on the light; at least 0.
   * - ``interpolation``
     - string
     - TRILINEAR
     - ``TRILINEAR`` (eight probes) or ``TETRAHEDRAL`` (four).
   * - ``irradiance``
     - string
     - none
     - A ``data:`` URI, or a file beside the document, of the baked coefficients.
   * - ``visibility``
     - string
     - none
     - The same for the distance records. Read only where ``irradiance`` is.

A file that does not read, or holds other probe counts than ``resolution``, leaves the grid empty with one
warning. A tag on a material is not read.

``fire``, ``smoke`` and ``sparks``
----------------------------------

Read on a node. A particle emitter stands where the object stands, beside the
object's own content, started from the engine's preset of the same name; an
authored ``sparks`` is a steady fountain rather than the preset's single
burst. See :doc:`../particles`.

.. list-table::
   :header-rows: 1
   :widths: 18 14 12 56

   * - Parameter
     - Type
     - Default
     - Meaning
   * - ``scale``
     - number
     - 1
     - Multiplies every length: particle size at birth and death, speed and
       gravity. The node's own scale multiplies it too. At least 0 and at
       most 100, the node's scale included.
   * - ``density``
     - number
     - 1
     - Multiplies the particles emitted a second, the burst and the particle
       budget; at least 0, at most 100.
   * - ``texture``
     - string
     - none
     - A sprite image. A ``data:image/...`` URI carries it inside the
       document, at most 8 MiB and 4096 pixels on a side. A URI relative to
       the document is read only for a document loaded from a directory, and
       refused if it names a file outside that directory. Without a sprite
       the particles are soft dots.
   * - any emitter field
     - as the field
     - the preset's
     - ``rate``, ``maxParticles``, ``lifetime``, ``lifetimeVariation``,
       ``speed``, ``speedVariation``, ``spread``, ``drag``, ``size``,
       ``endSize``, ``sizeVariation``, ``spin``, ``spinVariation``,
       ``alpha``, ``endAlpha``, ``burst``, ``seed``, ``direction``,
       ``gravity``, ``color``, ``endColor``, ``worldSpace``, ``enabled``,
       ``burstOnStart``, ``upright``, ``sheetColumns``, ``sheetRows``,
       ``prewarm`` and ``blending`` (``additive`` or ``alpha``), set
       before ``scale`` and
       ``density`` apply. Each number is held to the field's range after
       both multiply it, so ``maxParticles`` is at most 20000.

JSON schema
-----------

The schema describes the value in either place, with the parameters of every
kind above:

.. literalinclude:: schema/OGLC_hook.schema.json
   :language: json

:download:`OGLC_hook.schema.json <schema/OGLC_hook.schema.json>`

Authoring
---------

In Blender, give a material or an object a custom property called
``OGLC_hook`` holding the kind, or a JSON object, and export with custom
properties included. The add-on in ``tools/blender/oglc_hook``, in a checkout
of the OpenGLContext repository, adds an Engine Hook panel that writes the
``extensions`` form; :ref:`Engine hooks <hooks>` describes both.
