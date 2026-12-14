Sound
=====

.. rst-class:: introduction

OpenGLContext plays a sound with one call, ``context.audio.play('thud.ogg',
at=point)``, from any thread, and plays sound from places in the scene. A sound under a
``Transform`` is heard from that transform's position: it gets quieter with
distance and pans between the ears as the listener, who is the camera, moves
past it. Sounds come from files, from glTF documents that use the
`KHR_audio_emitter
<https://github.com/omigroup/gltf-extensions/tree/main/extensions/2.0/KHR_audio_emitter>`__
extension, from X3D's Sound component (VRML97's ``Sound`` among it), or from
clips the application generates. This page covers using sound in an application. How the mixer, the
gain curves and the voice pool work is in :doc:`audio-internals`.

.. _audio-install:

Installing and file formats
---------------------------

.. code-block:: bash

   pip install OpenGLContext[audio]

This installs ``miniaudio``, which opens the sound card and decodes files.
Without it, or on a machine with no sound device, an application runs the same
and is silent; see :ref:`silence`.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Format
     - Suffix
     - Decoded by
   * - WAV
     - ``.wav``
     - ``miniaudio``
   * - MP3
     - ``.mp3``
     - ``miniaudio``
   * - Ogg Vorbis
     - ``.ogg``
     - ``miniaudio``
   * - FLAC
     - ``.flac``
     - ``miniaudio``
   * - Opus
     - ``.opus``, ``.webm``
     - ``libopus``: ``pip install omi_audio[opus]``, or a ``libopus`` already
       on the system (most Linux desktops have one)

Every sound is mixed down to one channel as it is loaded, because its place in
the stereo field comes from its position in the scene. A stereo recording,
music included, plays as mono.

Every decoder in the chain is MIT- or BSD-licensed.

.. _audio-play:

Playing a sound with a call
---------------------------

``context.audio`` plays a sound from one call. It needs no node in the scene,
and a sound can overlap itself:

.. code-block:: python

   def onFire(self, shooter, muzzle):
       if shooter is self.player:
           self.audio.play('sounds/rifle.wav', gain=0.6, priority=0.6)
       else:
           self.audio.play('sounds/rifle.wav', at=muzzle, gain=0.6, priority=0.6)

   voice = self.audio.play('sounds/engine.ogg', at=car, loop=True)
   voice.gain = 0.3
   voice.rate = 1.4                 # pitch and speed together
   voice.stop()

   self.audio.load('thud', 'sounds/thud.ogg')   # decoded now, played later as 'thud'
   self.audio.add('ping', sounds.impact(0.4))   # a clip made in code, played as 'ping'
   self.audio.volume = 0.8                      # the player's volume
   self.audio.mix = 0.5                         # the application's level under it

``play`` takes these arguments and returns a ``Voice`` at once:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Argument
     - Means
   * - ``source``
     - A file path, an http(s) URL, a name given to ``load`` or ``add``, or
       a ``Clip`` such as one from :mod:`OpenGLContext.audio.sounds`
       (:ref:`audio-synth`). Files and URLs
       are decoded on the first play and kept by name. A URL is fetched on
       that first play, so ``load`` it ahead.
   * - ``at``
     - ``None`` plays the sound centred, at full level. A world point
       ``(x, y, z)`` places it there. An object with a ``position``
       attribute, such as a physics body, is followed as it moves. Any other
       object is a scene node, placed by the placement function the context
       gives its audio (``Audio(follow=...)``); without one the sound plays
       centred and one warning is logged.
   * - ``gain``
     - Level from 0 up, 1.0 as recorded. Multiplies the distance
       attenuation.
   * - ``rate``
     - Playback speed, pitch included. 1.0 is the clip's own, 2.0 an octave
       up at twice the speed.
   * - ``priority``
     - From 0 to 1, default 0.5. When every voice is busy, the lowest priority
       goes first, the quietest among equals.
   * - ``loop``
     - Repeats until ``stop()``.
   * - ``emitter``
     - How the sound fades with distance: ``sounds.positional(near=3.0,
       rolloff=0.8)`` is at full level within 3 m and falls off beyond, more
       slowly than the default. An ``omi_audio.model.AudioEmitter`` also gives
       a cone. A sound placed with ``at`` and no ``emitter`` gets the default
       profile: inverse distance from 1 metre.

A ``Voice`` has ``gain`` and ``rate`` to set, ``stop()`` and ``playing``. A
voice is not playing once its clip has ended, it was stopped, or a more
important sound took its slot. Setting a voice that has ended does nothing.

