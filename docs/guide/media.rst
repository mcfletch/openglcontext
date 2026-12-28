.. _guide-media:

Fog, water, weather and transparency
====================================

.. rst-class:: introduction

Some of what a frame shows is not a surface. Air scatters light into shafts and hazes the distance, rain falls and wets the ground,
water bends the picture under it, and glass lets a surface behind it through. The passes that draw these are volumetric fog with aerial perspective,
weather, traced water and the transparency passes. Each estimates a part of one equation, the transport of light through a participating medium.

.. figure:: ../images/frame/hero.jpg
   :alt: The finished frame of the showcase hero view.

   ``hero.jpg``: the finished frame of the showcase hero, the view the figures of this chapter are read from.

.. contents:: In this chapter
   :local:
   :depth: 1

.. _guide-media-equation:

Light in a participating medium
-------------------------------

A medium is a volume with particles in it: water droplets in fog, dust in a shaft of sun, the molecules of the air. A ray of light that crosses it
meets three events. Absorption turns light into heat. Out-scattering sends it into another direction. In-scattering collects light from other
directions into the ray. The medium has a coefficient for each, in 1/m: the absorption :math:`\sigma_a`, the scattering :math:`\sigma_s`, and the
extinction :math:`\sigma_t = \sigma_a + \sigma_s`, the share of the light a metre of medium takes out of a ray.

Light that crosses a stretch of medium from distance :math:`a` to :math:`b` keeps the fraction

.. math::

   T(a,b) = \exp\!\Big(-\int_a^b \sigma_t(s)\,ds\Big)

the transmittance (the Beer-Lambert law). In a medium of one density it is :math:`e^{-\sigma_t d}`. The radiance that reaches the eye along a ray of
length :math:`D` is the radiance of the surface at its end, attenuated, plus what the medium in-scatters along the way, each part attenuated by
the medium between it and the eye (Max, 1995):

.. math::

   L(0) = T(0,D)\,L_D \;+\; \int_0^D T(0,t)\;\sigma_s(t)\;L_s(t)\;dt

:math:`L_D` is the radiance leaving the surface, which the lit pass computed. :math:`L_s(t)` is the radiance the medium gathers at distance :math:`t` toward
the eye. With punctual lights and an even ambient light it is a sum over the lights, the same sum as the lit pass's:

.. math::

   L_s(t) = L_{\mathrm{ambient}} + \sum_i p(\cos\theta_i)\; c_i\, I_i\, A_i(d_i)\; V_i

The new factor is the phase function :math:`p`, the share of the light that scatters from its direction of travel into the direction of the eye, per
steradian. :math:`\theta_i` is the angle between them. The engine uses the Henyey-Greenstein function (Henyey and Greenstein, 1941):

.. math::

   p(\cos\theta) = \frac{1 - g^2}{4\pi\,(1 + g^2 - 2g\cos\theta)^{3/2}}

It integrates to 1 over the sphere. The anisotropy :math:`g` runs from -1 to 1: 0 scatters evenly, a positive value scatters forward, so that a lamp
the eye looks toward shows a brighter shaft than the same lamp seen from the side. The engine's default is 0.4. :math:`V_i` is the visibility of the light
from the point, the same factor as for a surface: a shadow map or a traced ray decides it. A light that a roof shadows lights no air under the roof, and
the lit air beside it is a shaft.

The integral has a closed form only for a medium of one density lit evenly, where :math:`L_s` is constant:

.. math::

   L(0) = e^{-\sigma_t D}\,L_D + \frac{\sigma_s L_s}{\sigma_t}\left(1 - e^{-\sigma_t D}\right)

