Rigged characters
=================

.. rst-class:: introduction

A :doc:`glTF <gltf>` file carries a skeleton and a set of animation clips.
``OpenGLContext.character`` adds what a game needs on top of them: a map from
joints to named bones, several clips playing at once, attachment points for
items such as weapons, and crowds of many animated figures.

.. code-block:: python

   from OpenGLContext.character import CharacterModel

   model = CharacterModel.load('marine.glb')
   model.attach('grip', load_gltf('handgun.glb').group)
   model.play('run', fade=0.2)
   model.layer('upper', mask=model.mask('spine')).play('fire', loop=False)
   ...
   context.animate(model)            # model.update(dt) once a frame
   scene.children = [model.group]    # the renderable root

The bone map, the animation mixer and the attachment points can each be used
on their own. ``CharacterModel`` combines the three over one loaded document,
which is what most programs use.

The clips advance when ``model.update(dt)`` is called with the seconds since
the last frame. ``context.animate(model)`` has the context make that call once
a frame on the engine clock and draw while it runs; it returns a handle whose
``stop()`` ends it, and it takes any object with ``update(dt)`` or a function
of ``dt``. ``context.after(seconds, function)`` makes one call that many
seconds of the same clock from now. A capture's fixed clock steps both the
same way on every run (:doc:`tutorials/core_context/using_clips`). A character
made by ``physics.add_character`` is animated by the physics service, and
needs neither.

.. _characters-bones:

Which joint is which bone
-------------------------

``OpenGLContext.character.humanoid`` maps a document's nodes to the humanoid
bone names of `VRM 1.0 <https://github.com/vrm-c/vrm-specification>`__: the 55
names in ``VRMC_vrm.humanoid.humanBones``, the subset that is required, and
their fixed parent chain. Avatar toolchains already use these names, so many
assets arrive with them.

The bone map comes from the first of these sources that is present:

#. ``VRMC_vrm`` - the file's own bone map. When the file gives one, it is used
   as it is.

#. ``VRMC_vrm_animation`` - the same map in a clip-only document (``.vrma``).

#. The joint names, which is what most content has. All the common naming
   conventions are read: the side can come first or last and can be spelled
   out or abbreviated, a position in a chain can be a number or a word, and
   exporter prefixes are ignored. ``mixamorig:LeftForeArm``, ``forearm.R``,
   ``lowerarm_r`` and ``arm_joint_L_2`` all resolve.

**Some names are ambiguous on their own, so the rig is identified first.**
Unreal's mannequin numbers its spine from one, so ``spine_01`` is the first
segment. Mixamo numbers from zero, so ``Spine1`` is the *second*. The names do
not say which convention they follow, and a rig read the wrong way puts its
chest where its waist should be. A skeleton is therefore first matched
against the rig families in ``humanoid.FAMILIES``. Each family is a set of
names that every rig of that family has, such as ``pelvis`` together with
``clavicle_l``. When a family matches, its own table maps the names. A rig
from a family not listed there is still mapped name by name.

.. code-block:: python

   from OpenGLContext.character import Humanoid

   human = Humanoid.from_scene(scene)     # None if no bone resolves at all
   human.complete                         # every required bone is here
   human.missing                          # the ones that are not
   human.transform('rightHand')           # the scenegraph node for a joint
   human.position('head')                 # where it is, as posed now
   human.mask('spine')                    # the upper body, as node indices
   human.mask('hips', exclude=('spine',)) # the rest

A name that needs a side and has none, such as a bare ``UpperArm``, is not
mapped to a bone, because there is no way to tell which arm it is.

.. _characters-mixer:

Playing several clips at once
-----------------------------

glTF stores clips but does not say how to play two of them together.
``OpenGLContext.character.mixer`` does this with cross-fades, layers masked to
part of the body, and additive layers. None of it is specific to humanoids: it
blends node transforms and morph weights on any model.

Layers
~~~~~~

A layer is a channel of animation with a *mask* (the node indices it may
move) and a weight. Layers are applied in the order they were created, each
blended over the pose built so far. A base layer can animate the whole body
while an ``upper`` layer masked to the arms replaces the pose of those joints
only.

Cross-fades within a layer
~~~~~~~~~~~~~~~~~~~~~~~~~~

Playing a clip on a layer fades out that layer's previous clip over the same
interval. When a layer's weights add up to less than one, as when a clip
fades in with nothing to fade out, the remainder comes from the pose
underneath. A layer therefore eases in from the layer below, not from
nothing.

Additive layers
~~~~~~~~~~~~~~~

An additive layer compares its clip with a reference frame of the same clip
(frame zero by default) and adds the difference. A 20-degree recoil authored
once adds 20 degrees to any aim.

.. code-block:: python

   mixer = AnimationMixer.from_scene(scene)
   mixer.play('run', fade=0.25)                       # the base layer
   mixer.layer('upper', mask=human.mask('spine')).play('fire', loop=False)
   mixer.layer('recoil', additive=True).play('kick', loop=False)
   mixer.update(dt)                                   # once a frame
   mixer.playing                                      # what is contributing

Playing a clip that is already playing keeps its time, so a state machine can
request the same clip every frame at no cost and with no stutter. Pass
``restart=True`` to rewind it instead. A looping track wraps. A one-shot holds
its last frame and sets ``track.finished``.

Blending is computed per node and per animated property, so masks, layer
weights and cross-fades combine without depending on each other.
``mixer.apply()`` poses the model without advancing time, for a capture or a
paused game. ``mixer.apply(adjust)`` calls ``adjust(pose)`` with the blended
translation, rotation and scale arrays (one row per rig slot, indexed through
``mixer.rig.slot_of``) before the pose is written and skinned, so a turned head
or a hand placed on a prop is edited into the pose in place.

``mixer.reset()`` stops every layer at once and restores the rest pose. Use it
when a character respawns. A dead character holds its death pose until
something ends it, and a fade would blend from dying into the next clip,
showing the body easing back onto its feet.

.. _characters-attachment:

Attachment points
-----------------

glTF has no extension for attachment points, and needs none. The Khronos
registry has none ratified, in progress or vendor-supplied, and OMI's nearest,
``OMI_seat``, is for seating an avatar. A node parented to a joint already
follows that joint's animation, so an empty node under the joint, named for
what it holds, works as an attachment point. It is an ordinary node, so every
exporter, importer and validator keeps it.

``OpenGLContext.character.attachment`` reads a name prefix, ``socket_`` by
default (``SOCKET_PREFIX``). A node called ``socket_grip`` under the right
hand is the attachment point ``grip``.

.. code-block:: python

   model.point('grip')            # the Transform to mount on
   model.attach('grip', weapon)   # None if the model has no such point
   model.detach('grip', weapon)

``point()`` looks for a declared attachment point first, then for a humanoid
bone of that name. ``attach('rightHand', weapon)`` therefore works on a model
with no grip point, but places the weapon at the joint rather than at a grip
an artist positioned.

The direction a mounted model faces depends on how that model was authored.
The attachment point is a node with an orientation, and the mounted model is
placed in that node's space.

Where an item is held
~~~~~~~~~~~~~~~~~~~~~

A rig's ``socket_grip`` says *where an item goes*. A node with the same name
inside the item says *where the item is held*: the grip its artist placed,
rather than wherever the item's origin is. ``mounted()`` lines the two up:

.. code-block:: python

   from OpenGLContext.character.attachment import attach, mounted, sockets

   weapon = load_gltf('sniper-rifle.glb')
   attach(sockets(scene)['grip'], mounted(weapon, 'grip'))

Without it, a rifle whose origin is at its balance point hangs from the hand
by that point, fifteen centimetres away, and every game that loads it needs a
table of offsets for each model. With it, the grip is stored in the model once,
and re-modelling the weapon does not move the hand that holds it.

An item can declare several points, such as ``socket_grip`` for the hand and
``socket_back`` for where it is stowed. ``mounted()`` uses the point with the
name it is given, so one file hangs correctly in both places. An item with no
such point is mounted by its origin.

.. _characters-locomotion:

A character on a landscape
--------------------------

A rigged model that runs across ground is four calls after the scene
(:doc:`tutorials/character/character_run`):

.. code-block:: python

   self.sg = sceneGraph(children=[Background(), DirectionalLight(), land_node])
   self.physics.add_ground(land)
   hero = self.physics.add_character(model='hero.glb', animations=CLIPS,
                                     position=(0, 0.2, 0), parent=self.sg)
   self.follow(hero)

``add_ground`` makes the land a static body (:ref:`physics-ground`).
``add_character`` makes a capsule the world stops and steps it every frame
(:ref:`physics-characters`). ``model`` is a ``CharacterModel``, a loaded glTF
scene, the bytes of a ``.glb``, or a path or an http(s) URL, which is fetched
once into the loader's cache. The character wears it in a node of its own, put
at the capsule's feet each frame and added to ``parent`` where one is given. The
model is scaled to the capsule's standing height and set on its base unless
``fit=False``, and turned toward where the character goes unless
``facing=False``. The world collides with the capsule alone: the model's shapes
are not scenery.

``animations`` is a ``ClipMap``, ``'ual'`` for the Universal Animation
Library's names (``ClipMap.ual()``) or ``'guess'`` for the roles found by the
words in the model's clip names (``ClipMap.guess(model)``); the character then
plays its clips for what the capsule is doing, as :ref:`below
<characters-clipmaps>` describes. A map is the way to say a model's own names
and speeds. The fox of the tutorial has three clips:

.. code-block:: python

   FOX = ClipMap(idle='Survey', walk=('Walk', 1.5), run=('Run', 4.0))

