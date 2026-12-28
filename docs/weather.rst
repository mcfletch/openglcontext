.. _weather:

Weather
=======

.. rst-class:: introduction

A ``Weather`` node in a scene makes its surfaces wet, stands water on the ground where it faces up, lets rain fall and says how far the
sky is clouded over. The
renderers that draw it are those of ``api='vulkan'`` and ``api='webgpu'``, with the ``weather`` option on; the traced reflections
of a Vulkan context show the same wet surfaces as the frame does.

.. figure:: images/weather-storm.jpg
   :alt: A street at dusk in a storm: a wet road reflecting a red neon strip, lamps and lit towers, with rain falling past the lamps

   ``oglc-weather-demo`` (from ``openglcontext-raytrace-demo``) in its storm state: the road under water, rain lit by the lamps, and the neon, the lit windows
   and the car's tail lamps in the road.

.. _weather-node:

The node
--------

``Weather`` is a node of the engine's ``OpenGLContext`` component, so an X3D document of any encoding names it
(:ref:`x3d-node-samples`). A scene has one; where it has several, the first that is ``enabled`` applies.

.. code-block:: python

   from OpenGLContext.scenegraph.basenodes import Weather

   scene.append(Weather(wetness=0.9, puddles=0.4, rainIntensity=0.6, windDirection=(1, 0, 0.3), windSpeed=6.0))

   context = Context(api='vulkan', weather=True)

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Type, default
     - Meaning
   * - ``wetness``
     - SFFloat, 0
     - How wet surfaces are, 0 to 1.
   * - ``puddles``
     - SFFloat, 0
     - The share of the ground that faces up that stands in puddles, 0 to 1. About a fifth of it at 0.25, a half at 0.5, most of it at 1.
   * - ``overcast``
     - SFFloat, 0
     - How much of the sky a low cloud deck covers, 0 clear to 1 overcast. The node only holds the number: :ref:`weather-sky` paints the
       sky from it.
   * - ``rainIntensity``
     - SFFloat, 0
     - How hard it rains, 0 to 1. 1 draws 16,384 streaks in the near box and 49,152 in the far box; the rings on the puddles are as many
       as the rain, and none without it.
   * - ``windDirection``, ``windSpeed``
     - SFVec3f ``1 0 0``, SFFloat 0
     - The wind's direction (its vertical part is dropped) and speed in metres a second. Rain drifts at nine tenths of the wind's speed.
   * - ``rainColor``
     - SFColor ``0.85 0.9 1``
     - The colour a streak scatters, which each light then tints.
   * - ``rainSpeed``, ``rainLength``
     - SFFloat, 9 and 0.6
     - How fast a drop falls in still air, in metres a second, and the length of a streak in metres.
   * - ``rainRadius``
     - SFFloat, 14
     - Half the side, in metres, of the near box of rain that follows the camera. Streaks fade out over the outer third of it. The far box is
       3.2 times as wide.
   * - ``puddleScale``
     - SFFloat, 3.5
     - About how far apart puddles are, in metres.
   * - ``clock``
     - SFFloat, -1
     - Seconds on the weather's clock, which moves the rain and the rings. Below zero it follows the engine's clock; from zero up it is held there, so a
       picture of the weather is the same each time it is drawn.
   * - ``enabled``
     - SFBool, true
     - A disabled node is no weather.

The fields are ordinary fields: a ``TimeSensor`` routed to ``wetness``, or a script that sets ``rainIntensity``, moves the weather.

.. _weather-wet:

Wet surfaces
------------

A surface that is lit by the metallic-roughness model and is not an unlit or an X3D Phong surface takes the weather in the lit
pass (``shaders/slang/_weather.slang``). With ``w`` the larger of ``wetness``, the damp rim round a puddle and the puddle itself:

* The base colour is raised to the power ``1 + 0.6 w``, which darkens it and saturates it, and a metal is left alone.
* The roughness moves toward ``0.04 + 0.14 r`` for a roughness ``r``, and is never raised.
* A film of water lies over the surface as a dielectric layer, the clearcoat lobe of the material: a strength of
  ``0.5 w`` and the puddles' own 0.45. It gives the lamps their glints on wet ground and adds the environment's reflection. A material
  with a clearcoat of its own keeps it where it is stronger. The film's roughness is that of the surface's grain: ``0.05 + 0.3 r`` for a
  surface of roughness ``r`` (0.31 for concrete at 0.85, 0.21 for asphalt at 0.52), never under 0.12, and the film's normal is the surface's own,
  bumped by its normal map. The film's strength falls off as the surface turns from facing up to vertical (0.15 at a vertical wall) and is
  nil on a surface facing down, since water stays on what faces up and a canopy's underside is out of the rain. A thin film on rough concrete or asphalt therefore reflects a lamp or a neon tube as a soft, stretched smear that
  follows the grain and the broom marks, and not as a clean image.
