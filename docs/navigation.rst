Movement Modes & Navigation
===========================

.. rst-class:: introduction

A **movement mode** is one way of moving through a scene: walking, flying,
swimming, or first-person mouse-look. Each mode is a scenegraph node with its
own speeds and its own key bindings. A context declares the modes it offers,
and how the user switches between them, in its definition's ``navigation``,
and a ``NavigationManager`` chooses which mode is in force each frame. Because the modes are nodes, a settings screen can list
and edit them without knowing the application, and a game can retune a mode
by setting a field.

This page also covers the examine gestures (orbit, pan and dolly), which
a context has through the ``examine`` mode, declared by default.

.. _navigation-declaration:

The navigation declaration
--------------------------

``ContextDefinition.navigation`` holds a ``Navigation`` node
(``OpenGLContext.move.navigationdefinition``):

.. code-block:: python

   from OpenGLContext.contextdefinition import ContextDefinition
   from OpenGLContext.move.navigationdefinition import Navigation

   # A game: its own logic switches mode (entering water, a pickup)
   player = ContextDefinition(navigation=Navigation(
       modes=['fps', 'swim', 'fly'], modeSwitching=[]))

   # Its editor: the user switches, by key and on screen
   editor = ContextDefinition(navigation=Navigation(
       modes=['examine', 'fly', 'walk'], mode='examine',
       modeSwitching=['keys', 'controls']))

``Navigation`` fields:

- ``modes`` - the movement modes, as nodes or as registered names. A name is
  replaced by the node its registration makes, so ``'fly'`` and
  ``modes.FlyMode(name='fly')`` declare the same thing.
- ``mode`` - the mode selected at start; empty for the first selectable one.
  A name that ``modes`` does not list is declared with the others, so
  ``Navigation(mode='fly')`` is a navigation with the one fly mode, and a name
  no mode is registered under raises ``KeyError``.
- ``current`` - the mode in force, written by the navigation manager each
  frame. It is an ``SFNode``, so a HUD, a settings screen or an animation
  state machine can watch it instead of polling.
- ``modeSwitching`` - how the *user* may change mode. ``keys`` binds
  ``movementCycleKey`` (:kbd:`m`, on its release) to step through the
  selectable modes; ``controls`` puts a ``ModeSelector`` palette on the
  overlay (see :doc:`overlayui`). Empty offers the user neither. The application's own
  ``getNavigation().select(name)`` and ``cycle()`` work whatever the field
  says, and a mode the world imposes (swimming) applies regardless.
- ``views`` - the views and their arrangements, described in
  :ref:`multiview <multiview-mixin>`. NULL, the default, is one view.

A context that declares nothing gets ``Navigation(modes=['examine'])``: the
classic arrow-key and drag navigation, in one view. A NULL ``navigation``
binds nothing to move with; the context keeps a view platform that stays
where it is put, since the render passes draw through one.

A configuration file names modes by a comma-separated list in its
``[context]`` section's ``navigation`` entry.

The registries
~~~~~~~~~~~~~~

Mode names are looked up in ``plugins.MovementMode``. The engine registers
``walk``, ``fly``, ``swim``, ``fps`` and ``examine``; each is a factory taking
the world's ``scale``, which multiplies the mode's speeds.
``navigationdefinition.registeredModes()`` lists the names, and
``movementMode(name, scale)`` makes one. An unknown name raises ``KeyError``
listing the registered ones. A game registers its own at import:

.. code-block:: python

   from OpenGLContext import plugins

   plugins.MovementMode('fps-map', 'mygame.modes.map_mode')

or from another distribution, through an entry point in the
``openglcontext.movementmodes`` group. View gesture sets (``plan``,
``examine``) are registered the same way in ``plugins.ViewGestures`` and the
``openglcontext.viewgestures`` group.

``Navigation.scaled(scale)`` answers a copy whose modes move ``scale`` times
as fast, for a world bigger or smaller than a person.