A role the map leaves out is not played: a model with no jump clip keeps the
pose of the ground movement in the air. ``hero.addEventHandler('landed',
function=f)`` calls ``f(landing)`` in the frame the character comes down, with
``landing.speed`` in metres a second, and ``'footstep'`` calls ``f(step)`` for
each foot that lands, with the ``foot``, its ``phase`` in the stride, the
``point`` and the ``material`` of the body under it. A material with a
``footstep`` clip plays it where a foot lands on a body of that material
(:ref:`physics-materials`); :doc:`tutorials/character/character_footsteps` crosses
grass and a stone slab. :doc:`tutorials/character/character_jump` makes a sound
at each landing, as hard as the fall.

Characters on a route
~~~~~~~~~~~~~~~~~~~~~

``hero.run_along(course, speed=, mode=, lane=)`` has the character follow a
course: a ``RoadCourse`` (:ref:`roadcourse`), or a list of two or more points,
such as a route from a navigation mesh (:doc:`navmesh`). At each step it moves at
``speed`` metres a second along the line, steering back onto its lane, and the
ground, slopes and jumps stay the controller's. ``speed`` is a number, or a
function called at each step with the seconds since the run began, such as a
pace that rises with the distance run; left out, it is the speed of ``mode``
from the capabilities, which are not changed. ``mode`` is ``'walk'``, ``'run'``,
``'sprint'`` or ``'crouch'``, and the clip map shows that pace. ``lane`` is the
starting lateral offset in metres right of the line (0). ``hero.hop_to(offset,
over=)`` moves to the lane ``offset`` metres right of the line over ``over``
seconds (0.16), ``hero.lane`` is the offset steered toward now, and setting
``hero.speed`` changes the run's speed. At the end of an open course the character stops,
``hero.arrived`` is true and ``'arrived'`` handlers are called with the
character; a closed course goes round for ever. ``hero.stop_running_along()``
gives the moves back to ``set_move`` and the keys.

.. code-block:: python

   route = navmesh.path(hero.position, goal)
   hero.run_along(route, speed=1.8, mode='walk')
   hero.addEventHandler('arrived', self.OnArrived)

   runner.run_along(course, speed=lambda seconds: 6.0 + 0.1 * seconds, lane=-2.0)
   runner.hop_to(0.0, over=0.16)             # one lane to the right

:doc:`tutorials/core_context/using_npc` walks a fox round a wall from corner to
corner; :doc:`tutorials/character/character_trail` runs one along a winding
trail with three lanes.

.. _characters-clipmaps:

Clips from a character's state
------------------------------

A game that moves a character knows its speed, whether it is on the ground and
what it is doing. ``OpenGLContext.character.locomotion`` turns that into clips
on a ``CharacterModel``: idle, walk, run and sprint blended by speed, each
looping clip played at the rate that keeps its feet on the ground, the jump,
fall, landing, slide, swim and knock-down clips when the character is doing
those, and a footstep when a foot lands.

.. code-block:: python

   from OpenGLContext.character.locomotion import ClipMap, Locomotion, LocomotionInput

   model = CharacterModel.load('hero.glb')
   locomotion = Locomotion(ClipMap.ual(), model)
   locomotion.on_footstep(lambda foot, phase: play_step_sound(foot))
   ...
   locomotion.update(LocomotionInput(speed=3.1, vertical_speed=0.0,
                                     grounded=True), dt)      # once a frame
   model.update(dt)                                           # after it

``LocomotionInput`` is the record a game fills each frame, from a physics
character or from its own simulation:

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - field
     - meaning
   * - ``speed``
     - ground speed in metres a second
   * - ``vertical_speed``
     - metres a second, up positive
   * - ``grounded``
     - whether something is under the feet
   * - ``state``
     - ``'standing'``, ``'crouching'``, ``'sliding'``, ``'airborne'``,
       ``'down'``, ``'swimming'`` or ``'flying'``
   * - ``slide_progress``
     - 0 to 1 through a slide
   * - ``landing_speed``
     - the speed it hit the ground at, in the frame it landed; otherwise None
   * - ``crouching``
     - whether the character is crouched
   * - ``dead``
     - plays the death clip over everything else

``update`` returns a ``Settled``: the ``role`` showing most, the share of the
pose each clip has (``clips``, summing to 1), the playback rate of each looping
clip (``rates``), the ``progress`` of a held slide, and the ``footsteps`` of the
frame. A ``Locomotion`` built with no model settles and raises footsteps and
plays nothing, which is how a table of states and speeds is tested without a
window.

Clip maps
~~~~~~~~~

A ``ClipMap`` says which clip does each role. The roles are ``idle``,
``walk``, ``run``, ``sprint``, ``crouch_idle``, ``crouch_walk``, ``jump_up``,
``jump_down``, ``land``, ``slide``, ``fall``, ``swim``, ``down``, ``get_up``
and ``death``. A role is a clip name, a ``(clip name, speed)`` pair or a
``ClipSpec``, and a role left out is not played:

.. code-block:: python

   ClipMap(idle='Idle', walk=('Walk', 1.4), run=('Run', 3.8),
           jump_up='Jump', jump_down='Fall', land='Land')
   ClipMap(run=ClipSpec('Run', speed=3.8, cycle=0.7,
                        contacts=(('left', 0.0), ('right', 0.35)), fade=0.1))
   ClipMap.ual()                  # the Universal Animation Library's names
   ClipMap.guess(model)           # roles found by the words in the clip names

