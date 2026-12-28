Temporal rendering and screen-space lighting
============================================

.. rst-class:: introduction

A frame can be drawn with its projection moved by a fraction of a pixel and blended into the frames
before it. The edges of shapes, the specular glints on curved surfaces and the alpha-tested leaves of
foliage then converge on the coverage each pixel has, which the window's multisample buffer does not
do for the last two, and the cost is one full-screen pass. Every option on this page is off by
default, and a context that sets none of them draws no differently.

.. _temporal-aa:

Temporal anti-aliasing
----------------------

.. code-block:: python

   from OpenGLContext.contextdefinition import ContextDefinition

   class Game(Context):
       contextDefinition = ContextDefinition(quality={'temporalAA': 'taa'})

``quality.temporalAA`` (environment ``OPENGLCONTEXT_TAA``) is ``off``, ``taa`` or ``taau``. ``taa`` draws
each frame at the window's size with a jitter that cycles through 8 offsets, and the resolve blends
the frame into the history. ``taau`` draws at a smaller size (:ref:`below <temporal-upscaling>`) and
resolves with the same history rules:

- The history is carried to the frame by reprojecting each pixel with the camera's matrices of the
  two frames, so a surface that does not move keeps its history while the camera does.
- The history is sampled with a Catmull-Rom filter, which blurs less each frame than bilinear
  filtering does.
- The history is clipped to the colour range of the 3 by 3 neighbourhood in the current frame
  (two standard deviations for a still camera, narrowing to 0.75 for one that moves four pixels a
  frame or more), which cuts away what no longer belongs where it was.
- Colours are blended compressed by their luminance, so one very bright sample does not outweigh
  the frames before it. The history itself is linear HDR.
- Each frame enters at the weight 1 / (frames of history, to 16), so an edge pixel of a still image
  moves by up to about one twelfth of its range from frame to frame.
- A scene or history sample that is not finite is black, and colours are clamped to 65000, so a NaN or an
  infinity in one frame (a glint lit past the range of a half float) is one pixel and not a pixel that stays.
  This is the Slang resolve of the WebGPU and Vulkan devices.

The image shown is the resolve's, tone-mapped as the frame is; the resolve turns on the same linear
HDR target bloom uses, so the lit passes write linear light whenever either option is on.

.. _temporal-camera-cut:

A camera that is put somewhere rather than moved there drops the history. ``ViewPlatform.cut()`` says so and
``ViewPlatform.cuts`` counts the calls: the engine makes one when a viewpoint is bound with no gliding transition
(the first, and any whose ``NavigationInfo`` transition is ``TELEPORT``), when ``oglc-view --walk-route`` places the
camera at the route's start and when a looping ``oglc-showcase`` path starts again. A program that places the camera
itself (a teleport, a respawn, a cut to another camera) calls it after the move. The next frame resolves with no history
(``FramePlan.reset_reason`` is ``'camera cut'``), and on WebGPU and Vulkan the screen-space passes and the water
give up the frame before as well. On those devices a shape that moves farther in a frame than 16 times its size (at least 16 units) was placed
and not moved, so it has no motion that frame.

.. _temporal-upscaling:

Temporal upscaling
------------------

.. code-block:: python

   ContextDefinition(quality={'temporalAA': 'taau', 'renderScale': 0.667})

``taau`` draws the scene at ``quality.renderScale`` of the window's width and height, rounded to whole pixels
and never less than one, and the resolve brings the picture to the window's size. ``quality.renderScale`` runs
from 0.25 to 1.0. 0.667, 0.588 and 0.5 are the quality, balanced and performance presets, which draw
44, 35 and 25 per cent of the window's pixels. The jitter cycle grows with the square of the ratio, from 8 offsets
at 1.0 to 32 at 0.5 and below, and each offset is in pixels of the scene.

Each pixel of the window gathers the scene's samples around it, weighted by a Gaussian of the distance
from the pixel's centre to the sample's centre where the jitter put it. The Gaussian's standard
deviation is 0.24 window pixels, and the 4 by 4 samples nearest are visited. A sample adds the weight
its distance gave it to the pixel's history, which keeps the weight it has accumulated, so a pixel
that no sample came close to this frame takes little from it. The motion that carries the history is
the nearest-depth surface's in the 3 by 3 scene samples around the pixel. The history is the window's
size and is clipped to the colour range of those 3 by 3 samples.