Every pass of this chapter either evaluates that form over short stretches of a ray where the density is taken as constant (the fog grid, the aerial
perspective, the water's depth) or replaces the integral by a weighting that needs no order (the transparency). The engine counts single scattering
only. Light that scatters more than once in the medium is the even ambient term. Each part of the equation has its own place in the frame:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Part of the equation
     - Where the engine evaluates it
   * - Air near the eye, lit by lights with shadows
     - The fog grid (:ref:`below <guide-media-fog>`), out to 160 m by default.
   * - Air beyond the grid, and the haze of the sky
     - Aerial perspective, in closed form per pixel (:ref:`below <guide-media-aerial>`).
   * - The glow about a lamp, the cone of a spot light
     - The halo lights, integrated along each view ray (:ref:`below <guide-media-halos>`).
   * - Water between a sheet and what is under it
     - Beer-Lambert in the water pass (:ref:`below <guide-media-water>`).
   * - Glass and its tint
     - Beer-Lambert over the glass's thickness, in the lit pass (:ref:`below <guide-media-glass>`).
   * - A surface that lets some light through, in front of another
     - Weighted blending (:ref:`below <guide-media-oit>`).

.. _guide-media-fog:

Volumetric fog on a grid of cells
---------------------------------

The problem
~~~~~~~~~~~

The integral over a view ray needs the medium's density and the light at many points of the ray, and the light at a point needs a shadow query for
each light. A 1080p frame has two million pixels, each the start of a ray. The engine evaluates the medium on a grid of cells laid over the camera's view, which makes the count of
shadow queries the cell count and not the pixel count, and then integrates each column of cells once. A cell that follows the view's perspective is a
froxel (a frustum voxel). Wronski (2014) lights a 3D texture aligned with the frustum in compute shaders and marches through it once, whatever the number of lights, and
Hillaire (2015) gives the grid physically based medium parameters. ``plans/RT-REALTIME-PARITY.md`` lists the pass as a goal after an
`author's reconstruction of the GTA VI renderer <https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far>`_. The plan's row for it names a camera grid of 160 by 88 by 64 cells
to 160 m with the local lights in it, which is the engine's default grid. The sections below say how the engine treats the distance beyond the grid and the lights.

Source files: ``passes/device/fogpasses.py`` (the passes and their bindings), ``passes/fogvolume.py`` (the grid, the lights and the blocks, with no device),
``shaders/slang/fog_columns.slang``, ``fog_inject.slang``, ``fog_integrate.slang``, ``fog_apply.slang`` and ``_fog_grid.slang``. The scene's ``Fog`` node
(``scenegraph/fog.py``) is the medium. Tests: ``tests/unit/passes/test_fog_volume.py`` (the arithmetic), ``tests/unit/backends/vulkan/test_vulkan_volumetric_fog.py`` (drawn
pictures against closed forms) and ``tests/unit/backends/vulkan/test_vulkan_aerial.py``.

The grid
~~~~~~~~

A cell is a column of the view, :math:`x` and :math:`y` across it, and a slice of its depth. The slices are spaced exponentially along the view axis between a near depth of 0.5 m and
the range:

.. literalinclude:: ../../OpenGLContext/passes/fogvolume.py
   :language: python
   :pyobject: FogGrid
   :lineno-match:
   :caption: OpenGLContext/passes/fogvolume.py, FogGrid

``depth_of`` is :math:`z_k = z_0 \,(R/z_0)^{k/N}` for :math:`N` slices and a range :math:`R`. Every slice is :math:`(R/z_0)^{1/N} - 1` as thick as the depth it starts at: 9.4 per
cent at the defaults. A uniform spacing would have slices 2.5 m thick (160 m over 64) beside the eye, which cannot hold a lamp's glow, and the exponential
spacing puts the cells where a pixel is small. The slices are in depth along the view axis and not in distance from the eye, so a ray off the axis is longer
through a slice than the slice is thick, which the integration pass accounts for (:ref:`below <guide-media-fog-integrate>`).

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Option
     - Default
     - Meaning
   * - ``fog.enabled``
     - off
     - Switches the passes (env ``OPENGLCONTEXT_VOLUMETRIC_FOG``). On a frame with no bound ``Fog`` that has a medium, the option does nothing.
   * - ``fog.grid``
     - 160, 88, 64
     - Cells across, up and in depth, at most 320, 180 and 128. The default is 901,120 cells.
   * - ``fog.range``
     - 160
     - Metres from the eye to the last slice.
   * - ``fog.density``
     - 1
     - A scale on the Fog's extinction, 0 and up.
   * - ``fog.haloLights``
     - 8
     - The most lights whose glow is drawn at the pixel's resolution (:ref:`vulkan-fog-halos`), 0 to 8.

Each cell is four floats (16 bytes): 14.4 MB for the default grid, 43 MB for the three buffers the passes keep (two ping-pong copies of the cells and the
integrated copy, ``docs/vulkan.rst``). The Fog's fields (extinction, colour, anisotropy, height falloff and the rest) are in the table of :ref:`vulkan-volumetric-fog`.
The function that reads the options and decides whether a frame is fogged is short:

.. literalinclude:: ../../OpenGLContext/passes/device/fogpasses.py
   :language: python
   :pyobject: plan_for
   :lineno-match:
   :caption: OpenGLContext/passes/device/fogpasses.py, plan_for

``plan_for`` returns None, and the frame is drawn without volumetric fog, when the option is off, when no ``Fog`` is bound, or when the Fog has neither an ``extinction`` nor a
``visibilityRange``. A frame that is fogged volumetrically leaves the Fog's fade by distance out of its draws (``NO_FOG``). A frame that is not keeps that fade, as the
OpenGL passes draw it.

Where the fog sits in the frame
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The frame draws the lit colour, then the water, then the screen-space passes (reflections, bounce light, occlusion), then the fog, then the temporal resolve and the bloom, which tone-maps
(``DevicePass.draw_frame``). The screen-space passes leave the water's pixels alone (:ref:`guide-media-water`). The fog reads the frame's colour and depth in linear light, so the medium's light is anti-aliased and tone-mapped with the surfaces. The rain and the weighted transparency are drawn into the colour pass ahead of it. Three passes make the fog:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Pass
     - Reads
     - Writes
   * - Inject (compute, one thread for each cell)
     - The ``FogParams`` block (medium, 16 lights, camera, jitter), the cells of the frame before, the frame's depth, and either the ray scene or the shadow maps.
     - The cells: ``float4`` of the light the medium scatters per metre (rgb, before exposure) and its extinction in 1/m (a).
   * - Integrate (compute, one thread for each column)
     - The cells just written.
     - The integrated cells: the light that reaches the eye from the slices up to this one's end (rgb, times exposure) and the transmittance to it (a).
   * - Apply (fragment, the frame's size)
     - The lit colour and depth, the integrated cells, the cells again (for the medium past the grid), the prefiltered environment.
     - ``fog.corrected``, ``rgba16float`` at the render size: colour times transmittance plus light.

.. figure:: ../images/frame/fog.corrected.jpg
   :alt: The showcase hero frame with the medium applied.

   ``fog.corrected``: the frame with the medium applied: its light added and the surface behind it attenuated. Look at the lit air about the lamps and
   at how the distant towers lose contrast.

.. _guide-media-fog-inject:

Inject: lighting the cells
~~~~~~~~~~~~~~~~~~~~~~~~~~

Each thread takes one cell and a point inside it. A work group is 8 by 8 columns of one slice, and the dispatch runs the slices of a block of columns
one after another (the slices are the dispatch's first axis), so the rays its cells send meet the caches the slice before filled. The point is the cell's corner plus the frame's jitter, a vector of three numbers in 0 to 1, so that the frames
sample different points of the cell. The point's depth is the slice's depth, limited to just in front of the nearest surface in the column (0.97 of
its depth, which a pass before this one writes once for each column from 16 reads of the depth buffer over its footprint: ``fog_columns.slang``). Without the limit, a cell behind a wall in a room lit from outside would scatter the sun's light into the room.

.. literalinclude:: ../../OpenGLContext/shaders/slang/fog_inject.slang
   :language: hlsl
   :start-at: void inject_cells(
   :end-at: current = float4(extinction * fog.colour.rgb * scattered, extinction);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/fog_inject.slang, inject_cells

The cell takes the extinction at the point (the medium's, falling with height as :math:`e^{-k\,\max(h - h_0,\,0)}`), then adds the light of each of up to 16 lamps. ``light_attenuation``
is the lit pass's function, so a cone, a range and a fall-off mean what they mean for a surface. The light's radiance is multiplied by its visibility and by the phase function. The cell's
source is the extinction times the medium's colour times that sum, which is :math:`\sigma_s L_s` of the equation with the colour as the albedo: :math:`\sigma_s` is :math:`\sigma_t` times the colour in each channel, and a colour under 1 leaves
some of the extinction to absorb. The cell's alpha is the extinction.

The 16 lights are the rows of the frame's light buffer that matter most to the eye (``fogvolume.fog_lights``): ranked by importance over :math:`1 + (d/30)^2` for the distance :math:`d` in
metres, with directional lights first and the headlight left out. A frame with more lights scatters those 16. The visibility of a light is read in one of two ways:

``RAYS`` 1
   The frame traces its shadows (``shadowing.method='rays'``). The first four lights that cast, or that are sampled lights, trace a ray from the point toward the light into the frame's ray scene
   (``light_visibility``): 1 where it meets nothing, 0 where it does. The ray meets the thinned copies of alpha-masked meshes (:ref:`vulkan-foliage-rays`). The other lights scatter with no
   visibility term. Four rays for each of 901,120 cells are 3.6 million ray queries a frame at the defaults.

``RAYS`` 0
   The shadow maps of the lamps answer, with one hardware-filtered comparison each. The grid and the history blur the result, so the cascades and cubes need no further filter.

The shader is compiled in both forms (the ``RAYS`` define selects the pipeline in ``DeviceFog._pipeline``) and a frame uses one.

The phase function is one line of the shader:

.. literalinclude:: ../../OpenGLContext/shaders/slang/fog_inject.slang
   :language: hlsl
   :start-at: float henyey_greenstein(float cosine, float g) {
   :end-at: return (1.0 - g2) / (4.0 * FOG_PI * pow(max(1.0 + g2 - 2.0 * g * cosine, 1e-4), 1.5));
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/fog_inject.slang, henyey_greenstein

``cosine`` is ``dot(-toward, view)``, with ``toward`` the unit vector from the point to the light and ``view`` the unit vector from the point to the eye. The light travels along ``-toward``, so a cosine of 1 is
a light shining at the eye, where the forward-scattering lobe peaks.

Temporal reprojection and jitter
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

One sample of a cell per frame is noisy: a shaft's edge falls inside a cell, so a frame that samples the lit side and one that samples the dark side differ by the whole
brightness of the shaft. The engine blends each frame into the history. The point is found in the world, projected into the camera of the frame before, and the history
is read there with a trilinear filter (a cell of the frame before is not at the same place in the view if the camera moved):

.. literalinclude:: ../../OpenGLContext/shaders/slang/fog_inject.slang
   :language: hlsl
   :start-at: float4 blended = current;
   :end-at: cells[cell_index(fog, int3(id))] = blended;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/fog_inject.slang, the blend with the history

``fog.colour.w`` is the weight of the new frame: 0.1 (``HISTORY_WEIGHT``), 1 for a frame with no history (the first, or after the grid was remade), and 0 while the ray scene is still being built,
so that cells lit with an incomplete scene are neither kept nor used. A history point that falls outside the view, or beyond the last slice, is not read.
The jitter is the Halton sequence of bases 2, 3 and 5, repeating every 16 frames:

.. literalinclude:: ../../OpenGLContext/passes/fogvolume.py
   :language: python
   :pyobject: jitter
   :lineno-match:
   :caption: OpenGLContext/passes/fogvolume.py, jitter

The blend is an exponential moving average with a weight of 0.1, whose effective window is :math:`2/0.1 - 1 = 19` frames. The jitter repeats every 16, so a still camera has all 16 positions inside that window and the cell converges to its average. The
example below blends a cell that is lit across the first 0.3 of it. A sample at the middle of the cell is never lit and the cell stays 0.30 from its average. The jittered sample is within 0.09 of the average over the
last 16 of 64 frames. The price is lag: a cell keeps :math:`0.9^n` of its old light after :math:`n` frames, 0.098 after 22. ``test_a_light_that_moves_is_followed`` switches a sun off and draws 60 frames.

.. literalinclude:: examples/media_froxels.py
   :language: python
   :pyobject: blended_cell
   :lineno-match:
   :caption: docs/guide/examples/media_froxels.py, blended_cell

.. _guide-media-fog-integrate:

Integrate: one scan for each column
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The integration pass walks each column from the eye outward. A slice of thickness :math:`t` along the ray has the constant extinction :math:`\sigma` and source :math:`S` of its cell. The light the
slice scatters toward the eye, attenuated by the slice's own medium, is the integral of the source against the transmittance within the slice:

.. math::

   \int_0^t S\,e^{-\sigma s}\,ds = \frac{S\,(1 - e^{-\sigma t})}{\sigma}

The pass adds it to the running light, attenuated by the slices in front, and multiplies the running transmittance by :math:`e^{-\sigma t}`. This is the scheme of Hillaire's talk on the sky and atmosphere (2016):

.. literalinclude:: ../../OpenGLContext/shaders/slang/fog_integrate.slang
   :language: hlsl
   :start-at: void integrate_columns(uint3 id : SV_DispatchThreadID) {
   :end-at: integrated[cell_index(fog, int3(id.x, id.y, k))] = float4(light * fog.depths.w, transmittance);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/fog_integrate.slang, integrate_columns

``length_through`` is the length of the ray through the column's centre when it is one metre of depth long. Multiplying a slice's depth thickness by it gives the distance the ray travels in the slice, so a column
at the edge of a wide view, whose ray is longer, takes more medium. Where the extinction is under 1e-7 the shader uses :math:`S\,t`, the limit of the formula, since the quotient would divide by zero.
Cell :math:`k` of the output holds the light and transmittance at the *end* of slice :math:`k`. The shader writes the light times the frame's exposure, the scale the lit colour has.

The NumPy example below repeats the loop, and the sum a reader would write first for comparison: the source times the thickness, attenuated by the slices in front but not inside the slice.

.. literalinclude:: examples/media_froxels.py
   :language: python
   :pyobject: integrate_column
   :lineno-match:
   :caption: docs/guide/examples/media_froxels.py, integrate_column

Run it with ``python docs/guide/examples/media_froxels.py``. A slab of extinction 0.05 per metre lit by an even radiance of 1, 159.5 m deep, scatters the light
:math:`1 - e^{-0.05 \cdot 159.5} = 0.99966`. The grid's scheme gives that to 1e-15 with 4 slices or 64, because each slice's integral is solved exactly for its constant. The rectangle sum is 1.29 too bright with 4 slices,
0.21 with 16 and 0.048 with 64: it counts each slice's light without the attenuation inside the slice, which overshoots where the slice is thick against the mean free path (20 m here). In a
medium that thins with height (extinction 0.06 falling by :math:`e^{-0.05\cdot 0.2\,d}` along a ray that climbs 0.2 m a metre), the cells hold the extinction at the middle of the slice and
the error against a fine quadrature falls by 4 each time the slices double (1.0e-3 with 8 slices, 6.9e-5 with 32, 4.3e-6 with 128), where the rectangle sum falls by 2 (0.34, 0.076, 0.018). The scheme is second
order because the integral inside a slice is exact and only the density's variation across the slice is lost.

.. _guide-media-fog-apply:

Apply: the composite
~~~~~~~~~~~~~~~~~~~~

The apply pass reads, for each pixel, the integrated cells at the pixel's depth. It finds the pixel's place in the grid (column from the grid's projection, slice from the logarithm of the depth),
interpolates linearly between the cells, and between the slice ends in depth, with the value at the eye being no light and a transmittance of 1. It then lays the medium over the lit colour:

.. literalinclude:: ../../OpenGLContext/shaders/slang/fog_apply.slang
   :language: hlsl
   :start-at: float4 fog = integrated_at(position);
   :end-at: return float4(colour.rgb * transmittance + light, colour.a);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/fog_apply.slang, apply_fragment

The last line is the radiative transfer equation with the surface term attenuated and the medium term added. A pixel past the grid (``reach > range``) is the next section's, and the halo lights are the section after
that. A pixel that shows the sky has no depth, so the shader gives it a reach of 8 ranges (``SKY_REACH``) and integrates the medium along its ray out to there.

The engine script ``media_fog.py`` draws a wall in a medium and reads this target back. It checks the pass against the closed forms of the section on the equation: a wall that gives light of 1 keeps
:math:`e^{-\sigma d}` of it, and a black wall in a medium lit by an even light :math:`L` shows :math:`L\,(1 - e^{-\sigma d})`.

.. literalinclude:: examples/media_fog.py
   :language: python
   :pyobject: seen
   :lineno-match:
   :caption: docs/guide/examples/media_fog.py, seen

On the software Vulkan device (lavapipe) at 64 by 64 pixels, with a medium of 0.05 per metre and the default grid, after 12 frames, the lit wall at 5, 10 and 20 m reads 0.802, 0.624 and 0.379
against the closed form 0.783, 0.610 and 0.370 (2.3 to 2.4 per cent high). The black wall in an even light of 0.5 reads 0.099, 0.188 and 0.311 against 0.109, 0.195 and 0.315.
The grid has 64 slices and a cell samples one point of itself, and the tests hold the reads to 4 per cent of the closed form for the lit wall and to 0.012 for the black one.
The script lists the passes of the last frame, which for this scene are the colour pass, three compute passes recorded by ``fogpasses.apply`` (the columns' depths, the inject and the integration), the apply pass into ``rgba16float``, and the final pass that tone-maps.

.. _guide-media-aerial:

Aerial perspective past the grid
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A tower 500 m away is hazed by 500 m of air, which the 160 m grid does not hold. The apply pass integrates the medium in closed form from the grid's range to the surface, and for a pixel that shows the
sky to eight ranges. The medium has an extinction :math:`\sigma_0` at and below a base height :math:`h_0` and :math:`\sigma_0 e^{-k(h-h_0)}` above it. Along a ray that climbs :math:`m` metres a metre from height
:math:`h`, the optical depth between two distances is the integral of an exponential, which ``optical_depth`` in the shader and ``atmosphere.optical_depth`` in NumPy evaluate (a series stands in for the
quotient where :math:`k m` is too small to divide by). The transmittance is the exponential of minus the optical depth. A source of radiance :math:`S` per unit of extinction scatters :math:`S\,(T(a) - T(b))`
toward the eye from the part of the ray between :math:`a` and :math:`b`.

The radiance :math:`S` is the haze's colour. With ``hazeSource`` ``sky`` the shader reads it from the frame's prefiltered environment in the direction of the ray, at a blur of about a quarter of the sky (level 2.5 of 5),
raised to 1.7 degrees above the horizon so that a ray at the ground reads the horizon band. The sun's glow, the Henyey-Greenstein lobe of the brightest directional light with its own anisotropy (default 0.8), is added beyond the range.
Over the last half of the grid's range the haze takes over from the grid's even ambient light by a smooth step, so that no seam shows at the range.
``atmosphere.composite`` is the arithmetic in NumPy and the reference the shader is tested against (``tests/unit/passes/test_atmosphere.py``, and a drawn floor that runs to the horizon in ``tests/unit/backends/vulkan/test_vulkan_aerial.py``).

The plan's row for the fog names a half-resolution march beyond the grid. The engine takes the closed form, which costs one more read of the integrated grid and the integral for each pixel past half the range, 0.03 ms
at 3840 by 2160 from 1080p on a Radeon 8060S (``docs/vulkan.rst``, "Cost"). The closed form needs a medium whose density is an exponential in height, and a medium of another profile does not fit it.

.. _guide-media-halos:

Light shafts, glow and cones
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A cell is 12 pixels across at 1080p. A lamp's glow, a few metres wide, is smaller than a cell, and a grid of cells draws it as blocks. So the point and spot lights that nothing shadows are not in the grid. They are
the halo lights, at most eight, and the apply pass integrates their scattering along each view ray: 8 samples at equal steps of the angle the light sees along the ray, where the integrand is smoothest, inside the
part of the ray that lies in a spot light's cone (ray against cone, solved exactly in ``cone_interval``). Each sample adds the extinction, the transmittance back to the eye, the light's radiance at the sample and the phase function. The
result is as sharp as the pixels and has no noise. ``fogvolume.halo_split`` chooses them: a light whose visibility is read stays in the grid, and so does every directional light, whose shafts through a gap are the grid's, shadowed.

The shafts of the sun through a window come from the grid and need a visibility, so they cost shadow rays. The halo lights cost no rays and are unshadowed: a headlamp's cone shows behind a pillar that stands in it.
``atmosphere.light_scatter`` is the NumPy reference and ``tests/unit/passes/test_atmosphere.py`` checks the integral against a quadrature.

Cost, measurements and limits
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The inject pass runs one thread for each cell and the apply pass one thread for each pixel, so the grid and the frame's size set the cost. Measured on a Radeon 8060S through Mesa (``docs/vulkan.rst``, "Cost"):

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Scene
     - Setting
     - ms for the fog passes
   * - Hall of ``oglc-fog-demo`` (from ``openglcontext-raytrace-demo``), 1920 by 1080 upscaled to 3840 by 2160, 901,120 cells
     - Shadow maps
     - 0.52
   * - The same
     - Traced shadows, reflections and occlusion
     - 0.54
   * - Petrol station at dusk, 436 lights of which 16 scatter, 3840 by 2160 from 1080p
     - No aerial perspective, no halo lights
     - 0.70
   * - The same
     - With aerial perspective (0.70 plus the 0.03 the document gives)
     - 0.73
   * - The same
     - With eight halo lights (0.70 plus 0.35)
     - 1.05
   * - The same
     - With both
     - 1.07

The hero frame of ``plans/VULKAN-GPU-TIME.md`` (global illumination off, 3840 by 2160 from 1080p, Radeon 8060S, 2026-12-08) spends 0.55 ms in the fog. The figures of the petrol station are the medians of one run of 520 frames in which the four
configurations took turns, 30 frames each. The time follows the cells and the pixels and not the scene. The debug target is ``fog.corrected``. ``DeviceFog.measure()`` times the passes with timestamp queries, and the
value is ``DeviceFog.milliseconds``. Limits:

* The haze reads the sky only where the frame has an environment of its own (``ibl`` ``full`` with an ``HDRBackground``, an image-based light, or a face set). With the studio or ``ibl`` ``off`` it takes the medium's own colour.
* Blended surfaces are fogged as if they were at the depth of the opaque surface behind them, since they write no depth. A hit shaded by traced reflections takes no fog.
* The visibility of a light in the grid is that of the ray scene's casters or the shadow maps. A shape that neither holds casts no shaft.
* At most 16 lights scatter and four have their visibility read.
* A device that runs WGSL (``api='webgpu'``) draws with no volumetric fog: the passes are written in SPIR-V compute and fragment shaders (``fogpasses.unsupported_reason``).

Alternatives
~~~~~~~~~~~~

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Technique
     - What it gives and costs
     - In the engine
   * - Fade by distance (linear or exponential, a function of the distance alone)
     - One expression in the fragment shader, with no light in the air and no shadow. The X3D ``Fog`` and ``LocalFog`` nodes define it.
     - Yes: ``shaders/_x3d_fog_inc.glsl`` on the GL passes, ``passes/localfog.py`` for the nodes' scope, and on the device pass when ``fog.enabled`` is off.
   * - Analytic height fog
     - The integral of a density that thins exponentially with height, in closed form, per pixel. Fog follows the ground, and a lamp's light is added by hand or not at all.
     - Part of it: ``heightFalloff`` and ``baseHeight`` of the medium shape the grid's extinction and the closed form past it (``atmosphere.optical_depth``).
   * - Froxel grid with temporal accumulation (Wronski, Hillaire)
     - Lights, shadows and any density function, at the cost of the cells. Resolution is the grid's, blurred by the history, and the result lags a moving light.
     - Yes, ``DeviceFog``.
   * - Ray marching for each pixel
     - Pixel-sharp shafts, at a cost of pixels times steps (commonly 32 to 128 shadow reads a pixel), usually with a noise pattern to hide the banding. No grid, no history.
     - Not for fog. ``passes/volumepass.py`` marches X3D voxel volumes with up to 2048 samples a ray, which is volume rendering of data, not a medium lit by the scene (:ref:`x3d-volume-rendering`).
   * - Particle and card fog (soft sprites)
     - Local mist, smoke and puffs. The cost is overdraw, and the lighting is whatever the sprite is given.
     - The particle emitters can draw such sprites (:doc:`../particles`). No pass uses them as the scene's fog.
   * - Screen-space light shafts (a radial blur of the sky's occlusion)
     - A cheap sun shaft in post. It needs the sun in view and knows no shadows but the screen's.
     - No.
   * - Half-resolution march beyond the grid
     - The distance hazed by a march at reduced resolution.
     - No. Aerial perspective integrates in closed form.

The GL passes draw the fade by distance only. ``fogvolume.py`` and ``atmosphere.py`` hold the grid's and the aerial perspective's arithmetic with no device in it, and the device pass records the passes that use it.

.. _guide-media-weather:

Weather
-------

The problem
~~~~~~~~~~~

Rain changes three things in a picture. A wet surface is darker and glossier: water fills the pores of the material, which darkens and saturates its colour, and a film of water over it adds a second specular lobe with the
roughness of water on that grain. Water stands in puddles where the ground faces up, and the puddle is a mirror, ringed by the drops. The drops themselves are streaks of light, bright where a lamp lights them and invisible against a dark sky.
Tatarchuk and Isidoro (2006) present a rain system for city environments that an artist can direct, with the ripples and puddles on the streets among its parts. ``plans/RT-REALTIME-PARITY.md`` lists rain on surfaces, wet roughness and darkening, puddle
reflections and falling rain lit by the scene as a goal after the `author's reconstruction of the GTA VI renderer <https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far>`_.

Source files: ``scenegraph/weather.py`` (the ``Weather`` node), ``passes/device/weatherblock.py`` (what the lit shader reads, with no device), ``shaders/slang/_weather.slang`` (the wet surface),
``passes/device/raindrawer.py`` and ``shaders/slang/rain.slang`` (the streaks). Tests: ``tests/unit/backends/vulkan/test_vulkan_weather.py``, with ``test_weather_node.py`` and ``test_weather_rain.py`` for the node and the arithmetic. :doc:`../weather` is the
user guide, with the node's fields.

A wet surface
~~~~~~~~~~~~~

The ``weather`` option (env ``OPENGLCONTEXT_WEATHER``, off by default) compiles the wet surface into every lit pipeline. The frame block's last two vectors hold the scene's ``Weather``: wetness, puddles, rain and the clock, then
the puddle frequency, the wind and a 1 that says the frame has weather (``weatherblock.frame_block``). A frame without weather has zeros there.
The lit shader (``_lit_shade.slang``) and the shading of a traced reflection's hit (``_rt_scene_hit.slang``) call ``wet_surface`` with the surface's albedo, roughness, metallic factor and its normal, and use what it returns. A surface sets its material's
``wettable`` field false to stay dry.

The puddle mask is the product of two terms: the share of the geometric normal that points up, which is 1 within 14 degrees of horizontal and 0 beyond 37, and a two-octave value noise over the world's ground plane thresholded by the node's ``puddles``.
The noise depends on the world position alone, so a puddle stands still as the camera moves and is the same on every surface at that place:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_weather.slang
   :language: hlsl
   :start-at: void puddle_masks(float4 weather0, float4 weather1, float3 world, float up_facing, out float puddle, out float rim) {
   :end-at: rim = flat_ground * smoothstep(threshold - 0.12, threshold, height);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_weather.slang, puddle_masks

The rim is a damp ring just outside the puddle's threshold. The wet surface takes the larger of the wetness, the rim and the puddle as its wetness :math:`w`, and changes the material:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_weather.slang
   :language: hlsl
   :start-at: float darkening = wet * (1.0 - metallic);
   :end-at: result.film = min(wet * 0.5 + puddle * 0.45, 0.95) * smoothstep(-0.2, 0.6, geometric_normal.y);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_weather.slang, wet_surface

The albedo is raised to the power :math:`1 + 0.6\,w` (a metal, with no pores, is left alone), which darkens it and raises its saturation. The roughness moves toward :math:`0.04 + 0.14\,r` for a surface of roughness :math:`r` and is never raised. In a
puddle it goes to 0.03 and the albedo darkens by a further 30 per cent. The film is the clearcoat lobe of the lit shader (the lobe a clearcoated material has), with a strength of :math:`0.5\,w` and the puddle's own 0.45, falling off as the surface turns from up to vertical and nil on a
surface that faces down: water stays on what faces up. The film has the roughness of the surface's grain, so that a thin film on concrete reflects a neon tube as a soft smear, and the roughness of a small puddle in the hollows. Where rain falls, two layers of rings
(0.55 and 0.9 m to a cell) tilt a puddle's normal, each a short wave packet that widens and fades over a second or so (``ripple_slope``).

The traced reflections shade what a ray meets with the same function (the albedo, the roughness and the puddle's normal, but not the film), so a wet wall seen in a puddle is darker.

Rain
~~~~

The rain is one instanced draw of quads with no vertex buffer. The place of a drop is a function of its number and the clock, so the cost is the number of streaks and not the scene's size:

.. literalinclude:: ../../OpenGLContext/shaders/slang/rain.slang
   :language: hlsl
   :start-at: bool far_drop = float(instance) >= rain.fall.w;
   :end-at: float3 head = rain.camera.xyz + relative;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rain.slang, rain_vertex

A drop's start is three hashed numbers in a box, advanced by its velocity (the fall speed, varied 0.85 to 1.15 by the drop, and nine tenths of the wind) times the clock. The line ``relative = relative - side * floor(relative / side + 0.5)`` wraps the
drop into the box about the camera, so that the rain is a fixed field of drops that the camera passes through, and a drop stands still in the world as the camera moves. Two boxes hold the drops: the near box, of half-side ``rainRadius`` (14 m by default), and a far box 3.2 times as wide with three times as many drops, whose
drops fade in as the near box's fade out. At a ``rainIntensity`` of 1, :math:`16{,}384 + 3 \cdot 16{,}384 = 65{,}536` streaks are drawn, and rain falls to 45 m from the eye (``raindrawer.streaks_drawn``).

A streak at a distance is thinner than a pixel. The pass widens it to at least 1.1 pixels and lengthens it to at least 6, and keeps at least 0.3 of the light of a pixel, because a drop that thin is blurred by its fall and by the exposure, and
a coverage computed from its geometry would lose it:

.. literalinclude:: ../../OpenGLContext/passes/device/raindrawer.py
   :language: python
   :pyobject: streak_extent
   :lineno-match:
   :caption: OpenGLContext/passes/device/raindrawer.py, streak_extent

A streak is lit by the lights of the tile it is in (the tile lists of :ref:`vulkan-lights`), at most 16 of them, by each light's colour, distance and cone, and by a phase factor that scatters forward:

.. literalinclude:: ../../OpenGLContext/shaders/slang/rain.slang
   :language: hlsl
   :start-at: float behind = saturate(dot(l, seen) * 0.5 + 0.5);
   :end-at: total = total + light.color.rgb * light.kind.y * attenuation * phase;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rain.slang, rain_light

``behind`` is 1 when the light is behind the streak as the eye sees it. The phase goes from 0.25 to 2.0, a ratio of 8, so a streak with a lamp directly behind it is eight times as bright as one lit from the side. The factor stands in for the forward scattering of a drop. It is a lobe chosen for the picture and not a physical phase function. The sky adds a faint light, so streaks show in a lamp's light and are lost against a dark sky. The draw is additive (``BLEND_ADDITIVE``), tested against the frame's depth, and writes none. It is a
layer node (``RainDrawer``), drawn in the colour pass, and the fog then hazes it with the surface behind it.

.. figure:: ../images/frame/compare-weather.jpg
   :alt: The showcase hero dry, wet, and in a storm.

   ``compare-weather``: the hero with ``weather`` on and a ``Weather`` node of wetness 0, then a wet state, then rain. Look at the road: the albedo darkens, the lamps' reflections sharpen, and the puddles mirror the neon.

.. figure:: ../images/frame/compare-weather-crop.jpg
   :alt: A crop, enlarged twice, of the weather pictures.

   A crop, enlarged twice, of the same pictures.

.. figure:: ../images/frame/compare-weather-diff.jpg
   :alt: The difference between the weather pictures, amplified.

   The amplified difference between the pictures.

Cost, measurements and limits
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On a Radeon 8060S through Mesa, at 3840 by 2160 drawn from 1080p with traced shadows, reflections and occlusion, bloom and ambient occlusion, walking the street of ``oglc-weather-demo`` (from ``openglcontext-raytrace-demo``) (``docs/weather.rst``,
median of three runs, the rows of ``RT-REALTIME-PARITY.md`` dated 2026-12-06): the option off 7.0 ms, on and dry 7.0, wet 7.7, rain 7.9 and a storm 7.6. The option adds no time while the scene is dry. Wetness and puddles add about 0.7 ms. The rain adds under the 0.3 ms by which the runs differ. Timed alone (3840 by 2160 from 1080p, 696 frames, card timestamps, a scene of eight lamps and seven pillars), 65,536 streaks cost 0.05 and 0.06 ms
over no rain in two runs. The vertex stage places each streak, and each of its four vertices walks at most 16 lights.

Limits:

* The wet surface applies to the lit pass's materials. Terrain, vegetation, particles, water and the other layer nodes are drawn as they were without weather.
* A puddle needs a face within about 37 degrees of horizontal, and follows the face and not a modelled hollow. It does not collect against a kerb.
* Rain is not shadowed and does not stop at a roof. A surface under a canopy is as wet as one beside it, unless its material is not ``wettable``.
* Splashes where drops land are not drawn. The rings on a puddle are the effect of a drop on water.
* The rain is a box of one density that follows the camera. A camera moving fast through it sees the streaks near the box's faces fade and slide.

Alternatives
~~~~~~~~~~~~

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Technique
     - What it gives and costs
     - In the engine
   * - Rain as particles with a rain-streak texture
     - Each drop is simulated and can collide and splash. The cost is the particle count and the sorting of their blend.
     - The particle emitters exist (:doc:`../particles`). The weather's rain is not simulated: a drop is a function of its number and the clock.
   * - A screen-space rain overlay (a streak texture scrolled over the frame)
     - One full-screen draw, with no parallax and no light.
     - No.
   * - A wetness mask in the material (a texture or a vertex colour per surface)
     - The artist places wet areas. No code runs per frame.
     - ``wettable`` is a switch per material. The wetness is a global field of the Weather node.
   * - Puddles by accumulation (a height map or a depth capture of the scene from above)
     - Water collects in hollows and against kerbs. It needs a capture or a simulation.
     - No. Puddles are a noise mask on faces that point up.
   * - Splash particles and drips
     - The impact of each drop.
     - No.

.. _guide-media-water:

Traced water
------------

The problem
~~~~~~~~~~~

The colour of a water surface is the sum of two rays. One bends into the water (refraction, Snell's law), crosses the water to what lies under it, and is attenuated on the way. The other reflects off the surface. Fresnel's equation
gives the share of each: about 2 per cent of the light reflects looking straight down at water (an index of refraction of 1.33) and most of it reflects across the surface at a glance. The water's ripples tilt the normal and break both rays up.
Light that has crossed the water is attenuated by the Beer-Lambert law of :ref:`the first section <guide-media-equation>`, and the extinction differs by wavelength: red goes first in clear water, which turns what is deep green and blue.
The sun's light bent by the waves gathers on the bed in bright patterns, the caustics.

Source files: ``passes/device/tracedwater.py`` (the pass and its data), ``shaders/slang/water.slang`` (the shading), ``water_depth.slang`` (a copy of the frame's depth), ``_lit_waves.slang`` (the wave field, which the vertex stage and
the caustics read). Tests: ``tests/unit/backends/vulkan/test_vulkan_ray_water.py`` (pictures, caustics, foam, the body and the films), ``tests/unit/backends/webgpu/test_webgpu_water.py``. :ref:`water-traced` in the water guide has the pass's options and the style fields.
``plans/RT-REALTIME-PARITY.md`` lists traced reflection and refraction of the sheet as a goal after the `author's reconstruction of the GTA VI renderer <https://ben3d.ca/blog/gta-6-graphics-rendering-what-we-know-so-far>`_.

Data flow
~~~~~~~~~

With ``water.traced`` on (env ``OPENGLCONTEXT_RAY_WATER``, off by default) on a device that traces reflections (ray queries, a table of 1,024 textures), reads depth texel by texel and renders to ``r32float``, a sheet is not a blended surface. Its draw is not among
the blended steps, and the pass shades it once, after the opaque surfaces are lit and before the screen-space passes:

.. literalinclude:: ../../OpenGLContext/passes/device/screenstage.py
   :language: python
   :pyobject: DeviceScreen.encode_water
   :lineno-match:
   :caption: OpenGLContext/passes/device/screenstage.py, DeviceScreen.encode_water

.. literalinclude:: ../../OpenGLContext/passes/device/tracedwater.py
   :language: python
   :pyobject: eligible
   :lineno-match:
   :caption: OpenGLContext/passes/device/tracedwater.py, eligible

A draw is a sheet when a wave moves its mesh and it is drawn once, on its own, with no skin, no instancing, no wireframe and no glass. The pass copies the lit picture (a texture of the colour target's format, ``rgba16float`` with bloom) and then records three passes over the sheets:

#. The rays (``water_rays_fragment``). The sheets are drawn into two ``rgba32float`` textures, which hold for each pixel a sheet covers the origin of its reflection ray, the sheet's roughness and the ray's direction. A depth buffer keeps the nearest sheet's ray.
#. The trace (``water_trace_compute``). A compute shader traces each ray, shades what it meets and writes the colour, with the distance to it in alpha, to an ``rgba16float`` texture.
#. The sheets. Each is drawn over the colour target, tested against a depth buffer of the pass's own, and a fragment reads its pixel's reflection from that texture. A fragment behind the opaque surface is discarded.

The reflection is traced apart from the draw that shades the sheet because a compute shader crosses the ray scene in less time than a fragment shader does. On a Radeon 8060S, at 3840 by 2160 drawn from 1920 by 1080 over the showcase's quay, the three passes take 4.7 ms. The textures between them hold 40 bytes for each pixel of the render size.

.. literalinclude:: ../../OpenGLContext/shaders/slang/water.slang
   :language: hlsl
   :start-at: void water_trace_compute(uint3 id : SV_DispatchThreadID) {
   :end-at: traced_out[at] = origin.w > 0.0 ? traced_ray(at, origin) : float4(0.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/water.slang, a thread a ray

The inputs of the sheet's fragment:

* The opaque depth, as a texture, and the copy of the lit colour.
* The frame before: its finished colour (``ColorHistory``) and the opaque depth it was drawn with, copied to an ``r32float`` texture at the end of the pass (``water_depth.slang``). A reflection ray's hit that was on screen a frame ago reads its colour there.
* The sheet's block: the wave field's rows, the medium's colour and visibility, the refraction index, the foam and film settings, and the world-to-sheet matrix that the wave field is a function of.
* The ray scene, with its hit records, and the tile lists of the lights, for the rays toward the lights.
* The traced reflection.

A frame with screen-space passes draws its G-buffer before the water, and the pass draws the sheet with the G-buffer's surface attachment as a second target
(``water_gbuffer_fragment``). Over the pixels the sheet covers it writes surface class 0, the class of a pixel with no lit surface. The G-buffer there holds the bed under the water, and every
screen-space pass skips a pixel of class 0: the traces cast no ray for it and the corrections leave its colour as the sheet made it, so the bed's occlusion, bounce light and
reflection are not applied over the water.

With ``water.reflectionScale`` 0.5 the rays are drawn and traced at half the width and height of the pass, one for each 2 by 2 pixels,
along the swell's normal with the ripple's waves of 8 or more pixels on it (``rippled_normal``). Where a sheet covers a texel, alpha holds the distance to what its ray met, or -1
where it met nothing, and 0 elsewhere. A pixel of the sheet then reads the reflection there through ``half_reflection_at``: the hits' distance at the
pixel, the point the pixel's own rippled ray reaches at that distance, and the texels the half-size ray of that point lands in, found from how the traced ray and
the sheet's point change across the screen (``HalfTrace``) and at most ``HALF_REACH_PIXELS`` away.

With ``water.reflectionShare`` 4 the compute shader traces one ray of each 2 by 2 quad of pixels and writes what it met to all four.

The vertex stage moves each vertex by the swell of the wave field. The fragment stage adds the ripple per pixel (``wave_ripple``).

What is under the sheet
~~~~~~~~~~~~~~~~~~~~~~~

The depth of the water at a pixel is the distance along the view ray from the sheet to the opaque surface behind it, taken from the opaque depth. The refracted ray is read from the lit picture where the bent ray lands, unless that point is in front of the sheet or off the screen, when the
picture at the pixel's own place is read instead:

.. literalinclude:: ../../OpenGLContext/shaders/slang/water.slang
   :language: hlsl
   :start-at: float3 bent = refract(-v, n, 1.0 / ior);
   :end-at: float3 bed = lit_colour.SampleLevel(linear_sampler, seen_at, 0.0).rgb;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/water.slang, the picture under the sheet

The bent ray is the lit picture read at the screen position of ``p + bent * depth``, which stands for the true intersection of the bent ray with the bed. A bed the screen does not show is read where it
is not. The picture is then attenuated:

.. literalinclude:: ../../OpenGLContext/shaders/slang/water.slang
   :language: hlsl
   :start-at: float visibility = max(water.medium.w, 0.05);
   :end-at: float3 transmitted = exp(-(3.912 * depth_of_water / visibility) * water.absorb.xyz);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/water.slang, Beer-Lambert in the water

The extinction is chosen by a distance a person can see: the medium's ``visibility`` is the distance over which a channel with an ``absorb`` of 1 falls to a fiftieth, so :math:`\sigma = \ln 50 / \text{visibility} = 3.912 / \text{visibility}`. ``absorb`` multiplies it for each colour channel
(1.0, 0.55 and 0.4 for red, green and blue in clear water, so that red falls to a fiftieth at the visibility and goes first). What the transmittance takes away is replaced by the water's own colour, scaled by the sky and the lights that reach the surface:

.. literalinclude:: ../../OpenGLContext/shaders/slang/water.slang
   :language: hlsl
   :start-at: float3 body_light = water.medium.rgb * water.foam.z * max(arriving, float3(0.25)) * exposure;
   :end-at: float3 colour = under * (1.0 - fresnel) + reflected * fresnel + specular * exposure;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/water.slang, the sum of the sheet

``under`` is :math:`T\,L_{\mathrm{bed}} + (1 - T)\,L_{\mathrm{water}}`, the integral of section one for a medium that scatters one colour evenly. ``fresnel`` is Schlick's form at the index 1.33. ``reflected`` is a ray along the mirror of the
rippled normal into the frame's ray scene, shaded where it meets a surface by the code that shades a traced reflection's hit (``_rt_scene_hit.slang``), and the environment where it escapes. A ray that would dip under the sheet's plane, which the far side of a wave does to a low view, is lifted above it, since the
ray scene does not hold the water. The ``specular`` term is the highlight of each light of the sheet's tile on the rippled surface, with a ray toward it where the light casts.

Foam, caustics and films
~~~~~~~~~~~~~~~~~~~~~~~~

Foam is a drifting noise pattern 0.4 m across, shown where the water is under 0.3 m deep (the sheet meets a quay, a hull or a post) and on crests where the swell's plan is pinched (the wave field's ``fold``). It is lit by the arriving light and mixed over the colour.

The caustics use the sun, the first directional light. The sun's rays bend at the sheet by the slope of the waves, so a patch of the surface lights a patch of the bed whose area differs. The light is divided by that area, and the area's change is the
curvature of the height, which the wave field gives in closed form:

.. literalinclude:: ../../OpenGLContext/shaders/slang/water.slang
   :language: hlsl
   :start-at: float caustic_gain(float2 at, float depth, float ior) {
   :end-at: return min(1.0 / max(abs(determinant), 0.1), CAUSTIC_PEAK);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/water.slang, caustic_gain

``determinant`` is that of the map from the surface's patch to the bed's, :math:`\det(I + r\,H)` for the Hessian :math:`H` of the height and the reach :math:`r = d\,(1 - 1/\text{ior})` at depth :math:`d`. Where the determinant
approaches 0 the rays focus, so the gain is capped at 5 (``CAUSTIC_PEAK``) and the determinant floored at 0.1. The caustics' gain fades with the depth of the bed to 2 per cent of its strength at twice the medium's visibility, and the bed has none where a traced shadow says the sun does not reach it. This is a closed-form
approximation and not a photon trace: it gives the pattern's brightness at each point of the bed from the surface's curvature, with no focusing between surfaces. Guardado and Sánchez-Crespo (2004) describe a texture-based alternative.

Styles add the water's body (``bodyVisibility``, ``bodyColor``, ``bodyAbsorption``) and films on its surface: oil slicks, floating litter and foam in lines along the wind (:ref:`water-body`, :ref:`water-films`).

Cost, measurements and limits
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On a Radeon 8060S through Mesa at 3840 by 2160 drawn from 1080p (``docs/water.rst``), the canal of ``oglc-water-demo`` (from ``openglcontext-raytrace-demo``) takes a median 10.9 ms a frame with no water, 12.1 to 12.7 ms with the water traced, and 17.9 to 19.1 ms with it blended and planar-mirrored (two runs of 300 frames each). A
9 by 9 field of 28 m sheets seen to the horizon at 3840 by 2160 with no upscaling takes 3.8 ms of the water pass in the ``LAKE`` style and 4.6 ms in ``CHOPPY``, with caustics at 0.5. The pass walks the lights of each tile, so a scene of hundreds of lights costs a sheet the lights that reach its tiles.

Limits: a camera under the surface sees no sheet. A frame of several views or an X3D layer stack draws its water blended. The picture under the water is read from the screen, so a bed behind something in front of the sheet reads the picture at the pixel's own place. Skinned meshes, water and other
shapes moved in their vertex stage are not in the ray scene, so they are not reflected, and a sheet does not reflect another. One ``Medium`` (``MEDIA['water']``) serves every sheet that has no style body.

.. _guide-media-water-alternatives:

Alternatives
~~~~~~~~~~~~

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Technique
     - What it gives and costs
     - In the engine
   * - Planar reflection (the scene drawn again through the camera mirrored in the water's plane)
     - Exact for a flat surface, at the cost of a second view. The ripple only distorts the read, and things that are transparent are not in it.
     - Yes, with the sheet blended: the engine's planar reflections (:ref:`water-reflection`). The traced path draws no mirror view.
   * - Screen-space reflection
     - Cheap, and blind to what the screen does not show.
     - Not for water. The traced pass reflects by ray and takes a hit that was on screen a frame ago from the frame before.
   * - A reflection probe or the sky alone
     - One cube map for the whole surface.
     - Where a ray leaves the scene it reads the environment (``env_radiance``).
   * - A blended sheet with the bed visible through its transparency
     - No refraction: the bed shows undisplaced. It draws in the blended steps in order.
     - Yes: blended water, and the traced sheet when the option is off or the device lacks ray queries.
   * - Screen-space refraction (a copy of the opaque picture read at an offset)
     - Cheap refraction of what the screen holds.
     - Yes, which is the picture-under-the-sheet read of this pass.
   * - A wave field by FFT of a spectrum, or a shallow-water simulation
     - Water that responds to objects (wakes, ripples from impacts).
     - No. The wave field is a spectrum of analytic waves summed at each point (:ref:`water-wave-field`).

.. _guide-media-oit:

Transparency
------------

The problem
~~~~~~~~~~~

A transparent surface with opacity :math:`a` and colour :math:`c` lays :math:`c\,a + C_{\mathrm{behind}}\,(1 - a)` over what is behind it. This operator, ``over``, is not commutative: two layers give different colours in the two orders. A frame that blends
surfaces must therefore draw them from the farthest to the nearest, which means sorting. Sorting per object gets two intersecting objects wrong, and a single object that covers itself (a sphere seen through its own near side) wrong as well. Sorting per triangle costs the CPU the
sort and breaks the draws' batching.

Weighted blended order-independent transparency (McGuire and Bavoil, 2013) replaces ``over`` by an operator that is a sum, so that the order does not matter. For layers :math:`i` with colours :math:`c_i`, opacities :math:`a_i` and weights :math:`w_i`:

.. math::

   C = (1 - \textstyle\prod_i (1 - a_i))\;\frac{\sum_i c_i a_i w_i}{\sum_i a_i w_i} \;+\; C_{\mathrm{background}}\,\textstyle\prod_i (1 - a_i)

The coverage :math:`1 - \prod(1-a_i)` is exact, and is the coverage that sorted blending also gives. The colour is a weighted average of the layers' colours, with the weights :math:`a_i w_i`. A sum can be accumulated by additive blending in any order, the product by a blend that multiplies, so
one pass over the transparent surfaces with two render targets computes every term, and a second pass lays the result over the frame. The method is an approximation: sorted blending weights a layer by the layers in front of it, and this one weights by :math:`w_i`, which can depend only on the layer's own opacity and depth.
It is exact for one layer and for layers whose weights follow the order of their depth. Where the weights do not follow it, the result is the average of the layers, which the example below measures.

Source files: ``passes/device/oittargets.py`` (the targets, the blend states, the runs of draws), ``shaders/slang/pbr_lit.slang`` (``fragment_weighted``) and ``shaders/slang/oit.slang`` (the composite). The GL pass has the same in ``passes/oit.py`` and ``shaders/_oit_inc.glsl``. The option is ``orderIndependentTransparency``
(env ``OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY``, on by default). Tests: ``tests/unit/backends/webgpu/test_webgpu_oit.py`` (the composite, the runs, the order independence of a drawn frame).

The two targets
~~~~~~~~~~~~~~~

The lit shader's weighted entry point shades the fragment with the lit shader's own ``shade``, takes the fragment's opacity, and writes:

.. literalinclude:: ../../OpenGLContext/shaders/slang/pbr_lit.slang
   :language: hlsl
   :start-at: WeightedOutput fragment_weighted(VertexOutput input, bool front : SV_IsFrontFace) {
   :end-at: return weigh(shade(input, front, object, false), input);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/pbr_lit.slang, fragment_weighted

The first target holds :math:`c\,a\,w` in rgb. The second holds :math:`a\,w`. The blend states do the sums:

.. literalinclude:: ../../OpenGLContext/passes/device/oittargets.py
   :language: python
   :start-at: ACCUMULATE_BLEND = BlendState(
   :end-at: ACCUMULATE_BLEND = BlendState(
   :lineno-match:
   :caption: OpenGLContext/passes/device/oittargets.py, ACCUMULATE_BLEND

The colour terms are ``ONE, ONE, ADD``: the target adds the fragment's output. The alpha terms are ``ZERO, ONE_MINUS_SRC_ALPHA``: the target's alpha becomes its alpha times :math:`1 - a`, the running product of what the layers let through. The targets are cleared to
(0, 0, 0, 1), nothing added and all the light let through (``CLEAR``). The first is ``rgba16float`` and the second ``r16float``. The pipeline tests depth against the opaque surfaces' depth (``LESS_EQUAL``) and writes none, so a
layer is hidden by an opaque surface in front and not by another layer. The composite is one full-screen draw:

.. literalinclude:: ../../OpenGLContext/shaders/slang/oit.slang
   :language: hlsl
   :start-at: float4 compose_fragment(float4 frag : SV_Position) : SV_Target {
   :end-at: return float4(covered * accum.rgb / clamp(total, 0.001, 50000.0), covered);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/oit.slang, compose_fragment

The composite writes the average colour times the coverage, premultiplied, with the coverage as alpha, and the blend ``COMPOSE_BLEND`` (``ONE, ONE_MINUS_SRC_ALPHA``) lays it over the frame, which multiplies the frame by the product of ``1 - a``. A pixel nothing covered
(the product is still 1) is discarded. Two clamps keep the division finite: the sum of weights is held between 0.001 and 50,000.

.. figure:: ../images/frame/oit.accumulated.jpg
   :alt: The weighted sum of the blended surfaces of the showcase hero frame.

   ``oit.accumulated``: the weighted sum of the blended surfaces, premultiplied. The alpha channel holds the product of one minus each surface's opacity, which this picture does not draw.

.. figure:: ../images/frame/oit.weights.jpg
   :alt: The sum of the weights of the blended surfaces of the showcase hero frame.

   ``oit.weights``: the sum of :math:`a\,w` of the blended surfaces, one channel in an ``r16float`` target. It is 0 where no blended surface covers the pixel, and a pixel covered by one layer of opacity 0.5 holds 1500, so the picture is a coverage map weighted by opacity.

The weight function
~~~~~~~~~~~~~~~~~~~

The weight is a design choice of the method. It is meant to make a nearer and more opaque layer count for more, and it depends on the scene's depth range. The engine's is the one of X_ITE 16.4.3 (``oit.py`` cites its licence):

.. math::

   w(a, z) = \operatorname{clamp}\Big( \big(\min(1, 10a) + 0.01\big)^3 \cdot 10^8 \cdot (1 - 0.9z)^3,\; 0.01,\; 3000 \Big)

for an opacity :math:`a` and the fragment's window depth :math:`z` (0 at the near plane, 1 at the far plane). The factor of :math:`10^8` brings the product into the range of the cap, so that the cap is what the weight is for most layers. The table from the NumPy example shows it:

.. code-block:: text

   weight by opacity (rows) and window depth 0, 0.5, 0.9, 0.99, 1:
     a=0.005  3000.0  3000.0   148.2    28.0    21.6
     a=0.01   3000.0  3000.0   912.9   172.4   133.1
     a=0.02   3000.0  3000.0  3000.0  1199.3   926.1
     a=0.03   3000.0  3000.0  3000.0  3000.0  2979.1
     a=0.1    3000.0  3000.0  3000.0  3000.0  3000.0
     a=0.5    3000.0  3000.0  3000.0  3000.0  3000.0
     a=1      3000.0  3000.0  3000.0  3000.0  3000.0

A layer of opacity 0.031 or more has the weight 3000 at every window depth. Its depth does not enter. The depth term acts only on layers more transparent than that (smoke, a veil, a ghost), and then only toward the far plane,
where a perspective depth buffer puts most of the scene. For the opacities of glass, foliage and tinted panels, the composite is the average of the layers' colours weighted by their opacities: two layers of opacity 0.5 are mixed evenly, whichever is in front.
That is the order independence, and it is also the method's error against a sorted blend.

.. literalinclude:: examples/media_oit.py
   :language: python
   :pyobject: weighted_blended
   :lineno-match:
   :caption: docs/guide/examples/media_oit.py, weighted_blended

``python docs/guide/examples/media_oit.py`` prints the comparisons. A red layer in front of a blue one, both of opacity 0.5, over black:

* The sorted blend gives (0.50, 0, 0.25): the near layer counts for its opacity 0.5, the far one for 0.5 of what the near one lets through.
* The weighted blend gives (0.375, 0, 0.375): the coverage is 0.75, and the layers share it equally.

Each layer's share of the colour is off by 0.125. For three layers of opacity 0.37 over a grey, the largest channel differs by 0.096 (0.50, 0.38, 0.34 sorted; 0.40, 0.40, 0.43 weighted), and for
opacity 0.5 by 0.167. With the layers drawn in all six orders the results differ by 0 in 64-bit floats, and the example's test holds it under 1e-3 with each target rounded to 16-bit floats, as the engine's targets are.

The 16-bit float targets have a range. A sum of weights of 3000 each passes the 50,000 at which the composite clamps its divisor after 17 layers, and the format's largest value (65,504) after 22. Past the clamp the composite divides by 50,000 and the colour
is brighter than the average. A pixel with that many nearly opaque layers (a pile of panes seen edge on) can reach it.

Runs, and why the composite recurs in the pass list
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The frame sorts its blended draws farthest first by the eye-space depth of each shape's origin, then cuts the list into runs. A run of draws that go through the targets is one weighted step. A draw that blends in order (text, and any shape for which ``Shape.drawsWeighted()`` is false: an appearance with a program of its own, a
blend or depth mode, or a geometry that blends in order) cuts the run. It is drawn over the frame after the weighted run before it, so that text in front of a surface hides what is behind the text:

.. literalinclude:: ../../OpenGLContext/passes/device/oittargets.py
   :language: python
   :pyobject: runs_of
   :lineno-match:
   :caption: OpenGLContext/passes/device/oittargets.py, runs_of

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :pyobject: DevicePass.plan_steps
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass.plan_steps

A weighted step is two passes: a render pass into the two targets, which clears them, and the composite. So a frame has one such pair for each weighted run. With one run, the passes of a frame of three overlapping veils are the colour pass, the weighted pass (``rgba16float`` with one extra attachment, clearing) and ``oittargets.compose``. With a text between two veils
(``tests/helpers/scenes/order_independent_transparency.veils_and_text``), the list has two pairs: colour pass, weighted pass, composite, the pass of the text, weighted pass, composite. Each weighted step reuses the same two targets and clears them. A debug read of ``oit.accumulated`` or ``oit.weights`` shows the **last** run of the frame.
A frame that draws into a captured view (a mirror, a zone's probe, each face of a cube) or into each part of an X3D layer stack has its own runs there, and composites into that view's colour target (``draw_frame``, where ``targets.compose(frame, held.color, face or 0)`` follows the pass of each weighted step).
The targets are made once for each size and kept; a frame with no blended draw makes none.

Because the weighted passes test against the opaque depth and write none, the passes after them read the opaque depth: the fog (:ref:`above <guide-media-fog>`) hazes a blended surface as the opaque surface behind it, and the screen-space reflections and occlusion do not meet the surface, which writes no G-buffer.
The measured time of the blended surfaces in the hero frame is 0.52 ms (``plans/VULKAN-GPU-TIME.md``, 3840 by 2160 from 1080p, Radeon 8060S, 2026-12-08).

.. _guide-media-glass:

Glass: transmission and the backdrop
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A material with ``KHR_materials_transmission`` lets light through and bends it. A blended surface cannot show that: it adds the colour behind it at the pixel's own place. The glass is drawn by the lit shader with a copy of the opaque picture to read. The transmission mode (``transmission``, env
``OPENGLCONTEXT_TRANSMISSION``) chooses among three routings (``glassdraws.route``):

.. literalinclude:: ../../OpenGLContext/passes/device/glassdraws.py
   :language: python
   :pyobject: route
   :lineno-match:
   :caption: OpenGLContext/passes/device/glassdraws.py, route

In ``full`` the frame copies the opaque colour into a backdrop (``Backdrop.record``): an ``rgba8unorm`` texture with a mip chain down to one texel on the longer side, each level one bilinear read of the level above (blits in one step of the frame on Vulkan, a draw of ``transmission.slang`` for each on WebGPU), and
the glass is drawn over it, farthest first. In a frame of 64 pixels that is 7 levels. ``blend`` draws glass as a blended surface of opacity ``1 - transmission``, no less than 0.08, which is what a software adapter does under ``auto``. ``off`` draws it solid. A draw that blends already goes with the blended ones and transmits nothing.

The shader reads the backdrop where the refracted ray leaves the volume of the material's ``thickness``, at a mip chosen by the roughness, so that rough glass blurs what is behind it:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_environment.slang
   :language: hlsl
   :start-at: float3 absorption = float3(1.0);
   :end-at: float mip = roughness * clamp(ior * 2.0 - 2.0, 0.0, 1.0) * float(levels - 1u);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_environment.slang, transmitted_light

The material states its colour change by a distance as ``attenuationColor`` and ``attenuationDistance``: the colour white light has after that distance in the material. The shader turns it into an extinction :math:`\sigma = -\ln(\text{colour}) / \text{distance}` for each channel and applies the Beer-Lambert law over the thickness:
:math:`e^{-\sigma\,t}`, the same law as the fog's and the water's. A ``dispersion`` above 0 reads the three channels at three indices of refraction. The backdrop is read at the screen position of the point that the refracted ray reaches, so the refraction is a screen-space one: what is off the screen, or in front of the glass, is not there.

Limits of the backdrop: it is 8 bits a channel, as the GL buffer is, so a linear HDR frame is clamped to 0 to 1 before it is read (a lamp seen through glass is not brighter than white). The glass lives in the draw's ``Mapping`` block, so a glass draw is never part of an instanced group. Glass does not see
other glass: both draw over the same backdrop, farthest first, and the nearer glass does not appear in the farther's refraction. :ref:`webgpu-transmission` has the full list. Tests: ``tests/unit/backends/webgpu/test_webgpu_glass.py``.

Volume scatter
~~~~~~~~~~~~~~

``KHR_materials_volume_scatter`` describes a material (skin, wax, marble) that scatters light inside its volume. The engine draws the shapes with that extension into a 32-bit float target before the colour passes (``scattertargets.ScatterTargets``, ``fragment_scatter``): the light their diffuse transmission takes in, in rgb, and the distance in front of the eye
in alpha. The lit pass reads the buffer texel by texel at 55 golden-angle offsets around each fragment of a scattering material, weighted by the Burley diffusion profile over the distance between the two points (``subsurface_light``, ``_lit_scatter.slang``). This is a screen-space approximation of light that has scattered many times: the profile gives the
spread, and the buffer gives the light that entered nearby. The buffer is drawn before the colour passes and read by them, so the pass order is scatter, then the colour pass, and a blended surface reads an empty buffer and gets no subsurface light. :ref:`webgpu-volume-scatter` has the details. Tests: ``tests/unit/backends/webgpu/test_webgpu_scatter.py``, ``tests/unit/backends/vulkan/test_vulkan_volume_scatter.py``.

.. figure:: ../images/frame/compare-fog.jpg
   :alt: The showcase hero without and with volumetric fog.

   ``compare-fog``: the hero with ``fog.enabled`` off and on. Look at the lit air about the lamps and the lighter, bluer towers in the distance.

.. figure:: ../images/frame/compare-fog-crop.jpg
   :alt: A crop, enlarged twice, of the fog pictures.

   A crop, enlarged twice, of the same pictures.

.. figure:: ../images/frame/compare-fog-diff.jpg
   :alt: The difference between the fog pictures, amplified.

   The amplified difference between the pictures.

.. figure:: ../images/frame/compare-water.jpg
   :alt: A canal drawn with blended planar water and with traced water.

   ``compare-water``: a canal with ``water.traced`` off (a blended sheet over a planar mirror) and on. Look at the bed through the water, the refraction of the bridge's pillars and the caustics.

.. figure:: ../images/frame/compare-transparency.jpg
   :alt: Overlapping glass panes drawn sorted and with weighted blending.

   ``compare-transparency``: overlapping translucent panes with ``orderIndependentTransparency`` off (sorted by origin) and on. Look at the pane that crosses another, which a sort by origin draws in one order only.

Alternatives
~~~~~~~~~~~~

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Technique
     - What it gives and costs
     - In the engine
   * - Sorted blending (back to front)
     - Exact for objects that do not intersect or cover themselves. Needs the sort, and a sort per object cannot order two crossing surfaces.
     - Yes: ``orderIndependentTransparency`` off, text, and shapes for which ``drawsWeighted()`` is false. The order is the eye-space depth of the shape's origin.
   * - Weighted blended OIT (McGuire and Bavoil)
     - One pass, two targets, no sort, a fixed bandwidth. An approximation: the result is a weighted average, and the weight is tuned to the scene.
     - Yes, with the weight of X_ITE.
   * - Coloured transmission in weighted OIT (McGuire and Mara)
     - Adds coloured transmission, diffusion and refraction to the weighted scheme, with order-independent draw calls.
     - No.
   * - Depth peeling (Everitt)
     - Exact. One pass over the geometry for each layer, so a scene with many layers costs that many passes. Dual peeling takes two layers a pass.
     - No.
   * - Per-pixel linked lists (Yang et al.)
     - Exact. Stores every fragment, sorts them per pixel in a resolve. Memory grows with the scene's depth complexity, and an overflowing list loses fragments.
     - No.
   * - Moment-based OIT (Münstermann et al.)
     - Stores a few moments of the per-pixel log transmittance in additive targets and reconstructs the transmittance function from them, which is a fixed bandwidth.
     - No.
   * - Stochastic transparency and alpha to coverage (Enderton et al.)
     - Screen-door transparency with random stipple patterns per sample: a fragment covers the share of a pixel's samples its opacity says, and many samples or a filter hide the noise. Alpha to coverage is the same coverage with a fixed pattern, on a multisampled target.
     - No. Alpha-masked materials are alpha tested, and the traced passes meet their thinned copies.
   * - A backdrop copy for refraction
     - Refraction of the opaque picture, at the cost of a copy and a mip chain. It cannot show glass through glass.
     - Yes, for ``transmission``.

.. _guide-media-try:

Try it
------

#. ``python docs/guide/examples/media_froxels.py``. Change ``SLICES`` and the arguments of ``thinning_errors`` to see where the rectangle sum stops being a bad approximation. Change ``HISTORY_WEIGHT`` to 0.5 and watch the cell's error rise, then to 0.02 to see the lag.
#. ``python docs/guide/examples/media_oit.py``. Change ``WEIGHT_CAP`` to 100 and read the table, then add a layer of opacity 0.02 to ``three_layers`` and watch the depth start to matter.
#. ``python docs/guide/examples/media_fog.py --size 128 --extinction 0.1``. Add ``--gpu`` on a graphics card. Read the closed form against the target as the extinction rises and the first cell's depth starts to show.
#. ``oglc-fog-demo`` (from ``openglcontext-raytrace-demo``): ``f`` switches the fog, ``[`` and ``]`` halve and double its density, ``a`` steps the anisotropy, ``s`` the sun and ``l`` the lamps. ``--ray-shadows`` traces the shafts' visibility and ``--taa taau --render-scale 0.5`` draws at half size.
#. ``oglc-weather-demo --weather storm``: ``1`` to ``4`` set dry, wet, rain and a storm. Walk the street and watch the puddles keep their place as the camera moves.
#. ``oglc-water-demo``: ``w`` switches the water between traced and blended and planar-mirrored, ``c`` between a calm canal and a choppy one. Compare the bed through the water.
#. Open ``fog.corrected``, ``oit.accumulated`` and ``oit.weights`` with ``debugtargets.picture(context, name)`` after a few frames, and list the frame's passes with ``PassLog.attach(context.windowsystem.device)``. The debug targets are in :ref:`frame-debug-targets`.
#. ``OPENGLCONTEXT_ORDER_INDEPENDENT_TRANSPARENCY=0`` draws every blended surface in order. ``OPENGLCONTEXT_TRANSMISSION=blend`` draws glass as a blended surface, and ``off`` solid.

Debugging
~~~~~~~~~

The targets of this chapter are ``fog.corrected``, ``oit.accumulated`` (rgb the sum of :math:`c\,a\,w`, alpha the product of :math:`1 - a`) and ``oit.weights`` (the sum of :math:`a\,w`). ``DeviceFog.measure()`` times the fog's three passes. ``scripts/gpu_pass_profile.py`` prints the GPU time of each pass of a frame, and ``PassLog`` lists the passes in order: the fog shows as two
``fogpasses.apply`` compute passes and a render pass into ``rgba16float``, the weighted draws as a pass with one extra attachment followed by ``oittargets.compose``, and the water as a pass named for ``tracedwater``.

References
----------

* Nelson Max, `Optical Models for Direct Volume Rendering <https://courses.cs.duke.edu/cps296.8/spring03/papers/max95opticalModelsForDirectVolumeRendering.pdf>`_, IEEE Transactions on Visualization and Computer Graphics 1(2), 1995, pp. 99-108. A review of the optical models for volumes that absorb, glow, reflect or scatter, with the equation of the first section among them.
* Louis G. Henyey and Jesse L. Greenstein, `Diffuse Radiation in the Galaxy <https://articles.adsabs.harvard.edu/pdf/1941ApJ....93...70H>`_, The Astrophysical Journal 93, 1941, pp. 70-83. The phase function the fog and the sun's glow use.
* Jan Novák, Iliyan Georgiev, Johannes Hanika and Wojciech Jarosz, `Monte Carlo Methods for Volumetric Light Transport Simulation <https://doi.org/10.1111/cgf.13383>`_, Computer Graphics Forum 37(2), Eurographics 2018 State of the Art Report, pp. 551-576. A survey of Monte Carlo light transport in media, which covers what a single-scattering grid leaves out.
* Bartlomiej Wronski, `Volumetric Fog: Unified compute shader based solution to atmospheric scattering <https://www.advances.realtimerendering.com/s2014/wronski/bwronski_volumetric_fog_siggraph2014.pdf>`_, SIGGRAPH 2014, Advances in Real-Time Rendering. A frustum-aligned 3D texture lit in compute shaders and integrated in one march, independent of the number of lights.
* Sébastien Hillaire, `Physically Based and Unified Volumetric Rendering in Frostbite <https://www.slideshare.net/DICEStudio/physically-based-and-unified-volumetric-rendering-in-frostbite>`_, SIGGRAPH 2015, Advances in Real-Time Rendering course. Physically based medium parameters, one volume that fog, particles and lights share, and the integral of a slice's light against its transmittance (slide 28).
* Sébastien Hillaire, `Physically Based Sky, Atmosphere and Cloud Rendering in Frostbite <https://www.slideshare.net/DICEStudio/physically-based-sky-atmosphere-and-cloud-rendering-in-frostbite>`_, SIGGRAPH 2016, Physically Based Shading in Theory and Practice course. The sky and aerial perspective, It repeats the in-slice integral of the 2015 talk, which ``fog_integrate.slang`` cites.
* Morgan McGuire and Louis Bavoil, `Weighted Blended Order-Independent Transparency <https://www.jcgt.org/published/0002/02/09/paper.pdf>`_, Journal of Computer Graphics Techniques 2(2), 2013, pp. 122-141. The two targets, the composite and the weight functions.
* Morgan McGuire and Michael Mara, `A Phenomenological Scattering Model for Order-Independent Transparency <https://research.nvidia.com/publication/2016-02_phenomenological-scattering-model-order-independent-transparency>`_, Symposium on Interactive 3D Graphics and Games (I3D) 2016, pp. 149-158. Coloured transmission, diffusion and refraction for order-independent transparency.
* Cedrick Münstermann, Stefan Krumpen, Reinhard Klein and Christoph Peters, `Moment-Based Order-Independent Transparency <https://cg.ivd.kit.edu/mboit.php>`_, Proceedings of the ACM on Computer Graphics and Interactive Techniques 1(1), I3D 2018, article 7. Transparency from moments of the transmittance function stored in additive targets.
* Cass Everitt, `Interactive Order-Independent Transparency <https://developer.download.nvidia.com/assets/gamedev/docs/OrderIndependentTransparency.pdf>`_, NVIDIA white paper, 2001. Depth peeling.
* Jason C. Yang, Justin Hensley, Holger Grün and Nicolas Thibieroz, `Real-Time Concurrent Linked List Construction on the GPU <https://diglib.eg.org/handle/10.2312/CGF.v29i4pp1297-1304>`_, Computer Graphics Forum 29(4), Eurographics Symposium on Rendering 2010, pp. 1297-1304. Per-pixel linked lists for exact transparency.
* Eric Enderton, Erik Sintorn, Peter Shirley and David Luebke, `Stochastic Transparency <https://research.nvidia.com/publication/2011-08_stochastic-transparency>`_, Symposium on Interactive 3D Graphics and Games 2010, pp. 157-164, and IEEE Transactions on Visualization and Computer Graphics 17(8), 2011. Transparency by random coverage of a pixel's samples.
* Natalya Tatarchuk and John Isidoro, `Artist-Directable Real-Time Rain Rendering in City Environments <https://doi.org/10.2312/NPH/NPH06/061-073>`_, Eurographics Workshop on Natural Phenomena 2006, pp. 61-73. The course-notes copy is `chapter 3 of the SIGGRAPH 2006 course <https://advances.realtimerendering.com/s2006/Chapter3-Artist-Directable_Real-Time_Rain_Rendering_in_City_Environments.pdf>`_. A rain system for city environments with ripples and puddles on the streets.
* Juan Guardado and Daniel Sánchez-Crespo, `Rendering Water Caustics <https://developer.nvidia.com/gpugems/gpugems/part-i-natural-effects/chapter-2-rendering-water-caustics>`_, *GPU Gems*, Addison-Wesley, 2004, chapter 2. A texture-based caustic for a water surface, where the engine takes the curvature of the wave field.
