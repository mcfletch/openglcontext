Physically Based Rendering
==========================

.. rst-class:: introduction

Physically based rendering (PBR) describes a material by its physical
properties: its colour, how metallic it is, and how rough or polished it is.
You do not tune lighting numbers per material, so one material works under any
lighting. OpenGLContext's PBR renderer uses the glTF 2.0 metallic/roughness
material model, so models authored in tools such as Blender render with the
materials their authors set. This page describes how to turn the renderer on,
how the material model works, and how to light a scene for it.

.. image:: images/gltf/DamagedHelmet.jpg
   :alt: PBR render of the glTF DamagedHelmet sample

.. rst-class:: technical

The helmet above uses every part of the model in one material: a colour map,
metal and roughness, surface-detail (normal) mapping, a glowing (emissive)
display, environment reflections and a cast shadow.

Turning It On
-------------

The :doc:`oglc-view <viewer>` viewer turns the PBR renderer and its lighting
on for you:

.. code-block:: bash

   oglc-view path/to/model.glb

Every core-profile context draws with the PBR renderer.

.. _pbr-vrml97-requests:

``renderer = 'vrml97'``
~~~~~~~~~~~~~~~~~~~~~~~

``renderer='vrml97'``, on a context class, a ``ContextDefinition`` or in
``OPENGLCONTEXT_RENDERER``, is accepted and logs a warning that the scene is
drawn with PBR. A definition that names it, or an environment that does, takes
the ``gl`` API where no API is named (:doc:`rendering-apis`).

A scene built in code is lit by the engine's rules: a ``Material`` is converted
to metallic/roughness factors and the frame is tone mapped. For X3D's Phong
lighting with colours written as computed, name both. X3D's rules add the
headlight to a scene that binds no ``NavigationInfo``, so a scene with lights of
its own also names ``headlight='off'``:

.. code-block:: python

   from OpenGLContext.contextdefinition import ContextDefinition

   class MyContext(BaseContext):
       contextDefinition = ContextDefinition(
           lighting='x3d', toneMapping='none', headlight='off')

A document is lit by X3D's rules, without a tone curve, by default.

A ``Material`` read from a VRML97 or X3D document is drawn by X3D's Phong
equation (ISO/IEC 19775-1, 17.2.2.5): the emissive colour, plus for each light
its ``ambientIntensity`` times the Material's ``ambientIntensity`` and diffuse
colour, its diffuse and its Blinn-Phong specular terms, on the colour values as
given, bloom on or off. The exposure and the tone curve apply to the result
(:ref:`tone-mapping`); by default a document has neither. The specular term,
(N·H) to the power 128 × ``shininess``, is computed whichever side of the
face the light is on, and a ``shininess`` of 0 gives the whole specular
colour, as X_ITE draws it. A ``Color`` node replaces the
diffuse colour, a normal map turns the normal, an occlusion map scales the
lights' sum, and fog is X3D's. Where the texture applies is the shading's
(:ref:`shading`): a document is shaded as Gouraud, which multiplies the lit
colour by the texture, emissive and specular included. Image-based lighting,
lightmaps and planar reflections are not read for such a shape. An appearance
with no ``Material``, a Shape with no Appearance and a document's
``UnlitMaterial`` are unlit: white (or the emissive colour), times its
texture or a ``Color`` node, on the colour values as given. An
``UnlitMaterial`` built in code or read from glTF is linear light.
A ``Material`` built in code is converted instead: its diffuse colour
becomes the base colour and its shininess sets the roughness, lit in linear
light with a flat ambient term.

PBR needs the core profile, which is the default. If the PBR renderer cannot
start, the plain :doc:`core renderer <renderpasses>` is used instead.

The Material Model: Colour, Metalness, Roughness
------------------------------------------------

Most of a PBR material is a colour and two numbers. The image below is the
``MetalRoughSpheres`` sample: metalness changes along one axis and roughness
along the other.

.. image:: images/gltf/MetalRoughSpheres.jpg
   :alt: A grid of spheres from metal to non-metal and smooth to rough

- Base colour - the surface's own colour. On a non-metal surface this is the
  colour you see. On a metal it tints the reflection (gold, silver, copper).

- Metalness (0 to 1) - whether the surface is metal. Use **0** for everyday
  materials such as plastic, wood, stone, skin and cloth. Use **1** for bare
  metal such as steel, gold and aluminium. A metal reflects its surroundings
  and shows its colour only through the reflection. A non-metal shows its base
  colour and a white highlight. Values in between are rare; they appear mainly
  where metal meets a coating such as rust or paint.

- Roughness (0 to 1) - how polished or matte the surface is. **0** is a mirror
  or a clear gloss, with sharp reflections and a tight highlight. **1** is
  fully matte: light scatters softly and there is no visible reflection. Most
  real surfaces are in between.

For example, a polished chrome ball is metalness 1, roughness 0. A rubber ball
is metalness 0, roughness 0.9. A glossy plastic toy is metalness 0, roughness
0.2.

Material Recipes
----------------

These are starting points for common looks. Adjust them to suit, and add a
:ref:`normal map <maps>` for fine surface detail.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Look
     - Metalness
     - Roughness
     - Extras
   * - Polished metal / chrome
     - 1.0
     - 0.05 - 0.15
     - base colour tints it (gold, copper)
   * - Brushed / satin metal
     - 1.0
     - 0.3 - 0.5
     - normal map for the brush lines
   * - Glossy plastic
     - 0.0
     - 0.1 - 0.3
     - bright base colour
   * - Matte plastic / rubber
     - 0.0
     - 0.7 - 1.0
     - —
   * - Polished stone / marble
     - 0.0
     - 0.2 - 0.4
     - normal map; optional clearcoat
   * - Rough stone / concrete
     - 0.0
     - 0.8 - 1.0
     - normal + occlusion maps
   * - Leather
     - 0.0
     - 0.5 - 0.7
     - normal map for the grain
   * - Wood (varnished)
     - 0.0
     - 0.3 - 0.5
     - colour map; optional clearcoat
   * - Car paint
     - 0.0
     - 0.4
     - clearcoat 1.0 (see below)
   * - Velvet / fabric
     - 0.0
     - 0.8
     - sheen (see below)
   * - Glass / water
     - 0.0
     - 0.0 - 0.2
     - transmission (see below)

.. _maps:

Texture Maps
------------

A colour and two numbers give the whole object one look. To vary the look
across the surface (rust here, clean metal there, a label on a bottle), paint
the properties into *texture maps*. A mesh carries texture coordinates (UVs)
that place each point of the surface on a flat image, and the renderer reads
each map at those coordinates. Each map controls one property:

- Base colour map - the colour and pattern of the surface (the label, the
  paint, the wood grain). Stored as an ordinary sRGB image.

- Metallic-roughness map - which parts are metal and how rough each part is,
  in one image: roughness in the green channel, metalness in the blue. With it,
  one object can be shiny metal in one place and matte paint in another.

- Normal map - fine surface bumps (pores, scratches, brush lines, fabric
  weave) without extra geometry. A flat triangle catches light as if it had
  that relief.

- Occlusion map - baked soft shadow in creases and cavities, so recessed areas
  are darker.

- Emissive map - the parts that glow (a screen, an LED, hot metal). Emissive
  areas do not depend on scene lights.

You do not have to supply every map. A material can be a base colour and two
numbers, a full set of maps, or anything in between. A property that has a map
also keeps its plain factor, and the two are multiplied: a white base-colour
map with a red base-colour factor gives a red surface.

.. rst-class:: technical

Each map can use its own UV set. Beside each texture field the material has a
mapping label, X3D's ``...TextureMapping`` field (``baseTextureMapping``,
``normalTextureMapping``, ``lightmapTextureMapping`` and so on), which names
the coordinates that texture reads. An empty label is the first set,
``TEXCOORD_0``. ``TEXCOORD_1`` is the second set, and a suffix after a colon
(``TEXCOORD_1:0``) tells apart two labels that read one set through different
transforms. A geometry with a ``textureCoordinateSet(label)`` method chooses
the set for a label itself. The renderer reads two sets; a label naming a
third is reported once and read as the first. A wall can then tile its brick
pattern many times while its baked lighting is stretched once across the
whole surface. The mesh must supply the second set (``TEXCOORD_1``) for the
channels that use it. Where it does not, those channels sample the origin of
their map and the surface is one flat colour.

