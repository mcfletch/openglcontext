.. _guide-ray-scene:

The ray scene
=============

.. rst-class:: introduction

Every traced pass of a frame asks one question: what does this ray meet first, or does it meet anything before it ends? Shadow rays, reflection rays,
occlusion rays, bounce rays, water rays and the rays of fog light shafts all put it to the same structure, the frame's ray scene. The device builds it as an
acceleration structure from the shapes the frame places in it. The passes that trace it are in :doc:`lighting <lighting>`, :doc:`reflections <reflections>` and
:doc:`global-illumination <global-illumination>`. The :ref:`glossary <guide-glossary>` defines ray scene, RayProxy, thinned copies and kept walk.

.. figure:: ../images/frame/hero.jpg
   :alt: The finished frame of the showcase hero view.

   ``hero.jpg``: the finished frame of the showcase hero. Its shadows, reflections, occlusion and bounce light are traced against one ray scene.

.. contents:: In this chapter
   :local:
   :depth: 1

.. _guide-ray-scene-problem:

What a ray asks, and why a structure answers it
------------------------------------------------

A ray is an origin :math:`o`, a unit direction :math:`d` and an interval of distances. The point at distance :math:`t` is :math:`r(t) = o + t\,d`.
A traced pass asks one of two questions of a set of triangles.

Closest hit
   The smallest :math:`t` in the interval at which :math:`r(t)` lies in a triangle, and which triangle it is. Reflection, bounce and water rays ask this: they shade the
   surface they find.

Any hit
   Whether some :math:`t` in the interval lies in a triangle. A shadow ray asks this. It stops at the first triangle it meets, whichever that is, because
   the answer is already no light.

Tested against every triangle, one ray costs :math:`n` triangle tests for a scene of :math:`n` triangles. A frame of 1920 by 1080 pixels has 2.07 million pixels, and a pass that
traces one ray for each of them traces 2.07 million rays. An acceleration structure cuts the tests of a ray to a few dozen. The structure the hardware and the engine use is a bounding volume
hierarchy (BVH), and the rest of this section builds a small one in NumPy so that the later sections can say what the device does in terms of it.

The ray-triangle test
~~~~~~~~~~~~~~~~~~~~~

A triangle with corner :math:`v_0` and edges :math:`e_1 = v_1 - v_0` and :math:`e_2 = v_2 - v_0` holds the points :math:`v_0 + u\,e_1 + v\,e_2` with :math:`u, v \ge 0` and
:math:`u + v \le 1`. Setting that equal to :math:`o + t\,d` gives three linear equations in :math:`t, u, v`. Möller and Trumbore (1997) solve them with Cramer's
rule, which needs two cross products:

.. math::

   p = d \times e_2,\quad \det = e_1 \cdot p,\quad s = o - v_0,\quad
   u = \frac{s \cdot p}{\det},\quad q = s \times e_1,\quad
   v = \frac{d \cdot q}{\det},\quad t = \frac{e_2 \cdot q}{\det}

The ray meets the triangle where :math:`u, v \ge 0`, :math:`u + v \le 1` and :math:`t` is inside the interval. A ray parallel to the triangle has :math:`\det = 0` and misses.
The test has no sign check on :math:`\det`, so it counts both faces of the triangle. The engine's instances do the same: ``instance_records`` sets
``VK_GEOMETRY_INSTANCE_TRIANGLE_FACING_CULL_DISABLE_BIT_KHR`` on each.

.. literalinclude:: examples/rays_bvh.py
   :language: python
   :pyobject: moller_trumbore
   :caption: docs/guide/examples/rays_bvh.py, moller_trumbore

The function tests many triangles at once, which is how the leaf of the example tests its few.

Boxes and the slab test
~~~~~~~~~~~~~~~~~~~~~~~

A BVH is a tree. Each node holds an axis-aligned box that contains everything below it. A leaf names a few triangles and an inner node names two children. A ray that misses a box
cannot meet anything inside it, so one failed box test removes a whole subtree.

A box is three pairs of parallel planes, the *slabs*. The ray is between the two planes of axis :math:`i` for :math:`t` from :math:`t_i^{lo} = (lo_i - o_i)/d_i` to
:math:`t_i^{hi} = (hi_i - o_i)/d_i`, in either order. It is inside the box where it is inside all three slabs:

.. math::

   t_{\mathrm{enter}} = \max_i \min(t_i^{lo}, t_i^{hi}), \qquad t_{\mathrm{exit}} = \min_i \max(t_i^{lo}, t_i^{hi})

The ray crosses the box if :math:`t_{\mathrm{exit}} \ge \max(t_{\mathrm{enter}}, 0)`. A query also skips a box whose :math:`t_{\mathrm{enter}}` is
beyond the nearest hit found so far. The test is six subtractions and multiplications, three minimums and maximums and one comparison, which is why a box
test costs a fraction of a triangle test.

Building by median split
~~~~~~~~~~~~~~~~~~~~~~~~

The example builds top-down. A node covers a slice of the primitives. It becomes a leaf when the slice holds 4 or fewer. Otherwise the build finds the axis along which
the primitives' centres spread most, sorts the slice by the centre's coordinate on that axis and gives the first half to the left child and the rest to the right. The
box of a node is the union of the boxes of its slice. This is the median split. It always gives a balanced tree: 2,000 triangles make 1,023 nodes
and 10 levels (``tests/unit/test_guide_rays.py``).

The median split does not look at the boxes the split makes. The surface area heuristic (SAH) of MacDonald and Booth (1990), made for space subdivision and used for BVHs since, does. It estimates the cost of a split of a node
with surface area :math:`A_P` into children of areas :math:`A_L`, :math:`A_R` holding :math:`N_L`, :math:`N_R` primitives as

.. math::

   C = C_{\mathrm{trav}} + \frac{A_L}{A_P}\,N_L\,C_{\mathrm{isect}} + \frac{A_R}{A_P}\,N_R\,C_{\mathrm{isect}}

because a ray that hits the parent hits a child with a chance proportional to the child's area. The build tries splits (Wald (2007) bins them) and keeps the cheapest.
The trees come out with fewer tests per ray and cost more to build. Which build a device uses is the driver's: the engine passes
``VK_BUILD_ACCELERATION_STRUCTURE_PREFER_FAST_TRACE_BIT_KHR`` and the driver chooses the algorithm.

Traversal
~~~~~~~~~

A query walks the tree with a stack. It tests the two children of a node, keeps those the ray crosses and visits the nearer first. A nearer hit found early shortens the
interval, which lets the farther box fail its test. An any-hit query returns at the first triangle found.

.. literalinclude:: examples/rays_bvh.py
   :language: python
   :pyobject: traverse
   :caption: docs/guide/examples/rays_bvh.py, traverse

``leaf`` is the part that differs between the example's triangle leaves and the instance leaves of the two-level tree below. ``counts`` records each box test and each triangle test.

Run it with ``python docs/guide/examples/rays_bvh.py``. On the recorded run (NumPy, 2,000 random triangles of about 0.05 in the unit cube, 100 rays from a sphere of
radius 3 toward points in the cube, seeds 3 and 5):

