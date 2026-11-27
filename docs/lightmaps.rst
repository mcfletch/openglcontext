Lightmaps
=========

.. rst-class:: introduction

A lightmap is a picture of the light arriving on a surface that never moves, worked out once and
read at every frame. A baked room costs one texture read per pixel where lamps, shadow maps and
bounced light would cost many. A :class:`~OpenGLContext.scenegraph.lightmap.Lightmap` node holds
the picture for the surfaces drawn with one material. Its directional form keeps the direction of
the strongest light, so a normal map still changes how the baked light falls on the surface.

.. _lightmap-node:

The Lightmap node
-----------------

.. code-block:: python

   from OpenGLContext.scenegraph.lightmap import Lightmap

   material.lightmap = Lightmap(texture=ambient, directionTexture=direction)

``Lightmap`` is a node of the ``OpenGLContext`` component and the value of a
:class:`~OpenGLContext.scenegraph.physicalmaterial.PhysicalMaterial`'s ``lightmap`` field. It
applies to every shape drawn with that material.

.. list-table::
   :header-rows: 1

   * - Field
     - Type
     - Default
     - Meaning
   * - ``texture``
     - ``SFNode``
     - NULL
     - The ambient image, or the only image: an ``ImageTexture`` or ``ImageDataTexture``.
   * - ``directionTexture``
     - ``SFNode``
     - NULL
     - The direction image of a directional lightmap. It is resampled to ``texture``'s size where
       the two differ. NULL gives a lightmap of irradiance alone.
   * - ``uvSet``
     - ``SFInt32``
     - 1
     - The texture coordinate set the images are addressed by: 1 is glTF's ``TEXCOORD_1`` and 0 is
       ``TEXCOORD_0``. The coordinates must not overlap: no two points of the surface may share a
       texel.
   * - ``intensity``
     - ``SFFloat``
     - 1.0
     - Multiplier on the baked light. The material's ``lightmapStrength`` multiplies it again.

A ``Lightmap`` with ``texture`` alone is irradiance per texel, 8-bit linear light read as the
square of the stored value over 8, and every normal at a texel receives the same light. With
``directionTexture`` as well the two images are a directional lightmap.

.. _lightmap-directional:

Directional lightmaps
---------------------

Each texel holds the ambient irradiance, which arrives from every direction alike, and one dominant
light: its direction and its irradiance. The light on a surface with normal ``n`` is

.. code-block:: none

   ambient + directional * max(n . direction, 0)

where ``n`` is the normal the shader shades with, normal map included. The two images are RGBA8 in
linear light:

.. list-table::
   :header-rows: 1

   * - Image
     - RGB
     - A
   * - ``texture``
     - ambient irradiance, ``sqrt(value / 8)``
     - red share of the directional colour
   * - ``directionTexture``
     - direction scaled by ``sqrt(m / 8)``, in 127 steps either side of the byte 128
     - green share of the directional colour

``m`` is the mean of the directional light's three channels and the colour is held as shares of
their sum, with blue as the remainder. Alpha carries data, so the images are neither premultiplied
nor composited, and they are sampled bilinearly with no mip maps. A bilinear read of the direction
image shortens the vector where neighbouring texels disagree, which weakens the directional term
where its direction is not coherent.

The most a channel holds is 8 in the engine's units (a surface of albedo 1 returns what it
receives, so a uniform environment of radiance 1 is 1). ``intensity`` scales a bake that needs
more. One round trip through the images changes an ambient value by under 3 per cent from 0.25
upward and 1 per cent from 1.5, a direction by under 0.4 degrees at full strength and 2 degrees at a
sixteenth of it, and a directional colour channel by 0.6 per cent of the light's mean plus the step
of its strength. The coding is in :mod:`OpenGLContext.passes.lightmapcoding`.

The pass binds one texture for the lightmap channel: the direction image is laid beside the
ambient one (:class:`~OpenGLContext.scenegraph.lightmap.LightmapAtlas`), so the lit program needs no
sampler beyond the one it has. The decode is ``shaders/_lightmap_directional_inc.glsl``.

.. _lightmap-cascade:

Where a lightmap sits among the other indirect light
----------------------------------------------------

A surface takes its indirect diffuse light from one source, in this order:

#. The surface's directional lightmap. It holds the light of every source the bake saw, the
   environment's included, so it takes the place of the environment's diffuse term and of a zone's
   capture. An ambient-only ``lightmapTexture`` (the Quake lightmap workflow) is added to the
   environment's diffuse term, since such a lightmap holds the static lamps alone.
#. The light grid (:class:`~OpenGLContext.scenegraph.lightgrid.LightGrid`), for an object that has
   no lightmap. A lightmapped surface skips it, since both are records of one solve.
#. A zone's capture inside a zone that captures.
#. The scene's environment.

Specular reflection of the environment is not replaced: a polished lightmapped floor still reflects
the sky. A dynamic light lights a lightmapped surface as it lights any other, so a lamp that moves
is not baked.

A lightmap per shape
--------------------

A lightmap belongs to one geometry and the materials of a world are shared, so
:meth:`Lightmap.apply() <OpenGLContext.scenegraph.lightmap.Lightmap.apply>` copies the shape's
appearance and material and gives the copy the lightmap:

.. code-block:: python

   Lightmap(texture=ambient, directionTexture=direction).apply(shape)

.. _lightmap-x3d:

X3D
---

An X3D document names the component and holds the node in a ``PhysicalMaterial``; the sample is
``docs/samples/nodes/Lightmap.x3d``:

.. code-block:: xml

   <PhysicalMaterial>
     <Lightmap containerField="lightmap" uvSet="1" intensity="1">
       <ImageTexture containerField="texture" url='"ambient.png"'/>
       <ImageTexture containerField="directionTexture" url='"direction.png"'/>
     </Lightmap>
   </PhysicalMaterial>

The writers put the node in the material's ``OpenGLContext`` metadata set, with its images as
``data:`` URLs where they are held in memory; a reader without the component sees that metadata and
no lightmap. The texture coordinates are a ``MultiTextureCoordinate`` whose entries carry the
``mapping`` labels ``TEXCOORD_0`` and ``TEXCOORD_1``. An image read from a url is placed as X3D
places any texture, with texture coordinate (0, 0) at its lower left.

.. _lightmap-gltf:

glTF
----

``OGLC_materials_lightmap`` is a material extension. The coordinate set is the ``texCoord`` of
the textureInfo records, which is 0 where it says none, as in glTF; the writer always says it.

.. code-block:: json

   {"OGLC_materials_lightmap": {
       "lightmapTexture": {"index": 4, "texCoord": 1},
       "directionTexture": {"index": 5, "texCoord": 1},
       "intensity": 1.0}}

``lightmapTexture`` is required, ``directionTexture`` is optional and ``intensity`` is 1 where
absent. The extension is in the engine's ``extensionsUsed``. A viewer that does not read it draws
the material without baked light.

Limits
------

- One lightmap per material. Shapes that bake to their own image take a material each
  (:meth:`~OpenGLContext.scenegraph.lightmap.Lightmap.apply`).
- The direction is in the world, so a shape lit from a lightmap stays where it was baked.
  Moving or rotating it leaves the baked light where it was.
- One dominant light per texel. A texel lit by two lamps from different sides holds their
  average direction, which is weak where the two oppose.
- The WebGPU pass draws a directional lightmap's ambient image only.
- Lightmap images have no mip maps, so a lightmap drawn much smaller than its texels aliases.
