Core-Profile Rendering
======================

.. rst-class:: introduction

OpenGLContext renders a scenegraph in one of two ways: with GLSL shaders on an
OpenGL 3.3 core-profile context, or with the legacy fixed-function pipeline on
a compatibility-profile context. This page describes the core-profile path:
how to select it, the steps it runs each frame, the shader programs it
manages, and the rules a geometry node follows to draw through it. The
:doc:`physically based renderer <pbr>` is built on the same path. How the
profile is chosen, and how the two profiles differ, is in :doc:`Core vs.
Compatibility Contexts <profiles>`.

.. _frame-sequence:

The Frame Sequence
------------------

On each visible frame the core ``FlatPass`` runs these steps in order. Every
step up to and including the reflections runs once a frame, whatever the
number of views; the steps after them run once for each view.

- Views - place the context's :doc:`view layout <multiview>` in the window and
  work out each view's camera. A context that sets no layout has one view: its
  own view platform, filling the window.

- Plan - read the frame's options and settle its stages (:ref:`frame-plan`),
  and bind the HDR target where the frame draws into one.

- Zones and audio - place the scene's :doc:`zones <zones>` and bring the
  scene's sounds up to date with the camera.

- Gather - choose the level of detail for all views at once, walk the scene
  once, then cull and sort the walk against each view's frustum.

- Selection - resolve mouse-pick events, either from the object-id render
  target (MRT) or with the unlit program, each through the camera of the view
  the event happened in.

- Shadow maps - when shadows are on, render each shadow-casting light's depth
  into its map, once, for every view to read (see :doc:`Shadows <shadows>`). The only light drawing into the
  shared depth array clears every layer in one call.
  Shadows are on by default in the core profile.

- Environment - prepare the image-based lighting probe, building it the first
  time it is needed (see :doc:`PBR <pbr>`).

- Zone captures - draw this frame's share of the zone probes' cube faces (see
  :doc:`Zones <zones>`).

- Reflections - draw the reflection of every mirror in every view into the
  reflection atlas, each through its own mirrored camera, before any view is
  drawn (see :doc:`Reflections <reflections>`).

- Shared opaque - when the driver allows one submission for every view (the
  ``vertex`` or ``geometry`` strategy), draw each view's background, then draw
  once, for all the views that see them, the opaque shapes that can share a
  draw. The next step draws the rest of each view. See :doc:`Several views on
  one window <multiview>`.

- Each view in turn, inside its own rectangle:

  - Background - the view's flat colour, or the scene's sky/ground gradient or
    cube background.
  - Lights - upload the light uniforms in this view's eye space, bind the
    shadow maps for this view, and set the default material and the scene
    ambient.
  - Opaque - draw non-transparent geometry, grouped by material and sorted
    front to back. With ``shaderFeatures`` of ``auto`` the shapes are first
    grouped by the lit program their material needs
    (:ref:`per-material-programs`).
  - Transmissive - glass-like surfaces (:doc:`PBR <pbr>` only). The pass
    captures the opaque backdrop first, so the shader can sample it through the
    surface, then draws the glass's back faces into a depth texture beside it,
    which the glass measures its thickness against (:ref:`pbr-volume-thickness`).
  - Transparent - draw blended geometry back to front for this view's camera,
    with depth writes off. A node drawn here that needs the opaque scene's
    depth asks ``mode.opaqueDepth()`` for it: a depth texture the view's
    size, copied from the depth buffer the first time a view's transparent
    phase asks, or 0 where the copy failed. X3D volumes stop their rays there
    (:ref:`x3d-volume-rendering`, :ref:`opaque-depth`).
    Particle emitters of one look drawn together are one entry, a swarm
    (:ref:`particle-swarms`).

- Bloom - when bloom is on, blur the bright parts of each view within its own
  rectangle and composite the glow onto the frame.

- Overlay - draw the frame counter and any HUD elements over the whole window.
  The overlay is not written to the object-id buffer, and it is drawn after
  bloom so the interface does not glow.

- Present - hand the finished frame to the context. Screenshots and recordings
  read the frame at this point.

.. rst-class:: technical

The compatibility pass runs the matching fixed-function steps for each view:
legacy background, legacy lights, opaque, transparent.

.. _shader-programs:

Shader Programs
---------------

``PBRShaderProgram`` (in ``passes/pbrpass.py``) compiles and holds the
core-profile programs, one for each kind of geometry:

- ``program`` -- the main lit shader (``pbr.vert/frag``): the Cook-Torrance
  BRDF, and X3D's Phong equation for a ``Material`` lit by X3D's rules.

- ``unlit_program`` -- unlit drawing, selection and text (``unlit.*``).

- ``vertex_color_program`` -- geometry with per-vertex colour, such as NURBS
  output (``vertex_color.*``), lit by X3D's Phong equation.

- ``point_program`` -- ``PointSet`` and particles with per-vertex colour
  (``point.*``).

- ``line_program`` -- ``IndexedLineSet`` (``line.*``).

- ``depth_program`` -- position only, for the shadow depth passes
  (``shadow_depth.*``).

A helper program that does not compile is logged and costs its own feature; the
lit program still draws. Background nodes have their own small shader
(``background.*``). ``PBRShaderProgram`` subclasses ``SceneShaderProgram`` (in
``passes/shaderpass.py``), which sets the uniforms and binds the programs.

.. _fixed-attribute-locations:

Fixed Attribute Locations
~~~~~~~~~~~~~~~~~~~~~~~~~