.. rst-class:: technical

A texture's coordinates are transformed by the appearance's
``textureTransform``. A ``MultiTextureTransform`` holds one transform per
label, matched by each transform's ``mapping``; a single transform whose
``mapping`` is empty applies to every channel, as in VRML97.
``TextureTransform`` (centre, rotation, scale, translation) and
``TextureTransformMatrix3D`` (a 4×4 matrix of which the s and t rows are
used, translation in the last column) are both read. A ``TextureTransform``
or ``TextureTransform3D`` is X3D's equation, Tc' = -C × S × R × C × T × Tc,
with the rightmost applied to the coordinate first: translated, moved by the
centre, rotated, scaled and moved back, as X_ITE reads it (the prose beside
the equation in 19775-1 18.4.10 scales before rotating). One draw can use four
distinct transforms; channels sharing a transform share one. The glTF loader
turns each ``KHR_texture_transform``, including its ``texCoord`` override,
into a ``TextureTransformMatrix3D`` under the label of the texture that
carries it. A ``backMaterial`` reads its maps through its own labels, against
the same geometry and transforms. ``scenegraph/texturemapping.py`` works out
which set and transform each channel reads; see :ref:`Surfaces that move <animated-surfaces>` for
animating a transform.

Texture layers and projectors
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An appearance whose ``texture`` is a ``MultiTexture``, a cube map or a 3D
texture draws a stage chain in place of the base colour map
(``shaders/_layers_inc.glsl``, ``scenegraph/texturelayers.py``), and a
``TextureProjector`` modulates the diffuse colour of what it falls on
(``shaders/_projectors_inc.glsl``); :ref:`Loading X3D <x3d-texturing>`
describes both. For a ``PhysicalMaterial`` or an ``UnlitMaterial`` the
chain runs in linear light, its textures decoded from sRGB as base colour
maps are. The chain's 2D textures are read through the base colour map's
sampler and three extension maps' (transmission, iridescence thickness,
clearcoat), which a material drawn with a chain does not sample; its cube
map, 3D texture and the projectors' pictures take three samplers of their
own, on units 32 to 34, compiled in where the fragment stage has room
(``pbrpass.pbr_fragment_samplers``). A 3D texture's coordinates arrive at
attribute location 15, ``TEXCOORD_3D``.

.. _procedural-surfaces:

Procedural surfaces
~~~~~~~~~~~~~~~~~~~

``OpenGLContext.scenegraph.surfaces`` makes marble, tiles, brick, plaster,
stone and brushed metals as maps generated with NumPy, and the geometry to
wear them at their real size; :doc:`surfaces` describes them.

Glass, Clearcoat and Fabric
---------------------------

Three optional effects extend the basic model. They are always available; a
material turns one on by setting its properties.

- Transmission (glass, water) - a thin surface lets light through, so you see
  the scene behind it, refracted. Set ``transmission`` toward 1, keep
  ``metallic`` at 0, and use a low ``roughness`` for clear glass or a higher
  one for frosted glass. ``ior`` (index of refraction: about 1.5 for glass,
  1.33 for water) sets how much the view bends. The glass cover on the olive
  dish below uses this effect.

- Clearcoat - a thin glossy layer over the base material, like the lacquer on
  car paint or varnish on wood. Set ``clearcoat`` toward 1 and
  ``clearcoatRoughness`` low for a sharp second highlight on top of the
  material underneath.

- Sheen - the soft glow at the edges of cloth such as velvet, satin and
  brushed fabric. Set ``sheenColor`` and ``sheenRoughness``.

.. image:: images/gltf/IridescentDishWithOlives.jpg
   :alt: A dish of olives under a glass cover, light passing through the glass

Emissive glow is part of the basic model. Set ``emissiveColor`` for a surface
that gives off its own light, and raise ``emissiveStrength`` above 1 to make it
brighter than white. With bloom on (``OPENGLCONTEXT_BLOOM=1``, off by
default), those areas spread a glow. With ``lights.emissive`` on
(``OPENGLCONTEXT_EMISSIVE_LIGHTS=1``) a surface glowing at
``lights.emissiveThreshold`` or more also lights what is about it
(:ref:`gl-emissive-lights`). Where the driver cannot build or
composite the bloom targets, the failure is logged once and frames are drawn
without bloom from then on.

.. rst-class:: technical

On software rasterizers, or with ``OPENGLCONTEXT_TRANSMISSION=blend``, glass
uses alpha blending instead of refraction. The variable takes ``auto`` (the
default), ``full``, ``blend`` or ``off``. In ``full``, glass refracts a copy of
the opaque picture, read back as light: the tone curve and the exposure the
picture was drawn with are taken out before the glass tints it. A frame drawn
for bloom or the screen-space lighting copies it in half floats, so a bright
light behind glass stays brighter than white through it.

.. _pbr-volume-thickness:

Volume thickness
~~~~~~~~~~~~~~~~

A material with a volume (``KHR_materials_volume``) tints the light through it
by Beer-Lambert absorption over its ``thickness``, ``attenuationColor`` being
the colour white light has after ``attenuationDistance`` metres, and bends it
over the same distance. ``thickness`` is in the shape's own units and is scaled
by its transform; ``thicknessTexture`` (green channel) scales it across the
surface, and 0 is a thin-walled surface with no volume.

With ``full`` transmission the thickness is also measured, on OpenGL, OpenGL ES,
WebGPU and Vulkan. Before the glass is lit, the transmissive shapes are drawn
again, front faces culled, into a target the size of the backdrop that keeps the
nearest back face at each pixel. Each glass fragment
reads the nearest back face behind it there and is drawn with the smaller of its
declared thickness and its distance to that face:

- a closed thin shell (a canopy, a bulb, a pane modelled as a slab) is drawn
  with the thickness of its wall;
- a solid (a lens, an egg, a block) is drawn with its depth along the view, or
  the declared thickness where that is less;
- where nothing behind the fragment was recorded, or the nearest back face is
  in front of it (another piece of glass nearer the eye), and on a back-facing
  fragment, the declared thickness is used.

The measured distance is to the nearest back face, so an open mesh (a single
sheet, a bowl without a closed wall) measures to whatever back face lies behind
it and keeps its declared thickness wherever that is greater. A file that
declares the thickness of a thin pane as the size of the pane draws as the
pane's real thickness. In ``blend`` mode glass is drawn with the declared
thickness.

The back faces are read through a binding the glass shares with another map, so
that they add no texture to the fragment stage, and a glass draw that uses that
map keeps its declared thickness. On OpenGL and OpenGL ES they are a depth
texture read through the lightmap's sampler: a lightmapped glass draw, or one
whose texture layers or Phong specular map take that sampler, keeps its declared
thickness, and so does a frame the depth program cannot draw for (one with clip
planes, with several views drawn at once, or drawn as points or lines). On
WebGPU and Vulkan they are read in the binding of the scatter buffer: glass
whose material scatters light beneath its surface keeps its declared thickness,
and glass that ``ClipPlanes`` clip is not drawn as back faces
(:ref:`webgpu-transmission`).

On Vulkan with traced shadows and reflections, the light is followed by ray through each surface of glass that
has a thickness, over the distances the ray goes and not the declared one (:ref:`vulkan-ray-glass`).

Where Materials Come From
-------------------------

Most PBR materials come inside a :doc:`glTF model <gltf>` authored in a tool
such as Blender: load the file and its materials come with it. You can also
build a material in Python with a ``PhysicalMaterial`` node and attach it to a
``Shape`` through an ``Appearance``:

.. code-block:: python

   from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
   from OpenGLContext.scenegraph.basenodes import Shape, Appearance

   # brushed gold
   gold = PhysicalMaterial(
       baseColor = (1.0, 0.78, 0.34),
       metallic  = 1.0,
       roughness = 0.35,
   )

   # glowing green sign
   sign = PhysicalMaterial(
       baseColor     = (0.1, 0.1, 0.1),
       metallic      = 0.0,
       roughness     = 0.6,
       emissiveColor = (0.1, 1.0, 0.2),
   )

   # clear glass
   glass = PhysicalMaterial(
       baseColor    = (1.0, 1.0, 1.0),
       metallic     = 0.0,
       roughness    = 0.05,
       transmission = 1.0,
       ior          = 1.5,
   )

   shape = Shape(appearance=Appearance(material=gold), geometry=my_geometry)

