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

A ``Lightmap`` with ``texture`` alone is irradiance per texel, 8-bit linear light: a texel of 255 is
an irradiance of 1 before ``intensity`` and ``lightmapStrength``, and every normal at a texel receives
the same light. An irradiance-only lightmap is added to the environment's diffuse light. With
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
sampler beyond the one it has. The decode is ``shaders/_lightmap_directional_inc.glsl`` in the GL
pass and ``directional_lightmap`` in ``shaders/slang/_lit_maps.slang`` for Vulkan and WebGPU.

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

.. _lightmap-bake:

Baking
------

:func:`~OpenGLContext.passes.lightmapcapture.bake_lightmaps` bakes a scene's static shapes into
lightmaps.

.. code-block:: python

   from OpenGLContext.passes.lightmapcapture import bake_lightmaps

   class Baker(Context):
       api = 'gl'                            # baking draws with the OpenGL pass
       windowSystemName = 'offscreen'
       renderer = 'pbr'
       def OnInit(self):
           self.sg = sceneGraph(children=[lamp, room, table])

   with Baker(size=(64, 64), ibl='off') as context:
       for baked in bake_lightmaps(context, [room, table], bounces=1):
           baked.install()

``shapes`` are shapes of the context's scene, each drawn with a ``PhysicalMaterial``. The result
for each is a :class:`~OpenGLContext.passes.lightmapcapture.BakedShape` holding the ``Lightmap``, the
geometry that carries its coordinates and the layout; ``install()`` gives the shape that geometry
and the lightmap on a material of its own. The scene is left as it was found until then.

.. list-table::
   :header-rows: 1

   * - Argument
     - Default
     - Meaning
   * - ``texels_per_unit``
     - 16
     - Texels to a unit of length, for a shape the baker lays out.
   * - ``max_size``
     - 1024
     - The largest atlas of a laid out shape, in texels on a side. The density is lowered by a
       tenth at a time until the charts fit.
   * - ``size``
     - 256
     - The atlas of a shape that has coordinates of its own, in texels on a side.
   * - ``bounces``
     - 1
     - How many times light bounces off the shapes. 0 bakes the lamps' direct light.
   * - ``sample_step``
     - 8
     - A radiance cube is captured at every this-many-th texel of each chart.
   * - ``cube_size``
     - 16
     - Texels on a side of a captured cube's faces.
   * - ``capture``
     - ``'auto'``
     - How the cubes are drawn: ``'gpu'``, ``'scene'``, or ``'auto'`` for ``'gpu'`` where the driver can
       draw into the layers of an array texture.

The direct light is each lamp that is on (``DirectionalLight``, ``PointLight`` and ``SpotLight``,
placed by the transforms above them) with its attenuation, radius and cone as the lit pass applies
them, and shadows from every triangle of every shape of the scene. It is worked out for every texel
by casting a ray from the texel to the lamp. A directional lamp's rays are parallel, so the triangles
are binned in a grid across the lamp (``directional_blocked``) and a ray is tested against the
triangles over its cell; a point or spot lamp's rays all end at the lamp, and the same grid is laid
on each face of a cube around it (``point_blocked``). Both give the answers of testing every ray
against every triangle (``segment_blocked``). Sponza (262 000 triangles, 103 lightmaps, 1 texel to
a metre, a sun and a fill lamp) takes 75 seconds for its direct light.

A bounce is the light that arrives from other surfaces. Radiance is captured into a cube at the
lattice of texels, each cube is reduced to six irradiances (one for each axis direction), and the
light between the lattice's texels of a chart is interpolated from the four nearest. The light at a
texel is then the direct light plus the interpolated cubes, reduced to the directional lightmap's
terms: the direction is that of the irradiance vector, the directional colour is the vector along it,
and the ambient is what remains at the surface's own normal, so the surface drawn without a normal
map receives exactly the irradiance the bake found.