The history of a ``taau`` frame is as long as ``historyLength`` (16) or the jitter cycle, whichever is
longer, so every offset of the cycle contributes to a still pixel.

The vegetation's dithered fades (a clump fading with distance, a tree's near mesh and its impostor trading places)
move their pattern by the golden ratio each jittered frame, so the resolve integrates the fade into a smooth one.

Material textures are sampled with a level-of-detail bias of ``log2(renderScale)`` plus
``quality.textureLodBias``: -1 at 0.5, so a texture reads as sharp as it would in a frame the size of the
window. A negative ``quality.textureLodBias`` sharpens further. The bias is each mipmapped texture's own
``GL_TEXTURE_LOD_BIAS``, written when the scale changes and to a texture when it is made, so the lit
program, the terrain's splat materials and the vegetation's textures take it with no cost in the frame.
Textures sampled at a level the shader names, the environment probe and the mirror atlas among
them, are not changed. The bias is set for a window that is resolved; a window of several views draws at its own
size, with none. OpenGL ES has no texture bias and keeps the textures as they are.

Measured against the scene drawn at twice the window's size and averaged over each 2 by 2 block, after 32
frames at ``quality.renderScale`` 0.5 with a camera that has stopped: a slanted edge has a mean error of 0.85 levels of 255,
against 1.93 for one sample a pixel at the window's size and 4.42 for a bilinear upscale of one half-size frame
(32.5 dB against 24.3 dB); a black and white texture of two-texel squares at a slant has 7.2, against 7.9 and 21.5,
and 15.2 when the bias is cancelled. The tests are in ``tests/unit/passes/test_taau_quality.py``.

Sizes
~~~~~

While a ``taau`` frame is drawn, the pass has two sizes. ``pass.drawingSize()`` is the scene's,
``pass.windowSize()`` the window's, ``pass.drawingScale()`` their ratio along the width, and
``pass.outputViewport()`` the viewport in the window's pixels. The views' rectangles, the viewport and the
scissor are in the scene's pixels, and the HUD, the overlay and the resolved image are drawn at the window's size.
Readers ask through ``OpenGLContext.passes.drawingsize.output_viewport(mode)`` and ``pixel_scale(mode)``,
which answer the viewport and 1 for a pass that draws at one size.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Reader
     - Size
     - Why
   * - Viewport, scissor, views' rectangles
     - scene
     - They are the surface the rasteriser draws into.
   * - Transmission, volume-scatter and OIT targets, a volume's ray setup, the splats' footprint,
       ``x3d_Viewport``, ``gl_FragCoord`` readers
     - scene
     - They are sized from the viewport and read at the scene's pixels.
   * - Line widths and dash lengths, point sizes, particle sizes and line widths
     - window
     - They are authored in pixels of the window. The program is given the window's size, or a point's
       size times the scale, so they cover the same part of the picture at any scale.
   * - ``ScreenFontStyle`` text, ``ScreenGroup`` and layout nodes sized in pixels
     - window
     - Placed from the window's pixel count, so a 20 pixel square is 20 pixels of the window.
   * - The pixel density a world-space ``Text`` glyph is rasterised at
     - window
     - The resolve reconstructs the window's resolution, as the mip bias does for textures.
   * - Level of detail by screen coverage, tessellation level
     - neither
     - They follow the camera's lens and distance, not the pixels.
   * - Screen-space error of streamed 3D Tiles and generated tiles
     - window
     - ``update_for_camera`` takes the viewport height the caller gives it, and a caller passes
       ``context.getViewPort()[1]``, the window's.
   * - The reflection atlas's size
     - window
     - It is a share of the window's pixels (``reflectionAtlas``). A mirror's view is drawn at a size
       from the scene's pixels.
   * - Polygon sorting, camera aspect ratio
     - either
     - They depend on ratios of the viewport, which the scene's size has to within a pixel's rounding.

