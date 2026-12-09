.. _guide-simplifications:

Simplifications
===============

.. rst-class:: introduction

Some passes of the frame look unneeded, two look mergeable, and some write a resource that nothing reads. This page lists them with where each is, why it
looks unneeded, what it would save and what the change would risk. Notes 2, 5, 8 and 10 are made and note 1 is the option ``rayTracedMaskLights`` 8;
each of those says what it measured. The others are not made. A saving marked "not measured" is an upper bound read off the
cost tables or worked out from the sizes. The same notes are in ``plans/FRAME-SIMPLIFICATION.md`` with their status.

How the savings are estimated
-----------------------------

- A saving in milliseconds of GPU time is the measured time of the pass or passes concerned, from ``plans/VULKAN-GPU-TIME.md`` (the hero path at
  3840 by 2160 drawn from 1920 by 1080, a Radeon 8060S, 2026-12-08), where the change removes the pass, or a bandwidth figure where it removes
  a read or a write: a texture of RGBA16F at 1920 by 1080 is 16.6 MB, and the card moves about 250 GB/s, so one such read or write takes
  about 0.07 ms. The profile of :ref:`guide-performance-hero` gives the same passes on a moving camera: the prepass 0.49 ms, the sampled shadows' filter
  0.43 ms, the motion pass 0.20 ms, the fog 0.58 ms and the blended surfaces 0.57 ms.
- A saving in CPU time is the 45 microseconds a pass costs the thread to record (``docs/vulkan.rst``, :ref:`vulkan-speed`).
- "Exact" says the picture does not change, bit for bit or to the rounding of the format. "Cheap" says the change is a few lines in one file.

Priority
--------

The table orders the notes by the largest saving each could give. Each figure is a bound read off a measured pass time or worked out from sizes; the notes that are made give their measured saving in their text.

.. list-table::
   :header-rows: 1
   :widths: 5 36 14 12 12 21

   * -
     - Note
     - Saving
     - Exact
     - Cheap
     - Where
   * - 1
     - Lights past the mask's four channels are traced in the lit pass
     - up to 1.2 ms
     - no
     - no
     - ``webgpurayshadows.py``, ``_lit_shadows.slang``
   * - 2
     - Tile lists with no depth range
     - 0.3 to 0.7 ms
     - yes
     - no
     - ``light_bin.slang``
   * - 3
     - Three applies of the corrections
     - 0.2 to 0.4 ms, 0.1 ms CPU
     - yes
     - no
     - ``ssr_apply``, ``ssgi_apply``, ``ao_apply``
   * - 4
     - Idle probes of the irradiance cache
     - 0.4 to 0.9 ms
     - no
     - no
     - ``rt_gi.slang``
   * - 5
     - The prepass shades what only discards
     - up to 0.5 ms
     - yes
     - yes
     - ``webgpupass.py``, ``pbr_lit.slang``
   * - 6
     - The four filter passes of the sampled shadows
     - 0.1 to 0.35 ms, 0.14 ms CPU
     - yes
     - no
     - ``rt_shadow_filter.slang``
   * - 7
     - Fog cells read the surface depth sixteen times
     - up to 0.55 ms
     - yes
     - yes
     - ``fog_inject.slang``
   * - 8
     - The motion pass shades before it shifts
     - up to 0.2 ms
     - yes
     - yes
     - ``_lit_motion.slang``
   * - 9
     - Ambient light stored with an unused alpha
     - 0.1 ms
     - no
     - no
     - ``webgpugbuffer.py``
   * - 10
     - The bounce light builds the whole depth pyramid
     - 0.05 ms, 0.36 ms CPU
     - yes
     - yes
     - ``webgpuraygi.py``
   * - 11
     - The second outputs of the apply passes
     - 0.07 to 0.15 ms where occlusion is off
     - yes
     - yes
     - ``webgpureflections.py``, ``webgpugi.py``
   * - 12
     - Two blended runs and their composites
     - up to 0.1 ms
     - no
     - no
     - ``webgpupass.py``, ``oit.slang``
   * - 13
     - The pyramid's nine reduce passes
     - 0.4 ms CPU
     - yes
     - no
     - ``hiz.slang``

The notes
---------

