.. _guide-animation:

Animation and crowds on the GPU
===============================

.. rst-class:: introduction

A figure's pose changes every frame and its mesh does not. The engine keeps the mesh on the device, computes the pose there, and sends the vertex stage a
table of joint matrices to deform the mesh with. A crowd shares one mesh, one rig and one table. Vegetation follows the same plan: the instances stay on the
device and a compute pass chooses the ones in view. The :ref:`glossary <guide-glossary>` defines columns, ray scene and cells. :doc:`frame` has the
order of the whole frame and :doc:`geometry` the passes that draw the figures.

.. figure:: ../images/frame/hero.jpg
   :alt: The finished frame of the showcase hero view.

   ``hero.jpg``: the finished frame of the showcase hero. The figures in it are skinned and drawn through the entries of this chapter.

.. contents:: In this chapter
   :local:
   :depth: 1

.. _guide-animation-overview:

Overview
--------

The passes and draws of this chapter, in the order a frame meets them. A figure that a crowd poses goes through the first three rows
each time ``Crowd.update`` runs, before the frame that draws it. The rest are part of the frame.

.. list-table::
   :header-rows: 1
   :widths: 16 22 24 22 16

   * - Pass
     - Shader
     - Reads
     - Writes
     - Debug target
   * - clip blend
     - ``pose_blend.slang``, ``blend_pose``
     - clip keys, the clips each figure plays, layers, masks
     - translation, rotation and scale of each joint, 3 float4
     - none
   * - joint worlds
     - ``skeleton_world.slang``, ``compose_worlds``
     - the pose, the parent of each joint
     - a 4 by 4 world matrix for each joint
     - none
   * - joint palette
     - ``skeleton_palette.slang``, ``compose_palette``
     - the worlds, each skin's joints and inverse bind matrices
     - the device's palette, 64 bytes a joint
     - none
   * - vegetation cull
     - ``vegetation_cull.slang``, ``cull_rows``
     - a staged set of rows, the view's planes, the layer's disc
     - the rows in view and an indirect draw command
     - none
   * - skinned draw
     - ``_lit_vertex.slang``, ``vertex_skinned*``
     - the palette, each vertex's four joints and weights
     - the G-buffer and the scene colour
     - ``gbuffer.*``, ``scene``
   * - motion
     - ``_lit_motion.slang``, ``vertex_motion_skinned*``
     - the palette now and the palette of the frame before
     - an RGBA16F texture at the render size, the shift in x and y, alpha 1 where drawn
     - ``motion``
   * - particles
     - ``particles.slang``
     - one 64 byte row for each living particle
     - the colour of the frame
     - none

The three skeleton passes run on the device's queue ahead of the frame and are not counted among the frames in flight. The vegetation cull runs in the one compute
pass that opens the frame. The passes with no debug target are read through the pass log (:ref:`below <guide-animation-reading>`).

.. _guide-animation-skinning:

Linear blend skinning
---------------------

A skinned mesh is a set of vertices in a rest pose and a skeleton. The skeleton is a tree of joints, and each joint has a world matrix :math:`W_j` that places it
in the scene. A vertex follows up to four joints, each with a weight :math:`w_{ij}` that sums to 1 over the four. The mesh is posed by moving each vertex
as the weighted joints move it. The matrix a joint applies to a vertex is the joint's motion since the bind pose. It is the joint's world matrix :math:`W_j` after the
inverse bind matrix :math:`B_j = W_j^{\mathrm{bind}\,-1}` has undone the place the joint had at bind time. A vertex at :math:`v` in the rest pose goes to

.. math::

   v' = \Big(\sum_{j} w_{j}\, N^{-1} W_j B_j \Big)\, v = \Big(\sum_{j} w_{j}\, J_j\Big)\, v

where :math:`N` is the world matrix of the node the mesh hangs from. Its inverse cancels the matrix the mesh is drawn with, so :math:`v'` stays in the space the
mesh was modelled in. :math:`J_j = N^{-1} W_j B_j` is the joint matrix, one for each joint of each skin. The table of them is the *palette*. In the bind pose
:math:`W_j = B_j^{-1}`, every :math:`J_j` is the identity and the mesh does not move. The glTF specification defines the same sum
(`glTF 2.0, skins <https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html>`_).

The engine stores matrices as rows: a point is a row and a transform is ``p * M``, so ``world = local * parent`` and the palette entry is
``inverse_bind * world * inverse(mesh_world)``. A shader reads a stored matrix as one that transforms a column vector, so the products in the
shaders read right to left. The example below uses the engine's convention. The vertex stage blends the four matrices first and applies the blend to the vertex.
The blend of the matrices is one 4 by 4 matrix for each vertex. Skinning costs four reads of the palette and a weighted sum of 16 floats, whatever the
number of joints in the skeleton.

.. literalinclude:: examples/animation_skinning.py
   :language: python
   :caption: docs/guide/examples/animation_skinning.py
   :pyobject: skin_vectorised

``skin_loop`` of the same file does that for one vertex and one influence at a time, and the test holds the two to 1e-12. The normal is turned by the cofactor matrix of the upper 3 by 3 block of the blended matrix and normalised, which is the inverse transpose up to a scale, so that a joint scaled unevenly turns a normal as it turns the surface; the sign of the block's determinant keeps the normal of a mirrored joint on the side of its surface.

.. _guide-animation-candy:

Where the blend of matrices fails: the candy wrapper
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The sum of two rotation matrices is not a rotation matrix. A tube twisted about its own axis by :math:`\theta` at one end and not at the other has, halfway along,
a vertex with weights :math:`1-w` and :math:`w` on the two joints. The blended matrix acts on the plane the twist turns in as the complex number
:math:`(1-w) + w\,e^{i\theta}`. Its modulus is

.. math::

   \lvert m\rvert = \sqrt{1 - 2w(1-w)(1-\cos\theta)}, \qquad \lvert m\rvert = \cos(\theta/2) \text{ at } w = \tfrac12