The scene's aspect ratio is the window's to within the rounding of each side to whole pixels: at most one pixel
in the scene's width.

Picking
~~~~~~~

An object-id buffer written by the lit pass would be drawn with the jitter, and a pick at a silhouette
would name the neighbouring object. While a frame is resolved over time, a pick uses the selection render
(``pickAsync`` and ``use_mrt_selection`` have no effect then): the scene pass is set down, the views are
drawn through the camera's own projection into the window at its size, the pixel under the pointer is read
and the scene pass begins again. The pointer's coordinates are the window's at any ``quality.renderScale``.

Dynamic resolution
~~~~~~~~~~~~~~~~~~

.. code-block:: python

   ContextDefinition(quality={'temporalAA': 'taau', 'renderScale': 1.0, 'adapt': 'resolution'})

``quality.adapt='resolution'`` (environment ``OPENGLCONTEXT_QUALITY_ADAPT``) moves the scale among 0.25, 0.35, 0.5, 0.588,
0.667, 0.8 and 1.0 by the GPU's frame time, and ``quality.renderScale`` is the largest it uses. The two steps
below 0.5 are for a GPU that cannot hold the target at half size; a frame at 0.25 is drawn on a sixteenth of the window's pixels. It acts on ``taau``
frames. The pass times the world's draw and the resolve with a ``GpuTimer``, which reads each answer a frame or
two late, and gives the controller (``OpenGLContext.passes.dynamicresolution.DynamicResolution``) the milliseconds
with the scale they were drawn at:

- The scale goes down after 3 readings in a row over the target, to the largest step the reading predicts under
  the target, taking the cost to follow the square of the scale.
- The scale goes up one step after 30 readings in a row at which the next step is predicted under 85 per cent of the target.
- A climb that is taken back within 120 readings (4 times the 30) doubles the readings the next climb waits for, up to 32 times as many, and a
  climb that lasts longer ends the waiting. A scene whose frame costs more at one step than the square of the scale predicts is climbed into
  less and less often, where each climb is a change of resolution.
- A reading taken at another scale than the current one is left out.
- A change of scale drops the history and makes the scene target again.

The target is 15 milliseconds, ``driver.target_milliseconds`` on ``pass.temporalDriver()``. The
milliseconds are the world's draw and the resolve, which leaves out the shadow maps, the mirror views and the overlay.
A driver or context with no timer queries reads nothing, and the scale stays at ``quality.renderScale``.

On an ``api='vulkan'`` context with ``quality.adapt='ladder'``, the ladder's controller moves the scale from the whole frame's GPU time,
and lowers other settings before the scale (:ref:`vulkan-quality-ladder`). ``settings`` lowers the settings and holds the scale.

An OpenGL context with ``quality.adapt='ladder'`` moves the scale the same way, from the world's GPU time, aimed at ``quality.target``
where that is set and at 15 milliseconds otherwise. Under ``ladder``, a frame read back for a capture or a recording is drawn at
``quality.renderScale``.

Drawing on demand
~~~~~~~~~~~~~~~~~

A window that draws only when something changes still has to draw the frames a history takes to converge.
When a resolved frame ends, the pass tells the context how many more frames a still camera wants
(``context.framesToConverge()``) and requests the next one, so a camera that stops is drawn that many more
times and then no more. The count starts again at a frame whose camera matrices differ from the frame before, and at
any reset of the history; a context with ``gi.method='rays'`` also wants the 400 frames its bounce light takes to gather
after the ray scene last changed (:ref:`vulkan-ray-gi`). ``context.wantsMoreFrames()`` answers True while any are wanted, which keeps an offscreen loop
drawing, and a :ref:`settled capture <capture-your-own>` waits for 0. A
window that records video draws a frame every tick and needs nothing added.

Limits
~~~~~~

- A window of one view is resolved. A window of several views or of layers is drawn without the
  option and without ``quality.renderScale``, and the log says so once. See :doc:`multiview`.