.. list-table::
   :header-rows: 1
   :widths: 40 20 20 20

   * - Query
     - Boxes a ray
     - Triangles a ray
     - Agreement with brute force
   * - Closest hit
     - 52.3
     - 25.2
     - largest difference in distance 0.0
   * - Any hit (shadow ray, 73 per cent blocked)
     - 39.7
     - 17.7
     - 0 rays of 100 disagree
   * - Brute force
     - 0
     - 2,000
     -

A closest-hit ray costs 52.3 box tests and 25.2 triangle tests, where testing every triangle costs 2,000. A shadow ray, which stops at its target and at the first triangle it finds, costs 24 per cent fewer
box tests and 30 per cent fewer triangle tests than a ray for the nearest hit. The shadow passes ask the any-hit question
(``RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH``) for that saving. With 8,000 triangles in the same cube, a closest-hit ray costs 74.1 boxes and 33.4 triangles where brute force
costs 8,000: four times the triangles cost 1.4 times the box tests. ``tests/unit/test_guide_rays.py`` holds these numbers.

Two levels
~~~~~~~~~~

A world holds many copies of a few meshes: trees, props, the cells of a city. A single tree over all their triangles would store each copy's triangles again
and would be built again whenever a copy moves. Two levels avoid both. A bottom level tree holds one mesh in its own frame and is built once. A top level tree holds
instances: each has a transform and names a bottom level tree, and its box is the bottom level's root box carried through the transform. A ray that reaches an instance's leaf
is carried into the instance's frame by the inverse of the transform and continues in the bottom level tree. This is the structure of ``VK_KHR_acceleration_structure``.

.. literalinclude:: examples/rays_bvh.py
   :language: python
   :pyobject: TwoLevel.closest_hit
   :caption: docs/guide/examples/rays_bvh.py, TwoLevel.closest_hit

The top level tree is built over the instances' boxes with one instance to a leaf. Its leaf function enters the shared bottom level once for each instance in the leaf, with the ray's origin moved by the
instance's offset.

The example's instances differ by a translation. The 25 instances of a 200-triangle mesh have 5,000 triangles. A closest-hit ray costs 44.2 box tests and 12.3 triangle tests.
Moving one instance builds the top level again, which sorts 118 primitives, where a single tree over the 5,000 triangles sorts 54,520.

Refit and rebuild
~~~~~~~~~~~~~~~~~

A tree whose triangles moved can be built again, or refitted. A refit keeps which primitives each node covers and recomputes the boxes from the leaves up. It costs
one pass over the nodes. It leaves the tree's shape as it was, so a triangle that moved far is still under the node it was under, and the boxes grow to hold it.

.. literalinclude:: examples/rays_bvh.py
   :language: python
   :pyobject: refit
   :caption: docs/guide/examples/rays_bvh.py, refit

The refitted tree answers correctly. It answers more slowly as the triangles drift. The same 2,000 triangles and 100 rays, with each triangle moved by a random offset of up
to the spread in each axis, give the boxes a closest-hit ray tests:

.. list-table::
   :header-rows: 1

   * - Spread
     - Before the move
     - Refitted
     - Built again
   * - 0.02
     - 52.3
     - 59.8
     - 58.0
   * - 0.10
     - 52.3
     - 84.9
     - 57.4
   * - 0.50
     - 52.3
     - 491.3
     - 72.1

A small move costs a refit 3 per cent more boxes than a rebuild. A move of up to half the cube's side makes a refitted tree test seven times the boxes of a rebuilt one, because the boxes of nearby
nodes overlap and a ray crosses many of them. A small deformation (a swaying branch) suits a refit. A mesh whose parts change places needs a rebuild.

.. _guide-ray-scene-queries:

Ray queries and ray tracing pipelines
--------------------------------------

Vulkan offers two ways for a shader to trace against an acceleration structure. Both use the structures of ``VK_KHR_acceleration_structure``, which adds the
bottom and top level structures, the commands that build and copy them and the descriptor type shaders bind them as.

Ray queries (``VK_KHR_ray_query``)
   Any shader stage declares a ray query object, initialises it with a ray and a scene, and calls ``Proceed`` in a loop. Each call walks the tree until it
   reaches a candidate or ends. The shader reads the candidate, commits or skips it, and reads the committed hit when the loop ends. The shader stays the
   running shader: a fragment shader that traces a shadow ray goes on to shade its pixel with the answer. No other shader is called.

Ray tracing pipelines (``VK_KHR_ray_tracing_pipeline``)
   A pipeline of its own holds ray generation, miss, closest-hit, any-hit and intersection shaders. ``vkCmdTraceRaysKHR`` launches the generation shader over a grid.
   The hardware runs the hit or miss shader that a *shader binding table* names for the instance and geometry that the ray met. The table maps scene content to shaders, which suits a
   scene with hundreds of material shaders and recursion, and costs a pipeline, a table and a launch that stands alone in the frame.

The Khronos post that introduced them states the difference as direct access to traversal in any stage against a dedicated mechanism with dynamic shader selection (Koch et al., 2020).
Microsoft's DXR 1.1 names the first inline raytracing and shares the acceleration structures between the two (DirectX Raytracing Functional Spec).

The engine uses both, for different jobs:

.. list-table::
   :header-rows: 1
   :widths: 24 30 46

   * - Mechanism
     - Used by
     - Why
   * - Ray query
     - The frame's raster and compute passes: ``rt_shadow_mask``, ``rt_shadow_sampled``, ``rt_reflect``, ``rtao``, ``rt_gi``, ``fog_inject`` and the lit pass's shadow rays
     - A traced pass is one shader among the frame's passes. It reads the G-buffer, shades the pixel and writes a target. A launch with its own table would put the result in a
       separate pipeline and a payload that the next pass reads back.
   * - Ray tracing pipeline
     - ``RayTracer`` (``backends/vulkan/raytracing.py``), the scene of ``rayTracing=True`` and ``oglc-raytrace``
     - A whole frame traced from primary rays, with a table of one hit group and two miss shaders (:ref:`below <guide-ray-scene-tracer>`).

A ray query in Slang is a local variable. The shadow ray of the lit pass is an any-hit query:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_ray_shadow.slang
   :language: hlsl
   :start-at: RayQuery<RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH | ALPHA_RAY_FLAGS> query;
   :end-at: return query.CommittedStatus() == COMMITTED_NOTHING ? 1.0 : 0.0;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_ray_shadow.slang, ray_to_light

