.. _guide-lighting:

Lighting and shadows
====================

.. rst-class:: introduction

The lit pass shades each visible pixel once. For each light that reaches the pixel it evaluates a microfacet BRDF, multiplies
by the light's attenuation and by a visibility from a shadow map or a traced ray, and adds the environment. The
:ref:`glossary <guide-glossary>` defines tile lists and light select.

.. figure:: ../images/frame/hero.jpg
   :alt: The finished frame of the showcase hero view.

   ``hero.jpg``: the finished frame of the showcase hero, the view every lighting figure of this chapter is read from.

.. contents:: In this chapter
   :local:
   :depth: 1

.. _guide-lighting-equation:

The rendering equation and the term the lit pass estimates
-----------------------------------------------------------

Light leaving a surface point :math:`x` toward the eye in direction :math:`\omega_o` is the light the point emits plus the light it
reflects from every direction :math:`\omega_i` of the hemisphere above it (Kajiya, 1986):

.. math::

   L_o(x,\omega_o) = L_e(x,\omega_o) + \int_{\Omega} f_r(x,\omega_i,\omega_o)\, L_i(x,\omega_i)\, (n\cdot\omega_i)\, d\omega_i

:math:`f_r` is the BRDF, the share of light from :math:`\omega_i` that leaves toward :math:`\omega_o`. :math:`L_i` is the radiance that arrives.
The integral has no closed form once :math:`L_i` includes other surfaces, so a real-time engine splits it by the source of :math:`L_i`
and gives each source its own pass.

The lit pass takes three parts of the split. Other passes of the guide take the rest.

* Punctual lights (directional, point, spot). A light of this kind is a delta distribution: the integral collapses to one term per
  light, so the pass sums over lights and does not integrate over directions.
* The environment, an image of the sky at infinity. A precomputed probe replaces the integral (:ref:`below <guide-lighting-ibl>`).
* The light the surface emits, :math:`L_e`, which is the material's emissive colour.

Light that has bounced from other surfaces (:doc:`global illumination <global-illumination>`) and reflections of other surfaces
(:doc:`reflections <reflections>`) are added by later passes. With punctual lights the integral becomes:

.. math::

   L_o = L_e + \sum_{i} f_r(l_i, v)\; c_i\, I_i\, A_i(d_i)\; V_i\; (n\cdot l_i)^{+} \;+\; L_{\mathrm{env}}

:math:`c_i` and :math:`I_i` are the light's colour and intensity, :math:`A_i(d_i)` its attenuation at distance :math:`d_i`, :math:`l_i` the unit vector to
the light, :math:`v` the unit vector to the eye, and :math:`(x)^{+}` is :math:`\max(x,0)`. :math:`V_i` is the visibility: 1 where nothing is between the point and the light,
0 where something is, and a value between where the light has an area or the filter has averaged. The sum has one term per light that reaches the
pixel, which is why the rest of the chapter is about three questions. Which lights reach the pixel? Which of them does the pass pay
for? How is :math:`V_i` found?

The engine pays for each term with a full evaluation of the material, so the cost of a pixel grows with the lights it is shaded by. The sections
on tile lists and selection bound that number. The sections on shadows bound the cost of :math:`V_i`.

.. _guide-lighting-brdf:

The BRDF of the lit shader
--------------------------