A cube is captured 4 mm above the texel's surface, with a near plane at 1 cm, so a surface within a texel of
the texel (a box's foot on a floor) is in the picture. A lattice texel that lies inside a solid, because the first
surface along its normal faces away from it (the floor under a box), is left out of the lattice: a capture
from there sees the room through the solid's open faces, and the texels beside it take their light from the
samples around them. A surface drawn from both sides (a geometry that is not ``solid``) faces neither way and leaves
no texel out. So is a texel at a chart's rim, whose middle is on the chart's edge and so in the plane of the surface
beside it (the wall a floor meets): a cube captured there looks out through that surface to what is behind it. A chart whose
every lattice texel is dropped keeps them. A surface counts as
facing by its normals, which are what the lit pass shades by, and not by its winding. ``capture='scene'`` draws its
cubes with the render pass's own near plane, which is further out.

``capture='gpu'`` draws the cubes with a program of its own (:mod:`OpenGLContext.passes.lightmapgpu`).
The shapes of the scene are gathered once into one vertex buffer and one index buffer, in the world.
Each draw of a shape is instanced once for every face of a batch of up to 128 cubes, and each instance
lands in its own layer of an array texture (``gl_Layer``, written by the vertex stage where the driver
has ``GL_ARB_shader_viewport_layer_array`` and by a geometry stage where it has not). A surface sends
back its albedo times the baked irradiance of its lightmap plus what it emits; the maps read are the
base colour, metallic/roughness, occlusion and emissive maps with the texture coordinate sets and
transforms of the shape's appearance, and a blended surface is not drawn. A face texel no surface covers
is the scene's background, captured once and put in. Every bounce, the first included, draws the
scene lit by the lightmaps the bounce before made, the first by the lightmaps of the direct light. A
shape that is not baked sends back what it emits and occludes the rest. The tiles of a batch are laid
out in one 2D texture and read back once.

``capture='scene'`` has the render pass draw the scene (``capture_cubes``) 16 cubes to a frame, the faces
being views of one shared submission (``renderShared``) in tiles of an atlas; ``per_frame=1`` draws one
cube at a time. The first bounce draws the scene lit by its lamps and the environment the context
draws, each later one lit by the lightmaps the bounce before made with the lamps off.

Sponza at 1 texel to a metre (262 000 triangles, 103 lightmaps, a sun and the sky) takes 87 seconds
for three bounces on the GPU capture, 75 of them the direct light; the scene capture takes 3 minutes
for one bounce and 7.6 minutes for three. A cube costs 0.15 ms to draw and read back on the GPU
capture, 4.8 ms on the scene capture at 16 to a frame, and 24 ms at one to a frame.

Exposure
~~~~~~~~

The lightmaps hold physical light, so a scene lit by a sun and a sky holds a few hundredths of the sun's light in its shade, and
drawn at exposure 1 it reads as night. ``metered_exposure(baked)`` answers the camera exposure that shows the log-average light of
the baked texels, on a surface of albedo 0.5, at 0.09 (a stop under middle grey: a sunlit surface holds twenty times the light of the
shade, and a meter that puts the average at middle grey clips the sunlit ones), between 0.125 and 64. Sponza with a sun and a sky
meters at about 4. ``oglc-bake-lightmaps`` writes it into the glTF scene (``OGLC_exposure``, :ref:`baked-exposure`) and the viewer
applies it.

A baked room's picture differs from the room lit by its lamp by 3 to 5 per cent of its mean
(``tests/unit/test_lightmap_bake_room.py`` holds it under 6): the lightmap leaves out the lit pass's
Fresnel share of the diffuse light and its specular highlights, and the shadow's edge lies at the
nearest texel.

Texture coordinates
~~~~~~~~~~~~~~~~~~~

A shape with a second set of coordinates (``TEXCOORD_1``) is baked into them as they are. They must
not overlap, and an atlas of ``size`` texels a side is made for them. A shape without one is laid
out by :func:`~OpenGLContext.passes.lightmapbake.generate_layout`: triangles that touch and face
within 45 degrees of the first of a chart form the chart, the chart is projected flat on its mean
plane and turned to the angle of its smallest bounding rectangle, scaled to ``texels_per_unit`` and
packed by shelves. The vertices on a chart's edge are split, so the baked geometry has more vertices
than the original. Its limits:

- A chart is one rectangle in the atlas, never turned, so a thin or L-shaped chart wastes the space
  beside it. An atlas holds 55 to 75 per cent of the surface its texels could.
- A curved surface that turns by more than 45 degrees is cut into charts, and a texel of a chart that
  is bent up to 45 degrees from its plane covers up to 1.4 times the surface the density names.
- The density is the same everywhere. A small shape wants a higher ``texels_per_unit`` than a floor.
- The world's scale is the baker's: a shape under a scaled transform is laid out at its size in the
  world.

Limits of a bake
~~~~~~~~~~~~~~~~

- The context's environment is drawn as the scene draws it. The sky's diffuse light reaches every
  surface unshadowed, so an enclosed room baked under one holds that light on all its surfaces.
  Bake with ``ibl='off'``: the sky a background draws is seen by the captures through the openings it
  is visible through.
- A GPU capture draws the diffuse light a surface sends back; the normal map and the specular
  reflection of the lightmap (other than the share a surface's reflectance at normal incidence gives)
  are not in it, and the light the environment gives an unshadowed surface reaches the bake only
  through the sky seen by the captures. A scene capture draws the scene as the render pass does,
  with the environment.
- A shape that is not baked sends back only what it emits in every bounce of a GPU capture, and in every
  bounce after the first of a scene capture. Every triangle shadows whether or not its material is
  transparent.
- The scene's headlight and any light that is not a ``DirectionalLight``, ``PointLight`` or
  ``SpotLight`` are not baked.
- The captures are taken by a window or a pbuffer context with a GL render pass; a GPU capture also needs
  the driver to draw into the layers of an array texture, which desktop GL 3.3 and OpenGL ES 3.2 provide
  (``capture='auto'`` falls back to the scene capture without it).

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
- Lightmap images have no mip maps, so a lightmap drawn much smaller than its texels aliases.