The ring at the middle of the tube shrinks to :math:`\cos(\theta/2)` of its radius, and to a point at a half turn. The surface looks like the paper of a wrapped sweet
twisted shut. A bent elbow loses volume by the same factor, :math:`\cos(\theta/2)` across the joint. ``animation_skinning.py`` measures the bent bar of the example:
the middle ring keeps 0.9659, 0.8660 and 0.7071 of its width at 30, 60 and 90 degrees, which are the cosines of 15, 30 and 45 degrees.

Dual-quaternion skinning blends rigid motions in place of matrices (Kavan, Collins, Zara and O'Sullivan, 2007). A rigid motion :math:`p \mapsto Rp + t` is a pair
of quaternions :math:`\hat q = q_r + \varepsilon\, q_d` with :math:`q_r` the rotation and :math:`q_d = \tfrac12\, t\, q_r`, where :math:`t` is the shift as a quaternion with no real part. The blend is the
weighted sum, divided by the length of its real part so that it is a rigid motion again:

.. math::

   \hat q = \frac{\sum_j w_j\, s_j\, \hat q_j}{\bigl\lVert \sum_j w_j\, s_j\, q_{r,j}\bigr\rVert}, \qquad
   p' = q_r\, p\, q_r^{*} + 2\, q_d\, q_r^{*}

:math:`s_j` is +1 or -1 and flips each real part to the hemisphere of the first, since :math:`q` and :math:`-q` are one rotation and their sum would cancel.

.. literalinclude:: examples/animation_dualquat.py
   :language: python
   :caption: docs/guide/examples/animation_dualquat.py
   :pyobject: blend_dual_quaternions

Run it with ``python docs/guide/examples/animation_dualquat.py``. On the run recorded for this page (NumPy, 2026-12-08) the narrowest ring of a tube of radius 1 m twisted
by 90 degrees is 0.7071 m with linear blending and 1.0000 m with dual quaternions. At 180 degrees it is 0.0000 m and 1.0000 m. A bend of 90 degrees leaves the middle ring
1.4142 m across with linear blending and 2.0000 m with dual quaternions, which is the width it had.

.. figure:: ../images/frame/compare-skinning.jpg
   :alt: A tube at rest, twisted by 180 degrees with linear blend skinning, and twisted by 180 degrees with dual-quaternion skinning.

   ``compare-skinning.jpg``: the tube of ``animation_dualquat.tube()`` at rest, twisted 180 degrees by ``linear_skin`` and by ``dual_quaternion_skin``. Look at the middle
   ring: a point on the left, a full circle on the right.

The engine's vertex stage is linear blend skinning and the palette holds matrices. It has no dual-quaternion path. A rig's joints carry scale (``local_of`` of ``skeleton_world.slang``
composes translation, rotation and scale), and a dual quaternion holds none, so the change would also need a decomposition of each joint matrix.

Source files: ``OpenGLContext/scenegraph/pbrmesh.py`` (``PBRMesh._deformed`` is the NumPy reference, ``surface(skin(morph(base)))``), ``OpenGLContext/passes/webgpuskin.py``.
Tests: ``tests/unit/test_guide_animation.py`` for the two examples, ``tests/unit/test_webgpu_skin.py`` and ``tests/unit/test_gltf_skin.py`` for the engine.

.. _guide-animation-palette:

The joint palette and its compute passes
----------------------------------------

Posing one figure is a few dozen rows of arithmetic. Posing 250 of them one at a time costs 250 times the overhead of a NumPy call. The same arithmetic fits a
compute shader: one thread for each joint of each figure, the same code for every thread. What a crowd asks of the device is described by
``SkeletonCompute`` (``OpenGLContext/character/gpuskeleton.py``): describe the rig's skins and clips once, then each frame hand over the clips being played and the
palette ranges to write, and read nothing back. ``WebGPUSkeleton`` (``character/webgpuskeleton.py``) implements it with three Slang modules, and
``GPUSkeleton`` implements it for desktop OpenGL with GLSL compute shaders of the same names.

The palette is one storage buffer for the device (``SkinPalette`` of ``passes/webgpuskin.py``). A mesh is given a range of it the first time it is posed, and its draws
carry the first joint of the range in the last float of their object block. A range is returned when its mesh is collected, and the next mesh with as many joints
takes it. The buffer starts at 1,024 joints, 64 KiB, and doubles. A figure of 57 joints takes 3,648 bytes of it, and 500 of them take 1.8 MB.

.. _guide-animation-blend:

Blending clips
~~~~~~~~~~~~~~

A figure plays *layers*, in order, and each layer plays *tracks*. A track is a clip, a time and a weight. A layer may be masked to the joints it moves, so that a figure fires
with its arms while it walks. ``pose_blend.slang`` gives each joint of each figure a thread. The thread starts from the rest pose, and for each layer that moves the joint it
samples each track's channel for the joint: the translation, rotation and scale. Each channel is searched for the key segment that holds the time, by binary
search, and read in the interpolation the clip was authored with (step, linear or glTF's cubic spline). Rotations are interpolated by spherical interpolation along the shorter arc
(Shoemake, 1985).

Tracks of one layer combine as a running weighted mean. The track that arrives with weight :math:`w` into a total :math:`W` moves the blend a fraction :math:`w/(W+w)` toward its sample, which for
translation and scale is the weighted mean and for rotation is the weighted mean along the arcs. A layer then replaces the pose it sits on in proportion to its weight:

.. literalinclude:: ../../OpenGLContext/shaders/slang/pose_blend.slang
   :language: hlsl
   :start-at: if (!touched[path]) {
   :end-at: touched[path] = true;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/pose_blend.slang, the tracks of a layer

.. literalinclude:: ../../OpenGLContext/shaders/slang/pose_blend.slang
   :language: hlsl
   :start-at: float strength = layer.w * min(1.0, total[path]);
   :end-at: value[path] += (blended[path] - value[path]) * strength;
   :append: }
   :caption: OpenGLContext/shaders/slang/pose_blend.slang, the layer over the pose below it

``strength`` is the layer's weight times the least of 1 and the weights its tracks gave. A layer whose tracks sum to less than 1 takes the rest from the pose beneath it, so a
clip faded out lets the figure's base layer show through. Additive layers and morph weights are not in the shader. A figure that uses either is blended in NumPy (a clip with morph weights makes ``pack_clips`` of ``gpuskeleton.py`` raise ``Unpackable``).
So is every figure on a device that allows fewer than 10 storage buffers to a stage (``BLEND_BUFFERS``), since the blend binds 10.

.. _guide-animation-world:

The worlds of a hierarchy
~~~~~~~~~~~~~~~~~~~~~~~~~

A joint's world matrix is its local matrix times its parent's world matrix. A CPU composes the joints in order, parents first. A compute shader has no such order between
threads. ``skeleton_world.slang`` gives each joint a thread that multiplies the local matrices from the joint to the root:

.. literalinclude:: ../../OpenGLContext/shaders/slang/skeleton_world.slang
   :language: hlsl
   :start-at: // Walking to the root per joint
   :end-at: world[index] = composed;
   :append: }
   :caption: OpenGLContext/shaders/slang/skeleton_world.slang, compose_worlds

A thread does as many small products as its joint is deep. The alternative, one dispatch for each generation of the tree with a barrier between, would
read the local matrices from a buffer and cost a dispatch for each level. For the rigs the engine meets, 50 joints and 5 or 6 levels deep, the walk is the cheaper
of the two. ``animation_skinning.world_matrices`` does the same walk in NumPy, and its test stores the joints in an order with a child before its parent to show that the walk needs none.

.. _guide-animation-compose:

The palette
~~~~~~~~~~~

``skeleton_palette.slang`` gives a thread to each joint of each skin of each figure. The work is the product of the formula above, with the inverse of the mesh node's world matrix:

.. literalinclude:: ../../OpenGLContext/shaders/slang/skeleton_palette.slang
   :language: hlsl
   :start-at: [shader("compute")]
   :end-at: palette[entry.w + joint] = mul(mul(node_inverse, joint_world), inverse_bind[entry.y + joint]);
   :append: }
   :caption: OpenGLContext/shaders/slang/skeleton_palette.slang, compose_palette