``TraceRayInline`` starts the query on the scene ``ray_scene`` with the *instance mask* ``1u`` (``CASTS``): a placement is a candidate only where its mask shares a bit with the
ray's. ``proceed_masked`` runs the loop and tests the alpha of masked candidates (:ref:`below <guide-ray-scene-alpha>`). ``COMMITTED_NOTHING`` after the loop means
that no triangle committed, so the light is visible. The reflection query is the other kind. It has no first-hit flag, so the loop ends at the nearest committed triangle:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_rt_scene_hit.slang
   :language: hlsl
   :start-at: bool trace_hit(RayDesc ray, uint mask, out Committed met) {
   :end-at: return true;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_rt_scene_hit.slang, trace_hit

``CommittedInstanceID`` is the ``data`` of the placement (the number of its hit record, :ref:`below <guide-ray-scene-hits>`). ``CommittedPrimitiveIndex`` and the
barycentric coordinates say which triangle and where. ``build_hit`` reads the triangle's vertices from a buffer of the frame's own and interpolates them: the acceleration structure
answers *where*, and the frame's buffers answer *what is there*. A caller builds the hit only where it shades it: a hit whose colour the frame before gives
(``drawn_before``, below) needs its position alone, and its record and vertices are not read.

A ray query needs ``VK_KHR_ray_query`` and the device flag ``Device.ray_queries``. The engine's traced passes check that flag, and reflections, water and global
illumination also need a table of 1,024 textures (``webgpurayreflections.supported``). A device without them draws the frame with shadow maps and the screen-space passes, and the pass logs once why a requested reflection, occlusion or bounce light
trace is off (:ref:`vulkan-ray-tracing`).

.. _guide-ray-scene-device:

The device's ray scene
-----------------------

The device interface (``OpenGLContext/render/device.py``) holds the scene in three small types and one object. The interface names no graphics API. The Vulkan device builds
what rays traverse (``OpenGLContext/backends/vulkan/acceleration.py``).

``RayGeometry``
   ``(N, 3)`` float32 positions and ``(T, 3)`` uint32 indices in the mesh's own frame. The device builds a bottom level structure from it once and keeps the structure
   while the ``RayGeometry`` object lives (a ``WeakKeyDictionary`` keyed by the object, which compares by identity). A geometry with no triangle is refused.

``RayPlacement``
   A geometry, a row-vector 4x4 transform and three more fields. ``data`` (24 bits) is what a shader reads as the custom index of the instance a ray met. ``mask`` (8 bits)
   says which rays meet the placement: those whose own mask shares a bit with it. ``masked`` marks the placement not opaque, so that a ray query offers each of its triangles as a candidate.

``RayBlock``
   Placements that the scene keeps its work for while it is given the same block again.

``RayScene.set(placements, fixed=None)``
   Places the scene's geometry. It answers True where the scene is another structure than before, after which every bind group that names the scene is made again. ``version``
   counts every change of what the scene holds. ``pending`` is how many placements of the last call were left out for want of time to build their geometry's structure.

The structure has two parts, each a ``Structure`` of ``acceleration.py``. A ``Structure`` is a ``VkAccelerationStructureKHR`` with its storage buffer, a scratch buffer and the recorded build:

.. literalinclude:: ../../OpenGLContext/backends/vulkan/acceleration.py
   :language: python
   :pyobject: bottom_level
   :lineno-match:
   :caption: OpenGLContext/backends/vulkan/acceleration.py, bottom_level

The geometry is flagged opaque (``VK_GEOMETRY_OPAQUE_BIT_KHR``), so a ray commits each triangle it meets without asking the shader. A masked placement overrides that for its
instance: ``instance_records`` sets ``VK_GEOMETRY_INSTANCE_FORCE_NO_OPAQUE_BIT_KHR`` on it. Both builds use ``PREFER_FAST_TRACE`` and the mode *build*. The engine does not set the allow-update
flag, so a structure is never refitted: a bottom level is built once, and the top level is built again over the new instance records. Vulkan's update mode could refit a bottom level
in place. It would serve a skinned mesh, which the ray scene does not hold (:ref:`below <guide-ray-scene-frame>`).

Building a structure is a command recorded with the device's uploads. It runs ahead of the next submitted frame, so ``set`` returns without waiting for the card.

.. literalinclude:: ../../OpenGLContext/backends/vulkan/acceleration.py
   :language: python
   :pyobject: VulkanRayScene._place
   :lineno-match:
   :caption: OpenGLContext/backends/vulkan/acceleration.py, VulkanRayScene._place

``_place`` finds each placement's bottom level in the dictionary or builds it. Two limits apply to a call. ``build_seconds`` (3 ms for the frame's scene) stops it making more
structures once that much time has passed since it made its first, which it makes whatever the time. A placement whose structure was not made is left out and counted in ``pending``. The next ``set`` makes it,
so a world that arrives builds over several frames instead of stalling the one it arrives in.

.. literalinclude:: ../../OpenGLContext/backends/vulkan/acceleration.py
   :language: python
   :start-at: signature = records.tobytes()
   :end-at: return True
   :lineno-match:
   :caption: OpenGLContext/backends/vulkan/acceleration.py, the end of VulkanRayScene.set

The instance records are compared by value. A call that gives the same placements builds nothing. A call that changes some builds the top level again. The top level has room for half
as many instances again as the first call gave, 64 at least (``MINIMUM_INSTANCES``). Within that room it is built again *in place*: the storage and the handle are the same,
so the bind groups that name it stay good and ``set`` answers False. A scene that outgrows its room is another structure and ``set`` answers True.

Run ``python docs/guide/examples/rays_scene.py`` to see the sequence on a device. The recorded run (lavapipe, a software Vulkan device, 2026-12-08), with one geometry placed each time:

.. list-table::
   :header-rows: 1

   * - Call
     - ``set`` answers
     - ``version``
     - Bottom levels built so far
   * - two placements
     - True
     - 1
     - 1
   * - the same two
     - False
     - 1
     - 1
   * - one of them moved
     - False
     - 2
     - 1
   * - a third placement
     - False
     - 3
     - 1
   * - 200 placements
     - True
     - 4
     - 1

The geometry is one object, so the second, third and later calls make no bottom level. The 200 placements outgrow the 64 of room and make a new top level.

A caller whose scene is mostly placements that do not change gives them as a ``RayBlock``. The scene turns the block into instance records once and reuses them while the same block
is given again. A frame in which a few of many placements move then builds records for those few and concatenates.

.. _guide-ray-scene-frame:

What a frame places
--------------------

``WebGPUPass.upload_rays`` places a frame's shapes in the ray scene before any traced pass runs. The frame calls it when the context traces shadows or when the main view's
reflections, occlusion, bounce light or water trace surfaces (``traces_surfaces``). The scene it fills is the ``FrameRays`` of the pass.

.. literalinclude:: ../../OpenGLContext/passes/webgpupass.py
   :language: python
   :pyobject: WebGPUPass.upload_rays
   :lineno-match:
   :caption: OpenGLContext/passes/webgpupass.py, WebGPUPass.upload_rays

The placements come in two lists. *Casters* are the meshes that cast shadows: the pass places their triangles for the shadow rays. *Seen* meshes are the opaque surfaces that
reflections, occlusion, the bounce light and the water show, each with its material. A mesh that is both at one place is placed once, with both bits.

The mask says which ray meets which placement. ``webgpurays.py`` names the bits:

.. list-table::
   :header-rows: 1
   :widths: 22 8 70

   * - Constant
     - Bit
     - Meaning
   * - ``CASTS``
     - 1
     - The mesh casts a shadow. Shadow rays carry this bit.
   * - ``SEEN``
     - 2
     - Reflections show the mesh and traced occlusion meets it.
   * - ``TESTED``
     - 4
     - The material is alpha-masked. No ray carries this bit: it marks the placement for the record that the alpha test reads.
   * - ``THINNED_SEEN``
     - 8
     - What the rays that are samples of an estimate meet: the bounce light, occlusion, rough reflections.
   * - ``THINNED_CASTS``
     - 16
     - The same for shadow rays that are samples: the sampled shadows and the shadow rays of a hit and of fog.
   * - ``DARK_CASTS``
     - 32
     - The mesh casts and does not glow. The shadow rays toward a light made from a glowing shape (``emissiveLights``) carry this bit in place of ``CASTS``, so the glowing shapes do not shadow their own lights.
   * - ``THINNED_DARK_CASTS``
     - 64
     - The same in place of ``THINNED_CASTS``.