- A resolved frame writes the G-buffer's motion while a shape has moved on its own (apart from the camera) in the frame
  before, and not while the world stands still: the attachments stay cleared, which the resolve reads as the camera's
  motion alone. A shape that starts to move leaves a trail for the two frames it takes to be seen moving. The motion needs
  eight draw buffers; without them the history follows the camera alone and a shape that moves on its own leaves a trail
  until the colour range cuts it away. An opaque shape the PBR program draws one at a time carries its own
  motion, the camera's and its own together, from its modelview of the frame before. A figure skinned on the
  GPU also carries the motion of its pose: the frame keeps a copy of the joint palette as the frame before left
  it, on a texture unit of its own (31), and the vertex shader skins each vertex by both. A driver with no unit
  to spare for it moves a skinned figure by its modelview alone. The instances of an automatically batched group
  carry the same motion: a group in which any instance moved, or the camera, writes each instance's modelview of
  the frame before into a texel buffer read through ``gl_InstanceID`` (unit 40), and a group that stands still
  writes nothing. A node that stands for many placements (``InstancedShape``) keeps its placements from the frame
  before, by index, and puts its own modelview of the frame before through them, so a placement that slides
  within the node carries its own motion as well as the node's and the camera's. The placements the view
  keeps are matched to those of the frame before by their rows in the whole set. A node whose placement count
  changes has no placement motion for that frame and starts its history again. A driver with no unit 40 or a
  frame with more instances in moving groups than a texel buffer addresses draws the rest of them with the
  camera's motion alone. An octahedral impostor's card moves as the object's origin does.
  On WebGPU a pass of its own draws the motion of the opaque lit shapes that moved, with or without the
  G-buffer options (:ref:`webgpu-motion`). A skinned figure there carries its pose's motion from a copy of the joint palette kept
  at the end of each resolved frame, and an instanced group or crowd draws whole, with the modelview of each instance a frame
  ago, in a frame in which any of its shapes moved; a placement that moves within an ``InstancedShape`` is not followed there.
  A mesh drawn as lines or points (the ``wireframe`` and ``point`` shadings), skinned or not, carries its motion in that pass too.
- A frame the resolve fails to draw is shown as drawn, and the option stays off from then on.
- Mirror, water and zone-capture views are drawn without jitter, and the mip bias applies to their
  textures too.
- Transparent shapes are composited into the scene before the resolve, and are resolved with the surface behind
  them. A pane crossing a textured wall leaves a red excess of 0.01 levels over the unresolved frame one frame
  after it has left (``tests/unit/passes/test_taa_blended.py``); a pane's own edges are anti-aliased by the resolve.
- A frame that is drawn at a smaller size and fails to resolve is shown stretched from the scene's size.
- Where the driver has no timer queries, ``quality.adapt='resolution'`` leaves the scale at ``quality.renderScale``.

.. _ambient-occlusion:

Ambient occlusion
-----------------

``occlusion.method='screen'`` (environment ``OPENGLCONTEXT_AO``) darkens the image-based light in creases,
under overhangs and at the foot of walls, where the sky and the environment cannot reach. It works from
the frame's depth and from a G-buffer the lit pass writes beside the colour (normal, roughness,
metallic, surface class, and the image-based diffuse and specular light each surface reflects before
occlusion). Direct light is not occluded. On the Vulkan and WebGPU passes the diffuse light occluded includes what a translucent
surface takes from behind, wherever the environment lights its front.

- The search is ground-truth ambient occlusion (Jimenez et al., 2016): two screen-space slices through
  each pixel, six steps each way, at half the frame's resolution. It gives the visible fraction of the
  hemisphere above the pixel and its mean direction, the bent normal. A sample counts only as far as it
  stands above the plane of the pixel's triangle, taken from the depth, so a flat surface seen at a slant
  reads as fully visible.
- A filter averages the 4 x 4 half-size texels about each that lie on the same surface, which evens out the
  per-pixel turning of the slices.
- The result is upsampled by the plane and the facing of each pixel's triangle, both taken from the depth, so
  occlusion does not cross a depth edge, and a normal map does not split one surface in two.
- Diffuse light is scaled by the visibility, brightened for light surfaces by the multi-bounce
  approximation. Specular light is scaled by how much of the specular lobe the bent normal's visibility cone
  covers, so a metal surface in a fold stops reflecting the open sky.