``targets`` has a row for each palette range to write: the figure, where the skin's joints start in the tables, how many it has, and where the range starts in the palette. The
grid is rectangular, as wide as the widest skin, and a thread past the end of its skin returns. The inverse of a world matrix is the inverse of its 3 by 3 block with the shift carried
through, since a world matrix is built from translations, rotations and scales (``affine_inverse``, also in the example module). A joint scaled to nothing has the identity for its inverse.

.. _guide-animation-record:

The Python that records them
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. literalinclude:: ../../OpenGLContext/character/webgpuskeleton.py
   :language: python
   :pyobject: WebGPUSkeleton.run
   :lineno-match:
   :caption: OpenGLContext/character/webgpuskeleton.py, WebGPUSkeleton.run

``run`` writes the pose where the CPU blended it and reserves the world table, writes the two tables that only the host changes (and only when they differ from the last write, ``held``), and
dispatches the blend, if one was described by ``blend``, then the worlds, then the palettes. ``_dispatch`` puts the dispatches of one call in one compute pass of a frame of
their own, submitted with ``counted=False`` so that the host does not wait for the picture before it. The tables are written before the frame runs, so the
palette is on the device before the render frame that reads it. A thread count over 65,535 groups of 64 (4,194,240 threads, 73,583 figures of 57 joints) is refused by ``_fits``, and the
crowd composes on the processor.

Inside ``gpuskeleton.skeleton_batch(mode)``, which a ``Population`` opens round its crowds, the passes of every crowd are recorded into one frame that is submitted when the block ends.
The cost of an update is then one compute pass for all the crowds (:ref:`below <guide-animation-cost>`).

The switches are ``OPENGLCONTEXT_GPU_SKELETON`` (default on: compose worlds and palettes on the device) and ``OPENGLCONTEXT_GPU_BLEND`` (default on: blend the clips there too). Off, the crowd
does the arithmetic in NumPy and writes the palettes with ``SkinPalette.place_block``. The NumPy path is the reference: the tests hold the device's palettes and poses to it within 1e-5 for a 57-joint rig,
a shallow one, masked layers, two clips at unequal weights, and linear and cubic-spline clips.