The audio object has these properties:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Property
     - Means
   * - ``volume``
     - The player's volume, 0 to 1. Reads and writes ``definition.audio.volume``
       (:ref:`audio-settings`).
   * - ``muffle``
     - 0 clear to 1 underwater (:ref:`audio-muffle`).
   * - ``mix``
     - The application's level for the whole mix, 1.0 as recorded. It
       multiplies the player's ``volume`` (:ref:`audio-settings`).
   * - ``level``
     - The loudest voice as it reaches the output, 0 to 1: its gain after
       distance and direction, times ``mix`` and ``volume``. A test or a meter
       reads it; render thread only.
   * - ``silent``
     - Whether nothing can be heard: sound off, no engine open yet, or a
       silent device.
   * - ``describe()``
     - One line naming the output device, the voices playing, the volume, the
       mix and the muffle, for a start-up log.
   * - ``listener``
     - The view platform sounds are heard from. ``None`` is the context's
       camera.
   * - ``enabled``
     - Whether the player's sound switch is on.
   * - ``engine``
     - The ``omi_audio`` engine, opened by the first ask, or ``None`` when
       sound is off. Render thread only.

The device opens on the first ``play``. A context that never plays a sound
opens none.

``play`` is safe from any thread. On the render thread the sound starts in the
call. From another thread, such as a physics callback, ``play`` returns the
voice at once and the context starts the sound at the next frame, so it is
heard at most one frame late. ``voice.stop()`` before that frame cancels the
start, and ``gain`` and ``rate`` set from a thread are applied at the same
frame. The engine itself is single-threaded, and only the context's frame and
render-thread calls touch it. The render thread is the one that opened the
context's window, even where another thread asks for ``context.audio`` first.
A program that makes its own ``Audio`` names its render thread with
``render_thread=threading.get_ident()`` on that thread, or makes the object
there; it calls
``audio.frame()`` once a frame, after the scene's audio update, and
``audio.close()`` when it ends.

Sound switched off, a device that will not open and a clip that will not
decode each give a voice that is not ``playing`` and one logged warning. No
call raises. :ref:`audio-testing-calls` shows how a game's tests check the
sounds it plays.

.. _audio-quickstart:

Putting a sound in a scene
--------------------------

Put an ``AudioEmitter`` under a ``Transform``. There is no engine to create,
no device to open and nothing to update each frame:

.. code-block:: python

   from OpenGLContext.scenegraph.basenodes import (
       AudioEmitter, AudioSource, Transform,
   )

   fountain = Transform(translation=(3, 0, -5), children=[
       AudioEmitter(
           gain=0.8,
           refDistance=2.0,
           sources=[AudioSource(url=['sounds/water.ogg'], loop=True)],
       ),
   ])

The render pass finds the emitter each frame, works out where it is from the
transforms above it, and keeps its sound placed relative to the camera. The
first frame with something audible in it opens the sound device; a scene with
no sound opens none.

An ``AudioEmitter`` is where a sound comes from and how it carries. Its
``AudioSource`` children are what it plays; one emitter can play several.

.. list-table:: ``AudioSource``
   :widths: auto
   :header-rows: 1

   * - Field
     - Default
     - Means
   * - ``url``
     - ``[]``
     - Where the sound is, as a list; the first entry that decodes is played.
       See :ref:`audio-urls`.
   * - ``gain``
     - 1.0
     - Linear multiplier on the file's level. 0.5 is half amplitude, not half
       loudness.
   * - ``loop``
     - False
     - Start again at the end.
   * - ``autoplay``
     - True
     - Start as soon as the emitter is in the scene being drawn. Set it False
       for a sound that waits for ``play()``; see :ref:`audio-events`.
   * - ``playbackRate``
     - 1.0
     - Speed and pitch together. 2.0 is an octave up and twice as fast.
   * - ``priority``
     - 0.0
     - 0 to 1. When more sounds want to play than there are voices, the lowest
       priority, then the quietest, is dropped first.
   * - ``repeatInterval``, ``repeatVariance``
     - 0.0
     - Seconds of quiet before a one-shot plays again, and the random spread
       on that wait. See :ref:`audio-repeat`.

.. list-table:: ``AudioEmitter``
   :widths: auto
   :header-rows: 1

   * - Field
     - Default
     - Means
   * - ``type``
     - ``'positional'``
     - ``'global'`` is heard the same everywhere, with no distance or panning:
       music, a narrator, the player's own vehicle.
   * - ``gain``
     - 1.0
     - Linear multiplier on every source it plays.
   * - ``refDistance``
     - 1.0
     - Metres within which the sound is at full level.
   * - ``distanceModel``
     - ``'inverse'``
     - How the level falls beyond ``refDistance``; see below.
   * - ``rolloffFactor``
     - 1.0
     - How quickly it falls. Larger is faster.
   * - ``maxDistance``
     - 0.0
     - Metres at which a ``'linear'`` sound reaches silence. The other two
       models ignore it.
   * - ``shapeType``
     - ``'omnidirectional'``
     - ``'cone'`` aims the sound along the emitter's −Z, like a spotlight.
   * - ``coneInnerAngle``, ``coneOuterAngle``
     - 2π
     - Radians, measured side to side. Full level inside the inner cone,
       ``coneOuterGain`` outside the outer one, a linear blend between.
   * - ``coneOuterGain``
     - 0.0
     - Level behind the cone.

