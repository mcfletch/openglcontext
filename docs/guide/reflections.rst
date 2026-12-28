.. _guide-reflections:

Reflections and occlusion
=========================

.. rst-class:: introduction

Two corrections follow the lit pass of a Vulkan frame: one puts what a glossy surface reflects into its specular light, the other
takes out of the ambient light what the surroundings hide from it. Both read the G-buffer the lit pass writes and both estimate their term at half the
frame's size. Each has a screen-space form that reads the depth buffer and a traced form that asks the ray scene.

The specular term and the visibility integral are both estimated by sampling. The passes spend one ray for each 2 by 2 pixels of the
frame, so their output is noisy, and the filters and the frame history turn it into a picture. Read :doc:`frame` first for the order of the
whole frame, and :doc:`lighting` for the lit pass that writes the G-buffer. The terms used here (ray scene, thinned copies) are in the
:ref:`glossary <guide-glossary>`.

Overview
--------

The passes of this chapter, in the order they run in a frame. Sizes are relative to the render size. A traced pass replaces the
screen-space pass printed on its line.

.. list-table::
   :header-rows: 1
   :widths: 16 20 24 20 20

   * - Pass
     - Shader
     - Reads
     - Writes
     - Debug target
   * - depth pyramid
     - ``hiz.slang``
     - the frame's depth
     - R32F, half size, a full mip chain
     - ``hiz.pyramid``
   * - reflection trace
     - ``ssr_trace.slang`` or ``rt_reflect.slang``
     - depth, normal, surface, pyramid, the frame before
     - RGBA16F, half size
     - ``reflections.traced``
   * - reflection filter
     - ``ssr_resolve.slang``
     - the traced rays, the filtered rays of the frame before
     - RGBA16F, half size
     - ``reflections.filtered``
   * - reflection apply
     - ``ssr_apply.slang``
     - the lit colour, the G-buffer, the filtered rays
     - two RGBA16F, full size
     - ``reflections.corrected``, ``reflections.specular``
   * - occlusion search
     - ``gtao.slang`` and ``ao_denoise.slang``, or ``rtao.slang``
     - depth, normal, surface
     - RGBA8, half size
     - ``occlusion.rays`` (traced only)
   * - occlusion filter
     - ``ao_resolve.slang`` (traced only)
     - the rays, the filtered occlusion of the frame before
     - RGBA16F, half size
     - ``occlusion.occlusion``
   * - occlusion apply
     - ``ao_apply.slang``
     - the colour, the G-buffer, the occlusion
     - RGBA16F, full size
     - ``occlusion.corrected``

The Python is in ``OpenGLContext/passes/device/screenreflections.py``, ``rayreflections.py``, ``screenocclusion.py``,
``rayocclusion.py`` and ``rayfilter.py``. The shaders are in ``OpenGLContext/shaders/slang/``. ``DeviceScreen.encode_screen_space``
in ``devicepass.py`` calls them. The GL passes that do the same jobs are described under :ref:`guide-reflections-alternatives`.

.. _guide-reflections-theory:

The specular term
-----------------

A surface seen from direction :math:`v` returns the light that arrives from every direction :math:`l` of the hemisphere above it,
weighted by its reflectance function :math:`f_r` and the cosine of the angle to the normal:

.. math::

   L_o(v) = \int_\Omega f_r(l, v)\, L_i(l)\, (n \cdot l)\, d\omega_l

The reflectance splits into a diffuse part and a specular part. The specular part of a microfacet surface is

.. math::

   f_s(l, v) = \frac{D(h)\, F(v \cdot h)\, G(l, v)}{4\, (n \cdot l)\, (n \cdot v)}, \qquad h = \frac{l + v}{\lVert l + v \rVert}

:math:`D` is the distribution of the surface's microscopic normals, :math:`F` is Fresnel reflectance and :math:`G` is the share of
the microsurface that light and eye both see. The engine's :math:`D` is GGX (Walter et al. 2007), with :math:`\alpha = \text{roughness}^2`:

.. math::

   D(h) = \frac{\alpha^2}{\pi\, \big((n \cdot h)^2 (\alpha^2 - 1) + 1\big)^2}

A mirror has :math:`\alpha = 0`: the lobe of :math:`f_s` is one direction, the reflection :math:`r` of :math:`v` about :math:`n`. A rough
surface spreads the lobe around :math:`r`. The example ``reflections_lobe.py`` samples the lobe and measures its width: for a view
30 degrees from the normal, the median reflection is 1.1 degrees from the mirror direction at roughness 0.1 and 37.1 degrees at roughness 0.6.
Roughness blurs a reflection because each pixel averages :math:`L_i` over that cone.

Estimating the integral
~~~~~~~~~~~~~~~~~~~~~~~

A Monte Carlo estimate draws directions :math:`l_k` with density :math:`p(l_k)` and averages :math:`f_s L_i \cos\theta / p`. The variance
falls when :math:`p` follows the integrand. For a glossy lobe the engine samples the normals :math:`h` that the viewer can see (Heitz 2018),
with density

.. math::

   D_v(h) = \frac{G_1(v)\, \max(v \cdot h, 0)\, D(h)}{n \cdot v}

and reflects the view about each sample: :math:`l = 2 (v \cdot h) h - v`. A sampled ray has weight
:math:`f_s \cos\theta_l / p(l) = F\, G_2 / G_1`, which stays between 0 and 1. The sampler is the function ``sample_visible_normal``
in ``_visible_normal.slang``, and ``reflections_lobe.py`` holds a NumPy copy. Its histogram of sampled normals matches :math:`D_v` integrated
numerically to within 0.0024 of a bin's share (24 bins, 200,000 samples, six views and roughnesses; ``test_guide_reflections.py``).

A sampled ray can point below the surface, because the mirrored normal of a grazing view may lie under the horizon. The trace gives such a ray
no reflection (``if (dot(r, n) <= 0.0) return float4(0.0)``). The share of rays lost is 11.5% at 30 degrees and roughness 0.6, and 8.0% at 75 degrees,
by the same example.

.. literalinclude:: examples/reflections_lobe.py
   :language: python
   :pyobject: sample_visible_normal
   :lineno-match:
   :caption: docs/guide/examples/reflections_lobe.py, sample_visible_normal

Run it: ``python docs/guide/examples/reflections_lobe.py``. The table it prints has the histogram error, the median spread and the discarded
share for views at 30 and 75 degrees.

The split-sum approximation
~~~~~~~~~~~~~~~~~~~~~~~~~~~

One ray per 4 pixels is too few to estimate :math:`F\, G_2 / G_1` as well, so the engine takes the Fresnel and shadowing factor out of the
sum. The split-sum approximation (Karis 2013) writes the integral as a product of two averages:

.. math::

   \int f_s\, L_i \cos\theta\, d\omega \;\approx\; \underbrace{\bar L(r, \alpha)}_{\text{mean radiance over the lobe}} \cdot
   \underbrace{(F_0\, A(n \cdot v, \alpha) + F_{90}\, B(n \cdot v, \alpha))}_{\text{the lobe's albedo}}

:math:`A` and :math:`B` are a two-dimensional function of the lobe's directional albedo, which the lit pass reads from a table texture or computes with the fit ``env_brdf_approx``. The
traced rays estimate :math:`\bar L`. The second factor is the lit pass's own value, written to the G-buffer.

.. figure:: ../images/frame/gbuffer.specular-weight.jpg
   :alt: The G-buffer's specular weight of the showcase hero frame

   ``gbuffer.specular-weight``: what the specular lobe multiplies the radiance arriving along the reflection by. It is the lobe's albedo
   :math:`F_0 A + F_{90} B`, near 0.04 on a dielectric seen face on and near 1 on a polished metal and at grazing angles.

The G-buffer's share
~~~~~~~~~~~~~~~~~~~~

The lit pass writes six attachments (``OpenGLContext/passes/device/gbuffertargets.py``). Three matter here.

* ``gbuffer.surface`` (RGBA8) holds roughness, metallic, the surface class over 255 and the base colour's luminance. The class decides
  what a pass does with the pixel: 0 is nothing drawn, 1 is a lit surface, 5 is a planar mirror. The reflection passes treat classes
  1 to 4 as surfaces to correct and leave the others as they are.
* ``gbuffer.ambient-specular`` (RGBA16F) holds the image-based specular light, :math:`\bar L_\text{probe} \cdot W` times the exposure.
* ``gbuffer.specular-weight`` (RGBA8) holds :math:`W = F_0 A + F_{90} B`.

The lit pass sets :math:`W` as ``ibl_weight`` in ``_lit_shade.slang`` and writes it to ``g_weight``. A clear coat adds its own reflection
to the weight, and the normal and roughness written for a coated surface are those of the lobe the two layers make together. The
reflection pass then needs no knowledge of materials: it replaces :math:`\bar L_\text{probe}` with a traced :math:`\bar L` and multiplies by the
weight the surface already carries.

.. _guide-reflections-hiz:

The depth pyramid
-----------------

A screen-space ray travels through the depth buffer. The straightforward march tests one texel of the depth for each step along the ray,
and a ray that crosses 1,000 texels takes 1,000 tests. A depth pyramid (Uludag 2014) shortens that. Counting the depth itself as level 0, level :math:`n` holds, for each
:math:`2^n \times 2^n` block of the depth, the least depth in the block. A ray whose depth is nearer than a block's least depth cannot meet
anything inside the block, so it crosses the whole block in one step.

``DepthPyramid`` in ``screenreflections.py`` builds the pyramid with ``hiz.slang``: one render pass for each level, a full-screen triangle each.
Level 0 of the engine's texture is half the depth's size and holds the 2 by 2 minimum of the depth. Every level above reduces the level below it.
A 1920 by 1080 frame has a pyramid of 960 by 540 down to 1 by 1, which is ``level_count`` = 10 levels.

.. literalinclude:: ../../OpenGLContext/shaders/slang/hiz.slang
   :language: hlsl
   :start-at: Footprint footprint(int2 pixel
   :end-at: return box;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/hiz.slang, the texels a pyramid texel covers

An odd-sized parent has a last row or column that no texel of the next level starts at. The last texel of the level takes it, so no depth
is left out of the minimum. The pyramid's rows are counted from the bottom, as the march counts them. Every other texture's rows run from
the top.

.. literalinclude:: ../../OpenGLContext/passes/device/screenreflections.py
   :language: python
   :pyobject: DepthPyramid._record
   :lineno-match:
   :caption: OpenGLContext/passes/device/screenreflections.py, DepthPyramid._record

``_record`` renders each level into one mip of the same texture. Level 0 binds the depth, every other level binds the previous mip of the pyramid.
A frame whose passes read no level above 0 makes only that level (``build(full=False)``), and ``complete`` adds the rest where a pass asks.

Two pyramids exist at once. ``HiZPair`` holds the pyramid of this frame and the one of the frame before, and swaps them each frame. The first
``step`` of a frame builds the pyramid, and every other screen-space pass of the frame (the reflections and the screen-space bounce light)
is answered what that call made.

.. literalinclude:: ../../OpenGLContext/passes/device/screenreflections.py
   :language: python
   :pyobject: HiZPair.step
   :lineno-match:
   :caption: OpenGLContext/passes/device/screenreflections.py, HiZPair.step

The pyramid of the frame before serves one purpose: the trace asks whether the surface at a hit was the surface there a frame ago. It reads
only level 0 of it. A frame whose reflections are traced by ray query builds only level 0 of its own pyramid too, because the trace does
not walk the pyramid (``self._hiz.step(frame, depth, traced_frame is None)``).

.. figure:: ../images/frame/hiz.pyramid.jpg
   :alt: Level 0 of the nearest-depth pyramid of the showcase hero frame

   ``hiz.pyramid``: the nearest depth of each 2 by 2 block of the depth, the first level of the pyramid. A block that holds both a near edge
   and the far plane shows the near depth, so silhouettes grow by one half-size texel.

The march in NumPy
~~~~~~~~~~~~~~~~~~

``reflections_hiz_march.py`` ports ``march_pyramid`` of ``_ssr_march.slang`` to NumPy. The next section explains the algorithm. The script also
holds a march that visits every cell of the full-size depth, and compares the two on random depth fields.

.. literalinclude:: examples/reflections_hiz_march.py
   :language: python
   :pyobject: march_pyramid
   :lineno-match:
   :caption: docs/guide/examples/reflections_hiz_march.py, march_pyramid

Run it: ``python docs/guide/examples/reflections_hiz_march.py``. Output for 300 rays on each depth field (seed 3):

.. code-block:: text

   size  agree   hit   pyramid steps   cells visited
     64  100.0%  56.0%           10.6            11.2
    128  100.0%  56.3%           16.7            32.9
    256  100.0%  55.3%           19.8            67.0
    512  100.0%  56.3%           25.0           139.8

The two marches name the same cell for every ray. The cells the plain march visits grow with the depth's width, and the pyramid march's steps grow
by about 5 for each doubling (``test_guide_reflections.py`` holds the agreement and the ratio).

.. _guide-reflections-trace:

The screen-space trace
----------------------

``ssr_trace.slang`` draws one ray for each pixel of a half-size target. The pixel stands for one corner pixel of its 2 by 2 block of the frame.
The pass skips a pixel (and writes zeros) where:

* there is no frame before (``ssr.history.x < 0.5``),
* the surface class is not 1 to 4 (a planar mirror is class 5 and keeps its mirror),
* the depth is the far plane,
* the roughness is above ``reflections.maxRoughness``.

A pixel that passes gets a reflected ray: the view direction mirrored about a visible normal of the lobe (``sample_reflection`` in
``_visible_normal.slang``). The point of the unit square it draws the normal from comes from two sources, an interleaved gradient noise value
for the pixel (Jimenez 2014) and the R2 low-discrepancy sequence (Roberts) advanced each frame.

.. literalinclude:: ../../OpenGLContext/shaders/slang/_visible_normal.slang
   :language: hlsl
   :start-at: float2 low_discrepancy_sample
   :end-at: return frac(offset
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_visible_normal.slang, the point a pixel samples in a frame

Neighbouring pixels start at different offsets that gradient noise spreads evenly, and one pixel's samples over successive frames cover the
square more evenly than independent random numbers do. The frame number is ``number % 64``. The filter and the frame history then average
those samples.

The walk through the pyramid
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ray becomes a segment in screen space ``(x, y, depth)``, from the surface to where the ray leaves the reach (100 m by default) or the
near plane. ``march_pyramid`` (Uludag 2014) walks it.

.. literalinclude:: ../../OpenGLContext/shaders/slang/_ssr_march.slang
   :language: hlsl
   :start-at: bool march_pyramid
   :end-before: #endif
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_ssr_march.slang, march_pyramid

The loop works on the cell the ray is in at a level. Level 0 of the traversal is the full-size depth and level :math:`n` is pyramid level
:math:`n-1`.

* The march begins at the boundary of the level-2 cell (4 by 4 texels) that holds the start of the segment.
* If the ray is in front of the cell's nearest depth, it moves along its own line to that depth. Where that stays in the cell, the march
  descends one level. Where it crosses the cell's boundary, the march puts the ray on the boundary and goes up two levels before it descends one.
* A ray whose depth is already past the cell's nearest depth descends.
* The march hits when it descends below level 0 inside the screen. It misses when the ray leaves the screen, reaches the far plane, passes
  the segment's end or takes ``ITERATIONS`` = 48 steps (the shader's loop bound is 64).

After the march the trace tests the hit. A ray under a surface by more than ``thickness`` (0.5 m by default) is a ray passing beneath it and
counts as a miss. The colour comes from the frame before: the hit's eye-space point goes through ``eye_to_previous`` to the clip space of the frame
before, and the picture there is sampled.

.. literalinclude:: ../../OpenGLContext/shaders/slang/ssr_trace.slang
   :language: hlsl
   :start-at: // A hit behind a surface by more than its thickness
   :end-at: return float4(radiance * coverage, coverage);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/ssr_trace.slang, the test and the colour of a hit

Two tests keep a stale picture out. The reprojected point must lie on the previous screen. The previous depth at that point (the pyramid's
level 0 of the frame before) must be within ``thickness`` of the hit's own, so a surface that was uncovered or has since moved is not
reflected. The sampled colour is clamped to a luminance of 32, which stops one bright sample from growing through the loop that feeds each
frame's picture to the next. The coverage fades to 0 over the outer 8% of the screen. The output is the radiance multiplied by the coverage
in RGB and the coverage in alpha.

.. figure:: ../images/frame/reflections.traced.jpg
   :alt: The traced reflection colour of the showcase hero frame at half size

   ``reflections.traced``: the colour each pixel found along its reflected ray, and its confidence. Black pixels found nothing, or belong to
   surfaces the pass skips.

Why the frame before is the colour source
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The lit colour of the current frame is not finished when the reflections are traced: the pass is what finishes it. The frame before
is complete, with its shadows, reflections and bounce light, so a hit that was on screen then has its full lighting. The cost is a one-frame
lag and the loss of anything that was not on screen. A mirror facing a mirror gains one bounce each frame. The frame before is a
``ColorHistory``: ``remember`` copies the HDR colour of the finished frame (before bloom and tone mapping) at the size it was shown, and
``eye_to_previous`` gives the matrix from this frame's eye space to the previous clip space. The same history serves the screen-space bounce
light.

Tests of the screen-space path are in ``tests/unit/backends/webgpu/test_webgpu_screen_space_reflections.py`` (the pyramid's values, a floor that shows a stripe,
no reflection past the roughness limit, no history on a first frame) and ``test_screen_space_reflections_frame.py`` (the options on a
device that cannot render to R32F).

.. _guide-reflections-traced:

Traced reflections
------------------

On a device with ray queries and a table of at least 1,024 textures (``rayreflections.supported``), ``reflections.method='rays'`` replaces
the walk through the pyramid with a ray query against the frame's ray scene (:doc:`ray-scene`). The filter and the apply are unchanged.
``OPENGLCONTEXT_REFLECTIONS=rays`` sets the default of the field. The reference page is :ref:`vulkan-ray-reflections`.

``RayReflections`` in ``rayreflections.py`` records ``rt_reflect.slang``. A traced pixel passes the surface class, depth and roughness
tests of a screen-space pixel (it needs no frame before) and draws the same visible-normal sample. It starts the ray off the triangle's own
normal in place of the shading normal, since a normal map's tilt can ask for a ray under the triangle, which would start inside the surface.
The start offset is at least 0.001 times the depth, because depth buffer precision falls with distance.

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_reflect.slang
   :language: hlsl
   :start-at: float3 flat_normal = resolved_normal(
   :end-at: return float4(radiance, 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_reflect.slang, the ray and its hit

A hit that was on screen a frame ago takes the colour it had (``drawn_before`` in ``_rt_scene_hit.slang``, the test of the screen-space path
applied to the ray's hit). Any other hit is shaded where it lies. A miss in the screen-space trace means "not found on screen" and writes
coverage 0: the surface keeps the environment it was lit with. A miss in the traced pass means the ray left the scene, and writes the sky in the
ray's own direction with coverage 1: the environment the surface was lit with is the sky averaged over its whole lobe, directions the scene
blocks included.

With ``reflections.rayShare`` 2 half the pixels trace a frame, in a checkerboard that swaps each frame. ``compact_trace_compute`` writes the traced
pixels of a row side by side into a target half as wide, so that every lane of a wave traces, and ``expand_compute`` puts them in their places and
writes -1 in alpha for the others, which ``ssr_resolve`` leaves out of its sums and fills from the pixels about them and the frames before.

Shading a hit
~~~~~~~~~~~~~

``shade_hit`` in ``_rt_scene_hit.slang`` reads the hit record of the placement the ray met (:doc:`ray-scene`) and the textures of a table of
``HIT_TEXTURES`` = 1,024 entries (the first is white, so 1,023 are usable; a frame with more leaves the extra maps out and logs it). It sums:

* the emission,
* the environment's diffuse light times the albedo, and the environment's specular light (prefiltered cube map) times the lobe's albedo,
* each light that reaches the point, with Lambert diffuse and a GGX specular lobe.

A frame with 8 lights or fewer lights a hit with all of them. A frame with more uses the 3 lights that give the point the most light and 2 chosen
among the rest by weight, each standing for its share (``SELECT_TOP`` = 3, ``SELECT_PICKS`` = 2 in ``rt_reflect.slang``; see
:ref:`vulkan-light-selection`). The choice weighs every light that can reach the hit. In a frame of 64 lights or more those are found in a grid: a
compute pass (``light_grid.slang``, ``passes/device/raylightgrid.py``) lists for each of at most 4096 cells in eye space the lights whose range or radius
reaches it, a bit a light, and the hit walks the bits of its cell in the order of the light buffer. A light that gives a point nothing is not weighed in
either case, so the picture is the same. A light that has a ray of its own gets a shadow ray from the hit. The weather wets the hit as it wets the
surfaces on screen: ``wet_surface`` changes the albedo, the roughness and, in a puddle, the normal. The texture level a hit reads is chosen from
the ray's footprint, which widens with the distance from the camera and with the lobe's roughness.

A ray from a surface of roughness 0.25 or more meets the thinned copies of alpha-masked meshes, which have no leaf shapes, because the lobe is too wide to show them.
A traced sample's luminance is limited to 12 (``limited_sample``), against 32 for the screen-space path, so a firefly does not carry through
the filter and the history.

.. figure:: ../images/frame/compare-reflections.jpg
   :alt: The showcase hero with the environment alone, with screen-space reflections and with traced reflections

   ``compare-reflections``: environment only, ``reflections.method='screen'``, ``reflections.method='rays'``. Look at reflections of objects that are
   out of view or hidden behind others: the screen-space picture has the environment there.

.. figure:: ../images/frame/compare-reflections-crop.jpg
   :alt: A crop, enlarged twice, of the three reflection pictures

   A crop, enlarged twice, of the same three pictures.

.. figure:: ../images/frame/compare-reflections-diff.jpg
   :alt: The difference between the three reflection pictures, amplified

   The amplified difference between the pictures.

.. figure:: ../images/frame/compare-reflections-lab.jpg
   :alt: The lighting lab's polished floor and metal spheres with the environment alone, with screen-space reflections and with traced reflections

   ``compare-reflections-lab``: the hall of ``oglc-lighting-lab``, a polished floor (roughness 0.12) and four metal spheres, with the shadows traced and the reflections
   as above. The environment alone puts one smooth picture of the room's light in every sphere and in the floor. The screen-space trace finds the spheres and the floor
   where they are on screen and fades its answer at the picture's edge. The traced picture also finds the brick walls behind the camera, which are not on screen: they
   are in the spheres and in the pillars' polish.

.. figure:: ../images/frame/compare-reflections-lab-crop.jpg
   :alt: A crop, enlarged twice, of the three lighting lab pictures

   A crop, enlarged twice, of the same three pictures.

.. _guide-reflections-filter:

The filter and the accumulation
-------------------------------

One ray a pixel is a sample of an integral, and a rough surface's samples differ by a lot between neighbours and between frames. The
filter (``ssr_resolve.slang``) turns them into a picture. It runs at the rays' size and has two parts.

Spatial filter
~~~~~~~~~~~~~~

Each pixel takes the rays in a neighbourhood and weights them by distance, depth, normal and roughness:

.. math::

   w_j = \exp\!\Big(-\frac{\lVert d_j \rVert^2}{2\sigma^2}\Big)\; \exp\!\Big(-\frac{\lvert \Delta z_j \rvert}{0.03 z + 0.02}\Big)\;
   \max(n \cdot n_j, 0)^8\; \exp(-8\,\lvert \Delta r_j \rvert)

:math:`\sigma` runs from 0.6 to 2.2 texels with the share of the roughness limit that the pixel's roughness uses. The neighbourhood is
3 by 3, 5 by 5 or 7 by 7 rays (``reach`` 1 below a roughness share of 0.25, 3 above 0.35, 2 between). A smooth surface takes few neighbours and keeps
its sharp reflection. A rough one takes many, because its lobe is wide and each pixel's own ray is a sample of a wide integral.

The radiance and the coverage are filtered together as premultiplied values: RGB holds radiance times coverage and alpha holds coverage. A ray that
missed lowers the filtered coverage, and the pixel keeps the probe's light for that share.

A small bright thing in a rough lobe is found by one ray in a few. A pixel that found it stands far above its neighbours. The filter divides each
ray's weight by :math:`1 + (b / b_\text{held})^2`, where :math:`b` is the ray's brightness and :math:`b_\text{held} = 2\,\bar b + 0.03`, the neighbourhood's
mean times 2. A bright light seen through a rough lobe is smoothed and a little dimmer for it (:ref:`vulkan-ray-reflections` lists this limit).

Temporal accumulation
~~~~~~~~~~~~~~~~~~~~~

The filtered value is then blended with the filtered result of the frame before, found where the surface was.

.. literalinclude:: ../../OpenGLContext/shaders/slang/ssr_resolve.slang
   :language: hlsl
   :start-at: // The frame before, found where this surface was.
   :end-at: return filtered;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/ssr_resolve.slang, the history

The pixel's eye-space position goes through ``eye_to_previous`` and the previous filtered texture is sampled there. What happens to that history
depends on the roughness, with a smooth step between ``SSR_MIRROR_ROUGHNESS`` = 0.08 and ``SSR_LOBE_ROUGHNESS`` = 0.2:

* A mirror's history is clamped to the mean of the 3 by 3 rays around the pixel plus or minus 1.5 standard deviations (and 0.02), the neighbourhood
  clamp that TAA uses. Its reflection slides over the surface as the camera moves, and the clamp pulls history that disagrees with what the surface
  now shows to the new rays' range. The blend weight of the new frame is ``NEW_FRAME`` = 0.3 while the camera moves; while it stays the frames are
  averaged, down to 1/16.
* A rough surface's history is kept as it is. A ray is one sample of the lobe, and the nine rays around a pixel often all miss a window or a lamp, or
  all meet it: clamped to them, the floor under a bright window shows each frame's pattern of rays as scales that change with every step. The new
  frame weighs 1/12 while the camera moves and down to 1/16 while it stays (``ReflectionSettling.lobe_weight``). A light that goes out leaves
  such a surface over about 45 frames, after which 5% of its reflection is left, and the reflection of something that moves trails it by as much.

Two textures ``filtered0`` and ``filtered1`` alternate as write target and history, so the pass never reads the texture it writes. A resize
resets the history. ``screenreflections.FILTER`` = False switches the filter and the accumulation off for measuring. A rough floor
under 20 small bright bulbs differs from the mean of 32 frames of the same view by 0.75 levels of 255 with the filter and 28 levels without
(``tests/unit/backends/vulkan/test_vulkan_reflection_noise.py``, quoted in :ref:`vulkan-ray-reflections`).

.. figure:: ../images/frame/reflections.filtered.jpg
   :alt: The filtered reflection colour of the showcase hero frame at half size

   ``reflections.filtered``: the traced colour after the filter and the accumulation of the frames before. Compare it with ``reflections.traced``:
   the grain of the rough floor is gone and the edges of reflected objects keep their shape.

.. _guide-reflections-apply:

The apply
---------

``ssr_apply.slang`` draws at full size. It reads the lit colour, the G-buffer's surface class and roughness, its ``ambient-specular`` and
``specular-weight``, and the filtered rays. It writes two textures: ``corrected`` (the colour with the reflections) and ``specular`` (the
image-based specular light that reflections left uncovered).

A full-size pixel needs a value from half-size rays. The pass takes the four nearest rays, weighted bilinearly and by how alike their
surface is: the distance of their position from this pixel's plane, the angle between the triangle normals (found from the depth, so
a normal map's tilt does not make one surface into two) and the roughness difference (weight :math:`e^{-8 \lvert\Delta r\rvert}`).
A ray of a sharper surface is not borrowed by a rougher one.

.. literalinclude:: ../../OpenGLContext/shaders/slang/ssr_apply.slang
   :language: hlsl
   :start-at: found = found / total;
   :end-at: return applied;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/ssr_apply.slang, the correction

.. literalinclude:: ../../OpenGLContext/shaders/slang/_reflection_fade.slang
   :language: hlsl
   :start-at: float3 reflected_light(
   :end-at: return traced ?
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_reflection_fade.slang, the light taken and what is left for the occlusion

With :math:`\hat c` the filtered coverage, :math:`\hat L` the filtered radiance times coverage, :math:`S` the G-buffer's ambient specular and :math:`W` the
specular weight:

.. math::

   C' = C - f\,\hat c\,S + f\,\hat L\,W, \qquad f = 1 - \operatorname{smoothstep}(0.8\,r_\text{max},\, r_\text{max},\, r)

Where half the rays of a lobe hit, :math:`\hat c` is 0.5, and the pixel loses half its probe light and gains the traced half. A surface rougher than ``reflections.maxRoughness`` (0.6 by default,
``OPENGLCONTEXT_SSR_MAX_ROUGHNESS``) takes no reflection, and the reflection fades out over the last fifth of that limit, :math:`f`.

The second output is the specular light that ambient occlusion may still hide. Occlusion applies to the environment's light and not to a
reflection of the scene, because a reflected object is lit already, so what the pass leaves for it depends on the trace:

* In the screen-space path, the probe's share that no ray covered: :math:`(1 - f\,\hat c)\,S`. A ray that missed means "not found on screen", and the
  environment stands in its place.
* In the traced path, the share of the surface too rough to send a ray: :math:`(1-f)\,S`. A traced ray, met or missed, has its own light.

.. figure:: ../images/frame/reflections.corrected.jpg
   :alt: The showcase hero frame with the reflections applied

   ``reflections.corrected``: the frame with the reflections applied. Polished floors and metals show what is around them.

.. figure:: ../images/frame/reflections.specular.jpg
   :alt: The specular light the reflections left uncovered

   ``reflections.specular``: the image-based specular light the reflections left uncovered. It is dark where the reflections cover the surface and holds the
   probe's light where they did not.

Options and the order of the passes
-----------------------------------

.. list-table::
   :header-rows: 1
   :widths: 24 22 12 42

   * - Option
     - Environment
     - Default
     - Effect
   * - ``reflections.method='screen'``
     - ``OPENGLCONTEXT_REFLECTIONS``
     - off
     - the pyramid walk and the correction
   * - ``reflections.method='rays'``
     - ``OPENGLCONTEXT_REFLECTIONS``
     - off
     - the ray query in place of the walk, where the device supports it; it turns the reflections on whatever ``reflections.method='screen'`` says
   * - ``reflections.rayShare``
     - ``OPENGLCONTEXT_RAY_REFLECTION_SHARE``
     - 1
     - 2 traces half the pixels of the traced reflections a frame, in a checkerboard that swaps each frame, which the filter fills in
   * - ``reflections.maxRoughness``
     - ``OPENGLCONTEXT_SSR_MAX_ROUGHNESS``
     - 0.6
     - the roughness (0 to 1) above which a surface takes no reflection
   * - ``occlusion.method``
     - ``OPENGLCONTEXT_AO``
     - ``'off'``
     - ``'gtao'`` runs the horizon search
   * - ``occlusion.radius``
     - ``OPENGLCONTEXT_AO_RADIUS``
     - 0.6
     - the metres an occluder reaches
   * - ``occlusion.method='rays'``
     - ``OPENGLCONTEXT_AO``
     - off
     - the ray query in place of the search, on a device with ray queries; it turns occlusion on whatever ``occlusion.method`` says

A field set on the context outranks its environment variable. The variables of the two ray options are read once, at the first ask, and the others at each ask. An option the device cannot
run is drawn as off, and the log says why once (``DeviceScreen.screen_space_options``). The correction passes need the G-buffer, so ``api='vulkan'``
draws it where any of the three screen-space options (including the bounce light, ``gi.method='screen'``) is on. Both reflections and occlusion correct
a window of one view.

``encode_screen_space`` in ``screenstage.py`` runs the corrections in a fixed order: reflections, then the bounce light (screen-space or traced),
then occlusion. Each takes the previous one's output colour and the light the previous one left.

.. literalinclude:: ../../OpenGLContext/passes/device/screenstage.py
   :language: python
   :start-at: if reflections:
   :end-at: self.reflections = None
   :lineno-match:
   :caption: OpenGLContext/passes/device/screenstage.py, DeviceScreen.encode_screen_space, the reflections

``apply`` returns ``corrected`` and ``probe_specular``. The bounce light returns a ``probe_diffuse`` in the same way. Occlusion reads both:
it scales the specular light the reflections left, and the diffuse light the bounce light left, in place of the G-buffer's own.

Reflections come first because they replace part of the specular probe light, and a reflection of the scene is not occluded. The bounce light replaces
part of the diffuse ambient light in the same way. Occlusion comes last and scales only what remains. Direct light is in the lit colour before any of
this, and no correction removes it.

Planar mirrors and probes
-------------------------

The screen-space and traced reflections add to a surface's image-based specular light. Two other sources do not go through these passes.

* A planar mirror (``PlanarReflector``, surface class 5) is a second view of the scene drawn into an atlas. The reflection passes skip class 5 and the mirror
  keeps its picture. ``mirroratlas.py`` holds the atlas on the device.
* A mirror probe is the scene captured once from a point and read in the shader, with the ray corrected for the mirror's bounds. The reflected ray is
  intersected with a box, and the picture is read along the line from the probe's centre to the exit point.

Both are described in :doc:`../reflections`, with their fields, costs and the limits of each. They suit a flat mirror (a bathroom, a pool, a polished
floor of one plane) where the screen-space passes suit curved and glossy surfaces of any orientation.

.. _guide-reflections-alternatives:

Alternatives for reflections
----------------------------

.. list-table::
   :header-rows: 1
   :widths: 22 24 24 14 16

   * - Technique
     - What it gives
     - Where it breaks
     - Cost
     - In the engine
   * - cube-map probe, prefiltered by roughness (Karis 2013)
     - the environment's light for any roughness
     - nothing local: a room reflects the sky, and an object never appears
     - a texture read
     - yes, the environment probe and the first term of a surface's specular
   * - box-projected cube map (Lagarde and Zanuttini 2012)
     - a local capture whose lookup moves with the viewer
     - one capture point; objects near the box's walls distort
     - a ray-box intersection and a texture read
     - yes, for mirrors (``probeExtent``)
   * - planar reflection
     - an exact mirror of a flat surface, at any resolution
     - one plane; a second view of the scene for each mirror
     - a scene draw for each mirror
     - yes, ``PlanarReflector``
   * - screen-space reflection (McGuire and Mara 2014, Stachowiak and Uludag 2015)
     - what is on screen, with glossy lobes
     - off-screen and hidden objects, one-frame lag
     - the pyramid, one ray for each 4 pixels, three small passes
     - yes (``reflections.method='screen'``)
   * - cone-traced Hi-Z reflections (Uludag 2014)
     - a prefiltered colour pyramid traced by cones, so a lobe is one ray
     - the same screen limits
     - the pyramid, a mip chain of the colour, linear steps
     - no: the engine traces stochastic rays and filters them
   * - hybrid: screen-space where the screen answers, rays for the rest
     - the screen-space cost where the screen has the hit
     - two code paths, and a seam where the screen runs out
     - rays only for the misses
     - no: the traced path traces every ray and takes the frame before's colour for hits that were on screen
   * - full ray-traced reflections with a variance-guided denoiser (Schied et al. 2017)
     - every reflection, on or off screen
     - needs ray hardware, the cost of shading hits, noise for rough lobes
     - 2.5 to 4.7 ms in the garden walk (see Cost)
     - yes (``reflections.method='rays'``), with the engine's own filter in place of SVGF

The GL passes ``passes/screenspacereflections.py`` and ``passes/hiz.py`` (GLSL: ``shaders/ssr_trace.frag``, ``ssr_resolve.frag``, ``ssr_apply.frag``,
``hiz.frag``) are the same algorithm as the Slang passes, and the constants ``ITERATIONS``, ``DEFAULT_THICKNESS``, ``DEFAULT_REACH``,
``NEW_FRAME`` and the settling rule (``passes/reflectionsettling.py``) are shared by import. The GL lit pass writes the G-buffer as it shades. The Vulkan pass draws the opaque lit surfaces a second time into the G-buffer, except in
a frame with traced shadows, where the lit pass writes the G-buffer beside the colour. The GL pass has no traced variant. The pages
:ref:`screen-space-reflections` and :ref:`lighting-backends` describe the GL options and which backends run each.

Cost
----

Figures from ``plans/VULKAN-GPU-TIME.md`` (Radeon 8060S, 2026-12-08, the showcase hero path with the bounce light off, 3840 by 2160 drawn
from 1920 by 1080, ray options on): the trace of the reflections takes 10.8 ms of GPU time, the resolves of the reflections 2.0 ms and the apply of
the reflections 1.1 ms. ``docs/vulkan.rst`` (a table with no date) gives the garden walk on the same card: traced reflections take 4.7 ms with
``exact`` foliage rays and 2.5 ms with ``thinned``. At 1920 by 1080 with a moving camera, median frame times in ms for no reflections, screen space and traced are 1.8, 1.9 and 1.9
for four shapes and a floor, and 2.6, 3.3 and 3.9 for ``tests/gallery/gallery.glb`` (:ref:`vulkan-ray-reflections`). The pyramid's own time is not
reported separately.

How to read what a reflection pass does
---------------------------------------

The debug targets are read with ``OpenGLContext.passes.device.debugtargets`` (see :doc:`performance`):

.. code-block:: python

   from OpenGLContext.passes import debugtargets
   names = debugtargets.names(context)           # includes 'hiz.pyramid', 'reflections.traced', 'reflections.filtered', ...
   traced = debugtargets.read(context, 'reflections.traced')     # (h/2, w/2, 4) float32
   picture, legend = debugtargets.picture(context, 'reflections.corrected')

``PassLog.attach(context.windowsystem.device)`` lists the passes of each frame. A target that is missing from ``names`` says the pass did not run:
the option is off, the device cannot run it, or a first frame has no history. The tests that hold these passes:

* ``tests/unit/backends/webgpu/test_webgpu_screen_space_reflections.py`` and ``test_screen_space_reflections_frame.py`` (screen space),
* ``test_vulkan_ray_reflections.py``, ``test_vulkan_reflection_noise.py``, ``test_vulkan_clearcoat_reflections.py`` and ``test_vulkan_traced_edges.py`` (traced),
* ``test_slang_screen_passes.py`` (the pyramid pair).

A floor with a lamp
~~~~~~~~~~~~~~~~~~~

``reflections_floor.py`` draws a metal floor with an emissive box on it, on a software Vulkan context at 64 by 64 pixels, and reads the targets back.

.. literalinclude:: examples/reflections_floor.py
   :language: python
   :pyobject: drawn_targets
   :lineno-match:
   :caption: docs/guide/examples/reflections_floor.py, drawn_targets

Run it: ``python docs/guide/examples/reflections_floor.py`` (``--gpu`` draws on the graphics card, ``--size 256`` makes it larger, ``--roughness 0.3`` changes the floor).
Output on llvmpipe with 64 by 64 pixels and 5 frames:

.. code-block:: text

   floor redness without reflections: -3.75
   floor redness with screen-space reflections: 2.43
   share of half-size rays that hit: 0.038
   visibility of the floor, least and greatest: 0.81 1.00

The lamp is orange, so its reflection raises red minus blue in the lower half of the picture by 6.2 levels of 255. A floor of roughness 0.9 is above the limit
and the trace writes no ray (``test_a_floor_rougher_than_the_limit_traces_no_ray``).

.. _guide-reflections-occlusion:

Ambient occlusion
-----------------

An enclosed corner receives less ambient light than an open field. The image-based light of a surface assumes the whole hemisphere is open
sky. Ambient occlusion is the factor that corrects it, the cosine-weighted visibility of the hemisphere:

.. math::

   V(p, n) = \frac{1}{\pi} \int_\Omega v(p, \omega)\, (n \cdot \omega)\, d\omega

:math:`v` is 1 where the direction is open out to a radius and 0 where something blocks it. The diffuse ambient light of the lit pass is multiplied by :math:`V`.
Direct light is not, because the shadow of each light is its own visibility. The passes also return the *bent normal*, the mean open direction,
which the specular occlusion uses as the axis of the visible cone.

For a point on a floor beside an infinite wall of height :math:`H` at distance :math:`d`, the integral has a closed form. With
:math:`k = H / d`:

.. math::

   V = \tfrac{1}{2}\Big(1 + \frac{1}{\sqrt{1 + k^2}}\Big)

``reflections_gtao.py`` evaluates it three ways (the formula, the horizon slices that GTAO sums, and rays) and gets the same visibility to within 0.001:
0.9472 for :math:`k = 0.5`, 0.8536 for 1, 0.6213 for 4 and 0.5005 for a wall 1,000 times its distance high.

Horizon slices: GTAO
~~~~~~~~~~~~~~~~~~~~

Ground-truth ambient occlusion (Jimenez et al. 2016) evaluates the integral per slice. A slice is a plane through the view vector. In a slice
the visible part of the hemisphere is an arc between two horizon angles :math:`h_1` and :math:`h_2`, measured from the view. Its cosine-weighted
integral has a closed form (:math:`\gamma` is the angle of the projected normal):

.. math::

   \hat a(h, \gamma) = \tfrac{1}{4}\big(\cos\gamma + 2h\sin\gamma - \cos(2h - \gamma)\big), \qquad
   V = \frac{1}{\pi}\int_0^\pi \lVert n_\text{proj} \rVert\, \big(\hat a(h_1, \gamma) + \hat a(h_2, \gamma)\big)\, d\phi

``arc`` in ``reflections_gtao.py`` is :math:`\hat a`, and ``arc_numeric`` integrates :math:`\cos(\theta-\gamma)\lvert\sin\theta\rvert` directly; they agree to
1e-7 for five cases in the tests.

.. literalinclude:: examples/reflections_gtao.py
   :language: python
   :pyobject: slice_visibility_of_wall
   :lineno-match:
   :caption: docs/guide/examples/reflections_gtao.py, slice_visibility_of_wall

``gtao.slang`` finds the horizons from the depth buffer. For each pixel it draws ``SLICES`` = 2 slices, each rotated by the pixel's gradient noise and the frame's number,
and ``STEPS`` = 6 taps along each side of each slice, at distances that grow as :math:`s^2 + 0.01` so the taps crowd near the pixel. The screen radius of the search
comes from the occlusion radius and the depth, clamped between 2 and 96 pixels. Each tap's position is rebuilt from the depth. The tap that rises highest above the surface
(smallest angle to the view) sets the horizon, with its contribution faded by distance.
A tap also counts only as far as it stands above the plane of the pixel's triangle, which is taken from the depth: a tap is moved to the centre of its texel,
off the line of its slice, so a tap on a slanted surface can read as above the horizon of that same surface. The visibility is the sum of the slices' arcs as a share
of what the same slices give an open hemisphere, so an unoccluded surface reads 1.

.. literalinclude:: ../../OpenGLContext/shaders/slang/gtao.slang
   :language: hlsl
   :start-at: float h0 = -acos
   :end-at: visibility = visibility + projected_length
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/gtao.slang, the arc of a slice

``occlusion.radius`` (0.6 m by default) is how far an occluder reaches. The horizon of a tap blends from its own angle to the lowest horizon over the last
60% of the radius (``FALLOFF`` = 0.6), so an occluder counts whole as far as 40% of the radius and fades to nothing at the radius. The search is
in the file ``screenocclusion.py`` as ``ScreenOcclusion.search``. It writes the visibility in alpha and the bent normal in RGB as
``0.5 + 0.5 * direction`` (RGBA8, half size). The bent normal is the normal plus what the occluders take away from an open hemisphere, normalised.
``ao_denoise.slang`` then averages the 4 x 4 texels about each, weighted by how near their surface is to the texel's plane and how alike the two face,
which evens out the per-pixel rotation of the slices.

.. figure:: ../images/frame/occlusion.occlusion.jpg
   :alt: The filtered visibility and bent normal of the showcase hero frame

   ``occlusion.occlusion``: the filtered visibility (alpha) and bent normal (rgb) the correction reads. Creases, the feet of walls and the
   undersides of overhangs are dark in alpha.

Traced occlusion
~~~~~~~~~~~~~~~~

On a device with ray queries, ``occlusion.method='rays'`` replaces the search. ``rtao.slang`` draws one cosine-weighted ray from each half-size pixel,
that is one ray for each 2 by 2 pixels, against the frame's ray scene. The sample is :math:`\omega = (\sqrt{u_1}\cos 2\pi u_2,\ \sqrt{u_1}\sin 2\pi u_2,\ \sqrt{1-u_1})`
about the normal, which has density :math:`\cos\theta / \pi`. That density cancels the cosine of the integral, so the estimate of :math:`V` is the mean open
fraction of the rays.

.. literalinclude:: ../../OpenGLContext/shaders/slang/rtao.slang
   :language: hlsl
   :start-at: for (int number = 0; number < RAYS; number++)
   :end-at: float3 bent = n;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rtao.slang, the sample and its test

The pixel's own noise picks :math:`u_1` and :math:`u_2` (gradient noise offset by the frame number, and a golden-ratio step for each ray). A ray hits at distance :math:`t` and takes
away :math:`\operatorname{clamp}((R - t) / (R - R_0))`, with :math:`R_0` = 40% of the radius, the same falloff as ``gtao.slang``. The rays meet the thinned copies of masked meshes (``THINNED_SEEN``).
A ray whose direction is below the triangle's own normal counts as open, because it would start inside the surface.

One ray has the variance of a coin. With :math:`V = 0.8536` (a wall as high as it is near), the standard deviation of one ray's estimate is 0.357 by ``ray_spread``, of 4 rays 0.177
and of 49 rays 0.050. The filter's 7 by 7 neighbourhood has about 49 rays, so a still frame is grainy until frames accumulate.

The filter and the accumulation are a ``RayFilter`` (``rayfilter.py``) running ``ao_resolve.slang``. The traced bounce light uses the same class with ``rt_gi_resolve.slang``. The occlusion filter takes the rays
within 3 pixels (7 by 7), weighted by distance (:math:`e^{-d^2/8}`), distance from this surface's plane and normal alignment (power 16), and blends with the frame before, found by
reprojection and held to its 3 by 3 neighbourhood's mean plus or minus 1.5 standard deviations. The new frame's weight is ``max(NEW_FRAME, 1 / (age + 1))`` with
``NEW_FRAME`` = 0.08: the first frames average evenly and later ones weigh 8%. A view that stays as it is asks for ``SETTLE`` = 24 more frames (``converging``).

.. figure:: ../images/frame/occlusion.rays.jpg
   :alt: The traced occlusion samples of the showcase hero frame

   ``occlusion.rays``: the visibility along one ray for each 2 by 2 pixels (alpha) and the bent normal (rgb). One ray a pixel is a coin flip, and the grain is what the filter removes.

The apply
~~~~~~~~~

``ao_apply.slang`` is the same for both searches. It upsamples the half-size occlusion with the four-texel joint bilateral filter, raises the visibility to the
power ``intensity`` and fades the result toward 1 as the normal turns edge-on to the view (a surface seen edge-on has too little area in a pixel to be searched). It then removes
the hidden share of each ambient term:

.. math::

   C' = C - (1 - V_d)\, A_d - (1 - V_s)\, A_s

:math:`A_d` and :math:`A_s` are the G-buffer's ambient diffuse and specular light, or what the reflections and the bounce light left of them.

The diffuse visibility :math:`V_d` is :math:`V` with the multi-bounce approximation (Jimenez et al. 2016). Light that bounces between the walls of a fold brightens a
light surface, so a dark fold of a white wall is not as dark as its visibility says. With the surface's albedo :math:`\rho` (the base colour luminance):

.. math::

   V_d = \max\big(V,\ ((a V + b) V + c) V\big), \quad a = 2.0404\rho - 0.3324,\ b = -4.7951\rho + 0.6417,\ c = 2.7552\rho + 0.6903

The specular visibility :math:`V_s` is the overlap of two cones (Oat and Sander 2007). The visibility cone has the bent normal as its axis and the half-angle
:math:`\arcsin\sqrt{V}` (a cone of half-angle :math:`\alpha` has cosine-weighted visibility :math:`\sin^2\alpha`). The lobe is a cone of half-angle
:math:`\tfrac{\pi}{2} \cdot \text{roughness}` (at least 0.05) around the reflection. :math:`V_s` is their overlap, divided by the overlap the lobe would have with an
open hemisphere, so the part of a lobe that points below the surface is not counted as occlusion.

.. literalinclude:: ../../OpenGLContext/shaders/slang/_ao_terms.slang
   :language: hlsl
   :start-at: float diffuse_visible = multi_bounce
   :end-at: return (1.0 - diffuse_visible) * diffuse
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_ao_terms.slang, what is taken out

A metal surface in a fold stops reflecting the open sky because its cone no longer overlaps the lobe. A planar mirror (class 5) takes the diffuse correction only.

.. figure:: ../images/frame/occlusion.corrected.jpg
   :alt: The showcase hero frame with the occlusion taken out of its ambient light

   ``occlusion.corrected``: the frame with the occlusion taken out of its ambient light. Direct light and reflections are unchanged.

.. figure:: ../images/frame/compare-occlusion.jpg
   :alt: The showcase hero with no occlusion, with GTAO and with traced occlusion

   ``compare-occlusion``: none, ``occlusion.method='screen'``, ``occlusion.method='rays'``. The traced picture darkens what stands out of view or behind other geometry too.

.. figure:: ../images/frame/compare-occlusion-crop.jpg
   :alt: A crop, enlarged twice, of the three occlusion pictures

   A crop, enlarged twice, of the same three pictures.

.. figure:: ../images/frame/compare-occlusion-lab.jpg
   :alt: The lighting lab with no occlusion, with GTAO and with traced occlusion

   ``compare-occlusion-lab``: the lighting lab with ``occlusion.method='off'``, ``'screen'`` and ``occlusion.method='rays'``. Look at the contact of each sphere with the floor
   and at the corners of the hall, where the ambient light is shut out.

.. figure:: ../images/frame/compare-occlusion-underpass.jpg
   :alt: The underside of the bridge deck with no occlusion, with GTAO and with traced occlusion

   ``compare-occlusion-underpass``: the bridge underpass (camera path ``underpass``) with the bounce light off, where the deck shuts out most of the sky: no occlusion,
   ``occlusion.method='screen'``, and ``occlusion.method='rays'``.

.. figure:: ../images/frame/compare-occlusion-diff.jpg
   :alt: The difference between the three occlusion pictures, amplified

   The amplified difference between the pictures.

Options of the pair
~~~~~~~~~~~~~~~~~~~

Occlusion is the last correction. With ``occlusion.method='rays'`` on and ``reflections.method='rays'`` off, a metal surface that mirrors something that hides the sky from it goes dark: occlusion
scales its specular probe light, and no reflection puts the object back. Turn the two on together (:ref:`vulkan-ray-occlusion`). The tests are
``tests/unit/backends/webgpu/test_webgpu_ambient_occlusion.py`` and ``test_ambient_occlusion_frame.py`` (the search and the correction) and
``test_vulkan_ray_occlusion.py`` (traced).

Cost
~~~~

``docs/vulkan.rst``: in the garden walk (Radeon 8060S, 3840 by 2160 from 1920 by 1080, ray options on) traced occlusion takes 1.2 ms with ``exact`` foliage rays and 0.5 ms with
``thinned``. In a street of the ``opengl_towns`` fantasy city at 1920 by 1080 the rays take 2.2 ms and their filter 1.2 ms. ``plans/VULKAN-GPU-TIME.md`` gives the occlusion's apply as
0.26 ms on the hero path. The cost of the screen-space search is not reported in those documents.

.. _guide-occlusion-alternatives:

Alternatives for occlusion
--------------------------

.. list-table::
   :header-rows: 1
   :widths: 22 24 24 14 16

   * - Technique
     - What it gives
     - Where it breaks
     - Cost
     - In the engine
   * - baked occlusion (texture or lightmap)
     - exact, offline visibility of static geometry
     - nothing that moves; texture memory
     - a texture read
     - yes: a material's occlusion map, and lightmaps (:doc:`../lightmaps`)
   * - SSAO: depth samples in a sphere or hemisphere
     - occlusion from the depth, in one pass
     - halos at depth discontinuities; depth comparisons stand in for visibility
     - a set of depth taps for each pixel
     - no
   * - HBAO (Bavoil et al. 2008)
     - a horizon search in the depth along several directions
     - reads only the depth buffer
     - a march along each direction
     - no
   * - GTAO (Jimenez et al. 2016)
     - the same search with the exact cosine-weighted arc, a bent normal, multi-bounce and specular occlusion
     - reads only the depth buffer: no off-screen or hidden occluder, and thin occluders are as thick as the radius
     - 2 slices of 6 taps a side, half size
     - yes (``occlusion.method='screen'``)
   * - ray-traced AO (Barre-Brisebois et al. 2019)
     - every occluder in range, on or off screen
     - ray hardware; grain from one ray, which the filter hides
     - one ray for each 4 pixels, a filter
     - yes (``occlusion.method='rays'``)
   * - distance-field AO (Wright 2015)
     - cone traces through signed distance fields of meshes, off-screen occluders included
     - a distance field for each mesh, soft and approximate for thin parts
     - a cone trace a pixel
     - no
   * - probe grid with visibility
     - irradiance and a visibility of the room at a point
     - one value for each probe spacing
     - a lookup
     - yes, for diffuse light (:doc:`../probegrid`)

The GL pass ``passes/ambientocclusion.py`` with ``shaders/gtao.frag`` and ``ao_apply.frag`` is GTAO with the same constants (``DEFAULT_RADIUS`` and ``FALLOFF`` are shared). It has no traced form.
The page :ref:`ambient-occlusion` lists its limits (what writes the G-buffer, transparent surfaces).

Try it
------

* ``python docs/guide/examples/reflections_hiz_march.py``, then set ``START_LEVEL`` to 0, 1 and 4. The agreement stays at 100%. On a 128 by 128 field the
  pyramid march takes 18.4, 17.5 and 15.5 steps for 0, 1 and 4 (2 takes 16.7, as in the table above).
* ``python docs/guide/examples/reflections_lobe.py``, then change the view to 85 degrees and read the discarded share against the density.
* ``python docs/guide/examples/reflections_gtao.py``, then set ``ratio`` to 0.25 and 16 in ``main`` and read the three visibilities.
* ``python docs/guide/examples/reflections_floor.py --roughness 0.3`` and ``--roughness 0.7``. Above 0.6 the trace writes no ray.
* In a Python session with a Vulkan context, set ``OpenGLContext.passes.device.screenreflections.FILTER = False``, draw 8 frames, and read ``reflections.filtered`` against the same frames with the filter on.
* Draw ``reflections_floor.scene()`` with ``reflections.method='rays'`` and with ``reflections.method='screen'``, and compare ``reflections.specular`` with
  ``gbuffer.ambient-specular``. On the 64 by 64 floor (llvmpipe, 6 frames) the ambient specular light averages 0.355 over the floor's pixels. What
  the reflections leave averages 0.0004 with traced rays, which meet or leave the scene, and 0.338 with screen-space rays
  (``test_the_traced_rays_leave_no_probe_light_where_they_cover_a_surface``).

References
----------

* Walter, Marschner, Li and Torrance, `Microfacet Models for Refraction through Rough Surfaces <https://www.cs.cornell.edu/~srm/publications/EGSR07-btdf.html>`_,
  Eurographics Symposium on Rendering 2007, pp. 195-206. The GGX distribution and the sampling of its normals.
* Karis, `Real Shading in Unreal Engine 4 <https://blog.selfshadow.com/publications/s2013-shading-course/>`_, SIGGRAPH 2013 course Physically Based Shading in Theory and Practice.
  The split-sum approximation behind the specular weight.
* Heitz, `Sampling the GGX Distribution of Visible Normals <https://jcgt.org/published/0007/04/01/paper.pdf>`_, Journal of Computer Graphics Techniques 7(4), 2018.
  The sampler the reflection rays use.
* Uludag, *Hi-Z Screen-Space Cone-Traced Reflections*, in Engel (ed.), *GPU Pro 5*, A K Peters/CRC Press, 2014. The pyramid and its traversal.
* Stachowiak and Uludag, `Stochastic Screen-Space Reflections <https://advances.realtimerendering.com/s2015/index.html>`_, SIGGRAPH 2015, Advances in Real-Time Rendering course.
  Half-size rays, importance sampling and filtering of neighbours' rays.
* McGuire and Mara, `Efficient GPU Screen-Space Ray Tracing <https://jcgt.org/published/0003/04/04/paper.pdf>`_, Journal of Computer Graphics Techniques 3(4), 2014. The linear
  screen-space march that a pyramid march replaces.
* Barré-Brisebois, Halén, Wihlidal, Lauritzen, Bekkers, Stachowiak and Andersson, `Hybrid Rendering for Real-Time Ray Tracing
  <https://media.contentapi.ea.com/content/dam/ea/seed/presentations/2019-ray-tracing-gems-chapter-25-barre-brisebois-et-al.pdf>`_, in Haines and Akenine-Möller (eds.),
  *Ray Tracing Gems*, Apress, 2019, chapter 25. Traced shadows, occlusion and reflections combined with raster passes.
* Schied et al., `Spatiotemporal Variance-Guided Filtering <https://research.nvidia.com/labs/rtr/publication/schied2017spatiotemporal>`_,
  High Performance Graphics 2017. A denoiser for one sample a pixel, with variance estimated over space and time.
* Lagarde and Zanuttini, `Local Image-based Lighting with Parallax-corrected Cubemaps <https://history.siggraph.org/?p=140207>`_, SIGGRAPH 2012 Talks. Box-projected cube maps.
* Jimenez, Wu, Pesce and Jarabo, `Practical Real-Time Strategies for Accurate Indirect Occlusion
  <https://www.activision.com/cdn/research/Practical_Real_Time_Strategies_for_Accurate_Indirect_Occlusion_NEW%20VERSION_COLOR.pdf>`_, SIGGRAPH 2016 course Physically Based Shading in Theory
  and Practice, Activision technical memo ATVI-TR-19-01. GTAO, the multi-bounce fit and specular occlusion.
* Oat and Sander, `Ambient Aperture Lighting <https://cse.hkust.edu.hk/~psander/docs/aperture.pdf>`_, Symposium on Interactive 3D Graphics and Games (I3D) 2007, pp. 61-64.
  The overlap of a visibility cone and a lobe.
* Bavoil, Sainz and Dimitrov, `Image-Space Horizon-Based Ambient Occlusion <https://developer.download.nvidia.cn/presentations/2008/SIGGRAPH/HBAO_SIG08b.pdf>`_,
  SIGGRAPH 2008 Talks. The horizon search GTAO refines.
* Wright, `Dynamic Occlusion with Signed Distance Fields <https://advances.realtimerendering.com/s2015/DynamicOcclusionWithSignedDistanceFields.pdf>`_, SIGGRAPH 2015,
  Advances in Real-Time Rendering course. Occlusion from distance fields.
* Jimenez, `Next Generation Post Processing in Call of Duty: Advanced Warfare <https://iryoku.com/?p=1707>`_, SIGGRAPH 2014, Advances in Real-Time Rendering course.
  Interleaved gradient noise.
* Roberts, `The Unreasonable Effectiveness of Quasirandom Sequences <https://extremelearning.com.au/unreasonable-effectiveness-of-quasirandom-sequences/>`_, 2018 (web article).
  The R2 sequence the trace advances each frame.
