Loading glTF
============

.. rst-class:: introduction

OpenGLContext loads glTF 2.0 and binary GLB models and renders them with the
:doc:`PBR renderer <pbr>`. This page covers what the loader supports and how
to load models from your own code. To open a model and look at it, use
:doc:`oglc-view <viewer>`, the viewer for every format this project reads.

`pygltflib <https://gitlab.com/dodgyville/pygltflib>`__, a core dependency,
parses the file. OpenGLContext then maps the parsed glTF onto its own
scenegraph nodes and PBR materials.

Opening a model
---------------

Reading glTF needs no optional extra. ``pygltflib`` is a core dependency and
the base install registers the viewer command. Add the ``glfw`` extra, because
the viewer runs on the GLFW backend:

.. code-block:: bash

   pip install "OpenGLContext[glfw]"

Then open a model from a local file, a URL, or the ``GLTF`` environment
variable:

.. code-block:: bash

   oglc-view path/to/model.glb
   oglc-view https://example.com/model.glb
   GLTF=path/to/model.gltf oglc-view

The viewer selects the core profile, the PBR renderer, the GLFW backend and
shadows itself, so you do not need to set any environment variables.
:doc:`The viewer <viewer>` covers everything else about it: the other formats
it opens, its :ref:`controls <viewer-controls>`, its library of samples,
capturing a frame and embedding it. The rest of this page is specific to glTF.

Two viewer behaviours come from the glTF file itself:

- PageUp / PageDown (or ``p`` / ``n``) step through the cameras baked into the
  model, if it has any.

- If the file contains no lights, the viewer adds a default rig of a sun and a
  fill light, so the model is lit.

Files with external resources
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A binary ``.glb`` is self-contained, so a URL to a ``.glb`` works directly.

A text ``.gltf`` usually references external ``.bin`` and texture files by a
URI *relative to the document*. To resolve those references, the loader needs
to know where the document came from. ``load_gltf_url()`` (see
:ref:`Loading from Python <gltf-python>`) keeps the document's URL and
resolves each reference against it, so a remote multi-file ``.gltf`` opens
with its geometry and textures. Fetching the document yourself and passing
its bytes to the loader loses that base URL, and the references cannot be
resolved.

External resources are fetched through the loader's resolver. It allows only
the document's own origin (scheme, host and port), checks every redirect
against it, caps each download's size, and caches downloads on disk. A
document cannot pull in a reference from another host, such as a cloud
metadata address. :doc:`Loading content you did not write <untrusted>`
describes these rules for every loader.

In a compatibility profile
~~~~~~~~~~~~~~~~~~~~~~~~~~

A model loaded into a compatibility-profile context is drawn by the
fixed-function pass. Each material is lit through ``glMaterial`` from its
factors: the base colour becomes the diffuse colour, metalness and roughness
set the highlight, and the emissive colour at its strength becomes the
emission. The base colour map is drawn over them. The other texture maps,
image-based lighting and GPU skinning need the PBR pass. A skinned model is
posed on the CPU in the fixed-function pass.

.. _gallery:

Sample gallery
--------------

These are Khronos glTF sample models rendered by the PBR pass. Each one shows
a different part of the material model.

.. figure:: images/gltf/DamagedHelmet.jpg
   :alt: DamagedHelmet

   DamagedHelmet -- base colour, metallic/roughness, normal and emissive maps.

.. figure:: images/gltf/MetalRoughSpheres.jpg
   :alt: MetalRoughSpheres

   MetalRoughSpheres -- a sweep of metalness and roughness.

.. figure:: images/gltf/WaterBottle.jpg
   :alt: WaterBottle

   WaterBottle -- brushed metal and printed labels.

.. figure:: images/gltf/BoomBox.jpg
   :alt: BoomBox

   BoomBox -- fine metal and plastic detail at small scale.

.. figure:: images/gltf/BarramundiFish.jpg
   :alt: BarramundiFish

   BarramundiFish -- organic surface with a subtle clearcoat.

.. figure:: images/gltf/Duck.jpg
   :alt: Duck

   Duck -- a classic simple textured model.

.. figure:: images/gltf/IridescentDishWithOlives.jpg
   :alt: IridescentDishWithOlives

   IridescentDishWithOlives -- glass transmission
   (``KHR_materials_transmission``).

.. rst-class:: technical

The loader carries a list of the Khronos sample models and fetches them on
demand, at the commit of the ``glTF-Sample-Assets`` repository that
``OpenGLContext.loaders.gltf.SAMPLE_MODELS_REVISION`` names, so every machine
draws the same models. ``oglc-gltf-demo`` uses that list to browse the whole sample set with
the Khronos reference screenshots beside each render. A model the demo table
gives a black backdrop and no environment (``DirectionalLight``, the point
light tests) is lit by its own lights alone: the demo draws it with no sky
light and no shadows, and an explicit ``--environment`` or ``--shadows`` keeps
what was asked for.

What the loader supports
------------------------

The loader imports meshes with their materials, textures, lights, cameras and
animation:

- PBR metallic-roughness materials - base colour, metallic and roughness
  factors and textures.

- Texture maps - base colour, metallic-roughness, normal (with scale),
  occlusion (with strength) and emissive.

- Alpha - opaque, mask (with cutoff) and blend modes.

- Cameras - each camera in the file becomes a viewpoint: a perspective camera a
  ``Viewpoint`` and an orthographic one an ``OrthoViewpoint`` whose window is
  ``(-xmag, -ymag, xmag, ymag)``. A perspective camera's ``aspectRatio`` is
  kept beside its ``Viewpoint``; the projection takes the window's shape, as
  X_ITE's does. In the viewer, PageUp / PageDown cycle through them.

- Lights - ``KHR_lights_punctual`` directional, point and spot lights.