A caster is glowing where the pass gives it to ``update`` with a fourth item, True (``MovedEntry.glows`` for one that moves): a shape whose emissive colour reaches
``emissiveLightThreshold``, which the pass makes into lights. A glowing caster has ``CASTS`` and ``THINNED_CASTS`` and not the two bits above. Placements are joined into one structure only where their masks are equal, so a glowing shape is never joined with one that does not glow.

A placement's ``data`` is its hit record's number, the index of the 192-byte ``HitRecord`` that ``shade_hit`` reads (:ref:`below <guide-ray-scene-hits>`).

Where the placements come from
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Four sources feed ``update``:

* Loose casters. Each draw of the frame that is a triangle mesh, not skinned, not waved by its vertex stage and visible to rays (``_rays_meet``), once for each instance it stands for.
* The static store (:ref:`vulkan-static-store`). Shapes the pass holds as columns are placed from their entries. The shapes that stand still come as a ``Fixed`` object whose
  ``token`` changes when the store's generation or its set of shapes does. A frame that gives the same token places nothing again. The shapes that moved lately are placed by the
  frame, so a move changes no token.
* Crowds and batches. Figures drawn as one instanced batch contribute their worlds as columns (``crowd_casters``). A skinned figure is left out.
* Proxies: stand-ins for instanced trees and for levels of detail (:ref:`below <guide-ray-scene-proxies>`).

What the reflections of the view show is ``_reflected``: each draw that is a triangle mesh, opaque (not blended, not glass), not skinned, not waved and visible to rays, with
its material, then the stored shapes by ``_stored_seen``, then the crowds. ``_stored_seen`` yields the shapes that stand still and the ones that moved lately apart, so that
the fixed block does not hold a shape that moves.

.. literalinclude:: ../../OpenGLContext/passes/webgpupass.py
   :language: python
   :pyobject: _stored_seen
   :lineno-match:
   :caption: OpenGLContext/passes/webgpupass.py, _stored_seen

What is in the scene, and what is not
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 30 20 50

   * - Content
     - In the ray scene
     - Why, and what stands in
   * - Opaque triangle meshes, static or moving
     - Yes
     - Moving shapes are placed by the frame, still ones from the fixed block.
   * - Alpha-masked meshes (leaf and fence cards)
     - Yes, flagged not opaque
     - Rays test the texture's alpha (:ref:`below <guide-ray-scene-alpha>`).
   * - Instanced tree meshes (``InstancedMeshLOD``)
     - Yes, as proxies of the near set
     - The node draws from buffers a ray query cannot read, so ``NodeDrawer.ray_proxies`` supplies meshes.
   * - Shapes under a ``RayProxy``
     - Yes, and not drawn
     - A coarse model that stays still while the drawn levels change.
   * - Shapes with ``visibleToRays`` false
     - No
     - Their shadow comes from the shadow maps where they cast one.
   * - Shapes with ``shadowOnly``
     - Shadow rays only
     - Reflection and occlusion rays do not meet them.
   * - Skinned meshes and shapes waved in the vertex stage (water)
     - No
     - The triangles are posed on the GPU where the builder cannot read them. They cast into shadow maps. The plan lists skinned figures in the ray scene as open (``plans/RT-REALTIME-PARITY.md``).
   * - Blended and glass surfaces
     - No
     - They cast no traced shadow and reflections do not show them.
   * - Vegetation cards, clumps, billboards, terrain
     - No
     - Drawn from their own buffers. Instanced tree meshes are the exception above.
   * - Lines, points, particles, text
     - No
     - They have no triangles to place.

A ray that meets none of this meets the environment: the passes shade a miss from the environment probe.

Hit records and buffers
~~~~~~~~~~~~~~~~~~~~~~~

A ray that finds a triangle must be able to shade it, and the shader has the ``data`` of the placement and the triangle's number. ``FrameRays`` therefore keeps four resources next
to the scene: the *hit records* (``RECORD_BYTES`` = 192, one for each mesh and material), the *hit vertices* (14 floats, 56 bytes, a vertex: position, normal, two coordinate sets, colour),
the *hit indices*, and a table of up to ``HIT_TEXTURES`` = 1,024 textures that the records' maps name. The buffers are made with room to spare (a buffer is made for half as much again as it is given),
so that what arrives in a streamed world is written after what they hold. A record keeps its number and a mesh its place until a buffer is full. Meshes not placed for ``STALE`` = 90 calls give their room back
first. Where that is not enough the buffers are enlarged on the device with every mesh where it was.

The hit vertices of a mesh that gives its room back are kept in memory, up to ``SPARE_BYTES`` = 64 MiB of them with the oldest dropped
first, so a mesh that is placed again, as a tile's level of detail is when the camera returns, is written without being packed again.

``FrameRays.serial`` counts the changes of the scene's structure, the buffers and the table. A pass whose bind group names them keeps the group while ``serial`` is the same
(``webgpurayshadows``, ``webgpurayreflections``, ``webgpuwater``, ``webgpufog``, ``webgpurayocclusion``). ``version`` counts every change of what the scene holds, in place or not. The filters of the
traced passes start their history again when it moves.

Source files: ``passes/webgpurays.py`` (``FrameRays``, ``HitMaterial``, ``Fixed``), ``passes/webgpupass.py`` (``upload_rays``, ``_reflected``, ``_stored_seen``, ``_rays_meet``,
``ray_proxy_statics``, ``scene_rays``), ``backends/vulkan/acceleration.py``, ``render/device.py``. Tests: ``tests/unit/test_webgpu_rays.py`` (the placement logic with no device),
``tests/unit/test_vulkan_ray_queries.py`` (a scene built, moved and outgrown on a device), ``tests/unit/test_guide_rays.py``.

.. _guide-ray-scene-proxies:

Proxies and the kept walk
--------------------------

A frame that places every drawn shape in the ray scene changes the scene whenever the drawn shapes change. A building drawn at a level of detail that follows the camera is in the
scene at that level, so each change of level is a new placement and possibly a new bottom level to build. Two stand-ins keep the scene still.

``RayProxy`` is a group (``OpenGLContext/scenegraph/rayproxy.py``) that draws nothing: ``renderedChildren`` answers an empty list and the bounding volume is empty. A pass with
ray queries places the shapes under it, with their materials, in its ray scene whatever the camera does. The drawn levels say they are not in the scene with
``Shape.visibleToRays`` false. The showcase's blocks are 254,120 triangles in 13 placements of the ray scene when it holds the drawn shapes and 47,498 triangles in 11
placements when it holds the proxy (``docs/lod.rst``). A pass without ray queries ignores the node.

The same job for instanced trees is done by the node's drawer. An ``InstancedMeshLOD`` draws the near trees from its own buffers, so a ray query cannot read them. Its
drawer answers ``ray_proxies(path)``: each species' parts, as meshes, at each row of the near set:

.. literalinclude:: ../../OpenGLContext/passes/webgpuvegetation.py
   :language: python
   :pyobject: MeshDrawer.ray_proxies
   :lineno-match:
   :caption: OpenGLContext/passes/webgpuvegetation.py, MeshDrawer.ray_proxies

The answer carries a ``token``. It is equal while the same trees are placed at the same matrix, so ``upload_rays`` includes it in the ``Fixed`` token and a still camera places nothing. The
node stages a new near set as the camera moves, and then the token changes. The meshes are the ones the node draws, with the picture of each part alpha tested at the cutout the layer's own shader uses
(0.33). The trees are left out of the shadow maps of a traced frame, because their rays cast for them. Ground cover and the far impostors are not in the scene (``docs/vegetation.rst``).

The kept walk
~~~~~~~~~~~~~

The frame finds its shapes by walking the scenegraph. ``SceneWalk`` (``passes/webgpuscene.py``) keeps the walk while nothing that shapes it has changed: no node added, removed, shown or
hidden. A node that chooses its children by more than its children field (a ``Switch`` or ``LOD``) is asked each frame, and the top-level node holding one that chose another child is walked again, and no other.
``Walked`` lists ``ray_proxies`` apart from the shapes, so a ``RayProxy``'s shapes never enter the frame's draws. A placement is keyed by the geometry object, which ``FrameRays.geometry`` keeps for each mesh, and
the bytes of its matrix. A frame that finds both unchanged builds nothing (``FrameRays.update``).

.. _guide-ray-scene-alpha:

Alpha-tested rays
------------------

A leaf card is two triangles with a texture whose alpha says which pixels are leaf. A ray that meets the triangle is not a hit unless the texture's alpha at the point is at least the
material's cutoff (glTF's ``MASK``). A shadow from the whole card would be a rectangle. The test gives the shadow of the leaf.

How a ray query asks
~~~~~~~~~~~~~~~~~~~~