The most used fields are ``baseColor``, ``metallic``, ``roughness``,
``emissiveColor``, ``emissiveStrength``, ``clearcoat`` /
``clearcoatRoughness``, ``sheenColor`` / ``sheenRoughness``, ``transmission``,
and ``ior``. How transparency is drawn is the appearance's, not the
material's (see below). VRML97 ``Material`` nodes built in code are converted
to metallic/roughness automatically, so a scene can mix the two without
changes; a document's are drawn by X3D's Phong equation (above).

A VRML97 ``Appearance`` keeps its maps beside the material rather than in it,
and the PBR renderer reads them from there: the appearance's ``texture``
(``ImageTexture`` or ``PixelTexture``) is the base colour map, multiplying the
``Material``'s ``diffuseColor`` and its
``textureTransform`` is that map's UV transform.
``physicalmaterial.pbr_material(appearance)`` returns the material the renderer
draws an appearance with: a ``PhysicalMaterial`` or ``UnlitMaterial`` as
itself, and any other appearance as an ``AppearanceMaterial`` holding its
texture and converted factors. A change to any of those fields is drawn from the next
frame.

.. rst-class:: technical

``PhysicalMaterial`` is X3D 4's ``PhysicalMaterial``. Each texture is a field
holding an X3D texture node: X3D's own ``baseTexture``,
``metallicRoughnessTexture``, ``normalTexture``, ``occlusionTexture`` and
``emissiveTexture``, and the same pattern for the extension and engine
channels (``clearcoatTexture``, ``sheenColorTexture``, ``transmissionTexture``,
``lightmapTexture`` and the rest; ``physicalmaterial.CHANNEL_FIELDS`` lists
them by channel). A texture is an ``ImageTexture`` for an image file, or an
``ImageDataTexture`` for an image already decoded in memory, which holds a PIL
image as its ``image`` attribute. Either takes a ``TextureProperties`` for its
wrap modes and filters. Texture coordinate (0, 0) is an ``ImageTexture``'s
lower left, as in VRML97 and X3D, and an ``ImageDataTexture``'s upper left, as
in glTF, whose images the loader decodes into them. Code that makes an
``OpenGLContext.texture.Texture`` from a PIL image gets the same: the bottom
row first, at t=0, or the top row with ``topFirst=True``; an array is stored
as it is. An image whose transparency is a single colour (a PNG's ``tRNS``
chunk, a palette's transparent entry) is stored with an alpha channel. The
shader reads base colour, emissive, specular
colour, sheen colour and diffuse transmission colour as sRGB, and the other
channels as linear. ``material.textures`` is a read-only view of the textures
by channel name, and ``material.setTexture(channel, texture)`` sets one by
channel name. The glTF loader builds these when it imports a model.

``SpecularGlossinessMaterial`` (X_ITE's, and glTF's archived
``KHR_materials_pbrSpecularGlossiness``) is a dielectric given by its
``diffuseColor``, the reflectance at normal incidence ``specularColor`` and
``glossiness``, 1 less the roughness. It is drawn through the same program
with no metal: the diffuse colour is the base colour and the specular colour
the reflectance in place of the one ``ior`` gives. Its ``diffuseTexture``
multiplies the diffuse colour, and its ``specularGlossinessTexture``'s RGB
(sRGB) the specular colour and its alpha the glossiness; ``emissiveTexture``,
``normalTexture`` and ``occlusionTexture`` are read as a PhysicalMaterial's.

``UnlitMaterial`` (X3D 4) draws its ``emissiveColor``, multiplied by its
``emissiveTexture``, with no lighting; the glTF loader makes one for
``KHR_materials_unlit``.

The glTF extensions' values and maps (``clearcoat``, ``sheenColor``,
``ior``, ``transmission``, ``retroreflection``, ``multiscatterColor`` and the
rest) are kept in X_ITE's material extension nodes, one per glTF extension,
in the material's ``extensions`` field: a ``ClearcoatMaterialExtension``
holds ``clearcoat``, ``clearcoatRoughness`` and their maps. The material's
own names read and set them; setting one that is not the default adds the
node of its type where the material has none, and editing the node's field
is editing the material. ``materialextensions.MATERIAL_FIELDS`` names the
node type and field of each. ``ior`` is ``IORMaterialExtension``'s
``indexOfRefraction``, and ``iridescenceIor``, ``iridescenceThicknessMin``
and ``iridescenceThicknessMax`` are ``IridescenceMaterialExtension``'s
``iridescenceIndexOfRefraction``, ``iridescenceThicknessMinimum`` and
``iridescenceThicknessMaximum``. ``attenuationDistance`` defaults to
1000000, which stands for glTF's infinite distance; 0 also means no
absorption.

Written as X3D (``vrml.x3d.dump``), both materials write X3D's own fields as
usual, the extension nodes as X_ITE writes them (with the ``X_ITE``
component statement, so X_ITE draws the material as the engine does), and
the engine's own fields (the lightmap, baked light, the impostor views, a
reflector) in a ``MetadataSet`` named ``OpenGLContext`` on the material's
``metadata``. An ``ImageDataTexture`` is
written as an ``ImageTexture`` whose URL is the image, upside down, as a PNG
``data:`` URL, so the same coordinates name the same texels; an
``EncodedImage`` is written in its own format. Read back with the engine's
classes among the reader's ``prototypes``, the material has the fields it was
written with:

.. code-block:: python

    from vrml import x3d
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    x3d.dump(scene, 'model.x3d')
    again = x3d.load('model.x3d', prototypes={'PhysicalMaterial': PhysicalMaterial})

.. code-block:: python

    from OpenGLContext.scenegraph.imagedata import ImageDataTexture
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

    stone = PhysicalMaterial(
        metallic=0.0, roughness=1.0,
        baseTexture=ImageDataTexture(image=colour_image),
        normalTexture=basenodes.ImageTexture(url=['stone-normal.png']),
    )

Material Properties
-------------------

A ``PhysicalMaterial`` supplies the surface properties and the scene supplies the
lighting. The shader combines them into the colour of each pixel:

.. image:: images/diagrams/pbr-1.svg
   :alt: Diagram: material properties and scene lighting feed the PBR shader, which produces the shaded pixel
   :class: diagram

The tables below list the ``PhysicalMaterial`` fields and their defaults.

Surface basics:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Property
     - Default
     - What it controls
   * - ``baseColor``
     - (1, 1, 1)
     - the surface's own colour; tints a metal's reflection
   * - ``metallic``
     - 1.0
     - metal (1) or everyday material (0)
   * - ``roughness``
     - 1.0
     - polished (0) or matte (1)
   * - ``emissiveColor``
     - (0, 0, 0)
     - colour the surface gives off on its own
   * - ``emissiveStrength``
     - 1.0
     - multiplier that makes emissive brighter than white
   * - ``normalScale``
     - 1.0
     - strength of the normal (bump) map
   * - ``occlusionStrength``
     - 1.0
     - strength of the baked occlusion map
   * - ``ior``
     - 1.5
     - index of refraction; sets the base reflectivity and how much glass bends
       the view
   * - ``specular`` / ``specularColor`` / ``specularStrength``
     - 1.0 / (1,1,1) / 1.0
     - weight and tint of the non-metal reflection: ``specular`` (glTF's
       ``specularFactor``) scales the reflectance at every angle, so 0 is a
       surface that reflects nothing and is only diffuse; ``specularColor``
       tints the reflectance at normal incidence, and ``specularStrength``
       multiplies the tint, which may then exceed 1