A geometry node feeds each vertex array to a fixed attribute location, and
every shader reads that array from the same location.
``OpenGLContext/scenegraph/vertexsemantics.py`` defines the locations for the
whole engine. They are keyed by glTF's vertex semantics, the names the loaders
already use:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Location
     - Semantic
     - Shader name
   * - 0
     - ``TEXCOORD_0``
     - ``aTexCoord`` (vec2)
   * - 1
     - ``NORMAL``
     - ``aNormal`` (vec3)
   * - 2
     - ``POSITION``
     - ``aPosition`` (vec3)
   * - 3
     - ``TANGENT``
     - ``aTangent`` (vec4, w = handedness)
   * - 4
     - ``COLOR_0``
     - ``aColor`` (vec4)
   * - 5–10, 14
     - —
     - reserved for the :doc:`per-instance inputs <instancing>`
   * - 11
     - ``TEXCOORD_1``
     - ``aTexCoord1`` (vec2)
   * - 12, 13
     - ``JOINTS_0``, ``WEIGHTS_0``
     - ``aJoints``, ``aWeights`` (vec4 each, skinning)
   * - 15
     - ``TEXCOORD_3D``
     - ``aTexCoord3D`` (vec4: an X3D 3D texture's s, t, r, q)

A shader of your own can use location 16 and above
(``vertexsemantics.FIRST_FREE_LOCATION``) for inputs that have no name in this
table, where the driver has more than the 16 locations GL guarantees. Location
15 is fed only by a geometry with 3D texture coordinates, so a shader drawing
other geometry may take it for an input of its own.

.. rst-class:: technical

The engine fixes locations rather than looking up names because a Vertex Array
Object records locations. A VAO built from one program's name lookups is valid
only for that program, so a mesh drawn by the lit program, the unlit program
and the shadow depth pass would need three VAOs. With fixed locations, one VAO
per geometry serves every program that follows the table. A component that owns
both its geometry and its shader, such as the overlay UI batcher, the particle
system or the vegetation layers, numbers its own inputs. It must not use one of
the names above for a different meaning.

Required and Optional Inputs
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

If no array feeds a shader input, GL does not raise an error. The draw goes
ahead and every vertex reads the same default value. For most inputs the
default is usable. The PBR program declares a tangent, a vertex colour, a
second UV set and skinning inputs, and reads each one only when a uniform says
the geometry supplied it. A box with a position, a normal and a texture
coordinate therefore draws correctly.

Some inputs have no usable default, and the geometry must supply them. Each
shader marks this on the input's declaration:

.. code-block:: glsl

   layout(location = 1) in vec3 aNormal;    // required: shading has no direction without it
   layout(location = 3) in vec4 aTangent;   // optional: zero disables normal mapping

The first word of the comment is the marker: ``required`` or ``optional``,
followed by what the default means. The engine reads the markers in three
places:

- ``shadersource.required_inputs(filename)`` collects the required inputs of
  one shader file.
- ``SceneShaderProgram.required_inputs()`` returns them for whichever program
  is bound. The depth program requires a position and nothing else.
- ``geometryarrays.report_missing_inputs`` names a geometry that does not
  supply a required input.

A shape whose draw raises is skipped and the rest of the frame is drawn: the
pass binds its own program again and draws the next shape. A missing input
is reported once per program and geometry, not once per frame, through the
same log as other draw failures:

.. code-block:: text

   WARNING OpenGLContext.passes.renderfailures: Rendering finished with 1 node that could not draw:
       Sphere ?: MissingVertexInput: the shader cannot draw without aNormal, which this geometry does not supply (1 time, opaque pass)

This check covers only the shaders the engine compiles. Nothing is reported
for the GLSL of a ``Shader`` node or an X3D shader, because the engine has no
markers for it.

.. _shape-own-shader:

A Shape With Its Own Shader
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``Shader`` can take the place of ``Appearance`` on a ``Shape``. It carries a
GLSL program instead of a material and a texture:

.. code-block:: python

   Shape(
       geometry = Sphere( radius=2 ),
       appearance = Shader( objects=[ GLSLObject( shaders=[ ... ] ) ] ),
   )

The geometry feeds its arrays to the locations in the :ref:`table above
<fixed-attribute-locations>`. ``GLSLObject.compile`` binds the engine's input
names to those locations before it links the program, so a shader that
declares ``in vec3 aPosition;`` receives positions with no further setup. If
your shader uses a different name for an input, map it with a
``ShaderInput``:

.. code-block:: python

   GLSLObject(
       shaders = [ ... ],
       attributes = [
           ShaderInput( semantic='POSITION', name='vertexInput' ),
           ShaderInput( semantic='NORMAL',   name='surfaceNormal' ),
       ],
   )

These entries override the engine's names one at a time. If you rename only
the position, normals and texture coordinates still arrive under their usual
names. A ``layout(location = ...)`` qualifier in the source takes precedence
over both (GLSL 3.30 section 4.3.8.2), so a shader that states its own
locations keeps them.

The pass uploads its camera matrices to any ``GLSLObject`` that declares them:
``mat_modelproj``, ``mat_modelview``, and their inverses and transposes. A
shader that declares ``uniform mat4 mat_modelproj;`` gets the value without
uploading it. ``itp_modelview`` is the inverse transpose of the model-view
matrix; its upper-left 3×3 is the normal matrix. The pass does not touch any
other uniform in the program. In the selection pass the shape draws with the
pass's own program instead, so picking writes an id colour rather than the
output of the appearance's shader.

Both renderers draw such a shape this way. An X3D ``Appearance`` whose
``shaders`` lists a ``ComposedShader``, ``ProgramShader`` or
``PackagedShader`` takes the same path, with the first of them that links;
:ref:`x3d-shaders` describes the names it binds and how its fields become
uniforms. A shape whose appearance brings a program is drawn by itself, not
in an instanced group, and the texture units its samplers use are put back
for the shapes after it.

.. _shader-assembly:

How Shaders Are Assembled
-------------------------

Shared GLSL code is kept in include files (``_common_inc.glsl``,
``_brdf_inc.glsl``, ``_lights_inc.glsl``, ``_shadow_inc.glsl``,
``_cubemap_inc.glsl``). The preprocessor in ``shaderpass.py`` splices them in
at compile time. It does two things:

- It resolves ``#include "file.glsl"`` directives recursively from the shader
  directory. Each file is spliced at most once per program, like an include
  guard. Included files have no ``#version`` line; the top-level shader
  provides it.

- It injects compile-time ``#define`` lines directly after the ``#version``
  line. These carry per-driver limits, for example the number of
  shadow-casting lights the driver can support (``MAX_SHADOW_LIGHTS``) and
  whether cube-map arrays are available.

The lighting math therefore has one source, and the same shader compiles on
drivers with very different texture-unit budgets. See :doc:`Physically Based
Rendering <pbr>` for the BRDF include and :ref:`budget` for the shadow budget.

Drawing Through the Core Pass
-----------------------------

A geometry node checks ``mode.shader_mode``. When it is true, the node draws
with vertex arrays and buffers instead of fixed-function calls, through
:mod:`OpenGLContext.render.draws` (see :ref:`draws`):

.. code-block:: python

   def render(self, mode=None, **kwargs):
       if getattr(mode, 'shader_mode', False):
           return self._render_shader(mode)
       # ... legacy fixed-function path ...

   def _render_shader(self, mode):
       program = mode.shader_program
       program.use(lit=True)                 # or use_point(), use(lit=False), ...
       program.set_matrices(mode.matrix, mode.projection)
       # bind a vertex array with attributes at the fixed locations above, then:
       draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, count)

The ``Shape`` node sets up the material and texture before it calls the
geometry's ``render()``, so the geometry only supplies vertex data and issues
the draw. To be drawn in batches, a geometry also provides ``instanceGPU()``
and ``instanceContentKey()``; see :doc:`Instanced Geometry <instancing>`.

The pass sorts its opaque shapes by material, so a run of shapes shares an
appearance. A shape drawn right after one with the same appearance, in the same
frame, goes straight to ``geometry.render()``: the material, texture mapping,
fill style and the texture-generation and wave switches the previous shape set
are still set. A geometry opts in by answering ``drawSignature()`` with a
value that is equal for two geometries drawn in the same state, and ``None``
where it sets more than its appearance says (a generated texture coordinate, a
wave, coordinate sets read from texture coordinate nodes). ``PBRMesh`` does;
a geometry with no ``drawSignature()`` sets everything for each draw. What
``render()`` sets for itself, as a mesh sets its vertex-colour and skinning
switches, is not part of the signature.

.. _depth-prepass:

Depth Pre-pass
--------------

The PBR pass writes the depth of the frame's opaque surfaces before it lights
them. A scene made of large merged meshes, such as a tile of a town with one
mesh per material, cannot be drawn nearest-first, so without a pre-pass the lit
fragment shader runs on every fragment of every surface that something later
covers. The pre-pass draws those surfaces with the position-only depth program,
which costs a vertex transform and a depth write per triangle. The depth is
written a polygon offset behind each surface, and the lit pass draws with the
frame's own depth function: a surface is nearer than its own offset depth and is
lit, and a covered fragment fails the depth test before its shader runs. Two
surfaces at one depth are won by the one drawn first, as they are without a
pre-pass.

A surface goes into the pre-pass only if it writes every fragment it covers.
These are drawn by the lit pass alone, and test against the depth the pre-pass
wrote:

- shapes with ``alphaMode`` ``MASK`` or ``BLEND``, and materials with
  ``transparency`` or ``transmission`` above 0;
- shapes whose appearance brings a shader program or names a ``BlendMode`` or
  ``DepthMode``, or whose back faces have a material of their own;
- skinned meshes, meshes moved by a ``waveStyle``, and octahedral impostors;
- members of an instanced group.

The pre-pass is skipped where the frame is drawn through clip planes, for
several views at once or as points or lines, and where fewer than 32 shapes
qualify. The depth
program and the lit program declare ``invariant gl_Position`` and compute it
from the same expression, so the lit pass finds the depth the pre-pass wrote
for a surface equal to its own, before the offset. The offset is
``depthprepass.OFFSET_FACTOR`` and ``OFFSET_UNITS`` of ``glPolygonOffset``.

The alpha-masked surfaces (leaves, cards, fences) go in by a second step. Each is drawn as the lit pass draws it, with the lit
program's vertex stage and a variant of its fragment stage that ends once the alpha test is made, colours masked off and the same
offset behind the surface. A covered leaf is then rejected by the depth test before the lit fragment shader runs, and a hole in a
leaf costs the colour map's read. The step needs ``shaderFeatures`` of ``auto``, where the lit program is made in variants, runs for
four or more masked shapes, and leaves out shapes that wave, are skinned or bring a program of their own, and the members of an
instanced group. ``drawing.depthPrepass='cutouts'`` (``OPENGLCONTEXT_DEPTH_PREPASS=cutouts``) has the step, and ``opaque`` leaves it out.
``frame_bench.py ablate --ablations baseline,prepass-no-cutouts,prepass`` measures it
(:ref:`guide-performance-bench`).

``drawing.depthPrepass`` (``OPENGLCONTEXT_DEPTH_PREPASS``) chooses it: ``default``
(what the renderer does: none on desktop GL), ``off``, ``opaque``, ``cutouts`` or ``auto``. The settings screen lists it under
Drawing. :ref:`depth-prepass-auto` below chooses its form by timing. A shape's depth is written by a different program from the one that
lights it, and where two surfaces share a depth the lit pass with the pre-pass
on decides differently from the one without; a world with coplanar surfaces
shows other geometry in places with it on. The debug overlay's frame statistics count the
shapes it drew as ``RenderStats.prepass``.

What it saves depends on which of the CPU and the GPU limits the frame. At
3840x2160 in the market town it takes the opaque pass from 11.3 to 6.5 ms of
GPU time and the frame from 19.7 to 13.6 ms where the GPU is the limit; where
the CPU's draw submission is, the frame time does not change.

``api='vulkan'`` on a device with no ray queries draws the pre-pass for a frame of one view whose screen-space options want the G-buffer
(:ref:`ambient-occlusion`, :ref:`screen-space-reflections` and the other screen-space options), unless ``drawing.depthPrepass`` or
``OPENGLCONTEXT_DEPTH_PREPASS`` is set: there the default is on. Each pixel is then lit once, and the lit pass writes the G-buffer as it
shades, where otherwise a pass of its own draws the G-buffer after it. The lights behind each tile's nearest surface are left out of the
tile's list (:ref:`vulkan-lights`). On a Radeon 8060S at 1920 by 1080 in ``oglc-showcase``, with no ray queries, fog or weather, the
hero view takes 10.1 ms of GPU time in place of 20.5 and the garden 5.1 in place of 6.9; a settled frame differs from the one without it
by under one level of 255 on average. A device with ray queries draws the pre-pass for its shadow mask whatever the option says.