The lit pass writes the BRDF of a metallic-roughness material (glTF's model) as a diffuse lobe and a specular lobe:

.. math::

   f_r = (1 - F)(1 - m)\,\frac{a}{\pi} \;+\; \frac{D(h)\, G_2}{4\,(n\cdot l)(n\cdot v)}\, F, \qquad
   \frac{G_2}{4\,(n\cdot l)(n\cdot v)} = V(n\cdot l, n\cdot v)

:math:`a` is the albedo and :math:`m` the metallic factor. :math:`h` is the half vector between :math:`l` and :math:`v`. The diffuse lobe is
Lambert's, with the share :math:`F` that the specular lobe reflects taken away. The specular lobe is the Cook-Torrance form with three
factors, each a function in ``shaders/slang/_brdf_terms.slang``:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_brdf_terms.slang
   :language: hlsl
   :start-at: float d_ggx(
   :end-before: float d_charlie(
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_brdf_terms.slang, the terms of the specular lobe

``alpha`` is the squared perceptual roughness. The shader clamps the roughness to 0.04 to 1 before squaring.

D, the distribution of microfacet normals
   The surface is a field of small mirrors. :math:`D(h)` is the density of mirrors whose normal is :math:`h`, per unit of solid angle of :math:`h`.
   ``d_ggx`` is the GGX (Trowbridge-Reitz) distribution, :math:`D = \alpha^2 / (\pi\,((n\cdot h)^2(\alpha^2-1)+1)^2)`
   (Walter et al., 2007). A density of normals integrates to 1 over the projected area of the surface:
   :math:`\int D(h)\,(n\cdot h)\,d\omega_h = 1`. The example below checks that for three roughness values.

V, the visibility term
   Mirrors hide each other (masking) and shade each other (shadowing). Smith's function gives the share of mirrors that survive both. ``v_smith_ggx_correlated``
   is the height-correlated form :math:`G_2 = 1/(1+\Lambda(v)+\Lambda(l))` already divided by :math:`4(n\cdot l)(n\cdot v)`, so the shader does not
   divide twice (Heitz, 2014). The example checks that the shader's expression equals that ratio.

F, Fresnel reflectance
   A surface reflects more as the angle of incidence grows. ``f_schlick`` is Schlick's approximation (1994): :math:`F = F_0 + (F_{90}-F_0)(1-v\cdot h)^5`.
   :math:`F_0` is the reflectance looking straight at the surface. For a dielectric it comes from the index of refraction,
   :math:`((n_1-1)/(n_1+1))^2`, which is 0.04 at 1.5. For a metal it is the albedo. ``f0`` and ``f90`` in the shader blend the two by the metallic factor.

The loop of the lit pass evaluates those terms once for each light that reaches the pixel:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_shade.slang
   :language: hlsl
   :start-at: float attenuation = light_attenuation(light, input.eye, l);
   :end-at: float3 radiance_base = light.color.rgb * light.kind.y * attenuation * shadow * share;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_shade.slang, the light's radiance at the pixel

``light_attenuation`` gives :math:`A_i` and the unit vector ``l``. ``shadow_factor`` gives :math:`V_i`. ``share`` is 1 for every light except the lights
chosen by the selection, where it is the share of the other lights a chosen one stands for (:ref:`below <guide-lighting-selection>`).

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_shade.slang
   :language: hlsl
   :start-at: d = d_ggx(n_dot_h, alpha_r);
   :end-at: float3 kd = (float3(1.0) - f) * (1.0 - metallic);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_shade.slang, the specular lobe and the diffuse share

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_shade.slang
   :language: hlsl
   :start-at: float3 radiance = radiance_base * n_dot_l;
   :end-at: specular_sum = specular_sum + spec * radiance;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_shade.slang, the sums of one light

The diffuse and the specular light are summed apart because the shader treats them differently afterwards. Transmission replaces the diffuse term alone,
sheen scales both, and the sampled-shadow correction subtracts from each (:ref:`below <guide-lighting-sampled>`).

The shader branches around this core for the material's extensions. The clearcoat adds a second GGX lobe over the first with its own normal and
roughness. Sheen adds the Charlie distribution and Estevez-Kulla visibility. Anisotropy replaces ``d_ggx`` and the visibility by their stretched
forms. Iridescence replaces :math:`F_0` with the thin-film result of ``eval_iridescence``, and diffuse transmission adds the light that reaches the back
of the surface. A pipeline leaves out the code of each extension that no draw it serves uses, which is how the pass keeps its registers
down (:ref:`cost <guide-lighting-cost>`).

The lobe has no multiple-scattering term. A rough GGX lobe loses the light that bounces twice between mirrors, and the example computes how much:
the share of the light a perfect reflector (:math:`F_0 = 1`) returns toward a viewer at :math:`n\cdot v = 0.8`.

.. literalinclude:: examples/lighting_brdf.py
   :language: python
   :caption: docs/guide/examples/lighting_brdf.py
   :pyobject: directional_albedo

Run it with ``python docs/guide/examples/lighting_brdf.py``. On the run recorded for this page (NumPy, 2026-12-08) the three integrals of
:math:`D\,(n\cdot h)` are 1.0000 at roughness 0.2, 0.5 and 1.0, the shader's visibility differs from the Smith ratio by 2e-15 at most, and the albedo of the
lobe is 0.998, 0.897 and 0.351 at roughness 0.2, 0.5 and 1.0. At roughness 1 a metal under a direct light returns about a third of the light a mirror-like
lobe of the same reflectance does. A multiple-scattering term would add that light back; the engine's lit shader has none.

Source files: ``OpenGLContext/shaders/slang/_brdf_terms.slang``, ``_lit_brdf.slang`` (iridescence and volume scatter), ``_lit_shade.slang``.
Tests: ``tests/unit/tooling/test_guide_lighting.py`` for the integrals. The GL pass reads the same terms from ``pbr.frag``.

.. _guide-lighting-lights:

The lights the shader reads
---------------------------

A light is 96 bytes in a storage buffer: six four-float rows (``framescene.LIGHT_BYTES``). ``LightRecord.pack`` writes them in the order the shader's ``Light`` struct
declares them:

.. literalinclude:: ../../OpenGLContext/passes/device/framescene.py
   :language: python
   :pyobject: LightRecord.pack
   :lineno-match:
   :caption: OpenGLContext/passes/device/framescene.py, LightRecord.pack

The kind is 0 for a light that is off, 1 directional, 2 point and 3 spot. The position and direction are in eye space. The last row holds the
spot cone, the flag that marks a *sampled* light (:ref:`below <guide-lighting-sampled>`) and the radius of the light's source in eye-space units. A light's
index in the buffer is its identity everywhere else: the ray mask has a bit for each of the first 32 indices, and the tile lists hold indices.

The pass multiplies colour by intensity and applies no photometric conversion and no factor of :math:`\pi`. A directional light of colour
:math:`c` and intensity :math:`I` therefore gives a surface that faces it the irradiance :math:`cI`, and a white Lambert surface of albedo 1 returns :math:`I/\pi`. The units
are those of the emissive colour and the environment map: linear radiance in whatever scale the scene uses. The exposure and tone curve act later.

``light_attenuation`` is the share of a light that arrives at a point:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_frame.slang
   :language: hlsl
   :start-at: float spot_attenuation(
   :end-before: float3 srgb_to_linear
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_frame.slang, the attenuation of a light

The distance term is :math:`1/\max(a_0 + a_1 d + a_2 d^2,\ \text{floor})`, X3D's attenuation. X3D's default of (1, 0, 0) gives no falloff. The glTF loader gives a point or spot light
(0, 0, 1), the inverse-square law, and a floor of 1e-4 that keeps the division finite at the light's own position. It passes the intensity through as the file gives it, lux or candela, and
sets both ``range`` and ``radius`` from the file's ``range``. ``range`` multiplies the light by a window,
:math:`1 - (d/\mathrm{range})^4` clamped to 0 to 1, which leaves a light at half its range at 94 per cent of its unwindowed value. ``radius`` cuts the light to zero
past that distance. A spot light multiplies by the square of a linear ramp in the cosine of the angle from its axis: 1 inside ``beamWidth`` and 0 outside ``cutOffAngle``.
A directional light has no attenuation and no position.

.. _guide-lighting-emissive:

Emissive shapes as lights
~~~~~~~~~~~~~~~~~~~~~~~~~

A neon strip or a lit window lights the ground only if something tells the pass that it does. With ``lights.emissive`` on (default off,
``OPENGLCONTEXT_EMISSIVE_LIGHTS``), ``emitterlights.emitters_of`` turns each shape whose emissive colour has a channel of at least
``lights.emissiveThreshold`` (default 1, linear radiance, ``OPENGLCONTEXT_EMISSIVE_THRESHOLD``) into point lights over its bounding box. The shape is
taken to be a convex body of radiance :math:`L` and area :math:`S = 2(ab + bc + ca)`. A point at distance :math:`d` that faces it is lit by
:math:`L S / (4 d^2)`, with the cosines averaged. The light's colour is :math:`L` and its intensity :math:`S/4`. A shape longer than it is wide is split into up to 16 lights along its longest side.

.. literalinclude:: ../../OpenGLContext/passes/device/emitterlights.py
   :language: python
   :pyobject: Emitters.rows
   :lineno-match:
   :caption: OpenGLContext/passes/device/emitterlights.py, Emitters.rows

The rows set the attenuation to :math:`(r^2, -2r, 1)`, so the light falls as :math:`1/(d-r)^2` where :math:`r` is 0.75 of the shape's smallest extent. A body is
nearer a point that faces it than its centre is. The floor is the square of twice the source radius, which keeps the lights of a strip from showing as spots on
a nearby surface. The range is 1.25 times the distance at which the radiance falls to 1/128, which is the number the tile lists use for the
light's reach. With ``shadowing.method='rays'`` on, each light is marked sampled and given a source radius, so a shadow ray goes to a random point of the
source and the shadow is soft. Each row is marked as a glowing shape's light (``lighttiles.GLOWS`` in the fourth float of the position), whose shadow rays
meet every caster but the glowing shapes.

Limits: a shape is lit as its box, a flat shape emits a quarter of its area, and skinned, waved, transparent and crowd shapes light nothing. These lights count with
the scene's own, so a scene of 8 lights and a glowing sign has more than 8 and is tiled. Tests: ``tests/unit/backends/webgpu/test_webgpu_emitters.py``, ``tests/unit/backends/vulkan/test_vulkan_lights.py``.
The text above is the short form of :ref:`vulkan-emissive-lights`.

.. _guide-lighting-tiles:

Which lights reach a pixel: the light buffer and the tile lists
---------------------------------------------------------------

A light that adds less than half a level of an 8-bit channel to a pixel need not be evaluated there. Finding those lights per pixel costs
as much as shading them, so the engine finds them per tile. It divides the view into tiles of 32 by 32 pixels (``lighttiles.TILE``). Each tile lists the lights whose reach touches it, and a pixel
shades by its tile's list.

A view with 8 lights or fewer (``TILED_FROM``) has no lists, and each pixel loops over every light. A view with more is tiled. A light's **reach** is the distance
at which its contribution falls to ``CUTOFF`` = 1/512 of a unit of radiance, or its ``range`` or ``radius`` where those are nearer. ``lighttiles.reaches`` solves the
attenuation polynomial for that distance:

.. math::

   \frac{c_{\max}\, I}{a_0 + a_1 d + a_2 d^2} = \mathrm{cutoff}
   \;\Rightarrow\; d = \frac{-a_1 + \sqrt{a_1^2 - 4a_2\,(a_0 - c_{\max} I/\mathrm{cutoff})}}{2a_2}

A directional light, and a point or spot light that nothing attenuates, reach every tile. The cutoff leaves a tiled view within half a level of the loop over all lights.
A tile's rectangle is that of the light's sphere of reach, taken as an eye-space box, projected to the screen.

The lists are words in a storage buffer: a counter, then a first word and a length for each tile, then the lights of each tile in turn.

.. literalinclude:: ../../OpenGLContext/passes/device/lighttiles.py
   :language: python
   :pyobject: _words_of
   :lineno-match:
   :caption: OpenGLContext/passes/device/lighttiles.py, _words_of

A view's lists take at most ``TILE_WORDS`` = 4,194,304 words (16 MiB). Past that, the weakest lights are left out of every tile. The host counts the
words a view's lists need (``lighttiles.listed_words``) before it leaves the lists to the device, and lists a view that would use more than nine
tenths of the room itself, so the lights that are left out are the same in every frame.

Two implementations make the same lists. ``bin_rows`` in NumPy is the path for a device with no compute
shaders. The Vulkan device runs a compute pass, ``light_bin.slang``, recorded by ``passes/device/lightbinning.py``. The work group is one tile, and its 64 lanes test 64 lights
at a time. The group counts the lights that reach its tile, takes that many words from a shared counter, and writes the lights in the order of the light buffer:

.. literalinclude:: ../../OpenGLContext/shaders/slang/light_bin.slang
   :language: hlsl
   :start-at: // A work group is one tile, and its 64 lanes
   :end-before: uint written = 0u;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/light_bin.slang, bin_lights

Each lane of a chunk tests one light with ``tile_rect``. A 64-bit mask built with ``InterlockedOr`` says which lanes' lights reach the tile, and ``countbits`` of the mask
gives the group its count and each lane its place in the list. The pass costs at most twice the number of lights times the number of tiles in rectangle tests (once to count a tile's lights and once to write them), spread over
64 lanes, and the host's cost is the lights' reaches (``lighttiles.reaches`` takes 0.03 ms for 400 lights). The pixel's side is one function:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_light_walk.slang
   :language: hlsl
   :start-at: LightWalk walk_lights(
   :end-before: // The index among
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_light_walk.slang, walk_lights

A pixel's walk is the number of lights of its tile and the word where the list starts, or every light of the view where there are no lists. ``view_light`` reads the light by the index the list gives.

A view that draws a depth prepass (:ref:`guide-geometry-prepass`) is binned after it. A work group for each tile first finds the largest depth of the tile's pixels
(``tile_depths``), and a light whose sphere of reach starts farther from the eye than that depth (with a margin of a thousandth) is left out of the tile's list: every surface the
tile shows, and every blended surface, drop of rain or sheet of water drawn in front of them, is then farther from the light than its reach. A light behind a wall is out of the
lists of the tiles the wall covers. The length word of a tile holds the list's length in its low 16 bits and, in its high 16, the lights the rectangle alone lists, and a pixel
chooses whether its lights are selected (:ref:`below <guide-lighting-selection>`) by the second (``LightWalk.listed``), so that the choice does not depend on the depth.

Measured costs, all on a Radeon 8060S through Mesa at 1920 by 1080:

* With 200 boxes and a floor under point lights (one to each 8.4 square metres, about three reaching a pixel), the loop over every light takes 0.9, 4.7, 17.4, 65.9 and 222.6 ms
  longer than tiles at 20, 100, 300, 1,000 and 3,000 lights (``docs/vulkan.rst``, median of 60 frames, 2026-12-06).
* The binning pass takes 0.2 ms for 395 lights (``docs/vulkan.rst``, 2026-12-06) and 0.04 ms in the hero view after its work group per tile replaced a thread per tile
  (``plans/VULKAN-GPU-TIME.md``, 2026-12-08).
* On a device that bins on the host, the lists cost the number of (light, tile) pairs: 3.0 ms at 300 lights and 45 ms at 3,000 for lights of 4 m reach (``docs/vulkan.rst``, 2026-12-06).

In the hero view a tile lists 142 to 153 lights and 53 of them reach a pixel of the tile. A pixel is shaded by 12 to 20 of them (``plans/VULKAN-GPU-TIME.md``, 2026-12-08).
The tile lists therefore do not decide the cost of a pixel. The selection of the next section does.

.. figure:: ../images/frame/lights-tile-counts.jpg
   :alt: The hero view with each 32 by 32 pixel tile coloured by the number of lights it lists.

   ``lights-tile-counts.jpg``: the hero view with each tile coloured by the lights it lists, from ``debugtargets.light_counts(context)``. Look at how the counts rise
   where emissive shapes crowd a tile.

Why tiles and not something else
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Tiled forward shading divides the screen into tiles and lists the lights of each. Clustered shading (Olsson et al., 2012) also divides the depth range, so a tile that covers a near wall and a far
street has separate lists for each. The engine has the first, with the far side of a tile's depth range where the view has a prepass: a light behind the tile's farthest surface is left out,
and a light between the eye and that surface stays, since a blended surface or the water in front of the surfaces may be lit by it. The passes that walk a whole list (the light select, the
blended surfaces, the water and the rain) walk the shorter list; ``plans/VULKAN-GPU-TIME.md`` measures them. The lit pass does not walk a whole list, because the selection limits it.

Deferred lighting accumulates each light into a screen-space buffer by drawing a volume for it. The engine's lit pass is a forward pass after a depth prepass: the prepass
makes each visible pixel shade once (a colour pass that could write depth shaded 1.9 fragments for each pixel of the frame in the crane shot of ``oglc-showcase``, ``docs/vulkan.rst``, 2026-12-07), and the pass writes a G-buffer as it shades. So the pass has the main
benefit of deferred shading, one evaluation per pixel, with the materials in one shader and with blended surfaces drawn the same way.

The GL passes use neither. ``pbr.frag`` walks the lights of the fragment's cell (:ref:`many-lights`), and the definition's ``maximumLights`` limits how many lights are listed.

Source files: ``passes/device/lighttiles.py``, ``passes/device/lightbinning.py``, ``passes/device/lightbuffers.py``, ``shaders/slang/light_bin.slang``, ``_light_walk.slang``. Tests:
``tests/unit/backends/vulkan/test_vulkan_light_bin.py``, ``tests/unit/backends/webgpu/test_webgpu_lights.py``. Debug: ``debugtargets.light_counts``.

.. _guide-lighting-selection:

Which lights the pass pays for: selection
------------------------------------------

A tile that lists more than ``lights.sampleFrom`` lights (default 24, ``OPENGLCONTEXT_SAMPLE_LIGHTS_FROM``, at most 255, 0 for never) is shaded by a selection. A pixel is shaded by:

* its **own-ray lights**, the lights that have a traced shadow of their own, at most ``OWN_RAYS`` = 8 (``rayshadows.py``);
* the ``SELECT_TOP`` = 8 strongest of the other lights, each shaded as it is;
* ``SELECT_PICKS`` = 4 lights chosen among the rest by their strength, each standing for its share of the rest.

A compute pass, ``light_select.slang`` (``passes/device/lightselection.py``), makes the choice once for each 2 by 2 block of pixels, after the prepass, and writes a record of 48 words
for the block. The lit pass and the sampled shadow pass read the record. ``lights.sampleShare=2`` makes the choice for half the blocks
each frame (:ref:`vulkan-light-selection`).

A pixel reads its own block's record and those of the three blocks beside it, weighed by distance and by how near their surface is to its own. A pixel on a line one or two
pixels wide has no block that shows its surface, and shades every light of its tile as an unselected view does, the dearest case in a view of many lights.
``lights.sampleNearest=True`` (``OPENGLCONTEXT_SAMPLE_LIGHTS_NEAREST``) gives such a pixel the nearest block's record; the quality ladder sets it on its ``shared`` rung.

The estimator and why the weights are 1/p
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Let the rest be :math:`N` lights with contributions :math:`c_i` to the pixel, and let the pixel need their sum :math:`S = \sum_i c_i`. A pass that picks one light :math:`k` at random with chance :math:`p_k`
and returns :math:`c_k / p_k` has the expected value

.. math::

   E\!\left[\frac{c_k}{p_k}\right] = \sum_{i} p_i\,\frac{c_i}{p_i} = \sum_i c_i = S

for any :math:`p` with :math:`p_i > 0` wherever :math:`c_i \neq 0`. The estimate is unbiased because a light that is picked rarely counts for more when it is picked. With :math:`K` independent picks the
estimate is the mean of :math:`K` of them, and its variance is :math:`\frac{1}{K}\left(\sum_i c_i^2/p_i - S^2\right)`. That is smallest when :math:`p_i` is proportional to :math:`c_i`.
The engine has no :math:`c_i` before it shades the light, so it chooses with :math:`p_i = w_i / W`, where :math:`w_i` is a weight that follows :math:`c_i`
(the brightness the light gives a rough surface at the block's corner pixel, with no material) and :math:`W = \sum w_i` over the rest. The share the shader gives a pick is
:math:`1/(K p_i) = W / (K w_i)`.

The choice is made as the lights are met, in one walk, by weighted reservoir sampling (Chao, 1982): each light replaces the one a pick holds with chance :math:`w_i / W_i`, where :math:`W_i` is the sum of the weights so far.
A light is held at the end with chance :math:`\frac{w_i}{W_i}\prod_{j>i}\left(1-\frac{w_j}{W_j}\right) = \frac{w_i}{W}`, because the product telescopes. Each of the four picks is its own reservoir with its own
hashed numbers, so a light can be picked twice, and the estimate stays unbiased.

.. literalinclude:: ../../OpenGLContext/shaders/slang/_light_select.slang
   :language: hlsl
   :start-at: void offer_to_picks(
   :end-before: // Light `index` of weight
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_light_select.slang, offer_to_picks

``pick_noise`` is a PCG hash of the block, the frame's number and the light's index, divided to a number from 0 to 1. The comparison ``pick_noise * rest < weight`` is
:math:`u \cdot W_i < w_i`. The same record writer stores the share of each pick:

.. literalinclude:: ../../OpenGLContext/shaders/slang/light_select.slang
   :language: hlsl
   :start-at: for (uint q = 0u; q < SELECT_PICKS; q++) {
   :end-at: records[at + AT_PICKS + SELECT_PICKS + q]
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/light_select.slang, the picks of a record

``selection.rest`` is :math:`W`, so the stored share is :math:`W/(K w_i)`. The example reproduces the choice with the same reservoir and compares three estimates of the sum of 200 lights
whose weights fall off as a power law:

.. literalinclude:: examples/lighting_selection.py
   :language: python
   :caption: docs/guide/examples/lighting_selection.py
   :pyobject: estimate

Run it with ``python docs/guide/examples/lighting_selection.py``. On the recorded run (NumPy, seed 11, 20,000 trials) the sum of the contributions is 3.5940 and the 8 strongest carry 55.7 per cent of it.

.. list-table::
   :header-rows: 1
   :widths: 50 16 18 16

   * - Estimate
     - Mean
     - Standard error
     - Spread
   * - chosen by weight, divided by the chance
     - 3.5925
     - 0.0014
     - 0.2035
   * - chosen with equal chance, divided by the chance
     - 3.5961
     - 0.0084
     - 1.1898
   * - chosen by weight, not divided by the chance
     - 2.0263
     - 0.0001
     - 0.0123

Both estimates divided by the chance have the sum as their mean. Choosing by weight has one sixth of the spread of choosing with equal chance. Leaving out the division gives a mean 44 per cent
short, which is the bias of picking without weighting.

How the lit pass uses the record
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The loop of a selected pixel has slots instead of a walk of the tile. ``light_slot`` maps a round :math:`k` to a light:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_shade.slang
   :language: hlsl
   :start-at: LightSlot light_slot(
   :end-at: return slot;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_shade.slang, light_slot

Rounds 0 to 31 are the lights whose bit is set in ``casting``, shaded as they are. The rounds after them are the 8 top lights, with share 1, and the 4 picks, with
the share the record holds. A pick has ``diffuse_share`` 0, so a chosen light gives specular light only. The diffuse light of the lights left out of the loop is analytic. It is the
sum of their irradiance, which the block's record holds (the ``rest`` words), times the surface's diffuse colour :math:`(1-F_0)(1-m)\,a/\pi`. Diffuse light is a linear sum of
irradiances, so it needs no sampling. Specular light depends on the half vector and is not. Where the surface is lit from behind, a second sum (``rest_back``) feeds diffuse transmission.

Limits that follow from the weights:

* A light that faces away from the block's corner normal (the triangle's, from the depth) has weight 0. It is never chosen and adds nothing to the block's diffuse sum, so a neighbouring pixel
  with another normal loses that light.
* The estimate of one frame is noisy where the picks differ by pixel. The frame's number is in the hash, so the temporal resolve (:doc:`temporal <temporal>`) averages it.
* The choice runs where traced shadows draw a prepass. Mirror views, generated textures and blended surfaces shade every light of their tile.

.. figure:: ../images/frame/compare-light-selection.jpg
   :alt: The hero view shaded by every light that reaches a pixel, shaded by a selection, and their amplified difference.

   ``compare-light-selection.jpg``: ``lights.sampleFrom=0`` (every light), the default 24 (a selection), and the amplified difference, one camera, settled.
   Look at where the difference is largest: the pixels with the most lights of similar strength.

Measured effect (``docs/vulkan.rst``, ``tests/unit/backends/webgpu/test_webgpu_lightselect.py``): in a scene of 200 lights, each reaching a quarter of the floor, the mean of 16 frames differs from the
frame that shades every light by 0.5 levels of 255 with the same mean brightness. In the crane shot of ``oglc-showcase`` (395 lights) one frame differs by 1.2 levels
where two frames that shade every light differ by 0.6, and the frame is 0.7 per cent darker. The darkening is the lights that no weight chooses.

Cost and the levers it gives
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

On the hero path (Radeon 8060S, 2026-12-08, ``plans/VULKAN-GPU-TIME.md``) the select pass takes 1.0 ms. A light costs about 560 instructions of the loop. Four fewer own-ray lights
save 1.2 ms of the 6.4 ms lit pass, and each top or picked light costs about 0.3 ms at 1080p. ``docs/vulkan.rst`` (2026-12-07) gives 0.5 to 1 ms for each light that reaches a pixel, whatever its kind. The two figures come from different days and scenes. The strongest 4 lights of the hero carry 69 per cent of the light a pixel receives, 8 carry 78 per cent, 16 carry 86 per cent and 24 carry 91 per cent
(2,632 sample pixels). That is why 8 are shaded as they are. In the plan's ladder, 6 strongest and 2 or 3 chosen change the picture by 1.6 to 2.6 mean levels, and the pass's time could not be told from the noise of the runs.

Source files: ``passes/device/lightselection.py``, ``shaders/slang/light_select.slang``, ``_light_select.slang``, ``_sampled_choice.slang``, ``_select_records.slang``.
Tests: ``tests/unit/backends/webgpu/test_webgpu_lightselect.py``, ``tests/unit/backends/vulkan/test_vulkan_light_noise.py``.

Many-light sampling that the engine does not have
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The scan of a block's tile list is linear in the lights of the tile. Production renderers choose among very many lights without that scan. A **light BVH** (Estevez and Kulla, 2018; Pharr et al., section 12.6.3)
stores a bound of the energy, position and orientation of the lights in each node, and a descent from the root chooses a light with a chance proportional to its estimated contribution, at a cost logarithmic in the number
of lights. **Resampled importance sampling** (Talbot et al., 2005) draws many candidates cheaply and keeps one with a chance proportional to a better estimate of its contribution. **ReSTIR DI**
(Bitterli et al., 2020) keeps such a choice in a reservoir for each pixel and shares reservoirs between neighbouring pixels and between frames. The authors report equal error 6 to 60 times faster than earlier methods
for the unbiased variant and 35 to 65 times faster for a biased one that loses some energy. It needs motion vectors, a visibility test where reservoirs are reused, and care to keep the estimate unbiased.

The engine has none of these. The reasons are in the numbers above. A tile lists 142 to 153 lights in the hero and the scan over them costs 1.0 ms. A scan of a tile's list is cheap when the list is short, the choice
happens once for four pixels, and the engine's temporal resolve is already the reuse across frames. The costs of ReSTIR (a reservoir buffer for each pixel, a pass to resample it, a second
visibility ray per reuse) buy little on scenes with a few hundred lights. A scene with tens of thousands of lights in view would change that, and a light BVH would be the first thing to add.

.. _guide-lighting-shadows:

Where the shadow comes from
---------------------------

The visibility :math:`V_i` is 1 or 0 or a value between. The engine has three sources of visibility:

* a shadow map, drawn from the light and read with a depth comparison;
* a traced ray from the surface to the light, on a device with ray queries (``shadowing.method='rays'``, default off, ``OPENGLCONTEXT_SHADOW_METHOD``);
* a filtered sample of rays for the lights that have no ray of their own.

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_shadows.slang
   :language: hlsl
   :start-at: float shadow_factor(
   :end-before: // `position` placed in the view
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_shadows.slang, shadow_factor

With traced shadows on, rays find what they meet and shadow maps hold what rays do not meet: skinned meshes, water and other shapes moved in the vertex stage, lines and points, terrain and
vegetation layers. The lit pass takes the darker of the two. A scene with none of those casters draws no maps. A frame that traces nothing draws maps for every caster.

.. figure:: ../images/frame/compare-shadows.jpg
   :alt: The hero view with no shadows, with shadow maps and with traced shadows, side by side.

   ``compare-shadows.jpg``: none, shadow maps (``shadowing.method='rays'`` off) and traced (``shadowing.method='rays'`` on), one camera, settled. Look at the edges of shadows and where a
   shadow meets the object that casts it.

.. _guide-lighting-mask:

Traced shadows: the shadow mask
-------------------------------

A lit shader that traces its own rays holds the ray query's registers beside the material's, and a pixel drawn over many times traces many times. The prepass
removes the repeats and the shadow mask removes the registers. After the depth prepass, one compute pass traces a ray from every visible pixel to each of the lights that have a ray of their own and writes the result to a texture the lit pass reads.

``ShadowMask.run`` (``passes/device/rayshadows.py``) records ``rt_shadow_mask.slang`` over the prepass's depth into two ``RGBA8_UNORM`` textures at the size of the view's targets.
A channel holds the share of one light that reaches the pixel, 0 or 1 for a hard shadow. The channels are the lights with a bit in ``casting``, in order of their index: the first four
in the first texture (``shadow-mask``) and the next four in the second (``shadow-mask-second``).

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_shadow_mask.slang
   :language: hlsl
   :start-at: Masks mask_at(float2 clip)
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_shadow_mask.slang, mask_at

The pass rebuilds the position :math:`p` from the depth and the inverse projection. For the first four lights it takes the normal from the depth of the neighbouring pixels (``geometric_normal``), turned toward the eye,
and starts the ray a lift off the surface, ``max(BIAS, 0.001 * distance)`` with ``BIAS`` = 0.005 world units, because the depth buffer's precision falls with distance. Before tracing, it tests
``light_attenuation`` at a point a tenth of the way from :math:`p` to the light. A light whose attenuation there is zero keeps no ray and the channel stays 1, since the lit pass weighs its shadow by that attenuation.

For the lights after the first four the ray starts where a ray from the lit surface would. The normal is the vertex normal, which the depth prepass writes, octahedral, into an ``RG16F`` attachment in a frame with more
than four such lights. The lift is ``BIAS``, or four steps of the depth buffer where those are longer, and the attenuation is tested a hundredth of the way to the light. The mask cost
0.6 ms in the crane shot of ``oglc-showcase``, where it took 4.9 ms when every pixel traced each of its four lights (``docs/vulkan.rst``, Radeon 8060S, 2026-12-07).

The ray itself is ``ray_to_light``:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_ray_shadow.slang
   :language: hlsl
   :start-at: float ray_to_light(
   :end-at: return query.CommittedStatus() == COMMITTED_NOTHING ? 1.0 : 0.0;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_ray_shadow.slang, ray_to_light

A shadow ray needs whether anything is in the way, and not what. ``RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH`` ends the traversal at the first hit. The instance mask ``1u`` selects the shapes that cast;
toward a light made from a glowing shape, ``light_casts`` (``_frame.slang``) gives ``32u`` instead, the casters that do not glow (``rayrecords.DARK_CASTS``), so that the shape does not shadow its own light. A surface that
faces away from the light is in its own shadow, so the ray is not traced unless the surface is translucent. A directional light's ray is ``REACH`` = 10,000 world units long. A point light's ray goes
the whole way to the light, less twice the lift off the surface. A directional light has no angular size here, so its shadow has a hard edge.

Which lights have rays
~~~~~~~~~~~~~~~~~~~~~~

.. literalinclude:: ../../OpenGLContext/passes/device/rayshadows.py
   :language: python
   :pyobject: casting_mask
   :lineno-match:
   :caption: OpenGLContext/passes/device/rayshadows.py, casting_mask

At most ``OWN_RAYS`` = 8 lights that cast get a bit, directional lights first and then in the lamps' order, and only a light among the first 32 slots can. The mask holds
``MASKED_LIGHTS`` = 8, so a lit pipeline holds no ray query. A program that raises ``OWN_RAYS`` has the lights past the eighth traced by each surface, ahead of the arithmetic
of its material, in pipelines made for such a frame (``PAST_MASK``). The definition's ``shadowing.maskLights`` (``OPENGLCONTEXT_RAY_MASK_LIGHTS``, 4 by default) is the number
of lights the mask traces from the depth alone. At 8 the prepass writes no normals, and the lights five to eight shadow a surface a little differently
(``plans/VULKAN-GPU-TIME.md``). Every other point or spot light that casts is a sampled light.

Try it: ``python docs/guide/examples/lighting_shadow_mask.py`` draws a sun over a plate on a floor at 64 by 64 on the software rasteriser, traces one ray a pixel, and reads the ``shadow-mask`` target back.

.. literalinclude:: examples/lighting_shadow_mask.py
   :language: python
   :caption: docs/guide/examples/lighting_shadow_mask.py
   :pyobject: trace_mask

On lavapipe (2026-12-08, 64 by 64) the red channel is 0 on 8.3 per cent of the pixels, in columns 2 to 18 of 63, left of the plate. The sun shines along (-1, -1, 0), so the shadow of a plate 2 m up lies 2 m toward -x. Both numbers are checked in ``tests/unit/tooling/test_guide_lighting.py``.

.. figure:: ../images/frame/shadow-mask.jpg
   :alt: The shadow mask of the hero view: the shares of the first three casting lights in red, green and blue.

   ``shadow-mask.jpg``: for each of the first four casting lights, the share of its light that reaches the surface, red to alpha (the picture draws red, green and blue). A white pixel is reached by
   all three lights. Look for the black of the sun's shadow in red and for the coloured shadows where only one light is blocked.

Traced shadows have no resolution or distance limit and no bias to tune. They are hard-edged, and the light has to be a point or a directional light with no area to be exact. The frame needs a ray scene
(:doc:`ray-scene <ray-scene>`) and a device with ray queries. Source files: ``passes/device/rayshadows.py``, ``shaders/slang/rt_shadow_mask.slang``, ``_ray_shadow.slang``, ``_lit_rays.slang``. Tests:
``tests/unit/backends/vulkan/test_vulkan_ray_shadows.py``. Debug: the targets ``shadow-mask`` and ``shadow-mask-second``.

.. _guide-lighting-sampled:

Shadows of many lights: sampled shadows and their filter
--------------------------------------------------------

A scene of 400 lights cannot have 400 rays a pixel. A point or spot light that casts and has no ray of its own is a **sampled** light (``Light.spot.z``, set by ``mark_sampled``).
The engine traces two of a pixel's sampled lights and one chosen among the others, and filters the result.

The ratio estimator
~~~~~~~~~~~~~~~~~~~

The lit pass adds every sampled light unshadowed, as if :math:`V_i = 1`, and takes the shadow away afterwards. Let :math:`E_i` be the irradiance a sampled light gives the pixel and :math:`E = \sum E_i`.
The pass estimates the share of that light that reaches the pixel:

.. math::

   \hat V = 1 - \frac{\sum_{t \in \mathrm{top}} E_t\,(1 - v_t) \;+\; \frac{W}{w_k}\,E_k\,(1 - v_k)}{E}

:math:`v_t` and :math:`v_k` are the 0 or 1 that two rays toward the two strongest sampled lights and one ray toward the chosen light :math:`k` found. :math:`W/w_k` is the same :math:`1/p` scale as in the selection. The expected value of the numerator is
:math:`\sum_i E_i (1 - v_i)`, the light the shadows take away, so :math:`\hat V` is a ratio of two sums with an unbiased numerator. The lit pass then removes
:math:`(1-\hat V)` times the sampled light from the diffuse and specular sums, in each colour channel. The unshadowed light keeps its texture, normal map and specular detail; the noise is in a ratio between 0 and 1.
Heitz, Hill and McGuire (2018) describe the same split, an analytic unshadowed term times a stochastic visibility ratio, and the engine's pass has that form.

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_shadow_sampled.slang
   :language: hlsl
   :start-at: float3 blocked = float3(0.0);
   :end-at: result.visibility.rgb = select(
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_shadow_sampled.slang, sample_at

The pass runs at half the frame's size and each of its pixels stands for the corner of a 2 by 2 block, so it traces three rays for four pixels. ``sampled_visibility`` is ``ray_to_source``: where the light has a source radius, the ray goes
to a random point of a disc of that radius that faces the surface, so the shadow has a penumbra. The point is chosen by interleaved gradient noise that spreads evenly among neighbours and moves each frame. The
alpha of ``normals`` is ``amplitude``, half the share of the light that is in the lights traced by one ray for all of them and in those with an area. It is the number the filter uses for how far two estimates of one value can differ by chance.
The output ``visibility`` holds :math:`\hat V` in rgb and the eye distance in alpha, in ``RGBA16_FLOAT``.

The filter
~~~~~~~~~~

One sample of :math:`\hat V` is 0 or 1 per light, so a pixel in a penumbra is noise. The filter averages pixels of one surface. It is an à-trous (with holes) wavelet filter (Dammertz et al., 2010):
a 3 by 3 kernel whose taps lie ``step`` pixels apart, applied four times with steps 1, 2, 4 and 8 (``FILTER_STEPS``). Each step reads the picture the step before wrote, and finds each tap's place from the eye distance the picture carries in alpha. The taps reach 1 + 2 + 4 + 8 = 15 pixels about a pixel, 30 pixels of the frame.
That is a 31 by 31 kernel for the cost of 36 taps. A tap's weight is

.. math::

   w = k_{\Delta}\; e^{-d_{\perp}/(0.01 z + 0.01)}\; \max(n\cdot n',\, 0)^{32}\; e^{-\max_c |s_c - s'_c|\,/\,(3\max(a, a') + 0.01)} + 10^{-6}

:math:`k_{\Delta}` is the kernel 1 2 1 by 1 2 1. :math:`d_\perp` is the distance of the tap's point from the pixel's tangent plane and :math:`z` the eye distance. The cosine of the normals to the 32nd power drops a tap on another surface to nothing. :math:`s` is the share, and :math:`a`
the chance amplitude of each pixel: the last factor says how far the share of a tap may be from the pixel's before the tap is counted out. That keeps an edge
every ray agreed on (:math:`a = 0`, the exponent large) and averages across an edge that the rays found by chance (:math:`a` large).

.. literalinclude:: ../../OpenGLContext/shaders/slang/rt_shadow_filter.slang
   :language: hlsl
   :start-at: float off_plane
   :end-at: float weight =
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/rt_shadow_filter.slang, filter_fragment

The example runs the same weights on a synthetic picture of a floor and a wall. The floor has a penumbra whose rays are 1 with the probability of the true share, and the wall has a hard edge every ray agrees on.

.. literalinclude:: examples/lighting_filter.py
   :language: python
   :caption: docs/guide/examples/lighting_filter.py
   :pyobject: atrous_step

Run it with ``python docs/guide/examples/lighting_filter.py``. On the recorded run (NumPy, seed 7, 64 by 64) the root mean square error of the penumbra from the true share falls from 0.259 to 0.041 after the four
steps. The wall's edge, 0.25 on the left and 1.00 on the right, is 0.250 and 1.000 after. The same four steps with the kernel alone read 0.597 and 0.643, so the edge is gone. The floor's last row next to the wall keeps its own
value (0.788 against a true 0.833) and does not mix with the wall's 1.000. The reach is 15 pixels, which ``tests/unit/tooling/test_guide_lighting.py`` checks on an impulse.

The engine's measure of the same effect (``tests/unit/backends/vulkan/test_vulkan_light_noise.py``, 40 bulbs and a neon strip over a column and a rough floor, ``docs/vulkan.rst``): one frame of the filtered shares is 0.3 levels of 255 from the mean of many frames, where one frame of the unfiltered
shares is 13 levels from it, and the mean of the frames is within 2 levels of a ray for each of 28 lights. Over a 192 by 144 picture the mean of the frames is within 3.5 levels of a ray for each of 12 lights, which the filter softens at the edges of shadows where several lights are blocked in turn.

The lit pass reads the result with ``filtered_sampled_shadow``, a bilinear read of the four nearest half-size pixels weighted by how near their eye distance is. Surfaces with no prepass (mirror views, generated textures, blended
surfaces) trace one choice for each pixel as they are shaded, with no filter, and the temporal resolve averages it.

.. figure:: ../images/frame/sampled-shadows.filtered.jpg
   :alt: The filtered shares of the sampled lights' shadows in the hero view.

   ``sampled-shadows.filtered.jpg``: the share of the light of the sampled lights that reaches the surface, in each colour channel, at half the frame's size. A coloured shadow means one light of the
   sampled set is blocked.

.. figure:: ../images/frame/sampled-shadows.normals.jpg
   :alt: The normals the sampled shadow filter weights by, at half size.

   ``sampled-shadows.normals.jpg``: the normals the filter weights by. A change of colour is an edge the filter does not average across.

.. figure:: ../images/frame/compare-sampled-shadows.jpg
   :alt: The sampled shadows as raw one-ray samples and as filtered.

   ``compare-sampled-shadows.jpg``: raw samples (left) and the filtered shares (right), one camera, settled. Look at the grain in the penumbras.

.. figure:: ../images/frame/compare-sampled-shadows-crop.jpg
   :alt: A crop, enlarged twice, of the raw and filtered sampled shadows.

   ``compare-sampled-shadows-crop.jpg``: a crop, enlarged twice, of the same pair.

.. figure:: ../images/frame/compare-sampled-shadows-diff.jpg
   :alt: The amplified difference between the raw and the filtered sampled shadows.

   ``compare-sampled-shadows-diff.jpg``: the amplified difference of the pair. The filter's change is large in the penumbras and small on the hard edges.

Limits: sampled shadows darken the diffuse and specular light of a surface's base layer. The sheen, clearcoat and transmission terms are not shadowed by them. The filter ignores a draw's light scope. A device with no ray queries has no
sampled shadows and the lights past the first four that cast are unshadowed. The pass filters a share, so a texture's detail is not blurred, but a penumbra wider than 30 pixels of the frame is limited by the filter's reach.

Source files: ``passes/device/rayshadows.py`` (``SampledShadows``), ``shaders/slang/rt_shadow_sampled.slang``, ``rt_shadow_filter.slang``, ``_sampled_choice.slang``. Tests:
``tests/unit/backends/vulkan/test_vulkan_light_noise.py``, ``tests/unit/backends/vulkan/test_vulkan_ray_shadows.py``. Debug: the targets ``sampled-shadows.filtered`` and ``sampled-shadows.normals``.
Plans: soft shadows from the sun's disc are an open row of ``plans/RT-REALTIME-PARITY.md``. Lights with a source radius have soft shadows through the sampled pass.

.. _guide-lighting-maps:

Shadow maps
-----------

A shadow map is a depth image drawn from the light (Williams, 1978). A point :math:`x` is in shadow if the map holds a depth nearer to the light than the point's own depth, after a bias that keeps a
surface from shadowing itself. The engine's maps serve every frame that does not trace and the casters that rays do not meet. ``docs/shadows.rst`` is the user-level page; this section covers the Vulkan pass.

``shadowlayers.plan_shadows`` makes the plan of a frame. Up to ``MAX_SHADOW_LIGHTS`` = 4 spot, directional and point lights that cast are given maps, in the order of the lamps, and a spot or point light whose range does not reach
into the view is given none. The maps are layers of a depth array of 2048 by 2048 texels by default (``DEFAULT_RESOLUTION``) and of a cube array at half that size.

* A **spot light** is one perspective map fitted to its cone. A spot whose cone is too wide for one map has a cube.
* A **point light** is a cube of six 90 degree perspective faces, with near and far planes fitted to the casters' distances.
* A **directional light** is a stack of cascades fitted to the camera's view.

Cascades
~~~~~~~~

One map over the whole view puts its texels thinly where the camera is closest, which is where detail shows. Cascaded shadow maps (Dimitrov, 2007) split the view's depth range into slices and give each slice a map of the same size.
``shadowmath.cascade_splits`` is the practical split scheme, an even mix of a logarithmic and a uniform split:

.. literalinclude:: ../../OpenGLContext/passes/shadowmath.py
   :language: python
   :pyobject: cascade_splits
   :lineno-match:
   :caption: OpenGLContext/passes/shadowmath.py, cascade_splits

For 2 cascades over 0.1 to 100 m the logarithmic split puts the first slice's end at 3.2 m and the uniform split at 50.05 m, so the first slice ends at 26.6 m, their mean.
Each cascade's light-space box is the slice's corners, snapped to the map's texel grid so that the shadow does not shimmer as the camera moves (``texel_snap``). ``shadowDistance`` limits how far shadows are made and fades them over the last fifth.

The cascade count is ``shadowCascades`` where the definition names one (1 to 4, ``OPENGLCONTEXT_SHADOW_CASCADES``). Where it is 0 the frame rate moves it: one cascade, a second after the frame rate has stayed above 90 for 45 frames,
and one fewer at once when it falls below 60, with no climbing for 600 frames. On this pass the ceiling is 2 (``DEFAULT_CASCADES``), because a WebGPU device reports no video memory. Each cascade is another depth pass over the casters.
A map whose light, casters and size are those it was last drawn from is not drawn again (``ShadowMemory``).

Reading a map
~~~~~~~~~~~~~

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_shadows.slang
   :language: hlsl
   :start-at: float directional_shadow(
   :end-before: // A point light's shadow
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_shadows.slang, directional_shadow

The cascade is the first whose split is at or beyond the fragment's eye depth. The receiver is moved ``NORMAL_OFFSET`` = 0.02 world units along its normal before the lookup, and the reference depth is lowered by a bias given in shadow texels
(``shadowmath.depth_bias_terms``), so the same setting means the same slack in every map. ``pcf`` averages comparisons. Each ``SampleCmpLevelZero`` is a hardware comparison with a bilinear filter of its four texels:

* Percentage-closer filtering (Reeves et al., 1987) averages the pass-or-fail results of neighbouring texels, not the depths, so the edge becomes a soft band instead of a staircase. A directional light reads 3 by 3 taps one texel apart,
  or 5 by 5 taps two texels apart with ``shadowsSoft``. A spot reads 3 by 3 taps two texels apart. A point light's cube takes one comparison.
* Percentage-closer soft shadows (Fernando, 2005), with ``shadowsSoft`` (``OPENGLCONTEXT_SHADOWS_SOFT``), apply to spot lights. The pass first searches a 5 by 5 pattern of texels for the mean depth of what is nearer
  the light than the receiver, then sets the PCF radius from the gap between them, from 3 to 12 texels. A contact stays sharp and a distant shadow spreads. A device that cannot read a depth texture texel by texel uses a radius of 4.

Limits: the maps hold one depth for each texel, so an edge is blocky where a texel covers many pixels. The depth bias leaves thin gaps (peter-panning) and the normal offset leaves a small step, which ``docs/shadows.rst`` describes with the
remedies. A cascade reaches as far as the farthest caster unless ``shadowDistance`` limits it. Skinned casters and layer nodes cast into maps only.

Source files: ``passes/device/shadowlayers.py``, ``passes/shadowmath.py``, ``passes/shadowcascades.py``, ``shaders/slang/_lit_shadows.slang``, and for the GL pass ``passes/shadowplan.py``, ``passes/glshadows.py``, ``passes/shadowpool.py``, ``passes/shadowmap.py``, ``shaders/_shadow_inc.glsl``.
Tests: ``tests/unit/backends/webgpu/test_webgpu_shadow.py``, ``test_webgpu_shadow_arrays.py``, ``test_webgpu_shadow_reuse.py``, ``test_webgpu_shadow_only.py``, ``test_shadowcascades.py``.

Alternatives to shadow maps, and what the engine has
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 18 30 28 24

   * - Technique
     - What it gives
     - Where it breaks
     - In the engine
   * - Shadow map, PCF
     - One depth pass per map and a few taps a pixel. No ray scene needed.
     - Blocky edges, bias, a fixed softness.
     - GL and Vulkan, the default.
   * - PCSS
     - Contact-hard, distance-soft penumbrae from a blocker search.
     - A search costs taps. The width is set by a constant and not by the light's real size.
     - Spot lights, with ``shadowsSoft``. Directional lights widen the PCF only.
   * - Variance and exponential shadow maps
     - A map that can be blurred and mipmapped before the lookup, so wide soft edges are cheap (Donnelly and Lauritzen, 2006).
     - Light bleeding where occluders overlap in depth, and precision limits in 16-bit floats.
     - None.
   * - Cascades
     - Resolution that follows the camera.
     - Cost grows with each cascade. A cascade's edge can show.
     - 1 to 2 by frame rate, up to 4 pinned.
   * - Cube map for a point light
     - Six faces, one lookup.
     - Six depth passes. Half resolution here.
     - Yes, at half the size of the other maps.
   * - Ray-traced shadow
     - Hard edges with no resolution, distance or bias limit.
     - Needs a ray scene and a device with ray queries. Soft shadows need many rays.
     - Vulkan, ``shadowing.method='rays'``.

Variance shadow maps store a depth and its square, so a map can be filtered like an image, and the lookup applies Chebyshev's inequality to get an upper bound on the share lit. The cost is the extra channel
and light bleeding where the variance is large. The engine has none of these maps. Its penumbrae come from PCF and PCSS on maps and from rays.

.. _guide-lighting-ibl:

The environment: image-based lighting
-------------------------------------

The environment term of the lit pass is the integral of the equation over the hemisphere with :math:`L_i` the sky. Evaluated per pixel it would cost thousands of samples, so the
engine precomputes it into a probe of three textures per environment (``passes/device/environmentprobe.py``, ``shaders/slang/ibl.slang``) and reads each with one lookup.

The diffuse part has a closed form in the environment's own samples. For a Lambertian surface of albedo :math:`a`:

.. math::

   L_{\mathrm{diffuse}}(n) = a\,(1-m)\;\frac{1}{\pi}\int_\Omega L_i(\omega)\,(n\cdot\omega)\,d\omega

The integral depends on the normal alone, so the probe stores it for every direction. The **irradiance map** is a cube of 32 texels a side. Each texel is a sum over the hemisphere about its direction on an even grid in angle (0.025 radians,
about 15,900 samples a texel), each radiance clamped to 50 so that a panorama's sun cannot dominate. The stored value is the integral over :math:`\pi`, the units that the lit shader multiplies by the albedo. An image-based light that
carries spherical-harmonic coefficients of its own gives the same function from nine coefficients (Ramamoorthi and Hanrahan, 2001), because the cosine lobe of irradiance is smooth enough that nine suffice.

The specular part is not a function of the normal alone. The **split-sum** approximation of Karis (2013) writes it as a product of two integrals:

.. math::

   \int f_s\, L_i \,(n\cdot l)\, dl \;\approx\;
   \underbrace{\frac{\sum_k L_i(l_k)\,(n\cdot l_k)}{\sum_k (n\cdot l_k)}}_{\text{prefiltered environment}} \cdot
   \underbrace{\int f_s\,(n\cdot l)\,dl}_{F_0\,A(n\cdot v,\,r) + B(n\cdot v,\,r)}

The first factor depends on the reflection direction and the roughness. The probe's **specular map** is a cube of 128 texels a side with 5 levels, level :math:`j` filtered by the GGX lobe of roughness :math:`j/4`:

.. literalinclude:: ../../OpenGLContext/shaders/slang/ibl.slang
   :language: hlsl
   :start-at: float4 prefilter_fragment(
   :end-at: return float4(prefiltered / max(total, 1e-4), 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/ibl.slang, prefilter_fragment

The shader assumes the view equals the normal. It draws 128 half vectors from the GGX distribution (``importance_sample_ggx`` of a Hammersley sequence), weights each sample by
:math:`n\cdot l`, and reads the environment at a mip level chosen so the sample's solid angle matches a texel's, which keeps 128 samples from showing noise on a bright small source.
The second factor does not depend on the environment, so the **BRDF table** holds it once: 256 by 256 texels in :math:`(n\cdot v, \text{roughness})`, the scale :math:`A` in red and the bias :math:`B` in green (and the sheen albedo in blue).
The lit pass reads:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_shade.slang
   :language: hlsl
   :start-at: float2 ab_table;
   :end-at: reflection = radiance * ibl_weight * occlusion;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_shade.slang, the specular environment term

``env_radiance(r_world, roughness)`` reads the specular cube at the level that matches the roughness and ``ibl_weight`` is :math:`F_0 A + F_{90} B`.
The table's visibility is Schlick-GGX with :math:`k = \alpha/2` (``geometry_schlick_ggx``), a different form of Smith's term from the correlated function of the direct light.

``OPENGLCONTEXT_IBL`` (``ibl``) selects the mode: ``off`` is a flat ambient, ``analytic`` is the studio gradient of ``_frame.slang`` with Karis's polynomial fit of the table (``env_brdf_approx``) and no probe, ``full`` uses the probe,
and ``auto`` (the default) uses the probe on a hardware adapter and the ``analytic`` gradient on a software one or while the frame rate is low. The source is the scene's image-based light, else a registered panorama (``HDRBackground`` or ``OPENGLCONTEXT_ENV_HDR``), else a cube map (``OPENGLCONTEXT_ENV_CUBEMAP``), else the built-in studio. A scene
with lights of its own scales the studio's fill of a non-metal by ``iblStudioFill`` (0.15), so the shadow of a lamp stays visible. :doc:`../pbr` has the options in full.

The environment term is not shadowed by the sun's shadow map or rays. A pixel under a roof receives the full sky until an occlusion pass (``occlusion`` in the G-buffer, ambient occlusion, traced occlusion or traced global illumination) takes
some of it away: that is the job of the :doc:`reflections <reflections>` and :doc:`global-illumination <global-illumination>` chapters. Probes placed in the scene (:doc:`../probegrid`) and baked lightmaps (:doc:`../lightmaps`) replace the single global probe where they exist.

Limits: the probe is one environment for the scene, so a surface inside a building reflects the same sky unless a zone or a probe grid says otherwise. The prefilter takes the view direction as the normal, as Karis's does, so the stretching of a lobe at grazing angles is not in the map. Source files: ``passes/device/environmentprobe.py``, ``shaders/slang/ibl.slang``, ``_lit_environment.slang``, and for the GL pass ``passes/ibl.py``. Tests: ``tests/unit/backends/webgpu/test_webgpu_ibl.py``.

.. _guide-lighting-cost:

What the lit pass costs
-----------------------

The lit pass is a fragment pass. Its time follows the vector registers the stage needs, because the registers decide how many pixels a SIMD keeps in flight while the pass waits on textures, lights and
shadows (``docs/vulkan.rst``, "What the lit pass costs"). Three things set the registers and the instructions:

* The material's parts. A plain metallic-roughness shader is 6.7 thousand instructions in 108 registers, and one with every extension is 19 thousand in 244 (``docs/vulkan.rst``, 2026-12-07).
* The shadows of the lights with a ray of their own, which a pixel reads from the mask's channels: the pass traces no ray.
* The lights. Each light that reaches a pixel takes a full evaluation of the material. ``docs/vulkan.rst`` (2026-12-07) records 0.5 to 1 ms a light at 1920 by 1080 and ``plans/VULKAN-GPU-TIME.md`` (2026-12-08) about 0.3 ms for each top or picked light after the depth write was removed.

Measured on a Radeon 8060S through Mesa (``plans/VULKAN-GPU-TIME.md``, hero path, global illumination off, 3840 by 2160 from 1080p, 2026-12-08), the passes of this chapter take, in ms of GPU time:

.. list-table::
   :header-rows: 1

   * - Pass
     - ms
   * - lit pass (colour and G-buffer)
     - 6.4
   * - sampled shadows (trace and four filter steps)
     - 3.9 (the filter 0.35)
   * - light selection
     - 1.0
   * - tile lists
     - 0.04

The shadow mask is not in that table. In the crane shot of ``oglc-showcase`` it took 0.6 ms (``docs/vulkan.rst``, 2026-12-07). The ladder of the plan shows what a cheaper setting costs in the picture: four
own-ray lights in place of eight take 1.2 ms from the lit pass and change the picture by 3.3 to 3.4 mean levels, and the light of the cars' lamps and the lit windows is what changes.

The lights and the register pressure are the reasons for the structure of the chapter. Tiles bound the lights a pixel can reach. The selection bounds the lights it pays for. The mask and the sampled shadows keep the rays out of the
lit pass's registers. The prepass keeps the pass from shading a pixel twice.

Debugging
~~~~~~~~~

The frame's targets are in :ref:`frame-debug-targets`. For this chapter: ``shadow-mask``, ``sampled-shadows.filtered``, ``sampled-shadows.normals`` and ``debugtargets.light_counts``. ``PassLog.attach(context.windowsystem.device)`` lists the passes of a frame, and
``python docs/guide/examples/lighting_shadow_mask.py --lamps 12`` prints a frame's passes in order: the prepass (an ``rg16float`` pass, the normals it writes), the three light-binning dispatches (the depth of each tile, the counter, the lists), the mask, the selection, the sampled pass with its four filter steps, a pass that clears
the colour target, and the lit pass with its six extra attachments. ``scripts/gpu_pass_profile.py`` of openglcontext-raytrace-demo prints the GPU time of each pass.

.. _guide-lighting-try:

Try it
------

#. ``python docs/guide/examples/lighting_brdf.py``. Change the roughness values in ``main`` and watch ``directional_albedo`` for the energy a rough lobe loses.
#. ``python docs/guide/examples/lighting_filter.py``. Edit ``STEPS`` in the file to ``(1,)`` and compare the penumbra's error, then to ``(1, 2, 4, 8, 16)``. Set ``edge_stopping=False`` in ``filtered`` to see the edge go.
#. ``python docs/guide/examples/lighting_selection.py``. Set ``SELECT_PICKS = 1`` and ``SELECT_TOP = 0`` and watch the spread of the equal-chance estimate against the weighted one.
#. ``python docs/guide/examples/lighting_shadow_mask.py --size 128 --lamps 24``. Add ``--hardware`` on a GPU with ray queries.
#. ``oglc-forecourt`` (from ``openglcontext-raytrace-demo``): ``s`` switches ``shadowing.method='rays'``, ``e`` the emissive lights, ``b`` the 120 bulbs and ``t`` the temporal anti-aliasing that averages the sampled shadows' noise. Watch the neon strip's shadow soften when ``e`` and ``s`` are both on.
#. ``OPENGLCONTEXT_SAMPLE_LIGHTS_FROM=0 oglc-showcase`` shades every light, and ``OPENGLCONTEXT_SAMPLE_LIGHTS_FROM=24`` selects. Compare the frame and the lit pass's time with ``scripts/gpu_pass_profile.py``.
#. ``OPENGLCONTEXT_SHADOWS_SOFT=1`` and ``OPENGLCONTEXT_SHADOW_CASCADES=1``, ``2`` and ``4`` change the maps. Look at the seam where the cascade changes on a long shadow.

References
----------

* James T. Kajiya, `The rendering equation <https://www.cs.princeton.edu/courses/archive/fall14/cos526/papers/kajiya86.pdf>`_, SIGGRAPH 1986, pp. 143-150. The integral the chapter starts from.
* Bruce Walter, Stephen R. Marschner, Hongsong Li and Kenneth E. Torrance, `Microfacet Models for Refraction through Rough Surfaces <https://www.cs.cornell.edu/~srm/publications/EGSR07-btdf.html>`_, Eurographics Symposium on Rendering 2007, pp. 195-206. Defines GGX and its sampling.
* Eric Heitz, `Understanding the Masking-Shadowing Function in Microfacet-Based BRDFs <https://www.jcgt.org/published/0003/02/03/paper.pdf>`_, Journal of Computer Graphics Techniques 3(2), 2014. Why the height-correlated Smith function is the form the shader writes.
* Christophe Schlick, `An Inexpensive BRDF Model for Physically-based Rendering <https://diglib.eg.org/handle/10.2312/6905>`_, Computer Graphics Forum 13(3), 1994, pp. 233-246. The Fresnel approximation.
* Brian Karis, `Real Shading in Unreal Engine 4 <https://blog.selfshadow.com/publications/s2013-shading-course/>`_, SIGGRAPH 2013 course "Physically Based Shading in Theory and Practice". The split-sum approximation of the probe.
* Ravi Ramamoorthi and Pat Hanrahan, `An Efficient Representation for Irradiance Environment Maps <https://cseweb.ucsd.edu/~ravir/papers/envmap/index.html>`_, SIGGRAPH 2001, pp. 497-500. Nine spherical-harmonic coefficients for diffuse environment light.
* Ola Olsson, Markus Billeter and Ulf Assarsson, `Clustered Deferred and Forward Shading <https://research.chalmers.se/en/publication/161725>`_, High Performance Graphics 2012, pp. 87-96. Tiles with a depth split, the next step beyond the engine's tile lists.
* Alejandro Conty Estevez and Christopher Kulla, `Importance Sampling of Many Lights with Adaptive Tree Splitting <https://fpsunflower.github.io/ckulla/data/many-lights-hpg2018.pdf>`_, Proceedings of the ACM on Computer Graphics and Interactive Techniques 1(2), 2018. A light hierarchy for choosing among many lights.
* Matt Pharr, Wenzel Jakob and Greg Humphreys, `Physically Based Rendering: From Theory to Implementation <https://pbr-book.org/4ed/Light_Sources/Light_Sampling>`_, 4th edition, 2023, section 12.6. Uniform, power and BVH light sampling in a textbook setting.
* Justin Talbot, David Cline and Parris Egbert, `Importance Resampling for Global Illumination <https://diglib.eg.org/handle/10.2312/EGWR.EGSR05.139-146>`_, Eurographics Symposium on Rendering 2005, pp. 139-146. The resampling ReSTIR builds on.
* Benedikt Bitterli, Chris Wyman, Matt Pharr, Peter Shirley, Aaron Lefohn and Wojciech Jarosz, `Spatiotemporal reservoir resampling for real-time ray tracing with dynamic direct lighting <https://cs.dartmouth.edu/~wjarosz/publications/bitterli20spatiotemporal.html>`_, ACM Transactions on Graphics 39(4), SIGGRAPH 2020. Reservoir reuse over space and time, which the engine does not have.
* M. T. Chao, A general purpose unequal probability sampling plan, Biometrika, 1982, pp. 653-656. The sequential sampling with chances proportional to size that the selection's reservoirs follow.
* Eric Heitz, Stephen Hill and Morgan McGuire, `Combining Analytic Direct Illumination and Stochastic Shadows <https://research.nvidia.com/publication/2018-05_Combining-Analytic-Direct>`_, I3D 2018. The ratio estimator that separates an analytic unshadowed term from a stochastic visibility.
* Holger Dammertz, Daniel Sewtz, Johannes Hanika and Hendrik P. A. Lensch, `Edge-Avoiding A-Trous Wavelet Transform for fast Global Illumination Filtering <https://www.uni-ulm.de/fileadmin/website_uni_ulm/iui.inst.100/institut/Papers/atrousGIfilter.pdf>`_, High Performance Graphics 2010, pp. 67-75. The filter of the sampled shadows.
* Christoph Schied et al., `Spatiotemporal Variance-Guided Filtering <https://research.nvidia.com/labs/rtr/publication/schied2017spatiotemporal>`_, High Performance Graphics 2017, DOI 10.1145/3105762.3105770. An à-trous filter guided by a variance estimate, where the engine's filter is guided by its chance amplitude.
* Lance Williams, `Casting curved shadows on curved surfaces <https://history.siggraph.org/?p=120268>`_, Computer Graphics 12(3), SIGGRAPH 1978, pp. 270-274. The shadow map.
* William T. Reeves, David H. Salesin and Robert L. Cook, `Rendering antialiased shadows with depth maps <https://doi.org/10.1145/37402.37435>`_, SIGGRAPH 1987, pp. 283-291. Percentage-closer filtering.
* Randima Fernando, `Percentage-closer soft shadows <https://developer.download.nvidia.com/shaderlibrary/docs/shadow_PCSS.pdf>`_, SIGGRAPH 2005 Sketches. The blocker search and variable kernel.
* William Donnelly and Andrew Lauritzen, `Variance Shadow Maps <https://doi.org/10.1145/1111411.1111440>`_, Symposium on Interactive 3D Graphics and Games 2006, pp. 161-165. Filterable shadow maps and their light bleeding.
* Rouslan Dimitrov, `Cascaded Shadow Maps <https://developer.download.nvidia.com/SDK/10/opengl/src/cascaded_shadow_maps/doc/cascaded_shadow_maps.pdf>`_, NVIDIA white paper, 2007. Splits and fitting of the slices.