Optional lobes, each off at 0:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Property
     - Default
     - What it controls
   * - ``clearcoat``
     - 0.0
     - strength of a clear glossy layer on top (car paint, varnish)
   * - ``clearcoatRoughness``
     - 0.0
     - how sharp the clearcoat's highlight is
   * - ``clearcoatNormalScale``
     - 1.0
     - strength of ``clearcoatNormalTexture``: its x and y are multiplied by
       it, as ``normalScale`` does for the base normal map
   * - ``sheenColor``
     - (0, 0, 0)
     - colour of the soft glow at the edges of fabric (velvet, satin)
   * - ``sheenRoughness``
     - 0.0
     - how widely the sheen spreads
   * - ``transmission``
     - 0.0
     - how see-through the surface is (glass, water)
   * - ``thickness``
     - 0.0
     - volume thickness in the shape's own units, for tinting and bending
       transmitted light; glass may be drawn thinner where it measures less
       (:ref:`pbr-volume-thickness`)
   * - ``attenuationColor`` / ``attenuationDistance``
     - (1,1,1) / 1000000
     - colour that light picks up passing through the volume, and over what
       distance in metres; the default and 0 both mean no absorption

Transparency and sidedness belong to the appearance and the geometry, as in
X3D 4:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Property
     - Default
     - What it controls
   * - ``Appearance.alphaMode``
     - ``AUTO``
     - ``OPAQUE``, ``MASK`` (hard cutout), ``BLEND`` (see-through), or
       ``AUTO``: ``BLEND`` where the material's ``transparency`` is above 0
       or its base colour texture has an alpha channel, otherwise ``OPAQUE``
   * - ``Appearance.alphaCutoff``
     - 0.5
     - threshold used in ``MASK`` mode
   * - ``transparency`` (material)
     - 0.0
     - opacity control (1 = fully transparent)
   * - ``solid`` (geometry)
     - true
     - false draws back faces as well as front faces

``physicalmaterial.appearance_alpha(appearance)`` returns the resolved mode and
cutoff.

Further glTF material extensions, each off at its default:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Property
     - Default
     - What it controls
   * - ``diffuseTransmission`` / ``diffuseTransmissionColor``
     - 0.0 / (1,1,1)
     - thin translucency such as leaves, wax or skin
       (``KHR_materials_diffuse_transmission``)
   * - ``anisotropyStrength`` / ``anisotropyRotation``
     - 0.0 / 0.0
     - directional stretch of the highlight (``KHR_materials_anisotropy``)
   * - ``dispersion``
     - 0.0
     - wavelength-dependent refraction, a coloured fringe
       (``KHR_materials_dispersion``)
   * - ``iridescence``, ``iridescenceIor``, ``iridescenceThicknessMin`` /
       ``iridescenceThicknessMax``
     - 0.0, 1.3, 100 / 400
     - thin-film colour shift, as on a soap bubble; thickness in nanometres
       (``KHR_materials_iridescence``)
   * - ``retroreflection``
     - 0.0
     - specular light sent back towards its source, as on road signs and
       safety clothing (``KHR_materials_retroreflection``)
   * - ``multiscatterColor``
     - (0,0,0)
     - light scattered beneath the surface, as in skin, wax and marble
       (``KHR_materials_volume_scatter``); see below
   * - ``scatterStrength`` / ``scatterAnisotropy``
     - 0.0 / 0.0
     - kept, read and written; the shading does not use them, as X_ITE's
       does not

A retroreflective surface evaluates its specular lobes, punctual and
environment, with the view direction mirrored about the normal, and
``retroreflection`` blends from the ordinary lobes (0) to those (1). The
diffuse lobe, clearcoat and sheen are left as they are.

A material with a ``VolumeScatterMaterialExtension`` scatters the light its
diffuse transmission takes in (``diffuseTransmission``, which must be above
0 for anything to scatter). Before the opaque shapes, the pass draws the
scattering ones into a float buffer the size of the view: the light their
diffuse transmission lobes take in from in front and, through the volume,
from behind, and each fragment's distance from the eye
(:mod:`~OpenGLContext.passes.scatter`). Each of their fragments then reads 55
samples of that buffer around it and adds them, weighted by the Burley
diffusion profile over the distance between the two points, times
``diffuseTransmissionColor`` and ``multiscatterColor`` over the single-scatter
albedo the buffer was written with, so that light leaving a thick medium has
its ``multiscatterColor``. The profile reaches ``attenuationDistance``
times ``multiscatterColor`` in each channel, so a scattering material wants a
``VolumeMaterialExtension`` with a distance set. The light scattered many
times leaves the back lobes. Samples are taken from any scattering shape the
buffer holds, weighted by distance, so two such shapes touching on screen at
the same depth share some light. The buffer needs one more fragment sampler
than the texture layers leave on a 32-sampler driver, and a driver with
fewer draws scattering materials without it.

The fragment stage's 32 samplers are taken by the other maps, so the
``retroreflectionTexture``, ``scatterStrengthTexture`` and
``multiscatterColorTexture`` maps are read through the sampler of
``iridescenceTexture``, ``anisotropyTexture`` and ``clearcoatNormalTexture``
respectively, where the material has no map of that channel
(``pbrpass.PBR_SHARED_CHANNELS``). A material with both draws the other map
and the factor alone.

Texture maps are the ``...Texture`` fields described above. Each map varies
its property across the surface (see :ref:`Texture Maps <maps>` above). Where
a map and a factor both exist, they are multiplied. The mapping labels and
``lightmapStrength`` are described under :ref:`bakedlight` and
:ref:`animated-surfaces`. ``wettable`` (true by default) says whether the scene's ``Weather`` wets the
material (:ref:`weather-dry`).

.. rst-class:: technical

The defaults follow the glTF 2.0 specification, so ``metallic`` and
``roughness`` both default to 1.0: a bare material with no maps is a rough,
non-reflective metal until you set them. Authoring tools almost always set
both.

PBR texture sets are widely available under CC0 and similar licences, and
Blender and other editors can apply them to a model before you export it to
glTF.

.. _tone-mapping:

Tone Mapping, Exposure and Colour Space
---------------------------------------

Three settings decide how a lit colour becomes what is written to the window.
Each is a ``ContextDefinition`` field, with an environment variable as its
default, and each matches the X_ITE browser option of the same name.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Values
     - Default
     - Environment
   * - ``toneMapping``
     - ``auto``, ``none``, ``aces_narkowicz``, ``aces_hill``,
       ``aces_hill_exposure_boost``, ``khr_pbr_neutral``
     - ``auto``
     - ``OPENGLCONTEXT_TONE_MAPPING``
   * - ``exposure``
     - a number, 0 or more
     - ``1.0``
     - ``OPENGLCONTEXT_EXPOSURE``
   * - ``colorSpace``
     - ``auto``, ``srgb``, ``linear_when_physical_material``, ``linear``
     - ``auto``
     - ``OPENGLCONTEXT_COLOR_SPACE``

The tone curve takes a lit colour, which can be brighter than 1, to the range
0 to 1:

- ``none`` - no curve; a channel above 1 is clipped.
- ``aces_narkowicz`` - Krzysztof Narkowicz's fit to the ACES filmic curve, per
  channel. Saturated highlights keep their hue.
- ``aces_hill`` - Stephen Hill's fit, which works across the channels in the
  ACES colour space. Highlights desaturate toward white.
- ``aces_hill_exposure_boost`` - Hill's fit with the colour divided by 0.6
  first, which brightens the mid-tones.
- ``khr_pbr_neutral`` - the Khronos PBR Neutral curve: colours below 0.76 pass
  through with a 0.04 offset taken off, so a base colour reads as authored;
  brighter colours compress toward white.

``auto`` draws a scene read from a VRML97 or X3D document with ``none``, which
is X_ITE's default, and every other scene (glTF, a scene built in code) with
``aces_narkowicz``. The curves and their constants are X_ITE 16.4.3's.

``exposure`` multiplies the colour before the curve. A glTF scene lit by
lights in absolute units sets its own exposure from a light meter, and this
multiplies that.

``colorSpace`` says which materials are lit in linear light. A material lit in
linear light has its textures decoded from sRGB and its result encoded to sRGB
as it is written. A material lit in sRGB uses its texels as they are and
writes its result as it is.