- Animation - keyframed node transforms, skinning and morph targets.
  ``KHR_animation_pointer`` drives these properties of the glTF Object Model:
  a node's ``translation``, ``rotation``, ``scale``, ``weights`` and
  ``weights/{i}`` and its ``KHR_node_visibility`` ``visible``; a material's
  ``alphaCutoff``, ``emissiveFactor``, ``normalTexture/scale``,
  ``occlusionTexture/strength``, the ``pbrMetallicRoughness`` factors
  (``baseColorFactor`` with its alpha for a material that blends or masks),
  every factor of the ``KHR_materials_*`` extensions the loader reads,
  ``KHR_materials_clearcoat``'s ``clearcoatNormalTexture/scale``, and each
  texture's ``KHR_texture_transform`` ``offset``, ``rotation`` and ``scale``
  (a texture that declares no transform, or shares one with another texture,
  is given its own); a punctual light's ``color``, ``intensity``, ``range``
  and spot cone angles; a perspective camera's ``yfov``, ``aspectRatio``,
  ``znear`` and ``zfar``, and an orthographic one's ``xmag``, ``ymag``,
  ``znear`` and ``zfar``; an ``EXT_lights_image_based`` light's ``intensity``
  and ``rotation`` (interpolated as a quaternion, as a node's rotation is).
  A pointer to any other property is logged once, with its path, and its
  channel left out while the clip's other channels play.

- Required extensions - a document whose ``extensionsRequired`` lists an
  extension the loader does not read is reported, naming each, and loaded
  without it. ``gltf.loader.SUPPORTED_EXTENSIONS`` is the set read, and
  ``unread_required(document)`` lists what a parsed document requires
  outside it.

- Tangents - a primitive with texture coordinates and no ``TANGENT`` is given
  tangents where its material reads directions in tangent space: a normal map,
  a ``KHR_materials_clearcoat`` normal map, or ``KHR_materials_anisotropy``.

- Visibility - ``KHR_node_visibility``. A hidden node is built with X3D's
  ``visible`` false on its ``Transform``, so it and everything under it,
  lights included, are left out of the frame and of the framing bounds until
  an animation pointer, or the application, sets ``visible`` true.

- Instancing - ``EXT_mesh_gpu_instancing``. The instances share the node's
  geometry, so a skin or morph weights on the node move every instance.
  Repeated meshes are also batched into one instanced draw when the file does
  not use the extension. See :doc:`Instanced rendering <instancing>`.

- Levels of detail - ``MSFT_lod`` with ``MSFT_screencoverage``: a node's
  coarser alternatives and the share of the window at which each one is drawn.
  See :ref:`Levels of detail <lod>` below. On a node
  with ``EXT_mesh_gpu_instancing``, each instance takes its own level
  (:ref:`InstancedLOD <instancedlod>`).
- Material extensions - ``KHR_materials_clearcoat``, ``KHR_materials_sheen``,
  ``KHR_materials_transmission``, ``KHR_materials_volume``,
  ``KHR_materials_ior``, ``KHR_materials_specular``,
  ``KHR_materials_emissive_strength``, ``KHR_materials_unlit``,
  ``KHR_materials_iridescence``, ``KHR_materials_anisotropy``,
  ``KHR_materials_diffuse_transmission``, ``KHR_materials_dispersion``,
  ``KHR_materials_retroreflection``, ``KHR_materials_volume_scatter`` (and
  ``KHR_materials_scatter``, its later name, which the writer writes),
  ``KHR_texture_transform``, ``EXT_texture_avif`` and ``EXT_texture_webp``
  (each image preferred to the texture's core ``source`` where the installed
  Pillow decodes its format, as ``PIL.features.check('avif')`` reports), and
  the legacy ``KHR_materials_pbrSpecularGlossiness``, read as a
  ``SpecularGlossinessMaterial`` where the material has no
  ``pbrMetallicRoughness`` (which is drawn in its place where it has one, as
  X_ITE does) and written from one.
  A ``specularColorFactor`` component above 1, which glTF allows and a full
  mirror needs on a dielectric (25 x 0.04 reflects everything), loads as a
  ``specularColor`` held to 1 and a ``specularStrength`` carrying the excess,
  and is written back as their product.

- Zones - ``OGLC_zone``, this project's own extension: a node marking a region,
  with a shape from ``KHR_implicit_shapes`` (glTF 2.0) or the core ``shapes``
  array (glTF 2.1), and the extensions that apply inside it. See
  :doc:`zones` and the :doc:`specification <extensions/OGLC_zone>`.

- Image-based lights - ``EXT_lights_image_based``: a scene's or a zone's
  prefiltered environment and its irradiance coefficients, loaded as an
  :ref:`ImageBasedLight <image-based-light-node>` node when a scene or a
  zone names it; a light nothing names is not decoded, and a scene naming a
  light the document does not declare is reported and lit without one. See
  :doc:`zones`.

- Lightmaps - ``OGLC_materials_lightmap``, this project's own extension: a
  material's baked light, as one image of irradiance or a directional pair.
  See :doc:`lightmaps` and the :doc:`specification
  <extensions/OGLC_materials_lightmap>`.

- Baked light - ``OGLC_materials_baked_light``, this project's own extension.
  It marks a mesh's ``COLOR_0`` as light calculated when the world was built,
  not as a tint on the surface. See :ref:`Baked light <baked-light-ext>` below.

- Copyright and licence - ``asset.copyright``, exporters' ``asset.extras``
  (``title``, ``author``, ``license``, ``source``) and ``KHR_xmp_json_ld``
  packets on the asset or on any scene, node, mesh, material, image or
  animation, read into ``scene.notices``. The viewer shows them on ``i``; see
  :ref:`viewer-notices`.

- Texture compression - ``KHR_texture_basisu``, when the optional
  ``opengl_basisu`` package is installed (``pip install
  'OpenGLContext[basisu]'``). See :ref:`Basis Universal textures
  <gltf-basisu>` below.

- Geometry compression - ``KHR_draco_mesh_compression``, when the optional
  ``DracoPy`` package is installed (``pip install DracoPy``, or
  ``OpenGLContext[draco]``). An attribute the extension's ``attributes`` map
  does not name is read from its own accessor. Without ``DracoPy``, a
  primitive whose accessors also hold the uncompressed data (a document that
  lists the extension in ``extensionsUsed`` only) is drawn from that data, and
  one without is skipped, with one warning per load, while the rest of the
  scene loads.

- Buffer compression - ``KHR_meshopt_compression`` and
  ``EXT_meshopt_compression``, decoded in NumPy with no further package: all
  three modes (``ATTRIBUTES`` in bitstream versions 0 and 1, ``TRIANGLES``,
  ``INDICES``) and all four filters (``OCTAHEDRAL``, ``QUATERNION``,
  ``EXPONENTIAL``, ``COLOR``). The compressed view is decoded once per load,
  whatever reads it: vertex attributes, indices, morph targets, animation
  keyframes, instance transforms or images. A fallback buffer with no data of
  its own is never read. A stream that does not decode to the layout its view
  declares stops the load with the view's index and the reason.

- Video textures - ``EXT_texture_video`` (a draft, from
  github.com/takahirox/EXT_texture_video): a texture naming one of the
  document's videos is a ``MovieTexture``, decoded on the GPU as
  :ref:`x3d-movies` describes, looping from the start of the engine's clock. A
  video given by ``uri`` is resolved under the document's policy; one in a
  buffer view is written once, by its digest, to the asset cache, since the
  decoder reads a file. A texture whose video is not in the document, or
  whose reference the policy refuses, is drawn from its core ``source``; in a
  context with no decoder the surface is drawn untextured, as any
  ``MovieTexture`` is.
  The writer writes a ``MovieTexture`` as such a texture, its uri relative to
  the written file where the video is beside it, and requires the extension.

- Material variants - ``KHR_materials_variants``, selected with
  ``scene.select_variant()``. See :ref:`Material variants <gltf-variants>`.

- Accessor types - ``KHR_accessor_float16`` and ``KHR_accessor_float64``
  wherever a float accessor is allowed. Vertex attributes are drawn in single
  precision; a double-precision attribute is logged when it is rounded.
  Animation keyframes are read and interpolated in double precision.
  ``KHR_mesh_quantization``: normalized byte and short positions, normals,
  tangents, texture coordinates, colours and morph-target deltas are
  dequantized; unnormalized integers are read as the integers they are.

.. _gltf-gaussian-splats:

- Gaussian splats - ``KHR_gaussian_splatting``. A primitive carrying it is
  read as a ``GaussianSplats`` node, X3D 4.1's, and drawn as
  :ref:`x3d-gaussian-splats` describes: ``POSITION``, ``ROTATION``,
  ``SCALE``, ``OPACITY`` and the spherical-harmonic attributes in any
  component type the extension allows, ``colorSpace`` as the node's
  ``colorSpace``, and the node's transform placing and turning the splats.
  The primitive's material is not used. A kernel, colour space, projection
  or sorting method the extension does not define is reported, and the
  splats are drawn with the ``ellipse`` kernel, sRGB, perspective
  projection and camera-distance order. A primitive missing a required
  attribute is reported and drawn as points. The writer
  (``write_glb``, ``GLTFWriter``) writes a ``GaussianSplats`` node as such a
  primitive, with float attributes.

glTF nodes become ``Transform`` nodes, and meshes become ``Shape`` nodes with a
PBR mesh geometry and a PBR material. A loaded model is an ordinary
OpenGLContext scenegraph that you can inspect and modify.

.. _baked-light-ext:

Baked light
~~~~~~~~~~~

``OGLC_materials_baked_light`` is for a surface whose lighting is too costly
to calculate at runtime, such as the lining of a tunnel with a lamp every
twenty-five metres (see :doc:`Roads <roads>`). With the extension:

- the red, green and blue channels of ``COLOR_0`` are added as emission, and
  the material's own colour is left unchanged;

- the fourth channel is read as occlusion (how much of the environment reaches
  the surface), not as transparency;

- scene lights still shade the surface on top of the baked light, so a
  headlight still lights its own circle on the tunnel wall.

The :ref:`writer <writing>` writes the extension and the loader reads it. A
viewer that does not know the extension draws the surface tinted by its vertex
colours. See also :ref:`Baked light <bakedlight>` in the PBR documentation.

.. _lod:

Levels of detail
~~~~~~~~~~~~~~~~

A model can ship at several levels of detail, so a copy far from the camera
draws fewer triangles. ``MSFT_lod`` declares the levels in a glTF file:

- the node that carries the extension is the finest level;

- its ``ids`` list the nodes of the coarser levels, in decreasing detail;

- ``MSFT_screencoverage``, in the node's ``extras``, gives the share of the
  window's height at which each level takes over.

.. code-block:: python

   "nodes": [
       {"mesh": 0,
        "extensions": {"MSFT_lod": {"ids": [1, 2]}},
        "extras": {"MSFT_screencoverage": [0.5, 0.2, 0.01]}},
       {"mesh": 1},
       {"mesh": 2}
   ]

The loader builds one `ScreenCoverageLOD
<https://github.com/mcfletch/openglcontext/blob/main/OpenGLContext/scenegraph/lod.py>`__
node with a level for each alternative. The render pass chooses a level once a
frame. In the example, the finest level is drawn while the model covers half
the window's height or more. The next level is drawn from there down to a
fifth, and the coarsest from a fifth down to one per cent. Below one per cent,
nothing is drawn. To keep the coarsest level on screen however small it gets,
end the list with ``0``.

The size of the model comes from the finest level's ``POSITION`` accessor
bounds. glTF requires a file to declare those bounds, so the loader can size
and place a level without reading its geometry. Transforms above the node
count: a model scaled up switches to a coarser level later.
:ref:`How a level is chosen <lod-choosing>` explains screen coverage.

Other rules the loader follows:

- The alternatives replace only the node's own geometry. The node's children,
  its light and its audio emitters belong to the node and are drawn at every
  level.

- Copies of a model that draw the same level are batched into one instanced
  draw. See :ref:`Copies batch per level <instancing>`.

- ``MSFT_screencoverage`` is optional. Without it, the levels switch at a
  halving series (a half, a quarter, an eighth, and so on) that ends at zero,
  so a level never disappears because of a threshold the loader chose.

- ``MSFT_lod`` on a *material*, which the extension also allows, is not read.

``GLTFWriter.add_lod`` writes a chain, and
``OpenGLContext.loaders.gltf.lodasset.LODAsset`` reads one a level at a time;
see :ref:`Writing a chain <writing-lod>`. To make the levels themselves, use
the tools in `OpenGLContext-editor
<https://github.com/mcfletch/openglcontext-editor>`__; see :ref:`Authoring a
chain <lod-authoring>`. :doc:`Levels of detail <lod>` covers the whole
subject, including impostors and a demo world to walk through.

.. _hooks:

Engine hooks: what a material or an object *is*
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A glTF carries geometry and PBR factors and nothing that says a surface is
*water*. The format has no ratified way to ask for a shader, and the one that
had it — ``KHR_techniques_webgl`` — is archived. ``OGLC_hook`` is this
project's own answer: a tag naming a **kind**, which the application looks up in
a registry and makes something of as the file loads.

Two different facts want tagging, and the tag goes on whichever carries the one
you mean. On a **material** it says *this surface is made of that substance*; on
a **node** it says *this object is a thing of that kind*. One payload, three
spellings:

.. code-block:: javascript

   // extensions -- what a tool writes
   {"OGLC_hook": {"kind": "water", "style": "choppy", "depth": 6.0}}

   // extras -- what a Blender custom property becomes
   {"OGLC_hook": {"kind": "water", "style": "choppy"}}

   // extras, shorthand: a bare string is the kind, with no parameters
   {"OGLC_hook": "water"}

The extension wins where both are present, because a file carrying one was
written by a tool that knew what it meant. A ``kind`` nothing is registered for
loads as an ordinary shape, so a file authored for another engine still loads
here. The :doc:`OGLC_hook specification <extensions/OGLC_hook>` lists every
kind the engine registers, with its parameters and a JSON schema.

Authoring one in Blender
^^^^^^^^^^^^^^^^^^^^^^^^

Two ways, and the loader reads both. **With no add-on:** give the material (or
the object) a custom property called ``OGLC_hook`` in the Properties editor,
holding the string ``water`` or a JSON object, and export with **Include ‣
Custom Properties** ticked. Blender writes material custom properties to
``material.extras`` and object custom properties to ``node.extras``, and the
loader reads both. Blender 4.x is enough.

**With the add-on** in ``tools/blender/oglc_hook``: an **Engine Hook** panel on
the material and object tabs, with fields for the ``water`` kind and a JSON
object for any other, writing the ``OGLC_hook`` *extension* as each material and
node is exported. It is a form rather than a typed-out string, it says under the
fields exactly what the file will carry, and no export option has to be ticked
for it. Zip the folder, install it with **Edit ‣ Preferences ‣ Add-ons ‣ Install
from Disk**, and tick it; ``tools/blender/README.md`` has the rest.

Registering a kind of your own
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

.. code-block:: python

   from OpenGLContext.loaders.gltf import hooks

   @hooks.register( 'twigbb:teleporter', shareable=False )
   def teleporter( ctx ):
       if ctx.at == 'node':
           return (Portal( target=ctx.params['target'], children=ctx.children ), True)
       return None

The factory is called at both hook points — once per primitive of a tagged
material, once per tagged node — and ``ctx.at`` says which. At the material
point it is handed the finished ``PBRMesh``, ``PhysicalMaterial`` and ``Shape``, the
primitive's local ``bounds`` (writable, so a hook that changes the extent
changes the framing) and, for a kind registered ``shareable=False``, the world
matrix this copy stands at (``ctx.world_matrix``, and ``ctx.world_bounds()``
for the box placed there); it returns ``None`` to keep the loader's ``Shape``,
or a node to put in its place. At the
node point it is handed the ``Transform``, the children gathered under it and
the local and world matrices, and returns one of three things:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Return
     - What the loader does
   * - ``None``
     - Keeps its own ``Transform`` and children. The hook augmented and nothing
       else changed.
   * - ``(node, False)``
     - Puts the node inside the glTF node's ``Transform``, in place of the
       children the loader gathered. The node's TRS still places it, and the
       hook may return any node type — a ``Switch``, an ``LOD``, a node the game
       defined.
   * - ``(node, True)``
     - Puts the node in the glTF node's own slot in the parent. The
       ``Transform`` is gone and the hook owns the placement;
       ``ctx.local_matrix`` is the transform it has taken on.

