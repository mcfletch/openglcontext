.. _guide-temporal:

Temporal anti-aliasing and upscaling
====================================

.. rst-class:: introduction

A frame is a grid of point samples, so every edge is a staircase. The resolve at the end of the frame draws each frame with its projection moved by a
fraction of a pixel and blends it into the frames before it. The staircase converges on the coverage each pixel has. With ``quality.temporalAA='taau'`` the
same resolve also builds a larger picture: the scene is drawn at 0.25 to 1.0 of the window's width and height and the history is the window's size.

.. figure:: ../images/frame/hero.jpg
   :alt: The finished frame of the showcase hero view.

   ``hero.jpg``: the finished frame of the showcase hero, drawn at 1920 by 1080 and resolved to the window with ``quality.temporalAA='taau'``,
   ``quality.renderScale=0.5``. The figures of this chapter are cut from this frame.

.. contents:: In this chapter
   :local:
   :depth: 1

.. _guide-temporal-aliasing:

Aliasing and the sub-pixel jitter
---------------------------------

The problem
~~~~~~~~~~~

A rasteriser decides one thing per pixel and per frame: whether the surface covers the pixel's centre. The picture is the image function :math:`f(x, y)`
sampled on a grid, one value per pixel. An edge in :math:`f` has detail at every frequency, so a grid of one sample per pixel cannot hold it. The
samples that miss show as a staircase along the edge, as shimmer where a thin object crosses a pixel centre in one frame and not in the next,
and as crawling highlights on curved surfaces.

The value that belongs in the pixel is the mean of :math:`f` over the pixel's area :math:`A`:

.. math::

   c = \frac{1}{|A|} \int_A f(x, y)\, dx\, dy \;\approx\; \frac{1}{N} \sum_{n=1}^{N} f(x_n, y_n)

The sum is the estimator of a Monte Carlo integral with :math:`N` sample points inside the pixel. A rasteriser takes :math:`N = 1` at the centre.
Multisampling (MSAA) takes :math:`N` coverage points a pixel in one frame and shades once. Supersampling draws :math:`N` times the pixels.
A temporal resolve takes one point a frame and a different point each frame, so :math:`N` frames give :math:`N` points. The cost of a frame stays that of one sample a pixel.

For an edge that crosses a pixel, :math:`f` is 0 or 1 and :math:`c` is the share of the pixel on the lit side. With one sample at the centre the
picture holds the edge's position to the nearest pixel. For an edge at a uniformly distributed sub-pixel position the mean error is 0.25 pixel. With
:math:`N` random points the standard deviation of :math:`c` falls as :math:`1/\sqrt{N}`. With points spread evenly over the pixel it falls faster, because each new point lands where the earlier ones are
not.

Moving the samples
~~~~~~~~~~~~~~~~~~

The engine moves the sample of every pixel by the same offset :math:`(o_x, o_y)` each frame. The offset is in pixels of the frame being drawn, in
:math:`[-0.5, 0.5)` on each axis, positive to the right and up. It is applied to the projection matrix, in clip space, so the whole frame shifts
by the offset at every depth and under an orthographic projection as well as a perspective one. The sequence is Halton(2, 3): the :math:`n`-th
offset takes the radical inverse of :math:`n` in base 2 for :math:`x` and in base 3 for :math:`y` (Halton, 1960), minus 0.5.

.. literalinclude:: ../../OpenGLContext/passes/temporalaa.py
   :language: python
   :pyobject: halton
   :lineno-match:
   :caption: OpenGLContext/passes/temporalaa.py, halton

The radical inverse mirrors the digits of the index about the point: 1, 2, 3, 4 in base 2 give 1/2, 1/4, 3/4, 1/8. Every prefix of the sequence
covers the interval evenly, and bases 2 and 3 are coprime, so the pairs do not line up. The first 8 offsets of the engine's cycle are::

   (0.0, -0.167)  (-0.25, 0.167)  (0.25, -0.389)  (-0.375, -0.056)
   (0.125, 0.278) (-0.125, -0.278) (0.375, 0.056) (-0.438, 0.389)

The index starts at 1 because every base gives 0 for index 0, and the cycle repeats after ``phases`` frames. ``ProjectionJitter.jittered`` makes the shifted projection:

.. literalinclude:: ../../OpenGLContext/passes/temporalaa.py
   :language: python
   :pyobject: ProjectionJitter.jittered
   :lineno-match:
   :caption: OpenGLContext/passes/temporalaa.py, ProjectionJitter.jittered

The matrices are row-vector (a point is ``p @ M``), so the shift is the matrix's right-hand factor, and ``2 dx / width`` is a shift of ``dx`` pixels
in normalised device coordinates, which span 2 units across the frame. The size is the size of the frame drawn, which is the scene's size under ``taau``.

The jittered projection goes to every draw of the frame and to the passes that read it as ``plan.clip_projection``: the colour passes, the shadow mask,
the screen-space passes and the fog. The unjittered projection stays with the work that does not draw: the culling planes and the reprojection matrix of the resolve.
``DevicePass._prepare_part`` takes the jittered projection from ``DeviceTemporal.jitter`` and calls ``end()`` at once, so what is built after that point uses the camera's own.

The cycle length
~~~~~~~~~~~~~~~~

A frame at full size takes 8 offsets. A frame drawn at a fraction :math:`s` of the window's size has :math:`1/s^2` window pixels to each scene
pixel, and each of them needs a sample near it. ``phase_count`` grows the cycle with the square of the ratio, from 8 to at most 32:

.. literalinclude:: ../../OpenGLContext/passes/temporalaa.py
   :language: python
   :pyobject: phase_count
   :lineno-match:
   :caption: OpenGLContext/passes/temporalaa.py, phase_count

The rule is :math:`8/s^2`, rounded. Intel's guide for XeSS asks for a jitter sequence of at least :math:`8 (w_{out}/w_{in})^2` entries, the same rule.
The cycle is 32 at ``quality.renderScale`` 0.5, 23 at 0.588, 18 at 0.667, 12 at 0.8 and 8 at 1.0.

Accumulating the samples
~~~~~~~~~~~~~~~~~~~~~~~~

The resolve keeps the mean with an exponential average. Frame :math:`n` (counted from 0 since the last reset) enters the history :math:`h` at the weight

.. math::

   \alpha_n = \frac{1}{\min(n + 1,\, L)}, \qquad h_n = (1 - \alpha_n)\, h_{n-1} + \alpha_n\, s_n

:math:`L` is the history length: 16 (``temporalaa.HISTORY_LENGTH``), or the jitter cycle where that is longer. For :math:`n < L` the weights make :math:`h_n` the plain mean of the
frames so far. After that each frame replaces a share :math:`1/L` of the history. For independent samples of variance :math:`\sigma^2` the average
has variance :math:`\alpha\sigma^2 / (2 - \alpha)`, so :math:`L = 16` is worth 31 independent samples and :math:`L = 32` is worth 63.
The history forgets by the same factor: a change in the scene falls to a tenth of its size after :math:`\ln 0.1 / \ln(1 - 1/L)` frames, which is 36 at :math:`L = 16` and 73 at :math:`L = 32`.

.. literalinclude:: examples/temporal_jitter.py
   :language: python
   :pyobject: accumulate
   :lineno-match:
   :caption: docs/guide/examples/temporal_jitter.py, accumulate