The speed is metres a second the clip was authored for. ``contacts`` are the
seconds into the clip at which each foot lands, ``cycle`` the seconds one cycle
lasts (the model's clip length when left out) and ``fade`` the seconds to fade
into the role (the map's ``fade``, 0.15, when left out). ``rate`` is how
fast a one-shot or held role plays, 1.0 as authored: a roll shortened to fit a
knock-down, a takeoff fitted to a short jump (the looping roles play at the rate
their speed gives, and the slide is held at its progress). ``rate_range``, by
default 0.55 to 2.1, bounds the rate a looping clip plays at.

``ClipMap.ual()`` fills every role the library has a clip for. Its speeds and
foot contacts were measured with ``oglc-gait``: walk 1.0 m/s, run
(``Jog_Fwd_Loop``) 5.7 m/s, sprint 8.3 m/s, crouch walk 0.76 m/s and swim
2.8 m/s, in metres on the library's character. The library has no get-up clip,
and its ``Roll`` plays for a knock-down.

``ClipMap.guess`` splits each clip name into words at underscores, digits and
capitals, and gives a role the clip with the words it names and the fewest
others, so ``Walk_Loop`` fills ``walk`` ahead of ``Walk_Formal_Loop``. A clip
may fill several roles. The roles nothing matched are in ``unmatched`` and the
clips no role took are in ``leftover``. A role named in the call takes the
clip given in place of a guess, which is how the gaps are filled:

.. code-block:: python

   clips = ClipMap.guess(model)
   clips.unmatched        # ('down', 'get_up')
   clips.leftover         # ('Dance_Loop', 'Interact', ...)
   clips = ClipMap.guess(model, down='Interact')

A model with one clip and no name for it calls the clip ``animation0``;
``ClipMap(walk='animation0')`` is its map.
:doc:`tutorials/character/character_animations` maps the fox by guessing and the
Khronos CesiumMan by hand.

``clips.missing(model)`` names the roles whose clip a model lacks. A
``Locomotion`` leaves those roles out and lists them in ``locomotion.missing``.

Blending by speed
~~~~~~~~~~~~~~~~~

The idle is underneath at full weight. The map's walk, run and sprint lie over
it in that order, and a map without one of them uses the next. This is the
blend ``Gait`` makes, and the share of the run in the mix is
``wander.run_share(speed, walk_stride, run_stride)``, the strides being the
speeds the walk and the run were authored to carry: nothing below the walk's
speed, everything above the run's, linear between. The same function sets the
sprint's share between the run's speed and the sprint's.

Below 0.05 m/s a character is standing. From there the walk's share of the idle
rises with speed and reaches 1 where the rate reaches the bottom of
``rate_range``, so a slow walk fades out into the idle and is not played in slow
motion. Each looping clip's rate is the speed over its authored speed, held
inside ``rate_range``. A clip with no speed in the map is measured with
``measure_stride`` when the ``Locomotion`` is made, which costs a few
milliseconds a clip, and multiplied by the scale the model's group is drawn
at, so a model ``add_character`` fits to its capsule is measured in metres. A
clip takes a default (walk 1.4, run 3.8, sprint 6.0, crouch
walk 0.9, swim 1.5 m/s) when it plants no foot or the model has no skeleton.
``Locomotion(clips, model, measure_missing=False)`` skips the measuring.
``locomotion.speeds`` holds the speeds in use.

The locomotion clips share one phase. Every frame the tracks of the walk, run
and sprint are set to the same point in their cycles, so the legs of two blended
clips do not drift apart.

Other roles
~~~~~~~~~~~

These play on an ``action`` layer over the movement, fading in and out over the
role's ``fade``. The first that applies is used:

1. ``death`` when ``dead`` is set, and ``down`` while ``state`` is ``'down'``.
   Leaving ``'down'`` plays ``get_up`` for its length when the map has one.
2. ``swim`` while swimming, at a rate from the speed. ``fall`` while flying.
3. ``slide`` while sliding, held at ``slide_progress`` through the clip. The
   game decides how progress maps to the pose, for instance holding the low
   pose while the slide lasts and rising over its end.
4. While airborne, ``jump_up`` when the vertical speed is positive, ``fall``
   when it is below minus 6 m/s, and otherwise ``jump_down``.
5. ``land`` for the clip's length (0.35 s if unknown) after a frame with a
   ``landing_speed``. The clip shows in full at 6 m/s and above, and at a
   quarter of its weight at 1.5 m/s and below, over the movement beneath.

A crouch eases in and out over ``crouch_idle``'s fade. The ``crouch_walk`` and
``crouch_idle`` clips replace the standing clips in proportion to how far into
the crouch the character is.

Footsteps
~~~~~~~~~

``on_footstep(function)`` registers ``function(foot, phase)``, called with
``'left'`` or ``'right'`` and the fraction of the cycle at which the foot lands.
The phase advances at the playback rate of the clip showing most, while the
character is on the ground and moving, and each landing in the map's
``contacts`` is raised as the phase passes it, so a long frame raises each one
that fell in it. Without ``contacts`` the left foot lands at the start of the
cycle and the right at its half. A clip whose cycle length is unknown raises no
footsteps.

Actions on a layer
~~~~~~~~~~~~~~~~~~

``play_action(name, layer='upper')`` plays a clip once over the movement, on a
layer that moves the joints under the spine, fades the layer out when the clip
ends, and returns the track. Other layers are made the same way, and ``bones``
names which joints they move:

.. code-block:: python

   locomotion.play_action('fire')                       # the arms and spine
   locomotion.play_action('wave', layer='taunt', bones=('rightShoulder',))

It returns None when there is no model or the model has no such clip.

.. _characters-steps:

A character stepped by its game
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``Physics.frame`` steps a character with ``character.framed`` true once for each
fixed step of the world the frame owes, ``1 / tickHz`` seconds each (1/120 s by
default), and animates it once for the frame: a character takes the same steps
as the world (:ref:`physics-characters`). Input given in ``OnIdle`` reaches every
one of those steps. The world takes its steps of a frame first and the
characters theirs after, so a rule that sets a character's move at each step
goes in the character's own handlers rather than the world's:
``character.addEventHandler('before-step', f)`` calls ``f(step)`` with a
``CharacterStep`` of the character and ``step.dt`` at the start of each of its
steps, and ``'after-step'`` at the end, where the handler reads where the step
left it. A move set before a step drives that step, so a game whose rules run
at the world's rate needs no loop of its own. The handlers run for a step taken
by ``character.step(dt)`` as well. A game that steps a character
on a clock of its own sets ``framed`` false and calls ``character.step(dt)`` for
each step and ``character.animate(dt)`` once for the frame, ``dt`` the time of
the whole frame. ``step`` moves the capsule, places the
node and the stand-in the world sees and tells ``landed``. ``animate`` plays the
clips, turns the body and raises the footsteps: it hears the speed the character
covered over the frame (the distance the drawn feet moved since the last animation
over ``dt``, which is steady where the capsule's whole steps are not) and
the hardest landing in any step since it. ``update(dt)`` is ``step(dt)`` and
``animate(dt)``.

``slide(duration, rise, steer=True)``, ``extend_slide(duration)`` and
``end_slide()`` pass to the controller (see :ref:`character`).

A body added with ``blocks_characters=False`` (``physics.add_static(None, proxy,
blocks_characters=False)``) is met by rays, sweeps and overlaps like any other
and is walked through by every character: a hazard the game's rules judge, whose
shape the world still holds for the camera and for a ball that rolls into it.

.. _characters-gait-measure:

Measuring a stride
~~~~~~~~~~~~~~~~~~

``gaitmeasure.measure_stride(model, 'Jog_Fwd_Loop')`` returns the ground speed
of a clip at rate 1, in the model's units a second. It samples the clip and
reads the speed of the lower foot relative to the hips while the foot is
planted, which is the speed of the body. A clip whose hips travel more than
0.05 m/s carries its own root motion, and the speed is that travel.
``measure(model, clip)`` returns a ``Stride`` with the speed, the clip's
length, whether it is root motion and the ``(foot, seconds)`` of each landing.
The model needs a humanoid skeleton with its hips and feet, with +Y up. The
measurement poses the model, and leaves it as its other layers pose it.

``oglc-gait`` prints the same for a file:

.. code-block:: bash

   oglc-gait hero.glb
   oglc-gait hero.glb --clips Walk_Loop,Jog_Fwd_Loop
   oglc-gait hero.glb --all

It measures the clips that ``ClipMap.guess`` gives to the walk, run, sprint,
crouch-walk and swim roles, or those named, or every clip with ``--all``. It
ends with a ``ClipMap(...)`` for the guessed roles carrying the measured
numbers, then the roles with no clip and the clips with no role.

.. _characters-facing:

Facing, the ground and size
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``OpenGLContext.character.facing`` holds what a third-person character's node
needs apart from clips:

.. code-block:: python

   from OpenGLContext.character.facing import Facing, fit_to_height, model_bounds

   facing = Facing(turn_rate=math.radians(540), lean=0.02)
   ...
   pose = facing.update(dt, velocity=velocity, normal=ground_normal,
                        acceleration=acceleration)
   node.rotation = pose.rotation

   low, high = model_bounds(model)
   fit_to_height(low, high, 1.8, base=0.0).place(model_node)

``heading`` is radians about +Y from +Z, as in :ref:`the crowd
<characters-crowds>`. It turns toward ``aim`` (a direction as ``(x, z)`` or
``(x, y, z)``) when one is given and toward the horizontal part of the velocity
otherwise, at ``turn_rate`` radians a second (720 degrees a second by default)
by the shorter way round. A velocity under 0.1 m/s does not turn it. With
``align_to_ground`` (the default) the body is pitched and rolled so its up lies
on the ground normal, easing at ``ground_rate`` (10 a second) and never beyond
``max_tilt`` (50 degrees). ``lean`` is radians of roll per m/s squared of
acceleration across the heading, limited to ``max_lean`` (25 degrees) and eased
at ``lean_rate`` (8 a second); the default of 0 leans nothing. The pose is
``FacingPose(heading, pitch, roll, rotation)``, where ``rotation`` is the
``Transform`` axis-angle of the three together.

``fit_to_height`` returns the scale that makes a model of the given bounds
``height`` tall and the translation that puts its lowest point at ``base``: a
model 3 units tall in a 1.8 m capsule is scaled by 0.6. A model whose bounds
have no height is left as it is. ``model_bounds`` reads the bounds from the
model's vertices in the rest pose and returns None when it has no triangles.

.. _characters-crowds:

Crowds
------

Posing one figure is a few dozen rows of arithmetic: sample the clips, blend
them, compose the skeleton, and build the joint matrices. For so few rows,
most of the cost of a numpy call is the call's own overhead. Posing 250
figures one at a time costs 250 times that overhead, and little more
arithmetic than posing one.

``OpenGLContext.character.crowd.Crowd`` poses all the figures it holds in one
pass. Add the models to it instead of updating each one:

.. code-block:: python

   from OpenGLContext.character.crowd import Crowd

   crowd = Crowd()
   for model in cast:
       crowd.add(model)
   ...
   crowd.update(dt, mode=context)    # once a frame, instead of model.update(dt)

All the figures in a crowd must come from **one loaded document**, so that a
joint index means the same joint in each of them. ``add`` raises
``ValueError`` for a figure whose skeleton is laid out differently. Load the
document once with ``parse_gltf`` and build each figure from it with
``load_gltf(document=…)`` (see :doc:`the loader <gltf>`). The figures then
also share their vertex and keyframe data.

Figures doing the same *kind* of work are computed together: the same layers,
the same masks and the same number of clips, whatever their weights and clock
times. A figure doing something no other figure is doing costs the same as it
would alone. Cross-fades, masked layers and additive layers all batch. A
crowd's result is not an approximation of ``model.update(dt)``: it is the same
arithmetic with an extra figure axis, and the tests check that the two agree.

A crowd blended on a WebGPU or Vulkan device keeps, from one frame to the next,
the palette range each mesh of its figures reads and the bits of each layer's
mask: a frame whose figures and palette ranges are those of the frame before
asks no mesh for its range and works out no mask again.

On a WebGPU context the figures of a crowd are one instanced draw (and one instanced draw into each shadow map), made from columns the pass keeps:
each figure's world matrix, material record, first joint of its range of the joint palette, and the box its shadow is culled by. A frame whose figures
are the shapes of the frame before, in the same state, reads each moved path's matrix, writes the poses that changed as one block of the palette and
makes the records as arrays, which is 5 or 6 Python calls for each figure however the figures are posed. A figure that is given a scoped light
or a generated texture, and a frame with picking, a LocalFog, ClipPlanes or zones, is drawn as a draw of its own.
:ref:`The WebGPU section of the render API page <webgpu-crowd-columns>` has the details.

On a Vulkan device that makes multi-draws the figures are held by the pass's store of static shapes instead: each figure's mesh is on a shared page with
its joints and weights, and the figures of a page whose maps are in the table of textures and whose material mappings and culling agree are one
multi-draw in each pass, whatever their meshes and textures (the hero path's 121 figures are 11).  A frame asks a held figure nothing but where its transform moved it, since the pose is written into the joint palette by the crowd's compute
pass.  :ref:`The Vulkan page <vulkan-static-store>` has the details, and ``OPENGLCONTEXT_STORED_FIGURES=0`` draws them as crowds.

A lighter mesh at range
~~~~~~~~~~~~~~~~~~~~~~~

A character often ships with a second, lighter mesh exported from the same
armature. Both meshes are the same body, so the skeleton, the clips and the
pose are computed once and only the geometry differs:

.. code-block:: python

   model = CharacterModel.load('marine.glb')
   model.add_level('marine_lod1.glb', 25.0)    # lighter beyond twenty-five metres

``add_level`` gives the coarser document's meshes to the skins that are
already being posed, and puts both levels under a VRML97 ``LOD`` (see
:doc:`lod`). The renderer draws the level the distance calls for. A crowd
batches figures by the level each one shows, so the near figures are one
instanced draw and the far ones another. Both levels use the same range of the
joint palette, because they receive the same matrices.

A level whose skeleton does not match the model's, joint name for joint name,
is **refused** with a warning and ``add_level`` returns False. A coarse mesh
posed by the wrong bones looks worse than the fine mesh drawn at a distance.

The parts of the coarse level are paired with the model's by the name of the
skinned mesh node (``body``, ``hair``, ``boots``), with a level number at the end of a name
(``body_lod1``) set aside. A coarse export that leaves a
part out, as a hair mesh painted into the scalp at range, takes the part out of
the far level: the figure draws it up close and not at all beyond ``distance``.
A coarse part with no counterpart in the model refuses the level. Where the
nodes have no distinct names the parts pair in order, and the levels must have
as many. The parts that stand where the first part stands, which is every part
of an export from one armature, are chosen for by one ``LOD`` node under the
first part's node; a part placed elsewhere keeps an ``LOD`` node of its own.

A crowd that walks about
~~~~~~~~~~~~~~~~~~~~~~~~

When every figure plays the same clip on the same clock, a crowd looks like
one figure drawn many times. ``OpenGLContext.character.wander`` gives each
figure its own position, heading and point in its animation, and the renderer
still draws them all in one call:

.. code-block:: python

   from OpenGLContext.character.locomotion import ClipMap
   from OpenGLContext.character.wander import WanderingCrowd

   crowd = WanderingCrowd((-13.0, 13.0, -19.0, -0.5),      # the ground they keep to
                          speed=(0.55, 1.65), scale=0.008,
                          clips=ClipMap(idle='Survey', walk=('Walk', 0.82),
                                        run=('Run', 1.38)))
   for _ in range(150):
       model = CharacterModel(load_gltf(document=document))
       scene.children.append(crowd.add(model))    # the Transform to mount it by
   context.animate(lambda dt: crowd.update(dt, mode=context))   # move, then pose

``clips`` is the ``ClipMap`` a single character's locomotion reads: its idle,
walk and run clips, and the speeds of the walk and the run as the strides
(``Gait.from_clips``). Both speeds are required, since a crowd's strides are
measured. ``gait=`` takes a function of the model that builds its ``Gait``
instead, for a figure that needs several idles or other settings a map does
not hold. :doc:`tutorials/core_context/crowd_demo` is a hundred and fifty of
them.

Each figure walks for a while, stops, does something while stopped, turns
towards a new direction and sets off again. How long each of those lasts, how
fast the figure moves and which way it turns come from a named entropy
stream, per figure. A session run again with the same :doc:`OPENGLCONTEXT_SEED
<environment>` therefore plays out the same way (see :ref:`randomness`). A
figure that reaches the edge of the area turns back inwards.

.. _characters-crowd-contacts:

Figures that meet
^^^^^^^^^^^^^^^^^

Left to itself a field's figures walk through each other. ``physics=`` puts
each of them in a :doc:`physics world <physics>` as a body, and the world does
what the field's arithmetic does not:

.. code-block:: python

   crowd = WanderingCrowd(field, physics=context.physics, radius=0.4, clips=clips)

Each figure is a sphere of ``radius`` metres (default 0.4), so two figures
are held apart at twice that between their centres. The world carries the
sphere at the velocity the figure's heading and walk weight ask for, finds the
contact when two meet, and keeps them from overlapping while they turn. A
figure that was walking into what it touched turns round it, to the side and
away from the other figure by the shortest turn that stops it walking into
the other, and walks on from there; two that meet head-on go round each other
on opposite sides. A figure that was
pushed from behind is not turned, and one that is standing keeps standing: the
walker is the one in the way. Four static walls close the field in, so a
figure pushed by another does not leave it, and one that walks into a wall
turns back.

A body's velocity is steered towards the one the walk asks for, changing by at
most 8 metres a second each second (``CrowdBodies(acceleration=)``), so a
figure ringed by others pushes into them with a bounded speed and the world
holds them apart however crowded the field is. The bodies are dynamic and take
no gravity, no friction and no bounce; the
figures stand on the ground by being placed there (``elevation``), and the
world moves them across it. The contacts come back through the ordinary
:ref:`collision events <physics-events>`, so the crowd works in a world that
steps on its own thread as well as one stepped inline. ``crowd.bodies`` is the
:class:`~OpenGLContext.character.crowdbodies.CrowdBodies` that holds them:
``len(crowd.bodies)`` is the figures, ``crowd.bodies.turned`` the number of
turns away so far, and ``crowd.bodies.close()`` removes the bodies and walls.
A figure's body is made when the crowd first updates after the figure is added.

A context with the default ``colliders='scene'`` also makes bodies of the
scene's own shapes; a crowd in a scene of its own passes
``PhysicsDefinition(colliders='explicit')`` so that the figures' meshes are not
among them. Placing and pushing the bodies costs the render thread about
0.2 ms a frame for 150 figures, in the demo's field.

Without ``physics=`` the same pieces are usable apart: ``Wander.step(dt,
advance=False)`` decides without moving a figure, ``Wander.velocity()`` is the
``(N, 2)`` velocity each figure's walk asks for, ``Wander.settle(positions)``
takes the positions something else has moved the figures to, and
``Wander.redirect(rows, headings)`` turns walking figures to new headings.

Blending idle, walk and run
^^^^^^^^^^^^^^^^^^^^^^^^^^^

A single character driven by its state uses the same blend through
:ref:`Locomotion <characters-locomotion>`.

``Gait`` puts the model's clips in three layers: the idle at the bottom, and
the walk and the run over it. Each figure has its own weights on the three. A
figure at half speed blends the idle and the walk. A figure speeding up blends
the walk and the run. A stopped figure shows the idle alone. The crowd groups
figures by the *structure* of their work, not by their weights, so a field of
figures spread across that whole range still takes a handful of runs, not one
per figure.

When a model has more than one idle clip, a figure moves on to the next idle
each time it stops, so a figure that stops twice does two different things.
Tell the crowd how many idles there are so it can spread them across the
figures:

.. code-block:: python

   WanderingCrowd(bounds, actions=3,
                  gait=partial(Gait, walk='Walk', idle=['Survey', 'Sniff', 'Shake']))

Measuring heading and stride
^^^^^^^^^^^^^^^^^^^^^^^^^^^^

A figure moves along its heading, and heading is measured from **+Z**:
``rotation=(0, 1, 0, heading)`` applied to +Z is the direction it travels. For
a model authored facing the other way, pass ``facing=math.pi`` to
``WanderingCrowd`` rather than changing the heading arithmetic.

Measure both the forward direction and each clip's stride by playing the clip
and watching **the part of the mesh touching the ground**. It moves backwards
under the body at the speed the clip carries the body forwards, so its
velocity gives both the stride and the model's forward axis. The strides set
two things: how fast each clip's clock runs for the speed a figure is
actually moving, so the feet stay planted, and the speed at which a figure
changes from walking to running.

Wrong values make a crowd *moonwalk*: the bodies slide along while their legs
stride the other way. A still frame does not show this, because a stride looks
the same forwards and backwards. ``tests/unit/test_character_wander.py``
checks the demo's numbers: the part of the mesh on the ground must not move
across the ground. The test reads the posed mesh, not a foot bone, so it
works on a quadruped as well as on a humanoid skeleton.

``Wander``, underneath, is a state machine over arrays with a figure axis, in
the same way as the posing above. It holds no clips, no scenegraph and no GL,
and 150 figures cost about 0.05 ms a frame together. Each step reports which
figures ``walked`` and which ``turned``, and only those are written back to
the scenegraph: a figure walking straight ahead has not turned, and a standing
one has not moved. Writing fields on scenegraph nodes is the largest cost of
placing a crowd, so unchanged figures are skipped.

Not every figure every frame
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The largest saving in a crowd is not posing figures whose detail nobody can
see. ``update`` takes a ``budget``: the most figures to pose this frame, taken
in turn so that none is left behind. Each member also has a ``rate`` in poses
per second; 0, the default, poses it every frame.

.. code-block:: python

   member = crowd.add(model, rate=10.0)   # ten poses a second, not sixty
   crowd.update(dt, budget=80)            # at most eighty figures this frame

Clocks always run. A figure posed every third frame is at the right point in
its clip when its turn comes, not three frames behind. A budget or a rate
saves poses, not playback.

``WanderingCrowd.schedule()`` sets the rates from each figure's distance to
the eye. Call it every frame for a crowd that moves, since which figures are
near changes as they walk:

.. code-block:: python

   crowd.schedule(context.platform.position,
                  ((8.0, 0.0),            # inside eight metres, every frame
                   (20.0, 12.0),          # out to twenty, twelve poses a second
                   (float('inf'), 4.0)))  # beyond that, four

``crowd.groups`` is the number of runs of arithmetic the last update took, one
for each set of figures doing the same kind of work, or 1 where the device blended
every figure in one pass. It shows whether the
crowd is batching: 150 figures in 3 runs pay the setup cost 3 times, and in
150 runs they pay it 150 times.

.. _characters-population:

A population of people
~~~~~~~~~~~~~~~~~~~~~~

``OpenGLContext.character.population.Population`` is what a scene holds for people who each do something: stand and breathe, talk, sit,
walk a pavement or ride a road. It takes a model and the node that places it, and gives each figure a clip, a point in that clip and
a rate of its own, so that no two are in step. It poses them through
:class:`~OpenGLContext.character.crowd.Crowd` and moves the walkers with :class:`~OpenGLContext.character.routes.Walkers`; the figures
it holds may be of any build, since it keeps one crowd for each (figures with the same joints at rest and the same inverse bind
matrices share one; ``build_key`` is the key).

.. code-block:: python

   from OpenGLContext.character.animationlod import AnimationLOD
   from OpenGLContext.character.population import Population
   from OpenGLContext.character.routes import Route

   population = Population(routes=[Route.rounded([(0, 0), (0, -30), (12, -30)], radius=2.0)],
                           lod=AnimationLOD(), ground=terrain_height)
   population.add_idle(model, node, 'Idle_Talking_Loop', offset=0.7, rate=0.96,
                       overlays={'phone': ('Phone_Ear', ('rightUpperArm',))})
   population.add_walker(other, other_node, 0, walk='Walk_Loop', idle='Idle_Loop', stride=1.03, pace=1.35, lane=0.5)
   ...
   context.animate(lambda dt: population.update(dt, eye, view, mode=context))    # once a frame

``add_idle`` plays a clip on the figure's base layer from ``offset`` seconds at ``rate`` times its speed. ``overlays`` are further
layers, each a clip over the bones named and everything below them, at full weight. ``add_walker`` puts a figure on a route; ``stride``
is the speed the walk clip carries the body at, which ``gaitmeasure.measure_stride`` reads from the clip, and ``pace`` is the speed the
figure walks at. A figure's clock is ``offset + rate * clock``, so a figure that was left alone is at the right point of its clip when it is
posed again. ``population.advance(seconds)`` runs the walkers forward and poses every figure once, for a still.

Routes and walkers
^^^^^^^^^^^^^^^^^^

A ``Route`` is a line on the ground (x and z, or the centreline of a ``RoadCourse``), open or closed. ``Route.rounded`` cuts each corner
with an arc of a given radius. ``route.sample(stations)`` gives the places and headings at distances along it, ``route.nearest(point)``
the station and the side a point is on, and ``route.clearance(discs)`` the least distance from the line to the edge of any
``(x, z, radius)``.

``Walkers`` holds every figure on the routes as arrays with a figure axis, and ``step(dt)`` moves them all at once, in the native
core of ``native/render_core`` where it is installed and in NumPy where it is not (``OPENGLCONTEXT_NATIVE=off``): 120 walkers take
0.013 ms natively and 0.47 ms in NumPy.

* A figure's feet and the ground go by together. The walk clip plays at ``pace / stride``, the walk is mixed in at a weight ``moving``
  that eases from 0 to 1 over ``fade`` seconds, and the body is moved at ``pace * moving`` in every step, including the steps in which it
  speeds up, slows down or is held back. ``tests/test_cast.py`` of openglcontext-raytrace-demo measures the soles of the roster's figures against the ground
  while they walk and holds them to under 30 per cent of the walking speed.
* Figures going one way along a route do not pass through each other: a figure walks at the speed the gap to the one ahead allows
  (0.7 m of gap is kept, and a figure more than 3.7 m behind is not held back). Figures going opposite ways keep to their own right-hand
  lanes, ``lane`` metres from the line.
* At the end of an open route a figure slows to a stop, waits for a time drawn from ``pause``, turns on the spot at ``turn_rate`` and
  walks back, crossing to its new side at ``side_rate`` metres a second. A route made with ``ends='wrap'`` starts the figure again at its
  other end, for a street longer than the scene. A closed route goes round.
* Heading is measured from +Z, as ``Wander``'s is; ``Population(facing=math.pi)`` turns the node for a model that faces -Z at rest.
* A population answers questions about its rows: ``is_driven(row)`` and ``driven_rows()`` for the figures a route moves,
  ``walker_of(row)`` for a figure's index in ``population.walkers`` (-1 for none), ``is_carried(row)`` for a rider moved by its
  vehicle, and ``track(row)`` for the base-layer track the figure's clip plays on.

Level of detail
^^^^^^^^^^^^^^^

A pose costs the same for a figure a pixel tall as for one that fills the screen. ``AnimationLOD`` gives each figure a rate in poses a
second from its distance to the eye, and ``PoseSchedule`` says which figures are due in a frame from those rates:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Distance from the eye
     - Poses a second
   * - under 12 m
     - every frame
   * - 12 to 30 m
     - 30
   * - 30 to 60 m
     - 15
   * - 60 to 110 m
     - 7.5
   * - beyond 110 m
     - none, the figure keeps its pose

The bands are ``AnimationLOD(bands=((metres, rate), ...), radius=, margin=)``. A figure the view does not reach is not posed either:
``ViewCone.from_camera`` (or ``from_platform`` for a ``ViewPlatform``) makes the six planes of the camera's view, a figure is tested by
a sphere of ``radius`` metres at its middle, and ``margin`` metres (3 by default) let it out of the view before it freezes, so a
figure walking into the picture is already moving. The figures that are due are spread over the frames by a phase each, so figures at
one rate do not pose in one frame, and figures a long frame left behind are due again a quarter of a period to a period later by that phase, so they stay spread.  ``PoseSchedule(budget=n)`` caps the poses of a frame at ``n``, nearest first, with the figures it
leaves out nearer to the next frame's choice.

A figure that is not due costs nothing in Python: its clock, its place and its heading are rows of arrays, and only the figures that are
due are visited, to set the time and weight of their tracks and the place of their node. A node is written only where its place or heading
differs from what it was last written with. A frozen figure's palette is not written and its pose version does not move, so the pass
that draws it finds nothing changed (a shadow map holding it is not drawn again for it). The joint matrices a mesh's bounds are
worked out from are refreshed on the processor when a figure is first posed and then every ``bounds_interval`` seconds (4) it is posed.
At most ``bounds_budget`` figures (2) are refreshed in one update, the ones that have waited longest first; a figure posed for the
first time is always refreshed.

On a device the crowds of one ``update`` dispatch their skeleton passes into one frame that is submitted once
(``gpuskeleton.skeleton_batch``).  On a WebGPU or Vulkan device the crowds whose rigs are laid out alike (figures of
other builds on one skeleton) are blended, composed and written to the palette by one set of dispatches: each crowd's
blend is put off to the end of the batch, and one skeleton holding every crowd's clips, rest pose and skins end to end
runs them together, each figure posed from its own build's rest (``webgpuskeleton._Merged``).  The hero path of
``oglc-showcase`` poses the figures of about seven builds a frame with one set of dispatches. ``Crowd.update(dt, mode=, members=, bounds=)`` takes the figures to pose, so that a caller that has
chosen them pays for those and no others.

On a WebGPU or Vulkan device a population holds the blend of all the crowds of one rig layout as one set of tables
(``crowd.JoinedCrowds``): a row per track with its clip, time and weight, a row per layer and a span of layers per figure. The tables are
made when a figure joins or the clips a figure plays change, and in a frame the population writes the due figures' clip times and walk
weights into them as columns and dispatches them once per rig layout, so no figure's mixer is read. A crowd whose tables cannot be joined
with the others of its layout keeps tables of its own. On OpenGL each crowd has its own tables (``Crowd.play_tables`` and
``Crowd.pose_tables``). A rider's pedals are an additive layer, so on a WebGPU or Vulkan device its time and weight are columns too, from
the distance its vehicle has gone; on OpenGL a rider is posed from its mixer. A figure whose bounds are being refreshed is posed from its
mixer on every API.

Cost
^^^^

Measured on a Radeon 8060S through Mesa, offscreen at 960 by 540 drawn from half that with temporal upscaling, traced shadows, reflections and
occlusion, two shadow cascades and bloom: figures of the roster's twelve builds (10,000 triangles each, 57 or 58 joints, 5 or 6 skinned
meshes), half of them walkers on routes and half playing idle or sitting clips, 90 frames after warm-up, the best of three runs (the card
was shared, and a run that met another process's work is several times slower). *Update* is ``Population.update`` through the wait for its
dispatches; *draw* is the CPU time of the frame's draw call, which holds the pass's work for the figures.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Figures
     - Posed each frame
     - Update (ms)
     - Draw, still (ms)
     - Draw, animated (ms)
   * - 12, level of detail
     - 2.9
     - 1.1
     - 5.1
     - 6.3
   * - 12, all every frame
     - 12
     - 2.0
     - 5.1
     - 6.9
   * - 54, level of detail
     - 11.5
     - 2.3
     - 5.5
     - 11.4
   * - 54, all every frame
     - 54
     - 4.5
     - 5.5
     - 12.9
   * - 150, level of detail
     - 27.5
     - 3.6
     - 5.3
     - 14.2
   * - 150, all every frame
     - 150
     - 9.3
     - 5.3
     - 17.9

The camera looks along a line of figures 4 to 100 metres off. The device's compute passes take 0.05 to 0.3 ms from the last write to the end of the
frame at every count, so the update is the processor's cost of choosing the figures, setting their tracks and recording their dispatches.
The level of detail halves the update at 12 figures, and takes a 150-figure crowd's from 9.3 ms to 3.6. The draw column is the pass's: a still
scene's walk is kept from frame to frame and the frame's draws are recorded once, and a frame in which any palette changes is planned
again, for the shadow maps that hold the skinned figures and the instanced groups they are drawn in (a group for each mesh of each build: 66 for 54
figures). That work follows the number of groups and figures, and is the same whether one figure is posed or all of them.

A crowd in a street
^^^^^^^^^^^^^^^^^^^

``tests/helpers/_crowd_street_harness.py`` measures a population in a lamp-lit street, offscreen, on GL and on Vulkan::

    python tests/helpers/_crowd_street_harness.py vulkan 200 40 size=3840x2160 levels=DIR level_distance=12

The street is 120 metres of lane between two rows of houses with 60 point lamps (two of them, near the camera, cast shadows), a moon
with cascaded shadows, and the slice settings of the hero town (volumetric fog, weather, bloom, temporal upscaling from half the size,
screen-space reflections, traced occlusion). The figures are the roster's twelve builds, 60 percent of them walking two lanes and the rest
idle, with the pose rate of ``AnimationLOD``. The roster is the ``.glb`` files in ``<application data>/OpenGLContext/showcase/figures``,
which the showcase writes. A machine without that folder gets a synthetic rig of 57 joints and 4096 vertices (``figures=synthetic`` asks for
it), whose numbered joints have no humanoid skeleton for ``gaitmeasure`` to sample, so its walkers take a fixed stride of 1.3 metres a
second. The report's ``provenance`` gives ``figures`` (``roster`` or ``synthetic``) and ``stride`` (``measured``, ``fixed`` or ``none``). ``levels=DIR`` gives each build the coarser mesh of the same name in ``DIR``
(``level_distance`` metres off, 1,000 triangles against 10,000). The report gives the update and the CPU time of the draw, the sustained
frame time with the wait for the device, the GPU time of the frame, and for GL the CPU time of each stage. ``capture=FILE.npy`` saves the
last frame, which is how two builds of the engine are compared by what they draw. ``profile=FILE`` writes a ``cProfile`` of the timed frames.

Measured at 3840 by 2160 drawn from half that, on a Radeon 8060S (RADV for Vulkan, radeonsi for GL), 1,000-triangle levels past 12 metres, the
frame in milliseconds:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Figures
     - GL frame
     - GL stages: shadows, opaque
     - Vulkan frame
     - Vulkan GPU
   * - 0
     - 5.1
     - 0.3, 0.8
     - 4.5
     - 4.0
   * - 50
     - 20.0
     - 8.6, 7.2
     - 6.9
     - 4.4
   * - 100
     - 23.5
     - 11.2, 6.8
     - 8.2
     - 4.9
   * - 200
     - 35.3
     - 17.8, 9.6
     - 12.4
     - 5.2
   * - 300
     - 49.3
     - 25.6, 12.6
     - 17.4
     - 5.5
   * - 400
     - 67.0
     - 35.3, 17.4
     - 23.4
     - 5.8
   * - 1000
     - 149.0
     - 85.9, 36.5
     - 64.9
     - 7.3

The GPU is not what limits either API at these counts: the GPU time of a frame is under 11 ms at 1,000 figures. The frame is the main thread's.
On Vulkan each figure past the first hundred costs about 0.045 ms of the main thread, spread over the figure's
level choice, pose, placement and shadow planning; 60 frames a second holds to about 280 figures. On GL the first figures cost the most: with
nothing moving the shadow maps of the lamps and the street are kept, and a walking figure makes the casters change each frame, so the maps are
drawn again. Past that each figure costs 0.13 ms (the instanced draws of a build's meshes into each shadow view and the lit pass), and 60 frames
a second holds to about 35 figures.

The mesh of 10,000 triangles for every figure costs the GPU about 2 ms more at 200 figures (Vulkan 7.3 ms of GPU time against 5.2, GL 8.6
against 7.0) and the main thread nothing.

Past a light's radius nothing is lit, so a point light's cube is drawn from the casters inside the radius and is drawn again only
when one of them moves or changes pose; a crowd far from the lamp leaves its cube as it is.

.. _characters-figure-table:

The Vulkan pass keeps its stored figures as columns, so the per-frame questions of a crowd (which figures were posed, which moved, which
shadow casters need new bounds) are answered for every figure at once rather than by asking each mesh.  ``SKIN_STATE``
(``OpenGLContext.scenegraph.skinstate``) holds each skinned mesh's pose count and its computed-on-the-GPU flag in two arrays,
written by ``set_skin_matrices``, ``skin_from_gpu`` and ``release_skin_palette``; a mesh's ``skin_slot`` is its row.  The static store's
``figures()`` lists the stored figures with their slots, and the pass compares the pose counts of all of them with the counts it last
posed from in one array comparison.  The shadow casters of the figures take their world matrices from the store's column and key
on the bytes of the world and count columns.

Where ``opengl_render_core`` is installed, the corners of every figure's box in the world and the test of each box against each shadow
frustum run in the native core (``world_corners`` and ``boxes_inside``); both give exactly the numbers of the NumPy code that serves as
the fallback where the core is absent or ``OPENGLCONTEXT_NATIVE=off``.

Clips made in code
^^^^^^^^^^^^^^^^^^

``OpenGLContext.character.proclips`` makes clips for what a file's clips do not carry. ``constant_pose(model, name, {bone: quaternion})``
holds joints at rotations, played over a mask of them at full weight (a hand held to the ear), and ``swing(model, name, {bone: (axis,
amplitude, phase)}, period)`` is a loop of joints turning about axes, played on an additive layer over the pose beneath (legs pedalling).
Both register the clip on the model's mixer, where a crowd reads it with the clips of the file. A crowd reads the clips of its first
figure, so a clip made for one figure is made for every figure of its build.

Riders
^^^^^^

``population.add_rider(model, node, base=, pedal=, legs=, wheels=, ...)`` seats a figure on a vehicle. The pedals turn once for each
``metres_a_turn`` of travel and stop when the vehicle does, and each wheel node turns about x by the distance over its radius. With
``route=`` the vehicle is ridden along it at ``pace``; without one something else moves the node (a ``PositionInterpolator``, say) and the
speed is read from where the node goes.

.. _characters-demo:

Seeing it work
~~~~~~~~~~~~~~

.. figure:: images/demos/crowd_demo.jpg
   :alt: A hundred and fifty copies of one rigged model spread across a plain, each at a different point in a walk, a run or a stop

   :doc:`python tests/tutorials/core_context/crowd_demo.py <tutorials/core_context/crowd_demo>` - 150 copies of
   one rigged glTF model, each crossing the field on its own, posed by a
   single ``Crowd`` and drawn as one instanced call. Press ``s`` to switch the
   distance scheduler off and on and see how many figures the frame poses;
   press ``b`` to cap the count at eighty a frame. The model is ``Fox`` from
   the Khronos sample catalogue, with 26 joints and three clips, fetched once
   into the on-disk asset cache.

What it prints every sixty frames, from the camera it starts with:

.. code-block:: text

   150 figures  scheduler ON  posed 37.5 of 150 per frame, in 3 runs
       87 walking, 31 running, 4 turning, 28 standing
       96 shapes -> 2 draws (95 instanced in 1 group)

The shader skins the bodies, so all 150 share the same rest-pose vertices and
are drawn in one instanced call; the second draw is the ground. The shadow
pass batches them the same way and reads the same joint palette, so each
shadow matches its body's pose. At that moment, 96 of the scene's 151 shapes
pass frustum culling. With the scheduler off, every figure is posed every
frame, the count reads 150.0, and the picture is the same. See
:doc:`instancing` for how shapes are batched.

Building a crowd from one loaded model, without wandering:

.. code-block:: python

   from OpenGLContext.character.crowd import Crowd
   from OpenGLContext.character.model import CharacterModel
   from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
   from OpenGLContext.scenegraph.basenodes import Transform

   document = parse_gltf('marine.glb')     # parsed and decoded once for all of them
   crowd, children = Crowd(), []
   for index in range(150):
       figure = CharacterModel(load_gltf(document=document))
       figure.play('walk')
       # a different point in the stride, so no two walk in lockstep
       figure.mixer.layers[0].tracks[0].time = (index * 0.131) % 2.0
       crowd.add(figure, rate=12.0 if index > 40 else 0.0)
       children.append(Transform(translation=(index % 15 - 7.0, 0, -(index // 15)),
                                 children=[figure.group]))
   ...
   crowd.update(dt, mode=context)          # once a frame, for all of them

.. _characters-ragdoll:

Ragdolls
--------

``OpenGLContext.character.ragdoll`` gives a rigged character a ragdoll for a
skeleton (:ref:`physics-ragdolls` is the physics side).

.. code-block:: python

   from OpenGLContext.character.ragdoll import RagdollFigure

   model = CharacterModel.load(sample_model_url('CesiumMan'))
   model.play('animation0')
   figure = RagdollFigure(context.physics, model, mode='powered',
                          mass=70.0, root_force=6000.0, root_torque=2000.0)
   context.animate(lambda dt: (figure.update(dt), figure.draw()))
   ...
   figure.ragdoll.hit('chest', (0.0, 0.0, -60.0))       # N s
   figure.following = False
   figure.set_mode('limp', 0.3)                         # falls over 0.3 s
   figure.following = True
   figure.set_mode('kinematic', 1.0)                    # gets up over 1 s

``RagdollRig.from_model(model)`` (or ``RagdollRig.build(mixer, bones)``)
chooses the bones: ``DEFAULT_BONES`` of the humanoid bone map (hips, spine,
chest, head, upper and lower arms, hands, thighs, shins and feet) where the
model has them. Every other joint rides its nearest chosen ancestor at its
rest offset: fingers, twist joints, a short neck. A joint between two chosen
bones spanning ``bridge`` metres (0.12) or more becomes a bone too, so an arm
whose upper joint the bone map does not name still bends at the shoulder; a
limb chain the names give out of order is put in the hierarchy's order. Each
capsule runs to the first chosen child; a hand, foot or head runs along the
skin weighted to it, or to its first child joint. Its radius is the 60th
percentile of the distances of the skin's vertices from the bone's axis
(0.02 to 0.25 m). Masses follow each role's share of the body (``MASS_SHARES``,
Dempster's segment fractions) scaled to ``mass``. Joint limits are
``HUMANOID_LIMITS`` by role, turned into each joint's frame by the figure's
left-right axis, or a document's own HAnim Euler limits
(``limits={'head': (llimit, ulimit)}``, through ``limits_from_hanim``).

The arithmetic is in the world: ``placement`` is the world matrix of the
document's root, so a document in centimetres or turned Z-up makes a ragdoll
in metres with Y up. ``RagdollFigure.update(dt)`` advances the mixer
(``AnimationMixer.advance``) and, while ``following``, sends the blended pose
(``AnimationMixer.blended_pose``) as the ragdoll's target in one batch.
``draw()`` reads every bone in one ``physics.poses`` call and writes the skin
matrices (``AnimationMixer.reskin_from``) and the ``Transform`` of each joint
the clips drive (``AnimationMixer.write_joints_from``), so a weapon hung on a
hand follows the ragdoll. The model's own ``update`` is not called while a
figure drives it. The ragdoll starts standing in the animation's pose at the
moment the figure is made.

A death is ``knock_down``:

.. code-block:: python

   figure = RagdollFigure(physics, model, rig=shared_rig.placed(world_matrix),
                          mode='kinematic', queryable=False)
   figure.knock_down(impulse=direction * 110.0, point=hit.point,   # N s
                     velocity=running_velocity, blend=0.25)       # m/s, s

It switches a kinematic ragdoll to powered, adds ``velocity`` to every bone,
puts ``impulse`` on the bone nearest ``point`` (or ``bone``, or the root),
and fades the motors to limp over ``blend`` seconds while the figure still
follows its animation, so a death clip shapes the start of the fall. After
the blend the figure stops following; ``update`` then costs nothing and
holds the pose the riding joints (fingers, toes) were in. ``settled`` is
true once every bone is asleep; a settled figure, or one whose ragdoll was
removed, keeps the pose it last drew and ``draw`` writes nothing more. After
``knock_down`` (or ``set_mode`` to powered or limp) each bone reports its
``wake`` event to the figure, so a settled figure's ``draw`` reads nothing
from the world until a bone wakes; six settled figures draw in 0.001 ms a
frame. Turning on those events turns on the world's sleep and wake events.

``RagdollRig.placed(matrix)`` is the rig for another figure of the same
document, its bones and spec shared, so a cast builds the rig once per
build. A figure in a :class:`~OpenGLContext.character.crowd.Crowd` is taken
out of it (``crowd.remove(model)``) while a ragdoll drives it, and put back
afterwards; ``Crowd.remove`` hands the meshes' joint palettes back from the
crowd's compute shader, so the matrices ``draw`` writes are the ones drawn.

``RagdollBudget(limit)`` caps how many figures stay simulated.
``admit(figure)`` counts one in and freezes the oldest past the limit
(``figure.remove()``: out of the world, holding its last pose), returning
those frozen; ``release(figure)`` stops counting one its owner removed;
lowering ``limit`` freezes the oldest at once, and a limit of 0 freezes
each figure as it is admitted. A ragdoll costs the world thread its bones
in each tick and the render thread one bulk read and one skin write a
frame until it settles: ten falling at once measured 0.002 to 0.014 ms a
tick of world-thread ragdoll time, 0.35 to 0.8 ms a frame of physics step
and 0.8 to 1.2 ms a frame of drawing after their 0.25 s blend (5.9 ms a
frame during it), in ``physics.deformable_costs()`` and the overlay's
physics section.

The X3D ``Ragdoll`` node (:ref:`x3d-cloth-ragdoll`) does the same for a glTF
character a document names. ``oglc-ragdoll`` is the demo.

.. _characters-ragdoll-fall:

A character that falls as a ragdoll
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``CharacterRagdoll`` hands a physics character's body to a ragdoll when it
falls and back to its animation when it gets up. The ragdoll exists only in
between; a character on its feet holds none and does no ragdoll arithmetic.

.. code-block:: python

   runner = physics.add_character(model=model, animations='ual', ragdoll=True)
   ...
   runner.ragdoll.fall(impulse=(0.0, 0.0, 45.0), bone='leftLowerLeg')   # tripped
   ...
   rest = runner.ragdoll.rest()          # where the body lies, and how fast it still moves
   runner.ragdoll.recover(blend=0.6)     # the capsule stands there, still knocked down
   ...
   runner.get_up()                       # when the game's rules say so

``add_character(ragdoll=True)`` builds the bones from the model as fitted to
the capsule (a ``RagdollRig``, which reads the skin and takes milliseconds);
``ragdoll=rig`` uses a rig built before, so a game making a character for each
round builds the rig once (``character.ragdoll.rig``). ``CharacterRagdoll(character,
rig)`` does the same for a character made without it.

The capsule decides where the character is, and the ragdoll is what is drawn:

- ``fall(impulse, bone, point, velocity)`` knocks the character down and starts
  a ragdoll in the pose the figure was last drawn in, each bone moving at
  ``velocity`` (the capsule's velocity by default), struck by ``impulse``
  (N s) on ``bone`` at its centre of mass or at the world ``point``. The motors
  hold the pose of the fall for ``powered`` seconds (0.12) and let go over
  ``limp_blend`` (0.2), and the body tumbles under the world's gravity against
  every body in the world; characters pass through its bones. Falling again
  while down strikes the same ragdoll.
- ``rest()`` returns a ``RagdollRest``: ``feet``, the ground under the pelvis
  (bodies characters walk through are not ground); ``heading``, from the
  pelvis to the head in the ``Facing`` convention; ``speed`` of the pelvis
  (m/s); and ``pelvis``.
- ``recover(blend, place=True)`` removes the ragdoll, stands the capsule at
  ``rest().feet`` (with ``place``), which it returns, and draws the figure
  blending from the body's last pose to the animation's over ``blend``
  seconds, bone by bone in the world (smoothstep weights). The character stays
  knocked down until ``Character.get_up``; a get-up clip the locomotion plays
  while the character is down (the ``down`` role) keeps its time through the
  fall, so a game times the blend to meet the clip where it rises.
- ``park()`` removes the ragdoll and ends the blend at once;
  ``Character.remove`` parks it.

While a ragdoll or a blend draws the figure, ``Character.animate`` calls
``CharacterRagdoll.draw`` in place of the model's ``update``: the clips
advance, the character's node follows the body (the pelvis across, the lowest
bone up, so the model's bounds stay around it), and joint transforms are not
written. On the first frame of a fall the bones are where the figure was drawn,
moving at the capsule's speed, and the last frame of a blend is the
animation's pose, so neither end of the fall moves the figure by more than a
frame's travel. The bones start at the capsule's last step rather than at the
drawn place a part step behind it, because the world's bodies are drawn a part
step behind too.

Costs, measured in the hill runner on the frame the runner trips: the fall
itself (one ``blended_pose``, the bones' poses, ``add_ragdoll``) takes about
1.3 ms on the render thread, and the world's first ticks with the new ragdoll
about 0.4 ms more. The Jolt settings of a spec are made once and kept while
the spec is unchanged. Each frame of the fall reads the bones in one call.

.. _characters-skinning:

Where the skinning happens
--------------------------

Linear-blend skinning computes the same short sum for every vertex of a body:
four joint matrices, weighted. It runs in the **vertex shader** by default, so
the only data sent to the GPU each frame is the joint palette, one matrix per
joint. For a crowd that is a few kilobytes, rather than a few megabytes of
deformed vertices. ``OPENGLCONTEXT_GPU_SKINNING=0`` (or the ``gpuSkinning``
setting) deforms the vertices on the CPU instead. The CPU path is the
reference the shader path is tested against, and it is used on a driver with
no texture unit free for the palette.

The Vulkan and WebGPU vertex shaders carry a normal by the cofactor of the blended joint matrix's 3 by 3 part, which is its inverse
transpose up to a scale, so a joint scaled unevenly (stretching a limb along one axis) turns the normal as it turns the surface.
Tangents are carried by the matrix itself.

Because the shader does the skinning, the vertex arrays of a skinned mesh hold
the **rest pose** for the life of the context. To get the posed vertices, for
example to measure a reach or to test a pose, call:

.. code-block:: python

   mesh.posed_positions()      # where the pose put them, whichever side skins
   mesh.skin_matrices          # the joint matrices of that pose, read-only
   mesh.skin_pose()            # (the matrices, skin_version) with no view made: what a
                               # renderer asks of every figure of a crowd each frame

``mixer.writable_slots()`` lists the rig slots whose joints the pose is written
back to: every driven joint under ``mixer.pose_write = 'all'`` (the default),
and under ``'exposed'`` only those something outside the rig reaches, plus any
``mixer.observe(node)`` named.

Bounds are computed from the joints, not from the rest vertices, so a figure
whose animation carries it away from where it was modelled is still bounded
where it is. ``mesh.posed_extent()`` answers the low and high corners of that
box, from one small matrix product over the joints (None for a mesh with no
pose, or one that morph targets, a surface deformer or a simulation move as
well as its joints, which is bounded by its vertices instead).

Where the driver has compute shaders (``ARB_compute_shader``, which many GL
3.3 drivers expose), a crowd also builds the **skeletons and the palettes** on
the GPU. Each frame it uploads the pose, 48 bytes per joint, and two
dispatches write the palettes into the buffer the skinning shader reads.
Nothing is read back. ``OPENGLCONTEXT_GPU_SKELETON=0`` keeps this work in
numpy, as happens on a driver without compute shaders, and for a rig with a joint that is a matrix (a sheared or
mirrored ``MatrixTransform``), which the pose of translation, rotation and scale cannot carry. The two results agree
to single precision, which is the precision the palette is stored in.

The **clips** can be sampled on the GPU as well. For a figure playing plain
clips with nothing attached to its joints, the whole pose is computed there
from the keyframes. The clips are uploaded once, and each frame sends only
what each figure is playing: a clip, a time and a weight per track, sixteen
bytes. 250 figures then cost about a millisecond of CPU time together. All
three glTF interpolation modes are supported, including cubic spline, as are
cross-fades and masked layers. The WebGPU and Vulkan blend also applies
additive layers; on OpenGL a figure with an additive layer is blended in numpy.
So is a figure whose clips drive morph weights, with the same result, more
slowly. ``OPENGLCONTEXT_GPU_BLEND=0`` blends every figure in numpy.

A device blends the figures of an update in one pass whatever each is playing, since the blend reads each figure's layers and tracks from tables: the
figures of a crowd that walk, stand and play a layer of their own are one set of tables, one compute pass and one submission, not one of each for every
kind of work.  A figure whose joints the scene reads is posed in a set of its own, a crowd that cannot be blended together is asked again after
``Crowd.TOGETHER_PAUSE`` (30) updates, and an update that refreshes the joint matrices the bounds are made from is posed set by set.

On a WebGPU context (``api='webgpu'``) and a Vulkan one (``api='vulkan'``) the
same work runs in the device's compute passes (``shaders/slang/pose_blend.slang``,
``skeleton_world.slang``, ``skeleton_palette.slang``) over the same tables and with the same dispatches,
and the palettes are written into the device's joint palette, the storage
buffer the skinned vertex stage reads (:ref:`webgpu-skinning`). A crowd is
given the context in ``update(dt, mode=context)``, as on GL, and chooses the
implementation by the context's API. ``OPENGLCONTEXT_GPU_SKELETON=0`` and
``OPENGLCONTEXT_GPU_BLEND=0`` switch it off in the same way. The blend binds ten
storage buffers to one stage, so a device that allows fewer than ten
(``Device.storage_stage_limit``) keeps the blend in numpy and composes the
skeletons on the device. A pose is held to the numpy pose to 1e-5 and a palette
to 1e-5, as on GL.

Figures of one build that share their rest-pose geometry are drawn as a single
instanced call, each instance using its own range of the palette, so a crowd
takes a handful of draws, not one per figure. On WebGPU the figures share one
mesh on the device and the draw is made from a table of their matrices, with no
draw object for each figure; their shadows are one instanced draw in each shadow
map, each instance carrying its figure's first joint and its figure's box for the
map's culling. A crowd whose skeleton is on the processor writes its figures'
palettes in one write each frame. The environment variables above
are listed with the others in :doc:`environment`.

Performance
~~~~~~~~~~~

Measured on an RTX 3060 Ti, rendering offscreen, with 57-bone rigs, about
four thousand skinned vertices and 23 clips each, every figure on its own
clock and all of them on screen.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Figures
     - Animation
     - Drawing
     - Frame
   * - 100
     - 0.8 ms
     - 2.7 ms
     - 283 fps
   * - 250
     - 1.3 ms
     - 6.8 ms
     - 124 fps
   * - 500
     - 2.4 ms
     - 14.1 ms
     - 61 fps

At these counts, the drawing time is mostly the GPU filling pixels, because
every figure is on screen and large, not work done by the engine. The CPU-side
cost of a 250-figure frame is 12 ms of the 20. The benchmark is
``tests/helpers/_crowd_perf_harness.py``, which takes a figure count and
reports the split.

.. _characters-sheets:

Contact sheets of every clip
----------------------------

``oglc-character-sheet`` renders a model's clips as contact sheets: one sheet
per clip, with a row for each of four views and a column for each moment of
the clip, the last column at its end. A bad silhouette, a foot through the
floor or an arm through the ribs is easy to see on a sheet and easy to miss
while scrubbing through one clip at a time.

.. code-block:: bash

   oglc-character-sheet marine.glb --out sheets/
   oglc-character-sheet marine.glb --out sheets/ --clips walk,run --phases 8
   oglc-character-sheet marine.glb --out sheets/ --hold grip=handgun.glb

``--hold`` mounts a model on an attachment point, so a firing animation is
reviewed with the weapon in the hand. The command also writes an ``overview``
sheet and an ``index.html`` that shows the whole set on one page.

Sheets are drawn through the ordinary :doc:`PBR pass <pbr>` into a hidden
window, so they show what a game renders.

What a model should carry
-------------------------

The clip names are the game's choice; nothing here requires a particular set.
A model does need:

- a skeleton whose joints resolve (see :ref:`characters-bones`);
- clips whose loops close, and one-shots that end in the pose the game will
  hold;
- an attachment point for anything it is meant to carry.

twig-bb's ``CHARACTER-RIG.md`` is an example of such a contract, and
``grass-clumps/character.py`` in the OpenGL-dev workspace generates a model
that meets it.

.. _characters-hanim:

X3D humanoids (HAnim)
---------------------

An X3D document's ``HAnimHumanoid`` (ISO/IEC 19774, HAnim 1 and 2) is drawn,
skinned and animated by the engine's skinning, with no code of its own:

.. code-block:: python

   from OpenGLContext.loaders.loader import Loader

   scene = Loader.load('JoeKick.x3d')
   humanoid = scene.getDEF('Joe_Kick')
   humanoid.joint('l_shoulder').rotation = (0, 0, 1, 1.2)   # the skin follows
   humanoid.joint('l_ankle')       # aliases and HumanoidRoot resolve too

The skeleton is a hierarchy of transforms. An ``HAnimJoint`` or ``HAnimSite``
is drawn as a ``Transform`` of its children (``center``, ``rotation``,
``translation``, ``scale`` and ``scaleOrientation`` as a Transform reads
them), and an ``HAnimSegment`` as a group of the shapes that make that part of
the body. A joint's children may also hold sites and other nodes, such as the
marker boxes some exported humanoids carry; all of them are drawn. The
humanoid's own fields place the whole figure. Its ``joints``, ``segments`` and
``sites`` lists name nodes the skeleton holds and draw nothing again;
``viewpoints`` that the skeleton does not already place are drawn at the
humanoid's origin.

The skin is every shape whose ``IndexedFaceSet`` (or triangle or quad set)
reads the humanoid's ``skinCoord``. Each is drawn as a skinned
:class:`~OpenGLContext.scenegraph.pbrmesh.PBRMesh`
(:mod:`OpenGLContext.scenegraph.hanim`, through
:mod:`OpenGLContext.scenegraph.coordinatedeform`), in the vertex shader where
the renderer skins there and on the CPU otherwise (:ref:`characters-skinning`).
The document's points are not rewritten.

- Each joint moves the points its ``skinCoordIndex`` lists by its
  ``skinCoordWeight``, as X3D says: a point is posed at
  ``v + sum(weight * (M v - v))``, where ``M`` is the joint's binding matrix
  times its transform in the humanoid's coordinates. The weights need not sum
  to one; what they leave out keeps the point where it is. An index with no
  weight beside it moves its point wholly.
- The renderer reads four influences a vertex, the part left at rest counting
  as one. Where more joints reach a point, the four heaviest are kept and
  scaled to the whole. Weights within 0.5% of one are read as one
  (``character.hanim.WEIGHT_TOLERANCE``).
- ``jointBindingPositions``, ``jointBindingRotations`` and
  ``jointBindingScales`` give each joint (in ``joints`` order) a binding matrix
  that scales, turns and then moves a point before the joint does; a joint
  past the end of the lists binds at the identity. ``skinBindingCoords`` and
  ``skinBindingNormals``, where they hold one value per skin point, are the
  rest pose the joints pose instead of ``skinCoord``'s own points.
  ``skeletalConfiguration`` is kept; every configuration is skinned by these
  rules.
- An ``HAnimDisplacer`` on a joint or the humanoid adds its ``displacements``
  times its ``weight`` to the skin points its ``coordIndex`` lists, before the
  joints pose them; one on a segment moves the points of that segment's
  ``coord`` in the shapes reading it.
- The skin's bounds follow the pose: the culling and the bounds of the
  humanoid are worked out again whenever a joint or a displacer weight
  changes, from a sphere about each joint's own points carried by the joint.
- A skinned shape is drawn by itself, not in an instanced group.

Joints are fields, so the ``OrientationInterpolator`` and
``PositionInterpolator`` routes most HAnim documents animate with work as they
do on a ``Transform``. Two nodes animate a humanoid themselves, polled on the
engine's clock in each context the humanoid is drawn in:

- ``HAnimMotion``, in the humanoid's ``motions`` and enabled by
  ``motionsEnabled``, plays BVH-style data: ``joints`` names a joint for each
  group of ``channels`` (``Xposition`` to ``Zrotation``, ``Xscale`` to
  ``Zscale``; rotations in degrees, composed in the order listed), and
  ``values`` holds every channel of every joint frame by frame. It plays while
  ``enabled``, ``frameIncrement`` frames each ``frameDuration`` seconds, from
  ``startFrame`` to ``endFrame`` (the last frame where ``endFrame`` is not after
  ``startFrame``), again from the start where ``loop`` is true; between frames
  the joints are interpolated. ``next`` and ``previous`` step by
  ``frameIncrement``, and setting ``frameIndex`` moves there. ``frameIndex``,
  ``frameCount``, ``cycleTime`` and ``elapsedTime`` are sent as it plays. A
  group whose ``channelsEnabled`` entry is false, or named ``IGNORED``, drives
  nothing.
- ``HAnimPose``, in the humanoid's ``children``: ``commencePose`` or
  ``set_startTime`` moves each joint the pose holds (by ``name``) to the pose
  joint's translation, rotation and scale over ``transitionDuration`` seconds,
  sending ``isActive``; ``set_fraction`` sets how far along that move the
  joints are; ``resetAllJoints`` moves every joint back to the values it had
  when the humanoid was first read. A pose with no joints resets them all.

Names are read as the HAnim standard gives them, through the aliases X3D's
object model lists (``l_ankle`` is ``l_talocrural``; BVH's ``HumanoidRoot`` is
``humanoid_root``). A motion or pose whose ``loa`` is 0 to 4 moves only the
joints the standard puts at that level of articulation or below
(``character.hanim.joint_level``); ``-1`` moves every joint.
``HAnimJoint.limitedRotation()`` holds a rotation within the joint's
``llimit``, ``ulimit`` and ``limitOrientation`` (angles about the limit
frame's X, Y and Z, an axis whose two limits are equal being free); nothing
applies the limits by itself, since many documents leave them at zero.
``stiffness``, ``mass``, ``centerOfMass`` and ``momentsOfInertia`` are kept.

The arithmetic is :mod:`OpenGLContext.character.hanim`, which reads no
scenegraph: ``skin_influences``, ``binding_matrices``, ``MotionChannels``,
``motion_frame``, ``blend_values`` and ``limited_rotation`` can drive a rig of
another origin the same way.