The flag is on the return rather than on the registration, because whether a
hook replaces a node is a property of what it made of *this* node. Either way
the node's DEF moves to whatever ends up in the slot, so ``getDEF`` finds the
same name it would have found.

``shareable=False`` says the hook's result carries per-node state — a box round
where this copy stands, a trigger's fired flag — so two nodes referencing one
mesh each get their own, as each gets its own copy of a morphed or skinned mesh,
and each ``EXT_mesh_gpu_instancing`` placement gets its own, placed on its own
rather than instanced. The default shares one result between every node that
references the mesh; since that result stands at no one node's place, a
shareable hook is given no world matrix at the material point.

A factory that raises is logged with the kind and the holder's name, and that
material or node loads as the loader built it; the rest of the document
loads. ``ctx.values`` is what a factory reads its parameters through: a
``loaders.documentvalues.DocumentValues`` answering the default for a value
that is no finite number of the right kind and the nearer bound for one
outside a range, and logging each once for the document.

What a hook records with ``ctx.collect()`` arrives on the scene as
``scene.hook_data[ kind ]``. A kind registered with an ``advance`` callable is
walked by ``scene.advance( seconds )``, which answers whether anything changed;
the viewer calls it from its idle, and a game driving its own loop calls it
itself. Each kind is advanced by what it was registered as when the document
loaded (``scene.hook_registrations``), since that is what wrote its records.