- ``occlusion.radius`` (``OPENGLCONTEXT_AO_RADIUS``, metres, default 0.6) is how far an occluder
  reaches. Occlusion fades out over the outer 60 per cent of the radius.
- The slices turn from frame to frame, so a still camera under ``quality.temporalAA`` converges on the full
  integral.

Limits:

- An opaque draw with the PBR program, the ground of a ``SplatTerrain`` and the tree and clump meshes of the vegetation
  layers write the G-buffer, and so do the vegetation cards (billboards, with a normal leaning from the view towards
  up). Their ambient light is the hemisphere light their programs light them with, so occlusion darkens it and nothing
  else. Transparent surfaces, particles and other draws with a program of their own are not occluded; they do occlude, since their depth is in the frame's depth.
- Clearcoat, sheen, transmission and the light of lamps and the sun are not occluded.
- Glass and blended surfaces are drawn over the corrected picture, so glass refracts the occluded light of what is behind it.
- A window of several views is drawn without it.
- The search sees what is on screen. On ``api='vulkan'``, :ref:`traced ambient occlusion <vulkan-ray-occlusion>`
  sees what is out of view as well.
- While the option is on, mouse picking uses the region render path in place of the id attachment.
- The lit programs are compiled with the G-buffer outputs while the option is on, and compile again when
  it changes.

.. _screen-space-reflections:

Screen-space reflections
------------------------

``reflections.method='screen'`` (environment ``OPENGLCONTEXT_REFLECTIONS``) gives glossy surfaces reflections of what is
on the screen, in place of the blurred environment probe where a ray finds something. It reads the same
G-buffer as ambient occlusion, and the colour of the frame before.

- One ray a pixel at half resolution: a GGX visible-normal sample of the surface's roughness, reflected about
  the surface, stepped through a nearest-depth pyramid of the frame (Hi-Z), so a ray crosses empty space in a few
  steps and takes single steps near a surface. A hit behind a surface by more than 0.5 m is the ray passing under
  it. A ray that comes back towards the camera or leaves the screen is a miss.
- The colour is the previous frame's, finished and before bloom and tone mapping, taken where the hit was a
  frame ago (on a device with volumetric fog, the lit colour before the medium is applied). A mirror facing a mirror gains a bounce a frame. Each sample's luminance is clamped at 32, so a
  bright sample does not grow through the frame to frame loop.
- The rays are filtered with their coverage, radiance and coverage together, over a radius of one to three rays
  that grows with roughness and is bounded by depth, normal and roughness, a ray far brighter than its neighbours
  counting for less. The result is blended with the frame before, read only where that frame showed the same
  surface, within the spread of the rays around the pixel.
- The half-size result is upsampled by each pixel's triangle and roughness, so a rough surface does not borrow
  the sharp reflection of its neighbour.
- While the camera moves a new frame weighs 0.3. While it stays the frames are averaged, a new one weighing
  down to 1/16, and the window draws up to 15 more frames to finish the average.
- Where the rays cover a pixel, they replace that share of its image-based specular light, weighted as the
  environment is weighted. What the probe still supplies is occluded by ambient occlusion when that is on; a
  reflection is not occluded.
- A surface reflects what is on screen whether or not it has an environment to reflect: in a scene with
  none, a ray that finds nothing leaves the light the surface already had.
- Under a clear coat one ray serves both layers, with the roughness and normal of each by the share it
  reflects, so a smooth coat over a rough base reflects as the coat does.
- Glass and blended surfaces are drawn over the corrected picture: glass refracts the reflections of what is behind it, and has
  the environment's reflection itself. A frame that draws neither is corrected at its end, which saves a copy of the picture.
- ``reflections.maxRoughness`` (``OPENGLCONTEXT_SSR_MAX_ROUGHNESS``, default 0.6): surfaces rougher than this take no
  reflection, fading out over the last fifth. A planar reflector keeps its mirror.

Limits:

- The first frame, a frame after a window resize and a frame after a failure have no previous colour and take
  no reflections.