``examine`` is the classic navigation: arrow keys move, :kbd:`alt`\ +arrows
move up and sideways, the right button orbits and the middle button pans. It
is bound where it is declared, and ``Navigation.movingModes()`` answers the
other modes, the ones that move a body.

.. _modes:

The modes
---------

The modes are in ``OpenGLContext.move.modes``. Each is a ``PROTO`` like any
other node, so it can be written into a parsed file, held in an ``SFNode``
field, and watched for changes. Declared as nodes, their fields are set
directly:

.. code-block:: python

   from OpenGLContext.move import modes

   navigation = Navigation(modes=[
       modes.WalkMode(name='walk', walkSpeed=3.0, runSpeed=6.0),
       modes.FlyMode(name='fly', flySpeed=8.0),
       modes.FPSMode(name='fps', sensitivity=0.003),
       modes.SwimMode(name='swim', swimSpeed=2.0),
   ])
   MyContext.ContextMainLoop(navigation=navigation)

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Mode
     - Its own fields (default)
     - Moves by
   * - ``WalkMode``
     - ``walkSpeed`` (3.0), ``runSpeed`` (6.0)
     - gravity and collision, with a jump
   * - ``FlyMode``
     - ``flySpeed`` (8.0), ``boostSpeed`` (32.0)
     - three axes, ignoring gravity and geometry
   * - ``FPSMode``
     - ``WalkMode``'s, with ``capturePointer`` on
     - walking, steered by the pointer
   * - ``SwimMode``
     - ``swimSpeed`` (2.0), ``buoyancy`` (0.9), with ``capturePointer`` on
     - three axes, while submerged

Every mode also has ``name``, ``enabled``, ``bindings``,
``capturePointer``, ``turnRate`` (2.0), ``turnAcceleration`` (1.0),
``sensitivity`` (0.003) and ``invertLook``. The four modes above also have
``lookRate`` (1.0). Speeds are in scene units per second, ``turnRate`` and
``lookRate`` in radians per second, and ``sensitivity`` in radians of turn
per pixel of pointer motion.

Each mode declares its own typed fields. One game's swim speed is 3 and
another's is 10, and in both it is an ``SFFloat`` on ``SwimMode``, so the
field system supplies validation, defaults and serialisation.

The mode sets the speed. A mode passes its speed to the character controller
with every frame's ``set_move``, ``set_fly_move`` or ``set_swim_move`` call,
and the body moves at that speed. A speed changed on the :doc:`settings
screen <overlayui>` is written to the live mode node, and the next step uses
it, with no restart. Code that drives a platform directly, without a mode,
passes no speed, and the body keeps the speed it was built with. Crouching is
the exception: it belongs to the body, so ``crouchSpeed`` overrides the mode's
speed.

``PhysicsViewPlatform.world_direction(forward, strafe)`` returns the world
direction a walk input moves in: on the ground plane, a unit ``forward`` along
where the camera looks and a unit ``strafe`` to its right.

Chosen modes and imposed modes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

There are two kinds of mode:

- A user-selected mode, such as walk, fly or first-person, is one that
  ``NavigationManager.cycle()`` steps through.
- A world-imposed mode overrides ``enter_when(platform)`` to return true
  while it applies. ``SwimMode`` returns true while ``platform.submerged`` is
  set. An imposed mode is never part of the cycle. It takes over while its
  condition holds and hands back to the chosen mode afterwards.

The game sets the condition. ``platform.submerged`` says the avatar is in a
liquid; which volumes are liquid, and which part of the body must be in one,
is for the game to decide. ``PhysicsViewPlatform`` provides two positions to
test: ``camera_position()`` for the eye and ``feet_position()`` for the
bottom of the body. They differ by the eye height, and the difference matters
when entering or leaving a volume, because the eye is often above a surface
the feet are below.

Each mode sets up the body
~~~~~~~~~~~~~~~~~~~~~~~~~~

