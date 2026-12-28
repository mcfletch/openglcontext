.. _guide-geometry:

Geometry and visibility
=======================

.. rst-class:: introduction

The scene reaches the screen in four steps. The pass turns the scenegraph into a list of draws, writes the depth of the opaque surfaces,
shades each visible pixel once while it writes the G-buffer, and records the motion of the shapes that moved. The
:ref:`glossary <guide-glossary>` defines static store, mesh plan and cell.

The sections follow the order of a frame in ``DevicePass.draw_frame``:

1. :ref:`From scene to draws <guide-geometry-draws>`: ``prepare`` walks the scene and makes the list of draws.
2. :ref:`The depth prepass <guide-geometry-prepass>`: ``encode_prepass`` writes the depth of the opaque surfaces.
3. :ref:`The lit pass and the G-buffer <guide-geometry-gbuffer>`: ``encode_lit_gbuffer`` shades and writes six attachments.
4. :ref:`Motion vectors <guide-geometry-motion>`: ``encode_motion`` draws the shapes that moved on their own.
5. :ref:`Alternatives <guide-geometry-alternatives>`: forward, deferred, visibility buffers and GPU-driven rendering.

Figures are captures of the engine's own targets at one camera of the showcase hero (see :doc:`performance` for the debug targets).

.. figure:: ../images/frame/hero.jpg
   :alt: The finished frame of the showcase hero, which the targets of this chapter are cut from.

   The finished frame (``hero.jpg``). Every picture of this chapter is a target of this frame.

.. _guide-geometry-draws:

From scene to draws
-------------------

The problem
~~~~~~~~~~~

A frame is a list of draw calls. Each call names a mesh, a material and a place, and the GPU turns it into fragments. Two costs scale
with the list. The CPU pays for each draw it makes, and for each shape it visits to find out whether the shape needs one. The GPU pays
for each triangle it transforms and for each fragment it shades.

The CPU cost is the larger one for a world of many small shapes. The plan ``plans/rust-engine.md`` measured about 25 microseconds of
Python for each shape in each view in the device pass (2026-12-06). At 10,000 shapes that is 250 ms in one view, before the GPU
has seen a triangle. The structures below exist to bring that number down. They keep the work of a shape that stands still out of the
frame, make the work of many shapes with array operations, and make fewer, larger draws.

How the engine does it
~~~~~~~~~~~~~~~~~~~~~~

``DevicePass.prepare`` (``OpenGLContext/passes/device/devicepass.py``) makes the plan of a frame, a ``Planned``. It does five things in order.

1. It walks the scene (``framescene.SceneWalk.walked``) and gets a ``Walked``: the shapes, lights, backgrounds, fogs and LOD nodes, each
   with its path. The walk is kept while the scene's structure does not change.
2. It chooses the level of each LOD node for the frame's cameras (``level_walk``) and walks again where a choice changed.
3. For each part of the frame, ``_prepare_part`` calls ``shape_draws``, which turns every shape into a ``Draw`` or into an entry of the
   static store.
4. It splits the draws into opaque, glass and blended lists, collapses the opaque ones into instanced draws, and adds the store's runs.
5. It orders the lists into the colour passes of the frame (``plan_steps``) and plans the shadow maps, the motion and the fog.

A ``Draw`` is one thing to record. The fields that matter for this chapter are in the table.

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - Field
     - Holds
   * - ``mesh``, ``resources``, ``mapping``
     - The vertex and index buffers, the material's textures, and the ``Mapping`` block of texture transforms and extension factors.
   * - ``block``
     - The object block (``OBJECT_BYTES``, 208 bytes): the model-view matrix, the normal matrix, and five vectors of material factors and scope.
   * - ``cull``, ``front_face``
     - The face culling and the winding, turned where the shape's transform mirrors it.
   * - ``group_key``
     - What two shapes share when one instanced draw can draw both: mesh, textures, mapping, culling and winding. None for a shape that draws alone.
   * - ``instanced``, ``instances``, ``first_instance``, ``instance_blocks``
     - A draw of many instances: their count, where their records start in the frame's table, and the bytes of those records.
   * - ``parts``
     - For a multi-draw, an ``(n, 5)`` array of indirect records: index count, instance count, first index, base vertex, first instance.
   * - ``run_key``, ``cutout``, ``dynamic``
     - For a run of the static store: what its shapes share, whether they are alpha-masked, and whether they moved lately.
   * - ``discards``
     - Whether a fragment may be discarded: an alpha-masked material, a fill that is not filled, or a clip plane. The prepass and the motion pass
       run the lit fragment stage only for such a draw.
   * - ``prepassed``
     - Whether the frame's depth prepass drew the draw.
   * - ``motion_token``, ``movers``
     - What stands for the shape's path from frame to frame, and for an instanced draw the shapes it stands for.

``shape_draws`` is the loop over the frame's shapes, so it asks as little of each as it can. A shape that the static store holds is asked
once (``store.find``) and then not again while the store's entry is current. A view whose shapes, hidden set and scene generation match
the last view's is answered from the kept walk (``Settled``), and a frame that changed a few shapes keeps the entries of the rest
(``Settled.patched``). The build of a shape's ``Static`` (its mesh, material and maps) is paced over frames so a world that arrives does
not stop the frame it arrives in; :ref:`vulkan-build-pace` gives the budgets.

The static store and the mesh pool
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An opaque, unposed shape with a static mesh looks the same in every view but for where it is seen from. The store keeps such a shape as a
column in NumPy arrays: its place in the world, the material half of its object block, its range on a shared page of vertices and indices
and its bounding sphere. The shape then costs no Python object per frame. ``StaticStore.runs`` makes the matrices, instance records and
indirect records of a whole view from the columns.

The meshes live in pages (``meshpools.py``). A page is one vertex buffer, one buffer of second vertex data (tangents and a second
coordinate set) and one index buffer that many meshes share.

.. literalinclude:: ../../OpenGLContext/passes/device/meshpools.py
   :language: python
   :start-at: VERTEX_PAGE, INDEX_PAGE
   :end-at: VERTEX_PAGE, INDEX_PAGE
   :lineno-match:
   :caption: OpenGLContext/passes/device/meshpools.py, the size of a page

A page holds 262,144 vertices of 12 floats (12 MiB), the same vertices of 44 bytes of extras (11 MiB) and 786,432 indices (3 MiB). A mesh
too large for a page draws from buffers of its own. Meshes on one page that bind the same maps are drawn by one call,
``draw_indexed_indirect_many``, on a device that makes multi-draws.

A shape may be held where ``storable`` is true:

.. literalinclude:: ../../OpenGLContext/passes/device/storedstage.py
   :language: python
   :pyobject: DeviceStored.storable
   :lineno-match:
   :caption: OpenGLContext/passes/device/storedstage.py, DeviceStored.storable

A shape that blends, is glass or scatters light, mirrors, is skinned, waves, is a billboard card, or stands for placements (an
``InstancedShape``) is drawn by the per-shape path. ``DeviceStored.stores`` also turns the store off for a view that has a picking
event, a wireframe or point shading, a light scope, a state of its own, or ``instancing`` off.