The emitter's fields and names are the ``KHR_audio_emitter`` extension's.
``priority``, ``repeatInterval`` and ``repeatVariance`` are OpenGLContext
additions, since the extension has nowhere to say them.

How far a sound carries
~~~~~~~~~~~~~~~~~~~~~~~

.. list-table::
   :widths: auto
   :header-rows: 1

   * - ``distanceModel``
     - Beyond ``refDistance``
     - Use it for
   * - ``'inverse'``
     - Falls off like a real sound in open air; faint but audible at any
       distance
     - Something that should behave like an object in the world
   * - ``'linear'``
     - Falls in a straight line to silence at ``maxDistance``
     - A sound that must be gone beyond a known range. Needs a
       ``maxDistance`` larger than ``refDistance``
   * - ``'exponential'``
     - Like ``'inverse'``, falling faster
     - A sound that should be local without a hard edge

The formulas are in :ref:`curves`.

.. _audio-urls:

Referring to sound files
------------------------

An ``AudioSource`` built in application code opens its ``url`` entries as file
paths, relative to the working directory. An application that ships its
sounds in its package builds the path from the package:

.. code-block:: python

   import os
   SOUNDS = os.path.join(os.path.dirname(__file__), 'sounds')
   AudioSource(url=[os.path.join(SOUNDS, 'door.ogg')])

A source read from a VRML97 or glTF file resolves each entry against that
file, and may reach only what that file may reach: files under its own
directory for a scene loaded from disk, and same-origin URLs for one fetched
over ``http(s)``. An entry outside those limits is skipped with a warning and
the next entry is tried. The rules are the same as for textures; see
:doc:`untrusted`.

List a better format first and a fallback after it, and the first one that
decodes on this machine is played:

.. code-block:: python

   AudioSource(url=['sounds/wind.opus', 'sounds/wind.ogg'])

A file that is missing or will not decode logs one warning and plays as
silence. Nothing raises.

.. _gltf:

Sound in glTF files
-------------------

The :doc:`glTF loader <gltf>` turns a document's ``KHR_audio_emitter`` block
into ``AudioEmitter`` and ``AudioSource`` nodes while it builds the scene:

.. code-block:: python

   from OpenGLContext.loaders.gltf import loader
   scene = loader.load_gltf('room.gltf')   # its emitters are already in there

In the file, the extension has three lists at the top level: ``audio`` (the
data), ``sources`` (how to play it) and ``emitters`` (where it comes from and
how it carries). A node names the emitters it carries, and they are placed at
that node's transform:

.. code-block:: json

   {
     "extensionsUsed": ["KHR_audio_emitter"],
     "extensions": {"KHR_audio_emitter": {
       "audio":    [{"uri": "sounds/fountain.mp3"}],
       "sources":  [{"audio": 0, "loop": true, "autoplay": true, "gain": 0.8}],
       "emitters": [{"type": "positional", "sources": [0],
                     "positional": {"refDistance": 2.0}}]
     }},
     "nodes": [{"name": "Fountain", "translation": [3, 0, -5],
                "extensions": {"KHR_audio_emitter": {"emitters": [0]}}}]
   }

The audio can be a ``uri`` beside the document, an inline ``data:`` URI, or a
``bufferView`` inside the file with a ``mimeType``, as in a ``.glb``. A
``uri`` follows the rules in :ref:`audio-urls`; a reference the loader refuses
silences that one sound and the rest of the scene loads.

A glTF source plays only when it says ``"autoplay": true``, which is the
extension's default of false. Emitters listed on a *scene* rather than a node
must be ``global``, as the extension requires.

.. _audio-gltf-names:

Playing an authored sound from code
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``scene.sounds`` maps each emitter's ``name`` to the ``AudioEmitter`` built for
it, so a sound placed in the file by an artist is started by the application
when something happens:

.. code-block:: python

   scene = loader.load_gltf('car.glb')
   horn = scene.sounds['Horn']     # "emitters": [{"name": "Horn", ...}]
   ...
   def onHorn(self):
       horn.play()

``AudioEmitter.play()`` starts each of its sources from the beginning on the
next frame, as :ref:`AudioSource.play() <audio-events>` does. Leave
``autoplay`` out of such a source in the file, so it waits to be played. The
emitter is also registered under its name for ``scene.getDEF()``, unless a
node already has that name, in which case the emitter gets the next free one
(``Horn_001``). An emitter placed on several nodes is built once per node;
``scene.sounds`` holds the first. An unnamed emitter plays and is not listed.

.. _codecs:

Better formats than MP3
~~~~~~~~~~~~~~~~~~~~~~~

``KHR_audio_emitter`` guarantees only MP3. A source can offer a better
encoding of the same sound through a codec extension that names a second
entry in the ``audio`` list:

.. code-block:: json

   {"audio": 0, "extensions": {"OMI_audio_ogg_vorbis": {"audio": 1}}}

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Extension
     - MIME type
     - Suffix
   * - ``OMI_audio_ogg_vorbis``
     - ``audio/ogg``
     - ``.ogg``
   * - ``OMI_audio_opus``
     - ``audio/opus``, ``audio/webm``
     - ``.opus``, ``.webm``

The better encoding is played where this machine can decode it, and the
source's own MP3 everywhere else. A document with no MP3 fallback lists the
codec extension in ``extensionsRequired``. Both extensions are kept and written
back unchanged when the document is saved.

.. _audio-events:

Playing a sound when something happens
--------------------------------------

There are two ways, depending on whether the sound belongs to something in the
scene.

A sound that belongs to a node - a door, a turret, a machine - is an
``AudioSource`` with ``autoplay=False``, under that node, started with
``play()``:

.. code-block:: python

   creak = AudioSource(url=['sounds/door.ogg'], autoplay=False)
   door = Transform(children=[door_shape, AudioEmitter(sources=[creak])])
   ...
   def onOpen(self):
       creak.play()

``play()`` starts the source from the beginning on the next frame, whether or
not it has played before. A source still sounding starts again from the top,
so one source is one sound at a time, and it keeps following the node as the
node moves.

A sound that overlaps itself, such as rapid fire, or that has no node to
belong to, is played with ``audio.play``, described in :ref:`audio-play`.

.. _audio-collisions:

Playing a sound when two things collide
---------------------------------------

Register a handler on the bodies that should make a sound, and play one for each
blow the :doc:`physics service <physics>` delivers. ``speed`` is how fast the two
were closing, in metres per second, which sets how loud the sound is:

.. code-block:: python

   from OpenGLContext.audio import sounds

   THUD = sounds.impact(0.15, seed=3)           # or a file name
   PLACED = sounds.positional(near=2.0)

   def OnInit(self):
       ...
       for crate in self.crates:
           crate.addEventHandler('hit', function=self.OnCrateHit, above=0.5)

   def OnCrateHit(self, hit):
       self.audio.play(THUD, at=hit.point, emitter=PLACED,
                       gain=min(1.0, hit.speed / 8.0), priority=0.3)

The handler needs no queue: ``play`` is safe from every thread, so the same
handler works when it is marked ``@Context.physics_callback`` and runs on the
physics thread, where its sound starts at the next frame
(:ref:`physics-thread-rule`). ``above`` is the closing speed in metres per second
below which a contact is not a blow. Leave it above about 0.1: a body resting on
the floor closes on it slightly on every step. The world records every physics
step, so a frame that ran four steps delivers the blows of all four, and a
bounce is heard at any frame rate.

A material can carry the sound instead, so no handler is written:

.. code-block:: python

   self.physics.materials.define('wet-stone', friction=0.1, restitution=0.05,
                                 sound=THUD, footstep=STEP)
   self.physics.add_static(stairs, material='wet-stone')

A body of that material that is struck harder than 1 m/s plays ``sound`` at the
contact point, at a gain that reaches 1.0 at 6 m/s; a character's foot that lands
on it plays ``footstep``. Every body of the material sounds alike, which is what
a surface does. :doc:`tutorials/physics/physics_stairs_sound` is the handler and
:doc:`tutorials/physics/physics_stairs_surface_sound` the material.
:ref:`physics-events` describes the handler and every field of a blow.

.. _audio-areas:

Background sound for an area
----------------------------

A zone (:doc:`zones`) plays an area's ambience: a global emitter named by a
``ZoneAudio`` is heard only while the camera is inside the zone and fades out
over its ``blend``, and a ``ZoneReverb`` gives everything heard there the
reverb of the place. A glTF file declares both with ``OGLC_zone``; the render
pass sets the gains and the reverb each frame. The zones' reverb is laid over
the one the application set on ``engine.reverb``, which is what is heard
outside them; ``engine.reverb`` is touched only while some zone has a
``ZoneReverb``, and a value the application sets meanwhile is kept as its
own. When a scene's zones go -- the file is replaced, or the level unloads
them -- every emitter returns to full gain and the reverb to the
application's.

.. code-block:: python

   birds = AudioEmitter(type='global', sources=[
       AudioSource(url=['sounds/birds.ogg'], loop=True, autoplay=True)])
   forest = Transform(translation=(0, 10, -40), children=[
       Zone(size=(80, 30, 60), blend=15.0, settings=[ZoneAudio(emitters=[birds])])])

Without zones, each area gets its own looping emitter. For a round area, place it at the
centre with ``distanceModel='linear'``: it is at full level within
``refDistance`` and fades to silence at ``maxDistance``.

.. code-block:: python

   AudioEmitter(distanceModel='linear', refDistance=15.0, maxDistance=25.0,
                sources=[AudioSource(url=['sounds/market.ogg'], loop=True)])

For an area of another shape, make the emitter ``global`` and set its gain
each frame from where the camera is. ``box_gain()`` is 1 inside a box and
falls to 0 over ``margin`` metres outside it, as a box zone's weight falls over
its ``blend``:

.. code-block:: python

   from OpenGLContext.audio.areas import box_gain

   cave = AudioSource(url=['sounds/drips.ogg'], loop=True, gain=0.0)
   cave_sound = AudioEmitter(type='global', sources=[cave])  # anywhere in the scene

   def OnIdle(self, *arguments):
       where = self.getViewPlatform().position
       cave.gain = box_gain(where, centre=(-14, 1, -10),
                            half_size=(5, 4, 5), margin=4.0)

A changed gain reaches the playing sound within a fifteenth of a second and is
ramped, so it does not click. Every looping source holds a voice while it
plays, including at a gain of zero. A silent one is the quietest sound
playing, so it is the first to give its voice up when the pool is full, and it
takes one again when one is free.

.. _audio-synth:

Sounds the game computes
------------------------

:mod:`OpenGLContext.audio.sounds` makes clips from arithmetic: ``tone``,
``chirp``, ``noise``, ``impact``, ``rumble``, ``silence``, the looping beds
``surf`` and ``birdsong``, and ``reverberated`` and ``echoed`` to add a room or an
echo to a clip. Durations are in seconds and frequencies in hertz. The clips need
no files, so they work as placeholders while a game is being built.
``sequence(*clips)`` joins clips end to end, and ``positional(near, rolloff, far,
curve)`` is the emitter ``play`` takes for how a sound fades with distance.

.. code-block:: python

   from OpenGLContext.audio import sounds

   notes = [sounds.tone(f, 0.16, harmonics=4) for f in (523.25, 659.25, 783.99)]
   self.audio.play(sounds.sequence(*notes), at=target, emitter=sounds.positional(near=3.0))

``useClip()`` gives a clip to an ``AudioSource``:

.. code-block:: python

   motor = AudioSource(loop=True, gain=0.0)
   motor.useClip(sounds.tone(110.0, 1.0, harmonics=7, fade=0.0))
   car_body.children.append(AudioEmitter(sources=[motor]))

   def OnIdle(self, *arguments):
       motor.gain = 0.2 + 0.1 * throttle
       motor.playbackRate = 0.5 + speed / 40.0

A sound whose level or pitch follows the simulation - an engine note, wind
rising with speed, a footstep varied each time - sets ``gain`` and
``playbackRate`` every frame. A new ``playbackRate`` applies from the next
frame. A clip given with ``useClip()`` takes precedence over ``url``.

A looped clip must end where it begins. The generators fade each end by
default so a one-shot does not click, and in a loop that fade is heard as a
pulse. For a loop, pass ``fade=0.0`` and give ``tone()`` a whole number of
cycles (110 Hz for 1 second is 110), or use ``rumble()`` with ``decay=0.0``
and ``attack=0.0``.

A generated clip can also be given a name. ``play`` takes the name, and so does
the ``url`` of a scene's ``AudioSource``. ``add`` opens the engine, so the clip
is there before the scene's first frame asks for it:

.. code-block:: python

   self.audio.add('ping', sounds.impact(0.4, seed=1))
   self.audio.play('ping', priority=1.0)
   AudioEmitter(sources=[AudioSource(url=['ping'])])

.. _audio-vehicle:

A vehicle
~~~~~~~~~

``OpenGLContext.audio.vehicle.VehicleSoundtrack`` is a road vehicle's sound
made this way: a motor whine whose pitch follows the road speed, tyre noise
from rolling and from scrub, wind that goes as the square of speed, and a
one-shot impact. It reads a vehicle - its ``speed()``, its
wheels' ``slip`` (the sideways speed at the contact patch, m/s) and
``grounded``, and its ``throttle`` - and writes gains and playback rates onto
one ``global`` emitter, so the sound rides with the listener in the vehicle.

.. code-block:: python

   from omi_audio.vehicle import VehicleSoundTuning
   from OpenGLContext.audio.vehicle import VehicleSoundtrack

   track = VehicleSoundtrack(VehicleSoundTuning(tyre_scrub_from=0.25,
                                                tyre_scrub_at=3.5))
   scene.children.append(track.node)

   def OnIdle(self, *arguments):
       track.update(dt, vehicle)          # after the physics step
       if contact is not None:
           track.hit(closing_speed)       # m/s; a nudge under 1 m/s is silent

``VehicleSoundTuning`` (in ``omi_audio.vehicle``) holds every figure: pitches
in Hz, speeds in m/s, gains 0 to 1, and ``settle``, the seconds a gain takes to
travel full scale. Its defaults suit a small electric car. The scrub band,
``tyre_scrub_from`` to ``tyre_scrub_at``, is the figure to measure for your own
vehicle: above what its tyres show in ordinary cornering, and full at a slide.
``update(dt, vehicle, speed=...)`` takes a speed in place of ``vehicle.speed()``
where the game measures it another way.

.. _audio-repeat:

Occasional sounds
-----------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Wanted
     - Fields
   * - Plays once and is done
     - the default
   * - Continuous
     - ``loop=True``
   * - Every 30 seconds or so
     - ``repeatInterval=30.0, repeatVariance=5.0``

.. code-block:: python

   AudioSource(url=['sounds/distant-thunder.wav'],
               repeatInterval=30.0,      # seconds of quiet between plays
               repeatVariance=5.0)       # ±5 s, so two of them drift apart

The interval is timed from the end of the clip, so a long clip and a short one
leave the same gap of quiet. Both fields are ignored while ``loop`` is set.

.. _api:

The audio engine
----------------

``context.audio`` (:ref:`audio-play`) is the usual way to play a sound. Under
it, each context has one engine, opened the first time it is asked for.
``audioscene.engine_for(context)`` returns it, or ``None`` when sound is
switched off. ``audioscene.attach(context, engine)`` gives a context an engine
made elsewhere, on a device of the caller's choosing (a silent
``omi_audio.device.NullDevice`` for a server or a test), and closes any engine
the context had; ``audioscene.close(context)`` releases it, and so does closing
the context (:meth:`Context.closeServices`).

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Call
     - Does
   * - ``engine.play(source, emitter=None, position=None, forward=(0, 0, -1), gain=1.0, priority=0.0, loop=False, rate=1.0)``
     - Starts a clip, or a file by name. Returns a ``VoiceHandle``, or
       ``None`` when the clip does not decode or the voice pool refuses it.
   * - ``handle.set_gain(left, right)``, ``handle.set_rate(rate)``, ``handle.stop()``
     - Steer a playing sound. Each does nothing once the sound has ended or
       lost its voice.
   * - ``engine.aim(handle, emitter, position, forward)``
     - Re-places a playing sound at a new position. Accepts a ``None`` handle.
   * - ``engine.gains_for(emitter, position, forward, gain)``
     - Returns the two ear gains a sound would get, without playing it.
   * - ``engine.clips.put(name, clip)``
     - Registers a generated clip under a name.
   * - ``engine.master_gain``
     - The application's overall mix level. See :ref:`audio-settings`.
   * - ``engine.muffle``
     - 0 (clear) to 1 (underwater). See :ref:`audio-muffle`.
   * - ``audioscene.describe(context)``
     - Returns a dict for a debug overlay: device, voice count, volume,
       muffle.

.. _audio-settings:

Volume and settings
-------------------

Audio settings are an ``AudioSettings`` node at ``definition.audio`` on the
``ContextDefinition``, and appear under *Sound* in the F10 :ref:`settings
screen <overlayui-settings>`.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Field
     - Environment
     - Default
     - Means
   * - ``audio.enabled``
     - ``OPENGLCONTEXT_AUDIO``
     - on
     - Off opens no device and starts no thread. Use it for capture runs,
       benchmarks and headless builds.
   * - ``audio.volume``
     - ``OPENGLCONTEXT_AUDIO_VOLUME``
     - 1.0
     - The player's volume. Read every frame, so a settings slider takes
       effect at once.
   * - ``audio.voices``
     - none
     - 32
     - How many sounds can play at once, as voices; and, apart from them, how
       many X3D ``Sound`` and ``SpatialSound`` nodes are heard at once.
   * - ``audio.microphone``
     - ``OPENGLCONTEXT_AUDIO_MICROPHONE``
     - off
     - Whether a scene's ``MicrophoneSource`` or ``StreamAudioSource`` may
       open an audio input.

The environment variables are listed with the others in :doc:`environment`.

There are two volume controls, and the mixer uses their product. The settings
screen and a volume key write ``context.contextDefinition.audio.volume``, the
player's volume. The application sets ``context.audio.mix`` once, to how loud
the scene is authored to be. Copying one into the other each frame undoes
every change to the one being overwritten. ``context.audio.volume`` reads
and writes the player's volume.

.. _audio-muffle:

Muffling
--------

``context.audio.muffle`` runs from 0 (clear) to 1 (underwater) and takes the
treble off everything the player hears. It is a blend, so it can be faded in:

.. code-block:: python

   self.audio.muffle = min(1.0, depth_below_surface / 0.5)

:doc:`Water <water>` sets it when the camera goes under the surface. A pure
tone has no treble to remove, so it only gets quieter; a sound with harmonics
or noise in it changes character. The filter's response is in
:ref:`mixer-muffle`.

.. _audio-x3d:

X3D's Sound component
---------------------

X3D's Sound component, VRML97's ``Sound`` and ``AudioClip`` included, plays
through omi_audio's processing graph (``omi_audio.graph``, the Web Audio
model X3D 4 is defined on). Each X3D node is one graph node, made the first
time a frame reaches it. :ref:`x3d-sound` lists every node and how its fields
are read.