* Water that is deep enough to lie smooth collects in the hollows of the grain: a second, finer mask (a noise 11 and 29 times as fine as
  ``puddleScale``) picks the hollows, more of them as ``wetness`` rises, and in them the film's roughness is 0.09 and its normal turns
  toward the water's own. The damp ground reflects in small sharp glints in a field of soft ones, and the puddles proper stay mirrors.

Wet surfaces reflect: the ground's roughness is low enough for ``reflections.method='rays'`` and ``reflections.method='screen'`` to trace
it (``reflections.maxRoughness``), so the lamps, signs and buildings stand in it.

.. _weather-puddles:

Puddles
-------

Water stands where a mask says. The mask is the product of two terms. One is the geometric normal's vertical part, since water stays on
what faces up: 1 for a face within about 14 degrees of horizontal and 0 beyond about 37 degrees. The other is a two-octave value noise over the world's
ground plane, thresholded by ``puddles``. The noise is a function of the world position alone, so puddles stand still as the camera
moves and the same on each surface at that place, and are as large as ``puddleScale`` says. In a puddle:

* The normal is the water's, vertical, in place of the surface's own and its normal map's, and the roughness is 0.03 (the
  shader's floor of 0.04): a mirror.
* The base colour is a further 30 per cent darker.
* While it rains, rings spread over the water, each a short wave packet that widens and fades over a second or so. Two layers
  of rings, of 0.55 and 0.9 metres to a cell, are tilted into the normal, so they distort what the puddle reflects.

.. _weather-sky:

An overcast sky
---------------

``overcast`` is the cover of the sky, and the sky is a panorama (:ref:`pbr-dusk-sky`) that the node does not paint.
:class:`~OpenGLContext.scenegraph.weathersky.WeatherSky` joins them: it holds an ``HDRBackground``, a ``Weather`` and a function that paints the
panorama for a cover (``lambda cover: dusksky.dusk_panorama(2048, overcast=cover)``), and installs the panorama of the weather's
cover when the cover has moved to another of ``levels`` steps between clear and overcast. A panorama is painted once for a level and kept.
``sync()`` makes the check and answers whether it installed a sky; ``repaint()`` forgets the painted skies, for a change in what the function
reads (the time of day).

Painting a panorama takes seconds. Given ``workers=`` an executor (a ``concurrent.futures.ThreadPoolExecutor``), the painting runs on its
threads: ``sync()`` and ``repaint()`` return at once, the sky in force stays on screen, and a ``sync()`` called once a frame installs the new one
on the frame after the painter finishes. The function runs on those threads, so it reads what it needs when it starts and touches no GL.
``warm()`` has every level painted ahead of the change, so that a later change of cover installs at once.

.. code-block:: python

   weather = Weather(wetness=0.5, rainIntensity=0.3, overcast=1.0)
   sky = HDRBackground(exposure=1.0)
   weather_sky = WeatherSky(sky, weather, lambda cover: dusksky.dusk_panorama(2048, night=0.0, overcast=cover), levels=2)
   ...
   weather.overcast = 0.0
   weather_sky.sync()        # clear sky: the wisps of cloud and the colours of the dusk

The sky is also the scene's environment light, so the panorama's change is the change in what the surfaces reflect and are lit by.

.. _weather-dry:

A surface that stays dry
------------------------

``PhysicalMaterial.wettable`` is true by default. Set it false for a surface the weather does not reach: a lit sign, neon, a metal
under a canopy. The field is read by the lit shader and by the traced reflections' shading of a hit. X3D documents write it as a
field of ``PhysicalMaterial``; X3D Phong materials and unlit materials are not wetted.

.. _weather-rain:

Rain
----

The streaks are one instanced draw of four times ``rainIntensity`` times 16,384 quads (the near box's and three times as many in the far box) (``shaders/slang/rain.slang``,
``passes/device/raindrawer.py``). Each drop's place in the world is a function of its number and the clock, so the draw has no vertex
buffer and the cost does not depend on the scene. The drops fall through two boxes about the camera: the near box of ``2 * rainRadius``
metres a side, and a far box 3.2 times as wide with three times as many drops, whose drops fade in over the outer third of the near box as
the near box's fade out. Each box wraps a drop from one face to the opposite, so the drops stand still in the world as the camera moves
through them. At the default ``rainRadius`` of 14 metres rain falls to 45 metres from the eye.

On the screen a streak is never less than 1.1 pixels wide or 6 pixels long: a streak at a distance is thickened and lengthened to those, and
keeps at least 0.3 of the light of a pixel (``streak_extent``), because a drop thinner than a pixel is blurred by its fall and by the exposure
and reads where its geometric coverage of the pixel would not. Sizes are in pixels of the frame being drawn, so a frame drawn at 1080p and
upscaled has the streaks of 1080p.