Whether the avatar falls, floats or swims is a property of the body, not of
the velocity it is given. A mode that only set a velocity would fly into the
floor. When a mode takes over, it calls ``applyTo(platform)`` to put the
body into the state it needs:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Mode
     - Puts the body into
   * - ``WalkMode``, ``FPSMode``
     - on its feet: gravity, ground contact and jumping
   * - ``FlyMode``
     - noclip: no gravity and no collision
   * - ``SwimMode``
     - swimming: it collides, and is pulled down by the fraction of gravity its
       ``buoyancy`` leaves

The platform methods are optional. Most platforms are a plain camera with no
body, and every mode works with one of those unchanged.

Swimming
~~~~~~~~

``SwimMode`` captures the pointer and steers with the same mouse-look as the
other modes (``MovementMode._mouseLook``). A player's sensitivity and
inverted-look settings therefore mean the same thing walking and swimming.

Forward is the direction of the gaze, including up and down, through
``PhysicsViewPlatform.set_swim_move``. Walking flattens movement onto the
ground plane, so that looking down does not push the avatar into the floor.
Swimming does not, so a swimmer reaches the surface or the bottom by looking
at it. Strafing stays level whatever the gaze, and the up and down keys hold
depth while the swimmer looks elsewhere.

Swimming is not flying. Flying is noclip, and a swim built on it would let a
player leave a pool through its wall. ``SwimMode.buoyancy`` is the fraction
of gravity that pushes back up: 1.0 hangs in place, 0.0 sinks, and a value
above 1.0 rises. It reaches the physics through
``set_swim(True, buoyancy=...)``.

.. _navigation-bindings:

Key bindings and modifiers
--------------------------

A ``KeyBinding`` node has a ``command`` as the mode names it, a ``label`` for
a settings window to show, the ``keys`` that trigger it, and an optional
``modifier`` of ``shift``, ``ctrl`` or ``alt``.

.. code-block:: python

   from OpenGLContext.move import modes

   walk = modes.WalkMode(name='walk')
   walk.bindings = list(walk.bindings) + [
       modes.KeyBinding(command='lookup', label='Look up',
                        keys=['<up>'], modifier='ctrl'),
   ]

A binding with a modifier fires only while that modifier is held. A binding
without a modifier loses its key only while another binding in the same mode
claims that key with a modifier that is down. So :kbd:`ctrl`\ +\ :kbd:`↑`
tilts the view without also walking forward, while :kbd:`shift`\ +\ :kbd:`w`
still walks, because no binding claims :kbd:`w` with shift.

For a rebinding screen, ``NavigationManager.binding_table()`` returns
``(mode name, binding)`` for every command, and ``rebind(mode, command,
keys)`` assigns new keys to one. The change takes effect at once, because
modes look up a command's keys each time they sample input. The
:ref:`key-binding page <overlayui-bindings>` of the overlay UI is built on
these calls and saves the result.

.. _navigation-input:

Sampling input
--------------

A controller that acts on key events acts once per event. Holding one key and
tapping another then loses whichever event the handler did not expect, and
"jump while running" has to be handled as a special case.
``OpenGLContext.events.inputstate.InputState`` records key presses, key
releases and pointer motion as they arrive. A mode reads it once per frame.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Call
     - Returns
   * - ``held(*names)``
     - whether any of these keys is down now
   * - ``pressed(*names)``
     - whether any was pressed since the last call. Reading consumes the press,
       so a jump fires once per press
   * - ``axis(positive, negative)``
     - +1, −1 or 0 from two opposed sets of keys. Holding both gives 0
   * - ``modifiers(name)``
     - the shift/ctrl/alt triple recorded when that key was last pressed
   * - ``mouse_delta()``
     - pointer motion since the last call, then resets

.. rst-class:: technical