``temporal_jitter.py`` draws a slanted edge across a 16 by 16 picture, one sample a pixel, with the engine's offsets and the weights above. It compares
the picture with each pixel's true coverage and the sum of each row with the edge's position (the values of a row sum to the position of the edge in it). Run it with
``python docs/guide/examples/temporal_jitter.py``. Output:

.. code-block:: text

                                  pixel error (of 1)     edge position error (pixels)
   one sample a pixel             0.0160                 0.254
   8 frames, 8 offsets            0.0053                 0.083
   16 frames, 16 offsets          0.0031                 0.049
   32 frames, 32 offsets          0.0015                 0.023

One sample a pixel has the 0.25 pixel error the argument gives. A cycle of 8 cuts it to a third. From 8 to 32 offsets the error falls close to
as :math:`1/N`. The tests (``tests/unit/tooling/test_guide_temporal.py``) also hold the opposite case: a cycle of one offset leaves the edge where one sample has it.

.. _guide-temporal-plan:

The frame plan
--------------

Each frame the resolve needs three decisions that involve no shader: the offset, the sizes, and whether the history still describes what is on screen.
``TemporalPlan`` (``passes/temporalaa.py``) makes them and imports no GPU code. ``begin_frame`` answers a ``FramePlan``:

.. literalinclude:: ../../OpenGLContext/passes/temporalaa.py
   :language: python
   :pyobject: TemporalPlan.begin_frame
   :lineno-match:
   :caption: OpenGLContext/passes/temporalaa.py, TemporalPlan.begin_frame

The plan keeps the last frame's state: the window size, the field of view, the layout of the views and a number that stands for the scene. The history is
dropped, and the frame index restarts at 0, when any of these changed, when the mode or the scale changed (``configure``), on the first frame, and after a frame
that did not finish (``failed``). A frame whose camera moved keeps its history and restarts only the count that ``frames_to_converge`` reads (see
:ref:`below <guide-temporal-converge>`). The ``FramePlan`` carries the frame's index, its jitter, whether the history is valid and why it was not, the size the scene is drawn at and the size
the resolve produces.

Two properties of the plan decide how the history is used under upscaling:

- ``accumulation`` is the history length: 16, or the jitter cycle where that is longer under ``taau``. An upscaling resolve has one sample in each
  scene pixel a frame. An output pixel meets each offset of the cycle once, so a history shorter than the cycle never holds them all.
- ``mip_bias`` is :math:`\log_2 s` plus the authored ``quality.textureLodBias``, which :ref:`the upscaling section <guide-temporal-upscaling>` explains.

``TemporalDriver`` (``passes/temporaldriver.py``) holds one plan for a pass. ``configure`` reads ``quality.temporalAA``, ``quality.renderScale``, ``quality.adapt='resolution'`` and
``quality.textureLodBias`` from the context definition. ``begin_draw`` plans the frame and starts the jitter, ``jitter`` moves the projection of each view, ``end_draw`` stops it, and
``resolve`` blends the frame. ``DeviceTemporal`` (``passes/device/temporalresolve.py``) wraps the driver for the device pass, makes the scene targets and records the resolve into the frame.

A frame is resolved only where the window is one view. Three cases draw the frame as it would be drawn with the option off: a window of several views or layers,
a frame with a pointer event waiting for a pick, and a device that cannot read a depth texture texel by texel (``unsupported_reason``). The pass says so once
(the notes ``temporal-views``, ``temporal-picks`` and ``temporal-device``). The history is carried over such a frame.

.. _guide-temporal-reprojection:

Reprojection
------------

The problem
~~~~~~~~~~~

The blend is only correct where the history pixel shows the same surface point as the current pixel. When the camera moves by a pixel, the point that was in
pixel :math:`(x, y)` is in :math:`(x+1, y)`, and a blend that ignores this averages two different points. The resolve finds the history of each pixel by projecting its surface point with the
frame before's camera.

Camera motion
~~~~~~~~~~~~~

A pixel of the current frame has normalised device coordinates :math:`(x, y)` and a depth :math:`z`. The point is :math:`\mathbf{p} = (x, y, z, 1)`. The previous clip position of
the same world point is

.. math::

   \mathbf{p}' = \mathbf{p}\, (V P)_{cur}^{-1}\, (V P)_{prev}, \qquad \mathrm{uv}' = \tfrac{1}{2}\left(\frac{p'_x}{p'_w},\; -\frac{p'_y}{p'_w}\right) + \tfrac{1}{2}

with the engine's row-vector matrices and the y flip between texel rows (from the top) and device coordinates (from the bottom). The product
:math:`(VP)_{cur}^{-1} (VP)_{prev}` is the ``reproject`` matrix of the resolve's uniform block, built on the CPU in double precision from the unjittered matrices. The depth is the depth
the frame wrote (``scene-depth``, 0 at the near plane and 1 at the far plane), so the history of a pixel follows from its depth and the two cameras alone.

``camera_motion_pixels`` measures how far this matrix moves five probe points (the centre and the four corners, at mid depth), in pixels. The resolve uses
the answer to narrow its colour box (:ref:`below <guide-temporal-box>`):

.. literalinclude:: ../../OpenGLContext/passes/taapass.py
   :language: python
   :pyobject: colour_box_sigmas
   :lineno-match:
   :caption: OpenGLContext/passes/taapass.py, colour_box_sigmas

The half-width of the box runs from 2 standard deviations for a still camera to 0.75 at a camera that has moved 4 pixels or more.

The nearest surface of the neighbourhood
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

At an edge, the 3 by 3 pixels around a pixel hold a near surface and a far one, and the two move differently when the camera moves. The shader finds the pixel with the smallest
depth in the 3 by 3 and reprojects that one, from its own centre with this frame's jitter taken out:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_taa.slang
   :language: hlsl
   :start-at: // How far the nearest surface of the neighbourhood moved
   :end-before: // The history clipped along
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_taa.slang, the reprojection

The foreground's motion is the one a pixel on its silhouette has to follow: if the pixel took the background's motion, the edge would pull the background's history into the object. The
depth that picks the pixel is ``scene_depth``, bound as a depth texture read texel by texel. A history position that falls outside the frame, or a point behind the previous camera
(``before.w <= 0``), gives up the history for that pixel and returns the current colour alone.

Motion of the shapes themselves
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The camera's matrices are exact only for a surface that does not move. A shape that moves between frames needs its own shift, and the
:ref:`motion pass <guide-geometry-motion>` draws it for the shapes that moved, as the shift in normalised device coordinates with alpha 1 where a draw wrote it. In the
excerpt above the resolve reads that texture at the nearest pixel: where the alpha is above 0.5 the history lies at the negative of the stored shift and the camera's
reprojection is not used. ``clip.w`` of the uniform block says whether the frame has a motion texture. Skinned figures, instanced groups, crowds and the static store's
moving runs are drawn by the motion pass with the matrices of the frame before. Impostor cards, water, glass and blended draws are not, so for those the camera alone moves
the history and the colour box does the rest.

.. figure:: ../images/frame/motion.jpg
   :alt: The motion texture of a frame with a box sliding to the right; hue is the direction of the shift, brightness its length, black is camera motion only.

   ``motion.jpg``: the motion texture of a frame in which a box slides over a floor. Hue is the direction of the shift and brightness its length, full at the longest shift of the frame. Black is a surface that only the
   camera moves, so only the shapes that moved of their own accord appear.

