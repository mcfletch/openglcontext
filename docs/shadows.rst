Shadows
=======

.. rst-class:: introduction

OpenGLContext draws dynamic shadows in the core profile. The :doc:`VRML97 core
lighting shader <renderpasses>` and the :doc:`PBR renderer <pbr>` share the
same shadow system, so shadows look the same with either. This page explains
how the shadows are made, how to turn them on and off, how each light type is
shadowed, and what causes and fixes common artefacts.

.. figure:: images/shadow_demo.jpg
   :alt: A red sphere, a green NURBS hill and a blue box casting coloured shadows onto a floor, with a wall rising behind

   The core-profile shadow system in ``tests/shadow_demo.py``: three coloured
   lights cast shadows from moving objects onto the floor and wall. Where an
   object blocks one light, its shadow is tinted by the other two.

How Shadow Mapping Works
------------------------

A surface is in shadow when something blocks the light from reaching it.
OpenGLContext finds these surfaces with *shadow mapping*. Before drawing the
scene from the camera, it draws the scene once from each light's point of view
and keeps only the distance to the nearest surface in each direction. That
depth image is the light's **shadow map**.

.. figure:: images/diagrams/shadows-1.svg
   :alt: The camera and the light each view the scene; a point is in shadow when the light's nearest-depth record shows something closer than that point.
   :class: diagram

   The camera and the light both view the scene. To shade point Q, the
   renderer looks up the nearest depth the light recorded in Q's direction. The
   occluder is nearer, so Q is in shadow. Nothing lies between P and the
   light, so P is lit.

When the scene is drawn from the camera, each lit point is tested: the point
is transformed into the light's view, the stored depth for that direction is
read, and the two are compared. If the stored surface is closer to the light
than the point, the point is in shadow.

The depth pass uses a position-only shader and writes no colour. It still
draws the scene geometry once per shadow-casting light, in addition to the
camera view, so shadow cost grows with the number of shadow-casting lights and
the amount of geometry.

Turning Shadows On and Off
--------------------------