- ``linear_when_physical_material`` (what ``auto`` gives) - a
  ``PhysicalMaterial`` and every glTF material are lit in linear light; in a
  document, a ``Material``, an ``UnlitMaterial`` and an unlit appearance are
  lit in sRGB.
- ``linear`` - every material is lit in linear light.
- ``srgb`` - every material is lit in sRGB, and the frame is not encoded.

In a document, the exposure and the curve apply to every colour drawn: a
``PhysicalMaterial``, a ``Material``, an unlit appearance, lines, points and
the ``Background``. In any other scene they apply to the lit materials, the
HDR sky, terrain and vegetation; a colour given as displayed (an unlit glTF
material, a line) is written as it is. With bloom on, the composite applies the curve and the encoding to
the whole frame, and a colour given as displayed is written as the linear
light the composite turns into that colour.

.. code-block:: python

   from OpenGLContext.contextdefinition import ContextDefinition

   definition = ContextDefinition(toneMapping='khr_pbr_neutral', exposure=1.5)

.. code-block:: bash

   OPENGLCONTEXT_TONE_MAPPING=aces_hill oglc-view model.glb

:mod:`OpenGLContext.passes.tonemapping` holds the curves in NumPy
(``tone_map``, ``untone``) beside the shaders' copy in
``shaders/_tonemap_inc.glsl``, and ``display(context)`` answers the curve,
exposure and colour space a frame is drawn with.

The lit programs hold the one curve the frame's display names and its inverse; changing the curve (``toneMapping`` of the context, or a scene whose
``auto`` resolves to another) compiles them again. ``scripts/shader_cost.py --tone`` sizes a program with one curve.

.. _shading:

Shading
~~~~~~~

``ContextDefinition.shading`` (``OPENGLCONTEXT_SHADING``) is X_ITE's and
X3D's ``Shading`` browser option:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Value
     - Draws
   * - ``point``
     - each polygon as its corners
   * - ``wireframe``
     - each polygon as its edges
   * - ``flat``
     - each face lit with its own normal, worked out per fragment from the
       face's plane; a document's Material textured as ``gouraud``
   * - ``gouraud``
     - a document's Material lit without its textures, and the lit colour
       multiplied by the main texture (ISO/IEC 19775-1, 17.2.2.7): the
       ``diffuseTexture``, else the appearance's ``texture``; a
       ``MultiTexture`` starts its stages from the lit colour
   * - ``phong``
     - a document's Material lit with its texture multiplying the diffuse
       colour (17.2.2.5)
   * - ``auto`` (default)
     - ``gouraud`` for a VRML97 or X3D document, X_ITE's default; ``phong``
       for every other scene

``gouraud`` and ``phong`` differ only for a textured ``Material`` in a
document: under ``gouraud`` the texture darkens the specular highlight and
the emissive colour as well as the diffuse colour. Both light each fragment;
neither interpolates colours from the vertices. A texture projector casts
onto the diffuse colour under either. ``point`` and ``wireframe`` set the
polygon mode for the scene's geometry, after the background is drawn; lines
and points are drawn as they are.

.. rst-class:: technical

X_ITE encodes to sRGB with a power of 1/2.2; the engine uses the piecewise
sRGB transfer function. The two differ by at most 10 levels in 255, in the
darkest values.

Lighting the Scene
------------------

The PBR renderer lights surfaces in two ways at once: with direct lights (sun,
lamps, spotlights) and with the surrounding environment.

.. _many-lights:

Many lights
~~~~~~~~~~~

A scene may have up to 1024 lights, and each surface is lit by every point and
spot light that reaches it, wherever the camera is. A light's reach is its
``radius`` in X3D and VRML97, or its ``range`` on a ``KHR_lights_punctual``
light. The shader divides the world into cells, lists for each cell the lamps
that reach it, and shades a pixel by the list for its cell. The cost of a pixel
follows the number of lamps that reach the cell it is in, so give each lamp the
shortest reach that looks right.

.. code-block:: python

   lamps = [PointLight(location=(x, 2.5, z), radius=6.0, color=(1.0, 0.8, 0.5))
            for x in range(-40, 41, 8) for z in range(-40, 41, 8)]

The GPU time of the lit pass is the number of lamps that reach each pixel times
about 50 microseconds a 1920 by 1080 frame (Radeon 8060S). In a field of 400
shapes 30 m across, 64 point lamps of 22 m reach take 3.4 ms of GPU time, and 64 of
4 m reach take 0.13 ms; a lamp that reaches no pixel of a shape costs that shape
nothing. ``scripts/scene_sweep.py run --scenes lights/point64,lights/point64-near``
measures both. The 8 lamps nearest the camera are read from uniforms and the rest
from the lists; 16 lamps take 1.46 ms of CPU time a frame where one lamp takes 0.83.

X3D's default ``radius`` is 100, which in a room-sized scene is every lamp
reaching every pixel. A glTF light with no ``range`` reaches everywhere.

A scene with more than 8 lights compiles the shaders that read the lists the
first time it is drawn. ``maximumLights`` (``OPENGLCONTEXT_MAXIMUM_LIGHTS``,
default 1024) caps how many lights are shaded: directional and shadowed ones
first, then, of the rest, those that matter most to the camera: a light's
strength (its intensity times its brightest colour channel) over the square of
its distance. The choice is made again once the camera has moved a quarter of
the way to the nearest light left out. At 8 or fewer, the lights nearest the
camera are bound and no lists are made.

A light is read from its node once, and again when one of its ``color``,
``intensity``, ``ambientIntensity``, ``location``, ``direction``, ``attenuation``,
``radius``, ``beamWidth`` or ``cutOffAngle`` is set or a transform above it moves.
Only that light's row of the lists is rewritten and uploaded, so lamps that flicker
cost in proportion to the lamps that flicker, and a scene whose lights do not
change does no work for them. The lists are made again when a light moves or
changes its reach; setting any other field of a light (``on``, ``global``,
``shadows``), or adding or removing one, makes the set of lights again. A flicker
does not draw a shadow map again.

:doc:`Zones <zones>` and a light's ``global`` field switch listed lamps on and
off for each object as they do other lights. A scene may combine them in 128
different ways; lamps past that are switched as the 128th combination is.

The limits:

* Directional lights and lights with a shadow map are not listed. There are 8
  places for them, the headlight's among them, and 4 shadow maps (8 with cube-map arrays)
  (:doc:`shadows`), given to the directional lights first and then in scene
  order.
* Particles, volume rendering and the X3D shader nodes are lit by 8 lights:
  the directional and shadowed ones, then the lamps nearest the camera.
* The compatibility profile and the WebGPU renderer light a scene with 8
  lights.
* The lists take one texture unit of the fragment shader. A driver with none to
  spare binds the 8 lamps nearest the camera and logs a warning. On a driver
  with 32 units, the program compiled with every optional part has no unit
  left for volume scatter.
* A light's array fields are read when they are assigned. After changing one
  in place (``light.location[0] = 2``), assign it (``light.location =
  light.location``).

.. _environment-lighting:

Environment Lighting (Reflections and Ambient)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Real surfaces reflect their surroundings and pick up soft light from the whole
scene, not only from direct lights. The renderer supplies this "image-based
lighting" from a built-in studio environment. Metals get something to reflect,
and other surfaces get a gentle fill light. It is on by default.

The studio is bright, so that metal has a strong reflection. A metal reflects
it at full strength; the diffuse light and the reflection it gives a non-metal
are scaled by ``iblStudioFill`` (default 0.15) in a scene that
has lights of its own, so a floor lit by a spotlight is not lifted toward white
and the spotlight's shadow stays visible. A scene with no lights is lit by the
studio and the default headlight alone, and the studio keeps its full strength.
An environment the scene supplies -- an ``HDRBackground``, an
``ImageBasedLight`` or a glTF image-based light -- lights at its own strength.
:func:`OpenGLContext.scenegraph.dusksky.dusk_panorama` paints a sky for an ``HDRBackground`` in code: an equirectangular
float image in linear radiance, with a graded dusk (indigo overhead, purple through the middle, a pink and orange glow about the
point where the sun went down, with values above 1 there), cloud lit from below and, as ``night`` goes from 0 to 1, a darker sky with
stars. ``HDRBackground(image=dusk_panorama(2048, night=0.0))`` draws it and lights the scene with it; ``setImage`` with another
panorama changes the time of day. ``brightness`` scales the sky, and the same ``seed`` makes the same sky.