The key that groups the store's shapes into runs is the page, the maps, the mapping, the extras, the culling, the winding and whether the
material is masked. ``StaticStore.runs_numpy`` makes a view's runs:

.. literalinclude:: ../../OpenGLContext/passes/device/staticstore.py
   :language: python
   :pyobject: StaticStore.runs_numpy
   :lineno-match:
   :caption: OpenGLContext/passes/device/staticstore.py, StaticStore.runs_numpy

The function does four jobs over arrays. It culls by bounding sphere against the frustum (the next subsection). It sorts the survivors by
distance along the view axis, nearest first, so that a pass without a prepass lets the depth test reject what stands behind. It makes
one 208-byte instance record for each survivor from its world matrix and its tail. It splits the records into runs by key and writes
the indirect records of each run. The native loop (``native/render_core``, the Rust crate ``opengl_render_core``) makes the same
arrays with the interpreter lock released, and ``OPENGLCONTEXT_NATIVE=off`` selects the NumPy version above. ``tests/unit/backends/test_render_core.py``
holds the two to the same answer.

A held shape that moves is written into its column, and the store keeps it apart from the shapes that stand still for
``staticstore.REST_FRAMES`` (120) frames after its last move. :ref:`vulkan-static-store` describes the rules and the route from a
``Transform`` field to the column.

Instancing and collapse
~~~~~~~~~~~~~~~~~~~~~~~

Shapes that the store does not hold can still share a draw. ``DeviceShapes.collapse`` groups the opaque draws whose ``group_key`` matches
and whose winding is the same once placed. A group of four or more (``OPENGLCONTEXT_INSTANCE_MIN``, 4 by default) becomes one instanced
draw whose records hold each member's matrices and material factors. A shape of placements (an ``InstancedShape`` or
``EXT_mesh_gpu_instancing``) is a group of its own at any count. ``OPENGLCONTEXT_INSTANCING=0``, or the ``instancing`` field, turns the
step off. The instance records of a frame are limited to the device's storage binding size, and a group past the limit stays single draws.

What is left after grouping goes through ``pooled_runs``: draws of pooled meshes on one page with the same maps are made one multi-draw:

.. literalinclude:: ../../OpenGLContext/passes/device/shapestage.py
   :language: python
   :pyobject: DeviceShapes.pooled_draw
   :lineno-match:
   :caption: OpenGLContext/passes/device/shapestage.py, DeviceShapes.pooled_draw

Sixty-four boxes of one size and one material, drawn on a software device, make one draw with instancing and sixty-four without
(``python docs/guide/examples/geometry_gbuffer.py --counts``, lavapipe, 2026-12-08; ``tests/unit/tooling/test_guide_geometry.py`` holds the numbers).
The grouping is by content: ``framescene.content_key`` names a geometry by ``instanceContentKey()`` where it answers one and by a digest
of its arrays otherwise, so shapes with equal arrays share one mesh.

Mesh plans and the native recorder
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Recording a draw means setting a pipeline, binding a group, binding vertex and index buffers and calling draw. For a draw whose static
has not changed, the first four are the same every frame. The pass makes them once as a ``MeshPlan`` (a ``RunPlan`` for a run of the
store) and keeps it with the bind groups:

.. literalinclude:: ../../OpenGLContext/passes/device/drawpipelines.py
   :language: python
   :pyobject: DevicePipelines.run_plan
   :lineno-match:
   :caption: OpenGLContext/passes/device/drawpipelines.py, DevicePipelines.run_plan

The key of a plan includes the state of the pass (``PassState``, ``passes/device/passstates.py``): whether the pass is the prepass, the lit pass with the G-buffer, the motion
pass or a mirror's sight, among others. A draw has one plan for each kind of pass that draws it, and the pipeline of that pass is built
once. ``DevicePipelines.encode`` (``passes/device/drawpipelines.py``) then adds one record of offsets and draw arguments for each draw to a list and calls
``encoder.draw_meshes`` or ``encoder.draw_runs`` once (or ``draw_mesh_rows`` and ``draw_run_rows``, which take the records as rows of integers). A device with the native recorder (``record_mesh_rows`` and ``record_run_rows`` in
``native/render_core/src/record.rs``) records the list into the command buffer in one call and skips the binds the draw before made. A
device without it binds each draw itself, and the picture is the same (``tests/unit/backends/vulkan/test_vulkan_mesh_plans.py``).

Measured on the Radeon 8060S, town walk at 3840 by 2160 from 1920 by 1080, all ray options, 2026-12-06 (``plans/rust-engine.md``):

.. list-table::
   :header-rows: 1
   :widths: 60 20 20

   * - Step
     - Frames a second
     - CPU median, ms
   * - Python recording
     - 28.3
     - 26.7
   * - native view loop and recorder
     - 28.5
     - 25.1
   * - table of textures for the maps of stored shapes
     - 32.9
     - 21.0
   * - fixed ray block, store in mirror views, frustum culling, nearest first
     - 36
     - 19.7

The table of textures (``maptables.py``) makes the maps of stored shapes a row of a storage buffer, so shapes that differ only in
their textures are one run. ``OPENGLCONTEXT_MAP_TABLE=0`` binds each material's textures instead.

CPU frustum culling and cells
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The store culls its shapes on the CPU. ``frustum_planes`` makes the six world-space planes of the view, each moved out by 0.25 units so
that a pixel of jitter does not drop a shape at the edge:

.. literalinclude:: ../../OpenGLContext/passes/device/staticstore.py
   :language: python
   :pyobject: frustum_planes
   :lineno-match:
   :caption: OpenGLContext/passes/device/staticstore.py, frustum_planes

A shape is left out when its bounding sphere is wholly outside one plane: the centre is farther behind the plane than the sphere's radius
scaled by the largest axis of the world matrix. The test costs one matrix product over all columns. Shapes that are not in the store are
drawn and clipped by the GPU, so culling covers the static scenery that makes up most of a large world.

Culling cannot draw a distant block coarser than a near one, and a city built as one mesh for each material is all in or all out. The
cells of ``OpenGLContext.scenegraph.cells.CellLevels`` split such geometry by square of ground and by level of detail
(:ref:`lod-cells`). Each cell is a few shapes, so the store culls cells with the view, and a ``ScreenCoverageLOD`` over each cell's levels
makes ``level_walk`` choose the level from the cell's size on screen. A frame that changes one level's choice patches the kept walk and
leaves the other entries as they were.

Mirror views
~~~~~~~~~~~~

A mirror is drawn by planning the scene again through the mirror's camera into a tile of an atlas (``DeviceMirrors.plan_views``,
``encode_mirror_view``). The shapes of the first view are asked of the store once and their entries serve the mirror views of the frame.
Where rays are traced, a mirror view writes the depth of its store runs first and shades them in a pass that holds the depth read-only,
the same shape as the main view's prepass below. :doc:`reflections` describes the atlas and the planner.

Why it is done this way
~~~~~~~~~~~~~~~~~~~~~~~