1. Lights past the mask's four channels are traced in the lit pass
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The shadow mask (``rt_shadow_mask:mask_fragment``) traces the first four lights that cast, into four channels. ``OWN_RAYS`` in
``webgpurayshadows.py`` is eight, so the lights five to eight trace their shadow ray in the lit pass, ahead of the material's arithmetic.
Three paths decide "is this light visible from this pixel": the mask, the lit pass's own rays and the sampled shadows. The measured cost
is in ``plans/VULKAN-GPU-TIME.md``: with four own-ray lights in place of eight the lit pass takes 5.2 ms in place of 6.4 ms, 1.2 ms less, and
lights five to eight are then sampled. That figure includes the change in the picture, so it is not the saving of moving the four rays to a second
mask texture, which keeps the picture. The lit pass would hold no ray query registers, and the second mask would take its rays at one pass's overhead
plus the rays themselves. Risk: a second RGBA8 texture and a bind slot, and the rays' cost moves to the mask without leaving the frame.
Made as the option ``rayTracedMaskLights`` 8: the mask's second texture holds lights five to eight and the lit pass traces none. It takes 0.33 ms from the hero's
lit pass and mask together (``plans/VULKAN-GPU-TIME.md``), and the mask, which finds the surface from the depth, shadows those lights a little differently
from the surface's own rays, past the noise of a still, so four stays the default.