The history texture
~~~~~~~~~~~~~~~~~~~

The history is two ``RGBA16_FLOAT`` textures of the window's size, written in turn: one is read while the other is written (``HistoryResolve._history``). RGB is linear HDR light.
Alpha is the weight the colour has accumulated, which the upscaling path uses. The history is read through ``history_at``, a Catmull-Rom filter in five
bilinear taps. A history position is rarely on a texel centre, so the history is resampled each frame. The bilinear weights :math:`(1-f, f)` of a two-tap filter spread a value by
:math:`f(1-f)` pixel² of variance, up to 0.25 pixel², and the spread adds up over the frames a point survives. The Catmull-Rom filter has a sharper response and a smaller loss of detail for the same shift.

.. _guide-temporal-resolve:

The resolve
-----------

The problem
~~~~~~~~~~~

Reprojection is wrong in some pixels. A surface appears from behind another one (disocclusion), a shadow moves across a floor, a reflection slides in a mirror, a fire flickers. The history there is
a different colour from what the frame now shows. A blend that trusts it leaves a ghost. The history holds colour and weight and no depth or object identity,
so the resolve cannot ask what it shows. The one test it has is colour: the current frame's neighbourhood says which colours are plausible here, and a history outside that range is wrong.

.. _guide-temporal-box:

The colour box
~~~~~~~~~~~~~~

Karis (2014) clamps the history to the range of the current colours in the 3 by 3 neighbourhood. Salvi (2016) builds the box from the neighbourhood's mean plus and minus
:math:`k` standard deviations, which is tighter. The engine builds that box and moves a history that lies outside it along the line to the box's centre, so the three channels move together:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_taa.slang
   :language: hlsl
   :start-at: // The colour box of the 3 x 3 neighbourhood
   :end-at: float3 sigma = sqrt
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_taa.slang, the mean and spread of the neighbourhood

The nine colours are moved to YCoCg (``to_ycocg``), which separates luminance from chroma, so the box has a different width along each. Their first two moments give the mean ``m1`` and the
spread ``sigma``. The history is then pulled toward the mean where it lies outside:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_taa.slang
   :language: hlsl
   :start-at: // The history clipped along
   :end-at: return float4(expand(from_ycocg(blended)), kept + weights);
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_taa.slang, the clip and the blend

``taa.clip.x`` is the half-width :math:`k` of the box, which ``colour_box_sigmas(speed)`` gives (2 for a still camera and 0.75 for a fast one). ``outside`` is how many box half-widths the history is from the mean
in its worst channel. At 1 or less the history is kept. Above 1 it is put on the box's surface, and ``trust`` (:math:`1/\mathrm{outside}`) lowers the weight the history has accumulated under ``taau``, so a history that was
clipped far counts for less in the next blend. A pixel whose history is unrelated to the frame adopts the frame within a few steps.

``temporal_clamp.py`` runs the same clip on a row of pixels with a bar 8 pixels wide that moves 0.5 pixel a frame while the camera is still, which leaves the camera's reprojection with
nothing to do. The history of a pixel the bar has left still holds the bar.

.. literalinclude:: examples/temporal_clamp.py
   :language: python
   :pyobject: clip_history
   :lineno-match:
   :caption: docs/guide/examples/temporal_clamp.py, clip_history

Run it with ``python docs/guide/examples/temporal_clamp.py``. Output:

.. code-block:: text

   box half-width, camera still: 2.00 deviations; camera moving 4 pixels a frame: 0.75
   bar moving 0.5 pixel a frame, history after 40 frames, summed beyond 2 pixels of the bar:
     none    3.610
     clip    0.001
     motion  0.000
   line 0.7 pixel wide at rest, light the history holds (the line has 0.700):
     none      0.626
     clip 2.00 0.061
     clip 0.75 0.061

Without the clip the bar leaves 3.6 units of light behind it. With the clip it leaves 0.001, and a history found where the bar was (``motion``) leaves none, because the history lines up with the bar. The clip can
only be as good as the neighbourhood: within one pixel of the bar's edge the box still contains the history, so a short trail remains there, which is the trail the GL pass's header describes.

The second table is the price. A line 0.7 pixel wide is missed by the sample of some frames. When it is missed the three pixels around it are dark, the box shrinks to a point,
and the clip pulls the history there to 0. The history holds 0.061 of the line's 0.700, where the unclipped history holds 0.626. A thin wire, a distant cable or a one-pixel rail behaves the same way in the engine. The
width of the box at rest, 2 deviations, is the widest the resolve uses and does not rescue a line whose neighbourhood is flat in the frame. This is a limit of every colour-box resolve, and the
alternatives section lists what the other methods do about it.

Compressed colour
~~~~~~~~~~~~~~~~~

The resolve blends colours after a compression by their luminance:

.. literalinclude:: ../../OpenGLContext/shaders/slang/_taa.slang
   :language: hlsl
   :start-at: static const float3 LUMINANCE_WEIGHTS
   :end-before: float3 to_ycocg
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_taa.slang, compress and expand

The scene is linear HDR, and a highlight can be 1000 times the colour beside it. A plain average of a grey pixel of value 1000 with one of value 1 is 500.5, which dominates the
frames after it, and after the tone curve it is as bright as the highlight. Compressed (``c / (1 + L)``), the two are 0.999 and 0.5, their mean 0.75, and the expanded result is 3.0. A single
very bright sample cannot outweigh the frames before it. The history texture holds the expanded, linear value, so the bloom and the tone curve that follow the resolve read light.

The weight of the frame
~~~~~~~~~~~~~~~~~~~~~~~

When the frame is the window's size (``taa``) the pixel's own sample is used, and the history blends with the weight :math:`\alpha_n` of the first section:
``lerp(h, current, taa.jitter.w)``. That weight is ``1 / min(frame.index + 1, history_length)`` and is computed on the CPU by ``resolve_settings``:

.. literalinclude:: ../../OpenGLContext/passes/device/temporalresolve.py
   :language: python
   :pyobject: resolve_settings
   :lineno-match:
   :caption: OpenGLContext/passes/device/temporalresolve.py, resolve_settings

The four vectors of the block (``ResolveSettings``) are:

.. list-table::
   :header-rows: 1
   :widths: 14 86

   * - Word
     - Contents
   * - ``reproject``
     - The unjittered current clip position to the previous frame's, for this camera. The identity where the history is unusable.
   * - ``jitter``
     - ``xy``: this frame's jitter in normalised device coordinates, ``2 offset / scene size``. ``z``: 1 where the history is usable. ``w``: the frame's weight :math:`\alpha_n`.
   * - ``texel``
     - ``xy``: one output texel in texture coordinates. ``zw``: one scene texel. The shader decides it is upscaling where the two differ.
   * - ``clip``
     - ``x``: the colour box's half-width in deviations, from the camera's speed. ``y``: :math:`1/(2\sigma^2)` of the gather's Gaussian, in scene pixels. ``z``: the cap on the weight a history keeps. ``w``: 1 where a motion texture is read.

The history is unusable (``jitter.z`` is 0) where the plan says it was reset, where the history textures were made new for this frame, and where no frame before is held. Then the shader returns
the current colour, with ``fresh_alpha`` as its alpha, and does not read the history.