Three environment variables adjust the built-in one:

- ``OPENGLCONTEXT_IBL_INTENSITY`` - scales the environment and ambient
  strength (default 1.0). The viewer sets it to 0.4 so cast shadows stay
  visible.

- ``OPENGLCONTEXT_IBL`` - ``auto`` (the default), ``full``, ``analytic`` (a
  cheaper approximation) or ``off`` (flat ambient, no reflections).

- ``OPENGLCONTEXT_IBL_STUDIO_FILL`` - the fraction of the built-in studio that
  a non-metal gets in a scene with lights of its own (default 0.15). 1.0 lights
  it at the studio's own strength.

All three are also ``ContextDefinition`` fields (``iblIntensity``, ``ibl`` and
``iblStudioFill``), which a settings screen can change while the program runs; see
:doc:`environment` and :ref:`overlayui-settings`.

A scene can supply its own environment. ``HDRBackground`` takes an
equirectangular panorama: a Radiance ``.hdr``, the usual HDRI format, or an
OpenEXR ``.exr`` with the ``OpenGLContext[exr]`` extra. It draws the
panorama as the sky and registers it as the lighting environment, so metals
reflect the sky that is behind them. The panorama keeps values above 1.0 where
the sun and sky are brighter than white, which an 8-bit image cannot store.
The visible sky is exposure-scaled and
tone-mapped in the same way as lit geometry, so the sky and the lit surfaces
match. A ``CubeBackground`` of six LDR JPEG faces is cheaper, but it does not
light the scene.

.. _pbr-panorama-sun:

The sun of a panorama
~~~~~~~~~~~~~~~~~~~~~

A photographed sky holds much of its light in its sun: the sunflowers panorama
of the glTF research scenes holds half of it within a degree of the sun. In the
image-based light that sun casts no shadow, and a traced ray finds it so seldom
that its light arrives as scattered bright samples. With ``sunLight`` set, an
``HDRBackground`` lights the scene with the sky without its sun, and
``sunLightNode(intensity)`` returns the sun as a ``DirectionalLight`` that casts
shadows, or None where the panorama has no sun, for the application to add to
its scene:

.. code-block:: python

   sky = HDRBackground(sunLight=True, image=pixels)
   sun = sky.sunLightNode(intensity=1.0)    # the context's iblIntensity
   scene.children.append(sky)
   if sun is not None:
       scene.children.append(sun)

The light's intensity is the sun's illuminance, in the panorama's units, times
``intensity``, which is the scale the image-based light is drawn at; the sun
and the sky then keep the shares of the light they have in the panorama. The
sky drawn behind the scene keeps its sun. A capture of the scene from a point (a
light-probe grid's probes, a zone's probe, a mirror probe) is light that
surfaces are lit and reflected by, so it draws the sky without its sun, in
linear radiance whatever the frame's tone curve. ``sunSplit()`` and ``sun`` give the
sun found (:class:`~OpenGLContext.loaders.panoramasun.Sun`: its direction,
illuminance, colour and angular radius) and the sky left.

:func:`OpenGLContext.loaders.panoramasun.split_sun` does the finding. A source is
a sun where its brightest texel is 100 times the panorama's median luminance or
more, where the texels that bright within 3 degrees of it hold 90 per cent of
the bright light within 9 degrees, and where it gives a plane facing it at least
10 per cent of the light the whole panorama does. A bright strip of studio
lights or a bright horizon is not one, and a panorama with no sun is used as it
is. Its texels are filled with the mean of the sky between 3 and 6 degrees from
it. Finding the sun of a 2048-texel-wide panorama takes about 0.15 s, on the
thread that installs the image.

.. _pbr-dusk-sky:

A generated sky
~~~~~~~~~~~~~~~

``OpenGLContext.scenegraph.dusksky`` makes a panorama for an ``HDRBackground`` from NumPy, with no file:

.. code-block:: python

   from OpenGLContext.scenegraph import dusksky
   from OpenGLContext.scenegraph.hdrbackground import HDRBackground

   sky = HDRBackground(image=dusksky.panorama_for('dusk', 2048, sun_azimuth=0.7), exposure=1.0)

