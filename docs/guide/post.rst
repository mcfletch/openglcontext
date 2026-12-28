.. _guide-post:

Post-processing and display
===========================

.. rst-class:: introduction

The last passes of a frame turn the lit picture into the pixels a display shows. The colour passes draw linear radiance into a
16-bit float target. The bloom blurs the bright pixels into a glow. The composite adds the glow, applies a tone curve that
takes radiance above 1 into the range 0 to 1, and encodes the result to sRGB. The overlay draws the HUD over the finished colour, and the window
system copies the colour into the swapchain.

.. figure:: ../images/frame/hero.jpg
   :alt: The finished frame of the showcase hero view.

   ``hero.jpg``: the finished frame of the showcase hero, the view every figure of this chapter is read from.

.. contents:: In this chapter
   :local:
   :depth: 1

.. _guide-post-hdr:

The HDR frame
-------------

A lit surface returns radiance, the light that leaves it toward the eye (:doc:`lighting <lighting>`). Nothing limits that value to 1. A white
Lambert surface under a directional light of intensity :math:`I` returns :math:`I/\pi`, a light of intensity 10 gives it 3.2, and the emissive box of
:ref:`the example below <guide-post-bloom-example>` has 30 in red. A display shows 0 to 1. Something has to take the radiance to that range, and the passes
before it must not lose the values above 1.

An 8-bit target loses them. ``RGBA8_UNORM`` holds 256 levels from 0 to 1 and clamps the rest, so a sum of two bright
surfaces, a blur of a lamp and a fog that mixes toward a bright sky would all be taken at 1 before they were added. The engine therefore draws the
frame into ``RGBA16_FLOAT`` when a later pass needs the radiance:

.. literalinclude:: ../../OpenGLContext/passes/device/drawpipelines.py
   :language: python
   :start-at: #: The linear HDR format
   :end-at: HDR_FORMAT = TextureFormat.RGBA16_FLOAT
   :lineno-match:
   :caption: OpenGLContext/passes/device/drawpipelines.py, the HDR format

A 16-bit float has 1 sign bit, 5 exponent bits and 10 mantissa bits. It holds values up to 65504 with a relative step of
:math:`2^{-10}`, about 0.1 per cent, at every magnitude. An 8-bit linear value has a step of 1/255 at every magnitude, which is 39 per cent of
the value at 0.01. The cost is memory and bandwidth: at 3840 by 2160 an RGBA16F target is 66.4 MB and an RGBA8 target 33.2 MB (8 and 4 bytes a texel).
The hero frame draws at 1920 by 1080 and upscales, so its scene target is 16.6 MB and the history it resolves into is 66.4 MB (:doc:`temporal <temporal>`).

Why linear light
~~~~~~~~~~~~~~~~

The quantities of lighting add in linear radiance: two lights give the sum of their radiance, and a surface half covered by a lamp
averages the lamp's radiance with its surroundings. A blur is such an average. Taking the average of encoded values gives a different answer. The mean of black and white
in linear light is 0.5, which sRGB encodes as the 8-bit code 188. The mean of the codes 0 and 255 is 0.5 on the codes, which decodes to a linear value of
0.214. A glow computed on encoded values is too dark where a bright source meets a dark surface. The example
(``post_tone_curves.blend_of_black_and_white``) computes both numbers.

When the frame is HDR
~~~~~~~~~~~~~~~~~~~~~

The colour passes draw into the window's 8-bit colour target unless a later pass reads radiance. ``_prepare_part`` decides:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :start-at: request.capture_hdr or glow or resolved_at
   :end-at: target_size = window if resolved_at is None else resolved_at
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass._prepare_part

The flag is stored as ``planned.bloom`` and means "linear HDR", whatever caused it. The causes are the ``bloom`` option (``glow``), a capture of an environment
probe, a temporal resolve (``resolved_at``), the screen-space passes, the volumetric fog and traced water. A frame with none of them skips this chapter's
composite. The lit shader applies exposure, the tone curve and the sRGB encoding itself and writes display values straight into the window's colour target.
A frame with any of them writes linear radiance, and ``encode_bloom`` ends the frame with a composite that does the same arithmetic once, for
the whole picture. Where the flag is on and the ``bloom`` option is off, the composite adds no glow (``planned.glow`` is False).

The two paths give the same pixels. ``finish`` in ``shaders/slang/_lit_colour.slang`` returns the colour untouched in an HDR frame, and applies
the curve and the encoding in any other. Colours that the scene gives as displayed (an unlit material, a background gradient, a line) are written as the
colour the composite turns back into that display value (``untoned``, using ``untone_curve`` in ``_display.slang``), so they look the same
with the composite as without it. Tests: ``tests/unit/passes/test_hdr_frame_layers.py`` checks that inversion for every curve and colour space, and
``tests/unit/backends/webgpu/test_webgpu_pass.py`` (``test_a_sky_is_the_same_colour_with_bloom_on_as_off``) holds a bloomed sky to within 2 of 255 of the plain one.

.. figure:: ../images/frame/scene.jpg
   :alt: The HDR colour the hero frame was drawn into, before the screen-space passes.

   ``scene``: the HDR colour the frame was drawn into, lit and jittered, before the screen-space passes. It is shown through the debug picture's own
   curve, :math:`x/(1+x)`, since radiance above 1 has no other display. The target is readable with ``OPENGLCONTEXT_DEBUG_TARGETS=1`` for a frame
   drawn into the temporal resolve's target.

.. _guide-post-bloom:

Bloom
-----

Light from a very bright source does not stay inside the pixels the source covers. In a camera the lens scatters some of it, and in an eye the cornea and
lens do the same. The result is a halo whose brightness falls with distance from the source. The halo is the source's image convolved with a point spread function that
is narrow, bright at the centre and long-tailed (Spencer et al., 1995). A display cannot show a lamp 30 times brighter than white, but it can show the halo, and the
halo tells the viewer that the lamp is bright.