.. _depth-prepass-auto:

Choosing the Pre-pass by Timing
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Whether a pre-pass pays depends on the GPU. A card that shades hidden leaves gains from it; a card limited by the triangles
of a dense mesh pays for a second pass over every mesh. ``drawing.depthPrepass='auto'``
(``OPENGLCONTEXT_DEPTH_PREPASS=auto``) draws the opaque pass in each of three forms in turn (no pre-pass, the opaque
surfaces, those and the alpha-masked ones) and keeps the one that costs least. It is one of the choices of
``drawing.depthPrepass``.

The forms are drawn in blocks of 8 frames, two rounds each, and the first two frames of a block are not counted. A form's cost is
the larger of the median main-thread time and the median GPU time of the opaque pass, the GPU's from a timer query read a frame
or two later (:class:`~OpenGLContext.passes.gputimer.GpuTimer`). A form replaces the first (none) where it costs 3% less. The
chosen form is drawn for 900 drawn frames, then the trial runs again, so a scene that changes is followed. A frame drawn
through clip planes or for several views at once takes no pre-pass and is not timed. Where another GPU timer is running, as
the one of ``quality.adapt='resolution'``, the opaque pass is not timed and the trial waits. An application that brackets frames
with a ``GL_TIME_ELAPSED`` query of its own calls ``GpuTimer.reserve()`` before ``glBeginQuery`` and ``GpuTimer.unreserve()``
after ``glEndQuery``, since GL runs one timer query at a time.

The three forms draw the frame of the pre-pass of :ref:`depth-prepass`, so the limit stated there applies: a world with
coplanar surfaces shows other geometry with the pre-pass on, and the picture changes at each trial. The choice is
``passes.trialchoice.TrialChoice``, which takes the arms, the schedule and the readings and names no GL.

.. _vertex-lit:

Lighting at the Vertices
~~~~~~~~~~~~~~~~~~~~~~~~

A draw of small faces spends its fragment time in the light loop: a leaf card of four vertices covers hundreds of fragments, and a
building's distant triangles are each under a pixel. The ``vertex-lit`` part of the lit program evaluates the diffuse term of every
light, the image-based diffuse term and the shadow-map reads in the vertex stage, and the fragment stage interpolates the result. The base colour
texture, the alpha test, the emissive term, the baked occlusion and the fog stay per fragment. The program has no specular lobe,
no normal map and no metallic-roughness map, and a metal (``metallic`` of 1) has no diffuse term, so it draws black.

Two settings choose the draws that take the part, and neither is on by default:

- ``ContextDefinition.vertexLighting`` (``OPENGLCONTEXT_VERTEX_LIGHTING``): ``off``, ``cutouts`` for the shapes whose ``alphaMode`` is ``MASK``
  (foliage cards, fences, grilles), or ``all`` for every opaque shape the part can draw. A draw that needs a lobe the part
  does not have (clearcoat, sheen, transmission, texture layers, a planar reflection, a volume scatter or a probe grid) is lit by the pixel under
  either rule.
- ``PhysicalMaterial.lighting``: ``auto`` follows the context, ``vertex`` gives the material the part whatever the context says, and
  ``pixel`` keeps the material per-pixel under every rule.

The part reads the lights of the frame, their shadow maps (once per shadowed light, at the vertex nudged toward the light, so that a leaf
lit from behind through ``diffuseTransmission`` is shadowed by what is behind it) and the scene's environment, and nothing that is
placed by position: it does not read zones, lightmaps, light grids or probe grids. A frame that has environment zones or a probe grid
leaves the ``cutouts`` and ``all`` rules to the pixel; ``lighting='vertex'`` on a material still applies. The part is for the GL
passes; a context that draws with another API ignores it.

A face large against the distance of a light or the texel of a shadow map loses its detail, since a light is read once a vertex and the values are
interpolated: the soft edge of a shadow across a floor, or a point light near a wall, are drawn as a ramp between the vertices. The class is
meant for faces of a few vertices that are small on the screen. Under multiview the program is the per-pixel one.

``frame_bench.py ablate`` has ``vertex-lit-cutouts`` and ``vertex-lit-all`` (:doc:`guide/performance`) for the change in frame time.
The forest demo's instanced vegetation layers draw with their own programs and are not part of this; the glTF materials of a tree
a scene loads are.

.. _shadow-reads:

Shadow Read Order
~~~~~~~~~~~~~~~~~

The lit program reads a light's shadow map in the light walk, for the fragments the light reaches and faces (``lazy``), or it reads every
shadow slot's map before the walk (``eager``). The frames are identical. The order changes how the driver schedules the fetches:
with ``eager`` the reads of every slot are in flight together, and with ``lazy`` each light's reads wait for that light's attenuation and facing
test but a fragment that no shadowed light reaches reads none.

``ContextDefinition.shadowing.mapReads`` (``OPENGLCONTEXT_SHADOW_READS``) chooses: ``lazy``, ``eager`` or ``auto``, the default. ``auto`` is ``eager``
on an NVIDIA or Intel driver and ``lazy`` elsewhere. The choice is compiled into the lit programs (``SHADOW_READS_EAGER``), so a change deletes them and they compile
again on first use. A uniform that picks the order in one program doubles the GPU time of the lit pass on a Radeon 8060S, which is why the order is compiled in.
``frame_bench.py ablate`` has ``eager-shadows`` and ``lazy-shadows`` (:doc:`guide/performance`).

.. _opaque-depth:

Opaque Depth Copy
-----------------