``ViewPlatformMixin`` feeds the sampler from the keyboard and pointer events
every backend already sends, so no backend-specific code is needed. Pointer
events carry an absolute position and mouse-look needs a change in position,
so the difference is taken there. The first event sets the origin and reports
no motion, so the pointer entering the window does not jerk the view.

.. _context:

What the context does
---------------------

A context whose navigation declares no mode but ``examine`` moves its camera
with the classic navigation. A context that declares modes that move a body
gets a ``NavigationManager`` and drives it once a frame:

.. code-block:: python

   def OnIdle(self, *arguments):
       self.updateNavigation(dt)          # settle the mode, give it the frame
       return 1

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Method
     - Purpose
   * - ``getNavigation()``
     - the manager, or None when no modes that move a body are declared
   * - ``cycleMovementMode()``
     - steps to the next selectable mode; what ``modeSwitching``'s ``keys``
       binds
   * - ``getNavigationPlatform()``
     - the platform the modes drive. ``PhysicsWalkMixin`` defines it: the walking
       avatar when there is one, otherwise the view platform. A game with a
       different controller overrides it, and the manager switches to the new
       platform when the return value changes. See :ref:`Walking any scene
       <walking>`
   * - ``updateNavigation(dt)``
     - runs one frame
   * - ``setPointerCapture(capture)``
     - grabs or releases the pointer. Returns False where the backend cannot
   * - ``suspendPointerCapture(suspend)``
     - releases the pointer while an overlay needs it, and grabs it again after

The mode in force is published on ``contextDefinition.navigation.current``.

A platform driven by the modes needs ``set_move``, ``set_fly_move``,
``turn``, ``look`` and ``jump``. ``ViewPlatform`` and ``PhysicsViewPlatform``
both have them.

.. _pointer-capture:

Pointer capture
~~~~~~~~~~~~~~~

While a mode whose ``capturePointer`` field is set is in force, the pointer
is grabbed. Mouse-look needs unbounded motion: a visible cursor stops at the
edge of the screen, and the view stops turning with it. The GLFW backend
hides the cursor and switches on raw, unaccelerated motion where the platform
supports it, so that the angle of a turn does not depend on how fast the
mouse moved. The grab is applied only when capture is switched on or off,
not every frame. On a backend that cannot capture, the view turns until the
pointer reaches the window edge.

Two things make mouse-look work, and both come from ``ViewPlatformMixin``
rather than from the mode:

- The pointer is grabbed through the backend's ``setPointerCapture``. The
  mix-in is listed before the backend in every shipped context, so the call
  passes down the MRO to the backend.
- The backend reports pointer motion by calling
  ``recordPointerMotion(x, y)`` as it happens.

Motion is not taken from the pick pipeline. A move delivered as a pick event
arrives only after the selection pass resolves it, is dropped when the
pointer is over nothing, and never arrives with ``pickEnabled`` off. Every
backend reports motion directly. How each makes the motion unbounded
differs: a relative-motion mode under SDL, a grab under GLFW and Qt, and
warping the pointer back to the middle of the window under GLUT, Tk and wx.
:ref:`What every backend offers <backend-capabilities>` lists them.

``recordPointerMotion`` takes coordinates with the pick point's origin:
pixels from the bottom left, with y counting upward. A backend whose window
system counts y downward, as GLFW does, flips y before calling it.

An overlay panel needs the same pointer for clicking. Opening one calls
``suspendPointerCapture(True)``, and closing the last one gives the pointer
back to the mode. Pointer motion is suspended as well. The backend reports
motion straight to the sampler, not through the event queue, so the overlay
cannot stop it by holding back events; without the suspension the view would
keep turning behind the open panel. The position is still tracked while
capture is suspended, so the movement across the panel does not arrive as
one jump when capture resumes. See :ref:`overlayui-input`.

.. _keyboard-navigation:

Navigating without declared modes
---------------------------------