``dusk_panorama(width, ...)`` returns ``(width // 2, width, 3)`` float32 radiance, linear, with values above 1 in the glow. The columns run
round the horizon from -z toward +x, so the picture is a function of direction and the same ``seed`` makes the same sky.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Argument
     - Default
     - Meaning
   * - ``sun_azimuth``
     - 0.35
     - The sun's direction round the horizon, in radians from -z toward +x.
   * - ``sun_elevation``
     - -2
     - The sun's height in degrees above the horizon; below it where negative.
   * - ``night``
     - 0
     - 0 to 1: lowers the sun a further 14 degrees as it goes from 0 to 1, which darkens the sky from dusk to night.
   * - ``cloud``
     - 0.55
     - The share of the sky that cloud covers, 0 to 1.
   * - ``overcast``
     - 0
     - 0 to 1: how far a low cloud deck covers the sky. The wisps of ``cloud`` thin out as it rises, and at 1 the whole sky above the horizon
       is the deck.
   * - ``haze``
     - 0.3
     - The thickness of the air near the horizon, 0 to 1. More widens the bright band and softens it.
   * - ``stars``
     - True
     - Show the stars once the sun is 6 degrees below the horizon; they are at full strength from 14.
   * - ``brightness``
     - 1
     - A multiple of the whole sky.
   * - ``seed``
     - 7
     - Places the cloud and the stars.

With the sun 10 degrees or more above the horizon the sky is a day sky with the sun's disc in it. From the horizon down it is the
twilight: a thin band of orange on the horizon, pink above it and purple above that, brightest toward the sun's azimuth, with a pink belt over a dark
band opposite the sun. The cloud is a fractal layer lit from below on the sun's side: its thin edges glow, and its thick middles
stay dark. An ``overcast`` sky is a deck instead: broad soft patches of thicker and thinner grey-violet cloud, with no edges and
no clear sky between, lit from below by the horizon's glow so that it is brightest at the horizon and darker overhead, and grey in
daylight. The deck is the sky of rain; :ref:`weather-sky` keeps a background's panorama in step with a ``Weather``'s ``overcast``. The sun is below the horizon at dusk and has no disc. ``panorama_for`` takes one of ``day``, ``dusk``, ``late`` and ``night``
(``dusksky.TIMES``) and changes to the arguments above. ``irradiance(panorama, normal)`` is the light a surface facing ``normal`` receives
from the panorama, and ``view_of(panorama, azimuth)`` a picture of it as a camera sees it, tone-mapped.

.. figure:: images/dusksky-strip.jpg
   :alt: Four views of the generated sky toward the sun: a pale blue day sky with the sun's glare, a dusk sky with an orange band on the horizon under pink and purple cloud, a late dusk with the band lower and fainter, and a dark blue night sky with a few stars

   ``panorama_for`` at ``day``, ``dusk``, ``late`` and ``night``, looking toward the sun.

The panorama lights the scene as every environment does, so the surfaces that face the band are lit warm and those that face away from it are not.
The Fog's haze beyond the volumetric grid takes its colour from the same panorama (:ref:`vulkan-aerial-perspective`).

The environment is the bound background's. While another background is
bound, an ``HDRBackground`` that is switched off neither lights nor is
reflected by the scene. In a scene read from an X3D or VRML97 document, which
has no built-in studio environment, a bound ``Background`` supplies its own
sky and ground colours as the environment (``Background.gradientPanorama``: an
equirectangular panorama of 32 rows, the colours as linear radiance), so a
metal reflects the gradient behind it; a gradient of black alone supplies
none. An ``EnvironmentLight`` in the document takes precedence over either.
A panorama an application registers with ``ibl.set_equirect_env`` stays under
every background.

A background inside a rotating ``Transform`` is drawn turned, and the
environment it supplies turns with it: the GL pass sets the shader's
``envTurn`` to the inverse of the rotation of the background's path, and the
scene's probe is read through it (zone probes are not). The WebGPU and Vulkan
pass does the same with the ``environment_turn`` of its frame block. A move of
the ``Transform`` costs no re-filtering of the environment on either.

A zone changes the environment lighting inside a region: a room can be lit
at a fraction of the sky's strength, or by a probe captured inside it, so a
roofed room is dark and lit through its door while the street outside keeps
the sky. The change is worked out per fragment, and lightmaps and light grids
are not scaled by it. See :doc:`zones`.

.. _image-based-light-node:

A document's own environment: ``ImageBasedLight``
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

A glTF file can ship the environment it was lit under, already convolved, as
an ``EXT_lights_image_based`` light (:doc:`gltf`). The loader makes an
``ImageBasedLight`` node of it (``OpenGLContext.scenegraph.imagebasedlight``),
which a scene's ``{"light": n}`` or a zone's (:doc:`zones`) selects:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Default
     - Meaning
   * - ``intensity``
     - 1.0
     - Multiplies the light's diffuse and specular contribution.
   * - ``rotation``
     - (0, 0, 0, 1)
     - A quaternion ``(x, y, z, w)`` turning the environment. It is applied as
       the light is drawn into the probe, so the probe holds a world-aligned
       cube.
   * - ``irradianceCoefficients``
     - none
     - Nine RGB spherical-harmonic coefficients, l ≤ 2, of the irradiance
       (the cosine-weighted integral of the radiance, so a uniform sky of
       radiance *L* has irradiance π\ *L*).
   * - ``specularImageSize``
     - 0
     - The width in texels of the largest specular mip.

The specular images are held in the node's ``specular`` attribute rather than
a field: a list of mip levels, finest first, each six linear float ``(n, n,
3)`` faces in GL order (+X, -X, +Y, -Y, +Z, -Z). A four-channel PNG face in the
file is read as RGBD HDR.

``irradiance_faces(size)`` evaluates the coefficients into six ``(size, size,
3)`` faces holding irradiance over π, the value the PBR shader multiplies the
albedo by. ``IBLProbe.upload_light`` puts both into one layer of the probe the
first time the light is needed, and again whenever one of its fields is set
(``ImageBasedLight.version``), which is how an animation of its intensity or
rotation reaches the frame. The specular mips go into a cube of their own,
and each of the probe's levels is drawn from it on the GPU, turned and scaled:
the light's mips span perceptual roughness 0 to 1 evenly whatever their
count, as ``EXT_lights_image_based`` lays them out, and the probe's level for
roughness *r* reads the light's chain at level *r* (count - 1), between the
two mips either side (``ibl.roughness_lod``). A light whose ``prefiltered`` is
false (an ``EnvironmentLight``'s ``specularTexture``) holds the environment
itself, which the probe GGX-filters for each roughness. A light with no
specular images is not uploaded. A zone's light needs the ``full`` probe and
cube-map arrays (GL 4.0 or ``ARB_texture_cube_map_array``).

In ``auto`` mode, environment lighting adapts to the frame rate. When the
frame rate stays below 45 frames a second for 30 frames it steps down to
``analytic``, never further; after 45 frames above 75, and at least 60 frames
after stepping down, it steps back up. A few slow frames, such as those in
which programs compile, change nothing: each step changes every glossy surface
at once. Choosing a
mode explicitly turns adaptation off. A run started with ``--capture`` also
keeps the mode it started with, so the captured image does not depend on how
far the mode had recovered when the frame was taken. Shadow cascades are fixed
for a capture for the same reason.

.. _bakedlight:

Baked Lighting: Lightmaps and the Light Grid
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Some worlds have their lighting computed when they are built, and store the
result instead of computing it every frame. The renderer reads two forms of
that stored lighting, and a scene can use either or both.

A **lightmap** stores the light painted onto the surfaces, addressed by a
second UV set. Give the material a ``lightmapTexture``, set its
``lightmapTextureMapping`` to ``'TEXCOORD_1'``, and set its exposure with
``lightmapStrength`` (default 1.0). The lightmap is read as linear light, not
as an sRGB colour, because baked lighting is written directly to eight bits.
Decoding it as sRGB would make the level look unlit.

A material's ``lightmap`` field takes a :class:`~OpenGLContext.scenegraph.lightmap.Lightmap`
node instead: its image or its directional pair, its coordinate set and its intensity. A
directional lightmap keeps the direction of the strongest light, so a normal map still changes the
baked light, and it takes the place of the environment's diffuse light. See :doc:`lightmaps`.

A lightmap covers only the surfaces that existed when the world was built.
Objects added later, such as a character, a pickup, a door or a projectile,
have no lightmap coordinates. In a level that uses baked lighting and has no
lamps, nothing would light them. A **light grid** stores the same lighting for
these objects: a regular grid of samples over the world, each holding the
light at that point as an ambient term and a directional term. The pass looks
up each object's position in the grid, so an object is lit by the light where
it stands.

.. code-block:: python

   from OpenGLContext.scenegraph.lightgrid import LightGrid

   scene.children.append(LightGrid(
       origin=(-40.0, -2.0, -40.0),      # world position of sample (0, 0, 0)
       spacing=(1.6, 3.2, 1.6),          # metres between samples on each axis
       counts=[51, 9, 51],               # samples along x, y and z
       ambient=ambient,                  # one linear colour per sample
       directional=directional,          # one linear colour per sample
       direction=direction,              # a unit vector towards the light
       intensity=2.0,                    # the exposure the lightmaps use
   ))

The sample arrays are flat, with x varying fastest: ``index = ix + counts[0] *
(iy + counts[1] * iz)``. Sampling is trilinear and clamps at the edges, so an
object past the last sample keeps the light of the nearest one instead of
going dark. A scene uses one grid: the first one found that has samples.

The grid costs one interpolation and three uniforms per object per frame, and
only in scenes that have a grid. Its limits:

- A surface with its own lightmap does not read the grid. Both come from the
  same lighting solution, and using both would light that geometry twice.

- Each object takes one sample, at the centre of its bounding volume, so the
  light does not vary across one object. At the spacing of a typical baked
  grid, this suits figures and props.

- Instanced draws do not read the grid. A group of shapes drawn in one call
  could share only one sample, which would be wrong for all but one of them.

- The :doc:`VRML97 core shader <renderpasses>` reads neither the grid nor
  lightmaps. Baked lighting is PBR only.

twig-bb builds a grid from a Quake 3 map's lightvol lump, in
``twig_bb/lighting.py``, which shows the sample layout in use.

.. _shadows:

Shadows
-------

The PBR renderer casts dynamic shadows, and they are on by default.
Directional lights (a sun) shadow the whole scene, spot lights cast a cone of
shadow, and point lights cast shadows in every direction. Turn shadows off
with ``OPENGLCONTEXT_SHADOWS=0``, or soften spot-light shadows with
``OPENGLCONTEXT_SHADOWS_SOFT=1``.

The :doc:`VRML97 core lighting shader <renderpasses>` uses the same shadow
system. See :doc:`Shadows <shadows>` for how it works and all its controls.

.. _fog:

Fog
---

Put a ``Fog`` node in the scene, and the view fades into its colour with
distance. The pass finds the bound ``Fog`` node while it gathers the frame, in
the same way it finds the background. No other setup is needed:

.. code-block:: python

   from OpenGLContext.scenegraph.basenodes import Fog

   Fog(color=(0.06, 0.20, 0.32),     # the colour as displayed
       visibilityRange=18.0,          # metres to total obscurity; 0 is off
       fogType='EXPONENTIAL')         # or 'LINEAR', the default

``Fog`` is the VRML97 node, with the fields that specification defines
(`ISO/IEC 14772-1 6.19
<https://www.web3d.org/documents/specifications/14772/V2.0/part1/nodesRef.html#Fog>`__).
Because fog is a node, it belongs to a place in the scene: it binds and stacks
like a viewpoint. Under water, a smoke-filled room and clear air outside can
be three ``Fog`` nodes in one scene, with one in force at a time:
``fog.set_bind = True`` puts one in force, and ``set_bind = False`` returns to
the one it covered (:ref:`X3D binding <x3d-binding>`).

Both curves follow X3D's equation (ISO/IEC 19775-1, 17.2.2.3): the colour as
displayed, after tone mapping, is mixed with the fog colour, so a ``LINEAR``
fog leaves an object ``(visibilityRange - distance) / visibilityRange`` of its
own colour, at its distance from the viewer. Both passes fog lit, unlit and
vertex-coloured shapes, points and lines; text and the overlay are not
fogged. X3D's
``LocalFog`` fogs only its own group (:doc:`X3D <x3d>`). The instanced
:ref:`vegetation <vegetation-fog>` and the :ref:`splat terrain <terrain-fog>`
are fogged by the bound ``Fog`` too.

Choosing a fog curve
~~~~~~~~~~~~~~~~~~~~

Both curves reach total obscurity at ``visibilityRange``. They differ in how
the fade progresses on the way:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - ``fogType``
     - Fades
     - Suits
   * - ``LINEAR``
     - in proportion to distance, from the first metre
     - haze, aerial perspective, hiding the far edge of a terrain patch
   * - ``EXPONENTIAL``
     - slowly at first, then quickly
     - a medium such as water or smoke, where nearby objects are clear and the
       far wall is not

A linear fade tints a weapon in the player's hands as much as the wall behind
it, so the view looks like a coloured pane of glass over the screen. Use
``EXPONENTIAL`` for the look of being inside a medium. For an underwater view,
use a fog rather than a full-screen overlay, because an overlay has no depth.

How fog is applied
~~~~~~~~~~~~~~~~~~

X3D's two curves mix the fog colour into the colour as it is displayed, after
the tone map, as X3D's equation is written. The engine's aerial-perspective
fog (a density, which terrain sets) mixes in linear HDR before the tone map,
which keeps fogged highlights from posterising. One uniform carries the scale
for every mode: the reciprocal of the visible range, or the density, which the
shader multiplies by the fragment's distance. A scene with no ``Fog`` renders
unchanged, because the fog mode uniform stays at zero.

With bloom on (``OPENGLCONTEXT_BLOOM=1``), the composite tone-maps the whole
frame. A colour X3D gives as displayed -- a surface in an X3D fog, a Phong or an unlit
one -- is written as the linear colour the composite displays as that colour,
so it looks the same with bloom on or off, and blooms only as far as its
displayed colour is bright.

A transform above a ``Fog`` node scales its ``visibilityRange``, because the
specification puts the range in the node's local coordinates. A model authored
with its own fog keeps the right fog when placed at a different size.

.. rst-class:: technical

``OpenGLContext/scenegraph/fog.py`` holds the node and the mode codes. The
pass reads the node in ``flateffects._FlatEffectsMixin.applyFog`` and passes
it to the shader through ``PBRShaderProgram.set_fog(density, color, mode)``.

.. _animated-surfaces:

Surfaces that move
------------------

Three things can move a PBR surface at run time, at very different costs. Use
the cheapest one that does the job.

1. The texture transform: a few uniforms
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The appearance's ``textureTransform`` is read for each draw as a handful of
uniforms. Assigning a field of the transform node is drawn from the next frame
and does nothing else. A scrolling conveyor belt, a rotating fan or a
stretching liquid costs only this, however large the surface is.

.. code-block:: python

   belt = TextureTransform(mapping='TEXCOORD_0:belt')
   material.baseTextureMapping = 'TEXCOORD_0:belt'
   appearance = Appearance(material=material, textureTransform=belt)
   ...
   belt.translation = (u_offset, 0.0)

The transform applies to the channels whose mapping label is its ``mapping``.
Give the lightmap a different label (``'TEXCOORD_1'``) so a scrolling texture
does not move the baked lighting with it. A single transform with an empty
``mapping`` applies to every channel.

2. Colour, opacity and texture: one uniform or one bind
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``baseColor``, ``emissiveColor`` and ``transparency`` are ordinary material
fields. Assigning any of them uploads the block again. To swap a map, assign
its field (``material.baseTexture = texture``) or call
``material.setTexture('baseColor', texture)``. A shape wearing the material is
grouped for :doc:`instancing <instancing>` by the maps it has now.

3. The vertices: a CPU pass and a buffer upload each frame
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When a matrix cannot express the movement, such as a wave that moves the
geometry or a churn whose offset depends on each vertex's position, give the
mesh a **surface deformer**:

.. code-block:: python

   def churn(positions, normals, texcoords):
       return positions + wave(positions, clock.now), normals, texcoords

   mesh.set_surface_deformer(churn)     # applies at once
   ...
   mesh.refresh_surface()               # each frame; calls the deformer again

The deformer is the third stage of the pipeline that morph targets and
skinning use. The mesh keeps its rest arrays and applies morph, then skin,
then surface. A version counter is bumped, and each per-context GPU object
uploads the dynamic vertex buffers again. Three rules apply:

- The deformer always receives the rest pose (after morph and skin), never its
  own previous output. Deforming the previous frame would compound, and a
  one-unit wave would move the surface away within a few seconds.

- The deformer receives copies, so writing to them in place cannot corrupt the
  rest arrays.

- UVs are uploaded as a dynamic buffer only if the mesh says they move
  (``deforms_texcoords``, true once a deformer is set and the mesh has texture
  coordinates). Morphing and skinning never move UVs, so a skinned character
  does not upload them each frame. The dynamic buffers are chosen when the
  mesh is first drawn, so set the deformer before that.

A deformer that returns nothing usable leaves the mesh unchanged, so malformed
content loses its effect but keeps its surface.

.. rst-class:: technical

See ``scenegraph/pbrmesh.py``: ``set_surface_deformer``, ``refresh_surface``,
``deforms_texcoords``, and stage 3 of ``_apply_deform``. twig-bb uses all three
kinds of movement for Quake 3 ``.shader`` scripts; ``twig_bb/animator.py`` is
a worked example.

The Shading Math
----------------

.. rst-class:: technical

This section is a short overview. You do not need it to use the renderer. For
a walkthrough of the fragment shader, with every texture, uniform and buffer
it reads and how each lobe is computed and combined, see :doc:`the PBR
uber-shader <ubershader>`.

.. rst-class:: technical

Direct light uses the Cook-Torrance microfacet model: a specular term plus a
Lambertian diffuse term. The specular term is the product of three functions,
``D * V * F``:

- D - the GGX / Trowbridge-Reitz normal distribution: how microfacets are
  oriented for a given roughness.

- V - the height-correlated Smith visibility term. It combines the geometric
  shadowing/masking *and* the ``1 / (4·NdotL·NdotV)`` denominator, so the
  shader multiplies ``D * V * F`` with no separate denominator.

- F - the Fresnel-Schlick term: reflectance rising at grazing angles.

.. rst-class:: technical

The diffuse term is ``albedo / π``, scaled by ``(1 - F)`` to conserve energy
and by ``(1 - metalness)`` because metals have no diffuse reflection. The BRDF
works with ``alpha = roughness²``. The roughness you set is squared exactly
once. The direct and environment lighting paths share the same convention
through one include, ``shaders/_brdf_inc.glsl``, so both use the same lobe.

.. rst-class:: technical

Environment lighting uses the split-sum approximation: a prefiltered
environment cube (one blur level per roughness), an irradiance cube for
diffuse ambient, and a BRDF lookup table. All three are computed once from the
environment, and computed again if the environment changes.

.. rst-class:: technical

Colour - lighting is computed in linear colour. Base-colour and emissive
texels are decoded from sRGB when read. The final colour goes through the
tone curve (:ref:`tone-mapping`) and is encoded to sRGB. Because the shader encodes sRGB
itself, ``GL_FRAMEBUFFER_SRGB`` stays disabled (see :ref:`srgb-output`).

.. rst-class:: technical

One shader for the scene - clearcoat, sheen and transmission are branches in a
single "uber-shader", controlled by uniforms that are constant for each draw
call. The whole scene binds one program instead of switching shaders per
material, and every fragment in a draw takes the same branch. The three
optional lobes are also controlled by compile-time defines, all on by default.
A constrained platform can compile a smaller shader without some of them; the
choice is made once per platform, not per material. Material factors are
packed into a std140 uniform buffer, built once per material and reused
across frames.
