.. _guide-gi:

Global illumination
===================

.. rst-class:: introduction

Indirect diffuse light is the light a surface receives after it has bounced off other surfaces. The engine supplies it in one of three ways:
the flat ambient light of the environment, a screen-space gather from the frame before, or rays traced into the ray scene that read an irradiance cache.
The :ref:`glossary <guide-glossary>` defines ray scene and irradiance cache.

.. contents::
   :local:
   :depth: 2

.. _guide-gi-problem:

The problem: light that arrives after a bounce
----------------------------------------------

A surface point :math:`x` with normal :math:`n` sends toward the eye the radiance

.. math::

   L_o(x, \omega_o) = L_e(x, \omega_o) + \int_{\Omega} f_r(x, \omega_i, \omega_o)\, L_i(x, \omega_i)\, \cos\theta_i \, d\omega_i

where :math:`L_e` is emission, :math:`f_r` is the BRDF, :math:`L_i` is the radiance arriving along :math:`\omega_i`, and
:math:`\theta_i` is the angle between :math:`\omega_i` and :math:`n` (Kajiya, 1986). The equation is recursive. The radiance
:math:`L_i(x, \omega_i)` that arrives along a direction is the radiance :math:`L_o` that leaves the first surface that direction meets.

Direct light is the part of :math:`L_i` that comes from a light source. Indirect light is the rest: it has been reflected at least once.
The engine's lit pass computes direct light from the frame's lights (:ref:`guide-lighting`). Global illumination here means the
indirect part of the diffuse term, whose BRDF is :math:`f_r = \rho / \pi` with :math:`\rho` the surface's diffuse colour.
Specular indirect light is the business of :doc:`reflections`.

The diffuse BRDF takes :math:`\rho` out of the integral:

.. math::

   L_o^{\text{indirect}}(x) = \frac{\rho}{\pi} \int_{\Omega} L_i(x, \omega)\, \cos\theta \, d\omega = \rho\, \frac{E(x)}{\pi}

with :math:`E(x)` the irradiance, the cosine-weighted sum of the light arriving at the point. Two facts follow. The result does not
depend on the direction to the eye. And :math:`E/\pi` is the mean of :math:`L_i` over the hemisphere when each direction is weighted by
its cosine.

Monte Carlo estimate
~~~~~~~~~~~~~~~~~~~~

An estimator draws directions :math:`\omega_k` with a density :math:`p(\omega)` and averages :math:`f(\omega_k) / p(\omega_k)`, which has
the integral as its expected value. Choose :math:`p(\omega) = \cos\theta / \pi`, the cosine-weighted hemisphere. Then
:math:`L_i \cos\theta / p = \pi L_i`, and one ray gives

.. math::

   \frac{E}{\pi} \approx \frac{1}{N} \sum_{k=1}^{N} L_i(x, \omega_k), \qquad \omega_k \sim \frac{\cos\theta}{\pi}

Every ray weighs the same, and the cosine is in the distribution of the directions. A uniform hemisphere would need a cosine on each
ray and would spend rays near the horizon, where they count little. A unit square maps to the cosine-weighted hemisphere through a disk (Pharr et al., chapter 13).
The radius is :math:`\sqrt{u_1}`, the angle :math:`2\pi u_2`, and the height :math:`\sqrt{1 - u_1}`. The engine's
``cosine_direction`` does exactly that about the pixel's normal.

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_gi.slang
   :language: hlsl
   :start-at: float3 cosine_direction(
   :end-at: }
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_gi.slang, cosine_direction

The variance of one ray is the variance of :math:`L_i` over the hemisphere, and :math:`N` rays divide it by :math:`N`. The standard
deviation falls as :math:`1/\sqrt{N}`. A wall that covers a share :math:`F` of the hemisphere (its form factor) and radiates 1 gives an
estimate that is a coin. One ray brings 1 with probability :math:`F` and 0 otherwise. The relative spread of :math:`N` rays is
:math:`\sqrt{(1-F)/(F N)}`. ``gi_bounce_estimate.py`` computes :math:`F` for a floor point at the foot of a wall in closed form and by rays.

.. literalinclude:: examples/gi_bounce_estimate.py
   :language: python
   :pyobject: form_factor
   :lineno-match:
   :caption: docs/guide/examples/gi_bounce_estimate.py, form_factor

The formula sums over the edges of the polygon. Each edge adds the angle it subtends at the point times the component of the edge plane's
normal along the point's normal. The sum is divided by :math:`2\pi`. A test checks it against a quadrature of
:math:`\cos\theta_p \cos\theta_w / (\pi r^2)` over the wall.

.. literalinclude:: examples/gi_bounce_estimate.py
   :language: python
   :pyobject: estimates
   :lineno-match:
   :caption: docs/guide/examples/gi_bounce_estimate.py, estimates

Run it: ``python docs/guide/examples/gi_bounce_estimate.py``. The wall is 1 m from the point, 2 m wide and 2 m high. Output on the
development machine:

.. code-block:: text

   form factor F = 0.1901 (radiance the point receives from a wall of radiance 1)
     rays       mean        std      std / F sqrt(F(1-F)/n)
        1     0.1932     0.3948        2.076         0.3924
        4     0.1910     0.1976        1.039         0.1962
       16     0.1902     0.0982        0.516         0.0981

The mean of the estimates is :math:`F` at every ray count. The spread halves for four times the rays. With one ray the spread of a pixel
is twice the light it estimates (2.08), so a single sample cannot be drawn as it is.

Why one ray a pixel needs a filter and an accumulation
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The default sends one ray for each pixel of a half-size target, and traces half of those pixels in a frame. That is one ray for each
eight pixels of the frame. The noise is removed by reusing samples, in two ways.

Neighbouring pixels of one surface receive nearly the same light, so a filter averages the samples of the pixels around a pixel. This trades
variance for blur, and the blur must stop at an edge of the surface. The weights of the engine's filter fall with the pixel distance. They also fall with the distance of the neighbour from this
pixel's tangent plane and with the angle between the normals. This is the idea of the
edge-avoiding à-trous filter (Dammertz et al., 2010) and of the filter of Schied et al. (2017).

The light also changes slowly from one frame to the next, so each frame blends into the frame before it, found where the surface was. A blend of
weight :math:`w` is an exponential moving average. Its variance is :math:`w / (2 - w)` of one sample's, which equals the variance of
:math:`(2 - w) / w` independent samples. A weight of 0.08 is worth 24 samples and 0.1 is worth 19. The cost of the average is lag. After a step in the light it needs :math:`\ln 0.1 / \ln(1 - w)` frames to cover 90 per cent of the
step: 28 frames at 0.08 and 22 at 0.1. Where nothing changes there is no step to follow, so in a view whose camera and scene stand
still the frames go on being averaged evenly, a new one weighing :math:`1/(n+1)` after :math:`n` still frames, down to a least weight of
:math:`1/64` for the filter and :math:`1/256` for the cache.

Both are held in half floats, whose step is :math:`2^{-10}` of the power of two below the value: about 1/1000 of it. A frame
:math:`d` from the held value :math:`v` at weight :math:`w` moves it by :math:`w d`, which is less than half a step, about :math:`v/2048`,
once :math:`d` is under :math:`v/(2048 w)`: 3 per cent of the value for the filter and 12 per cent for the cache. Rounded to the nearest half
float, the texel would stay where its first frames put it. It is stored rounded down or up at random instead, up with probability equal to the fraction of the step
it lies above the half float below (``shaders/slang/_half_rounding.slang``), so it moves by :math:`w d` on average and settles on the mean of
its frames. The rounded value is a half float already, so a device that truncates when it converts gives the same result.

``gi_filter.py`` applies the engine's two draws and its accumulation to a flat patch whose light is :math:`F = 0.19`.

.. literalinclude:: examples/gi_filter.py
   :language: python
   :pyobject: filter_pass
   :lineno-match:
   :caption: docs/guide/examples/gi_filter.py, filter_pass

.. code-block:: text

   stage               std     mean
   traced           0.3926   0.1903
   first draw       0.1377   0.1999
   second draw      0.0381   0.1986
   accumulated      0.0051   0.1911
   effective samples of the 5 x 5 weights: 16.4 of 25 taps