Shadows are on by default in the core profile. These environment variables
control them:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Variable
     - Effect
   * - ``OPENGLCONTEXT_SHADOWS``
     - shadows on or off (default on; ``0``, ``false`` or ``off`` turns them
       off)
   * - ``OPENGLCONTEXT_SHADOWS_SOFT=1``
     - contact-hardening (PCSS) soft shadows for spot lights (default off)
   * - ``OPENGLCONTEXT_SHADOW_CASCADES=n``
     - fix the number of cascades for directional lights; the default, 0,
       adapts it to the frame rate
   * - ``OPENGLCONTEXT_SHADOW_DISTANCE=metres``
     - how far from the camera directional shadows are made (default 0:
       as far as the farthest caster); see :ref:`the shadow distance <shadows-distance>`
   * - ``OPENGLCONTEXT_SHADOW_FAR_INTERVAL=n``
     - frames between draws of each cascade beyond the nearest (default 1: every
       frame the shadows' inputs change); see :ref:`drawing the far cascades less often <shadows-far-interval>`
   * - ``OPENGLCONTEXT_SHADOW_SOURCE_READS=n``
     - reads of the shadow map across the source of an area light (a glowing surface's, with ``lights.emissive``), 4 to 32 in fours
       (default 32). On a 1920x1080 frame filled by one such light, an RTX 3060 Ti takes 4.6 ms at 32 and 3.5 ms at 12; fewer
       reads leave more grain where a shadow is soft

Each variable sets the default of a ``ContextDefinition`` field
(``shadows``, ``shadowsSoft``, ``shadowCascades``, ``shadowDistance``, ``shadowFarInterval``, ``shadowing.sourceReads``), which a settings screen
can change while the program runs. See :doc:`environment` and
:ref:`overlayui-settings`.

A light casts shadows when its ``shadows`` field (X3D's) is set. It is set
by default on all three light types made in code. Clear it on a light that
should light the scene without casting shadows; ``castShadows`` is another
name for the same field. A light in an X3D document
casts shadows only where the document sets ``shadows``, as X3D specifies. A
glTF ``KHR_lights_punctual`` light uses the extension's ``castShadows`` value
where the file gives one; otherwise only a directional light casts shadows.

``shadowIntensity`` (X3D's, from 0 to 1, default 1) is how dark a light's
shadow is: a shadowed point receives ``1 - shadowIntensity`` of that light.

.. _optout:

Geometry That Does Not Cast
---------------------------

Clear ``castShadow`` (X3D's; ``castsShadow`` is another name for it) on a
``Shape`` to leave it out of every shadow map. The
shape still renders, is still lit, and still receives shadows from other
objects. It does not cast a shadow of its own.

.. code-block:: python

   shape = Shape( geometry = ..., appearance = ..., castShadow = False )

Clear it for these kinds of geometry:

- A shell around a scene lit from outside - for example a hall under a sun.
  If the roof casts, it shadows everything inside, and the hall is lit only by
  the ambient term: evenly, with no shadows to show where the light comes
  from. Clear the flag on the floor, walls and ceiling so the light reaches the
  room. Objects inside the room still cast shadows.
- Dense alpha-tested foliage - drawing a field of grass into every cascade
  costs more than its shadow adds; see :doc:`Vegetation <vegetation>`. The
  shapes that ``VegetationField`` and ``GroundCover`` draw with clear it
  already. A node as wide as a forest has to clear it too, wherever it is
  drawn: the cascades are fitted to the casters in view, and one wide caster
  stretches every cascade over all of it, so that no shadow resolves.
  A terrain whose shadows are baked into it clears it for the same reason.
- Geometry that stands in for something absent - a sky drawn as a backdrop, a
  marker, a gizmo.

The flag is on the shape, not on the geometry, because one geometry can be
shared by a shape that casts and a shape that does not. In a glTF file, set it
with :ref:`OGLC_castsShadow <castsshadow>` in a node's ``extras``.

A shape with ``shadowOnly`` set is drawn into the shadow maps and not into the
frame. Many shapes that share one silhouette, such as the several dozen
materials of one tile of a town, cast it as one shadow-only shape of all their
triangles with ``castShadow`` cleared on each of them: the pass then makes one
draw for the group in each cascade. The shape has no alpha test in the depth
pass, so a cut-out material stays a caster of its own. In a glTF file, set it
with :ref:`OGLC_shadowOnly <shadowonly>`.

Each cascade of a directional light is drawn with the casters whose bounds reach
that cascade's volume, so a world of many tiles draws the few near the camera
into the near cascade and the whole of the scene into the far one. A cascade's map is kept for as long as
the casters that reach it stand still, so a caster that moves in the far slices leaves the nearer cascades' maps as they are.

One Technique per Light Type
----------------------------

The three light types cover space differently, so each uses a different kind
of shadow map. The renderer chooses the technique; you do not set it.

Directional light (a sun): cascaded shadow maps
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A sun lights the whole visible scene with parallel rays. One shadow map over
that whole area would spread its texels thinly, and shadows near the camera,
where detail is most visible, would be blocky. Cascaded shadow maps (CSM)
split the camera's view into a few depth slices and give each slice its own
shadow map. The near slice covers a small area at full resolution, so nearby
shadows are sharp. Farther slices cover more ground at lower detail.

.. figure:: images/diagrams/shadows-3.svg
   :alt: The camera view is split into near, mid and far slices; each slice is covered by its own equal-resolution shadow map, so the near slice gets the finest detail.
   :class: diagram

   Cascaded shadow maps give each depth slice of the view a full map, so the
   most resolution is spent close to the camera.

By default the number of slices adapts to the frame rate. Set
``OPENGLCONTEXT_SHADOW_CASCADES`` to fix it when you need identical output on
every run (see :ref:`shadows-reproducible`).

.. _shadows-distance:

By default the slices span the depth of the farthest shadow caster, so a scene
with one caster a long way off spreads every slice thin. ``ContextDefinition.shadowDistance``
(``OPENGLCONTEXT_SHADOW_DISTANCE``) names the distance from the camera, in scene
units, past which shadows are not made: the slices are fitted to it, casters
beyond it are not drawn into them, and the shadows fade out over the last fifth
of it. A scene that streams its casters in at a radius sets the distance a little
inside that radius, and the shadows of a caster arriving at the edge of the set
start at nothing. The field applies to the camera the slices are fitted to;
in another view of a :doc:`multi-view <multiview>` window the shadows are not faded.

A cube capture (a zone's environment, a probe of a light-probe grid, a mirror probe) looks in all six directions from a point, and a
camera's slices cover only its own view. Each capture draws the directional shadows for itself, as cascades that are
nested cubes about the capture's point, the farthest reaching the farthest caster (or ``shadowDistance``). A capture's shadows are
therefore the same whichever way the camera that asked for it faces. Captures draw their spot maps and cascades into a depth array of
their own, so the frame's slices are left as they were and are not drawn again for it. On WebGPU and Vulkan the light-probe grid's
captures and the zones' captures each have their own maps, spot and point maps among them.

.. _shadows-stable-cascades:

A cascade is a square about the smallest sphere that holds its slice (``shadowmath.enclosing_sphere``), its radius
rounded up to the next of eight steps a doubling (``shadowmath.stable_radius``), and its centre moved onto a texel of a
grid that is fixed in the world. The sphere's size depends only on the slice's shape, not on which way the camera faces.
As the camera walks or turns, a texel of the map covers the same patch of ground from one frame to the next, so the
edge of a shadow stays where it is instead of crawling by a fraction of a texel each step. The texel size changes
only when a slice grows or shrinks across one of those steps, about 9 per cent, as happens when the farthest caster
comes nearer or goes farther. The square about a sphere has fewer texels to the metre than a box fitted tightly to
the slice.

.. _shadows-far-interval:

Each cascade is a depth draw of every caster that reaches it, so a scene with three cascades
draws its casters three times a frame. A directional light draws no cascade in a frame where the
camera, the casters, the light, the occluders in view and the shadow settings (cascade count and
distance, map size, bias) are as the frame before left them, and answers the same bindings. A still view,
a paused game or a menu over a level pays for its shadows once. A cascade is drawn again when a caster that
reaches it moves, appears, goes or changes pose, and when a step of the camera changes its fit. ``ContextDefinition.shadowFarInterval``
(``OPENGLCONTEXT_SHADOW_FAR_INTERVAL``) is the number of frames between draws of each cascade
beyond the nearest, which holds what moves and is seen closely and is drawn every frame. At
``1``, the default, every cascade is drawn in every frame whose inputs have changed. Above ``1`` each of the others is fitted
to a slice 5 per cent larger for each frame of the interval, drawn in its turn, and
used again while the slice of the view it serves stays inside it. A cascade is drawn at once
when the slice leaves it, the light turns, or the number or size of the maps changes. The cost is
a shadow at distance that lags the camera by up to the interval, and the resolution the room
takes: a slice fitted 10 per cent larger has 10 per cent fewer texels to the metre. A
caster that moves in the farther slices is drawn where it was until its cascade's turn.
Captures that must match another run's pixels leave it at ``1``.

A caster whose mesh a joint palette poses (a skinned figure) is drawn into the maps again when the pose its mesh holds changes
(``PBRMesh.skin_version``), with no transform or bound moving. A figure the processor poses changes it every frame; a figure a
compute pass poses (:doc:`characters`, ``Crowd``) has the pose the crowd refreshes every ``Crowd.BOUNDS_INTERVAL`` frames, and its shadow is
drawn from that one.

When the camera moves over casters that do not, the fit and the cull read the pool's boxes and corners made
for the pool, which is made again when a caster moves, appears or goes. A spot or point map and a
directional light that draw into the same layer each drop the other's claim on it.

A view's cull tests the pool's boxes, placed in world space once for each caster list, against its frustum, and the casters
within a point light's radius are found once for each light while the casters and their poses stand. The palette range of each
skinned mesh is claimed once a frame for the colour pass and every shadow view, so a crowd of figures costs one claim a mesh and
not one a view.

The WebGPU pass keeps its maps by what each was drawn from. A map is drawn from its light's view and projection,
the casters (each one's mesh, world matrix and pose, a layer node's own key) and its size; a map whose key is the one
it was last drawn from is not drawn again, and the frame encodes no depth pass for it. A frame whose lights, casters,
camera and shadow settings are those of the frame before fits and culls nothing and reuses the plan. A spot or point
light's maps follow the casters and the light alone, so a camera that moves keeps them; a directional light's
cascades are fitted to the camera and are drawn again where the fit changes. The number of cascades of a directional light on WebGPU follows the frame rate by the rules the GL pass uses
(``passes/shadowcascades.py``): one cascade, a second once the frame rate has been above 90 for 45 frames, one fewer as soon as it falls to 60 with no
climbing for the next 600 frames, and no more than two, since a WebGPU device does not report its video memory. ``shadowCascades`` (or
``OPENGLCONTEXT_SHADOW_CASCADES``) pins the count, up to four, as it does on GL. A skinned caster's pose is part of the key as on GL (``skin_version``). A clipped
or waving caster, and a layer node that does not say what its draws are made from (``NodeDrawer.shadow_key``), are drawn
in every frame. ``DevicePass.shadow_passes_drawn`` is the number of depth passes the last frame encoded.

A Vulkan frame whose shadows are traced (``shadowing.method='rays'``, :ref:`vulkan-ray-shadows`) draws maps for the shapes rays do not meet and for no others,
and keeps them by a narrower key: a point or spot light has maps where one of those shapes is within its range, a map whose frustum holds none is a cleared
depth that is drawn once, and a map that sees none of the shapes that move is kept while the ones that stand still do not change
(:ref:`vulkan-traced-maps`). The skinned figures the static store holds are in the ray scene in their pose in such a frame, and in no map
(:ref:`vulkan-ray-figures`).

A WebGPU or Vulkan frame whose maps hold every caster, and in which no layer node casts, keeps its maps by the same narrower key: a map that sees none of the
casters that move (the shapes whose world matrix changed in the last 30 frames, the posed figures, lines and points) is kept while the casters that stand still
do not change. A shape that begins to move leaves the columns of casters that stand still, which are made again once; a shape that has stood still for 30 frames joins
them again. A map that sees a moving caster is drawn again.

With :doc:`several views <multiview>` in one window, the slices are fitted to
the active view's camera, and every view reads the same maps. Where the active
view shows nothing that casts a shadow, they are fitted to the first view that
does. In another view, a mirror or a cube capture among them, each point uses
the finest cascade that contains it, on every graphics API.
Ground outside every cascade is not shadowed in that view. Spot and point maps
do not depend on the camera, so every view reads them in the same way.

.. rst-class:: technical

Directional cascades use a fixed-width soft edge rather than the
contact-hardening PCSS described below. A sun is treated as infinitely far
away with no size, so there is no distance-based penumbra to compute.

Spot light: a single map
~~~~~~~~~~~~~~~~~~~~~~~~

A spot light lights a cone, which fits inside one shadow map pointed along the
light's direction. No cascades are needed. Spot shadows can also soften with
distance (see PCSS below).

The map is drawn from the casters inside the cone, and within the light's ``radius`` where it has one; the
near and far planes are fitted to those casters. A caster that moves outside the cone leaves the map as it is, and
one that enters or leaves the cone, or moves or changes pose inside it, draws it again. A cone that holds
no caster has a cleared map and no depth draw.

A cone wider than 120 degrees (a ``cutOffAngle`` above about 0.95 radians,
counting a 10% margin) does not fit one map well, and is shadowed with a cube
map as a point light is, where the driver has cube shadow maps. X3D's default
``SpotLight`` is such a cone: ``cutOffAngle`` is pi/2 and ``beamWidth`` pi/4.
VRML97 gave pi/4 and pi/2; a VRML97 file is read with its own defaults.

Point light: a cube map
~~~~~~~~~~~~~~~~~~~~~~~

A point light (a bare bulb) lights every direction, which one flat map cannot
cover. The renderer surrounds the light with a **cube map**: six shadow maps,
one per face of a cube.

.. figure:: images/diagrams/shadows-4.svg
   :alt: A point light sits inside a cube of six depth maps; a ray through one face measures the distance to an object. The cube unfolds into six faces, one depth render each.
   :class: diagram

   A point light needs six shadow-map faces to cover every direction, so
   raising its resolution multiplies memory and drawing cost by six.

Point-light shadows are the most expensive kind. Per light, a cube map costs
six depth renders per frame and six times the memory of a single map, and the
memory grows with the square of the resolution. To limit the cost, the
renderer packs all point lights' cubes into one cube-map array where the
driver supports it, and limits how many lights cast shadows at once (see
:ref:`budget`).

.. rst-class:: technical

A point light with a ``radius`` draws the casters inside it, and a face is cut from them: a caster is drawn into the faces
whose frustum its bounds meet, and a face that sees none is cleared and draws nothing. The casters that are drawn instanced
(the members of an instance group, a crowd of figures among them) are written into all six faces by one instanced draw per
group, each instance drawn six times with copy ``i`` written to layer ``i`` by the vertex stage
(``shadow_depth.vert`` compiled with ``SHADOW_LAYERS``, which needs ``GL_ARB_shader_viewport_layer_array`` or OpenGL 4.6).
That draw is not cut to a face, so the vertex stage runs on every instance for all six faces. The casters that are not instanced are
still drawn into each face that sees them. ``ContextDefinition.shadowing.layeredCubes``
(``OPENGLCONTEXT_LAYERED_CUBE_SHADOWS``) turns the single draw off. The six faces are read back identical either way.

Shadow Quality
--------------

Blocky edges
~~~~~~~~~~~~

The shadow map is an image with a fixed number of texels, and one map covers
everything its light reaches. When the camera is close to a shadow edge, one
map texel can cover many screen pixels, and the edge shows steps along the
texel boundaries.

There are two ways to reduce this: give the map more texels where they are
needed, or blur the edge when reading it. Cascaded shadow maps (above) do the
first for sun light. PCF and PCSS filtering (below) do the second. More
resolution costs memory and fill time; blurring costs extra samples per
pixel.

Softening the edge: PCF and PCSS
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The plain depth test gives one yes-or-no answer per pixel, which produces a
hard, stepped edge. **Percentage-closer filtering** (PCF) tests a few
neighbouring texels and averages the results. The edge becomes a soft band a
few pixels wide. PCF is always on.

Real shadows are sharp where an object touches the ground and blur with
distance from the object that casts them. ``OPENGLCONTEXT_SHADOWS_SOFT=1``
turns on **percentage-closer soft shadows** (PCSS) for spot lights. PCSS first
estimates how far the blocker is from the surface, then widens the blur with
that distance. Contact points stay sharp and distant shadow spreads out.

.. _acne:

Shadow acne, bias and peter-panning
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The depth comparison has limited precision. The stored depths are quantized to
the map's texels, so a lit surface's own depth rarely matches the stored value
exactly. Where the stored value is slightly in front of the surface, the
surface shadows itself. The result is a pattern of dark speckles and stripes
called **shadow acne**.

.. figure:: images/diagrams/shadows-2.svg
   :alt: Without bias a surface self-shadows (acne); a small bias clears it; too much bias detaches the shadow from the object (peter-panning).
   :class: diagram

   Left: the quantized stored depth crosses the true surface, so the surface
   shadows itself. Middle: a small offset in the comparison clears the
   surface. Right: too large an offset separates the shadow from the point
   where the object meets the ground ("peter-panning").

OpenGLContext uses three small offsets instead of one large one, which keeps
each offset small enough to avoid peter-panning:

- Polygon offset (the main control) - while the depth map is drawn, the
  hardware pushes each polygon's stored depth slightly away from the light, so
  surfaces clear their own texels.

- Depth bias - an offset in the receiving shader, measured in shadow-map
  texels. The default is 3 texels. Set a light's own value with its
  ``shadowBias`` field.

- Normal offset - the tested point is moved a short distance (0.02 world
  units) along its surface normal before the lookup. This removes most of the
  remaining acne on surfaces lit at an angle, without the gap under objects
  that a larger depth bias would cause.

The depth bias is measured in texels because the map stores one depth per
texel, so the error to clear is about one texel wide. The map's own depth
units would not work as well. Depth is stored as 1/z in spot and cube maps
and linearly in cascades. A texel covers a fixed width in a cascade and a
width that grows with distance in the other maps. The same bias in depth units
would therefore give a different offset in every map, and at every depth in a
perspective map. Measured in texels, the offset is the same everywhere, does
not change with the scale of the scene, and halves when the map resolution
doubles. It also does not cause peter-panning, because it scales with the same
texel that the shadow's edge is already quantized to.

.. rst-class:: technical

The polygon offset is in ``passes/shadowmath.py`` (``SHADOW_POLYGON_OFFSET_FACTOR/UNITS``) and the
normal offset in ``passes/glshadows.py`` (``SHADOW_NORMAL_OFFSET``). The depth
bias is ``shadowmath.SHADOW_DEPTH_BIAS``, which is also the default of every
light's ``shadowBias`` field. ``shadowmath.depth_bias_terms`` converts each
light's value against that light's projection, once per map (once per cascade
for a sun), and the result reaches the shader as the three coefficients of
``shadowDepthBias[]``. A light with a larger bias therefore does not loosen
any other light's shadow, and cube maps need no separate allowance. No
slope-scaled bias is applied; the normal offset covers the cases it would
handle. ``tests/unit/passes/test_shadow_bias_gl.py`` holds both failure modes in
check: it renders a lit wall and a pole standing on a floor, and measures the
speckle on the wall and the gap at the base of the pole.

Back faces in the depth pass
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The depth pass draws all faces; face culling is disabled for it. Each geometry
node still applies its own ``solid`` flag, so closed solids cull normally and
open shapes still cast. The depth pass does not use front-face culling, a
common acne fix that draws only back faces into the shadow map. Front-face
culling drops shadows from open or single-sided casters, such as a ground
quad, a leaf card or a one-sided wall, and combined with the offsets above it
over-biases into peter-panning. Where the driver supports it, depth clamping is
on during the depth pass, so a caster that extends past the edge of the
light's view still writes depth instead of being clipped.

.. _budget:

Working Within Hardware Limits
------------------------------

Every shadow map is a texture that the fragment shader samples. Samplers use
texture units, and a GPU has a fixed number of them: as few as 16 on
integrated graphics. Shadow maps share these units with material and
environment textures.

At start-up the renderer reads the number of texture units from the driver
(``GL_MAX_TEXTURE_IMAGE_UNITS``) and works out how many lights can cast
shadows at once within that budget. The number is compiled into the shader as
a constant. The shader therefore links and runs on a 16-unit laptop and on a
32-unit workstation, with a different limit on shadow-casting lights. To use
as few units as possible, spot and directional maps are packed into one array
texture, and point-light cubes into a cube-map array where available.

.. rst-class:: technical

The limit is ``MAX_SHADOW_LIGHTS``, computed by
``ShadowCapabilities.max_shadow_lights()`` (``passes/shadowcaps.py``) and
capped at 8 where the driver has cube-map arrays and at 4 where it has not. It is injected into the shader as a ``#define``, together with a
``SHADOW_CUBE_ARRAY`` flag (see :ref:`shader assembly <shader-assembly>`). The
GLSL is in ``shaders/_shadow_inc.glsl``, shared by ``pbr.frag`` and
``vertex_color.frag``; its ``resolveShadows()`` reads the slots in a loop with cube-map arrays and is unrolled to the four slots without them.
The WebGPU and Vulkan passes have 8 maps. If a scene has more shadow-casting lights than the limit, only the first ones
cast shadows. With ``lights.emissive`` the lights of glowing shapes take the maps the scene's lights leave
(:ref:`shadow maps of emissive lights <device-emissive-shadows>`, :ref:`gl-emissive-lights`).

Shadows of Rigged Figures
-------------------------

A skinned body is deformed in the vertex shader using a shared joint palette,
so its vertex buffers hold only the pose it was modelled in. The depth shader
applies the same skinning, and the depth pass gives it the same palette, so a
walking figure casts the shadow of its current pose.

This works whether casters are drawn one at a time or batched into a single
instanced draw. In a batch, each instance stores where its own joints start in
the palette, as in the colour pass. See :doc:`rigged characters <characters>`
and :doc:`instanced drawing <instancing>`.

A frame claims each figure's range of the palette once, for every map it draws, and writes the poses
of all the figures it claimed in one call. A figure that has no pose to draw has no range: the batches
that hold it are drawn in the rest pose, and a batch of posed figures beside it is skinned. The depth
program's matrix, instancing and wave uniforms are set once for the batches of a map, and its skinning
uniform where one batch is skinned and the next is not.

.. _shadows-reproducible:

Reproducible Shadows for Testing
--------------------------------

The directional cascade count adapts to the frame rate, so by default the same
scene can render with a different number of cascades from run to run. For
reference-image tests, fix the count:

.. code-block:: bash

   OPENGLCONTEXT_SHADOW_CASCADES=3 python your_test.py

This skips the frame-rate check, so the shadow output is the same on every
run. A run started with ``--capture`` also keeps the cascade count fixed.

Tutorials and the Demo
----------------------

Three tutorials cover shadow mapping. The first two build a depth-map shadow
renderer by hand on the fixed-function / ARB path. The third builds the same
scene from scenegraph nodes and uses the shadow system on this page.

- :doc:`Depth-map Shadows: ARB Shadow on the Back Buffer <tutorials/shadows/shadow_1>`
  -- render the scene's depth from the light into a depth texture and project
  it back onto the scene, with the depth comparison and the bias/acne
  trade-offs done by hand.

- :doc:`Depth-map Shadows: Shadows in a Frame Buffer Object
  <tutorials/shadows/shadow_2>` -- the same technique, rendering the depth map
  off-screen into an FBO so the shadow map can be larger than the window.

- :doc:`Shadows from the Scenegraph <tutorials/shadows/shadow_3>` -- the same scene
  built as scenegraph nodes and lit by the shadow pass. It imports no OpenGL
  module and contains no rendering code.

The demo pictured at the top of this page shows the built-in shadow system
with moving objects and moving coloured lights casting shadows onto a floor
and a wall:

.. code-block:: bash

   python tests/shadow_demo.py

Add ``OPENGLCONTEXT_SHADOWS_SOFT=1`` for soft shadows, or
``OPENGLCONTEXT_SHADOWS=0`` to compare with shadows off. The `source
<https://github.com/mcfletch/openglcontext/blob/main/tests/shadow_demo.py>`__
builds a scenegraph with lights and geometry on a core-profile context and
contains no shadow code of its own.

Implementation Notes
--------------------

.. rst-class:: technical

Shadow storage is pooled in immutable depth textures, allocated once with
``glTexStorage*``: a 2D array holding all spot maps and directional cascades
(``ShadowMapArray``), and a cube-map array (or a single-cube fallback) for
point lights (``passes/shadowmap.py``). The 2D array has the layers the casting
lights use: slot ``s`` of a directional light takes layers ``s * 4`` up to its cascades (at most the
pinned or VRAM-budgeted count) and a spot light takes layer ``s * 4``, so a scene with one sun and two
cascades allocates two layers where the shader's slot arithmetic could address sixteen. A driver works
over every layer of an array it samples after drawing into it, and the array grows, with the maps made
again, when a light that needs more is added. A driver that clears an array one layer at a time also
expands the depth of the whole array before the next pass samples it. When one light is the only one
drawing into the array and every one of its cascades is drawn, ``ShadowMapArray.clear_all`` clears every
layer in one ``glClearBufferfv`` on an attachment of the whole array and each layer is then drawn with its
contents kept. On a Radeon 8060S that took the two depth passes of a moving camera from 0.62 to 0.36 ms of
GPU time. A scene with two casting lights, kept far cascades (``shadowFarInterval`` above 1) or an OpenGL ES
3.0 or 3.1 context (no ``glFramebufferTexture``) clears each layer as it is drawn. The depth textures use hardware
comparison sampling (``GL_COMPARE_REF_TO_TEXTURE`` / ``GL_LEQUAL``), so the
sampler does the 2×2 PCF tap and the shader adds only the extra taps. A hard shadow's
3×3 kernel is written in loops of constant bounds (``PCF_UNROLL_3X3`` in ``_shadow_inc.glsl``), which a driver unrolls so
that the nine taps are issued together; the wider kernel of a soft shadow loops over a radius known at run time. The two
draw the same pixels. Where the driver has cube-map arrays the slots are read in a loop, so that the lit program holds the lookup of a spot, a directional and a point light once and not
once for each of the slots (``SHADOW_SLOT_LOOP``); a driver without them writes each slot out, since its cube samplers need a literal index. Cascade
fitting (splitting the view frustum and fitting a light-space box to each
slice) is GL-free math in ``passes/shadowmath.py``. What a frame draws into the maps (the casting lights and
their slots, the casters of each map, which maps are drawn again and the cascade count) is planned in
``passes/shadowplan.py``, which makes no GL call, and ``passes/glshadows.py`` draws it into the textures of
``passes/shadowpool.py``. The VRML97 core pass and the PBR pass both hold these as ``shadows`` through
``passes/shadowmixin.py``, so their shadows are identical. The design notes, including techniques not yet
implemented such as variance shadow maps, are in the `shadow-mapping plan
<https://github.com/mcfletch/openglcontext/blob/main/plans/SHADOW-MAPPING.md>`__.

Per-frame cost of casters
~~~~~~~~~~~~~~~~~~~~~~~~~

.. rst-class:: technical

To fit the cascades and the near and far planes of spot and point maps, the
pass needs every caster's bounding points in world space: the corners of its
bounding volume, transformed by its world transform. Two measures keep this
cheap.

.. rst-class:: technical

First, the pass keeps each caster's world bounds separately, not per set of
casters, because they depend only on the caster's bounding volume and world
transform. One car moving through several hundred still trees costs one car's
work. The scenegraph's transform cache returns the same matrix object while a
node is unmoved and a new one after it moves, so an identity check shows
whether a caster's bounds need recomputing. The pass keeps two frames of
results: a caster still present is carried forward, and one that has gone is
dropped a frame later. A world that pages tiles in and out therefore does not
accumulate every tile it has loaded.

.. rst-class:: technical

Second, the bounds that must be recomputed are computed for the whole set at
once. Each caster needs only a matrix product and a minimum and maximum over
eight rows, which is less work than numpy's per-call overhead. The pass groups
the volumes by point count and transforms and boxes each group in one call
(``shadowmath.world_bounds``). A scene of boxes is one group.