A zone that names a node whose hook took the node's slot (``(node, True)``)
controls what the hook put there, which is what is drawn.

What a file may ask for
^^^^^^^^^^^^^^^^^^^^^^^

**A file names a kind; it never names code.** The registry is populated by the
application, so a downloaded model can only select among what the running
program already registered — plus the kinds the engine itself ships, which are a
fixed table in ``OpenGLContext.loaders.gltf.hooks``. There is no entry-point
scan: an installed package cannot add a kind to somebody else's viewer by being
present. Setting ``OPENGLCONTEXT_GLTF_HOOKS=0`` leaves every tag in every file
unread.

A kind's parameters can still name a resource: a particle ``texture`` is a
file name. The engine's kinds resolve such a name through the document's
``Resolver``, as the loader resolves a buffer or an image, so a file cannot
reach outside its own directory or origin with one; an application's own kind
that takes a path from its parameters resolves it with ``ctx.resolver`` in the
same way. :ref:`What a glTF file may ask the engine to do <asks>` gives the
limits on each of the engine's kinds.

The engine claims the bare lowercase names it documents and ships (``water``,
``mirror`` (:ref:`mirror-hook`), ``cloth``, ``probegrid``, ``fire``, ``smoke`` and ``sparks``), so an application naming its own keeps
them out of that namespace: ``glisteel:rail``, ``twigbb:teleporter``. A
convention, read by nothing, so that a kind a game invents today does not
collide with one the engine ships later.

The :doc:`writer <baking>` writes both spellings back: a material's or a
``SceneNode``'s ``extras`` pass through uninterpreted, and its ``hook`` becomes
an ``OGLC_hook`` extension block, so a world can be loaded, edited and baked
again with its tags intact.

The engine's kinds ship registered, so a tagged file works in ``oglc-view`` with
no application code at all:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Kind
     - Tag it on
     - What it makes
   * - ``water``
     - a material
     - A surface that moves as water, and a volume that can be swum in —
       :ref:`Authoring water in a model <authoring>`.
   * - ``mirror``
     - a material or an object
     - Surfaces that reflect the scene in their own planes —
       :ref:`Authoring mirrors in a model <mirror-hook>`.
   * - ``probegrid``
     - an object
     - A box of light probes centred on the object's origin that lights what
       moves; see :doc:`probegrid`.
   * - ``fire``, ``smoke``, ``sparks``
     - an object
     - A particle effect standing where the object stands —
       :ref:`Placing an effect in a model <authored-particles>`.

The loader passes over a kind on the holder it is not read from, and the
Blender add-on's panel draws that case as a warning.
``tools/blender/demos/lakeside.glb`` is a small world using all four.

.. _castsshadow:

A node that casts no shadow
~~~~~~~~~~~~~~~~~~~~~~~~~~~

Set ``OGLC_castsShadow`` to ``0`` in a node's ``extras`` to keep that node's
geometry out of the shadow maps. The node is still drawn and lit, and it still
receives shadows from everything else. It casts no shadow of its own. On a
node that carries a light, the same flag gives that light no shadow map.

.. code-block:: json

   "nodes": [
       {"mesh": 0, "name": "Ceiling", "extras": {"OGLC_castsShadow": 0}},
       {"mesh": 1, "name": "Plinth"}
   ]

Use it for a room lit from outside. A hall under a sun has a roof between the
sun and the floor. If the roof casts shadows, the whole interior is in shadow.
Mark the shell (floor, walls, ceiling) as casting no shadow, and the light
reaches the room while the objects inside still cast shadows. Use it also for
a light that stands in for indirect light, such as a weak upward fill that
represents light bounced off the floor. That light comes from everywhere, so
it should cast no shadows.

The flag applies to the one node. It does not pass to the node's children,
which matches how authoring tools treat shadow visibility. It does apply to
the node's ``MSFT_lod`` alternatives, because they are the same object at
another level of detail. Otherwise a shadow would appear when the level
switched.

The flag is in ``extras`` rather than an extension, so a viewer that does not
know it draws the node as usual. In Blender, set an object custom property of
the same name; the add-on in `OpenGLContext-editor
<https://github.com/mcfletch/openglcontext-editor>`__ writes it. In the
scenegraph, the flag becomes :ref:`Shape.castShadow <optout>`.

.. _shadowonly:

A node drawn into the shadow maps only
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Set ``OGLC_shadowOnly`` to ``1`` in a node's ``extras`` to draw that node's geometry into the shadow maps and leave it out of
the frame. It stands in for geometry that is drawn some other way: a tile of many materials draws one shape for each, and its
shadow is one silhouette. Put the tile's triangles in one mesh on a shadow-only node, set ``OGLC_castsShadow`` to ``0`` on the
nodes that are drawn, and the shadow pass makes one draw for the tile. The flag, like ``OGLC_castsShadow``, says what that node
does and does not reach its children. A cut-out material (leaves, grass) belongs on a node that casts, not in the proxy: the
proxy has no alpha test.

.. code-block:: json

   "nodes": [
       {"mesh": 0, "name": "Walls", "extras": {"OGLC_castsShadow": 0}},
       {"mesh": 1, "name": "Roof", "extras": {"OGLC_castsShadow": 0}},
       {"mesh": 2, "name": "Silhouette", "extras": {"OGLC_shadowOnly": 1}}
   ]

In the scenegraph, the flag becomes ``Shape.shadowOnly``.

.. _collides:

A node the player walks through
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Set ``OGLC_collides`` to ``0`` in a node's ``extras`` to leave that node's geometry out of the scene's collision mesh. The node
is drawn as usual; walkers and physics bodies pass through it. Cut-out cards (grass, weeds, leaves) are the use: they are drawn
as flat or crossed quads, and a collision mesh made from those quads is a wall the player cannot see. The flag, like
``OGLC_castsShadow``, says what that node does and does not reach its children.

.. code-block:: json

   {"mesh": 3, "name": "weed_card", "extras": {"OGLC_collides": 0}}