The engine's bloom is a cheap model of that halo. The scene's bright pixels are isolated, blurred and added back before the tone curve:

.. math::

   \mathrm{out} = T\bigl(L + s\,(G * B(L))\bigr)

:math:`L` is the HDR scene, :math:`B` the bright pass, :math:`G` the blur kernel, :math:`*` a convolution, :math:`s` the strength and :math:`T` the tone curve and encoding. The sum
happens before :math:`T` so the glow adds light, and the curve decides what that light looks like. ``BloomPass.THRESHOLD`` (1.0), ``BloomPass.STRENGTH`` (0.6) and
``BloomPass.BLUR_ITERATIONS`` (5) in ``passes/bloom.py`` set the three numbers. The device pass reads the same class attributes the GL pass does.

The passes
~~~~~~~~~~

The data flow of ``encode_bloom`` is four passes for a glow target of 160 texels or more each way:

#. ``bright_fragment`` reads the HDR image and writes ``bright``, a half-size target (``width // 2`` by ``height // 2``) of the output.
#. ``blur_fragment`` reads ``bright`` along x and writes ``ping[0]``.
#. ``blur_fragment`` reads ``ping[0]`` along y and writes ``ping[1]``.
#. ``composite_fragment`` reads the image and ``ping[1]`` and writes the window's colour target.

``bright`` is ``ping[0]`` on a device with no compute resolve, and the blurs then write ``ping[1]`` and ``ping[0]``. On a Vulkan device it is a texture of its own with storage usage, and a frame resolved over time
(``quality.temporalAA``) has the resolve's compute pass write it, which leaves three passes (:ref:`vulkan-post-passes`).

All of them are full-screen triangles from ``screen_vertex`` in ``shaders/slang/bloom.slang``, with a ``Post`` uniform block of 48 bytes plus the blur's rows of taps. The block is one buffer
written once a frame with a dynamic offset for each pass. The half-size targets and the HDR scene target are the ``_Bloom`` object:

.. literalinclude:: ../../OpenGLContext/passes/device/bloomstage.py
   :language: python
   :pyobject: _Bloom
   :lineno-match:
   :caption: OpenGLContext/passes/device/bloomstage.py, _Bloom

The bright pass takes the colour's luminance :math:`l = 0.2126\,r + 0.7152\,g + 0.0722\,b` (the Rec. 709 weights of linear light) and keeps a share of the colour that rises
from 0 at the threshold :math:`t` to 1 at :math:`2t`:

.. literalinclude:: ../../OpenGLContext/shaders/slang/bloom.slang
   :language: hlsl
   :start-at: float4 bright_fragment(Screen input)
   :end-at: return float4(c * k, 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/bloom.slang, bright_fragment

.. math::

   k = \mathrm{clamp}\!\left(\frac{l - t}{\max(t, 10^{-3})},\,0,\,1\right)

At :math:`t = 1`, a grey of 0.9 contributes nothing, 1.5 contributes half of itself and 2 or more contributes all of itself. The ramp is a soft knee: a hard cut at the
threshold would make a glow that switches on at one pixel value. The target is half the size, and the bright pass reads the full-size image with a linear filter. A half-size
texel centre lies at the corner of four full-size texels, where a linear read is their mean (for an even size). The threshold therefore applies to a 2 by 2 average, which keeps a single hot pixel from
carrying the glow. ``post_blur.half_size`` and ``post_blur.bright_pass`` are the two steps in NumPy.

The blur: five applications are one kernel
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The blur the engine defines is a nine-tap Gaussian along one axis (``bloomkernel.WEIGHTS``, centre 0.227027 then 0.194594, 0.121621, 0.054054 and 0.016216 for each side). Applied along
x and then y it is a separable 2D blur with a standard deviation of 1.689 texels. One application is too narrow for a halo. The GL pass applies it ``BLUR_ITERATIONS`` = 5 times along each axis, ten draws of nine taps.

A convolution is linear, and convolutions associate. Five applications of a kernel :math:`g` equal one convolution with :math:`g * g * g * g * g`. Variances add under convolution,
so the result has :math:`\sigma^2 = 5\sigma_1^2`, a standard deviation of :math:`\sqrt{5} \times 1.689 = 3.778` texels, and a reach of 4 texels for each application, 20 in all.
``bloomkernel.kernel(5)`` builds that kernel with ``np.convolve`` and ``bloomkernel.taps(5)`` turns it into the reads of one pass:

.. literalinclude:: ../../OpenGLContext/passes/bloomkernel.py
   :language: python
   :pyobject: taps
   :lineno-match:
   :caption: OpenGLContext/passes/bloomkernel.py, taps

A texture unit's linear filter reads two neighbouring texels and returns their weighted mean. Two neighbouring taps of the kernel, texels :math:`n` and :math:`n+1` with
weights :math:`w_n` and :math:`w_{n+1}`, are one read at

.. math::

   o = \frac{n\,w_n + (n+1)\,w_{n+1}}{w_n + w_{n+1}}, \qquad w = w_n + w_{n+1}

because a read at :math:`n + f` returns :math:`(1-f)\,T_n + f\,T_{n+1}`, and :math:`f = w_{n+1}/w` makes that :math:`(w_n T_n + w_{n+1} T_{n+1})/w` (Rakos, 2010). The 20 side taps of the kernel become
10 reads on each side, and with the centre a pass reads 11 rows and makes 21 texture fetches. The chain of five applications fetches 45 texels a pixel along one axis in five passes. The
shader's loop is short:

.. literalinclude:: ../../OpenGLContext/shaders/slang/bloom.slang
   :language: hlsl
   :start-at: float4 blur_fragment(Screen input)
   :end-at: return float4(c, 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/bloom.slang, blur_fragment

The example applies the blur itself, with no help from the module, and compares:

.. literalinclude:: examples/post_blur.py
   :language: python
   :caption: docs/guide/examples/post_blur.py
   :pyobject: report

Run it with ``python docs/guide/examples/post_blur.py``. On the run recorded for this page (NumPy, 2026-12-08) the kernel reaches 20 texels, its weights sum to 0.999985, and
the standard deviation is 1.689 texels for one application and 3.778 for five. Away from the target's edge, five chained applications differ from the wide kernel by 1.4e-17 and from the
11 linearly filtered rows by 9.7e-9. Within 20 texels of the edge they differ by 0.09 on a pulse of 3, because each application clamps its reads to the edge texel and one wide pass clamps once.

``bloomkernel.blur_plan`` therefore chooses by size. A glow target of 160 texels or more each way takes two passes of five applications each. A smaller target takes ten passes of one application. At 160
texels the edge zone is 20 texels on each side, an eighth of the width. ``tests/unit/passes/test_bloom_kernel.py`` holds the match of the one pass to the chain of five to 1e-4.

The composite
~~~~~~~~~~~~~

.. literalinclude:: ../../OpenGLContext/shaders/slang/bloom.slang
   :language: hlsl
   :start-at: float4 composite_fragment(Screen input)
   :end-at: return float4(result, 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/bloom.slang, composite_fragment

``post.settings.y`` is the strength (0 where the frame has no glow), ``z`` the code of the tone curve and ``w`` 1 where the frame is encoded to sRGB. The next section covers the last
two. The image is read at the window's size with a linear filter, the glow at half size with its coordinates clamped to the glow's own texel centres. The glow is twice as coarse as the image, and the linear filter interpolates between its texels.

The Python that records the passes is short:

.. literalinclude:: ../../OpenGLContext/passes/device/bloomstage.py
   :language: python
   :start-at: composite = self.post_pipeline(device, 'composite'
   :end-at: chain.glow = glow if planned.glow else None
   :lineno-match:
   :caption: OpenGLContext/passes/device/bloomstage.py, DeviceBloom.encode_bloom

``chain.glow`` is what the debug target ``bloom.glow`` reads. In a frame with no glow it is None and the target is absent.

.. figure:: ../images/frame/bloom.glow.jpg
   :alt: The glow of the hero frame at half size.

   ``bloom.glow``: the bright part of the frame blurred at half the output size, after the second blur. It is linear radiance, shown through the debug picture's curve. Look at the
   lamps and the lit windows, which the bright pass keeps, and at the way a bright pixel's colour spreads over some 40 output pixels.

.. figure:: ../images/frame/output.jpg
   :alt: The hero frame as shown, with the glow, the tone curve and the overlay.

   ``output``: the frame as shown, tone mapped, with the glow, the overlay and the window's encoding. It is the window's colour target and what ``readFrame`` returns.

.. figure:: ../images/frame/compare-bloom.jpg
   :alt: The showcase hero with bloom off and with bloom on.

   ``compare-bloom``: ``bloom`` off, ``bloom`` on. Look at the glow around the lamps and the lit windows, and at highlights that clipped to white with the bloom off.

.. figure:: ../images/frame/compare-bloom-crop.jpg
   :alt: A crop, enlarged twice, of the two bloom pictures.

   A crop, enlarged twice, of the same two pictures.

.. figure:: ../images/frame/compare-bloom-diff.jpg
   :alt: The amplified difference between the bloom-off and bloom-on pictures.

   The difference of the two pictures, amplified. The difference is zero away from bright surfaces.

.. _guide-post-bloom-example:

Try the engine's bloom
~~~~~~~~~~~~~~~~~~~~~~

``post_bloom.py`` draws a dark floor and an emissive box (colour (1, 0.8, 0.5) times ``emissiveStrength`` 30) with ``bloom`` off and on, and reads back ``output`` and ``bloom.glow``:

.. literalinclude:: examples/post_bloom.py
   :language: python
   :caption: docs/guide/examples/post_bloom.py
   :pyobject: drawn

Run it with ``python docs/guide/examples/post_bloom.py --size 64`` (add ``--gpu`` for a graphics card). At 64 by 64 on the CPU rasteriser the box covers 12 by 12 pixels, the glow target is 32 by 32 with a peak of 9.6 in red, and
the red channel of ``output`` on the row through the box's centre is 242 at 8 columns from the box's edge, 100 at 18 columns and 3 at the border of the view (CPU rasteriser, 2026-12-08).
With ``bloom`` off no pixel outside the box is above 8 of 255. With it on, 66 per cent are. The target is under 160 texels, so the blur takes ten passes of one application, and a kernel that reaches 20 texels on a target of 32 reaches across the view.
``frame_passes`` lists the passes of the frame: the colour pass, ``bloom:bright_fragment``, ten ``bloom:blur_fragment`` and ``bloom:composite_fragment``. ``tests/unit/tooling/test_guide_post.py`` holds these numbers.

Cost
~~~~

Measured on the Radeon 8060S through Mesa (``plans/VULKAN-GPU-TIME.md``, hero path, global illumination off, 3840 by 2160 from 1080p, 2026-12-08), the bright pass takes 0.34 ms, the two blurs 0.28 ms and the
composite 0.26 ms. That is 0.88 ms of the 30.2 ms the frame's passes take, 2.9 per cent. The two-pass blur took the blur from 0.62 to 0.28 ms and the frame from 41 passes to 33. Making the glow from the
1080p picture the frame is drawn at, in place of the 4K picture it is upscaled to, takes the bright pass from 0.34 to 0.11 ms and adds 0.1 ms to the composite, so the passes' total is 30.4 and 30.0 ms against 30.3 for the picture as it is drawn, and the plan leaves it as it was.

.. _guide-post-tone:

Exposure and tone mapping
-------------------------

A display shows radiance in 0 to 1. A tone curve :math:`T` maps the unbounded radiance :math:`x` into that range. Three properties are wanted of it. It maps 0 to 0. It never maps a brighter value
below a dimmer one. It compresses the highlights, so that a surface at 4 and one at 16 are different on the display without either clipping. The simplest curve is the identity followed by a clip, which keeps nothing above 1.

Exposure is a multiplier before the curve, :math:`T(e\,x)`, and sets which radiance lands in the curve's mid-range. A change of one stop is a factor of 2. The camera's equivalent is the
aperture, shutter time and sensitivity. A scene lit by the sun and a room lit by a lamp differ in illuminance by a factor of 1000 or more, which is 10 stops, and need exposures that differ by as much.

What the engine has
~~~~~~~~~~~~~~~~~~~

``passes/tonemapping.py`` holds the choice and the NumPy form of each curve. Three ``ContextDefinition`` fields set it (:ref:`tone-mapping` in the PBR page has the table of environment variables and defaults):

``toneMapping``
   ``auto``, ``none``, ``aces_narkowicz``, ``aces_hill``, ``aces_hill_exposure_boost`` or ``khr_pbr_neutral``. ``auto`` is ``none`` for a scene read from a VRML97 or X3D document, as X_ITE draws one, and ``aces_narkowicz`` for every other scene.

``exposure``
   A number of 0 or more, default 1.0, that multiplies the colour before the curve. A glTF scene whose lights are in absolute units has a metered exposure that this multiplies (``context.gltf_exposure``).

``colorSpace``
   ``auto``, ``srgb``, ``linear_when_physical_material`` (what ``auto`` gives) or ``linear``. It says whether the frame is encoded to sRGB.

``encode_bloom`` receives the choice as two numbers:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :start-at: planned.tone = tonemapping.operator_code(shown.operator)
   :end-at: planned.linear = tonemapping.color_space_code(shown.color_space) != 0
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass._prepare_part

``planned.tone`` is the index of the curve in ``tonemapping.OPERATORS`` (0 to 4, the order of the shader's codes) and ``planned.linear`` is True for ``linear_when_physical_material`` and ``linear``. In
``encode_bloom`` they become ``post.settings.z`` and ``w``. ``w`` of 1 makes the composite end in ``srgb_encode``. ``w`` of 0 writes the curve's output clamped to 0 to 1 as it is, for a scene authored in sRGB
(``colorSpace='srgb'``), whose lit colours are display values already. Exposure is not in the composite. The lit shaders multiply by ``frame.display.x`` where they sum the lights, and the sky draw multiplies by it (``panorama_tail``), so
what reaches the composite is already exposed.

The curves are the published fits:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_display.slang
   :language: hlsl
   :start-at: float3 tone_curve(float3 x, int code) {
   :end-at: return x;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_display.slang, tone_curve

Narkowicz's fit of the ACES filmic curve is applied to each channel:

.. math::

   T(x) = \mathrm{clamp}\!\left(\frac{x\,(2.51\,x + 0.03)}{x\,(2.43\,x + 0.59) + 0.14},\,0,\,1\right)

Hill's fit multiplies the colour by a 3 by 3 matrix into the ACES working space, applies a rational curve to each channel there, and multiplies by the inverse matrix, so the channels mix and a saturated highlight
desaturates toward white. ``aces_hill_exposure_boost`` divides the colour by 0.6 first. The Khronos PBR Neutral curve passes colours below 0.76 through with an offset of at most 0.04 taken off, so a base colour reads
as authored, and compresses what is brighter with a shoulder that approaches 1 and a desaturation of 0.15. Each curve has an inverse in ``tonemapping.untone`` and ``untone_curve``, which the composite's partner,
``untoned``, uses to hold displayed colours fixed across the two paths.

The example evaluates the five curves on a grey ramp and checks the three properties:

.. literalinclude:: examples/post_tone_curves.py
   :language: python
   :caption: docs/guide/examples/post_tone_curves.py
   :pyobject: highlight_levels

Run it with ``python docs/guide/examples/post_tone_curves.py``. On the run recorded for this page (NumPy, 2026-12-08) each of the five curves maps 0 to 0 and never darkens a brighter grey. The table gives the level a grey of
radiance 0.18, 1, 4 and 16 is shown at, and the number of distinct 8-bit sRGB codes that 65 greys spaced evenly in log radiance from 1 to 16 (four stops above white) get:

.. list-table::
   :header-rows: 1

   * - Curve
     - 0.18
     - 1
     - 4
     - 16
     - Levels above white
   * - ``none``
     - 0.1800
     - 1.0000
     - 1.0000
     - 1.0000
     - 1
   * - ``aces_narkowicz``
     - 0.2669
     - 0.8038
     - 0.9734
     - 1.0000
     - 24
   * - ``aces_hill``
     - 0.1056
     - 0.6191
     - 0.9090
     - 0.9899
     - 39
   * - ``aces_hill_exposure_boost``
     - 0.2131
     - 0.7634
     - 0.9522
     - 1.0000
     - 28
   * - ``khr_pbr_neutral``
     - 0.1400
     - 0.8691
     - 0.9833
     - 0.9963
     - 15

``none`` clips: every grey from 1 to 16 shows as white. Narkowicz's curve lifts mid grey from 0.18 to 0.27, which brightens the picture and gives 24 distinct codes to the highlights. Hill's curve puts mid grey at 0.106
and white at 0.62, so a scene tuned for Narkowicz's curve looks darker through it, and it keeps the most highlight steps, 39. The neutral curve leaves mid grey at 0.14 and keeps the fewest of the four curves that compress, 15. The levels measure highlight separation only. They say nothing about hue.

Linear and sRGB output
~~~~~~~~~~~~~~~~~~~~~~

The composite's result is display-referred: 0 to 1. A display's response to a code is not linear. sRGB defines the encoding

.. math::

   E(c) = \begin{cases} 12.92\,c & c \le 0.0031308 \\ 1.055\,c^{1/2.4} - 0.055 & c > 0.0031308 \end{cases}

which gives middle grey of 0.18 the code 118, and gives dark values more codes than light ones, which matches the eye. The engine's window colour target is ``RGBA8_UNORM`` and not an sRGB format
(``devicewindow.COLOR_FORMAT``), so the hardware does not encode on write. The composite does, in ``srgb_encode``. Every later reader of the target, the overlay and the readback among them, reads encoded values.
That is why the overlay's colours are authored as display values and why a capture needs no conversion.

Checking the tone mapping
~~~~~~~~~~~~~~~~~~~~~~~~~

``output`` is the composite's result with the overlay on it. To see what the curve did, draw with ``toneMapping='none'`` and compare. ``OPENGLCONTEXT_TONE_MAPPING``, ``OPENGLCONTEXT_EXPOSURE`` and ``OPENGLCONTEXT_COLOR_SPACE``
set the defaults. The tests are ``tests/unit/passes/test_tonemapping.py`` (the arithmetic and the inverses), ``tests/unit/passes/test_tone_mapping_render.py`` (a grey drawn through each curve, with bloom on and off) and
``tests/unit/passes/test_hdr_frame_layers.py``.

.. _guide-post-overlay:

The overlay and the HUD
-----------------------

The HUD layers, the developer overlay and the panels of the overlay stack (:doc:`overlay UI <../overlayui>`, :doc:`HUD <../hud>`) are 2D: coloured and textured quads in pixels, a glyph of the font atlas,
a nine-slice from a game's artwork, a disc. ``ui/draw.py`` batches them. Every widget paints through the calls of ``OverlayRenderer`` (``rect``, ``frame``, ``ninepatch``, ``disc``, ``text``, ``pushScissor``),
which gather vertices and flush them as a batch when the texture, the blend mode or the scissor rectangle changes. The GL renderer draws each batch. ``DeviceOverlayRenderer`` keeps the batching and records instead:

.. literalinclude:: ../../OpenGLContext/passes/device/overlayrenderer.py
   :language: python
   :pyobject: DeviceOverlayRenderer._record
   :lineno-match:
   :caption: OpenGLContext/passes/device/overlayrenderer.py, DeviceOverlayRenderer._record

The frame's vertices go into one buffer. One render pass over the window's colour target, with ``clear=None`` so that the colour is kept, draws each batch from its range, with the batch's texture, an alpha or an additive
blend (the focus glow is additive) and a scissor rectangle. The scissor counts from the lower left in the UI and from the top in Vulkan, hence ``height - y1``.
``overlay.slang`` is the whole program: the vertex shader divides a pixel position by the viewport and the fragment shader multiplies the vertex colour by the texel, or, for a glyph (``mask`` of 1), takes the texel's alpha as coverage.

Why it is after the composite
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The call that records it comes after the composite:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :start-at: image = shown or corrected
   :end-at: self.encode_overlay(context, frame, system.color)
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass.draw_frame

The order has three reasons, each a property of the data. The overlay's colours are display values. Drawn into the HDR image they would pass through the tone curve and change. A bright HUD
element would also feed the bloom's bright pass and glow. With ``quality.temporalAA`` on, the scene is drawn jittered at a render scale below 1 and the resolve blends it over frames, which would blur and shimmer
text; the overlay is drawn at the window's size after the resolve. The cost of the order is that the overlay blends in encoded space: an alpha of 0.5 mixes two sRGB codes, which is the blend of every
8-bit UI toolkit and the GL pass's.

``encode_overlay`` asks the context for the overlay (``renderShaderOverlay``) with the frame and the colour target set on the pass, and lets the renderer take them through ``attach``. A renderer that fails
to build leaves the frame without an overlay and the failure is logged. Parity with desktop GL (``tests/helpers/webgpu_layer_scenes.py``, 256 by 192): a HUD, a panel over a modal scrim and the same over an empty world are within
2 of 255 (``docs/renderapi.rst``, :ref:`webgpu-overlay`). That page gives 3.15 ms on GL and 3.09 ms on WebGPU for a HUD and a panel of 42 widgets at 1280 by 720 on the Radeon 8060S, without a date.
Tests: ``tests/unit/backends/webgpu/test_webgpu_overlay.py``.

.. _guide-post-pick:

The pick pass
-------------

A pointer event needs the object under the pointer. The engine draws the pickable surfaces once more into two targets and reads one texel from each under each pointer. The id target is ``R32_UINT``
(``picktargets.ID_FORMAT``), and holds a surface's place in the frame's table of paths, from 1, with 0 for nothing. The depth target is ``R32_FLOAT``, a colour target because a depth texture can be copied
only whole, with its own ``DEPTH32_FLOAT`` buffer that chooses the nearest surface. The shader's side is ``fragment_pick``:

.. literalinclude:: ../../OpenGLContext/shaders/slang/pbr_lit.slang
   :language: hlsl
   :start-at: PickOutput fragment_pick(VertexOutput input, bool front : SV_IsFrontFace) {
   :end-at: return result;
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/pbr_lit.slang, fragment_pick

The id arrives as the draw's first instance, which ``pick_draws`` sets to the draw's place in the table. A surface that cannot be picked is drawn with id 0, so that it hides what is behind it. The pass runs in a frame
only when the frame has pointer events (``planned.pick_events``) and the device can render to the depth format, after the colour passes and before the bloom. It is independent of them: its targets are
the colour target's size (``pick_targets(device, target.width, target.height)``), and the pass reads the camera's own projection with no jitter.

Reading a texel must not stall the frame. ``Targets.copy_out`` records a copy of the id and depth under each point into a staging buffer, in the frame itself, and returns a ``PickRead``:

.. literalinclude:: ../../OpenGLContext/passes/device/picktargets.py
   :language: python
   :pyobject: Targets.copy_out
   :lineno-match:
   :caption: OpenGLContext/passes/device/picktargets.py, Targets.copy_out

Window ``y`` counts from the bottom and a texture's rows from the top, so ``row_of`` converts. ``queue_picks`` keeps the batch and the camera of the frame that drew it, and ``deliver_ready_picks`` delivers the
batches the GPU has finished, oldest first, on later frames. Up to ``MAX_PICKS_IN_FLIGHT`` (4) batches are waiting before the oldest is waited for. While one is waiting, the context is asked for another frame, so an
application that draws only on change does not hold a click. ``context.flushPendingPicks()`` waits for all of them; ``docs/offscreen.rst`` describes the contract and the 30 s limit on a readback.
Tests: ``tests/unit/backends/webgpu/test_webgpu_pick.py`` compares the object and depth under each point with desktop GL.

.. _guide-post-present:

Present
-------

The window system owns the targets the frame is drawn into: a colour target of the window's size (``RGBA8_UNORM``) and a depth target. An offscreen window has nothing else. A window adds a swapchain, an image
the display shows. The frame is copied into the swapchain's image because the engine's formats and the surface's differ and because the colour target stays readable for captures and for ``output``.

``Presenter`` (``windowsystem/webgpupresent.py``) holds the copy and its decisions. ``choose_format`` takes a surface format that does not encode on write, ``RGBA8_UNORM`` first and ``BGRA8_UNORM`` next, because the frame holds display values.
A surface that offers only sRGB formats is given the first of them, and the copy decodes to linear light, since the hardware encodes what is written to it. ``choose_present_mode`` takes ``fifo`` or ``mailbox`` for a window that waits for the
refresh and ``immediate`` first for one that does not. ``fifo`` is the one mode every surface has. The copy is a full-screen triangle:

.. literalinclude:: ../../OpenGLContext/shaders/slang/present.slang
   :language: hlsl
   :start-at: float3 shown(float4 position) {
   :end-at: return float4(select(c <= float3(0.04045), low, high), 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/present.slang

The first fragment entry writes the frame's values as they are. The second takes them to linear light, the inverse of ``srgb_encode``, for an sRGB surface. ``Presenter.present`` acquires the surface's texture, draws the triangle,
submits and presents. It returns False for a surface of no size, a lost device, a window with nothing to show and a lost surface, which it configures again for the next frame; ten lost frames in a row raise.
``VulkanGLFWWindowSystem`` (``windowsystem/vulkanwindow.py``) is the GLFW window over a ``VulkanSurface``, and ``WebGPUGLFWWindowSystem.swap`` calls ``presenter.present(color)``; the draw frame ends with ``context.presentFrame()``.
Tests: ``tests/unit/backends/webgpu/test_webgpu_present.py`` (format and mode choice, the copy, resizing and losses) and ``tests/unit/backends/vulkan/test_vulkan_window.py``.

.. _guide-post-background:

The background and sky
----------------------

A frame's sky is not a post-process. It is drawn first, in the colour passes, because it fills only the pixels where nothing nearer is drawn. ``background_draws`` makes the draws of the bound Background: a gradient
mesh of sky and ground colours, a quad for each side that has an image, or an HDR panorama. They head the opaque list (``solid = sky_draws + opaque + ...``). The vertex stage puts every vertex at the far plane,
``float4(clip.x, clip.y, clip.w, clip.w)``, so the depth is 1 after division and every nearer surface wins the depth test. The panorama's fragment shader maps the view direction to an equirectangular texture:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_lit_streams.slang
   :language: hlsl
   :start-at: float4 panorama_fragment(PanoramaOutput input) : SV_Target {
   :end-at: return float4(color, 1.0);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_lit_streams.slang, panorama_fragment

The direction :math:`d` becomes :math:`u = \operatorname{atan2}(d_z, d_x)/2\pi + 0.5` and :math:`v = \arccos(d_y)/\pi`. ``object.params.x`` is the panorama's exposure times the frame's, so a sky of radiance 5000 reaches the composite
as 5000 times the exposure. In an HDR frame the shader writes that radiance, and the composite applies the curve to it with every other pixel. In any other frame (``frame.extras.w`` at most 0.5) the shader applies the curve
and the encoding itself. A view that has its own clear colour (``fill``) has no sky draws. A Background with ``transparency`` clears the target to transparent black.
Test: ``tests/unit/backends/webgpu/test_webgpu_pass.py`` (a sky is the same colour with bloom on as off).

.. _guide-post-readback:

Reading the frame back
----------------------

A capture, a test and a video encode read the window's colour target. The target has the ``COPY_SRC`` usage, and ``readFrame`` reads it:

.. literalinclude:: ../../OpenGLContext/windowsystem/devicewindow.py
   :language: python
   :pyobject: DeviceTargets.readFrame
   :lineno-match:
   :caption: OpenGLContext/windowsystem/devicewindow.py, DeviceTargets.readFrame

The result is ``(height, width, 3)`` ``uint8`` with the top row first: the encoded values, with the overlay on them. ``drawn_image`` of ``OpenGLContext.testing.scenes`` draws a frame and reads it this way. The read
is ``device.read_texture``, which copies through a staging buffer in an immediate submission and returns when the copy has finished. ``debugtargets.read`` uses it for the intermediate targets, whose float formats read as ``float32``
(``bloom.glow`` is linear radiance). It stalls the frame, which suits a capture and not a frame loop. The pick readback above is the one that does not wait.

.. _guide-post-alternatives:

Alternatives
------------

Tone curves
~~~~~~~~~~~

The engine has four curves and the identity. The others in use are:

Reinhard
   :math:`x/(1+x)` per channel (Reinhard et al., 2002, in its simplest form). It has no parameters and compresses from the first step: 0.18 goes to 0.15 and white to 0.5, so the picture is flat unless exposure is raised, and its
   highlights approach 1 slowly. The photographic operator of the paper adds a white point and local adaptation. The engine does not have it.

Hable, from Uncharted 2
   A rational function with parameters A to F and a white point of 11.2 in the post's example (Hable, 2010). Its parameters let an artist shape the toe and the shoulder, which none of the engine's curves allows. The engine does not have it.

ACES approximations
   The engine has both common fits. Narkowicz's is applied to each channel and costs a few multiplications, and ``docs/pbr.rst`` says saturated highlights keep their hue through it. Hill's mixes the channels in the ACES colour
   space, which desaturates highlights toward white, at the cost of two 3 by 3 matrices.

AgX
   A display rendering transform by Troy Sobotka, distributed as an OpenColorIO configuration with look-up tables. The engine does not have it.

Khronos PBR Neutral
   The engine has it. It is designed to leave a base colour as authored under white light and to compress highlights without hue shifts, and it is invertible, which the engine's ``untone`` uses.

Filmic look-up tables
   A 3D texture of N values on each side holds any grade a colourist makes, tone curve included, and applies it in one texture read. The engine has no look-up table stage. A table covers a fixed input range, so
   the frame is first taken into that range by a curve of its own.

Bloom
~~~~~

The engine's bloom is a threshold and a Gaussian of fixed width at half size. Others:

Dual filtering (Bjorge, 2015) and the pyramid of Jimenez (2014)
   Both downsample the image through a chain of halving targets and upsample back with a small filter, adding each level to the next. The width of the glow comes from the number of levels. Each level has a quarter of the texels of
   the one above, so the chain costs at most 4/3 of its first level. In the page's comments Jimenez describes a downsample weighted by :math:`1/(1+l)` of the luminance, which removes fireflies, and no threshold. The engine blurs one
   level with a kernel of 20 texels at half size, 40 output pixels at any resolution: 2 per cent of the width at 1920 and 1 per cent at 3840. A pyramid keeps the glow's share of the screen constant, and costs a few more passes.

Gaussian pyramid
   A Gaussian blur at each level of a pyramid, summed over the levels. It has the width of a pyramid and the kernel of the engine's blur, and costs one blur for each level. The engine has one level.

FFT convolution
   A glare shaped by a measured point spread function (Spencer et al., 1995) is a convolution with a kernel as large as the screen, which an FFT computes in :math:`O(N \log N)` for :math:`N` pixels. A kernel with structure gives
   patterns that a Gaussian cannot. It needs the frame in a complex-valued texture and several passes of transforms, which cost more than the engine's 0.88 ms. The engine does not have it.

The GL passes
~~~~~~~~~~~~~

``passes/bloom.py`` is the GL pass of the same chain with the same three constants, and only the device pass reads ``bloomkernel``. It differs in three ways. It runs ten blur draws of nine taps for each view tile, where
the device pass runs two of 21 fetches. It blurs and composites each view rectangle on its own and clamps every sample inside the rectangle, so a bright object at the edge of one view does not glow into the next; ``encode_bloom``
takes no rectangles and treats the window as one image. It draws the scene into an ``RGBA16F`` target that ``begin`` binds and writes the composite into the target that was bound before it.

Auto exposure
~~~~~~~~~~~~~

The engine's exposure is a constant the application sets, or the metered value of a glTF scene in absolute units. An eye or a camera adapts: exposure follows the scene's brightness. A common method builds a
histogram of log luminance of the HDR frame in a compute pass, with 256 bins, averages it with the darkest bin left out, and blends toward the result over time to avoid flicker (Opsenica, 2019). The exposure is then
:math:`1/(9.6\,L_{avg})` after Lagarde and de Rousiers (2014). It needs a compute pass and a one-frame delay of the result, and the engine has neither.
A histogram is less affected by a small bright light than an average of luminance is. An application can set ``exposure`` each frame from its own measurement.

Display-referred and scene-referred output
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The engine's output is display-referred SDR: 0 to 1, an sRGB encoding, a tone curve that has decided what white is. An HDR display takes a signal on an absolute scale (HDR10 fills 0 to 10000 nits) and applies its own tone mapping to
what it cannot show. A game then maps its radiance to a nit scale, with a scale factor of about 1/20 in Lottes's account, and encodes with the PQ transfer function, and the display compresses the rest (Lottes, 2016). That
needs a swapchain format and colour space of the surface (``rgba16float`` extended sRGB or ``a2b10g10r10`` HDR10) that ``choose_format`` does not look for, and a curve that preserves the channel ratios. The engine
writes SDR only.

Debugging
---------

The frame's targets are in :ref:`frame-debug-targets`. For this chapter: ``bloom.glow``, ``output`` and, with ``OPENGLCONTEXT_DEBUG_TARGETS=1`` and a temporal frame, ``scene``. ``PassLog.attach(context.windowsystem.device)`` lists the passes of
a frame. With bloom on a frame of 160 texels or more records ``bloom:bright_fragment``, two ``bloom:blur_fragment`` and ``bloom:composite_fragment``, and a smaller one ten blur passes. A frame the Vulkan device resolves over time records no ``bloom:bright_fragment``: ``taa_compute:resolve_compute`` writes it. The overlay is the last pass of the frame, and
the present copy is its own submission after it.

Try it
------

#. ``python docs/guide/examples/post_blur.py``. Call ``report(3)`` and watch the reach (12 texels) and the standard deviation (:math:`\sqrt{n}\,\sigma_1`). ``report(8)`` raises: ``bloomkernel.taps(8)`` needs 17 rows and ``MAX_ROWS`` is 16.
#. ``python docs/guide/examples/post_tone_curves.py``. Add ``exposure=4`` to ``shown`` in ``curve_table`` and read the table again.
#. ``python docs/guide/examples/post_bloom.py --size 64``, then ``--size 128`` for a target of 64 by 64, which is still under 160. Set ``EMISSIVE_STRENGTH`` to 1: the box's luminance is 0.82, under the threshold, and ``bloom.glow`` is 0 everywhere. At 1.5 the luminance is 1.23 and the glow peaks at 0.11.
#. ``oglc-gi-demo`` (from ``openglcontext-raytrace-demo``): ``b`` switches the bloom. Look at the neon strip's halo.
#. ``OPENGLCONTEXT_TONE_MAPPING=khr_pbr_neutral``, ``aces_hill`` and ``none`` on a scene with a lamp. Look at the lamp's colour at the centre of the glow.
#. ``OPENGLCONTEXT_EXPOSURE=0.25`` and ``4``. Compare ``output`` with the frame's ``scene`` target (``OPENGLCONTEXT_DEBUG_TARGETS=1``, ``quality.temporalAA='taa'``).
#. ``OPENGLCONTEXT_COLOR_SPACE=srgb`` on a glTF scene: the composite stops encoding and the picture darkens.
#. ``scripts/gpu_pass_profile.py`` of openglcontext-raytrace-demo prints the GPU time of the bright pass, the blurs and the composite, and the overlay's pass.

References
----------

* Greg Spencer, Peter Shirley, Kurt Zimmerman and Donald P. Greenberg, `Physically-Based Glare Effects for Digital Images <https://w1.graphics.cornell.edu/pubs/1995/SSZG95.pdf>`_, SIGGRAPH 95 Conference Proceedings, pp. 325-334. A measured point spread function for glare, applied by convolution.
* Erik Reinhard, Michael Stark, Peter Shirley and James Ferwerda, `Photographic Tone Reproduction for Digital Images <https://history.siggraph.org/?p=118410>`_, SIGGRAPH 2002, pp. 267-276. The simple and the photographic Reinhard operators.
* John Hable, `Filmic Tonemapping Operators <http://filmicworlds.com/blog/filmic-tonemapping-operators/>`_, Filmic Worlds, 5 May 2010. The Uncharted 2 curve with its parameters, beside Reinhard and Hejl's.
* Krzysztof Narkowicz, `ACES Filmic Tone Mapping Curve <https://knarkowicz.wordpress.com/2016/01/06/aces-filmic-tone-mapping-curve/>`_, 6 January 2016. The five-constant fit the engine uses as ``aces_narkowicz``.
* Matt Pettineo (MJP) and David Neubelt, `BakingLab, ACES.hlsl <https://github.com/TheRealMJP/BakingLab/blob/master/BakingLab/ACES.hlsl>`_, MIT licence. Stephen Hill's fit with its two matrices, which is ``aces_hill``.
* Khronos Group, `PBR Neutral Tone Mapper <https://github.com/KhronosGroup/ToneMapping/tree/main/PBR_Neutral>`_. The curve that keeps base colours as authored, with a GLSL implementation.
* Troy Sobotka, `AgX <https://github.com/sobotka/AgX>`_. The repository of the AgX display transform's OpenColorIO configuration and look-up tables.
* Daniel Rákos, `Efficient Gaussian blur with linear sampling <http://rastergrid.com/blog/2010/09/efficient-gaussian-blur-with-linear-sampling/>`_, RasterGrid, 7 September 2010. The merging of two taps into one linear read that ``bloomkernel.taps`` uses.
* Jorge Jimenez, `Next Generation Post Processing in Call of Duty: Advanced Warfare <https://www.iryoku.com/next-generation-post-processing-in-call-of-duty-advanced-warfare/>`_, SIGGRAPH 2014, "Advances in Real-Time Rendering in Games" course. A bloom made of a pyramidal filter hierarchy.
* Marius Bjørge, `Bandwidth-Efficient Rendering <https://community.arm.com/cfs-file/__key/communityserver-blogs-components-weblogfiles/00-00-00-20-66/siggraph2015_2D00_mmg_2D00_marius_2D00_slides.pdf>`_, SIGGRAPH 2015, "Moving Mobile Graphics" course. Dual filtering, a down and up filter chain, for blur and bloom.
* Bruno Opsenica, `Automatic Exposure Using a Luminance Histogram <https://bruop.github.io/exposure/>`_, 19 April 2019. A 256-bin compute histogram and a temporally blended exposure.
* Sebastien Lagarde and Charles de Rousiers, `Moving Frostbite to Physically Based Rendering <https://blog.selfshadow.com/publications/s2014-shading-course/>`_, SIGGRAPH 2014 course "Physically Based Shading in Theory and Practice". Photometric lighting units and an exposure set from camera aperture, shutter and sensitivity.
* Timothy Lottes, `VDR Follow Up: Tonemapping for HDR Signals <https://gpuopen.com/learn/vdr-follow-up-tonemapping-for-hdr-signals/>`_, AMD GPUOpen, 5 October 2016. Tone mapping for an HDR signal on an absolute scale, and a curve that keeps channel ratios.