2. Tile lists with no depth range
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``light_bin.slang`` lists a light in the tiles of its screen rectangle. The hero lists 142 to 153 lights in a tile of which 53 reach a pixel there.
A pixel of the lit pass shades its strongest lights, its chosen lights and the lights with a ray, so the long lists do not set its cost. The passes that
walk a whole list do: the blended surfaces, the water and the rain (0.5 ms in the hero and 1.0 ms in the bridge, per the plan). Binning by the depth range of a
tile as well as its rectangle gives lists of about a third of the length (the plan's estimate). The saving is two thirds of those passes' walk,
0.3 to 0.7 ms. It is exact because a light outside a tile's depth range has zero attenuation at every pixel of the tile. The change needs a depth range for each
tile, which is a reduction of the prepass depth before the bin, and so a pass. Made with the far side of the range alone (a light behind a tile's farthest
surface; one in front of its nearest may still light a blended surface or the water): 0.13 to 0.18 ms of the quay and nothing measurable on the hero,
whose tiles reach the sky or the far street.

3. Three applies of the corrections
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The reflections' apply, the bounce light's apply and the occlusion's apply each read the lit colour and write a corrected colour of the same size, and each reads
the G-buffer. At 1920 by 1080 each moves the RGBA16F colour twice (33 MB, 0.13 ms) beyond the G-buffer reads. One pass that reads the three filtered results and
writes the colour once saves two reads and two writes, 66 MB or 0.26 ms, and two pass records, 0.09 ms of CPU. The formulas do not commute: the occlusion's apply
removes occlusion from the ambient light that the other two leave uncovered (``reflections.specular``, ``gi.diffuse``), so a merged pass has to keep their order
inside one shader. Risk: moderate, because the three modules and their tests change together, and the options that are off make the merged shader take three
variants. The 1.1 ms of the plan's "applies of the corrections" is the time of the passes themselves; the saving is the colour's traffic, not that time.

4. Idle probes of the irradiance cache
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The cache's pass (``rt_gi:cache_fragment``) sends a ray for each texel of each face of each probe of its window, 98,304 rays a frame, whether or not a pixel or a hit
read the probe that frame. Updating only the probes read within the last frames saves part of the cache column of the cost table (0.37 to 0.93 ms). It is not exact:
a probe read for the first time holds an old value, and the update of a probe that comes into use needs a request pass. Not measured.

5. The prepass shades what only discards
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The prepass runs a fragment stage for each draw that is not a run of the static store. A single draw or an instanced group of opaque surfaces uses
``fragment_depth_cutout`` (``fragment_instanced_depth_cutout``), which evaluates the material with the lights skipped so as to discard where the lit pass
would. Only the store's runs know they have no cutout (``Draw.cutout``). A draw with no alpha-masked material needs the vertex stage alone. The prepass takes
0.5 ms of the hero path (the plan), which is the bound. Exact and cheap, since the material's own record says whether it can discard. Made (``Draw.discards``):
0.12 ms of the garden's prepass and motion pass, whose prepass is mostly the canopy's masked cards.

6. The four filter passes of the sampled shadows
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``rt_shadow_filter`` runs at steps 1, 2, 4 and 8 as four render passes at half size (``FILTER_STEPS``). Each pass is recorded (45 microseconds) and reads the
depth, the source and the normals of its neighbourhood again. One compute dispatch with shared memory would read each texel once and write the result once:
the filter's 0.35 ms (the plan) is the bound, and 0.14 ms of CPU the certain part. The change is exact only if the shared tile reaches the 15 pixels
the four steps reach, which needs a halo of 15 texels and so a tile that is mostly halo; a separate pass for the last step or two keeps the tile small.

7. Fog cells read the surface depth sixteen times
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In ``fog_inject.slang`` the function ``surface_depth(column)`` reads sixteen depths and each of the 64 cells of a column calls it, 14.4 million loads for the 160
by 88 grid against 0.23 million if the column were read once. The reads share cache lines, so the saving is smaller than the arithmetic. A pass that writes the
depth of each column into a 160 by 88 R32F texture before the grid pass makes the reads one for each column. Exact, cheap, and the fog's whole cost (0.55 ms) is the bound.

8. The motion pass shades before it shifts
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``encode_motion`` draws the shapes that moved with the lit shader's fragment entries ``fragment_motion``, which call ``shade`` before ``motion_shift`` so as to
discard where the lit draw does. A draw with no alpha-masked material needs no shading. The pass is 0.2 ms on the hero path, which is the bound.
Exact and cheap for the same reason as note 5. Made with note 5 (``fragment_motion_shift``).

9. Ambient light stored with an unused alpha
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``gbuffer.ambient-diffuse`` and ``gbuffer.ambient-specular`` are RGBA16F, 8 bytes a sample, with nothing in alpha. A packed 11-11-10 float format halves them. The
device formats of ``render/device.py`` have none, so the change adds a format to the interface and to each device. Written once and read by the three corrections,
the pair moves about 33 MB less at 1920 by 1080, 0.13 ms. An 11-bit float has no sign and 6 bits of mantissa (a 10-bit one has 5), which for ambient light is the risk, so the change is not exact.

10. The bounce light builds the whole depth pyramid
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``WebGPURayGI.apply`` calls ``self._hiz.step(frame, depth)``, which builds every level. ``rt_gi.slang`` declares the pyramid and does not read it:
``previous_depth`` is level 0 of the pyramid of the frame before. ``step(frame, depth, full=False)`` builds the first level only, which is what
the traced reflections ask for. With the screen-space reflections off, nothing reads the upper levels, and nine reduce passes at 1080p are recorded for nothing: 0.05 ms of
GPU time (the pyramid column of the cost table) and 0.36 ms of CPU. Exact and cheap. Made: the bounce light asks for the first level alone.

11. The second outputs of the apply passes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``ssr_apply`` writes ``reflections.specular`` and ``ssgi_apply`` writes ``gi.diffuse`` beside the corrected colour (two attachments of RGBA16F). Only the
occlusion's apply reads them, as the ambient light it corrects. With ``ambientOcclusion`` off each write is 16.6 MB at 1080p for nothing, 0.07 ms apiece. A
variant with one attachment is exact; the debug targets of the two textures are then absent in that configuration.

12. Two blended runs and their composites
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The recorded frame has two weighted runs of blended surfaces, each with its composite (``oit:compose_fragment``), because the rain, which blends in
order, is drawn between them (``plan_steps``). A frame with no rain has one run. Drawing the rain after the weighted runs changes the order of what
blends over what, so the picture changes where rain falls in front of glass. The composites cost about 0.07 ms at 1080p, scaled by pixel count from a profile of the passes at 2784 by 1566. Not exact.

13. The pyramid's nine reduce passes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``hiz:hiz_reduce`` is a render pass for each level above the first, nine at 1080p. A single compute dispatch that reduces several levels through shared memory
(a single-pass downsampler) records one pass. The GPU time is small (0.05 ms); the saving is 0.36 ms of CPU. Exact. The change adds a compute pipeline to a pass that is
all fragment passes today.

Looked at and left
------------------

- The bloom's twelve passes are two (the five blurs are one kernel, ``passes/bloomkernel.py``). The bright pass drawn from the picture before the upscale takes
  0.34 ms to 0.11 ms and adds 0.1 ms to the composite, for no change in the frame (``plans/VULKAN-GPU-TIME.md``).
- The temporal resolve's second ``exp`` for each of the 16 taps changed nothing (1.17 ms before and after); the same plan lists the lit pass's
  arithmetic variants that made no difference. The resolve's 3 by 3 colour box and its 16-tap gather read overlapping texels, and a merge is not measured.
- ``OPENGLCONTEXT_INSTANCE_CLUSTER_CULL`` is read by the GL flat pass (``passes/flateffects.py``) and by no device pass. On ``api='vulkan'`` it does nothing.
- ``select_hash`` in ``_light_select.slang`` and ``pcg_hash`` in ``_ray_shadow.slang`` are the same function, written twice. One include removes the second;
  the top-two and reservoir logic of the light choice is also written in three places (``offer_sampled``, ``offer_light``, ``offer_to_selection``).
  These are complexity only.
- ``ssr_resolve.slang`` and ``ao_resolve.slang`` hold near copies of the neighbourhood filter and the history clamp, with different weights. One shared
  include saves about sixty lines and not a millisecond.
- ``BounceSettling`` and ``RayFilter.SETTLE`` are two counters of frames since the scene changed, combined with ``max``. One counter would do.
- The skinned figures are not in the ray scene and no structure is built with the allow-update flag, so a refit is not possible yet
  (``plans/RT-REALTIME-PARITY.md`` lists skinned meshes as open).