A context that declares no modes still moves. The :py:mod:`ViewPlatform
<OpenGLContext.move.viewplatform>` and :py:mod:`ViewPlatformMixin
<OpenGLContext.move.viewplatformmixin>` classes provide keyboard navigation:
the arrow keys walk or fly, and Alt with the arrow keys pans or slides. They
also provide the examine gestures below.

.. _examine:

Examining: orbit, pan and dolly
-------------------------------

Every interactive context also has three mouse gestures for looking at an
object rather than moving through the scene. They need no declaration: any
context that mixes in ``ViewPlatformMixin`` has them.

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Gesture
     - Does
   * - Right-drag
     - Orbits the camera about the point under the cursor
   * - Middle-drag
     - Pans: the pivot and the camera slide across the view together, so the
       point under the cursor stays under it
   * - Wheel
     - Moves the camera toward or away from that point, by 20% of the distance
       per notch

The pivot is the world point the click landed on. A click that hits nothing
uses the centre of the scene's bounding sphere. If the camera is inside those
bounds, it uses a point a little ahead of the camera instead, so that the
camera does not swing around the far side of a building it is standing in.
``Context.examineCenter`` chooses the pivot, and an application can override
it.

The orbit is a turntable. Horizontal motion swings the camera about the
world's up axis. Vertical motion raises and lowers it, and stops just short
of the pole. These two rotations add no roll, so the horizon stays level and
the view never turns upside down. A camera that was deliberately rolled keeps
its roll. Dragging the height of the window turns the camera half a turn, at
the same rate across the whole window and in both directions.

The camera keeps its aim. The pivot is rarely at the centre of the screen, so
turning the camera to face it would make the view jump when the button went
down. Instead the gesture records the angle between the view direction and
the pivot when the drag begins, and keeps it. The view starts moving from
where it was.

``OpenGLContext.move.orbit.TurntableOrbit`` does the arithmetic. It holds no
GL and no events: it takes a camera, a pivot and pixel coordinates, and
returns a new position and orientation. ``ExamineManager`` drives it from the
events, and ``MovementManager.commandBindings`` names the three buttons, so
an application rebinds them there. To change the behaviour, override
``ExamineManager.OnBuildOrbit``. Any object with ``rotate(x, y)`` and
``cancel()`` methods can take the orbit's place.
``OpenGLContext.move.trackball.Trackball`` is a free-spinning arcball: it
does not keep the horizon level, and it can turn a model end over end.

The :doc:`viewer <viewer>` describes these gestures as a user meets them, and
:doc:`multiview` describes the per-view gestures of a window with several
views.

.. _viewers:

The shipped viewers
-------------------

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Viewer
     - Modes
     - Driven by them
   * - ``oglc-view`` (``OpenGLContext.viewer``)
     - walk, fly
     - yes, in walk mode. The modes move the character controller and the
       camera follows
   * - twig-bb (BSP map viewer)
     - walk, fly, first-person, swim
     - yes
   * - ``oglc-ui-demo`` (``bin/ui_demo``)
     - walk, fly, first-person
     - declared, so the overlay demo has modes to show
   * - ``oglc-forest`` (the forest demo)
     - first-person, walk, fly
     - yes. The modes move a character standing on a height field in the
       context's physics world, among the trunks and rocks that are bodies
       there; see :ref:`Terrain <terrain-heightfield>`

``OpenGLContext.move.modes.walk_fly_modes(scale=1.0)`` returns the walk and
fly modes. ``oglc-view`` and any application embedding the :ref:`viewing
component <viewer-embedding>` declare these; ``oglc-ui-demo`` declares its own.
``scale`` multiplies the speeds, because a viewer frames anything from a bolt
to a city and no one walking speed suits both. A walking context passes the
same scale it sizes its avatar by (``physicsAvatarScale``), and twig-bb
converts from map units. A viewer keeps the free-fly navigator for its
non-walking mode. The two never drive the camera at the same time: the
free-fly navigator is unbound while the modes are in charge.