Source files: ``OpenGLContext/character/gpuskeleton.py``, ``OpenGLContext/character/webgpuskeleton.py``, ``OpenGLContext/passes/webgpuskin.py``, ``OpenGLContext/shaders/slang/pose_blend.slang``,
``skeleton_world.slang``, ``skeleton_palette.slang``, ``_skeleton.slang``. Tests: ``tests/unit/test_webgpu_skeleton.py`` (palettes against NumPy, submissions outside the frames in flight),
``tests/unit/test_webgpu_skin.py`` (the palette's ranges), ``tests/unit/test_character_gpu_skinning.py`` (the GL path). Debug: :ref:`below <guide-animation-reading>`.

.. _guide-animation-vertex:

Skinned vertices in the lit shader
----------------------------------

A skinned vertex has two more attributes than a plain one: the four joint indices, held as floats since a float names a small integer exactly, and the four weights.
They are a vertex buffer of 32 bytes a vertex at locations 7 and 8 (``SKIN_LAYOUT``). The vertex entries ``vertex_skinned``, ``vertex_skinned_instanced`` and ``vertex_skinned_pick`` of ``pbr_lit.slang``
pose the vertex first and then run the stage that a plain mesh runs:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_vertex.slang
   :language: hlsl
   :start-at: float4x4 skin_of(
   :end-before: [shader("vertex")]
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_vertex.slang, skin_of and pose_of

The draw's first joint is in ``scope.w``, one more than the joint's index. 0 there is a mesh that has no pose yet, which is drawn in its rest pose. The tangent is turned by the upper 3 by 3 block itself.
The shadow maps pose a caster by its own entries, ``shadow_skinned_vertex`` and ``shadow_skinned_instanced_vertex`` of ``_lit_shadows.slang``, so a figure casts the shadow of its pose.

.. _guide-animation-motion:

The palette of the frame before
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The temporal resolve (:doc:`temporal`) moves its history by the camera's motion, which is wrong for a surface that moves by itself. The motion pass draws the shapes that moved into a texture. The vertex
entries ``vertex_motion_skinned`` and ``vertex_motion_skinned_instanced`` pose each vertex twice: by the palette now, and by the palette as the last frame drawn over time left it, with the transform that figure had.

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_motion.slang
   :language: hlsl
   :start-at: float3 previous_pose(
   :end-at: return input.position;
   :append: }
   :caption: OpenGLContext/shaders/slang/_lit_motion.slang, previous_pose

``MotionBuffers`` (``passes/webgpumotion.py``) holds the copy of the palette. A buffer copy on the device makes it at the end of each frame drawn over time (``keep``). Where the palette's ranges were
given out or back, or its buffer was made again, since that copy, the copy holds other figures' joints, so ``prepare`` copies the present palette and the figures show the motion of their transform alone for that frame.

Which draws are drawn is decided by a *pose stamp*. ``ShapeHistory.step`` compares each shape's world transform and its stamp with those of the frame before. For a mesh that the CPU poses the stamp is
its ``skin_version``, which changes only when the pose does. For a mesh a compute pass poses the CPU cannot tell, so ``pose_stamp`` of ``WebGPUPass`` answers the frame's number and the figure is drawn into the motion
texture in every frame. A crowd paused at one pose is therefore drawn with a shift of zero, which the example below shows.

.. figure:: ../images/frame/motion.jpg
   :alt: The motion target of a frame in which a box slides to the right.

   ``motion.jpg``: the ``motion`` target of a frame in which one shape, a box, moves on its own. A shape that moved is drawn with its shift in x and y, in normalised
   device coordinates, and alpha 1; everything else is carried by the camera and is blank. A figure of a crowd is drawn into the same target with the shift of
   each of its vertices, so a walking crowd shows as the outlines of the figures.

Source files: ``OpenGLContext/passes/webgpumotion.py``, ``OpenGLContext/shaders/slang/_lit_motion.slang``, ``_lit_vertex.slang``, ``_lit_shadows.slang``. Tests: ``tests/unit/test_webgpu_motion.py``, ``tests/unit/test_motion_history.py``,
``tests/unit/test_webgpu_skin.py``, ``tests/unit/test_vulkan_settled_with_crowds.py``. Debug: the ``motion`` target.

.. _guide-animation-crowds:

Crowds kept as columns
----------------------

Figures that draw alike (the same mesh, the same material, the same winding) are one instanced draw. Its records are one row for each figure: the model-view and normal matrices, then the
material half of the object block with the figure's first joint in its last float. The vertex stage reads its figure's record by the instance index, and that record names the palette range
that poses the figure. A thousand figures are then one draw call and one table of records.

The records of a figure change only when the figure moves, a pose changes or the camera moves. A frame that asks each of 1,000 figures for its matrix, its state and its joint does the same thousand
asks to arrive at what it had the frame before. ``CrowdRows`` of ``passes/webgpucrowd.py`` keeps the answers as arrays, one ``CrowdGroup`` for each set of shapes that draw alike. A group holds the world matrices of
its paths, the material half of each record, each figure's first joint, its palette range and the box its shadow is culled by.

.. literalinclude:: ../../OpenGLContext/passes/webgpupass.py
   :language: python
   :pyobject: WebGPUPass.crowds_from_columns
   :lineno-match:
   :caption: OpenGLContext/passes/webgpupass.py, WebGPUPass.crowds_from_columns

``rows.select`` finds a table made from these shapes, node for node, and under the same *stamp*: the device, the palette's ranges and generation, the winding, ``OPENGLCONTEXT_INSTANCE_MIN`` and whether a light has a scope,
together with the generation of every shape's state. Where any of them differs, the frame makes the groups again from the shapes (``crowd_batches``) and records them as a new table (``record_crowds``). Where the table matches, ``place`` reads
each path's matrix from the cache holder it was made from and returns whether any moved. ``pose`` stacks the poses that changed and writes them to the palette as one block (``SkinPalette.place_block``), and
``blocks`` makes the records as arrays. A frame drawn from columns makes 5 or 6 Python and C calls for each figure however the figures are posed, in place of the asks of a draw of its own. ``tests/unit/test_webgpu_crowd_rows.py`` holds it to 8 and 9.

.. literalinclude:: ../../OpenGLContext/passes/webgpucrowd.py
   :language: python
   :pyobject: CrowdGroup.blocks
   :lineno-match:
   :caption: OpenGLContext/passes/webgpucrowd.py, CrowdGroup.blocks

The records of a group that nothing moved are answered as they were. The group is not kept where a figure's tail is its own (a light with a scope), a texture of its material is generated, or its figures are posed by both a compute pass
and the processor. A frame with picking, a LocalFog, ClipPlanes, zones, a capture or the wireframe draws every shape as a draw of its own, which is ``crowds_allowed``.

**Shadow casters.** A group that casts shadows makes one ``_CasterBatch`` for the shadow maps: the mesh, the worlds, each figure's first joint and its box as arrays, and one instanced draw in each map.
The box is that of the posed mesh, the joints' reach carried by the pose (``posed_corners_stack``), found for the figures whose pose moved in one product. For figures a compute pass poses, the CPU's copy of
the joint matrices is refreshed every ``Crowd.BOUNDS_INTERVAL`` = 6 updates, which bounds the boxes and the shadow maps' keys, so the maps of such figures follow the pose at that interval.

**The ray scene.** Skinned figures are not in the ray scene. The functions that gather its meshes leave out a draw that has a skin (``rays_meet``), since the vertex stage poses a vertex inside the draw and keeps no buffer of posed positions that a
ray structure could be built from. Traced shadows, reflections and bounce light therefore pass through them: they cast shadow maps instead, and
an emissive skinned shape makes no lights, a skinned shape is not reflected by traced rays, and it occludes nothing in the traced occlusion. The screen-space passes see what is on screen. ``plans/RT-REALTIME-PARITY.md`` lists skinned characters in
the ray scene, refitted as they move, as open.

.. literalinclude:: ../../OpenGLContext/passes/devicerayscene.py
   :language: python
   :pyobject: rays_meet
   :lineno-match:
   :caption: OpenGLContext/passes/devicerayscene.py, rays_meet

**What a figure's motion is.** ``CrowdGroup.movers`` gives the motion pass each figure's token, world and pose stamp, so a crowd is drawn into the motion texture as one instanced draw.

Source files: ``OpenGLContext/passes/webgpucrowd.py``, ``OpenGLContext/passes/webgpupass.py`` (``crowd_batches``, ``crowd_batch``, ``crowds_from_columns``, ``record_crowds``, ``crowd_group_draw``),
``OpenGLContext/character/crowd.py``. Tests: ``tests/unit/test_webgpu_crowd_rows.py``, ``tests/unit/test_vulkan_settled_with_crowds.py``, ``tests/unit/test_character_crowd.py``. The user documentation is :ref:`characters-crowds`
and the paragraph on crowd columns in the Skinned meshes section of :doc:`../renderapi`.

.. _guide-animation-vegetation:

Culling and levels of detail for vegetation
-------------------------------------------

A forest is hundreds of thousands of instances of a few meshes. The three vegetation nodes (``InstancedMeshLOD`` for trees near the camera, ``InstancedClumps`` for grass clumps and ``InstancedBillboards`` for cards) hold their
instances as rows of six floats: ``x, y, z, yaw, scale, shade``. A row is 24 bytes. The set is uploaded once, when it is staged, as a storage buffer. Each draw of the node first runs a compute pass that
keeps the rows in view, and then draws what it kept from an indirect command.

.. _guide-animation-cull:

The cull
~~~~~~~~

A row's box reaches ``reach`` sideways of its base point, ``rise`` above it and ``drop`` below it, each times the row's scale. The pass has room for eight planes and is given the six of the view as ``(n, d)`` with ``dot(n, p) + d >= 0``
inside, and the layer's *disc*: a centre in the ground plane and a radius. A box is outside a plane when its corner furthest in front of the plane is still behind it. That corner's distance is the distance of the centre plus
the box's *support* along the normal (Assarsson and Moeller, 2000):

.. math::

   d_{\max} = n\cdot c + d + \lvert n\rvert\cdot h, \qquad \text{outside if } d_{\max} < 0

:math:`c` is the box's centre and :math:`h` its half extents, so :math:`\lvert n\rvert\cdot h` is the largest :math:`n\cdot(p-c)` for a point of the box. Testing the eight corners gives the same answer with eight dot products
in place of one.

.. literalinclude:: ../../OpenGLContext/shaders/slang/vegetation_cull.slang
   :language: hlsl
   :start-at: [shader("compute")]
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/vegetation_cull.slang, cull_rows

A thread tests one row: first against the disc, then against each plane. A row that survives takes the next place in the output with an atomic add on the command's instance count (``command[1]``), adds one to the
count of each further part's command, and copies its six floats to that place. The output is *compacted*, with no gaps, so the draw reads exactly ``count`` rows. The order of the output is whatever order the
threads reach the counter. A draw is depth tested and alpha cut, so the order does not show.

An *indirect draw command* is five 32-bit words: the vertex or index count, the instance count, and three words that stay zero (``COMMAND_BYTES`` = 20). The CPU writes the vertex count of each part and a zero instance count before the pass
(``_Rows.cull`` writes ``fresh`` to the slot's command), and the compute pass fills in the instance count. The draw is issued from the command by ``draw_indirect`` and the CPU never learns how many instances it draws.

.. literalinclude:: examples/animation_cull.py
   :language: python
   :caption: docs/guide/examples/animation_cull.py
   :pyobject: cull_vectorised

Run it with ``python docs/guide/examples/animation_cull.py``. The recorded run (NumPy, seed 5, 2026-12-08) stages 100,000 rows over a square 2 km across, which is 1,563 groups of 64 threads.
The eye is 2 m above the middle of the square with a 70 degree view, 16:9, and a far plane at 600 m. A box reaches 3 m sideways and 12 m up. The pass keeps 11,636 rows, 11.6 per cent.
A disc of 150 m centred 100 m ahead of the eye keeps 1,241. The loop over eight corners keeps the same rows as the plane test on each of the first 2,000. The planes are those of
``Frustum.fromViewingMatrix`` to the rounding of its single-precision matrix.

.. figure:: ../images/frame/animation-cull-map.jpg
   :alt: A top-down map of 100,000 instances with the ones the cull keeps drawn in a second colour inside the view's wedge.

   ``animation-cull-map.jpg``: the rows of ``animation_cull.rows()`` seen from above, with the rows ``cull_vectorised`` keeps drawn over the others. Look at the wedge of the view and
   at the rows just outside its edges that the box keeps.

.. _guide-animation-lod:

Levels of detail
~~~~~~~~~~~~~~~~

A tree has a mesh near the camera and a card (an *impostor*) far from it. The staged near set is chosen by the node on the CPU as the camera moves (``InstancedMeshLOD.staged``). The hand-off between a mesh and
its card is made per pixel. Between ``LOD_NEAR`` = 38 m and ``LOD_FAR`` = 52 m the mesh dithers out and the card dithers in on the complementary pixels:

.. literalinclude:: ../../OpenGLContext/shaders/slang/vegetation.slang
   :language: hlsl
   :start-at: float lod = smoothstep(veg.levels.y, veg.levels.z, length(input.eye));
   :end-at: if (lod > dither(input.clip)) discard;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/vegetation.slang, mesh_albedo

``dither`` is the R2 low-discrepancy sequence evaluated at the pixel (Roberts, 2018): ``frac(0.7548776662 x + 0.5698402909 y)``. The two constants are 1/g and 1/g squared for the plastic number g.
The card keeps the pixels where ``lod >= dither`` and the mesh keeps the pixels where ``lod <= dither``, so every pixel is drawn by exactly one of the two and neither level blends with the other. Both write depth, so
the cross-fade needs no sorting. The pixel is counted from the lower left of the target as ``gl_FragCoord`` is, which keeps the pattern that of the GL shaders. :ref:`lod-cells` and :doc:`../lod` cover the engine's other levels of detail.

**Shadows.** Only the near meshes cast. Their shadow draws run the same cull against the layer's disc and no planes (``planes = None if shadow``), since a light's frustum is not the camera's.

.. _guide-animation-nodes:

Where the cull runs in the frame
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. literalinclude:: ../../OpenGLContext/passes/webgpupass.py
   :language: python
   :pyobject: WebGPUPass.compute_nodes
   :lineno-match:
   :caption: OpenGLContext/passes/webgpupass.py, WebGPUPass.compute_nodes

Every node draw that has compute work contributes a function. They all run in one compute pass that precedes every render pass of the frame, the draws of the shadow maps included. ``record_node`` calls each one: a node whose function raises is logged once and left out of the scene. A node that is drawn in several
places in a frame (each part of the frame, each shadow map) has a visible buffer and a command of its own for each (``_Rows.slot``), since one draw's rows are not another's. The slots are used again by the next frame. The
visible buffer is made 1.5 times the size of the set (``HEADROOM``), so a set that grows by a scatter does not make a new buffer each time. A node whose ``cull`` is False draws its whole set from the staged buffer with no pass.

**Switches.** ``OPENGLCONTEXT_GPU_CULL`` (default on) belongs to the GL layers: off, or on a driver without compute shaders and indirect draws, the processor chooses clusters of rows and uploads them
(``scenegraph/vegetation/gpucull.py``, ``viewcull.py``). The device pass always culls on the device and does not read it. ``OPENGLCONTEXT_INSTANCE_CLUSTER_CULL`` (default off) is also a GL switch. It makes the flat pass's
frustum filter sort 256 or more records by Morton code, group them in clusters of 64 and test each cluster's padded box before its members (``passes/flateffects.py``, ``passes/instancing.py``). It saves CPU time on the GL passes and
leaves the drawn set unchanged. ``WebGPUPass`` does not call that filter, and the option has no effect on ``api='vulkan'``.

Source files: ``OpenGLContext/passes/webgpuvegetation.py``, ``OpenGLContext/passes/webgpunodes.py`` (``NodeFrame.frustum_planes``), ``OpenGLContext/shaders/slang/vegetation_cull.slang``, ``vegetation.slang``;
the GL layers are ``OpenGLContext/scenegraph/vegetation/``. Tests: ``tests/unit/test_webgpu_vegetation.py``, ``tests/unit/test_vegetation_cull_gl.py``, ``tests/unit/test_guide_animation.py``. The user documentation is
:doc:`../vegetation`. Rays: the near trees of an ``InstancedMeshLOD`` are in the ray scene as proxy meshes (:ref:`vegetation-rays`), and ground cover and impostors are not.

.. _guide-animation-particles:

Particles
---------

``ParticleEmitter`` and X3D's ``ParticleSystem`` simulate on the CPU, in NumPy (``scenegraph/particlesim.py``): the emitter, the physics models and the colour ramps step the pool as arrays. The device draws the result.
Each frame the living particles are rows of 16 floats, 64 bytes, in a vertex buffer that the first draw of the frame writes (``ParticleDrawer.upload``), and one instanced draw shows them. Its instance is a quad
strip of four vertices for a sprite or a quad, a line along the particle's velocity, or a quad of a point's pixels, since WebGPU has no point size. ``particle_vertex`` of ``particles.slang`` sizes the quad by the particle's life, turns
it, and mixes the start and end colour by the same life. A texture of frames picks its frame by the particle's own frame number. An additive or alpha-blended system is depth tested and writes no depth, and it is ordered
with the blended shapes, farthest first. An opaque system writes depth.

The cost of a system is the step of its pool on the CPU, the upload of 64 bytes for each living particle and one draw. ``maxParticles`` bounds the pool (default 500, and the settings page allows up to 20,000). A system of 20,000
particles uploads 1.28 MB a frame. The simulation is not on the device.

Source files: ``OpenGLContext/passes/webgpuparticles.py``, ``OpenGLContext/shaders/slang/particles.slang``, ``OpenGLContext/scenegraph/particles.py``. Tests: ``tests/unit/test_webgpu_particles.py``,
``tests/unit/test_particles.py``. The user documentation is ``docs/particles.rst``.

.. _guide-animation-cost:

What the passes cost
--------------------

Each render or compute pass costs the thread about 45 microseconds to record whatever it draws: its barriers, its attachments and its bind groups (:doc:`../vulkan`, *The passes of a frame*). The showcase's frame was
41 passes in the CPU table of ``plans/rust-engine.md`` (Radeon 8060S through Mesa, section of 2026-12-08), which is 1.8 ms of thread time to record. A compute pass that held one figure's pose would cost 45 microseconds,
and 250 figures would cost 11 ms before any of them did arithmetic. That is the reason the skeleton passes are few and wide. One pass holds the dispatches of a whole crowd, one thread for each joint of
each figure, and a group of 64 threads covers a little more than one figure of 57 joints. 500 figures of 57 joints are 28,500 threads, 446 groups. The GPU does the work of 500 poses as wide dispatches, and the host records one pass.

The example below counts the passes of one ``crowd.update``: 6 figures and 24 figures both record one compute pass (``webgpuskeleton._dispatch``), whatever the number of clips and layers, since all of the blend,
worlds and palette dispatches share it. On the run recorded for this page (llvmpipe, 64 by 64, 8 frames, 2026-12-08) each crowd is one instanced draw, of 6 and of 24 instances. The example sets ``OPENGLCONTEXT_STORED_FIGURES=0``: a context holds skinned figures in the static store by default and draws them as one run (:ref:`vulkan-static-store`), which has no instanced groups to count.

The vegetation cull works the same way: one compute pass for every node's cull in the frame, a dispatch for each set drawn, one thread for each row. The cull makes the CPU's work per set independent of the number of rows. The
rows are written to the device once, when staged.

The costs that remain on the CPU are the columns of a crowd (5 or 6 calls for each figure), the blend where it cannot be on the device (additive layers and morph weights), the choice of the near set of trees as the camera moves, and the particle step.
``docs/characters.rst`` records a crowd's animation with 57-bone rigs, about four thousand skinned vertices and 23 clips each. It takes 0.8 ms for 100 figures, 1.3 ms for 250 and 2.4 ms for 500,
on an RTX 3060 Ti rendering offscreen (the page gives no date or API; the benchmark is ``tests/helpers/_crowd_perf_harness.py``). The showcase's
hero frame draws 54 skinned figures as 101 single draws and 5 crowd groups (``plans/rust-engine.md``, Radeon 8060S, 2026-12-08), and a figure that is not in a group costs a draw of its own.

.. list-table::
   :header-rows: 1
   :widths: 30 20 50

   * - Quantity
     - Value
     - Source
   * - recording one pass
     - about 45 microseconds
     - ``docs/vulkan.rst``, *The passes of a frame*; ``plans/rust-engine.md``, 41 passes in the showcase
   * - palette of a 57-joint figure
     - 3,648 bytes
     - 57 joints times 64 bytes (``MATRIX_BYTES``)
   * - the deformed vertices of a 4,000-vertex figure, if the CPU skinned it
     - 160,000 bytes
     - 4,000 vertices times 40 bytes of position, normal and tangent
   * - threads of 500 figures of 57 joints
     - 28,500, 446 groups
     - joints times figures, 64 threads a group
   * - figures one dispatch holds
     - 73,583 of 57 joints
     - 65,535 groups times 64 threads (``MAX_GROUPS``)
   * - an indirect draw command
     - 20 bytes
     - five 32-bit words (``COMMAND_BYTES``)
   * - one vegetation row
     - 24 bytes
     - six floats
   * - one particle row
     - 64 bytes
     - ``INSTANCE_FLOATS`` = 16

.. _guide-animation-alternatives:

Alternatives
------------

.. list-table::
   :header-rows: 1
   :widths: 22 24 24 14 16

   * - Technique
     - What it gives
     - Where it breaks
     - Cost
     - In the engine
   * - CPU skinning
     - the posed vertices on the host, which anything can read: a ray structure, a collider
     - every deformed position, normal and tangent crosses the bus for every figure every frame
     - the bytes of the mesh a figure
     - yes, ``skin_on_gpu`` false and ``PBRMesh._deformed``, which is the reference; ``OPENGLCONTEXT_GPU_SKINNING=0`` selects it on GL, and the device pass reads the mesh's attribute and not the variable
   * - vertex-shader skinning, palette in a storage buffer
     - the mesh stays on the device and the palette is the only upload; any size up to the buffer's
     - the posed vertices exist only inside the draw, so nothing else can read them
     - four matrix reads for each vertex
     - yes, ``SkinPalette``, on ``api='vulkan'`` and ``api='webgpu'``
   * - vertex-shader skinning, palette in a texture buffer
     - the same, read by texel fetches, four for a matrix
     - needs a texture unit: the palette takes unit 30, and a driver without one keeps the deform on the CPU
     - the same
     - yes, ``JointPalette`` (RGBA32F, four texels a matrix, 8,192 joints to start) on GL
   * - palette in a uniform buffer
     - a table read as constants, with no storage binding
     - a uniform block's guaranteed minimum is 16 KiB, which is 256 matrices
     - the same
     - no
   * - dual-quaternion skinning (Kavan et al. 2007)
     - volume kept in twists and bends, 8 floats for a joint in place of 16
     - joints with scale or shear, and the normalisation in the vertex stage
     - a little more arithmetic a vertex
     - no, :ref:`above <guide-animation-candy>`
   * - morph targets
     - a mesh deformed by stored vertex offsets, for faces and corrective shapes
     - the offsets of every target are stored, and every vertex of every weighted target is touched
     - targets times vertices
     - yes, in NumPy on the CPU; the device pass uploads the mesh again when ``deform_version`` changes, and ``pose_blend.slang`` leaves morph weights out
   * - animation baked to vertex textures
     - a crowd with no skeleton arithmetic: the vertex stage reads a position from a texture of vertex by frame
     - memory of vertices times frames times 12 bytes for a clip, which is 1.44 MB for 4,000 vertices and 30 frames; no blends but a cross-fade of two samples; no attachments
     - one texture read for each vertex
     - no
   * - skinned instancing (Dudash 2008)
     - one draw for a crowd of figures that differ in pose
     - a figure's palette range must be given to the instance
     - an instance record
     - yes, the records of :ref:`the crowd <guide-animation-crowds>`
   * - compute skinning into a buffer, then an ordinary draw
     - posed vertices that a ray structure, a collider or several passes can all read
     - one more write and read of every vertex
     - bytes of the mesh a figure
     - no; this is the step that skinned figures in the ray scene wait for
   * - GPU-driven culling with indirect draws (Haar and Aaltonen 2015)
     - the instance set chosen on the device with no CPU work for each instance
     - one command for each part, and the CPU cannot know a count
     - a thread for each instance
     - yes, vegetation
   * - mesh shaders with task-stage culling
     - cull and amplify by meshlet, before any vertex is read
     - needs the extension (``VK_EXT_mesh_shader``) and a mesh cut into meshlets
     - a task and mesh dispatch
     - no
   * - CPU culling by clusters
     - a cheaper filter where compute is absent
     - the CPU walks every cluster each time the view moves
     - the CPU's work per cluster
     - yes, on GL: ``CulledRows`` and ``OPENGLCONTEXT_INSTANCE_CLUSTER_CULL``
   * - a hard swap between levels of detail, or an alpha cross-fade
     - one level per instance, or a smooth change
     - a visible pop, or sorting and overdraw of two levels
     - none, or both levels drawn
     - no; the engine dithers (:ref:`above <guide-animation-lod>`)

The engine skins in the vertex stage on both APIs: the palette is a storage buffer on the device and a texture buffer on GL, and each has the same three compute passes (GLSL on GL, Slang on the device).
The row the engine lacks for figures in the ray scene is compute skinning into a buffer. A far figure is a lighter level of the same figure (``CharacterModel.add_level``), which a crowd batches into a group of its own,
where a baked texture would leave the joints out.

.. _guide-animation-reading:

How to see what these passes do
-------------------------------

The skeleton passes are not debug targets: they write buffers. ``OpenGLContext.debug.passlog.PassLog.attach(context.windowsystem.device)`` logs every pass of every frame the device begins, the skeleton's
among them since each begins a frame of its own. ``animation_crowd.py`` does that around one ``crowd.update`` and prints ``webgpuskeleton._dispatch``. The ``motion`` target, read with ``webgpudebug.read(context, 'motion')``, holds
the shift and an alpha of 1 where the motion pass drew. ``webgpudebug.names(context)`` lists what the last frame left:

.. literalinclude:: examples/animation_crowd.py
   :language: python
   :caption: docs/guide/examples/animation_crowd.py
   :pyobject: draw_crowd

Run it with ``python docs/guide/examples/animation_crowd.py``, from a checkout of the repository since the rig is the one of ``tests/unit/_character_assets.py``. On the run recorded for this page (lavapipe, 64 by 64, 8 frames,
``temporalAA='taa'``, 2026-12-08) it prints, for a crowd of 6 and of 24 figures, one compute pass of ``webgpuskeleton._dispatch`` and one instanced draw of 6 and of 24 instances. The targets of the last frame are ``motion``, ``temporal.history``
and ``output``. With the clips playing the motion pass draws 806 pixels with a largest shift of 0.0053 of the view (in normalised device coordinates, 2 means the whole view). With the clips paused it draws 831 pixels with a shift of 1e-7, which is
rounding. A figure a compute pass poses is drawn in the motion texture in every frame. The test (``tests/unit/test_guide_animation.py``) holds the shift above 1e-4 playing and below 1e-5 paused.

Set ``OPENGLCONTEXT_GPU_SKELETON=0`` and the script reports 0 compute passes: the crowd composes in NumPy and writes the palettes with ``place_block``. ``OPENGLCONTEXT_GPU_BLEND=0`` leaves the pass count at 1, since the
world and palette dispatches still run on the device and the blend is the only thing moved to NumPy.

.. _guide-animation-try:

Try it
------

* ``python docs/guide/examples/animation_skinning.py``, then call ``bend`` with 120 and 180 degrees and read the ring width. It is ``cos(angle / 2)`` of the rest width, 0.5 at 120 degrees and 0 at 180.
* ``python docs/guide/examples/animation_dualquat.py``, then print ``ring_radii(linear_skin(points, weight, twist_rotation(math.pi / 2)))`` for the whole profile. The radius falls from 1 at the ends to 0.7071 at the middle ring.
* ``python docs/guide/examples/animation_cull.py``, then change the field of view in ``main`` to 40 and to 110 degrees, and the yaw of ``look_matrix`` to 1 radian, and read the share kept (11.6 per cent at 70 degrees and no yaw).
* ``python docs/guide/examples/animation_crowd.py --figures 12``, then read the compute passes for 12 and 48 figures. Run it with ``OPENGLCONTEXT_GPU_SKELETON=0``, which reports no compute pass, and with ``OPENGLCONTEXT_GPU_BLEND=0``.
* In a Python session, read ``webgpu_pass(context).skin_palette().used`` after ``animation_crowd.draw_crowd`` has drawn 6 figures inside your own ``scene_context``: it is 12, the 2 joints of each bar.

References
----------

* Khronos Group, `glTF 2.0 Specification <https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html>`_, section on skins. The joints, inverse bind matrices and weights the engine reads.
* Kavan, Collins, Zara and O'Sullivan, `Skinning with Dual Quaternions <https://users.cs.utah.edu/~ladislav/kavan07skinning/kavan07skinning.html>`_, ACM SIGGRAPH Symposium on Interactive 3D
  Graphics and Games (I3D) 2007, pp. 39-46. The blend of rigid motions that keeps volume where the blend of matrices does not.
* Jacobson, Deng, Kavan and Lewis, `Skinning: Real-time Shape Deformation <https://skinning.org/>`_, SIGGRAPH 2014 course. Direct, automatic and example-based skinning methods and their artefacts.
* Lewis, Cordner and Fong, *Pose Space Deformation: A Unified Approach to Shape Interpolation and Skeleton-Driven Deformation*, SIGGRAPH 2000, pp. 165-172, doi:10.1145/344779.344862.
  The example-based correction of skinning's artefacts.
* Shoemake, `Animating Rotation with Quaternion Curves <https://doi.org/10.1145/325165.325242>`_, SIGGRAPH 1985 (Computer Graphics 19(3), pp. 245-254). Spherical interpolation, which the clip blend applies to rotations.
* Dudash, `Animated Crowd Rendering <https://developer.nvidia.com/gpugems/gpugems3/part-i-geometry/chapter-2-animated-crowd-rendering>`_, in Nguyen (ed.), *GPU Gems 3*, Addison-Wesley, 2008, chapter 2, pp. 39-52. Instanced crowds of figures
  skinned from a table of joint matrices.
* Haar and Aaltonen, `GPU-Driven Rendering Pipelines <https://advances.realtimerendering.com/s2015/index.html>`_, SIGGRAPH 2015, Advances in Real-Time Rendering in Games course. Culling and drawing from compute passes,
  with the crowds of Assassin's Creed Unity as the motivation.
* Assarsson and Möller, *Optimized View Frustum Culling Algorithms for Bounding Boxes*, Journal of Graphics Tools 5(1), 2000, pp. 9-22, doi:10.1080/10867651.2000.10487517. The plane-box test of the cull.
* Kubisch, `Introduction to Turing Mesh Shaders <https://developer.nvidia.com/blog/introduction-turing-mesh-shaders>`_, NVIDIA Developer Blog, 2018. Task and mesh stages, the alternative to a cull by compute and an indirect draw.
* Roberts, `The Unreasonable Effectiveness of Quasirandom Sequences <https://extremelearning.com.au/unreasonable-effectiveness-of-quasirandom-sequences/>`_, 2018. The R2 sequence the dither is made of.