.. code-block:: python

   from OpenGLContext.scenegraph.x3dsound import (
       AudioClip, AudioDestination, BiquadFilter, OscillatorSource, PeriodicWave,
       Sound, SpatialSound)

   bell = Sound(
       source=AudioClip(url=['bell.wav'], loop=True),
       location=(0, 1, 0), direction=(0, 0, -1),
       minFront=2.0, minBack=2.0, maxFront=40.0, maxBack=10.0, intensity=0.8)
   pipe = SpatialSound(
       dopplerEnabled=True, referenceDistance=1.5,
       children=[BiquadFilter(type='LOWPASS', frequency=1200, children=[
           OscillatorSource(frequency=110, periodicWave=PeriodicWave(type='SAWTOOTH'))])])
   music = AudioDestination(children=[AudioClip(url=['music.ogg'], loop=True)])

Put a ``Sound`` or ``SpatialSound`` under a ``Transform`` and it is heard
from there. What is heard:

- each enabled ``AudioDestination`` and ``StreamAudioDestination``, not
  placed: what is connected to it is mixed and sent to the device;
- each ``Sound`` and ``SpatialSound`` that no destination reads.

A source in no destination and no ``Sound`` is made and timed but not heard.

Sources and processing nodes run from ``startTime`` until a later
``stopTime``, pause at ``pauseTime`` and resume at ``resumeTime``, as a
``TimeSensor`` does, on the engine's clock. A clip that does not loop, and
whose ``startTime`` plus its duration has passed when it is first seen, does
not play: give it ``loop TRUE``, or set ``startTime`` to the time it should
start. A looping clip that started before it was first heard plays from
where its time has reached.

Two settings bound what a scene can do:

- ``audio.voices`` is how many ``Sound`` and ``SpatialSound`` nodes are heard
  at once. Past it, those ranked lowest are silenced: higher ``priority``
  first, then among priorities above 0.5 the more recently heard, then the
  louder at the listener.
- ``audio.microphone`` lets a ``MicrophoneSource`` or ``StreamAudioSource``
  open an audio input. It is off by default; off, those nodes are silent, no
  input is opened and the log says so once.

An ``Analyser``'s ``frequencyData()``, ``timeDomainData()``,
``byteFrequencyData()`` and ``byteTimeDomainData()`` are the Web Audio
``AnalyserNode``'s, for an application to draw. ``audioscene.sound_graph(context)``
returns the context's ``SoundGraph``; its ``audioNode(node)`` is the graph
node an X3D node plays as.

A shape's ``AcousticProperties`` (on its ``Appearance``) make it a surface
sound meets: a ``Sound`` or ``SpatialSound`` behind it is quieter, and a
listener inside the surfaces hears their room's reverb. In code:

.. code-block:: python

   from vrml.x3d.nodes import AcousticProperties

   curtain = Shape(geometry=Box(size=(4, 3, 0.05)), appearance=Appearance(
       acousticProperties=AcousticProperties(absorption=0.6, diffuse=0.2)))

A fifth of the sound's energy, ``1 - 0.6 - 0.2``, passes the curtain, so
what is heard through it has 0.45 of its gain.
:ref:`x3d-sound` gives the rules, and
``OpenGLContext.audio.acoustics.Acoustics`` answers the same questions for an
application of its own.

``oglc-x3d-sound`` opens a scene using the component's nodes; see
:ref:`audio-demos`.

.. _silence:

Running without sound
---------------------

When ``miniaudio`` is not installed, or no sound device opens (a container, a
machine with no sound card, a device another program holds exclusively), the
engine logs one warning and the application runs silently. Nothing raises and
nothing refuses to start. Scene nodes are driven the same way, so a game
behaves identically on a continuous-integration runner. ``context.audio.play``
returns a voice that is not ``playing`` and logs one warning. Testing a game's
sound without a device is covered in :ref:`audio-testing` and
:ref:`audio-testing-calls`.

.. _audio-demos:

Demos
-----

``oglc-audio-demo`` is a yard to walk around with the arrow keys, with one of
each thing on this page in it:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Key
     - What happens
     - Shows
   * - :kbd:`b`
     - Drops five balls; each bounce thuds, louder the harder it lands
     - :ref:`audio-collisions`
   * - :kbd:`g`
     - Strikes the bell
     - ``AudioSource.play()``, :ref:`audio-events`
   * - :kbd:`space`
     - Fires the player's weapon
     - ``audio.play`` with no place, :ref:`audio-play`
   * - :kbd:`r`
     - Starts or stops a motor whose pitch and level follow its speed
     - :ref:`audio-synth`
   * - walk onto a pad
     - The cave (dark slate, left, with its echo) or the stream (blue tiles,
       right) fades in: each is a zone with a ``ZoneAudio``, and the cave's
       ``ZoneReverb`` gives it the reverb
     - :ref:`audio-areas`
   * - :kbd:`m`
     - Muffles everything
     - :ref:`audio-muffle`
   * - :kbd:`+` / :kbd:`-`
     - The player's volume
     - :ref:`audio-settings`

.. code-block:: bash

   oglc-audio-demo