``walk_fly_modes(scale, first_person=True)`` puts ``FPSMode`` ahead of the
pair. The manager starts in the first selectable mode, so a session then
starts in mouse-look. This suits a world the player is inside, such as a
landscape or an arena. :kbd:`m` cycles to the walk mode, which turns with
:kbd:`q` and :kbd:`e` and leaves the pointer free.

The viewer scales the speeds to the scene it framed
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Speeds are in scene units per second. The flying speed of 8 that suits a
model crawls across a city-sized 3D Tiles dataset: fifteen kilometres takes
half an hour at that rate. When it mounts a scene, the viewer multiplies the
speeds of its own modes by the framed radius divided by
``sceneviewer.MOVEMENT_REFERENCE_RADIUS`` (80 units), and never by less than
1. Crossing any dataset then takes about twenty seconds, and a model-sized
scene keeps the default speeds. Flying the 41 MB Toronto tileset (framed
radius 7.9 km) this way moves at 785 units a second.

The mode objects are kept and only their speeds change, so the mode in force,
the bound keys and anything watching ``navigation.current`` are unaffected. The
speed sliders on the settings screen widen to match. Modes a host application
declared itself are not scaled.

.. _navigation-follow:

A camera that follows a target
------------------------------

``OpenGLContext.move.followcam.FollowCamera`` keeps a ``ViewPlatform`` at an
offset from a moving target, looking at it. It takes no user input; a game
sets the target and steps the camera once a frame:

.. code-block:: python

   from OpenGLContext.move.followcam import FollowCamera

   def sweep(origin, direction, distance, radius):
       hit = level.cast_sphere(origin, direction, distance, radius)   # the game's query
       return None if hit is None else hit.distance

   camera = FollowCamera(context.platform, offset=(0.0, 3.0, 6.0),
                         look_ahead=0.3, smooth_time=0.25, sweep=sweep)
   ...
   camera.target(character.position, velocity=character.velocity)
   camera.advance(dt, speed=character.speed)
   camera.apply()

``advance`` takes the frame's time step and the target's speed. A camera with
none of the options below follows the target at the offset and does not need
``advance`` at all.

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - option
     - effect
   * - ``pull_back``, ``pull_back_speed``, ``pull_back_rate``
     - the offset grows by the fraction ``pull_back`` at ``pull_back_speed``
       metres a second, easing at ``pull_back_rate`` a second
   * - ``look_ahead``
     - seconds of the target's velocity the look point is moved along; the
       velocity is the one given to ``target``, or the target's movement since
       the last ``advance``
   * - ``smooth_time``
     - seconds the look point takes to glide to the target; critically damped,
       so it does not overshoot and takes the same time at any frame rate. A
       target moving steadily is followed ``smooth_time`` seconds of its
       velocity behind at any frame rate, which a ``look_ahead`` of the same
       length cancels
   * - ``sweep``, ``avoid_radius``, ``min_arm``, ``arm_ease``
     - keeps the arm out of the scenery; see below
   * - ``max_step``
     - the furthest in metres the camera moves in one frame

``hold()`` freezes the camera on the current target until ``release()``, and
``snap()`` puts it on the target at once, with no step limit, for a teleport: the
glide starts where it settles behind a target moving at the target's velocity, so
a camera snapped onto a runner holds its place from the first frame.
``camera.eye`` and ``camera.look`` are the pose of the current frame.

``target(position, velocity=None, subject=None)`` takes the point to follow.
``subject`` is the point the camera has to keep in view where the target is a
point ahead of it, as a chase camera's look point leads a runner; left out, it is
the target.

Keeping out of the scenery
~~~~~~~~~~~~~~~~~~~~~~~~~~