- A shape that moves is reflected where it was a frame ago.
- Only what is on screen is reflected. A ray that leaves it falls back to the probe. On ``api='vulkan'``,
  :ref:`traced reflections <vulkan-ray-reflections>` show what is out of view.
- Rays are not shared between neighbouring pixels.
- The same limits on what writes the G-buffer apply as for ambient occlusion.

.. _lighting-backends:

Backends
--------

Each option is off on a context that cannot run it: the frame is drawn as it is with the option off, and the
log says once that the option is off and why.

.. list-table::
   :header-rows: 1
   :widths: 20 22 28 30

   * - Option
     - ``gl``
     - ``gles``
     - ``webgpu``
   * - ``quality.temporalAA`` ``taa``
     - yes
     - yes where the context renders to RGBA16F: ES 3.2, or ES 3.0 and 3.1 with ``GL_EXT_color_buffer_float``
     - yes where the device reads a depth texture texel by texel; wgpu's OpenGL backend cannot
   * - ``quality.temporalAA`` ``taau``, ``quality.renderScale``
     - yes
     - as ``taa``
     - as ``taa``
   * - Texture mip bias (``log2(renderScale)``, ``quality.textureLodBias``)
     - every mipmapped texture
     - none: ES has no texture LOD bias, so the textures keep their levels
     - the material maps of the lit surface (base colour, metallic-roughness, normal, occlusion, emissive, light and the
       extension maps), by ``textureSampleBias``; texture layers and the environment probe keep their levels
   * - ``quality.adapt='resolution'``
     - yes where the driver has timer queries
     - yes where the driver has timer queries
     - yes where the adapter has timestamp queries: the frame's colour passes, the screen-space passes and the resolve are stamped (:ref:`webgpu-temporal`)
   * - ``occlusion.method``
     - yes
     - yes where the context has 8 draw buffers and 8 colour attachments; ES guarantees 4
     - yes where the device reads a depth texture texel by texel and renders to RG16F, RGBA8 and RGBA16F; the opaque lit
       surfaces are drawn again into a G-buffer of 32 bytes a sample (:ref:`webgpu-screen-space`)
   * - ``reflections.method='screen'``
     - yes
     - as ``occlusion.method``
     - as ``occlusion.method``, and where the device renders to R32F
   * - ``gi.method='screen'``
     - yes
     - as ``occlusion.method``
     - as ``occlusion.method``
   * - Own motion of shapes
     - yes, in the G-buffer, so with ``occlusion.method`` or ``reflections.method='screen'`` on
     - as ``gl``
     - yes, in a pass of the shapes that moved (:ref:`webgpu-motion`), in every resolved frame; skinned figures, instanced groups, crowds, and lines and points included

On WebGPU the screen-space options correct a window of one view; a window of several views or of layers is drawn without them.
Pointer events do not stop them. Terrain and the vegetation meshes and clumps write the G-buffer as they do on GL; vegetation cards,
particles, splats, volumes, other layer nodes, glass and blended draws write none. See :ref:`webgpu-screen-space` for the pass.

On WebGPU a frame is resolved where the window is one view, no pointer event is waiting for a pick and the frame is the
window's own frame (a capture's drawing is not). Layer nodes (terrain, vegetation, particles, splats, volumes) are drawn
into the same target; their measures in pixels are in scene pixels at ``quality.renderScale`` below 1. See
:ref:`webgpu-temporal` for the pass.

.. _screen-space-gi:

Screen-space bounce light
-------------------------

``gi.method='screen'`` (environment ``OPENGLCONTEXT_GI``) lets a surface take diffuse light from the coloured surfaces it
sees on the screen: a pale floor beside a red wall picks up red. It reads the G-buffer and the colour of the frame
before, as the reflections do.

- At half resolution, two screen-space slices through each pixel are searched as ambient occlusion's are (five steps
  each way). A sample above the horizon found so far is a surface the pixel sees. It lends the colour it had a frame
  ago, weighted by its cosines with the two normals and by its distance within 2 m.
- The estimate is the mean colour seen, and the coverage: the share of the search's weight that found a surface. The
  estimates are filtered with their coverage and blended with the frame before.