A placement flagged not opaque makes the query stop at each triangle of it as a *candidate*. The loop of ``proceed_masked`` reads the placement's hit record, interpolates the triangle's
texture coordinates at the candidate, samples the base colour map's alpha and commits the hit where it passes:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_ray_alpha.slang
   :language: hlsl
   :start-at: bool alpha_keeps(
   :end-at: return alpha >= float(cutoff - 1u) * (1.0 / 254.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_ray_alpha.slang, alpha_keeps

.. literalinclude:: ../../OpenGLContext/shaders/slang/_ray_alpha.slang
   :language: hlsl
   :start-at: void proceed_masked<
   :end-at: query.CommitNonOpaqueTriangleHit();
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_ray_alpha.slang, proceed_masked

The sample is of the mip level whose texel is as wide as the ray's footprint at the candidate (``ALPHA_FOOTPRINT`` = 0.004 radians of the distance along the ray, ``ALPHA_TEXELS`` = 256 texels a metre). A
leaf's edge is then smooth at a distance and sharp up close. Each candidate is a return from the traversal to the shader, so a ray through a canopy pays for each card it meets.
``ALPHA_BUDGET`` bounds that: a shadow ray tests at most 6 candidates and a secondary ray (reflection, bounce, occlusion) 3. A ray that meets one more commits it as if the card were opaque.
A thicket of leaves then stops the ray, which is what a thicket does.

A material with a cutoff and no base colour map is all one alpha, and the ray treats it as opaque. So does a mesh whose map found no place in the table of 1,024 textures.

Three modes
~~~~~~~~~~~

``OPENGLCONTEXT_RAY_ALPHA`` selects how the scene holds masked meshes (``renderoptions.ray_alpha_mode``). Its value is ``off``, ``exact`` or ``thinned``, and ``thinned`` is the default.
``0`` and ``1`` are accepted as ``off`` and the default.

.. list-table::
   :header-rows: 1
   :widths: 14 38 48

   * - Mode
     - What the scene holds
     - Cost and error
   * - ``off``
     - Every masked mesh as opaque.
     - The cheapest. A leaf casts a rectangle's shadow.
   * - ``exact``
     - Every masked mesh flagged not opaque. Every ray tests the picture at its candidates.
     - A shader return for each card a ray meets.
   * - ``thinned``
     - The mesh, tested, for shadow rays and reflections of surfaces smoother than 0.25. For the rays that are samples of an estimate, a thinned copy.
     - Fewer returns for the rays that dominate the cost. The copy matches the picture on average, not at each point.

The thinned copy
~~~~~~~~~~~~~~~~

The rays of the bounce light, occlusion, rough reflections and the soft shadows of sampled lights are one sample of an average. The filters and the frames average the error of such a ray,
so each ray does not need the leaf's exact edge. ``thinned`` gives those rays a copy of the mesh with some of its cards removed and the rest opaque. A ray that meets a card of the copy stops there and is not offered
triangles one at a time.

.. literalinclude:: ../../OpenGLContext/passes/webgpurays.py
   :language: python
   :pyobject: thinned
   :lineno-match:
   :caption: OpenGLContext/passes/webgpurays.py, thinned

A card is a pair of triangles. A number hashed from the card's place decides whether the card stays, so the same cards are chosen each frame and the thinned meshes of a smaller share are subsets
of the thinned meshes of a larger one. A removed triangle keeps its place with all three corners at one vertex. No ray meets a zero-area triangle, and the triangles keep their numbers, so a
hit on the copy reads the same hit record and vertices as a hit on the mesh. The share is the fraction of the base colour map's texels that the cutoff keeps. It is counted when the picture is
uploaded (``webgpupass.picture_texture``), over at most 256 by 256 texels, and the copy is rounded to 64ths and made once for each share.

A mesh whose picture is opaque over more than 0.97 of it is placed again, opaque, whole. One whose picture keeps less than 0.02 of it has no copy and is not met by the sample rays. ``_placements_at``
makes the placements:

.. literalinclude:: ../../OpenGLContext/passes/webgpurays.py
   :language: python
   :pyobject: FrameRays._placements_at
   :lineno-match:
   :caption: OpenGLContext/passes/webgpurays.py, FrameRays._placements_at

The mesh is placed with ``mask`` and ``masked=True``. The copy is placed with only the ``THINNED_*`` bits that its source has, so the sample rays meet the copy and the others meet the mesh. The mesh itself carries no ``THINNED_*``
bit where it has a copy.

.. figure:: ../images/frame/compare-foliage-rays.jpg
   :alt: The garden's foliage with rays that do not test alpha, with thinned copies and with exact tests.

   ``compare-foliage-rays.jpg``: ``OPENGLCONTEXT_RAY_ALPHA`` at ``off`` (left), ``thinned`` (middle) and ``exact`` (right), one camera, settled. Look at the shadow under the canopy and the bounce light on the grass.

.. figure:: ../images/frame/compare-foliage-rays-crop.jpg
   :alt: A crop, enlarged twice, of the foliage under the three ray alpha modes.

   ``compare-foliage-rays-crop.jpg``: a crop, enlarged twice, of the same three. Look at the edges of the leaf shadows.

.. figure:: ../images/frame/compare-foliage-rays-diff.jpg
   :alt: The amplified difference between the ray alpha modes.

   ``compare-foliage-rays-diff.jpg``: the amplified differences. ``thinned`` against ``exact`` differs in the soft light. ``off`` against ``exact`` differs in the shadows of the leaves.

Cost, on a Radeon 8060S at 3840 by 2160 from 1920 by 1080 (``docs/vulkan.rst``, "Foliage in rays", 2026-12-07; timestamps around each pass, the garden's walk), in ms of the card's time:

.. list-table::
   :header-rows: 1

   * - Pass
     - ``exact``
     - ``thinned``
   * - bounce light, rays
     - 7.5
     - 4.2
   * - traced reflections
     - 4.7
     - 2.5
   * - traced occlusion
     - 1.2
     - 0.5
   * - shadow mask
     - 3.1
     - 3.4
   * - the whole frame
     - 27.8
     - 20.6

A thinned copy is a second instance that the rays which do not meet it pass in the top level structure. The shadow mask takes 0.3 ms more in the garden's walk for that and 0.4 ms less on the quay. A scene with no masked mesh
pays 0.1 ms of the card for the passes' extra bindings.

An alternative that makes the test unnecessary is the *opacity micromap* (``VK_EXT_opacity_micromap``): the build attaches a small map of opaque and transparent micro-triangles to each triangle, so the traversal
resolves the card's edge without returning to the shader. The engine does not use it. ``plans/RT-REALTIME-PARITY.md`` lists it, a coverage atlas read without the table of textures, and a lower rate for the bounce rays as
the levers on the 14.0 ms the alpha test takes of the garden's walk.

Source files: ``passes/webgpurays.py``, ``shaders/slang/_ray_alpha.slang``, ``renderoptions.py``. Tests: ``tests/unit/test_webgpu_rays.py``, ``tests/unit/test_vulkan_foliage_rays.py``, ``tests/unit/test_ray_alpha_mode.py``.

.. _guide-ray-scene-hits:

Shading what a ray found
-------------------------

A ray that commits a triangle gives a placement and a triangle number. The pass builds the hit from them and shades it with the frame's own lights and environment, with no rasterised G-buffer behind it.

``build_hit`` (``_rt_scene_hit.slang``) reads the hit record by the placement's ``data``, then the triangle's three vertices from the hit buffers, and interpolates the normal, the two coordinate sets and the colour by the
barycentric coordinates. The normal is carried to the world by the transpose of the inverse matrix (``CommittedWorldToObject3x4``) and turned to face the ray. The geometric normal is the cross product
of two world-space edges. ``density`` is half the logarithm of the texture area one unit of world area covers, which ``map_texel`` uses with the ray's footprint to choose a mip level. The table of textures
(``HIT_TEXTURES`` = 1,024) holds the base colour, metallic-roughness and emissive maps of the records. A material with no such map reads white.

``shade_hit`` computes the colour of the surface along the ray:

#. The albedo from the record's factor, the base colour map and the vertex colour. An unlit surface returns it here.
#. Roughness and metalness from the factors and the metallic-roughness map. The weather wets the hit as it wets a pixel (``wet_surface``).
#. The environment: irradiance times albedo for the diffuse part, the prefiltered radiance for the specular part with the BRDF table's approximation, scaled by the zones that reach the surface.
#. The frame's lights, by ``light_term``: the GGX, Smith and Schlick terms of the lit pass, without the material extensions.

The light choice
~~~~~~~~~~~~~~~~

A hit with 8 lights or fewer (``EXACT_LIGHTS``) is lit by all of them. A hit with more is lit by a selection: the 4 strongest (``SELECT_TOP``) and 4 chosen among the rest by weight
(``SELECT_PICKS``), each chosen light standing for its share of the rest, which is the selection of the :doc:`lighting <lighting>` chapter run for a hit. ``light_weight`` weighs a light by its
luminance, attenuation and the cosine at the hit, with no shadow. ``light_term`` then traces the shadow ray of a light that has its own ray (``ray_view.casting``); the other lights
light the hit whole: its shadow would cost one more ray for each hit, and the shape of a reflected light's shadow does not show.

A reflection that meets a point the previous frame drew on screen reads that frame's colour instead (``drawn_before``): the hit position is projected into the previous frame and the colour is
taken where the depths agree. The hit is then not built or shaded.

Source files: ``shaders/slang/_rt_scene_hit.slang``, ``_ray_alpha.slang`` (the hit record), ``passes/webgpurays.py`` (``hit_record``, ``hit_vertices``). Tests: ``tests/unit/test_webgpu_rays.py``,
``tests/unit/test_vulkan_ray_reflections.py``.

.. _guide-ray-scene-pace:

Building the scene over frames
-------------------------------

A world that arrives in pieces cannot build its whole ray scene in one frame. Three limits spread the work:

* ``webgpurays.BUILD_SECONDS`` = 3 ms. A ``set`` makes the bottom level structures of the geometry that has none for at least one geometry and then for as long as 3 ms have not passed since it made the first.
  The placements left out are ``scene.pending``, and a ray misses them until a later frame builds them.
  While the pass is loading (``WebGPUPass._loading``, the frames before it has drawn what it was first given), and until every structure has been made once (``FrameRays.drained``), the
  slice is ``LOADING_BUILD_SECONDS`` = 50 ms. Geometry that arrives after that, as a world streams in, is built in 3 ms slices. The context reports pending structures with the shapes still
  preparing (``shapesPreparing``), so a settled capture draws on until they are built.
* ``NEW_VERTICES`` = 120,000. A frame writes the hit vertices of at least one new mesh and of as many more as keep the sum under that. ``waiting`` counts the meshes it left for the frames after it.
* The shapes' own draws are made at a pace too: the first, then up to 16 more while the frame has spent under 8 ms and as many as fit in 4 ms. A frame after one that left meshes ``waiting`` or ``pending`` makes one new shape
  (:ref:`vulkan-build-pace`).

``upload_rays`` requests another frame while ``pending`` or ``waiting`` is not 0, so a still camera still finishes the scene. The fog's ``settling`` flag and the bounce light's count of frames to converge
both read ``pending`` and ``waiting``: ``Context.framesToConverge`` asks for 400 frames (``BOUNCE_FRAMES``) after the scene last changes.

The build commands are recorded in the device's upload list. The card runs them ahead of the next frame's submission, in the order recorded.

.. _guide-ray-scene-tracer:

The standalone tracer
----------------------

``RayTracer`` (``OpenGLContext/backends/vulkan/raytracing.py``) is the ray tracing pipeline's side. It draws a whole frame from primary rays into a storage texture. The scene
of a context with ``rayTracing=True``, ``oglc-raytrace`` and the tests of the device use it. It is a small tracer, not the frame's:

.. code-block:: console

   $ oglc-raytrace -o metals.png
   $ oglc-raytrace model.glb --size 1920x1080 -o model.png

* A ``RayMesh`` is positions, normals and indices. A ``RayInstance`` places a mesh with a ``RayMaterial`` (base colour, metallic, roughness, emissive, unlit). ``RayLight`` is a directional, point or spot light.
* The pipeline has one ray generation shader (``trace.rgen``), two miss shaders (the sky and the shadow ray's) and one closest-hit shader (``trace.rchit``). The shader binding table holds those four groups
  at the device's base alignment (``_create_binding_table``).
* A primary ray for each pixel finds the nearest surface. A shadow ray goes to each light, with first-hit termination. A ray that meets a polished metal bounces up to ``bounces`` times (2 by default in ``render``, 3 in ``oglc-raytrace``).
* The structures are the same ``bottom_level`` and ``top_level`` of ``acceleration.py``. ``set_scene`` keys a mesh's bottom level on the ``RayMesh`` object. It compares the instances, their matrices and materials
  as a signature, and where the signature changed it builds a *new* top level. Unlike the frame's scene it does not build in place, because nothing else holds a bind group on it: ``render`` writes the
  descriptor set for each call.

The tracer draws no textures, vertex colours, transparency, fog, image-based light, skinning or the nodes that draw themselves (``docs/vulkan.rst``).

``python docs/guide/examples/rays_scene.py`` runs both mechanisms on one device: a ray query from a fragment shader against a ``RayScene`` of two triangles, and ``RayTracer`` drawing a red and a green triangle.

.. literalinclude:: examples/rays_scene.py
   :language: python
   :pyobject: pipeline_picture
   :caption: docs/guide/examples/rays_scene.py, pipeline_picture

The recorded run (lavapipe, 2026-12-08, 16 by 16 and 32 by 32 pixels) has 42 pixels of the ray query picture meet a triangle, with the placement data 7 and 200 in the green channel, and
the tracer's picture holds 21 red and 26 green pixels. The green triangle is a metre nearer the camera and covers part of the red one. ``tests/unit/test_guide_rays.py`` holds the pixels.

The two paths share the structures and not the scene. A frame of a context with ``rayTracedShadows`` or ``rayTracedReflections`` is drawn by the raster pass and traces the ``FrameRays`` scene by query. A context with
``rayTracing`` draws with ``VulkanRayTracePass`` and the ``RayTracer``.

.. _guide-ray-scene-cost:

What the ray scene costs
-------------------------

The scene has two costs: the CPU time that places it each frame and the GPU time of its builds and its traces. The traces are the passes' costs and are in the chapters that cover them. The scene's own:

* Placing. ``upload_rays`` takes about 0.3 ms of the render thread's time in the town walk where the fixed placements are not visited again (``FrameRays._steady``), and took 1.25 ms where they were
  (``plans/rust-engine.md``, town walk). Moving shapes cost their own placements: ``upload_rays`` is 2.0 to 2.2 ms in the showcase with cars and figures moving (the same plan).
* Building. A bottom level is built once for a mesh. A top level is built again each frame in which any placement changes. ``plans/RT-REALTIME-PARITY.md`` records the sway of the garden's 122 plant groups as 11 ms
  of CPU a frame, and notes that each frame that moves any group builds the top level again.
* Memory. The hit vertices are 56 bytes a vertex. The town's resident meshes hold 9 to 19 million vertices of hit data (``plans/rust-engine.md``). Growing the buffers by making every mesh again took 340 ms at the
  town's size, and the device-side enlargement keeps the largest frame of a walk under 200 ms.
* Frame times of traced shadows. Frame times with a moving camera at 1920 by 1080 on a Radeon 8060S (``docs/vulkan.rst``, "Traced shadows"): four shapes and a floor 1.7 ms with maps and 0.6 ms traced,
  2,000 distinct boxes 51 and 24, ``tests/gallery/gallery.glb`` 2.6 and 1.8, ``tests/wrls/pyopenglchapel.wrl`` 1.0 and 1.0.

The scene's size is the number of placements in the top level and the number of triangles in the bottom levels. In the example's trees four times the triangles cost 1.4 times the box tests
of a ray. The top level's build grows with the number of placements, so the proxies keep the placements few and still.

.. _guide-ray-scene-alternatives:

Alternatives
-------------

Update strategies for the structure
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 18 30 28 24

   * - Strategy
     - What it gives
     - Where it breaks
     - In the engine
   * - Build again
     - The best tree for the new triangles.
     - A cost proportional to the triangle count, each frame.
     - Top level, each frame a placement changes. A bottom level once.
   * - Refit (Vulkan's update mode)
     - The tree's shape kept and its boxes recomputed, at a fraction of a build.
     - Quality falls as the geometry drifts (the table above: 7 times the box tests for a large move). A periodic rebuild is needed.
     - None. No structure is built with the allow-update flag.
   * - Top level only
     - Moving an instance costs the instance count, not the triangle count.
     - A mesh that deforms needs its own bottom level built or refitted.
     - The scene: rigid placements, built in place.
   * - Lazy build over frames
     - A world arrives without a stall.
     - Rays miss what is not built yet.
     - ``build_seconds``, ``pending``.

Wald et al. (2007) refit for deformable scenes and rebuild when the tree degrades. The engine has rigid placements and one skinned-mesh gap, so a refit is not needed yet.

Ways to trace
~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 18 30 28 24

   * - Technique
     - What it gives
     - Where it breaks
     - In the engine
   * - Ray queries on hardware structures
     - Any stage traces. The hardware does box and triangle tests and traversal.
     - Needs a device with the extension. Candidates return to the shader. A vertex or index buffer the builder cannot read is not in the scene.
     - Vulkan, ``api='vulkan'`` on a device with ``ray_queries``.
   * - Ray tracing pipelines
     - Material shaders chosen by the binding table, recursion, a launch of its own.
     - A pipeline and a table. Frame state moves into payloads.
     - ``RayTracer`` only.
   * - A BVH in a compute shader (software)
     - Runs on any device. One can choose the tree and the traversal order, and skin in the shader.
     - A traversal loop in a shader replaces the card's fixed function where it has one. Aila and Laine (2009) found kernels of their day 1.5 to 2.5 times from the optimum their simulator gave.
     - None.
   * - Signed distance fields
     - A ray marches by the field's value (Hart, 1996). Soft shadows and occlusion come cheap from the distance.
     - A field has a resolution, so a thin leaf card and a sharp edge need a fine grid. A field per mesh must be made.
     - None.
   * - Voxel cone tracing
     - A filtered voxel octree answers a cone, which is a wide, blurred ray (Crassin et al., 2011).
     - The voxel size sets the detail. Thin geometry leaks light.
     - None.
   * - Screen-space only
     - No scene at all: the depth buffer and the frame before.
     - Nothing off screen or behind a surface.
     - Yes, and it is the first thing a traced pass tries (the :doc:`reflections <reflections>` and :doc:`global-illumination <global-illumination>` chapters).

What OpenGL does instead
~~~~~~~~~~~~~~~~~~~~~~~~

The OpenGL passes have no ray scene. They draw the same effects from the data a raster pass has: shadow maps for shadows (``docs/shadows.rst``), screen-space ambient occlusion, reflections and
bounce light (``docs/lighting-pipeline.rst``), planar mirrors drawn as extra views (``docs/reflections.rst``), and baked light in lightmaps and probe grids (:doc:`../lightmaps`, :doc:`../probegrid`).
A frame on ``api='vulkan'`` without ray queries falls back to the same set. The engine's ray work is Vulkan only (:doc:`../vulkan`).

Skinned meshes and water
~~~~~~~~~~~~~~~~~~~~~~~~

A skinned mesh is posed on the GPU by the vertex stage, so the host holds the rest pose and the builder has no triangles to read. The ways to put one in the scene are to pose it by a compute pass into a
buffer that the build reads and refit its bottom level each frame, or to keep a rigid proxy of it. ``plans/RT-REALTIME-PARITY.md`` lists the refit as open. Water is waved in the vertex stage too, and its rays are the
reflection of the scene from the sheet, not of the sheet.

Debugging
---------

No target of the frame shows the ray scene. What shows it is the counters of ``FrameRays``: ``scene.version``, ``serial``, ``scene.pending`` and ``waiting``. A frame that does not settle has a ``pending`` or
``waiting`` above 0. ``PassLog.attach(context.windowsystem.device)`` lists a frame's passes, and the traced passes (``rt_*``) show where rays are traced. ``OPENGLCONTEXT_RAY_ALPHA=off`` isolates the alpha test:
a picture that changes between ``off`` and ``exact`` has a masked mesh in it. ``visibleToRays`` false on a shape removes it from the scene. The targets of the traced passes are in :ref:`frame-debug-targets`.
``scripts/gpu_pass_profile.py`` of openglcontext-raytrace-demo prints the GPU time of each pass.

.. _guide-ray-scene-try:

Try it
------

#. ``python docs/guide/examples/rays_bvh.py``. Call ``compare`` with ``leaf_size`` 1, 4 and 16 and watch the box and triangle counts trade places: 77.5 boxes and 5.1 triangles, 52.3 and 25.2, then 30.4 and 78.7.
#. ``python docs/guide/examples/rays_bvh.py --triangles 8000``. The box tests of a ray grow from 52.3 to 74.1 for four times the triangles.
#. Call ``refit_against_rebuild`` with a ``spread`` of 0.2 and 1.0 and find the move at which a refit stops paying.
#. ``python docs/guide/examples/rays_scene.py --size 32``. Add ``--hardware`` on a GPU with ray queries.
#. In ``rays_scene.py`` give ``scene_changes`` a second ``RayGeometry`` and read how many bottom levels the calls build.
#. ``oglc-garden`` with ``OPENGLCONTEXT_RAY_ALPHA=off``, ``exact`` and ``thinned``, rays on. Compare the shadows under the trees, then the frame time with ``scripts/gpu_pass_profile.py`` of openglcontext-raytrace-demo.
#. ``oglc-showcase`` with ``OPENGLCONTEXT_RAY_SHADOWS=1``. A shape with ``visibleToRays`` false disappears from the traced shadows and reappears in the shadow maps where it casts.

References
----------

* Tomas Möller and Ben Trumbore, `Fast, Minimum Storage Ray-Triangle Intersection <https://doi.org/10.1080/10867651.1997.10487468>`_, Journal of Graphics Tools 2(1), 1997, pp. 21-28. The leaf test of the example.
* J. David MacDonald and Kellogg S. Booth, Heuristics for ray tracing using space subdivision, The Visual Computer 6(3), 1990, pp. 153-166, `doi:10.1007/BF01911006 <https://doi.org/10.1007/BF01911006>`_. The surface area heuristic, for space subdivision.
* Ingo Wald, `On fast Construction of SAH-based Bounding Volume Hierarchies <https://www.sci.utah.edu/~wald/Publications/2007/ParallelBVHBuild/fastbuild.pdf>`_, IEEE Symposium on Interactive Ray Tracing 2007, pp. 33-40. The binned SAH build.
* Ingo Wald, Solomon Boulos and Peter Shirley, `Ray Tracing Deformable Scenes using Dynamic Bounding Volume Hierarchies <https://www.sci.utah.edu/~wald/Publications/2007/DynBVH/togbvh.pdf>`_, ACM Transactions on Graphics 26(1), article 6, 2007. Refit and rebuild for moving geometry.
* Tero Karras, `Maximizing Parallelism in the Construction of BVHs, Octrees, and k-d Trees <https://doi.org/10.2312/EGGH/HPG12/033-037>`_, High Performance Graphics 2012, pp. 33-37. A BVH built in parallel on a GPU, the alternative to the top-down build of the example.
* Daniel Meister, Shinji Ogaki, Carsten Benthin, Michael J. Doyle, Michael Guthe and Jiří Bittner, `A Survey on Bounding Volume Hierarchies for Ray Tracing <https://diglib.eg.org/handle/10.1111/cgf142662>`_, Computer Graphics Forum 40(2), Eurographics 2021 STAR, pp. 683-712. Build, update and traversal methods in one place.
* Timo Aila and Samuli Laine, `Understanding the Efficiency of Ray Traversal on GPUs <https://research.nvidia.com/publication/2009-08_understanding-efficiency-ray-traversal-gpus>`_, High Performance Graphics 2009, pp. 145-149, `doi:10.1145/1572769.1572792 <https://doi.org/10.1145/1572769.1572792>`_. What limits a software traversal kernel.
* Daniel Koch, Tobias Hector, Joshua Barczak and Eric Werness, `Ray Tracing In Vulkan <https://www.khronos.org/blog/ray-tracing-in-vulkan>`_, Khronos blog, 2020. Ray queries against ray tracing pipelines, and the extension set.
* Khronos Group, `VK_KHR_acceleration_structure <https://docs.vulkan.org/refpages/latest/refpages/source/VK_KHR_acceleration_structure.html>`_, `VK_KHR_ray_query <https://docs.vulkan.org/refpages/latest/refpages/source/VK_KHR_ray_query.html>`_, `VK_KHR_ray_tracing_pipeline <https://docs.vulkan.org/refpages/latest/refpages/source/VK_KHR_ray_tracing_pipeline.html>`_ and `VK_EXT_opacity_micromap <https://docs.vulkan.org/refpages/latest/refpages/source/VK_EXT_opacity_micromap.html>`_, Vulkan reference pages. The extensions this chapter's device code uses, and the one it names as an alternative.
* Microsoft, `DirectX Raytracing (DXR) Functional Spec <https://microsoft.github.io/DirectX-Specs/d3d/Raytracing.html>`_. Inline raytracing (``RayQuery``) as the DirectX name for the Vulkan ray query.
* John C. Hart, `Sphere tracing: a geometric method for the antialiased ray tracing of implicit surfaces <https://doi.org/10.1007/s003710050084>`_, The Visual Computer 12(10), 1996, pp. 527-545. Ray marching a distance field.
* Cyril Crassin, Fabrice Neyret, Miguel Sainz, Simon Green and Elmar Eisemann, `Interactive Indirect Illumination Using Voxel Cone Tracing <https://doi.org/10.1111/j.1467-8659.2011.02063.x>`_, Computer Graphics Forum 30(7), Pacific Graphics 2011, pp. 1921-1930. Voxel octrees in place of triangles.
* Daniel Wright, Krzysztof Narkowicz and Patrick Kelly, `Lumen: Real-time Global Illumination in Unreal Engine 5 <https://advances.realtimerendering.com/s2022/SIGGRAPH2022-Advances-Lumen-Wright%20et%20al.pdf>`_, SIGGRAPH 2022, Advances in Real-Time Rendering in Games course. A production engine that traces rays for global illumination and reflections, in software by default and in hardware as an option.