``sweep(origin, direction, distance, radius)`` answers how far a sphere of
``radius`` metres goes from ``origin`` along the unit ``direction`` before it
meets something, or None if it goes the whole ``distance``. Each frame the
camera calls it along the arm from the look point toward the place the offset
gives, starting where the arm passes the subject: what lies between the subject
and a look point ahead of it does not pull the camera in. When it reports a hit,
the arm shortens to that point at once, and the camera stays at least
``min_arm`` metres (0.5 by default) further out along the arm than the subject;
when the way is clear again the arm grows back at ``arm_ease`` (4 a second,
exponential). A wall behind the target brings the camera in, and the camera
stays ``avoid_radius`` metres clear of it.

``max_step`` does not hold back a camera the sweep pulls in, since a camera kept
behind a wall for a few frames would show the inside of it. It limits every
other movement, so a target that jumps is followed at that many metres a frame.

A rule of the game's own is added with ``constrain``:

.. code-block:: python

   def step_aside(eye, look):
       return eye + (1.1, 0.0, 0.0), look

   rule = camera.constrain(step_aside)
   camera.unconstrain(rule)

Rules return the ``(eye, look)`` to use, run in the order added, and run before
the sweep, so the sweep has the last word on where the camera is.

.. _navigation-follow-character:

A character seen from behind
----------------------------

``context.follow(character)`` shows a physics character (:ref:`physics-characters`)
from behind and gives it the keys that move it:

.. code-block:: python

   hero = self.physics.add_character(model='hero.glb', animations='ual')
   self.follow(hero)

The call makes a ``FollowMode`` (``OpenGLContext.move.thirdperson``) and binds
the context's camera to a ``FollowCamera`` that stands behind the character. It
returns the ``FollowController`` that holds the two; ``context.unfollow()``
gives the keys back to the context's navigation. The options are:

.. list-table::
   :header-rows: 1
   :widths: 22 78

   * - option
     - effect
   * - ``distance``
     - metres the camera stands behind the look point (4.5)
   * - ``height``
     - metres above the character's feet the camera looks at (1.7)
   * - ``mode``
     - a ``FollowMode`` of your own, in place of the default
   * - ``slide_time``
     - seconds a slide lasts (0.8)
   * - ``yaw``
     - the way the camera looks to begin with, in radians from -Z toward +X (0)
   * - ``swing``
     - seconds the camera takes to come round behind the way the character
       moves, the short way round, as a critically damped spring: it starts
       turning gently, is fastest part of the way through and does not
       overshoot, so a sharp corner in the character's path does not whip the
       camera round; 0 leaves the yaw to the turn keys (0)
   * - the options of ``FollowCamera``
     - ``look_ahead`` (0.1 s here), ``smooth_time`` (0.12 s), ``pull_back``,
       ``avoid_radius`` (0.3 m), ``min_arm`` (0.5 m), ``arm_ease`` and
       ``max_step``

``FollowMode`` is a ``WalkMode`` whose moves are relative to the camera: forward
(``w``, up) is the way the camera looks, flattened to the ground, and
``a`` and ``d`` step to the sides of it. The turn keys (``q`` and ``e``, left and
right) swing the camera round the character, and the character turns toward
where it goes. ``shift`` runs at ``runSpeed``, ``ctrl`` sprints at
``sprintSpeed`` (9 m/s), space jumps and ``c`` slides. ``autoForward``, from 0
to 1, holds a forward move without a key, for a runner whose keys only steer. The
mode's bindings are listed on the key-binding page with the other modes'.

The camera sweeps a sphere from the character to where it should stand, through
``physics.sweep_sphere`` with the character skipped, so scenery and land
between the character and the camera shorten the arm instead of hiding the
character. The input is read before the world is stepped and the camera placed
after, so the camera is never a frame behind the character.
``follower.platform.camera.constrain(rule)`` adds a rule of the game's own,
``rule(eye, look)`` returning the eye and look point to use, applied before the
sweep. :doc:`tutorials/character/character_camera` follows a fox round a brick
room with ``swing``, the sweep's settings and a rule that keeps the eye under
the tops of the walls. The sweep meets bodies, so scenery made from the scene's
shapes is met once its triangles are cooked, a frame or two after the scene is
set.