.. figure:: ../images/frame/scene.jpg
   :alt: The scene target of the hero frame at the scene's size, before the screen-space passes and the resolve; edges are staircases.

   ``scene.jpg``: the frame as the colour passes drew it, at the scene's size (``OPENGLCONTEXT_DEBUG_TARGETS=1``). Edges show the staircase of one jittered sample a pixel.

.. figure:: ../images/frame/temporal.history.jpg
   :alt: The resolved hero frame at the output size.

   ``temporal.history.jpg``: the resolved frame at the output size, which the next frame is blended into. Compare the edges of the roofs and the foliage with ``scene.jpg``.

.. _guide-temporal-upscaling:

Temporal upscaling
------------------

The problem
~~~~~~~~~~~

A frame at 3840 by 2160 has 8.3 million pixels. Most of the cost of a pixel (the material and the lights, the rays, the screen-space passes) is paid for each pixel drawn, so a smaller frame is cheaper
in proportion to its pixels. A frame at half the width and height has a quarter of them. Stretching it to the window with a bilinear filter gives a soft picture. A temporal resolve can do better,
because it has seen many jittered samples of each pixel's neighbourhood and can place them where they fell.

Two sizes
~~~~~~~~~

``quality.temporalAA='taau'`` with ``quality.renderScale`` (0.25 to 1.0, default 1.0) draws the scene at ``quality.renderScale`` of the window's width and height, rounded to whole pixels (``scaled_size``), and resolves to the window's size.
The two sizes are:

.. list-table::
   :header-rows: 1
   :widths: 30 35 35

   * - What
     - Size
     - Debug target
   * - Colour and depth passes, prepass, G-buffer, motion, ray passes, screen-space passes
     - the internal size (scene)
     - ``scene``, ``scene-depth``, ``motion``
   * - The resolve's result, the history, the bloom's composite, the overlay
     - the output size (window)
     - ``temporal.history``, ``output``

The history is the output size because a resolve accumulates samples onto a grid, and the grid has to be as fine as the picture wanted. The scene's samples are one a scene pixel a frame, each
at its own sub-pixel offset. Accumulated in an internal-size history, they would all land in the same texel and average to its box filter, and the detail the offsets carry would be lost. Accumulated in an
output-size history, each sample lands near one output pixel and 32 frames of offsets fill it in. Geometry is drawn at the internal size because that is where the cost of a frame is.

``temporal_upscale.py`` draws a tiny scene at 64 by 64 with ``quality.renderScale=0.5`` and reads both targets back:

.. literalinclude:: examples/temporal_upscale.py
   :language: python
   :pyobject: draw
   :lineno-match:
   :caption: docs/guide/examples/temporal_upscale.py, draw

Run it with ``python docs/guide/examples/temporal_upscale.py`` (``--hardware`` for the GPU, ``--size 256 256`` for a larger window, ``--scale 0.667`` for another scale). Output on lavapipe (2026-12-08):

.. code-block:: text

   window 64x64, scene target 32x32, history 64x64
   frames drawn: 32; frames still wanted after the first: 31
   jitter cycle 32 offsets, history of 32 frames, texture mip bias -1.00
   targets: scene, scene-depth, temporal.history, output

The scene is 32 by 32, the history 64 by 64, and the context asked for 31 more frames after the first and none after the 32nd.

The gather
~~~~~~~~~~

An output pixel has no scene pixel under it, only samples near it. A scene sample of pixel :math:`p` was taken at the pixel's centre moved by the frame's jitter :math:`j`. Its distance
:math:`d_i` to the output pixel's centre is measured from there. The resolve weights the 16 nearest samples (4 by 4 scene pixels) by a Gaussian:

.. math::

   w_i = e^{-d_i^2 / (2\sigma^2)}, \qquad c = \frac{\sum_i w_i\, \mathrm{compress}(s_i)}{\sum_i w_i}, \qquad W = \sum_i w_i, \qquad \sigma = 0.24\, s

:math:`d_i` and :math:`\sigma` are in scene pixels, and :math:`s` is the scale, so the kernel is 0.24 window pixels wide whatever the scale (``KERNEL_SIGMA``, ``kernel_sigma``). A narrow kernel gives a sharp edge and
needs more frames to fill. A wide one fills sooner and blurs.