Its source, ``OpenGLContext/bin/audio_demo.py``, is the working code for each
recipe. The behaviour is in ``AudioYard``, which holds no GL: it is built over a
``Physics`` and an ``Audio``, the window calls ``update(dt)`` to turn the motor
and forwards the keys, the balls' handlers play the thuds, and the render pass
sets the zones' gains and reverb from where the camera is. ``box_gain``, above, is the same thing for an
application that keeps its areas in code rather than as zones.

:doc:`tests/tutorials/world/audio_spatial.py <tutorials/world/audio_spatial>` is the tutorial for
placement: one sound circles you (panning), one is far away (distance), and
one is a cone you can hear only from in front.

Every clip in both is generated at start-up, so neither ships sound files, and
both run silently on a machine with no sound device.

``oglc-x3d-sound`` opens ``OpenGLContext/bin/x3d_sound.x3d``, an X3D 4 document
using the Sound component: a bronze bell (``Sound`` and ``AudioClip``), a
copper pipe circling on a ``SpatialSound`` with Doppler, its oscillator
shaped and filtered, and a steel drum through an ``AudioDestination`` with an
echo, a room, a compressor and an ``Analyser`` raising a meter.
``--microphone`` lets its ``MicrophoneSource`` open the default input.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Key
     - What happens
   * - :kbd:`b`
     - Pauses and resumes the bell
   * - :kbd:`d`
     - The pipe's ``WaveShaper`` on and off
   * - :kbd:`f`
     - Steps the pipe's ``BiquadFilter``: 300, 1200, 4000 Hz
   * - :kbd:`e`
     - The drum's echo off and on
   * - :kbd:`s`
     - Swaps the chimes between the ears (``ChannelSelector``)
   * - :kbd:`l`
     - Heard from the camera, or from the centre of the orbit
       (``ListenerPointSource``)

The scene is ``SoundScene`` in ``OpenGLContext/bin/x3d_sound.py``, which holds
no GL; :doc:`tests/tutorials/world/x3d_sound.py <tutorials/world/x3d_sound>` is the same scene as a
tutorial.

.. _audio-stress:

Measuring a scene's sound
~~~~~~~~~~~~~~~~~~~~~~~~~

``oglc-x3d-sound-stress`` plays ``OpenGLContext/bin/x3d_sound_stress.x3d``
through a silent device and prints what it cost. The document has 128
sounding stations on rings that turn about the listener, between walls and
over a floor with ``AcousticProperties``. The stations take eight forms in
turn, which between them use every node of the Sound component and each of
its modes; interpolators turn the rings, sweep the filters and swell the
gains, so each frame places every sound again.

.. code-block:: text

   $ oglc-x3d-sound-stress
   537 sound nodes, 158 rendered; 128 placed sounds, 32 voices
   first frame     111.10 ms
   each frame        3.90 ms  (worst 76.36)
   each block        5.04 ms  (worst 6.60) of 1764 frames at 44100 Hz, which play for 40.00 ms
   audio thread       13%   of real time (worst block 17%)

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Line
     - What it measures
   * - sound nodes, rendered
     - The X3D sound nodes kept in step each frame, and the graph nodes the
       last block rendered. The mixer renders only the nodes something is
       heard through, so the sounds past the voice budget cost the audio
       thread nothing.
   * - first frame
     - The frame that makes every graph node and reads every clip
   * - each frame
     - Keeping the graph in step with the scene, on the thread that draws:
       the median frame and the slowest. It comes out of the frame's time,
       and grows with the sound nodes whether or not they are heard. The
       slowest is a frame in which Python collected garbage.
   * - each block
     - One block mixed on the audio thread, and how long that block plays
       for. A block that takes longer to mix than it plays for is heard as a
       gap.
   * - audio thread
     - The block's time as a share of what it plays for. The audio thread
       runs Python, so this share of one core is also taken from the thread
       that draws.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Option
     - Meaning
   * - ``--stations N``
     - Measure a document of ``N`` stations in place of the shipped 128
   * - ``--seconds S``
     - Scene time to play, in seconds (default 2)
   * - ``--block FRAMES``
     - Frames mixed at a time (default: what a playback device asks for,
       40 ms of them). A smaller block costs more of real time, since each
       node's work has a fixed part.
   * - ``--rate HZ``
     - Sample rate in hertz (default 44100)
   * - ``--voices N``
     - The voice budget (default ``AudioSettings.voices``, 32)
   * - ``--write DIR``
     - Write the document and the clips it names to ``DIR``, print its path
       and measure nothing; ``oglc-view`` opens it

The scene is drawn in a hidden window on a clock stepped 60 times a second,
so the command needs a GL context and no sound device. From code,
``OpenGLContext.bin.x3d_sound_stress.measure(path)`` returns the same
readings as a ``Report`` for any X3D document with sound nodes, and
``document(stations)`` returns the scene's text at any size.
``SoundGraph.seconds`` is the latest frame's time and ``SoundGraph.nodes``
the X3D nodes it drove, for an application's own overlay.