In the scenegraph, the flag becomes ``Shape.collides``, true by default, and ``physics.gltf_world.iter_meshes`` (which the
scenery colliders, the walker and X3D's collision sensing read) does not meet a shape whose ``collides`` is false.

.. _baked-exposure:

The exposure and headlight of a baked scene
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Set ``OGLC_exposure`` in the ``extras`` of a glTF scene to the camera exposure its baked light is shown at, a number above 0.
The light in a lightmap is physical: a sun-lit wall holds twenty times the light of a gallery in its shade, and a scene drawn at
exposure 1 reads as night. ``oglc-bake-lightmaps`` measures the baked light (:func:`~OpenGLContext.passes.lightmapcapture.metered_exposure`)
and writes the exposure it chose here.

.. code-block:: json

   "scenes": [{"nodes": [0, 1, 2], "extras": {"OGLC_exposure": 4.2}}]

A baked scene also says ``"OGLC_headlight": false`` there. The lit pass adds a headlight to a scene that has no lights and no
NavigationInfo, which lights whatever faces the camera and leaves what the baked light left dark, so a wall reads brighter
face-on than from the side. With the flag the loader mounts a ``NavigationInfo`` with ``headlight`` off beside the scene's
nodes. ``oglc-bake-lightmaps`` writes both keys.

``GLTFScene.baked_exposure`` is the number, or None where the scene gives none or an unusable one. The viewer multiplies the
frame's exposure by it whatever the backdrop, and ``OPENGLCONTEXT_EXPOSURE`` multiplies the result. A tileset's tiles are each
written with an exposure of their own, so a world streamed as tiles is shown at the exposure its application sets.

.. _omi:

OMI extensions
~~~~~~~~~~~~~~

The `Open Metaverse Interoperability group
<https://github.com/omigroup/gltf-extensions>`__ publishes glTF extensions that
describe a *world* rather than a model: sound, physics, sky, and things a
player sits in or drives. This loader reads them, with :doc:`omi_audio <audio>`
for sound and ``OpenGLContext.physics.omigltf`` for physics; both use the
extensions' own field names. The physics bodies are made by the context's
:doc:`physics service <physics>` on its engine.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Extension
     - Status
     - Where
   * - ``KHR_audio_emitter``
     - Full: audio, sources and emitters; node and scene references; ``bufferView``,
       ``data:`` and ``uri`` audio; autoplay
     - ``omi_audio``, :doc:`docs <audio>`
   * - ``OMI_audio_ogg_vorbis``
     - Full: the Ogg entry is decoded and used in preference to the MP3 fallback
     - :ref:`Codec extensions <codecs>`
   * - ``OMI_audio_opus``
     - Read, kept and reported, but **not decoded**, so the MP3 fallback plays
     - :ref:`Codec extensions <codecs>`
   * - ``OMI_physics_shape``
     - Read: box, sphere, capsule, cylinder; a ``convex`` or ``trimesh`` shape
       is made from the triangles of the node carrying the body. ``physics-cook``
       writes ``convex`` and ``trimesh`` shapes
     - ``physics.omigltf``, :doc:`docs <physics>`
   * - ``OMI_physics_body``
     - Read: motion, collider, trigger, physics materials, collision filters.
       ``physics-cook`` writes colliders
     - ``physics.omigltf``
   * - ``OMI_physics_gravity``
     - Read: global and per-node gravity
     - ``physics.omigltf``
   * - ``OMI_physics_joint``
     - Read
     - ``physics.omigltf``
   * - ``OMI_environment_sky``
     - Gradient, panorama (equirectangular and cubemap) and plain skies are drawn.
       The **physical** (atmospheric-scattering) type is read and reported but not
       drawn.
     - :ref:`The scene's sky <sky>`
   * - ``OMI_seat``
     - Not read
     - —
   * - ``OMI_spawn_point``
     - Not read
     - —
   * - ``OMI_vehicle_body``, ``OMI_vehicle_wheel``, ``OMI_vehicle_thruster``,
       ``OMI_vehicle_hover_thruster``
     - Not read
     - —

.. _sky:

The scene's sky
~~~~~~~~~~~~~~~

``OMI_environment_sky`` describes a sky rather than shipping one as an image.
The loader reads the document's ``skies[]``, finds the sky that the active
scene names, and adds a matching background node to the scene. The ordinary
Background pass then draws it:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Sky type
     - Node it becomes
   * - ``gradient``
     - ``Background``, the VRML97 gradient sphere. The three colours and their
       curves are converted to colour stops.
   * - ``panorama``, equirectangular
     - ``HDRBackground``. The panorama is also registered as the :doc:`IBL <pbr>`
       environment, so metals reflect the sky drawn behind them.
   * - ``panorama``, cubemap
     - ``CubeBackground``, with six faces in the extension's ``+X, -X, +Y, -Y, +Z,
       -Z`` order, laid out as GL cube map faces (``faceLayout "CUBEMAP"``).
   * - ``plain``
     - ``SimpleBackground``.
   * - ``physical``
     - None. This type needs a sky renderer rather than a conversion to an
       existing node.

The viewer adds its own backdrop only when a document has no sky, so a scene
with a sky keeps it. Use ``--background`` to override it. ``GLTFScene.sky`` is
the sky record the scene selected, whether or not it could be drawn, so a
caller can report why a sky is missing.

The loader reads and keeps these parts of the extension, but does not apply
them:

- The gradient sky's sun tint (``sunAngleMax``, ``sunCurve``). The tint is a
  disc around the scene's directional light, so it varies with compass
  direction. The gradient sphere's colour stops vary only with elevation.

- The ambient contribution (``ambientLightColor``,
  ``ambientSkyContribution``). It is not connected to the ambient lighting
  term.

- The physical sky. Drawing it needs an analytic Rayleigh/Mie scattering
  skydome driven by the scene's directional sun, in glTF's inverse-metre
  units.

.. rst-class:: technical

The extension places the middle of an equirectangular panorama at ``+Z``, with
``+X`` to its left. The skybox shader places the middle at ``+X``. The two
differ by a quarter of the image width, so the loader rolls the image's
columns once, at load. The drawn sky and its reflections then share one
direction-to-texture mapping and always agree.

.. _gltf-basisu:

Basis Universal textures
~~~~~~~~~~~~~~~~~~~~~~~~

A ``KHR_texture_basisu`` texture names a KTX 2 image whose payload is Basis
Universal ETC1S or UASTC. The transcoder is the separate ``opengl_basisu``
package, which compiles Binomial's basis_universal transcoder (Apache-2.0)::

   pip install 'OpenGLContext[basisu]'

With it installed, the Basis image is preferred to the texture's core
``source``, and :mod:`OpenGLContext.loaders.basisu` reads it. When the texture
is first drawn, the context's extensions and version choose the format it is
uploaded in, every mip level the file holds with ``glCompressedTexImage2D``:

=========================  ===========================================================
Codec                      Formats, in the order they are taken
=========================  ===========================================================
ETC1S (desktop GL)         BC7, BC1 (BC3 with alpha), ASTC 4x4, ETC1/ETC2, RGBA8
UASTC (desktop GL)         ASTC 4x4, BC7, BC3/BC1, ETC2/ETC1, RGBA8
ETC1S (OpenGL ES)          ETC1/ETC2, BC7, ASTC 4x4, BC1/BC3, RGBA8
UASTC (OpenGL ES)          ASTC 4x4, BC7, ETC2/ETC1, BC3/BC1, RGBA8
=========================  ===========================================================

BC7 is GL 4.2 or ``GL_ARB_texture_compression_bptc``; BC1 and BC3 are
``GL_EXT_texture_compression_s3tc``; ETC1 and ETC2 are GL 4.3, OpenGL ES 3.0 or
``GL_ARB_ES3_compatibility``; ASTC is OpenGL ES 3.2 or
``GL_KHR_texture_compression_astc_ldr``. A context offering none of them gets
RGBA8. Desktop drivers that report ETC2 commonly decode it to RGBA8 at upload,
so desktop GL takes the BC formats first. The format's linear enum is used for
an sRGB file too: the shader decodes each map's colour space.

A file with one mip level is sampled without mipmaps, since GL cannot generate
them for a block format; encode with ``basisu -mipmap`` for a mip chain. A
Basis image that does not transcode gives way to the core ``source``.

Without ``opengl_basisu``, a texture is drawn from its core ``source`` (a PNG or
JPEG fallback) where it has one, and is not drawn where it has none. The load
logs one warning naming the extra to install and how many textures each case
covers.

The texture node holds a :class:`~OpenGLContext.loaders.basisu.BasisImage`;
``image.pil()`` gives level 0 as a PIL image for code that reads the pixels.
The glTF writer writes a Basis KTX 2 image back as it came, under
``KHR_texture_basisu``, and lists the extension as required.

Current limitations
~~~~~~~~~~~~~~~~~~~

- ``KHR_draco_mesh_compression`` needs the optional ``DracoPy`` package.
  Without it, a Draco-compressed primitive with no uncompressed fallback is
  skipped with a warning and the rest of the scene loads.

- Two material effects are approximations of the reference result: volumetric
  subsurface scattering, and transmission through nested transparent shells.

.. _gltf-python:

Loading from Python
-------------------

``load_gltf()`` returns a scene object that holds the scenegraph group, its
bounds and any cameras:

.. code-block:: python

   from OpenGLContext.loaders import gltf

   scene = gltf.load_gltf( "model.glb" )   # or gltf.load_gltf_url( url )
   group   = scene.group      # a scenegraph Group you can add to your own scene
   centre  = scene.center     # bounding-sphere centre, for framing
   radius  = scene.radius     # bounding-sphere radius
   low     = scene.minimum    # the corners of the box that sphere surrounds
   high    = scene.maximum
   strays  = scene.strays     # parts the file stranded outside that sphere
   cameras = scene.cameras    # list of baked camera poses

Add ``scene.group`` to a context's scenegraph, and use ``scene.center`` and
``scene.radius`` to frame the model, as the viewer does. An orthographic view
fits the box (``scene.minimum`` / ``scene.maximum``) more closely than the
sphere; :doc:`multiview` frames all four views of an editor that way.

The bounding sphere is fitted to the main body of the model, not to
everything in the file. Exported files sometimes contain a stray part far
from the rest, such as a forgotten duplicate. Such a part is left out of the
sphere, so it does not push the camera far back. ``scene.strays`` is the
number of parts left out, and ``scene.stray_reach`` is how far the farthest
one lies, in radii of the fitted sphere. Both are 0 when the whole model is in
one place. Stray parts are still in ``scene.group`` and are still drawn: the
rule affects only where the camera stands. The rule and its three constants
are in ``OpenGLContext.loaders.gltf.transforms.framing_bounds()``, and the
viewer's :ref:`Framing a model <framing>` describes it in full.

.. _instances:

One model, many instances
~~~~~~~~~~~~~~~~~~~~~~~~~

To draw one asset many times, such as a crowd of one character or a forest of
one tree, parse it once and build a scene for each instance from that parse:

.. code-block:: python

   from OpenGLContext.loaders import gltf

   document = gltf.parse_gltf( "character.glb" )   # read + decode the file once
   figures  = [ gltf.load_gltf( document=document ) for _ in range( 20 ) ]

Each ``load_gltf(document=…)`` call returns an independent scenegraph, with
its own materials and its own deformable-mesh state. The instances animate and
change colour independently. They share only data that none of them changes:
the file is parsed once, and the vertex and animation-keyframe arrays are
decoded on the first build and referenced, not copied, by every later build.
A skinned mesh deforms its own copy, so one instance's pose never affects
another. A plain ``load_gltf( "model.glb" )`` decodes its own arrays and needs
no document.

A file that holds a library of animation clips builds all of them by default.
``load_gltf( ..., clips=["Walk_Loop", "Idle_Loop"] )`` builds the clips of those
names and reads no keyframes for the rest; a name the file does not have builds
nothing, and ``clips=[]`` builds none. The selection applies to a build from a
document as to a build from a file.

.. _gltf-material-pool:

Materials shared between documents
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The documents of one dataset (the tiles of a tileset) name the same few
dozen materials. Each loaded alone builds its own appearance for every one,
so no two neighbouring shapes in a frame draw alike. A
``loaders.gltf.pool.MaterialPool`` passed as ``load_gltf( ..., pool=pool )``
gives every document the pool's appearance for a material it has met:
materials are one when their definitions agree (every factor, mode and
extension, not the name) and each texture they name is the same image read the
same way. The render pass skips configuring a shape whose material is the
previous shape's and binds a material's textures once for a run, so a frame of
shapes sorted by material does that setup a few dozen times instead of once a
shape; in a town of tiles it was a quarter of the shapes, where it had been
all of them. A material tagged for a hook is never shared, since the hook may
change it. A change to a shared appearance is a change to every shape that
draws it. The tileset loader pools each dataset's tiles. Releasing a tile
deletes the textures of the materials only it holds; the textures of pooled
materials stay for the tiles still drawing with them.

.. _names:

Driving a model by name
~~~~~~~~~~~~~~~~~~~~~~~

An application that changes a model at runtime (repaints a car, turns a dial,
hides the shell for an interior view) should address its parts by the names
the artist gave them. The code then keeps working when the art is
re-exported. The scene has four lookups by name:

.. code-block:: python

   scene = gltf.load_gltf( "car.glb" )

   interior = scene.getDEF( "interior" )                     # a node, by its glTF name
   scene.materials[ "paint" ].baseColor = (0.1, 0.3, 0.6)    # a material, by its glTF name
   player = scene.player_named( "steer", loop=False )        # an animation clip, by its name
   scene.sounds[ "horn" ].play()                             # a sound, by its emitter's name

``scene.materials`` maps each material name in the document to the
``PhysicalMaterial`` built for it. It lists only the materials that the scene's
geometry uses. The ``Shape``, its mesh and this mapping all hold the same
material object, so changing the material this mapping returns changes the
model. glTF names need not be unique. A repeated name maps to the first
material in the document with that name. A material without a name is drawn
but not listed. The :ref:`writer <writing>` writes a material's ``DEF`` as its
glTF name, so a name survives a round trip.

``scene.sounds`` maps each ``KHR_audio_emitter`` emitter name to the
``AudioEmitter`` node built for it; see :ref:`audio-gltf-names`. Nodes,
materials and emitters share one DEF namespace, and a node keeps its name: an
emitter called ``horn`` on a node called ``horn`` is ``getDEF("horn_001")`` and
``scene.sounds["horn"]``.

``player_named()`` is ``player()`` with a clip name instead of an index. It
returns ``None`` when no clip has that name. ``loop=False`` clamps the clip at
its ends. Use it to *pose* a model rather than play an animation, for example
a steering wheel turned part of its travel or a lever part-way through its
throw:

.. code-block:: python

   player = scene.player_named( "steer", loop=False )
   player.evaluate( fraction * player.duration )   # 0.0 the first key, 1.0 the last

The keyframes then set how far the wheel can turn, and the code sets only how
far through that range it is. The artist controls the limits of the movement.

.. _gltf-mark-static:

``scene.mark_static()`` says that the meshes of the model keep their vertex
arrays, and returns how many meshes it marked. The OpenGL renderer draws a
marked mesh from the shared mesh pool (:ref:`mesh-pool`). The Vulkan renderer
holds it in the static store (:ref:`vulkan-static-store`), as it does any mesh whose
vertices have not been written, so a model made of many parts (a car's body, glass,
wheels and lamps) costs no per-frame preparation while its nodes stand still or
move as rigid bodies. A wheel turning or a door swinging moves the node and not
the mesh. Meshes with skin joints or morph targets are left as they are. Call it
on a model whose meshes the application does not edit, before the model is
first drawn. ``oglc-view`` calls it for every glTF it opens.

.. _gltf-variants:

Material variants
~~~~~~~~~~~~~~~~~

A document with ``KHR_materials_variants`` names sets of materials it can be
drawn in, such as the colours a shoe is sold in. ``scene.variants`` lists the
names in document order, and ``select_variant()`` dresses every primitive that
maps the variant in its material for it:

.. code-block:: python

   scene = gltf.load_gltf( "shoe.glb" )
   scene.variants                    # ('midnight', 'beach', 'street')
   scene.select_variant( "beach" )   # or an index: scene.select_variant( 1 )
   scene.variant                     # 'beach'
   scene.select_variant( None )      # each primitive's own material again

A primitive that does not map the active variant keeps its own material. One
variant is active at a time. The materials of every variant are built when the
document loads, so selecting one does no loading. A name the document does not
declare raises ``KeyError``, an index outside the list ``IndexError``.
Selecting sets the ``Shape``'s appearance, the mesh's appearance and the mesh's
``solid`` flag, since a variant's material may be double-sided where the
primitive's own is not.

Each mesh keeps its mappings as ``mesh.materialVariants``, and the
:ref:`writer <writing>` writes them back as ``KHR_materials_variants``, with the
primitive's own material as its material whichever variant is selected.

.. _gltf-vehicles:

Cars
~~~~

``OpenGLContext.loaders.gltf.vehicle`` reads a car that carries
``OMI_physics_body``, ``OMI_vehicle_body`` and ``OMI_vehicle_wheel`` for its
body and wheels, ``OGLC_vehicle`` for its size, performance, steering wheel,
lamps and driver's eye, and ``OGLC_gauges`` for its dials.
``load_vehicle()`` takes a path or the file's bytes and returns a
``VehicleModel``; a document that does not describe a car raises
``VehicleError``.

.. code-block:: python

   from OpenGLContext.loaders.gltf.vehicle import load_vehicle

   model = load_vehicle( 'wagon.glb' )
   body = Transform( children=[ model.root ] )      # follows the simulation
   world.children.append( body )
   chassis = physics.add_dynamic(
       body, Proxy.box( model.car.chassis_box() ), mass=model.car.mass )
   vehicle = physics.add_vehicle( chassis, model.car.settings() )

Such a file faces +Z. ``model.car``, a ``VehicleDescription``, and the model's
methods use the engine's vehicle axes: -Z is the car's nose, +X its right, +Y
up, with the origin at the centre of mass, ``ride_height`` above the ground.
``model.root`` holds the half turn and the offset that put the drawn car on the
chassis. Lengths are metres, masses kilograms, forces newtons, power watts and
speeds metres a second.

``car.settings()`` gives the engine's :ref:`VehicleSettings
<physics-vehicles>`, with each spring preloaded so that the car at rest stands
as it was built. ``car.tuning()`` gives the pedals and steering alone. Both take
replacement fields as keyword arguments, and ``grip_scale`` multiplies the
file's tyre grip, which is a real tyre's, for livelier handling.

The steering wheel turns at three quarters of a turn a second, so a car with more turns lock
to lock answers more slowly. The front wheels' lock falls with speed until full
lock asks 1.2 times the sideways force the tyres give.

Each frame the model is posed from the simulation:

``pose_wheel( number, centre, steer, spin )``
    One wheel: 0 to 3 are front left, front right, rear left and rear right;
    ``centre`` is the middle of its axle in the chassis's frame.

``pose_steering( lock )``
    The steering wheel, from -1 to 1 of its lock, positive to the left.

``pose_needles( speed )``
    The speed needle, held to its dial's range.

``light( prefix, on )``
    Every lamp whose name starts with ``prefix`` (``headlamp``, ``tail``,
    ``reverse``, ``turn``).

``model.car.driver_eye`` is where a cockpit camera goes, and
``model.scene.select_variant()`` paints the car in one of its :ref:`variants
<gltf-variants>`. The cars installed on a machine are listed by
:ref:`vehicle packs <contentpacks-vehicles>`.

.. _assets:

The models a package ships
--------------------------

``OpenGLContext.loaders.assets.AssetLibrary`` loads models from one directory
by relative name. An application keeps a table of file names rather than
building a path at each call site:

.. code-block:: python

   from OpenGLContext.loaders.assets import AssetLibrary

   ART = AssetLibrary( os.path.join( os.path.dirname( __file__ ), 'assets' ) )

   scene = ART.shared( 'cars/saloon.glb' )      # one copy, shared by every caller
   if scene is not None:
       world.children.append( scene.group )

   mine = ART.load( 'cars/saloon.glb' )         # my own copy, to change
   mine.materials[ 'paint' ].baseColor = (0.6, 0.1, 0.1)

Art that arrives after the program starts, such as a content pack fetched on
a first run, is named by a function returning the directory rather than by the
directory. The function is asked at each use, and what was shared from the
previous directory is let go when its answer changes.
``OpenGLContext.contentpacks.Application.library()`` returns a library made
this way (see :ref:`firstrun`):

.. code-block:: python

   ART = CONTENT.library()                      # follows the base pack

Use ``shared()`` for a model you only draw, and ``load()`` for a model you
will change:

- ``shared()`` reads the file once and returns the same subtree to every
  caller. This is what a scenegraph ``USE`` means: one model mounted in many
  places.

- ``load()`` reads the file again and returns a scene that no other caller
  holds, for a caller that will repaint or pose it.

For many copies in a few colours (traffic on a road, a team in strip), use
``variant()``. Repainting a ``shared()`` model repaints every copy, and
``load()`` costs a file read and a parse for every copy, on the frame the copy
appears. ``variant()`` prepares one copy per version and shares it between
every caller that asks for that version. Because copies are shared, the
renderer can draw them in one batch:

.. code-block:: python

   from OpenGLContext.loaders.assets import recolour

   scene = ART.variant( 'cars/saloon.glb', paint,
                        prepare=lambda one: recolour( one.group, paint ) )

The key (here ``paint``) names the version: a colour, a team, a season.
``prepare`` is called once, the first time that key is requested. The result
is shared, so a change a caller makes afterwards affects every other holder,
as with ``shared()``.

All three calls return ``None`` for a file that is missing or will not parse,
and log a warning with the traceback. ``shared()`` and ``variant()`` record
the failure, so a missing file is looked for once, not once a frame, and
``prepare`` is not called for it. A caller can then carry on
without the model, for example by drawing a scene with one car missing rather
than failing to start the level.

Helpers for loaded models
~~~~~~~~~~~~~~~~~~~~~~~~~

``recolour( node, colour )`` paints every material in a subtree one colour.
``brighten( node, glow )`` makes each material emit light in its own colour.
Use them for art that differs only in colour: a family of pickups can then be
one model painted several ways rather than one file each. Both change the
subtree they are given, so pass them a subtree from ``load()`` or
``variant()``'s ``prepare``. To repaint one part of a model with several
materials (paint, glass, trim), change that material through
``scene.materials`` instead. That changes only the named material.

``bounds( node )`` returns the box a subtree occupies, as ``(minimum,
maximum)`` in the coordinate space of the subtree's root. It applies every
``Transform`` below the root and needs no GL context. Use it to cut a collider
from a model, or to check that a model has the size you expect. Geometry
defined by parameters rather than a vertex array (a VRML ``Cone``, a
``Sphere``) is measured by the box it declares, so a subtree of primitives
measures the same way as one of meshes.

``seated( node, sink=0 )`` places a model on the ground. A model is placed by
its origin. That puts it on the ground only if the artist put the origin at
its base; a VRML primitive is centred on its origin, and an exported model's
origin can be anywhere. ``seated`` wraps the subtree in a new node so that the
bottom of the model is at the wrapper's origin. ``sink`` lowers the model by
that distance into the ground, for a root flare or a boulder that should sit
into the ground rather than on it. The original subtree is not changed, so one
model can be seated in any number of places. Scattered vegetation uses it; see
:ref:`Where a plant meets the ground <footing>`.

``merged_mesh( node )`` returns a subtree's triangle meshes as one
glTF-shaped mesh in the space of the subtree's root: ``({'POSITION': ...,
'NORMAL': ..., 'TEXCOORD_0': ...}, indices)``, or ``None`` where it holds no
triangles. ``TEXCOORD_0`` is present when any piece has it. A model exported
in pieces (one per material, or one per 65,535 vertices) comes back as one
surface, which is what a decimator or a collider builder wants: pieces handed
over separately keep a seam along every join. ``merged_by_material( node )``
returns ``[(material, attributes, indices), ...]``, one merged mesh per
material in the order the materials were first met, for a result that is
drawn with the model's own materials.

.. code-block:: python

   from OpenGLContext.loaders.assets import merged_mesh
   from OpenGLContext.loaders.gltf import load_gltf

   attributes, indices = merged_mesh( load_gltf( 'scan.glb' ).group )

Both merge the model as it is drawn at full detail. Every ``Transform`` and
``MatrixTransform`` is applied; normals move by the inverse transpose, so a
stretched copy keeps them square to its surface, and a mirrored copy's
triangles are wound again to face the way their normals do. An ``LOD``
contributes its finest level, a ``Switch`` the child it shows, and an
``InstancedShape`` one copy per placement. Only indexed triangle meshes are
merged: lines, points and geometry defined by parameters (``Box``,
``Sphere``) are left out. A piece with no normals is given its surface's own.

.. _gltf-fbx:

Converting an FBX scene
-----------------------

``scripts/fbx_to_gltf.py`` converts an FBX file to a GLB with a headless Blender (4.x; ``--blender``, ``$BLENDER`` or ``blender`` on the
path). The loaders read glTF only; FBX scenes from other tools come in through this script.

.. code-block:: bash

   python scripts/fbx_to_gltf.py Scene.fbx Scene.glb
   python scripts/fbx_to_gltf.py Scene.fbx Scene.glb --texture-dir textures --animations camera --report Scene.report.json
   oglc-view Scene.glb

Blender imports the FBX and writes the geometry, the node hierarchy, the meshes that several nodes share, the cameras and the lights.
The script then builds each material again from the images the FBX names, because the FBX importer connects a Phong material to the
Principled BSDF by name (a specular map into "Specular IOR Level", a metallic of 1), and the glTF exporter would turn that into a
different material from the one the asset was authored with.

====================  ==========================================================================================================
FBX input             glTF material
====================  ==========================================================================================================
Base colour map       ``baseColorTexture``; a JPEG where the map has no alpha below 250, else a PNG with ``alphaMode`` ``MASK``
Opacity on material   alpha of ``baseColorFactor``; the material is ``BLEND``
Normal map            ``normalTexture``; the green channel inverted (``--normal-convention directx``, the default); a two channel
                      BC5 map gets its blue channel computed
Specular map          red, green and blue are occlusion, roughness and metalness (``--specular-map orm``, the default):
                      ``metallicRoughnessTexture``, and ``occlusionTexture`` where the red channel varies
Emission map          ``emissiveTexture`` with ``emissiveFactor`` 1; ``--emissive-strength`` writes
                      ``KHR_materials_emissive_strength``
====================  ==========================================================================================================

A map of one colour becomes a factor and no image. A material whose name ends in ``.DoubleSided``, and every ``MASK`` material, is
double sided (``--double-sided``). Base colour alpha that is soft is cut at ``--alpha-cutoff`` (0.5), as an alpha-tested renderer does;
``--soft-alpha blend`` blends it. ``--material-overrides FILE`` takes a JSON object from a regular expression, matched against a
material's name, to fields merged into that glTF material, which is how glass takes ``KHR_materials_transmission``:

.. code-block:: json

   {"^Glass": {"alphaMode": "OPAQUE", "extensions": {"KHR_materials_transmission": {"transmissionFactor": 1.0},
                                                      "KHR_materials_ior": {"ior": 1.5}}}}

Textures are decoded with Pillow (DDS in the BC1, BC3 and BC5 forms, TGA, PNG, JPEG) and written as JPEG (``--jpeg-quality``, 90) or
PNG, scaled to ``--max-texture-size`` where that is set. They are embedded in the GLB, or written to ``--texture-dir`` and referenced by
relative URI, where scenes that share a texture folder share the converted files. The engine decodes a JPEG or PNG to RGBA8, so a
texture takes 4 bytes a pixel in video memory (5.3 MB with mipmaps at 2048 by 2048) whatever the file size. A KTX 2 file read through
:ref:`Basis Universal <gltf-basisu>` uploads in a block-compressed format at a quarter or less of that size; the script does not write one.

The scene's units are metres: the script folds the 0.01 scale the importer puts on the FBX's root objects into the meshes, so no
node carries a scale. ``--no-bake-scale`` keeps it on the nodes. Cameras lose their node scale and take ``--camera-near`` and
``--camera-far`` (0, an infinite far plane). ``--light-units`` chooses how Blender writes light power: ``compat`` (the default) is
watts over 4 pi for point and spot lights and watts per square metre for suns, ``spec`` is photometric (candela and lux at 683
lumens a watt), ``raw`` the FBX number; ``--light-scale`` multiplies the result. ``--animations`` keeps ``none`` (the default),
the ``camera`` path or ``all``.

``--report FILE`` writes what the conversion did as JSON: node, mesh, triangle and image counts, the bytes of texture read and
written, the seconds Blender and the texture conversion took, and each thing dropped or approximated (textures not found,
materials without a recognised map, bounding box). The same list is printed when the run ends.

.. _gltf-embedding:

Embedding the viewer
--------------------

The viewer is the reusable ``OpenGLContext.viewer`` package. Subclass
``ViewerContext`` and set a ``ViewerOptions`` to get the viewer's behaviour
(background loading, the default lights, framing, the model's cameras and
animations, screenshots, walking) in your own program, with no command line:

.. code-block:: python

   from OpenGLContext.viewer import ViewerContext, ViewerOptions

   class MyViewer( ViewerContext ):
       options = ViewerOptions(
           source = 'model.glb',       # a path or an http(s) URL
           physics = True,             # walk it, rather than fly around it
           background = 'sky',
       )

   MyViewer.ContextMainLoop()

:ref:`Embedding the viewer <viewer-embedding>` lists the options, the methods
a subclass overrides, and the modules you can use on their own.

A worked example: the Parthenon
-------------------------------

The sibling `Parthenon project <https://github.com/mcfletch/openglcontext>`__
builds a metre-scale glTF model of the temple and bakes a set of cameras into
it: a walking tour from the eastern approach, up the steps, through the
pronaos door and into the naos. Load it in ``oglc-view`` and press PageDown to
step through the cameras. Each image below is one baked camera.

The statue of Athena Parthenos in the naos is reduced from a scan by another
author, under CC-BY 4.0, while the rest of the model is CC0. The file states
both: ``asset.copyright`` for the whole, and a ``KHR_xmp_json_ld`` packet on
the statue's node for that part. Press ``i`` in the viewer to see them.

.. figure:: images/parthenon/1-east-approach.jpg
   :alt: east approach

   1 — east approach

.. figure:: images/parthenon/2-steps-foot.jpg
   :alt: foot of the steps

   2 — foot of the steps

.. figure:: images/parthenon/3-steps-top.jpg
   :alt: top of the steps

   3 — top of the steps

.. figure:: images/parthenon/4-pronaos-door.jpg
   :alt: pronaos door

   4 — pronaos door

.. figure:: images/parthenon/5-naos-entering.jpg
   :alt: entering the naos

   5 — entering the naos

.. figure:: images/parthenon/6-naos-look-out.jpg
   :alt: naos looking out

   6 — naos, looking out

.. figure:: images/parthenon/7-west-chamber.jpg
   :alt: west chamber

   7 — west chamber

.. figure:: images/parthenon/8-north-flank.jpg
   :alt: north flank

   8 — north flank

.. figure:: images/parthenon/9-ne-corner.jpg
   :alt: north-east corner

   9 — north-east corner

.. figure:: images/parthenon/10-aerial.jpg
   :alt: aerial

   10 — aerial

Regenerating these images
-------------------------

A script in the source tree produces the images on this page, so they can be
refreshed when the renderer changes:

.. code-block:: bash

   python scripts/generate_doc_images.py             # gallery + Parthenon
   python scripts/generate_doc_images.py --gltf-only

The script downloads the sample models on demand, renders one image of each
with the PBR pass, and writes the results into ``docs/images/``. It renders
each model in its own process, so it needs a display or an offscreen GL
platform (for example ``PYOPENGL_PLATFORM=egl``).