A streak is lit where it is by the lights of the tile of the frame it is in (:ref:`vulkan-lights`): the scene's lamps and, with ``lights.emissive``, the lights of the glowing shapes, at most 16 of a tile's list (directional lights and the strongest first), by each light's colour, intensity, distance and cone, and
scatters forward in a lobe that is eight times a lamp's side scatter when the lamp is in front of the streak: it is brightest with the light behind it. The sky's light on it is faint. So a streak shows in a lamp's light and
is lost against a dark sky. Streaks are added to the frame and tested against the scene's depth, and are never less than a pixel across
(a thinner streak gives up the light of the width it lacks). They fade in between 0.4 and 2.5 metres from the eye. The
volumetric fog (:ref:`vulkan-volumetric-fog`) is applied to the frame after the rain, by the depth of the surface behind each pixel, so
a streak in front of a surface is hazed as the surface is.

Rain is not shadowed and does not stop at a roof: it falls under a canopy. Wetness and puddles are not either: a surface under
a canopy is as wet as one beside it, unless its material is not ``wettable``.

.. _weather-option:

The option
----------

``Context(api='vulkan', weather=True)`` or ``OPENGLCONTEXT_WEATHER=1``. The option is off by default. With it off a ``Weather`` node is
ignored, and the lit pipelines are compiled without the code for it, so a frame costs what it did without the feature.

With the option on, every lit pipeline is the variant with the weather: the change of pipelines happens once, when the option is
switched on, and not as the weather's values change. A scene with no ``Weather`` draws as it does without the option.

Limits
------

* The weather wets the surfaces of the lit pass. Terrain, vegetation, particles, water and the other layer nodes are drawn as
  they were.
* The surfaces a traced reflection meets take the weather's darkening, roughness and puddles' normals, but not the water film: a
  wet wall seen in a mirror is darker, not glossier.
* A puddle needs a face that is within about 37 degrees of horizontal; it follows the face, not a modelled
  hollow, and does not collect against a kerb.
* Splashes where drops land are not drawn: the rings are the effect of a drop on a puddle.
* A scene with several views, or an X3D layer stack, gets the weather in each view.
* Rain is a camera-following box of one density; streaks near the box's faces fade, and a camera moving fast through it sees them
  slide with it.

Cost
----

On a Radeon 8060S through Mesa, at 3840 by 2160 drawn from 1920 by 1080 (``quality.temporalAA='taau'``, ``quality.renderScale=0.5``) with traced shadows,
reflections and occlusion, bloom and ambient occlusion on, walking the street of ``oglc-weather-demo`` at 2 metres a second, the GPU time of a
frame in milliseconds, in three runs each:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Weather
     - Runs
     - Median
   * - Option off
     - 8.8, 6.8, 7.0
     - 7.0
   * - Option on, dry
     - 7.0, 7.1, 6.9
     - 7.0
   * - ``wet`` (wetness 0.85, puddles 0.35)
     - 7.7, 7.8, 7.7
     - 7.7
   * - ``rain`` (wetness 0.95, puddles 0.6, rain 0.5)
     - 9.0, 7.9, 7.5
     - 7.9
   * - ``storm`` (wetness 1, puddles 0.9, rain 1)
     - 8.2, 7.6, 7.6
     - 7.6

The option adds no measurable time while the scene is dry. Wet surfaces and puddles add about 0.7 ms. The rain on top of them is within the spread of
the runs, which is up to 0.3 ms from one run to the next; the first run of the first row was made with other work on the card. The rain draw's cost
does not depend on the scene's size; each streak's four vertices walk at most 16 lights of their tile's list, and the figures above were measured
before streaks read the tile lists.

The rain draw with its two boxes, at 3840 by 2160 from 1080p, on the card's timestamps for the colour passes of a scene of eight lamps and
seven pillars, with rain 0, 0.3 and 1 drawn in turn in 696 frames: rain 0.3 (19,660 streaks) is 0.08 and 0.24 ms over rain 0 in two runs, and
rain 1 (65,536 streaks) is 0.06 and 0.05 ms over it. The runs differ from one another by about that much.

.. _weather-demo:

Demo
----

``oglc-weather-demo``, a command of ``openglcontext-raytrace-demo``, is a street and a petrol forecourt at dusk: brick shopfronts with lit windows and a magenta neon sign on the left,
a forecourt under a steel canopy with a red neon strip and a lit price totem on the right, two sodium lamps, a parked car and a
skyline at the end of the road. Its materials are procedural asphalt, concrete, brick, sandstone, tile, wood and brushed metal
(:doc:`surfaces`), and neon and windows are emissive materials that are not ``wettable``. Walk with the arrow keys; ``1`` to ``4`` set the weather: dry, wet,
rain and a storm, which ease from one to the next over four seconds. The command line has ``--weather`` for the starting
state, ``--no-rays`` to draw without the traced shadows, reflections and occlusion, ``--render-scale`` and ``--size``.

.. code-block:: console

   $ oglc-weather-demo --weather rain --size 1920x1080
   $ oglc-weather-demo --render-scale 0.5 --size 3840x2160

The window is an ``api='vulkan'`` context; ``--api webgpu`` draws the same scene with WebGPU's rasteriser.