.. literalinclude:: ../../OpenGLContext/shaders/slang/_taa.slang
   :language: hlsl
   :start-at: Gathered gather(int2 base
   :end-before: // The history's value at the output pixel
   :lineno-match:
   :caption: OpenGLContext/shaders/slang/_taa.slang, gather

The colour is the weighted mean taken with weights relative to the nearest sample's, so that a pixel with no sample near it still gets the nearest sample's colour rather than a quotient of two numbers too small
to hold. ``total`` keeps the absolute weights, and it is what the pixel has gained this frame, :math:`W`.

The history keeps its accumulated weight in alpha. In the blend of the last excerpt, ``kept = min(stored.a, cap) * trust`` is what the history is worth, and the new frame takes the share
:math:`W / (kept + W)`. A pixel that no sample came near this frame (:math:`W` close to 0) takes almost nothing from it. This is what makes the colour the Gaussian's weighted mean over many
frames, and not the colour of whichever sample was nearest in each frame. The result's alpha is ``kept + W``.

The cap is ``max(1, history_length) * 2 pi sigma^2`` (``clip.z``). With samples at uniformly distributed positions, the mean of :math:`W` over a frame is the Gaussian's integral over a scene pixel's area, :math:`2\pi\sigma^2`. A history of :math:`L`
frames has therefore accumulated :math:`L \cdot 2\pi\sigma^2` of weight. At ``quality.renderScale`` 0.5, :math:`\sigma = 0.12` and the cap is 32 · 2π · 0.0144 = 2.895, so the history is worth 32 frames' average weight of 0.09 each. A given frame
adds about a tenth of a unit to a pixel, and only where a sample fell near it, so a pixel needs many frames before its weight is full.

``tests/unit/tooling/test_guide_temporal.py`` holds these numbers (``test_the_resolve_block_of_a_still_camera_at_half_size``).

Texture sharpness
~~~~~~~~~~~~~~~~~

A texture is read at the mip level that matches the pixel's footprint. A half-size frame has pixels twice as wide, so the level is one higher and the texture is blurred as for a
half-size picture. The resolve cannot add that detail back, because the samples it has were already filtered. The engine biases the level down by :math:`\log_2 s`, which is -1 at 0.5, so the texture reads at the sharpness a
window-sized frame has, and the jitter integrates the extra sample noise that the sharper level brings.

.. literalinclude:: ../../OpenGLContext/passes/temporalaa.py
   :language: python
   :pyobject: TemporalPlan.mip_bias
   :lineno-match:
   :caption: OpenGLContext/passes/temporalaa.py, TemporalPlan.mip_bias

``quality.textureLodBias`` (default 0, environment ``OPENGLCONTEXT_TEXTURE_LOD_BIAS``) is added to it. A negative value sharpens further and a positive one softens. In the Vulkan pass the bias is the ``lod_bias`` of the frame block,
which the shaders add to the level the material's maps are read at. In the GL pass it is each mipmapped texture's own ``GL_TEXTURE_LOD_BIAS``. The pass computes it
only for a frame that is resolved (``resolved_at`` of ``DevicePass._prepare_part``); any other frame has a bias of 0.

The presets
~~~~~~~~~~~

.. list-table::
   :header-rows: 1
   :widths: 14 14 14 14 14 30

   * - ``quality.renderScale``
     - Share of the pixels
     - Jitter cycle
     - History (frames)
     - Mip bias
     - Scene size for a 3840 by 2160 window
   * - 0.5
     - 25 %
     - 32
     - 32
     - -1.00
     - 1920 by 1080
   * - 0.588
     - 35 %
     - 23
     - 23
     - -0.77
     - 2258 by 1270
   * - 0.667
     - 44 %
     - 18
     - 18
     - -0.58
     - 2561 by 1441
   * - 0.8
     - 64 %
     - 12
     - 16
     - -0.32
     - 3072 by 1728
   * - 1.0
     - 100 %
     - 8
     - 16
     - 0.00
     - 3840 by 2160

0.667, 0.588 and 0.5 are the quality, balanced and performance presets, and ``tests/unit/tooling/test_guide_temporal.py`` holds the table's cycle and history columns.

What it gains
~~~~~~~~~~~~~

Figures from ``docs/lighting-pipeline.rst`` (GL resolve, llvmpipe and Radeon 8060S, 96 by 96 pixels, no date in the source; the cases are in ``tests/unit/passes/test_taau_quality.py``): a slanted edge drawn at
``quality.renderScale`` 0.5 and resolved for 32 frames has a mean error of 0.85 levels of 255 against the scene drawn at twice the size and averaged down. One sample a pixel at the window's size has 1.93 and a bilinear upscale of one half-size frame 4.42.
A texture of black and white squares two texels wide at a slant has 7.2, against 7.9 and 21.5, and 15.2 when the texture bias is cancelled. The WebGPU resolve meets the same bounds
(``tests/unit/backends/webgpu/test_webgpu_temporal_frame.py``).

.. figure:: ../images/frame/compare-taa.jpg
   :alt: One view of the hero in five panels: temporal anti-aliasing off, taa, taau from 0.5, the reference drawn at twice the size, and a bilinear upscale of a half-size frame.

   ``compare-taa.jpg``, in reading order: ``quality.temporalAA='off'``; ``'taa'`` at the window's size; ``'taau'`` with ``quality.renderScale=0.5``; the scene drawn at twice the window's size and averaged down (the reference);
   the half-size frame stretched bilinearly. All are of the settled still camera. Look at the roof edges and the foliage: ``taau`` from half size is as sharp as ``taa`` and close to the reference, and the bilinear panel is soft.

.. figure:: ../images/frame/compare-taa-crop.jpg
   :alt: A crop, enlarged twice, of the five panels of the temporal comparison.

   ``compare-taa-crop.jpg``: the same five panels cropped and enlarged twice. The staircase of the first panel, the converged edge of the second and third, and the soft edge of the last.

.. figure:: ../images/frame/compare-taa-diff.jpg
   :alt: The amplified difference of each panel of the temporal comparison from the reference.

   ``compare-taa-diff.jpg``: the difference of each panel from the reference, amplified. The error of ``off`` follows every edge, and that of ``taau`` is a thin line along them.

.. _guide-temporal-dynamic:

Dynamic resolution
------------------

A fixed ``quality.renderScale`` is a guess about the machine. ``quality.adapt='resolution'`` (environment ``OPENGLCONTEXT_QUALITY_ADAPT``, default off, ``taau`` only) lets the GPU's frame time move the scale. ``quality.renderScale``
becomes the ceiling and 0.5 the floor. The controller (``passes/dynamicresolution.py``, no GL) holds the scale on one of five steps, 0.5, 0.588, 0.667, 0.8 and 1.0 (``PRESETS``), starting
at the ceiling, and takes one GPU time in milliseconds at a time:

.. literalinclude:: ../../OpenGLContext/passes/dynamicresolution.py
   :language: python
   :pyobject: FrameTimeSteps.take
   :lineno-match:
   :caption: OpenGLContext/passes/dynamicresolution.py, FrameTimeSteps.take

``DynamicResolution.observe`` gives ``take`` the readings of frames drawn at the current scale. The quality ladder of a Vulkan context
counts its readings the same way (:ref:`vulkan-quality-ladder`), and moves this scale itself while it is on.

The rules:

- The target is ``TARGET_MILLISECONDS`` of ``temporaldriver.py``, 15.0 ms, a 60 Hz frame with a little to spare.
- After ``drop_after`` (3) readings in a row over the target, the scale goes to the largest step that the reading predicts fits. The prediction is the reading times :math:`(s_{new}/s)^2`, which models the cost as proportional to the pixels. A frame
  of 22 ms at 1.0 drops to 0.8 (22 · 0.64 = 14.1 ms) and a frame of 30 ms to 0.667 (30 · 0.444 = 13.3 ms).
- After ``raise_after`` (30) readings in a row at which the next step is predicted under ``headroom`` (0.85) of the target, the scale goes up one step. Six milliseconds at 0.5 qualifies for 0.588.
- A reading taken at a scale other than the current one is dropped, which is every reading that arrives between a step and the first frame drawn at the new scale.

The model over-predicts the climb and under-predicts the fall, because a frame has costs that do not follow the scene's size: the resolve and the bloom follow the output. The first error keeps
the controller from stepping up into a miss, and the second is corrected by the next readings.

The readings come from a GPU timer (``DeviceTemporal.start_timing`` and ``stop_timing``) that stamps the start of the frame's colour passes and the end of the resolve. A reading is read back a frame or two late
and carries the scale its frame was drawn at, so the controller can drop it if the scale has moved since. A device with no timestamp queries leaves the scale at ``quality.renderScale`` and says so once. A change of scale
changes the jitter cycle and the sizes, so the plan drops the history (``settings change``) and the picture has to converge again.
``tests/unit/passes/test_dynamic_resolution.py`` holds the controller and ``tests/unit/backends/webgpu/test_webgpu_dynamic_resolution.py`` the device path.

.. _guide-temporal-converge:

Convergence of a still camera
-----------------------------

A still camera makes the history converge: each frame adds one more offset, and the picture stops changing when the history has all of its frames. ``TemporalPlan.frames_to_converge`` counts what is left:

.. literalinclude:: ../../OpenGLContext/passes/temporalaa.py
   :language: python
   :pyobject: TemporalPlan.frames_to_converge
   :lineno-match:
   :caption: OpenGLContext/passes/temporalaa.py, TemporalPlan.frames_to_converge

``_still`` counts the frames since the last reset or move. At ``quality.renderScale`` 0.5 (``accumulation`` 32) a still camera needs 31 more frames after its first, then 30, down to 0 after the 32nd. At full size ``taa`` takes 15 more.
A move (``moved`` of ``begin_frame``, found by comparing the camera's matrix with the frame before's) restarts the count but keeps the history, so a picture that has begun to move is still blended.
``tests/unit/tooling/test_guide_temporal.py`` holds both counts.

The pass reports the number to the context after each frame:

.. literalinclude:: ../../OpenGLContext/passes/device/devicepass.py
   :language: python
   :pyobject: DevicePass.ask_for_convergence
   :lineno-match:
   :caption: OpenGLContext/passes/device/devicepass.py, DevicePass.ask_for_convergence

The answer is the largest of three counts: the resolve's, the traced occlusion's, and the traced bounce light's. ``Context.noteConvergence`` records it, ``Context.framesToConverge()`` returns it, and where
it is above 0 the pass asks for another frame (``triggerRedraw(0)``). A window that draws only on change therefore keeps drawing after the camera stops, until the picture has stopped changing.
``wantsMoreFrames`` includes the count, so an offscreen run does not end early, and ``OpenGLContext.testing.scenes.settled_image(context)`` draws until the count and the shapes still being prepared are
both 0 and answers the last frame. ``capture`` waits on the same number.

The ray passes accumulate by a filter of their own, :class:`~OpenGLContext.passes.device.rayfilter.RayFilter`. It runs over the half-resolution samples of the traced occlusion and the traced bounce light. Each pixel takes its
neighbours weighted by distance, depth and normal. The result is blended with the frame before, found where the surface was, within the range of the samples around it.
The first frames are averaged evenly and then a new frame weighs ``NEW_FRAME`` (0.08) while the camera or the scene changes; after
:math:`s` frames in which neither did, the frames go on being averaged evenly down to ``SETTLED_FRAME`` (1/64)
(:func:`~OpenGLContext.passes.device.rayfilter.frame_weight`):

.. math::

   \alpha = \max\left(\min\left(0.08,\; \max\left(\tfrac{1}{64},\; \tfrac{1}{s + 1}\right)\right),\; 1/(\mathrm{age} + 1)\right)

so the first 12 frames are a plain mean (ages 0 to 11), later ones weigh 0.08 while the view moves, and a still view averages up to 64
frames. ``SETTLE`` (64) is the number of frames a still view asks for: ``converging`` is ``SETTLE`` minus the frames
since the camera or the scene changed. The two accumulations are in series. The ray filter smooths its samples in screen space, and the resolve then blends the resulting colour with 16 or 32
frames of history. After the camera stops, the resolve needs 31 more frames at ``quality.renderScale`` 0.5 and 15 at full size, and the filter needs 64, so with traced
occlusion or bounce light the filter is the last to settle at either scale.

.. _guide-temporal-hides:

What the resolve hides
----------------------

A traced pass costs by the rays it casts. The engine traces its ray passes at the scene's size and fewer than one ray a pixel:

- Traced occlusion casts one ray for each 2 by 2 pixels of the scene, in a texture of half the width and height (``RayOcclusion``). The traced bounce light casts ``gi.rays`` rays (1 to 16, default 1) for each pixel of such a texture, and ``RayFilter`` filters them.
- The sampled shadows cast one ray for each 2 by 2 pixels of the scene (the view has a prepass) and filter the result. The lights that a pixel shades beyond its strongest are chosen by sampling, and the choice changes from frame to frame. The picture of one frame is noise around the mean
  (``docs/vulkan.rst``: the choice among the lights is noise that the temporal resolve averages).
- With ``taau`` at 0.5, the scene is 1920 by 1080 for a 4K window, so one traced sample stands for a block of 4 by 4 window pixels.

Three mechanisms hide the cost. The jitter moves each ray's origin by a sub-pixel offset with the pixel (the passes read ``plan.clip_projection``), so successive frames sample different points
of the 4 by 4 block. The resolve averages the frames, 16 or 32 of them, so noise that is independent between frames falls by the square root of their number. And ``RayFilter``'s own accumulation has already taken the
noise down before the colour reaches the resolve. The upscale gets the rest from the image's smoothness: shadows, occlusion and bounce light vary slowly, and the resolve's blur is small beside the variation.

Where the picture moves the hiding stops. ``colour_box_sigmas`` narrows the box to 0.75 deviations for a fast camera, so the history that survives is the history that agrees with the
frame's neighbourhood, and noise that the box rejects is noise that does not average. A moving camera therefore shows more of the traced passes' noise than a still one, and the traced passes' own filters carry
the picture in motion. ``docs/vulkan.rst`` says the same of the sampled shadows: with ``quality.temporalAA`` off a still frame shows their noise.

.. _guide-temporal-gl:

The GL implementation
---------------------

The GL pass has the same resolve. ``passes/taapass.py`` holds ``TemporalResolve``: two ``RGBA16_FLOAT`` history textures and a draw of ``shaders/taa_resolve.frag`` (with ``taa_resolve.vert``) that blends a frame into them. It builds
the same uniform block (``blocks.TAA``) from the same functions: ``colour_box_sigmas``, ``kernel_sigma`` and ``camera_motion_pixels`` live in ``taapass.py``, and ``temporalresolve.py`` imports them, so the two
passes cannot disagree on the box or the kernel. The gather, the nearest-depth pick, the five-tap Catmull-Rom history read, the YCoCg box and the compression are the same code in GLSL.

The differences are in what feeds the shader. The GL pass's motion comes from the G-buffer's attachments: ``gMotion`` holds the shift and ``gSurface`` holds a surface class, and the resolve reads the shift
where the class is above 0.002. The Vulkan pass has a motion texture of its own, with alpha 1 where a draw wrote it. The GL pass takes its mip bias as ``GL_TEXTURE_LOD_BIAS`` of each texture, set when the scale
changes and to a texture when it is made. The vegetation's dithered fades (a clump fading with distance, a near mesh and its impostor trading places) read ``TemporalDriver.dither_shift``, which moves the dither
pattern by the golden ratio each jittered frame, so the resolve integrates the fade to a smooth one. Only the GL vegetation layers read it. The user documentation is :ref:`temporal-aa` and :ref:`temporal-upscaling`.

.. _guide-temporal-cost:

Cost
----

The resolve at 3840 by 2160 drawn from 1920 by 1080 takes 1.1 ms and 1.0 ms in the two trees that ``plans/VULKAN-GPU-TIME.md`` compares, and 1.05 ms in its list of passes over 0.1 ms
(Radeon 8060S through Mesa, 2026-12-08, hero path with the bounce light off, median of 3 runs). The whole frame there takes 30.2 ms of GPU time, so the resolve is 3.3 per cent of it, and the frame's
lit pass alone is 6.4 ms.

Each output pixel reads the scene's colour and depth over 3 by 3 pixels, gathers 16 colour taps, reads 5 history taps and one motion texel, and writes 8 bytes.
At 8,294,400 pixels the history write is 66 MB a frame, and the history read is of the same size. The plan records one change it tried and left out:
the gather's second ``exp`` for each of the 16 taps. The pass took 1.17 ms before and after, so removing arithmetic did not shorten it.

The saving of upscaling is in the passes that run at the scene's size: the prepass, the lit pass, the ray passes and the screen-space passes. The resolve's own cost follows the output size. The controller's model
for the passes at the scene's size is a cost in proportion to the pixels, :math:`s^2`, which is 0.25 at 0.5.

.. _guide-temporal-alternatives:

Alternatives
------------

.. list-table::
   :header-rows: 1
   :widths: 14 22 18 22 24

   * - Technique
     - What it gives
     - Needs from the engine
     - Where it breaks
     - In the engine
   * - MSAA
     - Coverage of geometry edges from N samples a pixel; shaded once.
     - A multisampled target and a resolve.
     - Shader aliasing is not touched (specular, alpha tests, textures). Memory and bandwidth grow with N. A deferred pass pays for it in every attachment.
     - GL windows only (``multisampleSamples``, a window-creation setting). The Vulkan pass draws single-sampled.
   * - FXAA (Lottes, 2009)
     - A one-pass filter on the finished colour, which finds edges by luminance and blurs along them.
     - The colour image.
     - Blurs text and fine texture. No new information: a 1-pixel feature is not recovered.
     - No.
   * - MLAA and SMAA (Reshetov 2009, Jimenez et al. 2012)
     - Edge shapes found by patterns in the image and filtered by their estimated coverage. SMAA adds a temporal variant and multisample modes.
     - The colour image, and for the temporal variant, motion vectors.
     - Thin features and shapes without a clear edge. The pattern's guess replaces the missing samples.
     - No.
   * - TAA (Karis 2014, Salvi 2016)
     - Real extra samples, one a frame, accumulated. Anti-aliases shading and alpha-tested edges as well as geometry.
     - Jitter, depth and motion for reprojection, and a history the size of the picture.
     - Disocclusion, thin features, particles and glass with no motion, fast motion. Ghost or blur follows a wrong history.
     - Yes, ``quality.temporalAA='taa'``.
   * - TAAU, temporal upscaling
     - TAA at a smaller scene size, resolved to a larger history.
     - TAA's, and a jitter cycle that grows with the ratio.
     - TAA's, and the sample count: the scale is held at 0.5 or above (``MIN_SCALE``) and the cycle at 32 offsets or fewer.
     - Yes, ``quality.temporalAA='taau'``, 0.25 to 1.0.
   * - FSR 2, XeSS, DLSS
     - A temporal upscaler as a library, with a fixed set of inputs, trained (XeSS, DLSS) or hand-built (FSR 2).
     - The colour at the scene's size, depth, motion vectors, the jitter offset, usually an exposure and optional masks for what has no motion (reactive masks).
     - Particles and blended surfaces without motion or a mask, reflections, wrong motion vectors. Each is a vendor's code that the engine does not own.
     - No. The engine already has the inputs except the masks.
   * - Checkerboard rendering (El Mansouri 2016, Wihlidal 2017)
     - Half the pixels each frame, in a checker pattern that alternates, and the other half rebuilt from the previous frame.
     - Motion vectors and a reconstruction pass.
     - Moving edges, where the half that was reused is wrong.
     - No.
   * - Spatial-only upscalers (bilinear, Lanczos, edge-directed filters)
     - A larger picture from the one frame, with no history.
     - The colour image.
     - Nothing is added: detail the frame did not sample is not there to find.
     - A bilinear stretch is the reference panel of ``compare-taa.jpg``; the engine does not offer it as an option.

MSAA is the classical answer and costs N times the samples of an edge in one frame. It cannot help an alpha-tested leaf or a glint on a curved surface, because the one shader invocation of a pixel
sets the colour of every sample of the pixel that the surface covers. FXAA and SMAA work on the picture alone, so they cost one pass and no engine input, and they cannot find what the picture does not
hold. A wire that missed every pixel centre is not in the colour image for a post filter to find. TAA gets it back by sampling it in some other frame.

TAA's price is the history. The history has to be moved to the frame (motion) and rejected where it is wrong (the colour box). Both fail in known places.
The history of a disoccluded pixel shows a different surface, and only the colour box can catch it. A thin feature is cut by the box too, as the example above shows.
A particle or a pane of glass moves with no motion vector, so only the box cuts its trail. Karis's clamp, Salvi's variance clip and this engine's narrowing box trade the same two things:
a tighter box rejects more wrong history and also removes more right history.

The temporal upscalers are TAA with a fixed contract. FSR 2 asks for the colour at the render size, a depth, 2D motion vectors that exclude the jitter and the jitter offset itself.
It takes an optional reactive mask for what has no depth or motion (particles, blended surfaces) and a transparency and composition mask for reflections (GPUOpen's FSR 2 manual).
XeSS asks for colour, motion vectors, jitter and an exposure, with depth where it dilates the motion vectors (Intel's XeSS-SR guide), and has a path for GPUs with DP4a support.
DLSS is NVIDIA's neural upscaler, with depth, motion vectors and jitter as inputs (NVIDIA's DLSS SDK).

The engine produces the colour at the internal size, ``scene-depth``, a Halton jitter, and a motion texture that is exact for the shapes the motion pass draws and camera-only for the rest.
It has no reactive mask. The overlay is drawn after the resolve at the window's size, which suits an upscaler whose input should not hold the interface.
A vendor upscaler puts a library on the engine's critical path. In return it brings a network or a tuned kernel that handles disocclusion and thin features better than a colour box.
Neural supersampling research (Xiao et al., 2020) takes 4 by 4 upsampling from the same inputs as TAA.

Checkerboard rendering shades half the pixels a frame, in a pattern, and fills the other half from the previous frame by reprojection.
It is temporal reconstruction with a fixed sampling pattern. It shades 50 per cent of the pixels, where ``taau`` at 0.5 shades 25 per cent.
It fails at moving edges, where the reused half belongs to another position. The engine does not use it.

.. _guide-temporal-try:

Try it
------

- ``oglc-forecourt --no-rays --render-scale 0.5 --taa taau`` (from ``openglcontext-raytrace-demo``) draws the forecourt at half size and upscales it. The ``t`` key steps ``quality.temporalAA`` through ``taa``, ``taau`` and ``off``. Hold the camera still after each step and
  watch the noise of the sampled shadows and the staircase of the edges settle over about 32 frames.
- ``OPENGLCONTEXT_TAA=taau OPENGLCONTEXT_RENDER_SCALE=0.5`` sets the same on any program. Add ``OPENGLCONTEXT_QUALITY_ADAPT=resolution`` and watch ``Context.framesToConverge()`` reset as the scale moves.
- ``OPENGLCONTEXT_TEXTURE_LOD_BIAS=-1`` at ``quality.renderScale`` 0.5 reads textures a level finer than the bias of -1 already gives. At 1.0 it reads them a level finer than the frame's pixels call for.
- ``python docs/guide/examples/temporal_jitter.py``: change ``EDGE_SLOPE`` or the number of phases and read how the edge error moves.
- ``python docs/guide/examples/temporal_clamp.py``: change ``colour_box_sigmas(0.0)`` to a large number in ``moving_bar`` and watch the trail return.
- ``python docs/guide/examples/temporal_upscale.py --scale 0.667`` shows a cycle of 18 and a scene target of 43 by 43.
- Read the targets of a Vulkan context with ``debugtargets.read(context, 'temporal.history')``, ``'scene'`` and ``'scene-depth'`` (the last two need ``OPENGLCONTEXT_DEBUG_TARGETS=1``), and compare
  the two with ``debugtargets.picture``. ``PassLog.attach(context.windowsystem.device)`` lists the passes of a frame, with the resolve after the screen-space passes and before the bloom.

Source, tests, debugging
------------------------

.. list-table::
   :widths: 20 80

   * - Python
     - ``passes/temporalaa.py`` (``TemporalPlan``, ``ProjectionJitter``, ``halton``, ``FramePlan``), ``passes/temporaldriver.py`` (``TemporalDriver``), ``passes/device/temporalresolve.py``
       (``DeviceTemporal``, ``HistoryResolve``, ``ResolveSettings``, ``SceneTarget``), ``passes/taapass.py`` (the GL resolve and the shared functions), ``passes/dynamicresolution.py``,
       ``passes/device/rayfilter.py`` (``RayFilter``), ``passes/device/screenstage.py`` (``begin_temporal``), ``passes/device/devicepass.py`` (``ask_for_convergence``).
   * - Shaders
     - ``shaders/slang/_taa.slang`` (the resolve's arithmetic), ``taa_resolve.slang`` (entries ``screen_vertex`` and ``resolve_fragment``) and ``taa_compute.slang`` (``resolve_compute``, the Vulkan device's pass, which also writes the bloom's bright pass); ``shaders/taa_resolve.frag`` and ``taa_resolve.vert`` for GL.
   * - Tests
     - ``tests/unit/passes/test_temporal_plan.py`` and ``test_temporal_driver.py`` (no device), ``test_webgpu_temporal_frame.py`` (a device), ``test_webgpu_dynamic_resolution.py``,
       ``test_dynamic_resolution.py``, ``test_taau_quality.py`` (the error against the reference), ``test_taa_on_demand.py`` (convergence), ``test_taa_resolve.py``, ``test_taau_frame.py``
       and ``test_taau_readers.py`` (GL), ``test_guide_temporal.py`` (the examples of this chapter).
   * - Debug
     - ``temporal.history`` is the resolved frame. ``scene`` and ``scene-depth`` need ``OPENGLCONTEXT_DEBUG_TARGETS=1``. ``motion`` is the motion pass's texture. See :ref:`frame-debug-targets`.
       The notes ``temporal-views``, ``temporal-picks``, ``temporal-device`` and ``dynamic-resolution`` say why a frame was not resolved.
   * - Switches
     - ``quality.temporalAA`` (``off``, ``taa``, ``taau``; ``OPENGLCONTEXT_TAA``), ``quality.renderScale`` (0.25 to 1.0; ``OPENGLCONTEXT_RENDER_SCALE``), ``quality.adapt='resolution'``
       (``OPENGLCONTEXT_QUALITY_ADAPT``), ``quality.textureLodBias`` (``OPENGLCONTEXT_TEXTURE_LOD_BIAS``). ``quality.temporalAA`` is ``off``, ``quality.renderScale`` 1.0, ``quality.adapt='resolution'`` off and ``quality.textureLodBias`` 0 by default.

The ray passes' own filter is described with the passes that use it: :doc:`global-illumination` and :doc:`reflections`. The user pages are :ref:`temporal-aa` and :ref:`temporal-upscaling`, and
:doc:`/vulkan` describes the Vulkan device pass as a whole.

References
----------

* Halton, "On the efficiency of certain quasi-random sequences of points in evaluating multi-dimensional integrals", Numerische Mathematik 2, 1960, pp. 84-90,
  `doi:10.1007/BF01386213 <https://doi.org/10.1007/BF01386213>`_. The radical-inverse sequence the jitter uses.
* Yang, Nehab, Sander, Sitthi-amorn, Lawrence and Hoppe, `Amortized Supersampling <https://hhoppe.com/proj/supersample/>`_, ACM Transactions on Graphics 28(5), SIGGRAPH Asia 2009.
  Reprojection of shading samples across frames at sub-pixel precision.
* Herzog, Eisemann, Myszkowski and Seidel, `Spatio-Temporal Upsampling on the GPU <https://doi.org/10.1145/1730804.1730819>`_, I3D 2010, pp. 91-98. Motion-compensated filtering over time with
  geometry-aware upsampling, the ancestor of temporal upscaling.
* Karis, `High-Quality Temporal Supersampling <https://advances.realtimerendering.com/s2014/index.html>`_, SIGGRAPH 2014, Advances in Real-Time Rendering in Games course.
  The neighbourhood clamp and the structure of a game's TAA.
* Salvi, `slides on temporal supersampling <https://developer.download.nvidia.com/gameworks/events/GDC2016/msalvi_temporal_supersampling.pdf>`_, NVIDIA, GDC 2016.
  Variance clipping: the box from the first two moments of the neighbourhood.
* Lasse Jon Fuglsang Pedersen, `Temporal Reprojection Anti-Aliasing in INSIDE <https://www.gdcvault.com/play/1022970>`_, GDC 2016. The stages of a shipped resolve, with disocclusion and trailing artefacts.
* Yang, Liu and Salvi, `A Survey of Temporal Antialiasing Techniques <https://diglib.eg.org/handle/10.1111/cgf14018>`_, Computer Graphics Forum 39(2), 2020, pp. 607-621. A survey of the methods of this chapter.
* Lottes, FXAA, NVIDIA white paper, 2009 (`PDF <https://developer.download.nvidia.com/assets/gamedev/files/sdk/11/FXAA_WhitePaper.pdf>`_). The one-pass luminance filter.
* Reshetov, `Morphological Antialiasing <https://diglib.eg.org/handle/10.2312/EGGH.HPG09.109-116>`_, High Performance Graphics 2009, pp. 109-116. Edge shapes found in the image.
* Jimenez, Echevarria, Sousa and Gutierrez, `SMAA: Enhanced Subpixel Morphological Antialiasing <https://www.iryoku.com/smaa/>`_, Computer Graphics Forum 31(2), Eurographics 2012, pp. 355-364.
  Morphological anti-aliasing with temporal and multisample modes; the paper's abstract gives 1.3 ms for SMAA T2x and 2.6 ms for SMAA 4x on a GeForce GTX 470 at 1080p.
* AMD, `FidelityFX Super Resolution 2 <https://gpuopen.com/manuals/fsr_sdk/techniques/super-resolution-temporal/>`_, GPUOpen manual. The inputs a temporal upscaler asks of an engine.
* Intel, `XeSS Super Resolution (XeSS-SR) Developer Guide 2.0 <https://www.intel.com/content/www/us/en/developer/articles/technical/xess-sr-developer-guide.html>`_. Inputs, the jitter length rule
  and the responsive mask.
* NVIDIA, `RTX DLSS SDK <https://github.com/NVIDIA/DLSS>`_. The public repository of the DLSS SDK and its programming guide.
* Epic Games, `Temporal Super Resolution in Unreal Engine <https://dev.epicgames.com/documentation/en-us/unreal-engine/temporal-super-resolution-in-unreal-engine>`_. A platform-agnostic temporal upscaler, with its FAQ.
* Xiao, Nouri, Chapman, Fix, Lanman and Kaplanyan, `Neural Supersampling for Real-time Rendering <https://doi.org/10.1145/3386569.3392376>`_, ACM Transactions on Graphics 39(4), article 142, SIGGRAPH 2020.
  A network that upsamples 4 by 4 from colour, depth and motion.
* Jalal Eddine El Mansouri, `Rendering Rainbow Six Siege <https://gdcvault.com/play/1023287/Rendering-Rainbow-Six-Siege>`_, GDC 2016. Checkerboard rendering in a shipped game.
* Wihlidal, `4K Checkerboard in Battlefield 1 and Mass Effect Andromeda <https://www.slideshare.net/slideshow/4k-checkerboard-in-battlefield-1-and-mass-effect-andromeda/>`_, GDC 2017.
  Checkerboard rendering integrated with TAA and dynamic resolution.