Volumes and order-independent transparency read the opaque scene's depth as a texture. ``mode.opaqueDepth()`` makes
the copy once for each transparent phase, with a depth blit from the bound framebuffer into a texture of the depth's own
format (``DEPTH24``, ``DEPTH24_STENCIL8`` or ``DEPTH32_FLOAT``, read from the framebuffer's attachment). The blit runs
on the GPU and the CPU waits for nothing. A depth whose format no texture holds is copied with ``glCopyTexSubImage2D``
into a ``DEPTH24`` texture. ``ContextDefinition.opaqueDepthBlit`` (``OPENGLCONTEXT_OPAQUE_DEPTH_BLIT``, on) switches
the blit; ``scripts/frame_bench.py ablate --ablations opaque-depth-copy`` measures the copy path against it.

.. _upload-budget:

Upload Budget
-------------

A streamed world's tile is a few dozen meshes and as many images, and the first
frame that draws it makes every GL buffer and texture for them. With a budget, a
frame makes objects until the time it has spent doing so reaches
``ContextDefinition.uploadMilliseconds`` (``OPENGLCONTEXT_UPLOAD_MS``, 0 by
default, which is no limit). With a limit, a shape whose mesh or images are not yet made is then
left out of the frame, in both the opaque and the blended pass, and drawn in a
later one. At least one object is made in every frame that needs one, so every
shape is drawn eventually, and a tile that arrives appears over a few frames
rather than stopping one; until its objects are made a tile is drawn with holes, through which the geometry beneath it shows. The depth pre-pass draws only shapes the colour pass
has drawn, so a shape that waits is not in the depth either.

.. _tile-priming:

Priming a Tile
--------------

What the first frame that draws a shape asks of it needs no graphics context: its state and look, the optional
parts of the lit program it needs, its bounding volume, and the matrices of the transforms above it.
``OpenGLContext.passes.priming.prime(root)`` makes all of them for every shape under ``root`` and returns the
number of shapes. It is called from the thread that built the subtree, before the subtree is mounted in a
scene, and the frame that draws it then reads what is held. The tile loader of a streamed world
(:mod:`OpenGLContext.loaders.tiles3d.gltf_uploader`) calls it on its worker thread after a tile is parsed. What
``prime`` makes is held on the nodes as a frame holds it and is cleared by the same signals, so a field set
between ``prime`` and the first frame is read as it would have been without ``prime``. A geometry whose volume
is made against a render mode (text) is left to the frame, and a transform that is posed, faces the view or is
moved by physics is not primed.

The work moves to the worker thread; it does not vanish. The thread runs while frames are drawn, so a tile
of five thousand shapes costs the render thread the share of the interpreter the worker takes while it
runs, spread over the frames it takes, in place of one long frame when the tile is first drawn.

.. _mesh-pool:

Pooled Static Meshes
--------------------

With ``ContextDefinition.meshPool`` (``OPENGLCONTEXT_MESH_POOL``, off by
default) a mesh that never changes is marked ``static`` (``PBRMesh.static``; the tile
loader sets it on each tile's meshes, with ``unique``, since no other node
repeats a tile's mesh and its arrays need not be read to look for a copy). ``GLTFScene.mark_static()`` sets it on the rigid meshes of a loaded model (:ref:`its keeping of vertex arrays <gltf-mark-static>`). A
static indexed triangle mesh with no skin, no morph targets and no attributes
of its own to name has its vertices and indices placed in a ``MeshPool``
(:mod:`OpenGLContext.scenegraph.meshpool`): large buffers behind one vertex
array, each mesh a range of them, made when the first mesh of a layout is put
in and given back when the mesh is released. A mesh collected on a loader or upload thread queues its
ranges, and the pool takes them back under its lock at its next reservation, so the render thread's allocator
is never edited from two threads. While a pass is drawing a loop of
shapes (the opaque pass and the depth pre-pass), a pooled mesh's draw is held,
and the draws held when the state they share changes (a matrix, a material,
a cull mode, a program, a mirror's reflection) are made as one
multi-draw call (:func:`OpenGLContext.render.draws.multi_draw_elements`, one range and base vertex for each mesh): one call on desktop GL and a loop of draws on ES 3. A pool needs the ``base_vertex`` capability. Everything else draws as before. A
pooled mesh drawn instanced is drawn from buffers of its own.

.. _shape-state:

Shape State
-----------

What a frame asks of each shape does not change from frame to frame: the batch it joins, its sort key,
whether it draws at all, the point its geometry is placed from, whether its material transmits or scatters
light, whether it casts a shadow. :mod:`OpenGLContext.passes.shapestate` works these out once and keeps them
in a ``ShapeState`` on the shape's holder in vrml's cache. The holder is cleared when any field of the shape,
of its geometry, its appearance or any node those hold is set, and the next read makes the state again.
``state_of(shape)`` is a dictionary lookup while nothing has been set.

A node is connected once, to every signal it sends, however many holders depend on it (``NodeWatch``,
``shapestate.node_watch``). A holder depends on the node and the nodes below it through ``watch(holder, node)``
and on one signal of a node through ``watch_signal(holder, node, signal)``; a holder made by
``shapestate.holder`` takes ``depend(node, field)`` through the same connection. The watch of a node knows the
watches of the nodes its fields hold, so a field set on a material clears the holders of the appearance and of
every shape that holds the appearance. A tile of five thousand shapes that wear forty appearances connects each
appearance, material and texture once, and two nodes for each shape (the shape and its geometry). A holder is cleared in the order a state is made in: the look first, then the states.

What follows from the appearance alone is a ``Look`` (``shapestate.look_of``), held on the appearance node
and shared by every shape that holds it: the sort key of a shape with that appearance, whether the key is made
from the view alone, whether the material transmits or scatters light. A state reads it. A texture whose image
arrives sets no field of the appearance, so a look whose alpha mode is read from a texture asks that texture
whether its image has an alpha channel on each read. The first state made for a shape does not move
``generation()``: nothing was held from a shape that had none.

The answers also depend on what no node's field says: the quality and lighting choices
(:func:`OpenGLContext.passes.quality.use`, :func:`OpenGLContext.lighting.use`), the coordinates something
deforms and the appearance of a mesh that carries its own. Each calls ``environment_changed()`` when it
changes, and every state is made again on its next read. A prototype instance whose file is read, and an
image that arrives for a texture whose alpha mode is ``AUTO``, set no field; the state asks again, on each
read, only for a shape that has one of them (the look asks the texture). ``generation()`` is a count that moves whenever any state
may answer differently: equal values at two moments mean the states held are the same.

A node that is drawn by the pass and is no shape, such as the grid of a multi-view editor, a splat cloud or a
volume, has no state. One with no ``appearance`` and no ``geometry`` is *neutral*
(``shapestate.neutral``): nothing the pass orders, batches, blends or lets through light by is in it, so the stages
below treat it as a shape whose look is no appearance at all, and a scene holding one keeps its walk, its order,
its groups and its scan for glass. Its volume is kept by the walk while it answers the same volume object, and a
node whose sort key never changes names it as ``fixedSortKey``, which keeps the records of a still scene. What it
says about itself each time is asked of the node: whether it casts a shadow. A node with an appearance or a
geometry that is no shape, and a node whose volume is made again for each frame (a particle emitter, whose box
covers its living particles), is drawn through the stages' own per-record answers.

Four things in a frame use it:

- The instance grouping. ``FlatPass.classifier()`` answers a shape's batch key and whether it can be drawn
  instanced from its state, under the class of pass that asks. ``build_instance_groups`` given a ``GroupMemo``
  keeps the layout of the grouping, the group objects and what is worked out about a group once (its material
  table and the packed array of its material blocks, the optional parts of the lit program its members need),
  and answers the same groups again while the shapes, their states, the instance minimum, the winding of each
  record and the scope of each record are the same. A state that moved for another shape's sake finds the
  states of this one unchanged and keeps the grouping. The order the groups and the shapes batching leaves
  alone are drawn in (the blend and depth modes of each, then the lit program each needs) is kept with the
  grouping while the program variants are the same, so a frame of the same shapes orders nothing.
- The walk of the scene. Each renderable path keeps its entry (matrices, volume, corners, drawing) while its
  matrix is the object the transform cache handed over before, its state is the one it was made from and its
  volume answers the same corners. While ``generation()`` is the value the walk was made at, only a path whose
  matrix holder no longer holds that matrix, and a path whose entry is made again every frame (an instanced
  shape, a geometry drawn from an origin of its own), is asked again, and the paths are compared by identity of
  two lists. A shape's state that is cleared moves ``generation()`` and is named by
  ``shapestate.changed_since()``, so the next walk asks the paths of the shapes named, as well as the paths
  that moved. Any other change to ``generation()`` (the bounding volume of a shape or a geometry that is cleared, any field set on a box
  volume of one, a material changed in place (``factorsChanged()``), a material block invalidated, the environment)
  names no shape, and the next walk asks every path once. The bounding volume of a grouping node (a Transform, a Group) is not
  one of these: nothing a frame holds is read from it, so an animated Transform, and the camera node of an animated glTF among them, moves the paths under it
  through their matrices and leaves ``generation()`` where it was. A scene where one shape moved makes one entry
  again, a scene where one shape's texture transform is set every frame asks that shape's path and the paths
  that move, and a scene where nothing moved answers the table of the frame before.
- What the table holds of its nodes. Whether every node is a shape or a neutral node, and which are neutral,
  follow from the nodes' types and last as long as the walk's paths. Whether each shape casts a shadow,
  transmits and scatters are columns (``GatheredPaths.column``): a table made after a change that named its
  shapes starts from the column before and asks again only the shapes named. The ordering reads each drawn
  record's appearance group, blend or depth state and lit program parts from the table's looks
  (``WalkLooks``, ``passes/walklooks.py``): columns of the walk filled in the first frame a path is drawn
  and marked unknown again for the paths of the shapes named, so a frame asks the shapes it draws that it
  has not drawn before and not the shapes the scene holds.
- The sort key. A shape that is opaque and draws no texture of its own has one key, ``PLAIN_SORT_KEY``,
  held by its state. A blended or soft-edged shape with no texture of its own has a key made from its fields
  and the view alone (``BY_VIEW``). The walk holds either, and ``renderSet`` asks a node for a key only where
  it declares a set of placements or its key reads a texture a pass has uploaded.
- The shadow pass. Whether a shape casts a shadow, and the casters and caster pool built from them, are read
  from states and kept with the walk (:doc:`shadows`).

The WebGPU pass reads the same state for the shapes it prepares: the fields its own per-shape record (mesh,
material block bytes, textures and the key its draws batch under) is made from are watched through the same
``watch`` function, and whether a shape draws and casts a shadow are the state's answers. What stays the
WebGPU pass's own is what names a device resource.

.. _srgb-output:

sRGB Output
-----------

The shaders write colour that is already sRGB-encoded, so the framebuffer must
not encode it again. On the first frame, with the context current, the pass
disables ``GL_FRAMEBUFFER_SRGB``. No OpenGLContext pass enables it, so it
stays off. Some backends create an sRGB-capable default framebuffer with the
setting on; without this step, colours would be encoded twice and look washed
out.

Scenegraph Observation and the Frame Gather
-------------------------------------------

This section describes how the core pass turns the scenegraph into draw
lists. You do not need it to use the renderer.

Watching the scenegraph
~~~~~~~~~~~~~~~~~~~~~~~

The flat pass does not traverse the scenegraph every frame. It observes the
graph and keeps a flat list of paths to every renderable node. The
``SGObserver`` base class (``passes/pathobserver.py``) connects to the
scenegraph's change signals (child added, child removed, Switch changed) and
builds a ``NodePath`` for each affected node. A ``NodePath`` caches the
combined transform matrix from the root to its node. Each frame then iterates
over this prepared list instead of recursing through the graph. The core pass
uses the same mechanism as :doc:`Flat Rendering <flat>`.

A path exists only as long as the route it describes. When a subtree leaves
the graph, the pass drops its paths from both of its records:

- the draw set, which it iterates each frame;
- the per-node index, which maps a change anywhere in the graph to the paths
  that run through it. This index holds a path for every integrated node,
  including nodes that draw nothing.

A stale path would keep its cached transform matrices alive, and each of those
caches stays registered for the fields it depends on. In a world that streams
content in and out, stale paths would make every change notify more receivers,
and frames would get slower the longer the session ran.

The Switch signal reports a change of child, not an assignment. Code such as
level-of-detail selection often writes ``whichChoice`` every frame. Writing the
child that is already drawn sends no signal, and the pass keeps its existing
paths instead of walking the subtree again. A node that switches its own
children should follow the same rule, so observers run only when the child
actually changes.

One walk of the scene per frame
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Each frame needs three values for every renderable path: the node at its end,
its world transform, and its bounding volume. The frustum cull, the shadow
pass's caster pool and the draw all use them. Each value comes through a
scenegraph cache, and a scene has one of each per shape, so the pass reads
them once. ``gatherPaths()`` walks the scene into a ``GatheredPaths`` table,
and the rest of the frame reads it with ``frameGather()``: each view's cull,
the shadow pass's caster pool, every mirror view and every zone capture.

The table is valid only for the frame that built it, so it is kept in the
frame's state rather than on the pass. ``FlatPass.drawingFrame()`` opens a
``FrameState`` (``passes/framestate.py``) as the pass is called for a frame,
and drops it in a ``finally`` when the frame ends, whether it finished or
raised. ``pass_.frameState`` is the open one, or None between frames. Outside a
frame, ``frameGather()`` walks the scene each time it is asked; a depth pass
run on its own through ``renderGeometry()`` is such a caller.

The table stores the world transforms in two forms:

- stacked into one ``(N,4,4)`` array, for arithmetic over the whole scene at
  once;
- as the individual matrix objects from the scenegraph's transform cache.

Code that keeps a per-object result between frames keys it on the second form.
The transform cache returns the same object while a node is unmoved and a new
one after it moves, so an identity check tells whether a stored result is
still valid. A row of the stacked array holds the same numbers but is a new
object every frame.

Render records
~~~~~~~~~~~~~~

The gather produces one record per shape that passes the frustum cull. Each
record is ``(sortKey, mvmatrix, tmatrix, bvolume, path, node)``. ``node`` is
the node at the end of ``path``. The record carries it because almost every
reader needs it: to key an instanced batch, to check whether it casts a
shadow, to sort by material, and to draw. Reading ``record[5]`` avoids a
``path[-1]`` Python call for each of those uses, which adds up to tens of
thousands of calls a frame in a scene of a few thousand objects.

A pass reads ``record[5]``, and these hooks take the node rather than a path:
``_instanceKey(node)``, ``_instanceable(node)``, the ``key`` argument of
``build_instance_groups``, ``_shapePickable(node)`` and
``applyLightGrid(shader, node, ...)``. The path stays in the record for code
that needs the route rather than its end node, such as a stable pick id or a
world transform.

What a frame keeps
~~~~~~~~~~~~~~~~~~

``renderSet`` answers a ``RenderSet``, the list of records with what the walk knew about them. The same
set is answered again while the walk table, the view matrix, the frustum planes, the layer mask, the
projection and the viewport are the ones it was made for, and while every record's key is held by its
state. The last six sets are kept, one for each view a frame draws: the viewer's view and a mirror's each
find the set the frame before made for them. Together they keep at most 20,000 records (``RECORD_MEMO_ROWS``), so
a moving camera over a large scene keeps the sets of a frame or two. A frame with a moved camera makes a new set from
the walk's columns: the frustum test reads each box placed in world space (``frustum.place_boxes``, kept with the
table) and tests it against the six planes in one product (``frustum.placed_boxes_outside``), and the keys are read
from the table. A camera that moves and leaves the frustum keeping the same paths of the same walk, under the same
layer mask, projection and viewport, makes its records from the frame before's keys, columns, sort order and walk rows
(``FlatPass._layoutMemo``, one layout for each view, found by its mask, projection and viewport) and computes the
modelviews, as one product over the kept world matrices, and the depths. A set holds its modelviews as one array
(``RenderSet.stack``, row ``i`` the matrix of record ``i``): the windings, each instance group's matrices and the
depths are read from it, and no list of per-record rows is stacked. A set holds
what the stages after it work out from the records alone (``RenderSet.derive``, ``shapestate.derived``):
the shapes that transmit or scatter, the opaque draw order and the nodes and windings the instance grouping
is made from, and the camera-visible casters of the shadow pass with their points. The opaque order is one
``numpy.lexsort`` of the walk's appearance groups, each record's depth and whether its appearance sets its
own blend or depth state, and is the order ``opaqueDrawOrder`` makes. The ranks of the groups, programs and
states are kept (``FlatPass._orderMemo``) while the records' rows and blended flags are those of the frame before,
so a frame with a moved camera works out the depths and the sort. Transmission and scattering are
asked of the walk first: while no shape of it transmits or scatters, the answer is empty.

The shape records stages read are plain tuples and are shared between frames while the set is held, so a
stage does not change one.

Other per-frame work that is kept:

- ``instance_matrices`` stacks the matrices of records whose nodes stand for no placement set in one call,
  and a pass answers ``instance_counts`` for them without asking each record.
- The overlay measures its font and lays out its layers only while a HUD layer is visible or a screen is
  open (``ScreenMixin.overlayShown``); the first frame builds the font atlas.
- The walk holds whether each path's shape casts a shadow, so the camera-visible casters of a record set are read
  from a column, and an ``InstanceGroup`` keeps its members' stacked world matrices, which each cascade places them from.
- ``OPENGLCONTEXT_INSTANCING`` is read once, as the other start-up switches are.
- The key of a blended shape holds the window depth of its origin, from its world matrix and the projection. The
  walk keeps these keys for the projection and viewport they were made for, so a camera that moves asks no shape
  for its key.
- The blended shapes of a frame draw from one ``DrawRecords`` made for the run, as the opaque shapes do, and a text
  reads its size on screen from the same records: ``pillowtext.pixels_per_unit_stack`` is one product for every row
  (``pillowtext.pixels_per_unit`` answers one matrix).

.. _shape-records:

Shape records
~~~~~~~~~~~~~

An opaque shape that is one mesh is drawn from a record (:mod:`OpenGLContext.passes.shapedraw`) instead of
through ``Shape.Render``. The record holds what the lit pass sets and draws for the shape: the material and
its block, the texture mapping, the alpha mode and cutoff, the fill style, the maps on their texture units, and
the mesh at each level of detail with its vertex array and draw call. It is kept in the context's cache
(``shapedraw.DRAW_KEY``) beside the shape's state, and is made again when a field of a node the shape reaches is
set, when the environment changes (``shapestate.environment_changed``) and, while a texture it needs has not
loaded, at each read.

A draw from a record compares with what the program holds from the draw before and makes a call for each
difference: the program (the variant the shape needs), the uniforms that differ (one ``DrawState`` object
stands for each distinct set of values, compared with ``is``), the material block, the maps whose texture
differs on their unit, the vertex array, the cull state, the model-view and normal matrices (rows of the run's
``DrawRecords``), and the draw. Shapes that differ only in their material block cost one block bind each, and
the level of detail of the quadrics in a run is worked out in one NumPy call from the records' matrices.

The shapes drawn this way are those whose geometry says it is one draw of a mesh (``meshDraw(mode)``:
``PBRMesh``, the nodes that draw through ``MeshDrawn`` and ``LevelledMesh``, and the swept geometry), with no
texture layers, generated texture coordinates, wave or skin, and whose appearance brings no program and
names no blend or depth mode, in a frame with nothing to say for each shape: no picking, scoped lights,
local fog, clip planes, baked light grid, views drawn together or tessellated patches,
and time left in the frame's upload budget. Every other shape, and every shape of a frame that has any of
those, is drawn through ``Shape.Render``. A frame with :doc:`zones <zones>` draws from records: the pass
gives each shape the zones that reach it (``applyZones``) after the program's first shape of the run has set
them, as ``Shape.Render`` does. The first shape each lit program draws in a run is set up as a
shape through ``Shape.Render`` is, which leaves the program holding what a frame with nothing per shape needs
of it.

A frame with planar reflections (a mirror, water) draws its shapes from records too, in the viewer's view and in each
mirror view. A shape that reads a reflection (the mirror itself, ``Mirrors.reflectionLookupOf``) is drawn through
``Shape.Render``, which sets the lookup it reads. Before each shape drawn from a record the pass sets none where a mirror
drawn before it left one set.

``plan_run`` decides, for each shape of a run, which record it is drawn from. A run of the same shapes in the same order, facing the same way
(the sign of the placement's determinant), at the same levels of detail, under the same program variants and state of the shapes
(``shapestate.generation``, the environment stamp, the material pool, the frame's time for GL objects) is answered with the plan the run
before it was made: the cost is a comparison of the shapes and their placements, and none of the shapes is asked for its record. A plan
made while a shape waits (a texture still loading, a draw not made for want of time) or in a frame that reads planar reflections is not kept.
The pass keeps one plan for the opaque run and one for the run of the transparent shapes that draw themselves, refers to the shapes weakly, and
drops them with the pass's resources.

A shape whose geometry draws itself and that has no record of its own is set up from its record (``ShapeDrawMixin.configure_look``) and then
draws through its geometry.

A point set and a line set draw from a record of their own (:mod:`OpenGLContext.passes.selfdraw`), which the geometry makes
(``ownDraw(shape, mode, draw)``) and the shape's record keeps, so it is made again when a field of a node the shape reaches is set.
The record is held by the shape's entry in the context's cache and does not hold the shape, so a tile of shapes that leaves the scene is freed with its cache entries.
It holds the program (the point program for points with colours, the line program for lines with colours, the wide-line
program where the appearance's ``LineProperties`` widen or dash the lines, the unlit program for the rest), the uniforms
of the point size and colour as one ``OwnState`` object for each distinct set of values, the vertex array and the draw
call. A draw binds the program where it is not bound, sets the uniforms where the program was left in another state,
writes the model-view row of the run's ``DrawRecords``, binds the vertex array and draws. Point sizes set by the
vertex shader, and the blend that points are drawn with in the opaque run, are entered once for a run of
point draws and left when a draw of another kind follows. The lit program is bound again when a mesh follows or the run
ends. Blended point and line sets draw this way in the blended run as well. The vertex buffers of both are kept for
each context in its cache and uploaded again, into the same buffer, only when the coordinate, colour or index fields change.

A text of the ``texture`` font draws from a record of the same kind (:mod:`OpenGLContext.passes.textdraw`) through the lit
program, in the blended run. Its draw sets the program up from the shape's look with the alpha mode blended and the atlas page
as the only map, binds the page where the unit does not hold it, binds the vertex array of the page's quads and draws. The
material's own maps are set up again when a draw that is not text follows or the run ends. :doc:`text` describes the layout the record keeps.

``ContextDefinition.shapeRecords`` (``OPENGLCONTEXT_SHAPE_RECORDS``, on by default) switches it off; the picture is the same
either way. The opaque shapes that instancing leaves alone are ordered by program from the walk's columns, and
that order is kept with the record set.

.. _material-pool:

Material pool
~~~~~~~~~~~~~

The factors of a material (colour, metal and roughness, the extension factors) are one record of 56 words, which the lit
program reads from the uniform block ``MaterialBlock`` at binding 1, an array of 73 records. By default each material has a
buffer of its own, which a draw binds, and a draw that is not instanced reads element 0.

With ``ContextDefinition.materialPool`` (``OPENGLCONTEXT_MATERIAL_POOL``, off by default) the records of every material in
a context are the rows of the pages of a pool (:mod:`OpenGLContext.passes.materialpool`). A page is one uniform buffer of 73
records with a NumPy copy beside it. A material holds a ``Slot``, a page and a row, from its first draw. A draw binds the
slot's page where the program does not hold it and sets the integer uniform ``materialIndex`` to the row, which the vertex
stage hands to the fragment stage as ``vMaterialIndex``; an instanced draw reads the row from its per-instance attribute as
before. A run of shapes with materials of their own binds one buffer for each 73 materials.

A material edit (a field set, ``factorVersion`` moved, or ``invalidate_material_ubo``) writes the packed block into the
slot's row of the copy and marks the page's span of changed rows; the next draw that uses the page uploads that span in one
``glBufferSubData``, and a page with no changed row uploads nothing. A slot is given back to the pool when its material is
collected or the context is lost, and the next material takes the lowest free row, so the pool holds as many pages as the most
materials alive at once need. A lost context deletes the pages.

Measured on a Radeon 8060S (radeonsi), 1280 by 720, 500 spheres of meshes of their own with a material each, instancing off:
the pool makes 7 buffer binds a frame in place of 500, and the frame costs 0.15 to 0.3 ms more CPU and 0.1 to 0.2 ms more
GPU wait than binding a buffer for each, because a uniform set for each draw costs what a buffer bind does. A scene of 100 texts
with an ``Appearance`` each waits the same with the pool on and off. The pool is off for that reason; it serves a driver
where a buffer bind costs more than a uniform set.

.. _draw-runs:

Draw runs
~~~~~~~~~

With ``ContextDefinition.drawRuns`` (``OPENGLCONTEXT_DRAW_RUNS``, on by default) the opaque lit pass draws neighbouring
meshes of a pool with one ``glMultiDrawElementsBaseVertex`` call. It acts where ``drawing.meshPool`` is on, and ``drawing.materialPool``
lets a run span materials. The driver needs ``GL_ARB_shader_draw_parameters`` (GL 4.6 core), the ``multi_draw`` and
``base_vertex`` capabilities and a combined texture unit count above 42; without them the pass draws one shape at a time.

Two shapes are in one run when the lit program is set up for them alike: the same ``DrawState``, the same textures on the
same units, the same program variant, the same pool, the same ``solid`` flag and winding, the same material page, and the
same zones and light scope. The modelview matrix, the modelview of the frame before and the material index of every draw
of the frame are written once into a texel buffer on unit 42 (nine ``RGBA32F`` texels a draw, :mod:`OpenGLContext.passes.drawruns`),
and the vertex shader reads its draw's record by ``gl_DrawIDARB``. The normal matrix and the eye in model space are derived in
the vertex shader, as for an instanced group. A run holds at most 2048 draws. What two neighbours must share is worked out
once for a shape's plan (``Planned.run``), and the runs of a frame are kept while the sequence of those keys, with the zones
that reach each shape, is the sequence of the frame before.

The groups of a frame that has motion in its G-buffer ask the motion history where their members stood a frame ago together
(``prepareGroupMotion``), not group by group.

A frame is drawn one shape at a time where it picks, has scoped lights, local fog, clip planes, a baked light grid,
culled faces or texture projectors, draws several views together or tessellated patches, has spent its upload budget, or
runs temporal visibility. The mirrors of a frame with planar reflections are drawn through ``Shape.Render`` as before.
``drawing.drawRuns=False`` draws every frame that way.

A run costs about what one draw costs, so the saving is in the number of groups of draws that share their texture binds and
program state, not in the number of draws. On a Radeon 8060S at 3840 by 2160, three scenes of 385 to 688 shapes went from 486, 340
and 362 draws to 177, 129 and 158, and from 14.7, 10.2 and 17.3 ms of ``OnDraw`` to 13.7, 9.6 and 15.2; two scenes of 85 and 41 shapes
read 0.15 ms slower. ``drawing.meshPool`` and ``drawing.materialPool`` are off by default, and an application sets both to have runs.

.. _instance-runs:

Instance runs
~~~~~~~~~~~~~

Neighbouring instanced groups are drawn with one ``glMultiDrawElementsIndirect`` call when ``drawing.drawRuns`` and ``drawing.meshPool`` are on
and the driver has ``multi_draw_indirect`` (GL 4.3). A group is one mesh drawn once for each of its members, and a scene of many
props has many groups of a few members each; each group sets its textures, material array, motion and instance buffers however few
members it has. Groups that set the same state are a run and set it once.

Groups are in one run when their meshes are static ``PBRMesh`` nodes in one mesh pool (:meth:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh.instance_slot`),
with the same textures and pass state (``InstanceGroup.key``), the same program variant, the same ``solid`` flag and the same
winding, the same zones reaching them and the same scoped lights off, and the run's materials are no more than 73
(``MAX_INSTANCE_MATERIALS``), the size of the material-array UBO. A frame with local fog, clip planes, view copies or picking
draws its groups one at a time, as does a group whose mesh is
skinned, waved, in no pool or in another one, or one with generated texture coordinates.

The instances of the groups of a run are packed one after another in one buffer and each command of the call names one group's
mesh in the pool, how many instances it draws and where in the buffer they begin (``baseInstance``). The per-instance
attributes advance from that base on their own, and the vertex shader adds ``gl_BaseInstanceARB`` to the index it reads the previous
modelview with (``PBR_DRAW_RECORDS``). The materials of the groups are one array, each group's after those before it. The
buffers (:class:`~OpenGLContext.passes.instanceruns.RunBuffers`) are written where what they hold differs from the frame before.

The first group of a run sets the state, from its appearance and the first member's modelview. Where a run's draw fails the pass
reports it, draws the run's groups one at a time and does not draw runs again.

.. _depth-runs:

Shadow depth runs
~~~~~~~~~~~~~~~~~

The depth pass of a shadow map draws the casters that are in a mesh pool the same way: the casters of one pool are one
``glMultiDrawElementsBaseVertex`` call, and the position-only depth program reads each draw's light-space modelview from
the draw records by ``gl_DrawIDARB`` (``shadow_depth.vert``, :mod:`OpenGLContext.passes.depthruns`). The same ``drawing.drawRuns``
switch and driver requirements apply, and at least four casters are in pools before it is used. A caster that is
skinned, moved as water, in no pool or an instanced group is drawn as before, as is every caster of a pass with clip
planes, view copies or a stereo pair.

The depth pass of a moving camera draws every caster in view for each cascade it renders, so it is where a walking
player's frame spends its time in shadows; a still camera reuses its shadow maps.

.. _draw-cost:

Work per Shape
--------------

A frame of several hundred shapes spends most of its main-thread time in Python, so what each shape costs is
counted in Python function calls and held to a budget (``tests/unit/scenegraph/test_python_calls_per_shape.py``). One more
opaque shape adds, with shadows off, instancing off and a scene of unchanging appearances:

- 25 calls to a frame whose camera has not moved: the record of the shape is drawn from, compared with what the program
  holds, and a call is made for each difference (:ref:`shape-records`). Budget 29.
- 32 calls to a frame whose camera has moved: the records, the order and the draws are made again from the walk's
  columns and the state each shape holds. Budget 37.
- 53 calls to a frame whose shapes are drawn through ``Shape.Render``, which is the case for every shape of a frame with
  zones, scoped lights, local fog, clip planes, a baked light grid or picking, and for a shape that is not one mesh. A
  frame of that kind with none of them in play, and a draw that is not picking, asks the pass for none of them.
  Budget 62.

The first two do not depend on what else the scene holds. A renderable that is no shape (a grid, a splat cloud, a
volume, a particle emitter) and has no appearance or geometry is *neutral* (:ref:`shape-state`), and a scene with one
costs its shapes what a scene without one does: the walk, the order, the casters, the scan for glass and the grouping
read each neutral node from the same columns as a shape. A node with an appearance or a geometry that is no shape is
asked for each record, and so is a scene whose renderables are not all shapes or neutral nodes.

Where an answer is asked of every shape of a frame, it is asked once for each appearance (``rendermodes.mode_memo``
answers whether an appearance names a blend or depth mode) or once for each record (the draw order asks each record its
program once). ``tests/unit/tooling/test_frame_cost_order.py`` counts both.

No ``import`` statement runs for each shape. A program that imports PySide6 has every ``import`` statement answered by
Python code of PySide6's, 5 calls for each, so a statement in a function a shape runs adds that to every shape of a
frame; the modules the shape's draw path uses are imported where the module is. The calls of the import machinery are
left out of the counts above, and ``test_a_shape_runs_no_import_statement_in_a_frame`` counts the statements.

.. _light-cost:

Work per Light
--------------

A scene's lights are held in a ``LightTable`` (``passes/lighttable.py``), which answers the same ``LightSet`` for as long
as no light is added, removed, switched on or off or has a field outside the value fields set on it. A frame whose lights
did not change costs 2 microseconds for 1000 lights and for 4000: the pass names the generation of its paths, and the table
reads a flag, the generation and a holder that vrml's cache clears when the matrix of any light's path is cleared.

The set holds what each light shades with (``values``), where it is (``places``) and how strongly it shines
(``strengths``). Setting ``color``, ``intensity``, ``ambientIntensity``, ``location``, ``direction``, ``attenuation``,
``radius``, ``beamWidth`` or ``cutOffAngle`` of a light, or moving a transform above it, reads that light's row again and
counts the set's ``revision`` up; ``changes_since(revision)`` names the rows. The light listing (:ref:`many-lights`)
rewrites those rows, uploads the records it rewrote, and makes its grid again only where a light moved or its reach
changed. A flicker costs 13 microseconds a light, 1.3 ms for 100 lamps whatever the number of lights, and draws no shadow map
again. ``tests/unit/passes/test_light_table.py``, ``tests/unit/passes/test_light_listing.py`` and ``tests/unit/passes/test_many_lights_gl.py`` hold
the rows read, the rows written and the picture a flicker leaves.

The same holds for the shadow casters (a pool made from the walk's ``casts`` column, kept while the candidates are the same
list) and for ``MotionHistory`` (rows found by one lookup for each shape).

.. _temporal-visibility:

Temporal Visibility
-------------------

With ``ContextDefinition.temporalVisibility`` (``OPENGLCONTEXT_TEMPORAL_VISIBILITY``, off by default) a static opaque
shape that put no pixel on screen in the frames before is left out of the colour draw. A street of streamed tiles has
shapes by the hundred of which the buildings beside it hide half or more, and a shape left out costs no draw. Each shape
that is queried costs a query, and in the gallery's stretch (550 draws a frame, 48 percent of them left out) the opaque
stage falls by 0.7 to 1.2 ms and the frame's main-thread time by nothing that the run-to-run spread of the machine does not
hide. It applies where the graphics API has occlusion queries, which is desktop OpenGL and OpenGL ES; the WebGPU backend
draws every shape and ignores it.

Each static shape (``PBRMesh.static`` geometry, not shadow-only and with no program of its own) is drawn now and then
inside an occlusion query (``render.targets.create_occlusion_queries``, ``GL_ANY_SAMPLES_PASSED``). The answers are read a
frame or more later without waiting for the GPU: the ring of queries (:class:`~OpenGLContext.passes.temporalvisibility.QueryRing`)
is polled oldest first and reading stops at the first that is not ready. A shape whose query passed no sample is *hidden*
and is left undrawn until its turn, every ``drawing.temporalVisibilityFrames`` frames (``OPENGLCONTEXT_TEMPORAL_FRAMES``, 6 by
default, 2 to 16), when it is drawn inside a query again; each shape's turn falls in a different frame, so the draws that
look for a reveal are spread over the frames. A shape that was seen is queried every ``drawing.temporalVisibilityFrames`` frames
and drawn in each. A hidden shape that is seen again is drawn in every frame from the answer's arrival.

A shape is drawn in every frame, whatever it last showed, while the camera moves more than 0.25 m or turns more than 0.01
radians a frame and for six frames after, and while the camera is within 5 m of the shape's bounding sphere. A shape that is
not static, that is transparent or transmissive, that is drawn in an instanced group, that has no answer yet or whose objects
are not made yet is drawn in every frame. Shadows are drawn from the shapes the cull keeps, so a hidden shape still casts its
shadow. The option applies to a frame of one view without layers, picking or shared draws, and not with ``drawing.meshPool`` on, whose
draws are held until the state they share changes and would close their queries first. A driver that refuses a query switches
the option off for the pass, logged once with its traceback, and the frame is drawn in full.

What a hidden shape shows is what the frames before it showed, so a shape revealed between two of its turns is missing
until the next: at most ``temporalVisibilityFrames - 1`` frames after the answer that says it is seen, or the frames the
answer takes to come back. A shape is queried where it is drawn in the draw order, so one drawn before its occluders passes
samples it will lose and is not hidden; the option leaves out fewer shapes than a frame has that cannot be seen. Over a walk
of the gallery at 3 m/s, 6 to 12 percent of the frames differ from the frame without the option, by 6 pixels or fewer in
all but a few, and by up to 36 000 pixels (1.7 percent of a 1080p frame) where a street opens at a corner and the
camera turns slower than 0.01 radians a frame. ``RenderStats.skipped`` counts the shapes left
out and ``RenderStats.tested`` the draws made inside a query. ``tests/unit/passes/test_temporal_visibility.py`` holds the rule and
the frames of a wall hiding shapes to the frame without the option, and ``scripts/temporal_pop.py`` counts the frames of a
walk and of turns that a walk with the option draws differently from one without, pixel for pixel. The plan
``FRAME-TIME-HEADROOM.md`` gives the measured cost and the frames that differ.

.. _pass-resources:

A pass's GL objects
-------------------

A pass allocates what it draws with as it first needs it, and keeps it for its
life: its shader programs, the shadow maps, the reflection atlas and its GPU
timer, the multi-view ``ViewBlock`` buffer, the image-based lighting probe,
the zone capture target, the bloom and transmission targets, the selection
framebuffers and the pick readback buffers. None of these has a finalizer, so
the garbage collector never makes a GL call.

``FlatPass.disposeResources()`` deletes all of them, with the pass's context
current. ``renderpass.cached_pass`` calls it on the pass a new scenegraph
replaces, and the pass is disposed of the same way as its context is destroyed
(``contextresources.context_lost``). What it deletes is made again by the next
frame that needs it.

.. rst-class:: technical

Each class the pass is built from releases what it holds and calls
``super().disposeResources()``, ending at
``passes.disposal.PassResources``. A mixin that allocates GL objects of its own
derives from ``PassResources`` and overrides the method the same way;
``disposal.let_go(owner, attribute)`` releases one held object and clears the
attribute, logging a failure rather than raising it.

.. _gl-state:

GL state a draw changes
-----------------------

A draw that switches blending on, draws into a target of its own, uses its own
program or narrows the scissor puts each back when it is done, whether it
finishes or raises part way. Left behind, a scissor clips the next view, an
offscreen framebuffer takes the next frame and a reversed cull face turns the
next pass inside out.

Depth, blending, culling, colour writes and stencil are pipeline state
(:ref:`pipeline-state`). ``render.state.cache().scoped(state)`` applies a
``PipelineState`` for a block and applies the previous one after it in a
``finally``, from what the cache keeps and with no query of the context. A pass
reaches the cache as ``self.pipeline``, and a geometry node through
``passes.instancing.set_cull_state(mode, enabled, front_face)``. A frame starts with
``self.pipeline.forget()`` and ``apply(FRAME_STATE)``, so nothing an earlier frame left
behind reaches it. The compatibility pass sets depth testing, culling and winding
through the fixed-function verbs, which the cache does not see, so it calls ``forget()``
as each view and each pick draw ends; the next background or layer draws from the
context's own state.

A draw into a render target begins a pass on it (:ref:`render-targets`) and the pass
puts the framebuffer binding and viewport back as it ends, from what the state cache
keeps.

``passes.glstate`` holds the managers for the rest of what is not pipeline state, each of
which sets the state on entry and restores what was there before in a ``finally``:

.. code-block:: python

   from OpenGLContext.passes import glstate

   with glstate.program(name), glstate.scissor(x, y, width, height):
       draw()

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Manager
     - For the block
   * - ``program(name, restore=None)``
     - A program in use.
   * - ``scissor(x, y, width, height)``
     - Drawing clipped to a rectangle; the test and the box are put back.

What was there before is asked of the backend on entry. A draw issued once per node
that already knows it, from the pass's own record of the bound program say,
passes ``restore=`` to keep the query off its path. The ``OGC151`` rule of
:doc:`openglcontext-checks <checks>` holds the engine's draw code to these
managers, a pipeline state scope or a ``try``/``finally``.

In the compatibility profile, ``mode.compat.load_matrix(matrix)`` and
``mode.compat.mult_matrix(matrix)`` (:ref:`render-compat`) set the fixed-function matrix in the
precision the array has: a float64 matrix by ``glLoadMatrixd`` and ``glMultMatrixd``, a float32 one
by ``glLoadMatrixf`` and ``glMultMatrixf``. Path and modelview matrices are float64, so they reach
GL without a copy, and a program that sets PyOpenGL's ``ERROR_ON_COPY`` runs.

.. _passes:

.. _frame-plan:

The Frame Plan
~~~~~~~~~~~~~~

``passes/frameplan.py`` settles what a frame is before it is drawn. The pass
reads the lighting options of the context definition once, into a
``FrameOptions``, and combines them with what the pass and its context can do
(``FrameConditions``: the window's size, the draw buffers, whether the window is
one view) into a ``FramePlan``:

- ``hdr`` - the scene is drawn into the linear HDR target;
- ``glow`` - the target gets bloom, as against only its tone curve;
- ``gbuffer``, ``screen_space`` - the G-buffer is written, and the picture is
  corrected from it;
- ``temporal``, ``resolved``, ``scene_size`` - the temporal resolve is on, this
  frame is jittered, and the size its views are drawn at;
- ``picking`` - ``async`` or ``sync`` from the object-id buffer, or ``region``.

``pass_.framePlan`` is the plan of the frame being drawn, and
``pass_.frameOptions()`` its options. A node or a layer drawn by the pass asks
``frameplan.plan_of(mode)``. An option changed while a frame is drawn takes
effect in the next one. The plan made before is kept while neither the options
nor the conditions change.

The passes package
------------------

``Context.renderPasses`` is the callable that draws a frame; by default it is
``renderpass.defaultRenderPasses``. The modules of ``OpenGLContext/passes/``
divide the work:

- ``_flat.py`` -- the ``FlatPass`` base class, with both code paths.
- ``pathobserver.py`` -- the paths to the renderable nodes of the scene, kept
  as the scene changes.
- ``scenewalk.py`` -- the walk of those paths that a frame culls and draws from
  (``SceneWalk``, ``GatheredPaths``).
- ``renderset.py`` -- the records of a view, culled and ordered from the walk
  (``RecordSets``, ``RenderSet``), and the opaque draw order. The pass holds
  the walk and the record sets as ``pass_.sceneWalk`` and
  ``pass_.recordSets``.
- ``flatcompat.py`` -- the compatibility-profile pass, using the
  fixed-function pipeline (``glLight*``, ``glMaterial*``).
- ``flatcore.py`` -- what a core-profile pass reads from the context (shadows,
  lights, instancing); the base of ``PBRPass``.
- ``flateffects.py`` -- the effects the core pass sequences: image-based
  lighting, transmission, bloom and cluster culling.
- ``multiviewpass.py`` -- the pass's side of several views: laying them out,
  culling the frame's walk for each, the draw one submission makes for every
  view, and which view a pick event belongs to.
- ``glmirrors.py`` -- ``Mirrors``, the planar reflections of one pass:
  planning a frame's mirror views, drawing them into the atlas, and telling
  each mirror drawn which tile it reads. The pass holds it as ``mirrors``.
- ``reflectionpass.py`` -- ``ReflectionsMixin``, which gives the pass its
  ``mirrors``.
- ``renderpass.py`` -- chooses which ``FlatPass`` subclass renders a context
  (by profile and renderer) and caches the choice across frames.
- ``framestate.py`` -- the state one frame shares among its stages, dropped
  when the frame ends (see above).
- ``frameplan.py`` -- the options a frame is drawn with and the stages it has.
  See :ref:`frame-plan`.
- ``glstate.py`` - context managers for the framebuffer binding, the program and
  the scissor box, put back after a block (see :ref:`gl-state`).
- ``disposal.py`` -- the chain that deletes a pass's GL objects (see
  :ref:`pass-resources`).
- ``shaderpass.py`` -- ``SceneShaderProgram``, the uniforms and binding of the
  :ref:`shader programs <shader-programs>`; ``shaderpass_shadow.py`` holds its
  shadow uniforms.
- ``shadersource.py`` -- the shader text: ``#include`` resolution, the
  per-driver defines, the geometry stage a shared multi-view draw adds, and
  the ``required``/``optional`` input markers.
- ``pbrpass.py`` -- the physically based (metallic/roughness) renderer, a
  Cook-Torrance uber-shader. See :doc:`Physically Based Rendering <pbr>` and
  the :doc:`shader walkthrough <ubershader>`.
- ``ibl.py`` -- image-based (environment) lighting: the precomputed
  irradiance, prefilter and BRDF lookup-table probe.
- ``shadowplan.py``, ``glshadows.py``, ``shadowpool.py``, ``shadowmap.py``, ``shadowcaps.py``,
  ``shadowmath.py``, ``shadowmixin.py`` -- the shadow subsystem shared by the VRML97 and PBR lit
  shaders: the plan of a frame's maps (no GL calls), the drawing of them, their textures, the driver's
  capabilities, the fitting math and the pass's options. See :doc:`Shadows <shadows>`.
- ``reflection.py``, ``reflectionplanner.py``, ``reflectiontiles.py``,
  ``reflectionatlas.py`` -- planar reflections: which shapes are mirrors, which
  mirror views a frame draws, how they are packed, and the texture they are
  drawn into. See :doc:`Reflections <reflections>`.
- ``zoneplan.py``, ``zonepass.py``, ``glzones.py``, ``zonelayers.py``, ``zoneprobes.py`` -- zones:
  placing them, what they give each draw, and capturing their probes. See :doc:`Zones
  <zones>`.
- ``bloom.py`` -- the HDR target and the glow composited from it.
- ``transmission.py`` -- the backdrop capture for glass
  (``KHR_materials_transmission``), and the depth of the glass's back faces
  its volume thickness is measured against.
- ``volumepass.py`` -- the opaque depth copy, the X3D volume programs and
  their draw. See :ref:`x3d-volume-rendering`. ``volumemath.py`` holds what
  the GL and WebGPU passes share of the march (the box, the constants and the
  members of the block), and ``volumewgsl.py`` generates the WGSL of a plan.
- ``instancing.py`` -- collapsing repeated shapes into one draw. See
  :doc:`Instanced Geometry <instancing>`.
- ``shaderfeatures.py``, ``variantdraw.py`` -- which optional parts of the lit
  program a material needs, and the opaque pass drawing each shape with the
  program for its own. See :ref:`per-material-programs`.
- ``depthprepass.py`` -- the opaque surfaces' depth, written before they are
  lit. See :ref:`depth-prepass`.
- ``uploadbudget.py`` -- the time a frame may spend making GL objects. See
  :ref:`upload-budget`.
- ``selection.py``, ``selectionbuffers.py``, ``asyncpick.py`` -- colour and
  object-id picking, the framebuffers it reads, and the readback that waits
  for no frame.
- ``gputimer.py`` -- GPU time of a stretch of a frame, read a few frames later
  without waiting.
- ``renderstats.py`` -- what the frame cost in shapes and draws, for the
  developer overlay.
- ``renderfailures.py`` -- what could not be drawn, counted per cause and
  reported once.
- ``layerguard.py`` -- an optional frame layer, switched off at its first
  failure while the frame is drawn without it.
- ``viewpointbinding.py`` -- binds the scene's active Viewpoint to the view
  platform in the core-profile path.

The views a frame is drawn for are in ``OpenGLContext/multiview/``: the layout,
the drawing strategy the driver supports, and the ``ViewFrame`` holding one
view's camera, frustum and draw list. See :doc:`Several views on one window
<multiview>`.