- Where they cover a pixel, they replace that share of its image-based diffuse light, by the colour seen times the
  surface's diffuse colour. The rest of the environment's light stays, and ambient occlusion scales it when that is on.
  The diffuse colour is the factor that multiplies the environment's irradiance in the
  surface's ambient light: the base colour less the metal share, the occlusion map, the clear coat's attenuation and
  less the share of the surface's diffuse light that comes from behind it (``diffuseTransmission``). The light a translucent
  surface takes from behind is replaced too, by the light seen in front of it times the brightness of the light from behind
  over that from in front, so a surface covered on both sides loses both. A surface the environment lights from behind and not
  in front keeps the light from behind, as does the light from behind over twice the light in front.
- The estimate is a gather over what is on screen and not an integral over the hemisphere, so the light it adds is
  smaller than a lightmap's or a ray tracer's for the same room.

The filter gives each new frame a quarter of the result. A window that draws on demand keeps drawing after the camera or
a light changes, so that the filter settles: ``context.framesToConverge()`` asks for 13 more frames on OpenGL, where a
change in the scene with a still camera does not restart the count, and for 16 on WebGPU and Vulkan.

Limits: the first frame and a frame after a resize gather nothing; only what is on screen lends light; a surface that
moves lends its colour from where it was a frame ago; and the same limits on what writes the G-buffer apply as for
ambient occlusion. While the G-buffer is written, its attachment 1 holds the diffuse colour in place of object ids.

Light that comes from off the screen, from a surface that glows or from the far side of a room, is the scene
probe grid's, on all four APIs (``gi.sceneProbeGrid``, :ref:`probegrid-scene`): a grid over the scene's box captured a few probes a frame,
which lights the diffuse term where it covers a surface. The screen-space bounce light adds the detail of what is on
screen to it.

.. _ray-traced-gi:

Traced bounce light
-------------------

On ``api='vulkan'`` with ray queries, ``gi.method='rays'`` (environment ``OPENGLCONTEXT_GI``) takes the place of
``gi.method='screen'``: rays from each surface gather the diffuse light of what is on screen and of what is out of view, so an
interior is lit by the light that reaches it and not by an even ambient term. It reads the G-buffer and the colour of the frame
before, as the screen-space bounce light does, and the frame's ray scene as traced reflections do.

- Rays are traced against the ray scene from half the pixels of a half-size target each frame. A hit the screen showed a frame ago takes the colour it had; any other hit is lit where it is met, and
  the light it receives from the surfaces about it is read from an irradiance cache of probes about the camera. The rays are
  filtered and accumulated over frames.
- A ray that reaches nothing within ``gi.range`` (metres, default 30) brings the environment. A surface that nothing
  covers is lit exactly as the lit colour's environment term lights it without the option, so that the exposure of what is open to
  the sky does not change; a surface that something covers has less of the environment and more of what stands around it.
- It replaces the image-based diffuse light of the lit colour. The diffuse light left for ambient occlusion to scale is none
  where a ray was traced, so the occlusion of the diffuse light is part of the bounce light and is not applied twice.
- Light stored in the scene takes precedence. A surface with a lightmap or a light grid keeps that light as it is, and so does what a
  ``LightProbeGrid`` of the scene's own covers, by the share the grid lights it; the bounce light lights the surfaces that have none. A ray that
  meets a surface out of view does not read the light stored on it.
- ``gi.intensity`` multiplies the light gathered (default 1).
- A scene lit by glowing surfaces wants ``lights.emissive`` on: a small bright emitter is met by few rays, and the surfaces about it
  show that as grain unless it is a lamp.

Its fields, what it costs and what it leaves out are in :ref:`vulkan-ray-gi`.

.. _debug-view:

Debug views
-----------