One draw over 5 x 5 pixels, in which half the taps carry a ray, divides the spread by 2.9. The draw over taps three pixels apart takes it to
0.038. Sixty-five frames of a still view's accumulation take it to 0.005, 77 times lower than the raw ray. The means stay at 0.19: the filter and the
accumulation remove grain and add no light. On a surface whose light varies, the blur and the lag are the bias.

Bounces gather over frames
~~~~~~~~~~~~~~~~~~~~~~~~~~

A ray that meets a surface needs that surface's outgoing radiance, which includes its own indirect light. Tracing that recursively costs rays
that multiply with each bounce. The engine reads the answer instead from something an earlier frame computed, so each frame adds one bounce.
The :math:`k`-th bounce arrives after :math:`k` frames at the least, and the sum converges as the geometric series of the albedo. A closed
box whose walls glow with radiance :math:`g` and have albedo :math:`\rho` settles to :math:`g / (1 - \rho)`. A test holds the traced light
within 0.89 to 1.07 of that value for albedos 0.4 and 0.6 (``tests/unit/backends/vulkan/test_vulkan_ray_gi.py``).

The engine therefore asks a still view for 400 frames before it calls the bounce light settled. ``gi_cache_blend.py`` models one texel of
the cache that reads its own light back, with the cache's blend weight (below). The model settles at the rate :math:`1 - w(1 - \rho)` a frame.
It reaches 99.9 per cent of :math:`1/(1-\rho)` at 150 frames for :math:`\rho = 0.6`. The measured closed box of glowing walls with albedo 0.6 is slower:
90 per cent at 150 frames and 97 per cent at 400 (``plans/RT-REALTIME-PARITY.md``, section vk-gi2). The model gives the time the cache's blend
alone needs, and the measured value adds the filter, the history and the geometry of the box.

.. _guide-gi-routes:

The three routes in the engine
------------------------------

.. list-table::
   :header-rows: 1
   :widths: 14 22 24 22 18

   * - Route
     - Switch (default)
     - Sees
     - Passes
     - Backends
   * - Environment ambient
     - always on (``ibl``, ``ambient-diffuse`` in the G-buffer)
     - the environment only, as one irradiance for each direction
     - the lit pass
     - GL, Vulkan, WebGPU
   * - Screen-space bounce light
     - ``gi.method='screen'`` (``OPENGLCONTEXT_GI``, off)
     - what the frame before showed on screen
     - ``ssgi_trace``, ``ssgi_resolve``, ``ssgi_apply``
     - GL, Vulkan, WebGPU
   * - Traced bounce light
     - ``gi.method='rays'`` (``OPENGLCONTEXT_GI``, off)
     - the ray scene, on screen or not
     - ``rt_gi`` (cache, lights, trace), ``rt_gi_links``, ``rt_gi_guide``, ``rt_gi_resolve``, ``ssgi_apply``
     - Vulkan with ray queries and a texture table of 1,024

Where ``gi.method='rays'`` is on and the device cannot trace, ``gi.method='screen'`` decides, and the log says why once. The traced route replaces
the screen-space one where both apply: ``DevicePass`` builds ``RayBounce`` when the plan has ``traced_gi`` and ``ScreenBounce`` otherwise.
Both replace the image-based diffuse light of the lit colour by the terms of ``_bounce_terms.slang``. ``ssgi_apply.slang`` is the draw that does it. In a
frame with reflections and occlusion on as well, ``screen_apply_bounced.slang`` applies all three in one draw, and ``corrected``, ``diffuse`` and
``specular`` of the bounce light are not made.

.. _guide-gi-ambient:

Route 1: the flat ambient light of the environment
--------------------------------------------------

The environment supplies diffuse light for each normal without looking at the scene. Radiance :math:`L_{\text{env}}(\omega)` is integrated
once to the irradiance :math:`E_{\text{env}}(n)`. An environment stores nine spherical-harmonic coefficients (Ramamoorthi and Hanrahan, 2001). The engine evaluates them into the faces of
an irradiance cube map, and the lit pass samples it by the normal (``docs/pbr.rst``). The lit colour then gains

.. math::

   L_{\text{ambient}} = \rho \, \frac{E_{\text{env}}(n)}{\pi}