Python cost for each shape and each view decides the design. For 400 shapes in 8 runs the native loop takes 57 microseconds and the NumPy
loop 157 (``plans/rust-engine.md``, machine not recorded), where 25 microseconds a shape would take 10 ms. The mesh pool lets many
meshes share one set of bindings, so a run of them is one call. Plans and the recorder remove the Python per draw from a frame in which
nothing changed. The table above shows what each step bought on one machine and one walk; a scene with fewer, larger shapes gains
less from them.

.. _guide-geometry-prepass:

The depth prepass
-----------------

The problem
~~~~~~~~~~~

A fragment shader that evaluates a material and a hundred lights is the most expensive thing a frame runs. If surfaces are drawn in
the order the scene lists them, a later surface may cover an earlier one, and the work done for the covered fragments is lost. The
average number of times a pixel is shaded is the depth complexity of the frame as drawn.

A depth prepass draws all the opaque surfaces first with the cheapest shader that gives their depth, then draws them again and shades
a fragment only where its depth equals the depth the prepass left. Each visible pixel is shaded once. Write ``N`` for the triangles,
``A`` for the pixels, ``d`` for the average fragments per pixel without the prepass, and ``c_v``, ``c_z`` and ``c_f`` for the cost of a
vertex, a depth-only fragment and a shaded fragment. Without a prepass the cost is

.. math::

   T_\text{plain} = N c_v + A\,d\,c_f

and with one it is

.. math::

   T_\text{prepass} = 2 N c_v + A\,d\,c_z + A\,c_f .

The prepass wins when ``A (d - 1) c_f`` is greater than ``N c_v + A d c_z``: when covered work is large against the second pass over the
vertices. A scene of large, cheap-to-draw surfaces and an expensive fragment shader is the favourable case.

The example ``docs/guide/examples/geometry_overdraw.py`` counts the shaded fragments of 40 overlapping rectangles at distinct depths on a
128 by 128 grid. The rectangles cover 12,816 pixels.

.. literalinclude:: examples/geometry_overdraw.py
   :language: python
   :pyobject: counts
   :caption: docs/guide/examples/geometry_overdraw.py, counts

.. list-table::
   :header-rows: 1
   :widths: 56 22 22

   * - Case
     - Fragments shaded
     - For each covered pixel
   * - prepass, then shade where the depth is equal
     - 12,816
     - 1.00
   * - no prepass, drawn nearest first
     - 12,816
     - 1.00
   * - no prepass, drawn in the order given
     - 29,576
     - 2.31
   * - no prepass, drawn farthest first
     - 88,472
     - 6.90
   * - depth test after the fragment stage
     - 88,472
     - 6.90

Run it: ``python docs/guide/examples/geometry_overdraw.py``. A prepass gives the nearest-first count whatever the draw order. A scene
that cannot be sorted, such as a town of merged meshes, gets that count only from a prepass. The last two rows are equal because a
farthest-first order passes every depth test, and a test after the fragment stage rejects nothing before shading.

How the engine does it
~~~~~~~~~~~~~~~~~~~~~~

``draw_frame`` calls ``prepasses`` once for the frame:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :pyobject: DevicePass.prepasses
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass.prepasses

The prepass runs where all four conditions hold:

- the frame traces its shadows (``shadowing.method='rays'`` on, default off, on a device with ray queries, with ``shadows`` on), or a screen-space
  option wants the G-buffer and ``drawing.depthPrepass`` is on (on for ``api='vulkan'`` unless the definition or ``OPENGLCONTEXT_DEPTH_PREPASS`` says
  otherwise);
- the frame has one view that is not a part of a layer stack or a split window;
- at least one opaque lit mesh is in ``gbuffer_draws``;
- the device can render to the six G-buffer formats, has seven colour attachments and reads depth texel by texel
  (``gbuffertargets.lit_unsupported_reason``).

With the depth in place the lit pass shades each visible pixel once and writes the G-buffer as it shades. ``encode_prepass`` writes the
depth and bins the lights against it. In a frame that traces its shadows it then runs the shadow mask (and the sampled shadows' selection
where lights are sampled) over that depth, once for each visible pixel, before any surface is shaded:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :pyobject: DevicePass.encode_prepass
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass.encode_prepass

The first ``begin_pass`` has no colour attachment, so the prepass writes depth alone. Its inputs are the opaque ``mesh`` draws
of the plan (store runs, instanced groups and single draws, skinned figures included); its output is ``depth``, the frame's depth
target, which is the target the ``scene-depth`` debug name reads. The depth format is ``DEPTH24``, which Vulkan maps to ``D32_SFLOAT``
(``backends/vulkan/formats.py``), a 32-bit float with 0 at the near plane and 1 at the far plane. The depth state of the prepass pipelines
is ``write=True`` with ``LESS``.

.. figure:: ../images/frame/scene-depth.jpg
   :alt: The depth of the hero frame drawn as a blue to white ramp, near surfaces dark blue.

   ``scene-depth.jpg``: the depth the prepass wrote and the lit pass tested against. The ramp spans the 1st to the 99th percentile of the
   frame's depth, so the colours show order and not distance. Distant surfaces cover little of the ramp, since the depth is a hyperbola in distance.

A depth-only pipeline has a vertex stage and no fragment stage where the draw cannot discard (``Draw.discards`` is False): its shapes' materials
are not alpha-masked, their fills are filled and no clip plane reaches them. An instanced group discards where any of its shapes does. A draw that
may discard runs a fragment entry that evaluates the material with the lights skipped, so that it discards where the lit draw discards:

.. literalinclude:: ../../OpenGLContext/passes/device/drawpipelines.py
   :language: python
   :pyobject: describe
   :start-at: if state.depth_only and lit:
   :end-before: elif state.primed and traits.prepassed and lit:
   :lineno-match:
   :caption: OpenGLContext/passes/device/drawpipelines.py, describe (the depth-only state)

.. literalinclude:: ../../OpenGLContext/shaders/slang/pbr_lit.slang
   :language: hlsl
   :start-at: // The depth prepass's fragment for a draw that discards
   :end-before: GBufferOutput gbuffer_output()
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/pbr_lit.slang, the cut-out entries

``fragment_depth_cutout`` and its instanced twin run ``shade`` and write no colour. A masked leaf card thus writes depth only where its texture's
alpha passes the cut-off, in the prepass and in the lit pass alike.

The two passes must agree on which surface shows where two are at the same depth. The prepass keeps the first drawn (``LESS``). The lit
pass tests ``LESS_EQUAL``, which keeps the last drawn, so ``_over_prepass`` reverses the order of the prepassed draws, and a multi-draw
keeps a second list of its indirect records in reverse (``parts_back_at``):

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :pyobject: _over_prepass
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, _over_prepass

The vertex stages of the prepass and the lit pass compute the position from the same expression. ``invariant: position`` in the header of
``pbr_lit.slang`` asks the compiler to keep the result identical, so a surface has the same depth in both passes. A pass that
differed in the last bit would reject the fragments it should keep.

Why it is done this way
~~~~~~~~~~~~~~~~~~~~~~~

