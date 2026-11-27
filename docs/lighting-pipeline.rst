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
       contextDefinition = ContextDefinition(temporalAA='taa')

``temporalAA`` (environment ``OPENGLCONTEXT_TAA``) is ``off``, ``taa`` or ``taau``. ``taa`` draws
each frame at the window's size with a jitter that cycles through 8 offsets, and the resolve blends
the frame into the history:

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

``taau`` takes the same path and draws at the window's size.

The image shown is the resolve's, tone-mapped as the frame is; the resolve turns on the same linear
HDR target bloom uses, so the lit passes write linear light whenever either option is on.

Limits
~~~~~~

- A window of one view is resolved. A window of several views or of layers is drawn without the
  option, and the log says so once.
- The history follows the camera. A shape that moves on its own leaves a short trail until the
  colour range cuts it away, unless the frame writes the G-buffer (``ambientOcclusion`` or
  ``screenSpaceReflections`` on): an opaque shape the PBR program draws one at a time then carries its own
  motion, the camera's and its own together, from its modelview of the frame before. Instanced shapes, skinned
  figures (whose pose a frame ago is not kept) and octahedral impostors are moved by the camera alone.
- A frame the resolve fails to draw is shown as drawn, and the option stays off from then on.
- Mirror, water and zone-capture views are drawn without jitter.

.. _ambient-occlusion:

Ambient occlusion
-----------------

``ambientOcclusion='gtao'`` (environment ``OPENGLCONTEXT_AO``) darkens the image-based light in creases,
under overhangs and at the foot of walls, where the sky and the environment cannot reach. It works from
the frame's depth and from a G-buffer the lit pass writes beside the colour (normal, roughness,
metallic, surface class, and the image-based diffuse and specular light each surface reflects before
occlusion). Direct light is not occluded.

- The search is ground-truth ambient occlusion (Jimenez et al., 2016): two screen-space slices through
  each pixel, six steps each way, at half the frame's resolution. It gives the visible fraction of the
  hemisphere above the pixel and its mean direction, the bent normal.
- The result is upsampled with a filter guided by depth and normal, so occlusion does not cross a depth edge.
- Diffuse light is scaled by the visibility, brightened for light surfaces by the multi-bounce
  approximation. Specular light is scaled by how much of the specular lobe the bent normal's visibility cone
  covers, so a metal surface in a fold stops reflecting the open sky.
- ``ambientOcclusionRadius`` (``OPENGLCONTEXT_AO_RADIUS``, metres, default 0.6) is how far an occluder
  reaches. Occlusion fades out over the outer 60 per cent of the radius.
- The slices turn from frame to frame, so a still camera under ``temporalAA`` converges on the full
  integral; without it the result carries a little noise.

Limits:

- Only an opaque draw with the PBR program writes the G-buffer. Terrain, vegetation, transparent surfaces,
  particles and other draws with a program of their own are not occluded and do not occlude.
- Clearcoat, sheen, transmission and the light of lamps and the sun are not occluded.
- A window of several views is drawn without it.
- While the option is on, mouse picking uses the region render path in place of the id attachment.
- The lit programs are compiled with the G-buffer outputs while the option is on, and compile again when
  it changes.

.. _screen-space-reflections:

Screen-space reflections
------------------------

``screenSpaceReflections`` (environment ``OPENGLCONTEXT_SSR``) gives glossy surfaces reflections of what is
on the screen, in place of the blurred environment probe where a ray finds something. It reads the same
G-buffer as ambient occlusion, and the colour of the frame before.

- One ray a pixel at half resolution: a GGX visible-normal sample of the surface's roughness, reflected about
  the surface, stepped through a nearest-depth pyramid of the frame (Hi-Z), so a ray crosses empty space in a few
  steps and takes single steps near a surface. A hit behind a surface by more than 0.5 m is the ray passing under
  it. A ray that comes back towards the camera or leaves the screen is a miss.
- The colour is the previous frame's, finished and before bloom and tone mapping, taken where the hit was a
  frame ago. A mirror facing a mirror gains a bounce a frame. Each sample's luminance is clamped at 32, so a
  bright sample does not grow through the frame to frame loop.
- The rays are filtered with their coverage, radiance and coverage together, over a radius that grows with
  roughness and is bounded by depth, normal and roughness, and blended with the frame before within the range
  of the rays around the pixel.
- Where the rays cover a pixel, they replace that share of its image-based specular light, weighted as the
  environment is weighted. What the probe still supplies is occluded by ambient occlusion when that is on; a
  reflection is not occluded.
- ``ssrMaxRoughness`` (``OPENGLCONTEXT_SSR_MAX_ROUGHNESS``, default 0.6): surfaces rougher than this take no
  reflection, fading out over the last fifth. A planar reflector keeps its mirror.

Limits:

- The first frame, a frame after a window resize and a frame after a failure have no previous colour and take
  no reflections.
- A shape that moves is reflected where it was a frame ago.
- Only what is on screen is reflected. A ray that leaves it falls back to the probe.
- Rays are not shared between neighbouring pixels.
- The same limits on what writes the G-buffer apply as for ambient occlusion.

.. _lighting-lab:

Demo
----

``oglc-lighting-lab`` is the hall of ``oglc-mirrors`` with its marble floor polished and four metal spheres on
it. ``t`` steps through ``off``, ``taa`` and ``taau``, ``o`` switches ambient occlusion, ``r`` screen-space
reflections, ``[`` and ``]`` halve and double the occlusion radius, and ``m`` steps the render scale. The
command line sets the starting options (``--taa``, ``--ao``, ``--ssr``, ``--render-scale``).

Options
-------

The environment variables and their defaults are in :doc:`environment`.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Default
     - Meaning
   * - ``temporalAA``
     - ``off``
     - ``off``, ``taa`` or ``taau``.
   * - ``renderScale``
     - 1.0
     - The fraction of the window's width and height the scene is drawn at, 0.5 to 1.0.
   * - ``textureLodBias``
     - 0
     - Added to the mip bias a scaled frame applies to material textures.
   * - ``ambientOcclusion``
     - ``off``
     - ``off`` or ``gtao``.
   * - ``ambientOcclusionRadius``
     - 0.6
     - How far an occluder reaches, in metres.
   * - ``screenSpaceReflections``
     - off
     - Reflections traced in the depth buffer.
   * - ``ssrMaxRoughness``
     - 0.6
     - Surfaces rougher than this take no screen-space reflection.

Helpers
-------

``OpenGLContext.passes.temporalaa`` holds the jitter sequence and the frame plan with no GL:
``halton``, ``ProjectionJitter`` and ``TemporalPlan``, which says what size a frame is drawn at, which
offset it takes and whether its history is usable. ``OpenGLContext.passes.normalcoding`` encodes unit
vectors as the two octahedral numbers the G-buffer stores.