(times the material's occlusion map and the exposure). The lit pass writes this term to attachment 3 of the G-buffer, ``ambient-diffuse``. It is already multiplied by the diffuse colour, so the
later passes can subtract it. ``env_irradiance`` in ``_environment.slang`` picks
between the irradiance cube map, the analytic sky and a flat colour (``ibl='off'``), and adds the zones' captures.

The route is exact for a point that has the whole sky above it and nothing else. A point under a roof has less sky above it and some roof, and the ambient
term gives it the same light as the open point. The ambient occlusion pass (:ref:`ambient-occlusion`) scales the term by how much of the
hemisphere is open, which darkens corners and takes no colour from the neighbours.

Read the term with ``drawing.debugView='ambient-diffuse'`` (``OPENGLCONTEXT_DEBUG_VIEW``, :ref:`debug-view`) or the G-buffer target
``gbuffer.ambient-diffuse``. Both routes below start from this term, and each replaces the share it covers.

.. _guide-gi-screen-space:

Route 2: screen-space bounce light
----------------------------------

``gi.method='screen'`` lets a surface take diffuse light from the coloured surfaces that are on the screen (:ref:`screen-space-gi`). It reads the
G-buffer and the colour of the frame before, so it needs no ray scene.

How it works
~~~~~~~~~~~~

``ssgi_trace.slang`` runs at half the frame's size. For each pixel it picks two slices through the pixel in screen space, rotated by a noise value that changes with the frame. It walks 5 steps
along each side of each slice, as the ambient occlusion pass does. A sample above
the horizon found so far on that side is a surface in the pixel's view. The sample lends the colour it had a frame ago, found by reprojecting its
position into the previous frame's colour.

.. literalinclude:: ../../OpenGLContext/shaders/slang/ssgi_trace.slang
   :language: hlsl
   :start-at: for (int tap = 0; tap < STEPS; tap++) {
   :end-at: seen = seen + w;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/ssgi_trace.slang, the search along one side of a slice

The weight of a sample is :math:`w = \cos\theta_n \cos\theta_s (1 - d / r)`: the cosine at the receiver, the cosine at the sample, and a
falloff over the radius :math:`r`, 2 m (``DEFAULT_RADIUS``). A sample's radiance is held to a luminance of 16 so that one bright pixel cannot
dominate. The pass returns the mean radiance seen, multiplied by the coverage, in rgb, and the coverage in alpha. Coverage is the weight
found over the weight that was possible: the share of the pixel's cosine-weighted hemisphere that the search found a surface in.

``ssgi_resolve.slang`` filters radiance and coverage together over 5 x 5 pixels. The weights are a Gaussian of 1.4 pixels, a depth weight and
the normal's cosine to the power 8. A pixel that saw nothing lowers the coverage and does not darken the colour of its neighbours. It blends the
result with the frame before at the weight 0.25 (``screenspacegi.NEW_FRAME``). The frame before is first clamped to the range of the 3 x 3
estimates around the pixel plus a slack.

``ssgi_apply.slang`` takes the covered share of the ambient light out of the lit colour and puts the seen colour in:

.. literalinclude:: ../../OpenGLContext/shaders/slang/ssgi_apply.slang
   :language: hlsl
   :start-at: float4 colour = scene.Load(int3(texel, 0));
   :end-at: applied.diffuse = float4(ambient, 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/ssgi_apply.slang, the pixels the pass leaves alone

.. literalinclude:: ../../OpenGLContext/shaders/slang/ssgi_apply.slang
   :language: hlsl
   :start-at: found = found / total;
   :end-at: applied.specular = float4(keep * left, environment.a);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/ssgi_apply.slang, the correction

.. literalinclude:: ../../OpenGLContext/shaders/slang/_bounce_terms.slang
   :language: hlsl
   :start-at: float3 bounce_lit(
   :end-before: #endif
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_bounce_terms.slang, the colour with the light found

The first excerpt shows a pixel no lit draw wrote (surface class 0), which keeps its colour. In the third, taking the coverage times ``ambient`` out of ``colour``
removes the covered share of the environment's light, and ``gathered``, the diffuse colour times ``found.rgb``, adds the light of what is in the
pixel's view. The second target, :math:`(1 - \text{coverage}) \cdot \text{ambient}`, is what ambient occlusion goes on to scale. Where the
estimates are traced, ``keep`` is the light they found over the environment's irradiance on the surface (the alpha the lit pass writes beside
the specular light), and the environment's specular light the reflections left is scaled by it: the third target is what is left of it.

The Python is ``OpenGLContext/passes/device/screenbounce.py`` (``ScreenBounce.apply``) for Vulkan and WebGPU and ``OpenGLContext/passes/screenspacegi.py``
(``ScreenSpaceGI``, GLSL ``ssgi_*.frag``) for GL. The Slang modules share the uniform block of ``_ssgi.slang``. The first frame and a frame
after a resize gather nothing, because there is no frame before.

Targets and tests
~~~~~~~~~~~~~~~~~

Four targets are readable (:ref:`frame-debug-targets`). ``gi.traced`` is the gather at half size. ``gi.filtered`` is that after the filter
and the history. ``gi.corrected`` is the lit colour with the bounce light, at frame size. ``gi.diffuse`` is the ambient light left uncovered,
at frame size. The tests are ``tests/unit/passes/test_screen_space_gi_frame.py`` (GL, WebGPU and Vulkan), and the screen-pass cases of ``tests/unit/backends/test_slang_screen_passes.py``.

.. figure:: ../images/frame/gi.traced.jpg
   :alt: The half-size gather of the screen-space bounce light, noisy where the search found few surfaces

   ``gi.traced`` with ``gi.method='screen'`` on, the bridge underpass: the bounce light gathered from the frame before along one ray for each
   2 by 2 pixels, before the filter.

.. figure:: ../images/frame/gi.filtered.jpg
   :alt: The same gather after the filter and the accumulation, smooth and darker where coverage is low

   ``gi.filtered``: the gathered light after the filter and the accumulation of the frames before.

.. figure:: ../images/frame/gi.corrected.jpg
   :alt: The lit frame with the screen-space bounce light added

   ``gi.corrected``: the frame with the bounce light added.

.. figure:: ../images/frame/gi.diffuse.jpg
   :alt: The image-based diffuse light the screen-space bounce light left uncovered

   ``gi.diffuse``: the image-based diffuse light the bounce light left uncovered. It is dark where the search found surfaces.

Limits
~~~~~~

Only what is on screen lends light, so a wall behind the camera gives none. A surface that moves lends its colour from where it was a frame
ago. The estimate is a gather over the screen. The light it adds is smaller than a lightmap's or a ray tracer's for the same room. The plan measured
a floor beside a glowing wall gaining about a third of the red a lightmap gives it (``plans/TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md``). The GL pass cost 6.4 ms at 4K over the HDR wrap (17.6 ms against 11.3 ms) in the plan's
record, which names no machine.

.. _guide-gi-traced:

Route 3: traced bounce light
----------------------------

With ``gi.method='rays'`` on (``Context(api='vulkan', gi={'method': 'rays'})`` or ``OPENGLCONTEXT_GI=rays``), the lit colour's ambient light is
replaced by light gathered with rays against the frame's ray scene (:doc:`ray-scene`). The options, their ranges and the limits are in the section "Traced global illumination" of
:doc:`the Vulkan page <../vulkan>`. This section follows the data. Turn ``shadowing.method='rays'`` on with it: the lights that reach a hit are tested with the
shadow casters' rays. Turn ``lights.emissive`` on for a scene lit by glowing surfaces.

.. list-table:: Where the pieces are
   :header-rows: 1
   :widths: 30 70

   * - Python
     - ``OpenGLContext/passes/device/raybounce.py`` (``RayBounce``), ``rayfilter.py`` (``RayFilter``), ``screenbounce.py`` (the shared apply block)
   * - Slang
     - ``rt_gi.slang`` (entries ``trace_compute``, ``cache_compute``, ``lights_compute``), ``rt_gi_links.slang``, ``rt_gi_guide.slang``,
       ``rt_gi_resolve.slang``, ``ssgi_apply.slang``; the hit is shaded by ``_rt_scene_hit.slang``; the uniform block is ``_gi_view.slang``
   * - Tests
     - ``tests/unit/backends/vulkan/test_vulkan_ray_gi.py`` (28 cases, among them radiosity of boxes), ``tests/unit/backends/vulkan/test_vulkan_ray_gi_sponza.py`` (against the
       reference trace), ``tests/unit/passes/test_bounce_settling.py`` (the settle count without a device)
   * - Debug
     - the targets below, ``OpenGLContext.debug.passlog.PassLog.attach(device)``, ``gi.reference``, :ref:`frame-debug-targets`

Pass order in one frame
~~~~~~~~~~~~~~~~~~~~~~~

``RayBounce.trace`` and ``RayBounce.correct`` record these passes, in this order, after the lit pass and the reflections. Those of ``rt_gi`` and ``rt_gi_links`` are compute passes
(``ComputeScreenPass``), and the others are full-screen draws:

.. list-table::
   :header-rows: 1
   :widths: 5 25 25 45

   * - #
     - Pass (module:entry)
     - Writes
     - Size and format
   * - 1
     - ``rt_gi_links:links_compute``
     - ``ray-gi.cache-links``
     - 192 x 512, R8, in the first 3 frames after the scene changes and where the window moves
   * - 2
     - ``rt_gi:lights_compute``
     - ``ray-gi.cache-lights``
     - 32 x 512, RGBA16F: the four lights that count most in each cell
   * - 3
     - ``rt_gi:cache_compute``
     - ``ray-gi.cache``
     - 192 x 512, RGBA16F: a texel for each face of each probe, four rays each
   * - 4
     - ``rt_gi:compact_trace_compute``
     - the compact target
     - a quarter of the frame's width and half its height, RGBA16F: the pixels the checkerboard traces this frame, those of a row side by side
   * - 5
     - ``rt_gi:expand_compute``
     - ``ray-gi.traced``
     - half the frame, RGBA16F: mean radiance in rgb, 1 in alpha where traced
   * - 6
     - ``rt_gi_guide:guide_fragment``
     - ``ray-gi.guide``
     - half the frame, RGBA16F: normal in xyz, distance in front of the eye in w
   * - 7, 8
     - ``rt_gi_resolve:resolve_fragment`` twice
     - ``ray-gi.filtered``
     - half the frame, RGBA16F: strides 1 then 3, the second blends with history
   * - 9
     - ``ssgi_apply:apply_fragment``
     - ``ray-gi.corrected``, ``ray-gi.diffuse``
     - frame size, RGBA16F: the lit colour with the bounce light, and the ambient light left

The pass reads the frame's depth and the G-buffer (normal, surface class, ambient-diffuse, diffuse colour). It reads the first level of the depth
pyramid of the frame before (``HiZPair``, which it asks for no level above the first), the colour of the frame before (``ColorHistory``), the ray scene and the frame's light buffer. The cache has 32 x 16 x 32
probes (``CACHE_CELLS``) of 6 faces each. Its atlas is 6 x 32 = 192 texels wide and 32 x 16 = 512 high, which is 98,304 texels. A frame that updates
them all spends four rays on each (``CACHE_RAYS`` in ``rt_gi.slang``), 393,216 in all. The pixels of a 1920 by 1080 frame take 259,200 rays (an eighth of its pixels).

.. literalinclude:: ../../OpenGLContext/passes/device/raybounce.py
   :language: python
   :start-at: common = (depth, gbuffer.normal, gbuffer.surface, pyramid, previous_colour, previous_depth)
   :end-at: return self._filter.run(
   :lineno-match:
   :caption: OpenGLContext/passes/device/raybounce.py, RayBounce.trace

The draws read the cache in order. The cache pass reads the atlas of the frame before (``before``) and writes ``written``. The trace pass
reads ``written``, so a pixel's rays find the cache's light of this frame. The two atlases swap each frame.

The ray from a pixel
~~~~~~~~~~~~~~~~~~~~

``trace_at`` handles the pixels of the half-size target that are surfaces the pass traces for (classes 1 to 4: a mirror, class 5, shows
its reflection alone). It starts the ray off the surface by ``max(reach, 0.001 * distance)`` along the triangle's own normal, because the
depth buffer's precision falls with distance. The pixels are traced in a checkerboard that swaps each frame (``checkerboard_traces``).
A dispatch over the half-size target in which half the pixels trace leaves half the lanes of each wave idle while the others trace, so
``compact_trace_compute`` writes a target half as wide whose texel ``x`` of a row is the row's ``x``-th traced pixel, and ``expand_compute`` puts
each in its place in ``ray-gi.traced`` and gives the pixels between them the cache's light where they are far and nothing where they are not
(``RayBounce.COMPACT``; the reference trace, which traces every pixel, runs ``trace_compute`` over the whole target). The two passes give the samples
the one pass gives, texel for texel (``tests/unit/backends/vulkan/test_vulkan_ray_gi_checkerboard.py``). Each ray's direction comes from a
per-pixel offset (gradient noise). The offset steps along a low-discrepancy additive sequence, advanced by the frame and the ray number. Its
constants, 0.7548776662 and 0.5698402910, are the inverses of the plastic number 1.3247 and of its square:

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_gi.slang
   :language: hlsl
   :start-at: Gathered gathered = start_gathering();
   :end-at: return float4(gathered_light(gathered, world_normal) * gi_view.params.y, 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_gi.slang, trace_at

The additive sequence spreads the sample positions of one pixel evenly over the unit square across frames. The history then averages a
well-covered set of directions. A direction that points below the triangle's own plane (a normal map's tilt can ask for it) is reflected
about the plane. ``reference`` and the ``path_radiance`` branch are described under the reference trace below.

What a ray brings
~~~~~~~~~~~~~~~~~

``radiance_along`` traces a ray of up to ``gi.range`` metres (30 by default). Its answer depends on what the ray meets.

A ray that leaves the scene has escaped. The pixel's light is then the environment's, in the share the escaped rays carry. A hit that was on
screen a frame ago takes the colour it had, which holds that surface's own indirect light. ``drawn_before`` checks the depth of the frame
before at the hit's reprojected position. Any other hit is shaded where it is met. It sends back its emission and the light of the frame's lights that reach it, each with a
shadow ray where the light casts. A translucent hit (``diffuseTransmission``) lit from its far side sends back the light that passes through it, so the shaded
side of a sunlit leaf lights what is under it. It also sends its diffuse colour times the cache's light at the hit. The lights come from
``_rt_scene_hit.slang`` (``build_hit`` reads the material and vertices of the hit) and from ``gi_light_terms`` in ``rt_gi.slang``.

A directional light is lit exactly at every hit. Point and spot lights are sampled. ``GI_LIGHT_SAMPLES`` (1) of the cell's lights is chosen by its strength over the distance, and the chosen
light's term is divided by the chance that it was chosen. A
cell holds the four lights that count most at its centre, which ``lights_compute`` finds once for the cell. The cost of a hit does not grow with the lights of the frame, because the hit picks among the four and not among the frame's hundred (:ref:`vulkan-light-selection`).

The gathered samples are combined into one pixel value. Let :math:`S` be the rays that met a surface and :math:`X` those that escaped. :math:`\hat{L}_k` is the light a surface ray brought, and
:math:`L_{\text{sky}}(\omega_k)` is the environment's radiance along each ray. Both are held to 32. The pixel's light is

.. math::

   \bar{L} = \frac{1}{N} \sum_{k \in S} \hat{L}_k \; + \; \frac{E_{\text{env}}(n)}{\pi} \cdot \frac{\sum_{k \in X} L_{\text{sky}}(\omega_k)}{\sum_{k=1}^{N} L_{\text{sky}}(\omega_k)}

and the code is:

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_gi.slang
   :language: hlsl
   :start-at: void gather(inout Gathered gathered
   :end-at: sky_irradiance(normal) * gathered.sky
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_gi.slang, gather and gathered_light

When every ray escapes, the fraction is 1 and the pixel has exactly the environment's own term, with no variance. When no ray escapes, the
environment adds nothing. In between, the environment's light is scaled by the share of its radiance that the open directions carry. A bright patch of sky seen
through a window counts more than the dim sky overhead. A surface under an open sky is as bright with
the option as without it, within 5 per cent (``test_a_surface_under_an_open_sky_is_as_bright_with_the_bounce_light_as_without``). This is
the calibration to the environment's light, and ``gi.intensity`` multiplies the result when a scene wants more or less.

The irradiance cache
~~~~~~~~~~~~~~~~~~~~

A ray that meets a surface off screen needs that surface's own indirect light. A second ray from the hit would double the cost of every ray,
and each further bounce would double it again. The cache stores the light that arrives at points in space. A hit reads it in place of tracing
on.

The cache is a window of 32 x 16 x 32 probes of ``gi.cell`` metres (1 m). With the default cell it covers 32 m by 16 m by 32 m. Its
centre is ahead of the eye along the way the camera looks, by 0.3 of the window's extent on each axis (``WINDOW_AHEAD``), so the window holds
more of what is seen than of what is behind the camera, and the eye is inside it: a camera looking along an axis has 25.6 m of the window ahead
of it and 6.4 m behind. A probe is a cell of the world. Its texels are those its integer coordinates wrap to in the atlas, so a window that follows the camera
writes only the cells it takes in. A probe holds six texels, one for each of the axes +x, -x, +y, -y, +z and -z. A texel
holds the mean radiance over the cosine-weighted hemisphere of that axis in rgb. Its alpha says whether the probe is outside geometry. It
is 0 where the ray met the back of a surface first.

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_gi.slang
   :language: hlsl
   :start-at: float4 cache_at(float2 clip)
   :end-at: return kept ? rounded_for_half(
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_gi.slang, cache_at

Each texel gets four rays a frame from its probe's centre along cosine-weighted directions about its axis, each a step further along the
sequence of the frame. Their mean is the sample, which is blended into what the texel held; its alpha is the share of the rays that met no
back of a surface. A cell the window has just taken in has no old value (``kept`` is false) and starts afresh with the sample. The ray's hit is
shaded where it is met, because the cache pass reads no colour of the frame before. The shading reads the previous frame's atlas, which is how
bounces chain through the cache. The weight of the new
sample is set on the CPU:

.. literalinclude:: ../../OpenGLContext/passes/device/raybounce.py
   :language: python
   :start-at: window = cache_window(model_view, cell)
   :end-at: self._gi.write(
   :lineno-match:
   :caption: OpenGLContext/passes/device/raybounce.py, RayBounce.trace

.. math::

   w(\text{age}) = \max\left(\text{CACHE\_BLEND}, \frac{1}{\text{age} + 1}\right), \qquad \text{CACHE\_BLEND} = 0.1

where the window has moved or the light has changed in the last ``SETTLE_AFTER`` (40) frames, and

.. math::

   w(\text{age}, s) = \max\left(\min\left(\text{CACHE\_BLEND}, \max\left(\text{SETTLED\_BLEND}, \frac{1}{s - 40 + 1}\right)\right), \frac{1}{\text{age} + 1}\right), \qquad \text{SETTLED\_BLEND} = \frac{1}{256}

after :math:`s` frames with the window where it is, the ray scene's version and the frame's lights as they are (``cache_blend``). The first
40 still frames carry the first bounces to the cache, which an even average from the first frame would hold down. Then each face averages
up to 256 frames of four rays, where the moving cache averages about 19 frames of four rays.

Once the light of the bounces has gathered, which is ``BOUNCE_FRAMES`` (400) frames after the ray scene last changed, a frame updates one
of ``CACHE_STRIDE`` (4) groups of the probes in turn, the groups being sets of eight rows of the atlas, and ``cache_at`` returns what a
probe held in the frames that are not its group's. A probe new to the window is written in the frame it enters. The weights above are
those of an update: a probe averages the same samples and takes four times as many frames to do it, and a cache that has not gathered
its light, or whose ray scene has changed, is updated every frame.

While the light gathers, which in a scene where something moves is every frame, the probes that light what is on the screen are updated each
frame and the others one frame in ``SPARE_STRIDE`` (4), in the same groups of rows. A lookup for a pixel's ray, for a pixel lit by the cache or for
a reflection's hit writes the frame's number at the first of the eight probes it reads (``probe_marks``, one R32F texel for each probe), and a probe is in use for
``USE_FRAMES`` (8) frames after such a mark:

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_gi.slang
   :language: hlsl
   :start-at: bool in_use(float3 cell) {
   :end-before: // The cache, a thread a texel of it
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_gi.slang, whether a probe is in use

A probe that is not in use still lights the hits of the probes that are, so it is kept fresh, and its sample weighs what the samples of the four
frames it stands for would, :math:`1 - (1 - w)^4`. In the showcase's town a fifth of the probes are in use, in the bridge a third and in the
garden a half. ``RayBounce.SPARE`` set false updates every probe alike.

The age is the number of frames the cache has been written. It restarts at 0 where the cache cannot be read: the first frame, another cell
size, or a frame drawn while the ray scene was being built. For the first 9 frames the weight is :math:`1/(\text{age}+1)`, which makes the texel
the running mean of its samples. From then on it is 0.1, an exponential average worth 19 samples with a 90 per cent step response of 22 frames.
``gi_cache_blend.py`` runs the rule:

.. literalinclude:: examples/gi_cache_blend.py
   :language: python
   :pyobject: accumulate
   :lineno-match:
   :caption: docs/guide/examples/gi_cache_blend.py, accumulate

.. code-block:: text

   weights for ages 0..12: 1.000 0.500 0.333 0.250 0.200 0.167 0.143 0.125 0.111 0.100 0.100 0.100 0.100
   a blend of 0.10 is worth 19.0 samples and takes 22 frames to cover 90% of a step
   a fixed light of 0.19 after 1, 5 and 20 frames: even start 0.190 0.190 0.190, constant weight from zero 0.019 0.078 0.167
   steady noise of the texel over the noise of one ray: 0.232 (sqrt(w / (2 - w)) = 0.229)

The even start holds a fixed light from the first frame. A constant weight of 0.1 from an empty texel holds 41 per cent of it after five
frames and 88 per cent after 20. A test decodes the weight from the block ``gi_block`` writes and compares it with this function.

Reading the cache at a hit
~~~~~~~~~~~~~~~~~~~~~~~~~~

``cache_irradiance`` reads the eight probes around a point a little (0.3 of a cell) off the surface. For each probe it takes the three
faces that face along the signs of the normal. It weights them by the squares of the normal's components, so the six-axis layout gives a
light for any normal. The weight of a probe is the product of

- its trilinear share (the position of the point in the cell);
- how far the probe is in front of the surface, and a factor that falls with the angle between the normal and the direction to the probe;
- the validity in alpha of the faces read (a probe inside geometry weighs nothing).

.. literalinclude:: ../../OpenGLContext/shaders/slang/_gi_cache.slang
   :language: hlsl
   :start-at: float3 centre = (at + 0.5) * cell;
   :end-at: lights[corner] = squared.x * x.rgb
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_gi_cache.slang, cache_irradiance

The probe that weighs most is taken to be in the hit's own room. The other probes count only where the links join them to it along the edges of the cell, spread over three rounds. ``links_compute`` makes the links. A texel of a probe's face is 1 where nothing of the ray scene is between the probe's centre and its
neighbour's centre along that axis.

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_gi_links.slang
   :language: hlsl
   :start-at: void links_compute(uint3 id : SV_DispatchThreadID)
   :end-at: linked[id.xy] = query.CommittedStatus()
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_gi_links.slang, links_compute

A wall between two probes cuts them apart, and the light of the room beyond it does not reach this side. ``LINKS_FRAMES`` (3) frames redo
the links after the scene changes, and a window that moves redoes them for the cells it takes in. The cost is 0.05 ms where the window moves
and nothing otherwise (table below).

.. figure:: ../images/frame/ray-gi.cache.jpg
   :alt: The irradiance cache atlas: columns of six texels for each probe, rows of probes side by side, coloured by the light each face received

   ``ray-gi.cache`` in the bridge underpass: the irradiance cache, a texel for each face of each probe of the window, the probes of a row side
   by side. The atlas is 192 texels wide for 32 probes of 6 faces. A face that looks at sunlit ground holds a bright texel.

.. figure:: ../images/frame/ray-gi.cache-links.jpg
   :alt: White where a probe's face has a clear line to the next probe, black where a surface lies between them

   ``ray-gi.cache-links``: whether each face of each probe has a clear line to the probe next to it. Black texels are cut by a wall, a pier or the ground.

.. figure:: ../images/frame/ray-gi.cache-lights.jpg
   :alt: The indices of the lights each cell counts, drawn as colours

   ``ray-gi.cache-lights``: the lights each cell of the cache counts. The channels are indices of the frame's lights, -1 where a cell has fewer than four.

Far pixels take the cache
~~~~~~~~~~~~~~~~~~~~~~~~~

``gi.far`` (6 m by default) is the distance from the eye beyond which a pixel sends no ray. It reads ``cache_irradiance`` at its own
position and returns that light. Far pixels are small on the screen, and a cell of 1 m covers many of them. The cache's resolution loses little there, and the rays are saved. In a box of 8 m with cells of 1 m the cache's light is within about 20 per cent of the rays'
(``docs/vulkan.rst``). Setting the distance to 0 sends rays at every distance. The tests set it to 0 because they measure
the rays.

The filter, the history and the correction
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``rt_gi_guide.slang`` writes one texel for each pixel of the half-size target. It holds the shading normal and the distance in front of the
eye of the first pixel of the 2 x 2 block. The distance is 0 in w where that pixel is not a surface the rays are traced for. The filter then reads one texel for each
neighbour in place of the depth, the normal and the surface class of the G-buffer.

``RayFilter`` (``rayfilter.py``) runs ``rt_gi_resolve.slang`` three times with the strides ``STRIDES = (1, 3, 7)``.

.. literalinclude:: ../../OpenGLContext/shaders/slang/_ray_resolve.slang
   :language: hlsl
   :start-at: float neighbour_weight(
   :end-at: * pow(max(dot(here.xyz, other.xyz), 0.0), 16.0) + 1e-6;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_ray_resolve.slang, the weight of one tap, which the occlusion's filter takes too

The weight of a tap is :math:`\exp(-(dx^2 + dy^2)/3) \cdot \exp(-d_{\text{plane}} / (0.01 z + 0.01)) \cdot \max(n \cdot n', 0)^{16}`.
Here :math:`d_{\text{plane}}` is the distance of the neighbour from this pixel's tangent plane, so a floor seen at a slant is one surface.
:math:`z` is the distance in front of the eye. Only taps that were traced count, and a pixel none of whose neighbours was traced keeps what it had. The first draw
takes the 5 x 5 pixels about the pixel. The second takes the 5 x 5 pixels three apart, from the first draw's result. A tap of the second
draw reaches 6 pixels of the half-size target, and 8 with the first draw's reach. The third blends with the frame before, and takes the 5 x 5
pixels seven apart for a pixel that has gathered fewer than 16 frames of its own, fading them out as the pixel reaches that: a surface that
has just come into view reaches 22 pixels and is smooth from its first frame. The alpha of the filtered light counts each pixel's frames,
up to 64, and the pixel averages them evenly until that weighs less than the weight below, so the light of a surface newly in view settles
at the rate its own frames allow however long the view about it has been gathering.

.. literalinclude:: ../../OpenGLContext/passes/device/rayfilter.py
   :language: python
   :start-at: weight = view_weight(self._age, self._unchanged, self._still, moved)
   :end-at: source = target
   :lineno-match:
   :caption: OpenGLContext/passes/device/rayfilter.py, RayFilter.run

The history weight is :math:`\max(\min(0.08, \max(1/64, 1/(s+1))), 1/(\text{age}+1))` after :math:`s` still frames (``frame_weight``). The
first frames are an even average, and later frames are an exponential average worth 24 samples with a 90 per cent step response of 28 frames
while the scene changes. While the camera alone moves, :math:`s` counts the frames the scene was unchanged, and a frame weighs at least
:math:`1/32` (``MOVED_FRAME``). A still view goes on averaging evenly down to :math:`1/64`. A frame is still where the camera is
where it was and the serial the pass gives is the same: the ray scene's version for traced occlusion, and that with the frame's lights for the
bounce light (``lit_by``). The history is found where the surface was (``eye_to_previous``). ``RayFilter`` counts the frames the camera and
scene stood still (``SETTLE``, 64), and ``converging`` asks for them.

.. figure:: ../images/frame/ray-gi.traced.jpg
   :alt: The traced bounce light before the filter, grainy, with empty checkerboard pixels

   ``ray-gi.traced``: the light one ray for each 2 by 2 pixels found, from the irradiance cache or the sky where it escaped. The checkerboard of
   untraced pixels and the grain are the filter's input.

.. figure:: ../images/frame/ray-gi.guide.jpg
   :alt: The normal and distance the filter weights samples by, half size

   ``ray-gi.guide``: the normal and distance the filter weights the samples by.

.. figure:: ../images/frame/ray-gi.filtered.jpg
   :alt: The traced bounce light after the filter and accumulation, smooth

   ``ray-gi.filtered``: the traced light after the filter and the accumulation of the frames before. Compare it with ``ray-gi.traced``: the
   grain and the checkerboard are gone, and the filter's weights stop its reach at differences of depth and normal.

``ssgi_apply.slang`` then replaces the ambient light, as the screen-space route does. It upsamples the half-size light to the frame's size
with four taps weighted bilinearly, by depth and by the normal's cosine to the power 16. Where a ray was traced, the coverage is 1, so no ambient light is left for ambient occlusion to scale. The rays have already found the
occlusion, and it is applied once.

.. figure:: ../images/frame/ray-gi.corrected.jpg
   :alt: The lit frame with the traced bounce light added

   ``ray-gi.corrected``: the frame with the traced bounce light added.

.. figure:: ../images/frame/ray-gi.diffuse.jpg
   :alt: The ambient light the traced bounce light left, nearly black

   ``ray-gi.diffuse``: the image-based diffuse light the bounce light left uncovered. It is black where a ray was traced.

Settling
~~~~~~~~

Both the filter and the cache change the picture for hundreds of frames after the scene changes. ``BounceSettling`` counts them.

.. literalinclude:: ../../OpenGLContext/passes/device/raybounce.py
   :language: python
   :pyobject: BounceSettling
   :lineno-match:
   :caption: OpenGLContext/passes/device/raybounce.py, BounceSettling

The count restarts where the ray scene's version differs from the frame before's. It also restarts where the cache has no frame before it.
``RayBounce.converging`` is the larger of this count (``BOUNCE_FRAMES``, 400) and the filter's grain count (24). ``Context.framesToConverge()``
stays above 0 until both are done, so an on-demand window keeps drawing and a settled capture waits (``capture.py``,
``testing/scenes.settled_image``). A view that stands still takes 400 frames to show a room lit by its chained bounces, because each frame adds one link to the chain.

Reference trace
~~~~~~~~~~~~~~~

``gi.reference`` (``OPENGLCONTEXT_RAY_GI_REFERENCE``, 0 by default) replaces the cache with a path trace of 1 to 16 surface hits for
each ray. The hits are lit by the frame's lights and the surfaces' emission. There is no cache and no history. Every pixel is traced in every frame. The path follows cosine-weighted directions and multiplies by the diffuse colour at each hit. It is the estimator of the first section applied
recursively:

.. math::

   \hat{L} = \sum_{b=0}^{B} \Bigl(\prod_{j<b} \rho_j\Bigr) L_{\text{direct}}(x_b)

The tests measure the production picture against it: Sponza under a sun is within 5 per cent in the regions measured (``tests/unit/backends/vulkan/test_vulkan_ray_gi_sponza.py``). The bridge in three views is
within a mean of 5 to 7 levels of 255. The environment's light alone is 18 to 30 levels off (``plans/RT-REALTIME-PARITY.md``, vk-gi2 and
vk-bridge, 2026-12-07).

The reference is a test instrument and not a renderer. Its only truncation is the path length :math:`B`. With 16 rays, a range of 1,000 and many frames it settles to the scene's light within the
noise that remains (``docs/vulkan.rst``).

.. figure:: ../images/frame/compare-gi.jpg
   :alt: The bridge underpass with the bounce light off, screen-space and traced

   ``compare-gi``: the bridge underpass with ``gi.method='rays'`` and ``gi.method='screen'`` off, with ``gi.method='screen'`` on, and with ``gi.method='rays'`` on
   (settled). Compare the underside of the deck and the piers across the three pictures: the first holds the environment's even light, and the
   traced one takes light from the sunlit paving and lawn beside the underpass, which the screen-space gather cannot see where they are off screen.

.. figure:: ../images/frame/compare-gi-crop.jpg
   :alt: A crop, enlarged twice, of the three pictures at the deck's underside

   ``compare-gi-crop``: a crop, enlarged twice, of the same three pictures.

.. figure:: ../images/frame/compare-gi-diff.jpg
   :alt: Amplified difference between the pictures

   ``compare-gi-diff``: the amplified difference of each picture from the first.

.. figure:: ../images/frame/compare-gi-settling.jpg
   :alt: The traced bounce light after 1, 24 and 400 frames

   ``compare-gi-settling``: the same view with ``gi.method='rays'`` after 1, 24 and 400 frames since the scene was complete. The first has the
   least bounce light and the most grain, and later frames add bounces and remove grain.

.. figure:: ../images/frame/compare-gi-reference.jpg
   :alt: The settled traced bounce light beside the reference path trace

   ``compare-gi-reference``: the settled bounce light beside ``gi.reference=16`` for the same view.

Cost
~~~~

The table gives the card's time of each stage in milliseconds, as medians. The machine is a Radeon 8060S through Mesa, drawing 3840 by 2160 from
1920 by 1080 (``quality.temporalAA='taau'``, ``quality.renderScale=0.5``) with traced shadows and reflections. The source is ``docs/vulkan.rst``, "Traced global
illumination", and ``plans/RT-REALTIME-PARITY.md`` vk-gi2, 2026-12-07.

.. list-table::
   :header-rows: 1

   * - View
     - Pyramid
     - Links
     - Cache
     - Rays
     - Guide
     - Filter
     - Correction
     - Total
   * - Sponza courtyard under a sun, standing
     - 0.05
     - 0 (0.05 where the window moves)
     - 0.37
     - 3.2
     - 0.07
     - 0.27
     - 0.31
     - 4.3
   * - The same, walking at 2 m/s
     - 0.05
     - 0.05
     - 0.37
     - 2.9
     - 0.05
     - 0.26
     - 0.28
     - 3.9
   * - ``oglc-showcase --gi``, camera path ``hero`` at 6 s (120 lights, ``lights.emissive``)
     - 0.05
     - 0.10
     - 0.93
     - 2.9
     - 0.03
     - 0.27
     - 0.20
     - 4.5
   * - ``oglc-showcase --gi``, camera path ``walk`` at 8 s
     - 0.05
     - 0.09
     - 0.76
     - 3.5
     - 0.04
     - 0.29
     - 0.20
     - 4.9

The rays are most of the cost, the cache 0.4 to 0.9 ms (with one ray a face; four add 0.2 to 0.3 ms on a GeForce RTX 3060 Ti) and the filter 0.3 ms. ``gi.rays`` multiplies the cost of the rays. ``gi.far`` lowers it: 6 m in place of 12 saves a millisecond in the courtyard.
The cost of a ray grows with the size of the ray scene and with how far the ray goes before it hits something or leaves. In ``oglc-bridge`` at 4K from 1080p with every feature on, the frame runs at 36 to 40 frames a second. The bounce light is 5.0 to 6.0 ms of
the card's time and 5.6 to 8.5 ms of the frame (vk-bridge). In the garden walk the
frame is 41.2 ms with every option and 29.7 ms without the bounce light (vk-garden).

.. _guide-gi-baked:

Baked light: lightmaps and probe grids
--------------------------------------

Baked light is indirect light computed before the frame and read as data. It costs a texture read or a few probe reads and has no ray cost.

A lightmap (:doc:`../lightmaps`) is a picture of the light on a surface that never moves, laid out in a second texture coordinate set. A
directional lightmap keeps the direction of the strongest light so a normal map still changes how the baked light falls. The bake gathers
many bounces, so the result is closer to the radiosity than any route above. Nothing in the picture moves. A door, a character or a lamp that moves is not in it, and a change of the sun means a new bake.

A light-probe grid (:doc:`../probegrid`) is a box of probes. Each holds the light that reaches its point as nine spherical-harmonic
coefficients. It can also hold the mean and mean squared distance to the nearest surface in 36 directions. A surface inside the box takes the eight probes around it. The weights are the position, how far each probe is in front of the surface, and
Chebyshev's bound on the stored distances. The bound keeps a probe behind a wall from lighting the near side, as the visibility term of DDGI
does (Majercik et al., 2019). A grid
lights objects with no lightmap coordinates: characters, vehicles, props. ``bake_probe_grid`` bakes it in a number of ``bounces`` (2 by
default), and ``probesPerFrame`` recaptures a few probes each frame.

When to prefer each:

- Static world, fixed lights, the lowest frame cost, any hardware: bake lightmaps for the static shapes, and a probe grid for what moves
  through them.
- Light that changes (a sun that moves, doors that open, a lamp that switches), a ray-query device: ``gi.method='rays'``.
- A device without ray queries and a camera that sees the surfaces it wants lit: ``gi.method='screen'``, which responds to a moving light within
  frames and cannot show light that is off screen.
- No indirect option at all: the environment's ambient light, with ambient occlusion for contact darkening.

Where each applies in the engine: the GL pass applies lightmaps (directional and ambient) and ``LightProbeGrid``. The Vulkan and WebGPU pass
applies an ambient lightmap and a ``LightGrid`` (``docs/renderapi.rst``). It reads no directional lightmap (``devicepass.py`` decodes only
non-directional lightmap maps), and its pass modules do not name ``LightProbeGrid``. With ``gi.method='rays'`` or ``gi.method='screen'`` on, light baked into the
image-based diffuse term is part of the term the bounce light replaces where it covers (``docs/vulkan.rst``, limits of "Traced global illumination"),
so the two do not stack.

.. _guide-gi-why:

Why it is done this way
-----------------------

The bounce light costs 3.9 to 4.9 ms of the card at 4K from 1080p in the measured views (the cost table above). The design follows from
three facts about the estimator.

One ray per pixel is noisy by a factor of two over the light it estimates (the output of ``gi_bounce_estimate.py``). Rays are the expensive
part: 3.2 of 4.3 ms in the courtyard. So the pass traces an eighth of the pixels a frame, reconstructs the rest with a filter that stops at edges, and accumulates over
24 frames. The filter's reach then smooths a gradient of light finer than 24 pixels of the frame, a limit the half-size target sets (``docs/vulkan.rst``).
The temporal chapter (:doc:`temporal`) covers the history these passes share.

A second bounce multiplies the rays if it is traced. Reading the frame before for on-screen hits and the cache for off-screen ones gives one ray per sample and still shows later bounces over
frames. The price is lag. A box is lit by its bounces after 400 frames, and a light that switches off fades over the cache's 22-frame step
response and the filter's 28. A game that needs a lamp to switch the room at once sees the
direct light switch at once and the bounce follow.

The cache has a cost of its own: up to 393,216 rays a frame, four for each face of each probe updated. On a GeForce RTX 3060 Ti the four rays cost 0.2 to
0.3 ms a frame more than one (``VeachBidir`` at 1920 by 1080, a frame of 15.4 ms with one and 15.65 with four). It is a world-space structure, so a hit that no pixel showed has light,
and a pixel far from the eye can skip its rays. Cells of 1 m are a bias. A probe stands at the centre of its cell, so beside a wall it is half a cell nearer to everything the room
sends than the wall is, and gives the wall more light than the wall receives. A box of 8 m lit through a hole settles to 1.21 of the
radiosity, the pixels tracing their own rays. Read from the cache at every pixel it is 1.41 with cells of 1 m and 1.79 with cells of 2 m,
most of the excess in the corners. The reference trace gives 0.96. The cell size changes the volume the same
393,216 rays cover. The window is 32 cells across and 16 high. At the least cell (0.25 m) it spans 8 m by 4 m by 8 m, and at the greatest
(16 m) it spans 512 m by 256 m by 512 m. A small cell resolves a small patch of light over a short range, and a large cell covers a long range coarsely.

The links are one value for each face. A visibility distribution, as DDGI and the probe grid keep, separates probes by the mean and mean squared distance to the nearest surface.
It stores those in texels of its own. A link tests only the segment between two probe centres. A wall cuts two
probes apart where it crosses that segment, and a surface smaller than a cell can lie beside every segment and cut none.

The ambient occlusion pass would darken the bounce light twice, so the traced coverage of 1 leaves it no ambient light to scale. The specular
light is still scaled.

The measured outcomes, with the sources:

.. list-table::
   :header-rows: 1
   :widths: 40 30 30

   * - Scene and measure
     - Result
     - Source
   * - Sponza under a sun, regions measured, against the reference
     - within 5 per cent
     - ``plans/RT-REALTIME-PARITY.md`` vk-gi2, 2026-12-07
   * - Bridge, three views, mean difference from the reference
     - 5 to 7 levels of 255 (environment alone 18 to 30)
     - vk-bridge, 2026-12-07
   * - Garden, three views, 256 by 144 test held at 8
     - 2.3 to 5.6 levels of 255 at 1920 by 1080 (flat ambient 52 to 70)
     - vk-garden, 2026-12-07
   * - Box lit through a hole, settled, cells of 1 m and 2 m
     - 1.21 settled; the cache alone 1.41 and 1.79 of the radiosity (reference 0.96)
     - ``plans/RT-REALTIME-PARITY.md``, 2026-12-19
   * - Screen-space bounce light, GL, 4K
     - 6.4 ms over the HDR wrap
     - ``plans/TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md`` (machine not recorded)

Known limits, from "Traced global illumination" in ``docs/vulkan.rst``: water, vegetation cards, skinned meshes and terrain are not in the
ray scene. Rays pass through them where they are not on screen. Normal, occlusion and light maps are not applied to a hit. The cache covers 32 m by 16 m with the default cell, most of it ahead of the
camera, and a hit outside the window gets no further bounce. The filter smooths a gradient of the light finer than the filter's reach.

.. _guide-gi-alternatives:

Alternatives
------------

The techniques below solve the same problem with different data. The engine has those marked yes in the last column and none of the others.
Costs are stated as what each scales with, because the numbers depend on the scene and the card, except those a paper reports for its own
hardware. The leaks and artefacts are the ones the techniques' own papers and general practice describe.

.. list-table::
   :header-rows: 1
   :widths: 17 24 18 22 19

   * - Technique
     - Stores
     - Responds to change
     - Leaks and artefacts
     - In the engine
   * - Lightmaps
     - irradiance (and a dominant direction) in a texture of each surface
     - none; rebake
     - texel bleed across seams, no light on what moves
     - yes (GL directional, Vulkan ambient)
   * - Baked probe grids (irradiance volume)
     - spherical-harmonic irradiance at grid points, with distances
     - none; rebake, or ``probesPerFrame`` recaptures a few probes
     - leaks where probes see through thin walls and the visibility is coarse; ringing of low-order harmonics
     - yes (GL ``LightProbeGrid``)
   * - Environment ambient
     - one irradiance function of direction
     - the environment only
     - the same light for open and covered points
     - yes
   * - Screen-space GI
     - nothing beyond the frame
     - within frames
     - no light from off screen; dark at screen edges; one-bounce estimate
     - yes
   * - DDGI probe volumes (Majercik et al., 2019)
     - irradiance and distance moments in octahedral maps of a grid of probes, ray-traced each frame
     - within frames of a probe's blend
     - light that crosses thin walls where probes are coarse; the Chebyshev test reduces it; needs a ray tracer
     - the cache of Route 3 is a cousin: six-axis texels in place of octahedral maps, binary links in place of distance moments
   * - Light propagation volumes (Kaplanyan and Dachsbacher, 2010)
     - spherical-harmonic radiance in a 3D grid, filled from reflective shadow maps and propagated
     - every frame
     - leaks across surfaces, low spatial detail, one bounce for the light each RSM sees
     - no
   * - Voxel cone tracing (Crassin et al., 2011)
     - radiance and opacity in a voxel octree or 3D mip chain, traced with cones
     - revoxelise what moves
     - leaks through thin walls at the voxel size; a heavy memory use
     - no
   * - SDF tracing (as in Lumen's software path)
     - signed distance fields of the meshes and a global field
     - rebuild the fields that move
     - misses thin and small features at the field's resolution
     - no
   * - Surfel GI (EA GIBS, 2021)
     - irradiance on surface discs placed where geometry is visible
     - within frames
     - discs missing where the camera has not looked yet; the cost scales with the visible surface
     - no
   * - Radiance caches (screen probes and world caches in Lumen)
     - radiance in probes placed on visible surfaces and in a world structure
     - within frames
     - probe interpolation artefacts
     - the cache of Route 3 is a world-space irradiance cache
   * - ReSTIR GI (Ouyang et al., 2021)
     - reservoirs of paths in screen space, reused across pixels and frames
     - within frames
     - correlation noise; needs a ray tracer and a denoiser
     - no
   * - Path tracing
     - nothing
     - the picture converges in frames
     - noise only
     - ``gi.reference`` as a test instrument

Where the numbers come from: Crassin et al. report 25 to 70 frames a second for two bounces at the hardware of 2011. Schied et al. report
about 10 ms at 1920 by 1080 for their denoiser. Ouyang et al. report a mean squared error 9.3 to 166 times lower than plain path tracing at one
sample a pixel. Those are the authors' claims for their own scenes. The engine's own figures are in the cost table above.

A probe grid with ray tracing (DDGI) and the engine's cache share the idea that a hit reads a stored value. The engine's cache differs from DDGI in three ways. It stores six texels a probe and reads three of them, weighted by the normal's
squares, where DDGI stores octahedral maps. It decides visibility with the links along the 12 edges of a cell, where DDGI has the mean and
squared distance. Its window follows the camera by wrapped addressing, so the memory is fixed.

.. _guide-gi-try:

Try it
------

Run the three examples; each prints the numbers this chapter quotes.

.. code-block:: console

   $ python docs/guide/examples/gi_bounce_estimate.py
   $ python docs/guide/examples/gi_cache_blend.py
   $ python docs/guide/examples/gi_filter.py

``gi_room.py`` draws a white floor, a red wall that the sun lights and a white wall at the back. It draws the room without and with the
bounce light on the software device. It prints ``converging`` (the frames still wanted), the targets the pass wrote and the back wall's
colour. Add ``--gpu`` to draw on the graphics card and ``--size`` for a bigger window.

.. literalinclude:: examples/gi_room.py
   :language: python
   :pyobject: draw
   :lineno-match:
   :caption: docs/guide/examples/gi_room.py, draw

.. code-block:: console

   $ python docs/guide/examples/gi_room.py
   converging: 395 frames still wanted with traced bounce light, 0 without
   targets with traced bounce light: ray-gi.traced ray-gi.guide ray-gi.filtered ray-gi.corrected ray-gi.diffuse ray-gi.cache ray-gi.cache-links ray-gi.cache-lights
   back wall, off: R 0.0 G 0.0 B 0.0
   back wall, on:  R 150.4 G 81.2 B 81.2

The output is from lavapipe (the CPU Vulkan driver) at 64 by 64 with 6 frames after the scene was built, on 2026-12-08. The back wall is dark
without the option. With it, the back wall takes light from the lit floor and the lit red wall, and is tinted red. On a device without ray queries the script prints
``skipped`` and the reason.

Exercises:

#. In ``gi_room.py`` draw 400 frames instead of 6 and print ``converging`` each 50. It reaches 0 after about 400 frames. Compare
   the back wall's red at 6 and at 400 frames.
#. Set ``gi.rays=4`` and compare the grain of ``ray-gi.traced``. The cost of the rays multiplies by 4.
#. Set ``gi.cell`` to 0.5 and to 2 and read ``ray-gi.cache``. Smaller cells show smaller patches of light and cover a smaller
   volume (16 m across with 0.5 m).
#. Set ``gi.far=0`` and then ``gi.far=100`` in a scene with a long view. The first traces rays everywhere. The second
   sends no ray beyond 100 m and takes the cache.
#. Set ``gi.reference=16`` with ``gi.rays=4`` and compare the picture with the production light of the same view. The
   differences are the cache's bias, the filter's blur and the lag.
#. Run ``oglc-gi-demo`` (from ``openglcontext-raytrace-demo``) and press ``g`` to switch the bounce light and ``e`` to switch the glowing surfaces as lamps. Run ``oglc-bridge``
   (openglcontext-raytrace-demo) and compare the underside of the highway deck with the light off and on.

Read a target from your own context:

.. code-block:: python

   from OpenGLContext.passes import debugtargets

   image, legend = debugtargets.picture(context, 'ray-gi.cache')
   texels = debugtargets.read(context, 'ray-gi.traced')

``PassLog.attach(context.windowsystem.device)`` lists the passes of each frame, including the eight above. :ref:`frame-debug-targets` has
the rest of the debugging.

.. _guide-gi-references:

References
----------

- Kajiya, J. T. "The Rendering Equation." SIGGRAPH 1986, pp. 143 to 150, doi:10.1145/15922.15902.
  `PDF <https://www.cs.princeton.edu/courses/archive/fall14/cos526/papers/kajiya86.pdf>`__. The recursive integral this chapter estimates.
- Pharr, M., Jakob, W., Humphreys, G. "Physically Based Rendering: From Theory to Implementation", 3rd ed., Morgan Kaufmann, 2016, section 13.6, "2D Sampling
  with Multidimensional Transformations" (`online <https://pbr-book.org/3ed-2018/Monte_Carlo_Integration/2D_Sampling_with_Multidimensional_Transformations>`__).
  Derives the cosine-weighted hemisphere from the unit disk.
- Ramamoorthi, R., Hanrahan, P. "An Efficient Representation for Irradiance Environment Maps." SIGGRAPH 2001, pp. 497 to 500,
  doi:10.1145/383259.383317 (`page <https://cseweb.ucsd.edu/~ravir/papers/envmap/index.html>`__). The nine-coefficient irradiance of Route 1.
- Dammertz, H., Sewtz, D., Hanika, J., Lensch, H. P. A. "Edge-Avoiding A-Trous Wavelet Transform for Fast Global Illumination Filtering."
  High Performance Graphics 2010, pp. 67 to 75, doi:10.2312/EGGH/HPG10/067-075
  (`paper <https://www.uni-ulm.de/fileadmin/website_uni_ulm/iui.inst.100/institut/Papers/atrousGIfilter.pdf>`__). The edge-stopping weights of the
  filter.
- Schied, C., et al. "Spatiotemporal Variance-Guided Filtering: Real-Time Reconstruction for Path-Traced Global Illumination." High Performance
  Graphics 2017, doi:10.1145/3105762.3105770 (`page <https://research.nvidia.com/labs/rtr/publication/schied2017spatiotemporal>`__). Temporal
  accumulation and a variance-guided filter for one path a pixel.
- Majercik, Z., Guertin, J.-P., Nowrouzezahrai, D., McGuire, M. "Dynamic Diffuse Global Illumination with Ray-Traced Irradiance Fields." Journal
  of Computer Graphics Techniques 8(2), 2019 (`page <https://research.nvidia.com/publication/2019-05_dynamic-diffuse-global-illumination-ray-traced-irradiance-fields>`__).
  Probe volumes updated by rays, with visibility moments.
- Kaplanyan, A., Dachsbacher, C. "Cascaded Light Propagation Volumes for Real-Time Indirect Illumination." I3D 2010
  (`page <https://www.realtimerendering.com/blog/cascaded-light-propagation-volumes-for-indirect-illumination/>`__). A propagated
  spherical-harmonic grid with no precomputation.
- Crassin, C., Neyret, F., Sainz, M., Green, S., Eisemann, E. "Interactive Indirect Illumination Using Voxel Cone Tracing." Computer Graphics
  Forum 30(7), Pacific Graphics 2011 (`page <https://research.nvidia.com/labs/rtr/publication/crassin2011givoxels/>`__). Cone tracing through a
  voxel octree.
- Wright, D., Narkowicz, K., Kelly, P. "Lumen: Real-time Global Illumination in Unreal Engine 5." SIGGRAPH 2022, Advances in Real-Time
  Rendering in Games (`course page <https://advances.realtimerendering.com/s2022/index.html>`__). Screen probes, a world radiance cache and
  tracing against signed distance fields.
- Halén, H., Brinck, A., Hayward, K., Bei, X. "Global Illumination Based on Surfels." SIGGRAPH 2021, Advances in Real-Time Rendering in Games
  (`slides <https://www.advances.realtimerendering.com/s2021/SIGGRAPH%20Advances%202021%20-%20Surfel%20GI.pdf>`__). Irradiance cached on
  surfels placed where geometry is visible.
- Ouyang, Y., Liu, S., Kettunen, M., Pharr, M., Pantaleoni, J. "ReSTIR GI: Path Resampling for Real-Time Path Tracing." Computer Graphics Forum
  40(8), High Performance Graphics 2021, pp. 17 to 29, doi:10.1111/cgf.14378
  (`page <https://research.nvidia.com/publication/2021-06_restir-gi-path-resampling-real-time-path-tracing>`__). Reusing indirect paths
  across pixels and frames.