The lit pass is the largest pass of the frame. Measured on the Radeon 8060S through Mesa 25.2, hero path with the global illumination off, at
3840 by 2160 from 1920 by 1080 (``plans/VULKAN-GPU-TIME.md``, 2026-12-08), the lit pass takes 6.4 ms of 30.2 ms, and the prepass takes
0.5 ms. In the same plan a lit pass that wrote depth, with a fragment stage that can discard, ran 3.87 million fragment invocations for
a frame of 2.07 million pixels, and the same pass with the depth held read-only ran 1.95 million. The pass took 13.8 ms before the
change and 6.4 ms after. The time followed the invocations.

The engine therefore holds three rules for the lit pass after a prepass. It tests ``LESS_EQUAL`` against the prepass depth. It writes no
depth (``depth_read_only=True``); the plan attributes the extra invocations to the pass that wrote depth. It draws the prepassed
surfaces in a pass of their own, with the draws ahead of the last of them in the pass before and the rest after:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :pyobject: DevicePass.encode_step
   :start-at: if lit:
   :end-at: before, after = draws, []
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass.encode_step (the split around the lit pass)

The pass before it draws the sky and the surfaces that are not prepassed (a layer node, a wireframe), and may write depth. The sky
is drawn with the depth test always passing and no depth write, so the lit surfaces that follow are drawn over it.

The prepass is not free. It draws every opaque triangle a second time, which costs the vertex stage again and the memory traffic of
the depth writes, and a draw that may discard also runs a fragment stage in it. The engine ties it to traced shadows because the
shadow mask needs the depth first; a frame without traced shadows draws its opaque surfaces once, in order, and keeps the
store's nearest-first sort as its only defence against overdraw.

Source, tests, debugging
~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :widths: 20 80

   * - Python
     - ``OpenGLContext/passes/device/devicepass.py``: ``prepasses``, ``encode_prepass``, ``_over_prepass``, the depth-only branch of ``pipeline``.
   * - Slang
     - ``OpenGLContext/shaders/slang/pbr_lit.slang``: ``fragment_depth_cutout``, ``fragment_instanced_depth_cutout``; a draw that cannot discard draws with the vertex entry only.
   * - Tests
     - ``tests/unit/backends/vulkan/test_vulkan_lit_depth.py`` (the lit pass holds the depth read-only), ``tests/unit/backends/vulkan/test_vulkan_mirror_depth.py`` (the same in mirror views),
       ``tests/unit/passes/test_frame_debug_targets.py`` (the targets and the pass log), ``tests/unit/tooling/test_guide_geometry.py`` (the pass order of the example).
   * - Debug
     - ``OPENGLCONTEXT_DEBUG_TARGETS=1`` with ``quality.temporalAA`` on keeps ``scene-depth``. ``PassLog.attach(device)`` lists the passes: the
       prepass is the first pass with a depth attachment and no colour.
   * - Switches
     - ``shadowing.method='rays'`` (``OPENGLCONTEXT_SHADOW_METHOD``, off) and ``shadows`` (on).

The depth is a hyperbola in distance
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The prepass stores depth after the perspective divide. For a point ``d`` metres in front of the camera, with near plane ``n`` and far
plane ``f``, the stored value is

.. math::

   z(d) = \frac{f\,(d - n)}{(f - n)\,d}, \qquad d(z) = \frac{f\,n}{f - z\,(f - n)} .

A pass that rebuilds a position from the depth applies :math:`d(z)`.
Because :math:`z` changes as :math:`1/d`, a float32 near 1 has steps of :math:`2^{-24}`, and the metres between steps grow with the square of
the distance. ``docs/guide/examples/geometry_depth.py`` measures them for the default planes, 0.3 m and 50,000 m:

.. literalinclude:: examples/geometry_depth.py
   :language: python
   :pyobject: metres_per_step
   :caption: docs/guide/examples/geometry_depth.py, metres_per_step

.. list-table::
   :header-rows: 1
   :widths: 22 26 26 26

   * - Distance, m
     - float32, m
     - 24-bit fixed, m
     - reversed float32, m
   * - 1
     - 2.0e-7
     - 2.0e-7
     - 9.9e-8
   * - 10
     - 2.0e-5
     - 2.0e-5
     - 6.2e-7
   * - 100
     - 0.0020
     - 0.0020
     - 7.8e-6
   * - 1,000
     - 0.20
     - 0.20
     - 9.7e-5
   * - 10,000
     - 19.9
     - 19.9
     - 6.1e-4

Two surfaces closer than the step may store the same depth and z-fight. The device pass draws the standard range with a float depth, which
gives the same steps as a 24-bit integer past half the range: a float adds mantissa bits only where the value is small, and the
standard range puts most distances near 1. A reversed range (1 at the near plane, 0 at the far plane) puts the large distances near 0
where a float has the most steps. The engine does not reverse the range. A frame whose shapes all have bounds draws with a trimmed
far plane (``TRIMMED_DEPTH``), so the numbers of a real frame differ from the table; the example
shows the shape of the loss. A scene that puts two surfaces 10 cm apart at 1 km needs a nearer far plane or a farther near plane (``ViewPlatform.setClipping``).

Run it: ``python docs/guide/examples/geometry_depth.py``. A test holds the formula to the engine's own projection matrix
(``test_the_formula_is_the_depth_the_engines_projection_gives``).

.. figure:: ../images/frame/hiz.pyramid.jpg
   :alt: The first level of the nearest-depth pyramid of the hero frame, at half the frame's size.

   ``hiz.pyramid.jpg``: the nearest depth of each 2 by 2 block of ``scene-depth``, the first level of the pyramid the reflection trace reads
   (``hiz.slang``). It is built from the prepass depth and used by :doc:`reflections`; the engine does not use it to cull draws.

.. _guide-geometry-gbuffer:

The lit pass and the G-buffer
-----------------------------

The problem
~~~~~~~~~~~

The screen-space passes (ambient occlusion, reflections, bounce light) and the traced ones need, for every pixel, the surface it
shows: the normal, the roughness, how metallic it is, what base colour it has, and how much ambient light it already holds. A buffer that
holds this per pixel is a G-buffer, named for the geometry buffer of deferred shading. Deering and colleagues (1988) described hardware
that rasterised triangles first and shaded them afterward; see the references.

The engine does not light from the G-buffer. It writes the G-buffer as a by-product of the lit pass so that later passes can correct
the lit colour: ambient occlusion removes a share of the ambient light, a reflection replaces a share of the specular light. A pass that
corrects light needs those terms stored apart from the lit sum, so two of the attachments hold light.

The layout
~~~~~~~~~~

``gbuffertargets.py`` holds six attachments of 32 bytes a sample in all, the number of bytes a device guarantees for colour attachments:

.. literalinclude:: ../../OpenGLContext/passes/device/gbuffertargets.py
   :language: python
   :start-at: FORMATS = (
   :end-at: BYTES_PER_SAMPLE = 32
   :lineno-match:
   :caption: OpenGLContext/passes/device/gbuffertargets.py, the formats

.. list-table::
   :header-rows: 1
   :widths: 8 18 18 56

   * - Index
     - Debug name
     - Format
     - Holds
   * - 0
     - ``gbuffer.diffuse``
     - RGBA8
     - Diffuse colour: the base colour less the metal share, ``albedo * (1 - metallic)``.
   * - 1
     - ``gbuffer.normal``
     - RG16F
     - View-space shading normal, octahedral, two components in -1 to 1.
   * - 2
     - ``gbuffer.surface``
     - RGBA8
     - Roughness, metallic, surface class over 255, base colour luminance.
   * - 3
     - ``gbuffer.ambient-diffuse``
     - RGBA16F
     - The image-based diffuse light the surface reflects, times the exposure, before occlusion.
   * - 4
     - ``gbuffer.ambient-specular``
     - RGBA16F
     - The image-based specular light, times the exposure, before occlusion.
   * - 5
     - ``gbuffer.specular-weight``
     - RGBA8
     - What the specular lobe multiplies the radiance arriving along the reflection by: the BRDF's split-sum weight.

The attachments are the render size of the frame (the scene target's size, half the output at ``quality.renderScale=0.5``). At 1920 by 1080 the six
attachments take 66 MB a frame (2,073,600 samples of 32 bytes), beside 16.6 MB for the frame's RGBA16F colour. A pixel no opaque lit draw
owns keeps surface class 0, because the attachments are cleared to zero as the pass begins.

.. figure:: ../images/frame/gbuffer.diffuse.jpg
   :alt: The diffuse colour attachment of the hero frame: flat base colours with no light on them.

   ``gbuffer.diffuse.jpg``: the base colour less the metal share. Metal surfaces are black here because their colour is in the specular lobe.

.. figure:: ../images/frame/gbuffer.surface.jpg
   :alt: The surface attachment of the hero frame, red for roughness, green for metal and blue for the surface class.

   ``gbuffer.surface.jpg``: red is roughness, green is metallic, blue is the surface class divided by 8. Class 1 is a lit surface, class 5 a mirror.
   Black is no surface.

.. figure:: ../images/frame/gbuffer.ambient-diffuse.jpg
   :alt: The diffuse image-based light each surface reflects.

   ``gbuffer.ambient-diffuse.jpg``: the light an occlusion pass would darken. Compare it with ``gbuffer.diffuse.jpg``: this one is light and
   that one is colour.

.. figure:: ../images/frame/gbuffer.ambient-specular.jpg
   :alt: The specular image-based light each surface reflects.

   ``gbuffer.ambient-specular.jpg``: the specular light of the environment before reflections replace it. Smooth surfaces show a sharper image of the environment.

.. figure:: ../images/frame/gbuffer.specular-weight.jpg
   :alt: The reflection weight of each surface.

   ``gbuffer.specular-weight.jpg``: the weight a traced or screen-space reflection is added with. Dielectrics are dark at the centre of a view and
   brighten toward grazing angles; metals are bright everywhere.

Octahedral normals
~~~~~~~~~~~~~~~~~~

A unit normal has three components that are not independent, so storing three wastes a channel and, in 8 bits each, wastes precision.
Octahedral coding stores two numbers. The vector is scaled until :math:`|x| + |y| + |z| = 1`, which lays it on the surface of an octahedron.
The upper half (:math:`z \ge 0`) is projected onto the square :math:`[-1, 1]^2` by dropping :math:`z`. The lower half is folded outward into the
corners:

.. math::

   p = \frac{n}{|n_x| + |n_y| + |n_z|}, \qquad
   e = \begin{cases}
       (p_x, p_y) & p_z \ge 0 \\
       \big((1 - |p_y|)\,\operatorname{sgn} p_x,\; (1 - |p_x|)\,\operatorname{sgn} p_y\big) & p_z < 0
   \end{cases}

Decoding sets :math:`v = (e_x, e_y, 1 - |e_x| - |e_y|)`, applies the same fold where :math:`v_z < 0`, and normalises. The shader
holds it in 14 lines:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_octahedral.slang
   :language: hlsl
   :start-at: float2 octahedral_fold
   :end-before: #endif
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_octahedral.slang

The NumPy reference is ``OpenGLContext/passes/normalcoding.py``, and the example ``docs/guide/examples/geometry_octahedral.py`` writes the
same arithmetic again for a page and measures the angular error of each storage format over 100,000 random directions (seed 0):

.. list-table::
   :header-rows: 1
   :widths: 36 14 25 25

   * - Format
     - Bytes
     - Mean error, degrees
     - Largest error, degrees
   * - octahedral in RG16F (the engine's)
     - 4
     - 0.015
     - 0.059
   * - octahedral in RG16_SNORM
     - 4
     - 0.0013
     - 0.0036
   * - x, y, z in RGB8
     - 3
     - 0.17
     - 0.38

The engine uses RG16F. RG16_SNORM has a tenth of its mean error in the same 4 bytes, and ``normalcoding.through_snorm16`` models it. The codes are read texel by texel only, with
``Load`` and a nearest filter: a linear filter across a fold gives codes that belong to neither normal. A code of (0, 0) decodes to the
normal facing the eye, which is also what an empty texel holds, so the normal picture needs the surface class to tell them apart
(``debugtargets.picture`` reads ``gbuffer.surface`` for that).

Run it: ``python docs/guide/examples/geometry_octahedral.py``.

.. figure:: ../images/frame/gbuffer.normal.jpg
   :alt: The view-space shading normals of the hero frame as red, green and blue.

   ``gbuffer.normal.jpg``: the decoded view-space normal. Red is +x (right), green is +y (up), blue is +z (toward the eye). Black is no
   surface. A surface with a normal map shows the map's detail, since the attachment holds the shading normal and not the triangle's.

The lit pass writes the G-buffer as it shades
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The fragment entries ``fragment_lit_gbuffer`` and ``fragment_instanced_lit_gbuffer`` of ``pbr_lit.slang`` return seven values: the lit
colour and the six attachments. ``shade`` evaluates the surface once and leaves the G-buffer terms in module variables, which the entry
copies out:

.. literalinclude:: ../../OpenGLContext/shaders/slang/pbr_lit.slang
   :language: hlsl
   :start-at: LitGBufferOutput lit_gbuffer_output
   :end-before: // The depth prepass's fragment for a draw that discards
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/pbr_lit.slang, the entries of the lit pass

``shade`` sets the terms near its end:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_shade.slang
   :language: hlsl
   :start-at: g_colour = albedo * (1.0 - metallic) * occlusion
   :end-at: g_weight = ibl_weight;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_shade.slang, the G-buffer terms

The normal and the roughness are those of the reflection lobe. They equal the surface's normal and roughness unless a clearcoat layer is
present, where the shader blends the two layers' by the share each reflects, so that a traced reflection of a coated surface follows the
coat. The surface class is 5 where the surface is a mirror (``mirror_slot > 0``) and 1 for every other lit surface.

``encode_lit_gbuffer`` records the pass:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :pyobject: DevicePass.encode_lit_gbuffer
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass.encode_lit_gbuffer

The pass has 7 colour attachments (the frame's colour and the six), the prepass's depth read-only, and six extra clears to zero. The frame's
colour is not cleared: the sky and the draws ahead of the last prepassed surface are already in it. ``self._lit_gbuffer`` selects the
fragment entries and the extra formats when ``pipeline`` builds the pipelines for the pass. With traced reflections, the constant
``TRACED_TERMS`` makes a surface lit by no environment also write its reflection weight, because what a traced ray meets there is
reflected without one.

The separate G-buffer pass
~~~~~~~~~~~~~~~~~~~~~~~~~~

A frame without a prepass has a G-buffer where an option needs one: ``occlusion.method``, ``reflections.method='screen'`` or
``gi.method='screen'``, or a traced version of the three. The colour passes of such a frame cannot write it, because the layer nodes, text, lines
and particles share the colour pass and their pipelines have one colour attachment. ``encode_gbuffer`` draws the opaque lit draws again
after the colour passes into the attachments alone:

.. literalinclude:: ../../OpenGLContext/passes/device/screenstage.py
   :language: python
   :pyobject: DeviceScreen.encode_gbuffer
   :lineno-match:
   :caption: OpenGLContext/passes/device/screenstage.py, DeviceScreen.encode_gbuffer

The pass reads the depth the colour passes left, held read-only, and tests ``EQUAL``. The entries ``fragment_gbuffer`` run ``shade`` with
the pipeline constant ``GBUFFER_ONLY`` set, which skips the lights. Several surfaces may have the same depth, so the draws go in reverse
order: the last in this pass is the first the colour pass drew, the one it shows. A frame that did draw a prepass skips the meshes here, since
the lit pass wrote them, and draws only the layer nodes.

The layer nodes are the terrain and the vegetation meshes and clumps. They draw with shaders of their own and write what
``_layer_gbuffer.slang`` holds through the ``*_gbuffer`` fragment entries of ``terrain.slang`` and ``vegetation.slang``: class 1, the
normal, roughness 0.9, no metal, and the ambient light times the exposure. Vegetation cards write nothing. The nodes' own G-buffer entries
are selected by ``NodeDraw.gbuffer``.

Run ``python docs/guide/examples/geometry_gbuffer.py`` and ``... --no-rays`` to see both arrangements in the pass log. With rays the frame has
a pass with a depth attachment and no colour, then a pass with six extra colours. Without them the first pass is the shadow map, the colour
pass has none, and a pass with five extra colours follows it (the colour attachment of that pass is ``gbuffer.diffuse``).

Why it is done this way
~~~~~~~~~~~~~~~~~~~~~~~

The prepass path writes the G-buffer from values the lit fragment already holds (the albedo, the normal and the ambient terms), so six more
stores and one octahedral encode are the added work. The separate pass costs a second pass over the geometry, and it still shades the
material without lights to find the same numbers. The plan measured the lit pass at 6.4 ms with the G-buffer included, so the stores are
inside that figure and not separately measured.

The attachments hold light and weights, and not the material's full parameters, because the passes that read them need only those.
An occlusion pass that finds the diffuse light occluded by a factor takes :math:`(1 - \text{factor})` of ``gbuffer.ambient-diffuse`` out of the colour. That is exact for
the sum the lit pass makes, so the lit pass runs once and needs no occlusion texture before it.

Source, tests, debugging
~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :widths: 20 80

   * - Python
     - ``passes/device/gbuffertargets.py`` (formats, entries, depth state, ``GBufferTextures``), ``passes/device/devicepass.py`` (``encode_lit_gbuffer``),
       ``passes/device/screenstage.py`` (``encode_gbuffer``, ``gbuffer_for``), ``passes/normalcoding.py`` (the NumPy codes).
   * - Slang
     - ``shaders/slang/pbr_lit.slang`` (the entries), ``_lit_shade.slang`` (the terms), ``_octahedral.slang``, ``_layer_gbuffer.slang``,
       ``_gbuffer_view.slang`` (how later passes read it).
   * - Tests
     - ``tests/unit/backends/webgpu/test_webgpu_gbuffer.py``, ``tests/unit/passes/test_layer_gbuffer.py``, ``tests/unit/passes/test_normal_coding.py``,
       ``tests/unit/backends/vulkan/test_vulkan_lit_depth.py``, ``tests/unit/tooling/test_guide_geometry.py``.
   * - Debug
     - ``debugtargets.read(context, 'gbuffer.normal')`` and ``debugtargets.picture``; the pass log shows the lit pass's six extra colours.
   * - Switches
     - ``occlusion.method``, ``reflections.method='screen'``, ``gi.method='screen'``, ``reflections.method='rays'``, ``occlusion.method='rays'``, ``gi.method='rays'``.

.. _guide-geometry-motion:

Motion vectors
--------------

The problem
~~~~~~~~~~~

The temporal resolve blends each frame into a history. For each pixel it must find where that pixel's surface point was in the frame
before. When only the camera moves, the answer follows from the pixel's depth: rebuild the point in world space, apply the previous
camera's matrices, and project. When the surface moves too, the history is somewhere else, and a resolve that uses the camera alone blends the
current pixel with the wrong surface and smears.

The motion vector of a pixel is the shift between the two projections of its surface point. A shape's own motion needs the shape's
transform of the frame before, and a skinned figure needs the pose of the frame before as well.

How the engine does it
~~~~~~~~~~~~~~~~~~~~~~

The motion is a pass of its own, drawn after the colour passes. The G-buffer has no room for it: its six attachments take the 32 bytes a
device guarantees, and a seventh would pass them (36 bytes at RG16F, 40 at the RGBA16F the motion texture uses).

``ShapeHistory`` (``motionbuffers.py``) keeps each shape's world transform and pose from one resolved frame to the next, by a token that
stands for the shape's path, with the camera's model-view and projection of the frame before. ``plan_motion`` asks it which draws
changed. A shape moved when its transform or its pose changed; a shape first seen has not moved. Everything else is carried by the camera.

The pass draws only the draws that moved, against the depth the colour passes left, held read-only and tested for equality:

.. literalinclude:: ../../OpenGLContext/passes/device/motionstage.py
   :language: python
   :pyobject: DeviceMotion.encode_motion
   :lineno-match:
   :caption: OpenGLContext/passes/device/motionstage.py, DeviceMotion.encode_motion

The kinds of draw it takes:

- A draw of one shape is drawn alone, with the model-view it had a frame ago in a table.
- An instanced draw (a crowd, a shape of placements, shapes that draw alike) is drawn whole where any instance moved, with the model-view each
  instance had in ``instance_before``. The instances that stayed put get the shift the camera's move gives them, since each instance's previous model-view uses the previous camera.
- A run of the static store that moved lately (``dynamic``) is drawn with its entries' previous worlds (``stored_motion_draw``).
- A skinned figure is drawn with the joint palette of the frame before, which ``MotionBuffers`` copies at the end of each resolved frame.

An impostor card, water, glass and blended draws are left to the camera. Nothing is drawn, and no pass is recorded, where nothing moved.

The vertex entries ``vertex_motion*`` of ``_lit_motion.slang`` place the vertex by the matrices of the frame before and write the clip position as ``previous``.
The fragment entry runs ``shade`` first, so that it discards where the lit draw does, and then writes the shift:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_motion.slang
   :language: hlsl
   :start-at: float4 motion_shift
   :end-at: }
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_motion.slang, motion_shift

The result is the motion texture: RGBA16F, the size of the depth, cleared to zero. Red and green hold the shift in normalised device
coordinates, **now minus before**, blue is 0, and alpha is 1 where a draw wrote the texel. A texel with alpha 0 means the surface
moved with the camera alone.

The consumer is the temporal resolve. For each pixel it takes the nearest depth of the 3 by 3 neighbourhood, finds the pixel that has it, and reads the motion
there:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_taa.slang
   :language: hlsl
   :start-at: if (taa.clip.w > 0.5) {
   :end-before: float2 uv_previous
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_taa.slang, the use of the motion

Where alpha is 1 the history lies at the negative of the stored shift, and the camera's reprojection (made from ``scene-depth``) is not
used. :doc:`temporal` describes the rest of the resolve, the clipping of the history and the upscaling.

.. figure:: ../images/frame/motion.jpg
   :alt: The motion texture of a frame with a box sliding to the right; hue is the direction of the shift, brightness its length, black is camera motion only.

   ``motion.jpg``: a box sliding over a floor, 0.12 m a frame to the right. Hue is the direction of the shift and brightness its length, full at the longest shift of the frame. Black is a surface that only the camera moves.
   Only the shapes that moved on their own appear.

Running ``python docs/guide/examples/geometry_gbuffer.py`` moves a box 0.15 m a frame and reads ``motion`` back. The 68 texels written (lavapipe,
64 by 64 window, 32 by 32 render size, 2026-12-08) lie on the box, and their mean x shift is negative because the box moves toward -x.
``tests/unit/tooling/test_guide_geometry.py`` holds both facts.

Why it is done this way
~~~~~~~~~~~~~~~~~~~~~~~

Drawing only the shapes that moved keeps the pass small. In the hero path it takes 0.2 ms (``plans/VULKAN-GPU-TIME.md``, 2026-12-08, Radeon
8060S). A texture written for every surface would cost a store for each pixel of a frame in which almost everything stands still, and a
camera move already gives the right answer for those pixels from the depth. The cost the design accepts is a second draw of each moved
shape's geometry and a second evaluation of its material to find the discards. Where the temporal resolve is off, the pass does not exist:
``plan_motion`` runs only for a frame resolved over time.

Source, tests, debugging
~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :widths: 20 80

   * - Python
     - ``passes/device/motionbuffers.py`` (``ShapeHistory``, ``MotionBuffers``, ``MotionTexture``, ``Movers``), ``passes/device/motionstage.py``
       (``plan_motion``, ``encode_motion``, ``stored_motion_draw``, ``instanced_motion_draw``).
   * - Slang
     - ``shaders/slang/_lit_motion.slang``, ``pbr_lit.slang`` (``fragment_motion``, which shades a draw that may discard so as to discard where the
       lit draw does, and ``fragment_motion_shift`` for one that cannot), ``taa_resolve.slang``.
   * - Tests
     - ``tests/unit/backends/webgpu/test_webgpu_motion.py`` (the history, no device), ``tests/unit/backends/webgpu/test_webgpu_motion_frame.py`` (a moving ball on a device),
       ``tests/unit/backends/webgpu/test_webgpu_store_moves.py``, ``tests/unit/tooling/test_guide_geometry.py``.
   * - Debug
     - ``debugtargets.read(context, 'motion')``; the pass log shows ``motionstage.encode_motion``, which draws plans of its own and so names no program.
   * - Switches
     - ``quality.temporalAA`` (``taa`` or ``taau``); the device must render to RGBA16F (``motionbuffers.unsupported_reason``).

.. _guide-geometry-alternatives:

Alternatives and comparison
---------------------------

Forward, forward+ and clustered shading
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In forward shading each fragment evaluates the material and every light that reaches it, in the same shader that draws the surface. A scene
of many lights makes that expensive, and forward+ (Harada, McKee and Yang, 2012) cuts the cost by listing the lights that touch each tile
of the screen in a compute pass, so a fragment loops over its tile's list. Clustered shading (Olsson, Billeter and Assarsson, 2012) divides
the view in depth as well, so a tile that holds both a near wall and a far wall does not list the lights of both for each.

The engine's lit pass is forward with tile lists: the screen is cut in 32 by 32 pixel tiles (``lighttiles.TILE``), a compute pass
(``light_bin.slang``) lists the lights that reach each, and the fragment shader walks the list of its tile. A pixel whose tile lists more
than ``lights.sampleFrom`` (24) lights shades a selection of them. The lists have no depth division. ``plans/VULKAN-GPU-TIME.md`` estimates that binning by the depth range of each tile as well would shorten the
lists to about a third, which would help the passes that walk a whole list (the blended surfaces, the water, the rain: 0.5 and 1.0 ms
in the hero and the bridge). A pixel in the hero view shades the 8 strongest lights that have no ray of their own, 4 chosen among the rest, and the lights with a ray, so the
cost of the lit pass does not follow the length of a list (``plans/VULKAN-GPU-TIME.md``).

Deferred shading
~~~~~~~~~~~~~~~~

Deferred shading draws the geometry once into a wide G-buffer (albedo, normal, material parameters) and lights each pixel from it in a
screen pass. Overdraw costs only the writes. A light costs a pass over the pixels it covers, and so many lights are cheap. The price is
bandwidth, since a fat G-buffer is written and read each frame, and flexibility: transparent surfaces cannot go in it, multisampling
multiplies it, and every material must fit the same few channels. The engine writes a G-buffer, but the pass that lights stays forward.
Transparency, glass, hair cards, clearcoat and sheen all stay in the lit shader, and the G-buffer holds only what the corrections need.

Visibility buffers
~~~~~~~~~~~~~~~~~~

A visibility buffer (Burns and Hunt, 2013) stores a triangle and instance identifier for each pixel in place of material data. A later
pass fetches the triangle's vertices, interpolates its attributes analytically, and shades the pixel. Bandwidth falls to a few bytes a
sample, and a pixel is shaded once by construction. The method needs the mesh data readable from the shader and the textures indexable by a computed number. The engine keeps its meshes in
shared pages and, on a device that indexes textures freely, reads the maps of stored shapes from a table of 2,048 textures
(``maptables.py``). It builds no visibility buffer.

Depth prepass trade-offs
~~~~~~~~~~~~~~~~~~~~~~~~

A prepass pays a second vertex pass and the depth writes. It gains most where the fragment shader is heavy and the scene is hard to sort,
and it gains least where the vertex stage dominates, where the geometry is already sorted nearest first, or where early depth rejection
by tile (a Hi-Z hardware unit) already removes most hidden fragments. The engine's GL pass makes a similar trade and measures it (below);
the device pass tied the prepass to traced shadows, whose mask needs the depth before shading.

MSAA and the width of the G-buffer
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

With 4x multisampling the six attachments take 4 samples of 32 bytes for each pixel: 128 bytes, 265 MB at 1920 by 1080, and the
screen-space passes would read each sample. The device pass creates no multisampled target. It removes the edges' aliasing with the
temporal resolve (:doc:`temporal`), which needs the motion pass of this chapter and nothing from the G-buffer's width. The GL pass has a
multisample window buffer, set by ``multisampleSamples``.

GPU-driven rendering
~~~~~~~~~~~~~~~~~~~~

In a GPU-driven pipeline the GPU decides what to draw. A compute pass culls clusters of triangles against the frustum and, in the version
of Haar and Aaltonen (2015), against the depth pyramid of the frame before. It writes indirect draw records for the survivors, and the CPU
issues one multi-draw. The CPU then pays almost nothing for each shape.

The engine does the second half and part of the first. The multi-draw and the indirect records are used (``draw_indexed_indirect_many``), but the CPU
makes the records, in NumPy or in the native loop, and culls by bounding sphere. The tree and grass layers cull on the GPU
(``vegetation_cull.slang``). The depth pyramid exists (``hiz.pyramid``) and the reflection trace reads it; no pass uses it to cull
draws. The GL pass has a temporal visibility option (``OPENGLCONTEXT_TEMPORAL_VISIBILITY``) that leaves out static shapes the frames before
showed nothing of, using occlusion queries.

The engine's GL passes for the same jobs
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 16 42 42

   * - Job
     - Vulkan and WebGPU
     - GL
   * - Depth prepass
     - ``encode_prepass``: depth alone, where shadows are traced, into the frame's depth; the lit pass holds it read-only.
     - ``passes/depthprepass.py`` (:ref:`depth-prepass`): a position-only program writes the depth a polygon offset behind each surface;
       the lit pass uses its own depth function. Off by default (``OPENGLCONTEXT_DEPTH_PREPASS``), skipped for fewer than 32 qualifying shapes.
   * - G-buffer
     - Six attachments, 32 bytes. The lit pass writes them after a prepass, a pass of their own otherwise.
     - ``passes/gbuffer.py``: eight draw buffers, the colour, six terms (attachment 1 is the object id where no G-buffer is written) and the motion. The lit pass writes them as it shades.
   * - Motion
     - A pass of its own for the shapes that moved (``motionbuffers.py``).
     - Attachment 7 of the G-buffer, RG16F. ``passes/motionhistory.py`` keeps each shape's model-view; ``passes/instancemotion.py`` keeps the
       model-view of each instance in a texel buffer on texture unit 40.
   * - Instancing
     - ``collapse`` over ``instancing.build_instance_groups``; the store's runs.
     - ``instancing.build_instance_groups`` in ``pbrpass.py`` and ``flatcore.py``.

The GL prepass is documented in :ref:`depth-prepass`: at 3840 by 2160 in the market town it takes the opaque pass from 11.3 to 6.5 ms of GPU
time (``docs/renderpasses.rst``, machine not stated there). It excludes shapes that may discard, skinned meshes, waved meshes, impostors and
members of an instanced group, which write less than their whole surface or are drawn by another path. The Vulkan prepass takes the
skinned meshes and the groups, and handles discard by the cut-out entries.

Try it
------

1. Run ``python docs/guide/examples/geometry_gbuffer.py`` and read the pass list. Find the pass with a depth attachment and no colour, then the pass with
   six extra colours. Add ``--hardware --size 512 512`` to run on a GPU.
2. Run it with ``--no-rays`` and compare: the prepass is still there. Add ``--no-prepass``, and the G-buffer is a pass of its own, after the
   colour pass.
3. Run it with ``--counts``. One draw for 64 boxes becomes 64 where ``instancing`` is off. Set ``OPENGLCONTEXT_INSTANCE_MIN=100`` and
   rerun: a group smaller than the minimum stays 64 single draws.
4. In a context of your own, set ``OPENGLCONTEXT_DEBUG_TARGETS=1`` and ``quality.temporalAA='taau'``, draw a few frames, and read
   ``debugtargets.read(context, 'scene-depth')``. Apply :math:`d(z)` from ``geometry_depth.distance_of_depth`` to a pixel and compare with where the
   shape stands.
5. Call ``geometry_gbuffer.draw(step=0.0)``. The box stands still, ``Capture.motion`` is None and the pass log has no ``motionstage.encode_motion``.
6. Run ``python docs/guide/examples/geometry_overdraw.py --count 200`` and compare it with the 40 of the table. The farthest-first case
   rises from 6.90 to 28.77 shaded fragments for each covered pixel (seed 0, 128 by 128), and the prepass stays at 1.00.

.. _guide-geometry-references:

References
----------

- Zina Cigolle, Sam Donow, Daniel Evangelakos, Michael Mara, Morgan McGuire, Quirin Meyer, "A Survey of Efficient Representations for
  Independent Unit Vectors", Journal of Computer Graphics Techniques 3(2), 2014, pages 1 to 30,
  https://jcgt.org/published/0003/02/01/. Compares octahedral and other codes by error and cost, with GLSL for each.
- Christopher A. Burns, Warren A. Hunt, "The Visibility Buffer: A Cache-Friendly Approach to Deferred Shading", Journal of Computer Graphics
  Techniques 2(2), 2013, pages 55 to 69, https://jcgt.org/published/0002/02/04/. The visibility buffer, which the engine does not use.
- Takahiro Harada, Jay McKee, Jason C. Yang, "Forward+: Bringing Deferred Lighting to the Next Level", Eurographics 2012 Short Papers,
  pages 5 to 8, https://diglib.eg.org/handle/10.2312/conf.EG2012.short.005-008. Tile lists of lights read by a forward shader.
- Ola Olsson, Markus Billeter, Ulf Assarsson, "Clustered Deferred and Forward Shading", High Performance Graphics 2012, pages 87 to 96,
  https://research.chalmers.se/en/publication/161725. Tiles divided in depth, which shorten the lists of a scene with depth jumps.
- Ulrich Haar, Sebastian Aaltonen, "GPU-Driven Rendering Pipelines", SIGGRAPH 2015, Advances in Real-Time Rendering in Games,
  https://advances.realtimerendering.com/s2015/index.html. Cluster culling with a depth pyramid and indirect draws on the GPU.
- Brian Karis, "High-Quality Temporal Supersampling", SIGGRAPH 2014, Advances in Real-Time Rendering in Games,
  https://advances.realtimerendering.com/s2014/index.html. The temporal resolve that the motion vectors of this chapter feed.
- Nathan Reed, "Depth Precision Visualized", NVIDIA Developer blog, 2015, https://developer.nvidia.com/content/depth-precision-visualized.
  Plots the steps of fixed and float depth in the standard and reversed range.
- Ned Greene, Michael Kass, Gavin Miller, "Hierarchical Z-Buffer Visibility", SIGGRAPH 1993, pages 231 to 238,
  https://www.cs.princeton.edu/courses/archive/spring01/cs598b/papers/greene93.pdf. The depth pyramid used for occlusion culling.
- Michael Deering, Stephanie Winner, Bic Schediwy, Chris Duffy, Neil Hunt, "The Triangle Processor and Normal Vector Shader: A VLSI System
  for High Performance Graphics", SIGGRAPH 1988, Computer Graphics 22(4), pages 21 to 30, https://doi.org/10.1145/378456.378468. The first
  description of deferred shading hardware.