``drawing.debugView`` (environment ``OPENGLCONTEXT_DEBUG_VIEW``) draws one input or term of the PBR lighting in place of the
lit colour, so the contribution that makes a pixel what it is can be read off the screen. ``off`` draws the scene;
the others are the names in ``renderoptions.DEBUG_VIEWS``:

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - View
     - What each pixel shows
   * - ``albedo``
     - The base colour after its texture and vertex colour.
   * - ``normal``
     - The shading normal in world space, each component halved and shifted by a half.
   * - ``roughness``, ``metallic``, ``occlusion``
     - The value as grey, from 0 black to 1 white; ``occlusion`` is the material's own occlusion map.
   * - ``shadow``
     - The share of the light facing the surface that its shadow maps let through, 1 white to 0 black. Blue is a
       surface no light faces.
   * - ``direct-diffuse``, ``direct-specular``
     - The punctual lights' diffuse and specular light, with shadows.
   * - ``ambient-diffuse``, ``ambient-specular``
     - The environment's, a lightmap's, a light grid's or a probe grid's diffuse light and reflection.

A term is drawn with the camera's exposure and the frame's tone curve, as the sum of the terms is, so a term compares
with the frame. An input is drawn as the number it is. The views cover surfaces lit by the PBR shader; a document's
Phong surfaces and unlit ones draw as they do with ``off``. Screen-space passes that follow the lit pass (ambient
occlusion, reflections, bounce light, temporal resolve) still run over the view, so switch them off to read the
terms alone.

The code of the views is part of the lit program only while a view other than ``off`` is named. Naming one, or
returning to ``off``, compiles the lit programs again at the next frame, so a frame drawn as the scene is runs a program
without it.

.. _lighting-lab:

Demo
----

``oglc-lighting-lab`` is the hall of ``oglc-mirrors`` with its marble floor polished and four metal spheres on
it. ``t`` steps through ``off``, ``taa`` and ``taau``, ``o`` switches ambient occlusion, ``r`` screen-space
reflections, ``[`` and ``]`` halve and double the occlusion radius, and ``m`` steps the render scale. The
command line sets the starting options (``--taa``, ``--ao``, ``--ssr``, ``--render-scale``).

Options
-------

The settings screen dims an option the graphics API or the driver cannot run and says why in its label (a context with
fewer than eight draw buffers, one that cannot render to floating-point targets, the WebGPU options in the parity
table). The same rules make the passes draw as if the option were off.

The environment variables and their defaults are in :doc:`environment`.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Default
     - Meaning
   * - ``quality.temporalAA``
     - ``off``
     - ``off``, ``taa`` or ``taau``.
   * - ``quality.renderScale``
     - 1.0
     - The fraction of the window's width and height a ``taau`` scene is drawn at, 0.25 to 1.0; the largest
       scale ``quality.adapt='resolution'`` uses.
   * - ``quality.adapt='resolution'``
     - off
     - Move the scale among 0.25, 0.35, 0.5, 0.588, 0.667, 0.8 and 1.0 by the GPU's frame time.
   * - ``quality.textureLodBias``
     - 0
     - Added to ``log2(renderScale)``, the bias material textures are sampled with; in ``taa`` it is the
       whole bias.
   * - ``occlusion.method``
     - ``off``
     - ``off`` or ``gtao``.
   * - ``occlusion.radius``
     - 0.6
     - How far an occluder reaches, in metres.
   * - ``gi.method='screen'``
     - off
     - Diffuse bounce light gathered from what is on screen.
   * - ``gi.method='rays'``
     - off
     - Diffuse bounce light traced by ray query (``api='vulkan'``), with ``gi.range`` (30 m),
       ``gi.rays`` (1 to 16 a traced pixel), ``gi.intensity`` (1) and ``gi.reference`` (0). See :ref:`vulkan-ray-gi`.
   * - ``reflections.method='screen'``
     - off
     - Reflections traced in the depth buffer.
   * - ``reflections.maxRoughness``
     - 0.6
     - Surfaces rougher than this take no screen-space reflection.

Helpers
-------

``OpenGLContext.passes.temporalaa`` holds the jitter sequence and the frame plan with no GL:
``halton``, ``ProjectionJitter`` and ``TemporalPlan``, which says what size a frame is drawn at, which
offset it takes, whether its history is usable and how many frames a still camera still wants.
``OpenGLContext.passes.dynamicresolution`` is the scale controller, and
``OpenGLContext.render.lodbias`` the registry of textures that take the mip bias. ``OpenGLContext.passes.normalcoding`` encodes unit
vectors as the two octahedral numbers the G-buffer stores.