Following takes the camera from the context's free-fly navigator
(``context.movementManager``), so the two never both move it, and
``context.unfollow()`` gives it back.

.. _navigation-eyes:

A character seen through its eyes
---------------------------------

``context.follow(character, view='eyes')`` is the first-person view: the camera
is at the character's eyes, and the keys of the walk and fly modes
(``walk_fly_modes``) move it. It returns an ``EyesController``
(``OpenGLContext.move.firstperson``), a ``FollowController`` over a
``PhysicsViewPlatform``:

.. code-block:: python

   hero = self.physics.add_character(position=(-8, 0.3, 6))
   walker = self.follow(hero, view='eyes', yaw=0.0)
   walker.navigation.select('fly')               # off the ground; 'walk' drops it

``yaw`` is the heading the camera starts at, in radians about +Y, 0 looking
along -Z. ``modes`` is a list of movement modes in place of walk and fly, the
first in force. Selecting a mode puts the character in that mode's state
(``MovementMode.applyTo``): the fly mode switches the character's flying on, the
walk mode off. ``w`` and ``s`` walk, ``a`` and ``d`` step to the sides, ``q``
and ``e`` turn, ``shift`` runs and space jumps.
:doc:`tutorials/physics/physics_navigate` walks a level with it.

.. _navigation-pathmover:

Running along a course
----------------------

A game with a course rather than open land wants a character to follow a line
and hop between parallel lanes of it. A physics character does this with
``hero.run_along(course, speed=, lane=)`` and ``hero.hop_to(offset)``
(:ref:`characters-locomotion`, :doc:`tutorials/character/character_trail`),
which drive a ``PathMover`` at each step; ``speed`` may be a function of the
seconds since the run began, and ``hero.speed`` and ``hero.lane`` read and set
the run. ``OpenGLContext.move.pathmover.PathMover``
gives, each frame, the horizontal velocity for a character at a given position
on a :class:`~OpenGLContext.scenegraph.roadcourse.RoadCourse`:

.. code-block:: python

   from OpenGLContext.move.pathmover import PathMover

   mover = PathMover(course, speed=10.0)
   ...
   step = mover.update(character.position, dt)
   character.set_move(step.direction, speed=step.speed)
   ...
   mover.hop_to(2.0, over=0.16)             # one lane to the right

``update`` returns a ``PathStep`` with the ``velocity``, its ``direction`` and
``speed``, the character's ``station`` along the course and its
``lateral_error``, the metres it is to the right of the centreline. The
velocity is ``speed`` metres a second along the course's tangent at the
character's station, plus a sideways velocity: the rate the lane itself is
moving at during a hop, and a correction of the character's offset from the
lane. A character pushed off its lane is steered back at ``steer_gain`` (12 a
second, and never faster than one frame's worth). The velocity has no vertical
part; the controller keeps the character on the land and does the jumping.

A lane is a distance in metres to the right of the centreline, the right being
``cross(tangent, up)`` (``+x`` on a course running toward ``-z``). A hop moves
the lane to a new offset with a smoothstep over ``over`` seconds (0.16 by
default); a hop begun during another starts from where the first had reached.
``mover.lane`` is the offset steered toward now and ``mover.hopping`` says
whether a hop is under way. On a bent course a character at 10 m/s stays within
5 cm of its lane at 120 steps a second.

An open course ends: past its last point ``mover.finished`` is true and the
velocity is zero until ``mover.reset()``. A closed course goes round without
end. ``speed`` may be changed at any time.

Settings screens
----------------

The :doc:`Overlay UI <overlayui>` provides settings screens for all of this:
a page per mode generated from the mode's own fields, and a key-binding page
built from ``binding_table()``. The key-binding page saves to the per-user
app-data directory through ``OpenGLContext.move.bindingstore``.
