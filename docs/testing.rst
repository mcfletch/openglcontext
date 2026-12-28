Testing what you draw
=====================

.. rst-class:: introduction

``OpenGLContext.testing`` provides tools for testing rendering code:

- pytest fixtures that give a test a hidden GL window in the test process;
- a runner for tests that start a whole application in a child process;
- a pixel comparison that checks a rendered frame against an approved
  reference image;
- test conventions for the defects no static check finds: a memo missing an
  input, work repeated in a still frame, cost that grows faster than the
  scene, an optional layer that keeps failing, geometry drawn inside out
  under a mirror, a file opened outside the engine's openers, and a NaN made
  from numbers.

It ships with the engine, so a game built on OpenGLContext can test its
rendering the same way the engine tests its own.

.. _fixtures:

A GL context in the test process
--------------------------------

Turn the fixtures on in the project's pytest configuration:

.. code-block:: toml

   [tool.pytest.ini_options]
   addopts = "-p OpenGLContext.testing.plugin"

A test then requests a context by naming a fixture:

.. code-block:: python

   def test_the_glow_spreads(gl_context):
       from OpenGLContext.passes.bloom import BloomPass
       ...                                   # the context is current here

The plugin provides three fixtures:

``gl_context``
   A hidden core-profile 3.3 window, 64×64 pixels, current for the test.
``gl_context_compat``
   The same in the compatibility profile, for fixed-function code such as
   ``glFrustum`` and display lists. It skips where the driver returns a core
   context for a compatibility request.
``gl_window``
   The factory the other two use, for a test that needs a different size,
   profile or window hint. Every window it makes is destroyed when the test
   ends. Creating a second window makes the second one current, so a test
   can check that a resource cached for one context is not reused in
   another.

To change the size or profile, build the fixture on ``gl_window`` rather
than on GLFW directly:

.. code-block:: python

   @pytest.fixture
   def gl_context(gl_window):
       return gl_window('bloom', size=(96, 96))

   @pytest.fixture
   def gl_context(gl_window):
       """The fixed-function draw, which is compatibility-only."""
       return gl_window('nurbs', profile='compatibility')

All three fixtures **skip** the test when the machine has no GL target.
Invalid arguments, such as an unknown profile name, raise ``ValueError``
instead, so a mistake does not silently skip the test.

A driver that has already given this process contexts and then refuses one is
not a machine without GL -- it is a display driver that has reset, taking the
process's contexts with it and refusing every later one. That raises
``DriverGone`` rather than ``GLUnavailable``, and the plugin **ends the
session** with it: the GL tests after such a point would each report the driver
rather than themselves. On Windows the reset is a Display event 4101 in the
system log, *stopped responding and has successfully recovered*; a run that
ends this way is to be started again, and a run that ends this way repeatedly
has work in it that hangs the GPU. A display server that goes away ends a run
the same way. In a parallel run the worker that met it stops the others, and the
reason is printed.

These fixtures create a bare GLFW window. A test that runs a whole
``Context``, such as a demo script or an application's context class,
declares the profile on the class instead. The profile then applies on
whichever backend is running:

.. code-block:: python

   class TestContext( BaseContext ):
       profile = 'compatibility'   # this test draws with the fixed-function pipeline

See :ref:`Saying which profile your program needs <core-profile>` for how
this combines with other settings.

.. _window:

How the test window is set up
-----------------------------

The window is never shown. A suite with hundreds of rendering tests would
otherwise flash hundreds of windows on screen and take keyboard focus. A
hidden window renders and reads back the same pixels. On Wayland, a hidden
window also keeps the buffer swap from blocking on the compositor.

Window hints are reset first. GLFW window hints are global to the process
and persist, so without a reset a test gets the window the previous test
requested. Every fixture window starts from ``glfw.default_window_hints()``.

Each test gets its own window. GL state belongs to a context, so a test
sharing another test's context also shares whatever that test left enabled,
bound or compiled. When all the tests in a file share one scene, give the
fixture a wider scope:

.. code-block:: python

   @pytest.fixture(scope='module')
   def gl_context():
       with hidden_window('teapot', size=(256, 256)) as window:
           yield window

Framebuffer hints are requests. A hint such as ``ALPHA_BITS``,
``DEPTH_BITS`` or ``SAMPLES`` asks for part of a pixel format, and the
driver returns the nearest format it offers. A window requested with
``{'ALPHA_BITS': 0}`` has eight bits of alpha on a desktop that offers no
format without alpha. If a test depends on the format, it should query the
framebuffer rather than assume the hint was honoured.

.. _without-pytest:

Without pytest
--------------

The window code does not depend on pytest, so a script or another test
runner can use it directly:

.. code-block:: python

   from OpenGLContext.testing.glcontext import GLUnavailable, hidden_window

   try:
       with hidden_window('probe', size=(128, 128), profile='core'):
           ...
   except GLUnavailable as err:
       print('no GL here:', err)

``gl_available()`` returns whether a context can be created at all, for
example for a module-level ``skipif``. It is computed once per process.

``client_opens_a_window()`` is the question a test of a toolkit has -- Tk, GLUT,
anything that puts a window on the screen rather than rendering into a hidden
one. It answers per platform: where the windows come from an X server it is
``display_answers()``, so ``DISPLAY`` has to name a server that is there and
that lets this process in; on Windows and macOS, where the windows come from the
platform, it runs a client and reports what happened. Asking ``display_answers``
everywhere skips such tests on a platform that has no X and does not need one.

``describe_gl()`` returns a description of the GL implementation: the
vendor, renderer and version strings, and whether it rasterises on the CPU.
It returns ``None`` when no context can be created. It shares its probe
window with ``gl_available()``.

.. code-block:: python

   from OpenGLContext.testing.glcontext import describe_gl

   description = describe_gl()
   if description is not None and description.software:
       ...                       # llvmpipe, SwiftShader, GDI Generic, ...

.. _windowless:

Testing without a window
------------------------

``OPENGLCONTEXT_TEST_WINDOWING=offscreen`` gives every test a context on a
surface allocated by the display driver, instead of a hidden window. Use it
where no windowing toolkit can open a window: in a service, in a container
with no desktop, or on a machine without GLFW.

.. code-block:: bash

   OPENGLCONTEXT_TEST_WINDOWING=offscreen pytest tests/unit

The backend is the platform's :doc:`offscreen context <offscreen>`: an EGL
pbuffer on Linux and a WGL pbuffer on Windows. On a platform without one,
such as macOS, no window is opened: ``GLUnavailable`` is raised, and the
fixtures skip their tests with a message saying to unset the variable. The
default, ``OPENGLCONTEXT_TEST_WINDOWING=glfw``, uses the hidden GLFW window
described above.

On Linux the offscreen context renders on an EGL *device*, not through a
display server, so it needs no ``DISPLAY``, no ``WAYLAND_DISPLAY`` and no
windowing library. That is how it differs from the default: a hidden GLFW
window also works on a machine with no desktop, but it needs GLFW installed.
``OPENGLCONTEXT_EGL_DEVICE`` selects the device, as it does for the ``egl``
window system; see :doc:`offscreen`. The context class,
``OpenGLContext.windowsystem.egl.PbufferContext``, can also be used on its
own::

   from OpenGLContext.windowsystem.egl import PbufferContext

   with PbufferContext(width=96, height=48) as gl:
       glReadPixels(0, 0, gl.width, gl.height, GL_RGB, GL_UNSIGNED_BYTE)

In both modes a test gets a current context with the profile and size it
requested. The difference is the object the fixture yields: an offscreen
context instead of a GLFW window handle. A test that only needs a current
context is unaffected. A test that uses the window handle should call the
helpers in ``OpenGLContext.testing.glcontext``, which work in both modes:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Instead of
     - Use
   * - ``glfw.make_context_current(handle)``
     - ``glcontext.make_current(handle)``
   * - ``glfw.make_context_current(None)``
     - ``glcontext.release_current()``
   * - ``glfw.get_framebuffer_size(handle)``
     - ``glcontext.framebuffer_size(handle)``

A test that queries GLFW about the window itself, such as whether it is
mapped or whether a hint took effect, has nothing to query in offscreen mode.
Skip it when ``glcontext.windowing() != 'glfw'``.

.. _offscreen:

Headless runners
~~~~~~~~~~~~~~~~

``display_available()`` returns whether OpenGL can render on this machine:
either a windowed display exists, or an offscreen platform is selected with
``PYOPENGL_PLATFORM=egl`` (or ``osmesa``). Counting the offscreen case keeps
a visual suite on a headless runner from skipping every test and reporting
success without drawing anything. Running under a virtual X server
(``xvfb-run``) also works.

Two environment variables configure a test run and are passed on to child
processes:

- ``OPENGLCONTEXT_HIDDEN=1`` keeps windows off the screen.
- ``OPENGLCONTEXT_NO_VSYNC=1`` stops a buffer swap from waiting for a
  compositor frame callback.

Set ``OPENGLCONTEXT_HIDDEN=0`` to watch a test render, for example to see
why its output looks wrong.

macOS with no window server
~~~~~~~~~~~~~~~~~~~~~~~~~~~

``hidden_window`` creates a GLFW window where it can, and falls back to
**CGL** where it cannot. GLFW only requests an *accelerated* pixel format on
macOS. On a machine with no accelerated renderer, such as a virtual machine,
a CI runner or a machine with no logged-in session, GLFW cannot create a
context whatever the hints. CGL, the layer NSGL is built on, can.

Tests need no changes. ``backend()`` returns which one was used. Two helpers
cover the places where a window and an offscreen target differ:

``framebuffer_size(window)``
   Returns the framebuffer size. The fixtures yield a GLFW window handle
   under GLFW and an ``OffscreenWindow`` under CGL, and this works with
   either.
``color_buffer_attachment()``
   Returns the attachment holding the colour buffer: ``GL_BACK_LEFT`` for a
   window, ``GL_COLOR_ATTACHMENT0`` for an offscreen target, which is a
   framebuffer object.

A CGL context has no drawable, so it has no framebuffer zero. An offscreen
target is bound in its place, and drawing and reading back work as they do
on a window. macOS has no compatibility profile above GL 2.1, so the
fixed-function render paths and ``gl_context_compat`` skip there, with that
as the reason.

Every window ``hidden_window`` makes names its context to PyOpenGL as it opens
(``Backend.bind_context``) and retires it as it closes
(``Backend.forget_context``), as a window system does for its own. PyOpenGL
reads each context's GL errors through that context's debug callback, so a
window that was not named would report none of its errors. ``make_current``
names the context it switches to.

.. _markers:

Test markers
------------

The markers say what a test needs, so a run can select the tests the machine
can run.

``needs_api(*apis, software=False, prefer='', profile='core', validation=False)``
   The test needs a context or a device of each API named: ``gl``, ``gles``,
   ``webgpu`` or ``vulkan``. It is skipped, with the reason, before any of its
   fixtures is made, where the machine lacks one. ``software=True`` asks for a
   CPU rasteriser (:ref:`testing-software-rasteriser`), ``prefer`` names the
   WebGPU or Vulkan adapter to ask about, and ``profile`` the desktop GL
   profile. ``validation=True`` sets ``OPENGLCONTEXT_VULKAN_VALIDATION=1`` for
   the test. A module whose tests all need the same API names it once::

      pytestmark = pytest.mark.needs_api('webgpu')

``gl_context(profile=..., backend=..., **options)``
   The test is about one kind of context. The options are set for the test,
   passed to any child process it starts, and restored afterwards. The test
   is skipped where the machine cannot provide that kind of context, such as
   a compatibility-profile test on a core-only driver, or a GLUT test where
   GLUT is not installed. A test with no marker uses the run's context; see
   :ref:`Which context a run gets <testing-choosing>`.
``performance``
   The test asserts how fast something draws, or holds anything to a number of
   seconds. A CPU rasteriser is slower by
   orders of magnitude, so the plugin skips these tests where
   ``describe_gl().software`` is true, and names the renderer in the skip
   reason. ``OPENGLCONTEXT_PERFORMANCE_TESTS=1`` runs them anyway, for
   profiling the software rasteriser itself. ``=0`` skips them on any
   renderer, which suits a shared or throttled machine. Any other value is
   an error.
``gpu``
   The test needs a GPU, for the reason the marker gives:
   ``@pytest.mark.gpu('the decoder gives GPU buffers')``. It is skipped where
   the run's GL rasterises on the CPU, with the renderer and that reason. A
   test that can do part of its work there calls
   ``OpenGLContext.testing.plugin.skip_without_gpu(why)`` before the part that
   cannot: the glTF conformance views and the scripts of
   ``tests/test_all_scripts.py`` draw on either, and skip the comparison with a
   picture drawn on a GPU. The ray-traced conformance views and the views of the
   research-pack scenes skip before they render, since a CPU rasteriser takes
   longer to draw one than the test timeout allows.
   ``skip_without_gpu(why, 'vulkan')`` asks about the Vulkan device in place of
   OpenGL, for a test that draws on Vulkan.
``no_desktop_gl``
   The test imports no desktop OpenGL module, for a test of the OpenGL ES
   path. An import of ``OpenGL.GL``, ``OpenGL.GLU`` or ``OpenGL.GLUT`` fails it,
   including one the code under test caught; see :ref:`testing-es-only`.
``serial``
   The test needs a quiet machine, because it measures a wall-clock margin
   that closes under load. Run the suite in two passes: ``-m "not serial"``
   and then ``-m serial``. Every ``performance`` test is also ``serial``, but
   not every ``serial`` test is a ``performance`` test.
``visual``
   The test compares a rendered frame against an approved reference image.
   The references are made on one renderer, and another renderer differs from
   them by more than the tolerance allows; see :ref:`Comparing pixels
   <pixels>`.
``tolerates_failures``
   The test makes a node, an optional layer or a teardown fail on purpose; see
   :ref:`Failures the engine tolerates <testing-strict-failures>`.

.. _testing-strict-failures:

Failures the engine tolerates
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

An application keeps its window when a node fails to draw, an optional layer
such as bloom or reflections fails, or a teardown cannot delete an object: the
engine logs the failure and goes on. Under the plugin the same handlers raise
it, so a defect fails the test that reached it. Nothing has to be configured.

A test that makes something fail on purpose takes the marker, which covers its
fixtures too, or wraps the part that fails::

    @pytest.mark.tolerates_failures
    def test_a_broken_node_leaves_the_rest_drawn(gl_context):
        ...

    from OpenGLContext.strictfailures import tolerating

    with tolerating():
        context.OnDraw(force=1)

:func:`~OpenGLContext.testing.layers.check_failing_layer` does this for the
frames it draws. A child process a test starts runs as an application does.
Errors the engine expects, such as a driver refusing a query, are handled the
same way in a test as in an application.

.. _cost-per-object:

Counting work instead of time
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A timing assertion depends on the machine as well as the engine. Where a
test can check the *work* a frame does instead, it should.
``tests/unit/tooling/test_per_object_frame_cost.py`` renders a field of
shadow-casting level-of-detail chains at two sizes and reads three counts:

- how many times a node path's world position was queried;
- how many shadow casters had their world geometry recomputed;
- how many times the scene's detail levels were chosen.

In a scene where nothing has moved, the last two are zero and the first is
one per path, on every machine. A change that adds per-object work to each
frame changes these counts at once, where a fast machine might hide it in
the timings.

The test also measures frame time, as the slope between the two scene sizes,
so the fixed cost per frame cancels out. The assertion is on the processor
time one more object adds. That check is marked ``performance`` as well as
``serial``. See `the plan
<https://github.com/mcfletch/openglcontext/blob/main/plans/PER-OBJECT-FRAME-COST.md>`__
for the measurements.

``tests/unit/scenegraph/test_python_calls_per_shape.py`` counts the Python function calls one more shape adds to a frame (still
camera, moved camera, drawn through ``Shape.Render``) and holds each to a budget. Four rules keep the count the same
on every machine and in every order of tests:

- Calls made by a garbage collection while the work runs are not counted: they are the finalizers of objects an
  earlier test left in a cycle.
- Calls made by the import machinery are not counted. Once a process has imported PySide6, every ``import`` statement
  runs 5 calls of PySide6's own, so a test that ran a Qt test first would add them to the frames. A second test counts
  the ``import`` statements a shape runs, which is none. ``OpenGLContext.testing.scaling.python_calls(work)`` is the
  count, with these calls left out; ``c_calls=True`` counts the functions written in C as well.
  ``python_call_sites(work)`` is the same count by function, a ``Counter`` keyed ``file:name``, for an assertion
  whose failure names the calls.
- A particle emitter in the scene has no rate. An emitter with a rate emits where the time since the last frame is long
  enough for a particle, and the calls of an emission land in one of the two frames the count is the difference of.
- A function a shape runs imports at the top of its module. A statement inside the function is a count of calls of its
  own in a program that holds PySide6.

A suite run reads the checkout as it goes: a shader is read when its program is built, a module that nothing imported
at collection is imported when a test first needs it, and a test that inspects source reads the file's lines against
the code that was loaded. Files edited while a run is in progress give a run of old and new together, and its failures
(pictures of a scene that differ between GL and WebGPU, ``inspect.getsource`` answering another function's lines)
are not in the code at either revision. Run the suite from a checkout no one is editing: a ``git worktree`` of the
commit, with ``PYTHONPATH`` set to it so that the editable install does not import the main checkout.

.. _testing-tiers:

Tiers: how much of the suite a run takes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``--tier`` runs a part of the suite chosen from what each test costs:

``canary``
   About a minute in one process. The cheapest test of each file, so every
   module is imported and something in it runs, and a sample of the rest.
``commit``
   About fifteen minutes across ten workers. Every test that costs half a
   second or less, each file's cheapest test, and a sample of the rest, most
   of which draw a scene on two graphics APIs or against a baseline. The
   sample takes no test whose recorded cost is over a minute (``Tier.dearest``):
   the views that settle a probe grid take minutes each, and the full run
   draws them all.
``full``
   Every test. The default.

.. code-block:: bash

   python -m pytest tests/unit -m "not serial" --tier canary
   python -m pytest tests/unit -m "not serial" --tier commit -n 10 --dist loadgroup

``-n`` and ``--dist loadgroup`` come from ``pytest-xdist`` (the ``dev`` extra
installs it) and spread the tests over worker processes one test at a time, so
the large parametrised files share the workers. A test marked
``xdist_group(name)`` goes to the worker of the other tests of its group: the
WebGPU and Vulkan parity cases of one scene are a group, and draw the scene's
desktop GL picture once between them. The conformance renders of the research
scenes are another group, on every API, since each takes gigabytes of GPU
memory. The ``serial`` tests still run alone, after the rest.

A worker that dies, from a crash or from ``pytest-timeout`` ending its process,
fails the test it was running, and the run goes on: the plugin schedules a
``loadgroup`` run with :mod:`OpenGLContext.testing.groups`, which gives the
replacement worker the rest of the dead one's group and does not run the test
it died in again. What the worker wrote to standard error in that test, a
library's own message among it, is printed at the end of the run
(:mod:`OpenGLContext.testing.lastwords`); a run with ``--capture=sys`` or
``-s`` does not keep it.

A tier is chosen from what is left once ``-m`` and ``-k`` have deselected
theirs, and in four steps, as far as its budget reaches: every test at or
under its cheap limit; each file's cheapest test not yet chosen, cheapest
files first; the tests of the table's ``reach``, in its order; then the rest
in an order fixed by a hash of each test's id.
``--tier-seed N`` takes another sample of that rest, so runs with different
seeds cover more of the expensive tests between them.

The costs are in ``tests/test-costs.json``: the seconds a recorded run spent
on each test, its setup, call and teardown together. A test of 0.1 seconds or
more has an entry of its own, and the cheaper tests of a file share one, their
mean. A new test costs its file's mean until it is recorded, and a test of a
file the table does not know costs 0.05 seconds.

A module or class fixture is set up by the first test that asks for it. The
setup a test spent above its file's median is the file's overhead, kept in the
table's ``overheads`` section and paid once by the first test a tier chooses
from that file, so a file whose tests share an expensive fixture is costed as
it runs. Record the table again after
a change that adds expensive tests or makes tests much faster or slower:

.. code-block:: bash

   python -m pytest tests/unit -m "not serial" -n 10 --dist loadgroup --record-costs tests/test-costs.json

``--record-costs PATH`` keeps the entries of the tests a run did not run, so a
run of a few files updates theirs. It writes the table once a minute as tests
finish and again as the run ends, so a run stopped part way keeps what it
measured. ``--tier-costs PATH`` chooses from another
table. The tiers and their budgets are :data:`OpenGLContext.testing.tiers.TIERS`.

Coverage
~~~~~~~~

``scripts/coverage_pass.py`` runs pytest with the engine's statement coverage measured in pytest's process and in every Python
process that starts from it: the ``pytest-xdist`` workers, the demo scripts, the children of the crash and capture tests. What
follows ``--`` goes to pytest:

.. code-block:: bash

   python scripts/coverage_pass.py --label canary -- tests/unit -m "not serial" --tier canary
   python scripts/coverage_pass.py --label unit -- tests/unit -m "not serial" -n 10 --dist loadgroup
   python scripts/coverage_pass.py --label scripts -- tests/test_all_scripts.py
   python scripts/coverage_pass.py --label all --combine coverage-reports/*-unit coverage-reports/*-scripts

A run is kept in ``coverage-reports/<date>-<time>-<label>/``, which is not in version control: ``summary.txt`` (the share of each
package, the modules no function of which ran, and the modules with the most statements not run), ``html/index.html``,
``coverage.json``, ``coverage.xml`` and pytest's output in ``pytest.log``. The combined data is ``coverage.dat``, which
``--combine`` reads to report several runs as one.

The ``reach`` of ``tests/test-costs.json`` is the list of tests that run the most code each file's cheapest test does not, for the
seconds they cost. It is chosen from a run that recorded which test ran each line:

.. code-block:: bash

   python scripts/coverage_pass.py --label by-test --by-test -- tests/unit -m "not serial" -n 10 --dist loadgroup
   python scripts/coverage_pass.py --reach coverage-reports/<the run> --reach-seconds 12

A process that is killed writes no data, and coverage of the shaders and of the native core is not measured. The pictures a run on
software rendering skips (*Continuous integration*, below) leave the lines only they reach out of its figures.

Continuous integration
~~~~~~~~~~~~~~~~~~~~~~

Continuous integration runs on Mesa's llvmpipe on a Linux runner under
``xvfb-run``, which is free for a public repository. GitHub's macOS runners
have no accelerated renderer, so there is no macOS job; GitHub's GPU runners
are billed per minute for all repositories. The comparisons with pictures drawn
on a GPU, and the ``gpu`` and ``performance`` tests, are skipped there and run
on a developer's machine.

The workflow (``.github/workflows/test.yml``) divides the suite among jobs that
run beside each other: the Vulkan tests (``tests/unit/backends/vulkan``), the
WebGPU tests (``tests/unit/backends/webgpu``), the OpenGL ES files, and the
rest. A new test file is run by the job its name puts it in. A ``gates`` job
runs ``ruff check``, ``oglc-check`` and ``mypy OpenGLContext``, and a
``native`` job builds ``native/render_core`` and compares it with the NumPy
paths. All of the suite in one run is:

.. code-block:: bash

   xvfb-run -a python -m pytest -m "not serial and not visual and not performance"

The ``serial`` tests compare wall-clock margins and have a job of their own,
which runs them in one process. The ``visual`` job draws every demo script and
glTF view, so one that raises or draws no frame fails; the comparisons with the
reference images are skipped on llvmpipe.

To reproduce a CI failure on a machine with a GPU, set
``LIBGL_ALWAYS_SOFTWARE=1`` to use the software renderer.

.. _testing-choosing:

Which context a run gets
------------------------

Two settings decide what kind of GL a test gets. Both are set once for the
whole run:

``PYOPENGL_PLATFORM``
   Which PyOpenGL platform module loads, and so which library GL functions
   such as ``glViewport`` come from. On Linux the plugin sets ``egl``, which
   renders without an X display. On other platforms PyOpenGL's default is
   used (WGL on Windows, the OpenGL framework on macOS), and the variable is
   not set.
``OPENGLCONTEXT_BACKEND``
   Which windowing toolkit creates the context: the first of GLFW, pygame, wx
   and GLUT that imports. Without this, the engine takes the first
   registered backend, so machines with different packages installed would
   run different code.

``OpenGLContext.testing.plugin`` sets both before anything imports
``OpenGL``. **A test module must not set them.** A module-level
``os.environ`` write runs during collection, so it applies to the whole
session and to every child process, and the result depends on collection
order. For example, ``PYOPENGL_PLATFORM=egl`` set by one module reaches every
script the suite starts; on Windows, which has no EGL, every GL entry point
is then undefined. OGC161 of the :doc:`static checks <checks>` enforces this
rule on every module's source, and
``tests/unit/context/test_no_configuration_at_import.py`` on what a program imported
during collection settles.

Instead, from the least to the most specific:

- Take the run's context. Most tests need nothing more.

- Use a fixture: ``gl_context``, ``gl_context_compat`` or ``gl_window`` give
  an in-process window of a given profile, and skip where the driver cannot
  provide one.

- Use the ``gl_context`` marker for a test about one kind of context,
  including one that renders in a child process. The marker sets what it
  names, passes it to child processes, restores it afterwards, and skips
  where that kind of context is not available.

- Use ``monkeypatch.setenv`` for a render option that one test needs.

The plugin records the run's configuration before any test module is
imported. It restores that configuration after collection and after every
test.

It restores after collection because importing one of this project's
programs, such as ``oglc-terrain`` or ``oglc-gltf-demo``, sets that program's
renderer choice as it loads. Nothing in the importing module shows this, and
the choice would otherwise apply to the whole run. To import a program
without its settings, use ``import_unconfigured``, for example
``import_unconfigured('OpenGLContext.bin.view')``.

After every test, everything under ``OPENGLCONTEXT_`` and ``PYOPENGL_`` is
restored to the run's values. Those variables are *configuration*: they
decide what kind of context a program gets. The display, the driver's own
variables and the interpreter paths describe the *machine*, and child
processes receive all of them. ``OpenGLContext.testing.gl_env`` separates
the two:

.. code-block:: python

   from OpenGLContext.testing.gl_env import gl_subprocess_env
   subprocess.run([sys.executable, '-c', DRIVER], env=gl_subprocess_env())

A child process started this way gets the machine's variables, the run's
configuration, the settings of the running test's marker, and whatever the
call adds. It gets nothing a previous test left behind.

Each test of ``tests/unit`` has a cache directory of its own
(``XDG_CACHE_HOME``, and ``LOCALAPPDATA`` on Windows), empty when it starts,
so :mod:`OpenGLContext.diskcache` finds nothing an earlier test stored. The
GL and Vulkan drivers keep the shaders they compile under the same
variables, so before the directory moves the suite names the drivers' own
caches where they already are: ``MESA_SHADER_CACHE_DIR`` for Mesa's drivers
(llvmpipe, lavapipe, RADV and the rest) and ``__GL_SHADER_DISK_CACHE_PATH``
for NVIDIA's (``gl_env.driver_caches()``), and ``OPENGLCONTEXT_PROGRAM_CACHE``
for the programs the engine links (:ref:`program-binaries`). The drivers in the suite's
processes and in their children then reuse what earlier runs compiled,
which on the CPU rasterisers is most of what drawing a scene costs. A
suite of an application's own that moves its cache directory does the same.

.. _testing-es-only:

OpenGL ES without desktop OpenGL
--------------------------------

On a platform that has only OpenGL ES (ANGLE on Windows, Android, an embedded
Linux with no desktop libGL), ``OpenGL.GL`` has no library to load, so an ES
program imports none of it. ``OpenGLContext.testing.desktopgl`` refuses those
imports so that a test can show it. The refused modules are ``OpenGL.GL``,
``OpenGL.GLU``, ``OpenGL.GLUT`` and the function and constant tables under
``OpenGL.raw.GL``, ``OpenGL.raw.GLU`` and ``OpenGL.raw.GLUT``. The type
definitions every API shares (``OpenGL.raw.GL._types`` and
``OpenGL.raw.GL._lookupint``) are allowed. Each refusal is recorded, so an
import that the code under test caught and ignored still fails the test.

``run_without_desktop_gl(code)`` runs ``code`` in a new interpreter that is
set up for ES on a software rasteriser with no display
(``OPENGLCONTEXT_API=gles``, ``PYOPENGL_PLATFORM=egl``, ``EGL_PLATFORM=surfaceless``,
``LIBGL_ALWAYS_SOFTWARE=1``), installs the guard before anything imports
OpenGLContext, and returns the completed process. The exit status is non-zero
when ``code`` fails, when any desktop import was tried, or when
``OpenGL.GL`` is in ``sys.modules`` at the end:

.. code-block:: python

   from OpenGLContext.testing.desktopgl import run_without_desktop_gl

   done = run_without_desktop_gl("""
       from OpenGLContext.testing.scenes import scene_context, drawn_image
       from OpenGLContext.scenegraph import basenodes
       with scene_context([basenodes.Shape(geometry=basenodes.Box())], api='gles') as context:
           drawn_image(context)
   """)
   assert done.returncode == 0, done.stderr

This is the complete check, because a module imported before the guard keeps
the names it bound. ``tests/unit/backends/test_gles_without_desktop_gl.py`` uses it to
draw 34 scenes (lit and textured primitives, shadows, bloom,
image-based light, transmission, order-independent transparency, instancing,
text, the overlay, terrain, vegetation, particles, a glTF file), pick, check
that a settled frame makes no GL objects and that no desktop library is mapped. ``forbid_desktop_gl()`` installs the guard in the
running process and raises where desktop OpenGL is already imported.

The ``no_desktop_gl`` fixture and marker guard one test in a process that has
imported desktop OpenGL, as a run of the whole suite has. The desktop modules
already imported are hidden from ``import`` statements while the test runs, and
put back after it, so code that imports them where it uses them is refused. A
module that bound desktop names when it was first imported keeps them, so the
test records imports made at a call and not those made at module level.

.. code-block:: python

   @pytest.mark.no_desktop_gl
   def test_the_es_overlay_draws(es_context):
       ...

A whole run refuses them with ``--forbid-desktop-gl`` (or
``OPENGLCONTEXT_FORBID_DESKTOP_GL=1``), installed before any test module is
imported. A test that is about desktop OpenGL is skipped with the import's
place as the reason: a module that imports it at module level, a test that
imports it in its body, and a test whose fixture makes the desktop backend. A
test that reaches it through the engine or PyOpenGL fails, and that failure is
what the run looks for. A test that fails for another reason fails, whether or
not it imported desktop OpenGL first. The run ends with a line giving how many
tests and modules were skipped for importing it. Pair it with ``OPENGLCONTEXT_API=gles`` to run the tests
that are about the ES path and leave those about desktop OpenGL out:

.. code-block:: console

   OPENGLCONTEXT_API=gles python -m pytest tests/unit --forbid-desktop-gl -m "not serial"

A test that reads GL state back asks ``OpenGLContext.testing.glcontext.current_binding()``
for the module its context's API draws through (``OpenGL.GL`` or ``OpenGL.GLES3``),
so that it runs on either API.

The legacy tests and tutorials about desktop OpenGL import ``OpenGL.GL``
themselves and are not subject to the guard.

.. _conformance:

Testing a graphics API's backend
--------------------------------

``OpenGLContext.testing.conformance`` holds the cases a graphics API's backend
has to pass, one class for each protocol of ``OpenGLContext.render``: the
backend object, resources, programs, targets, draws, pipeline state, errors,
and the device interface of an API driven through a device.  Each case is a
method taking the ``conformance`` fixture, a ``ConformanceTarget`` that holds the
API's backend with a context current (and its device, for WebGPU).  The
fixture runs every case for each registered API, one after the other, with a
small hidden context for ``gl`` and ``gles`` and a software device for ``webgpu``.  An
API the machine cannot make skips, and a case that belongs to the other kind of
API skips with the reason:

.. code-block:: python

   from OpenGLContext.testing import conformance

   class TestResources(conformance.ResourceConformance): pass

   def test_my_case(conformance):
       family = conformance.family()         # skips on an API with no calls on a current context
       conformance.require('compute')        # skips on a context without the feature
       ...

``requires('compute')`` marks a case that runs only where the context has the
capability feature.  ``conformance.CONFORMANCE`` lists every class, and a case is an
ordinary method, so a test can call one on a target of its own making: the
engine's tests do, on a backend with one verb changed, to show the case fails.
:ref:`renderapi-conformance` lists what each class holds a backend to and how to add
a new API.

WebGPU devices in a test
~~~~~~~~~~~~~~~~~~~~~~~~

The ``webgpu_device`` fixture is a new WebGPU device on the software adapter for each
test, closed when it ends; ``webgpu_device_shared`` is one device for every test of a
module, for tests that only read from it.  ``OPENGLCONTEXT_WEBGPU_ADAPTER`` names
another adapter, which outranks the software one.  Both skip, with the reason, where the
machine has no such adapter.  A test that asserts something about the software adapter (that glass
blends by default there, or that a probe is analytic) names it in the definition
(``webgpuAdapter='software'``), because the default adapter is a GPU where the machine has one.  Outside pytest,
``OpenGLContext.testing.glcontext.webgpu_device()`` is the same device as a context
manager, and ``webgpu_unavailable(prefer)`` answers why there is none. The probe it makes is
closed and collected before the call returns: a device left for the garbage collector is released
later, possibly while another device on the OpenGL backend is current, and wgpu's OpenGL backend
aborts the process when a release finds the adapter's EGL context in use.

A window system that presents to a real window is tested against GLFW's native
surface in ``tests/unit/backends/webgpu/test_webgpu_glfw_real_window.py``, skipped unless
``OPENGLCONTEXT_REAL_WINDOW=1`` on a machine with a display server and a Vulkan driver
that presents to it.

Vulkan devices in a test
~~~~~~~~~~~~~~~~~~~~~~~~

The ``vulkan_device`` fixture is a new validating Vulkan device on the software adapter
for each test, closed when it ends; a message from the validation layer fails the test.
``open_vulkan_device`` is a function that opens a device for a ``with`` block and skips,
with the reason, where there is none.  It takes ``prefer`` (the adapter, ``'software'``
by default), ``validation``, ``ray_queries`` and the arguments of
``VulkanDevice.create``.  A fixture of any scope may ask for it::

   @pytest.fixture(scope='module')
   def device(open_vulkan_device):
       with open_vulkan_device(validation=True) as made:
           yield made

Outside pytest, ``OpenGLContext.testing.glcontext.vulkan_device()`` is the context
manager, and ``vulkan_unavailable(prefer=...)`` answers why there is no device.

.. _subprocess:

A whole application in a child process
--------------------------------------

Some tests are about the whole application: that it starts, draws a frame
and exits, that a command-line option reaches the renderer, or that memory
does not grow over a hundred frames. These run in a child process, where a
crash is a return code rather than the end of the test run.

.. code-block:: python

   from OpenGLContext.testing.subprocess_runner import run_test_with_popen

   result = run_test_with_popen(script, args=['--frames', '8'], timeout=30)
   assert result.success, result.stderr

The runner tracks the child's process id, so a timeout kills the child's
whole process tree and not the runner. A context exits by itself after
``OPENGLCONTEXT_AUTO_EXIT_FRAMES`` frames. When
``OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR`` and
``OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME`` are set, it writes a screenshot
there before exiting.

A child that could not draw exits with ``plugin.NO_CONTEXT_STATUS`` (3).
``skip_if_child_had_no_context(returncode, stderr, profile='core')`` makes
that a skip where this machine has no context of that profile, and a failure
showing the child's error output where it has one:

.. code-block:: python

   import subprocess
   import sys

   from OpenGLContext.testing.gl_env import gl_subprocess_env
   from OpenGLContext.testing.plugin import NO_CONTEXT_STATUS, skip_if_child_had_no_context

   #: The child program: it draws, or exits with NO_CONTEXT_STATUS where it cannot.
   DRIVER = f'''
   import os, sys
   try:
       from OpenGLContext.testing.glcontext import hidden_window
       with hidden_window():
           pass                                    # draw and check here
   except Exception as error:
       sys.stderr.write('NOGL %r\\n' % (error,))
       os._exit({NO_CONTEXT_STATUS})
   '''

   def test_the_child_draws():
       proc = subprocess.run([sys.executable, '-c', DRIVER], capture_output=True,
                             text=True, env=gl_subprocess_env())
       skip_if_child_had_no_context(proc.returncode, proc.stderr)
       assert proc.returncode == 0, proc.stderr

Build the child's environment rather than copying the parent's. The
parent's environment can hold ``OPENGLCONTEXT_*`` variables set by tests or
by imported programs. A child started with ``dict(os.environ)`` renders with
all of them, so its result depends on which tests ran first.
``gl_subprocess_env()`` starts from the system and graphics variables only
and adds what the caller names. ``renderoptions.clean_environment()`` does
the same, for a caller that wants the full list of what is removed. Use one
of them for any child whose frame will be compared against a reference.

Tests can send events to a child process over a socket to click, type and
request a capture. ``OpenGLContext.testing.event_injector`` has both ends.
Both are given the same path: ``--event-socket`` on the application, and
the same string to ``EventSender``. The transport is a Unix domain socket
where the platform has them; otherwise it is a loopback TCP port, whose
number the listener writes to a file at that path. A second transport,
``--event-stdin``, reads events from standard input. It makes standard input
non-blocking with ``fcntl``, so it works on POSIX systems only.

.. _pixels:

Comparing pixels
----------------

``OpenGLContext.testing.framebuffer_comparison`` reads a frame back and
compares it with an approved reference. The comparison uses a **percentage
tolerance**: by default, up to 2% of pixels may differ by more than 5 in any
channel. It is not a byte-for-byte match, because rasterisation,
anti-aliasing and gamma differ between GPUs. For byte-identical references,
use a software rasteriser (``LIBGL_ALWAYS_SOFTWARE=1``).

Adaptive rendering
~~~~~~~~~~~~~~~~~~

The number of directional-shadow cascades and the image-based lighting mode
both adapt to the frame rate. A capture fixes them, so the compared frame
does not depend on when it was taken. ``OPENGLCONTEXT_SHADOW_CASCADES=n``
fixes the cascade count, and a capture fixes the IBL at the mode the GPU
supports. A scene loaded through the viewer also fixes its ``anim_time``.

A run counts as a capture when it is bounded by
``OPENGLCONTEXT_AUTO_EXIT_FRAMES``, or when the viewer is running a settle
capture. The adaptive code paths check ``Context.renderingForCapture``. For a
run that is neither, ``OPENGLCONTEXT_IBL=full`` or ``analytic`` fixes the IBL
mode by name. The viewer's own ``capturing`` flag is narrower: it is set only
for a settle capture, and makes the viewer load its scene before the main
loop starts and run no simulation.

Time in a capture
~~~~~~~~~~~~~~~~~

``oglc-gltf-regression --rays`` draws at least 600 frames and waits no wall-clock
time before reading the picture, since the traced view chooses its rays by
frame number.

A capture counts frames, not seconds. A scene animated by the wall clock
reaches a different point on a fast machine than on a slow one. Under
``OPENGLCONTEXT_AUTO_EXIT_FRAMES`` the engine's time source is a
``FixedStepClock`` that starts at zero and advances one frame's worth per
``OnDraw``. A ``TimeSensor`` one third of the way through its cycle is at
the same point in every run on every machine. ``OPENGLCONTEXT_CAPTURE_FPS``
sets a rate other than the default 60, or ``0`` to use real time, and
``OPENGLCONTEXT_CAPTURE_START`` a start other than zero.

Everything that reads ``OpenGLContext.events.systemtime`` follows this
clock, which includes every ``Timer`` and every ``TimeSensor``. Code that
calls ``time.time()`` directly does not; call ``systemtime.systemTime()``
instead to make it reproducible. A background thread that changes the
scene on a schedule waits until ``systemTime()`` reaches the next change
rather than calling ``time.sleep()`` for the interval, as
``tests/selectrendermode_threads.py`` does. State updated from ``OnIdle`` does not
follow the clock either, because the main loop calls ``OnIdle`` as often as
it can. Scripts that update their scene there are listed in
``RANDOMIZED_SCRIPTS`` in ``tests/helpers/script_suite.py`` and are checked only
for their exit status.

.. _reference-images:

Reference images
~~~~~~~~~~~~~~~~

The images are drawn on a GPU. On a CPU rasteriser the suite renders each view
and skips its comparison.

The reference images are in ``tests/reference_images``, a git submodule
pointing at the ``openglcontext-reference-images`` repository. The images
are large and are updated on their own schedule. The PNG files are stored in
`Git LFS <https://git-lfs.com/>`__, so run ``git lfs install`` once per
machine; otherwise the checkout contains pointer files instead of images.
Clone with the submodule, or fetch it into an existing checkout:

.. code-block:: bash

   git lfs install                                      # once per machine
   git clone --recurse-submodules https://github.com/mcfletch/openglcontext
   git submodule update --init tests/reference_images   # in an existing clone

The top level holds one frame per test script, named after the script.
``gltf_baseline/`` holds the glTF conformance baselines: one PNG and one JSON
file of capture parameters per sample scene. ``oglc-gltf-regression``
compares against them, and ``--bless`` makes the renders the last run drew,
as its report shows them, the new baselines; it draws nothing itself. A scene
whose ``SceneSpec`` sets ``shadows`` is captured with shadow maps; every other
scene is captured without them. Set
``OPENGLCONTEXT_GLTF_BASELINE`` to use a copy stored elsewhere.
A capture pins ``OPENGLCONTEXT_IBL`` and ``OPENGLCONTEXT_TRANSMISSION`` to
``full``, as it pins three shadow cascades: on a CPU rasteriser (llvmpipe,
lavapipe) their ``auto`` is the analytic sky and blended glass, which no baseline
shows.

Vulkan has baselines of its own in ``gltf_baseline/vulkan/``, the same layout,
since it draws every view with passes and shaders of its own.
``oglc-gltf-regression --api vulkan`` draws the views on Vulkan and compares
them with those; ``--api vulkan --bless`` makes them from the renders drawn on
Vulkan and writes nothing in desktop GL's folder, and a render is blessed only
as the API it was drawn with (each render's JSON names it, with the device it
was drawn on). The report of a Vulkan run shows desktop GL's baseline in a
column beside each render, and the verdict line ends with how much of the frame
differs from it (``desktop GL 0.35% differ``); that comparison is for review and
never fails the run. A view with no Vulkan baseline is ``UNBASELINED``, with the
command that makes it. The suite compares every view drawn on Vulkan with its
Vulkan baseline in ``test_view_matches_baseline_on_vulkan``, and fails a view
that has none.

The views are drawn without the caller's ``OPENGLCONTEXT_*`` rendering settings,
``OPENGLCONTEXT_VULKAN_ADAPTER`` and ``OPENGLCONTEXT_NATIVE`` included. The
Vulkan loader's ``VK_DRIVER_FILES`` does reach them: name lavapipe's file
in it to draw on the CPU. The first line printed names the device the views are
drawn on.

``--api gles`` draws the views through OpenGL ES and compares them with desktop GL's baselines. ``--api webgpu`` draws
them through WebGPU, whose device pass is Vulkan's, and compares them with Vulkan's baselines under Vulkan's tolerances
and waivers. A WebGPU view with no Vulkan baseline is compared with desktop GL's, and its verdict line ends with
``against desktop GL's baseline``. ``--bless`` takes neither, so each set of baselines is only written from the API it
belongs to.

A view drawn on Vulkan without rays has no bounce light. The scenes that ask for a probe grid on desktop GL
(``SceneSpec.probe_grid``) are drawn with ``OPENGLCONTEXT_EMISSIVE_LIGHTS`` on, so the glowing shapes that light them light
the raster picture too, unshadowed. ``test_gltf_baselines_not_blank`` fails any baseline that is mostly black or mostly white;
a light test dark by design, or a view with a known defect, is listed in the test with its reason.

``scripts/quality_cycle.py TAG [VIEW ...]`` draws a set of views on Vulkan raster, Vulkan rays and desktop GL (``MODES=vk``
for one), prints each picture's mean luma and its share of black and white pixels with ``BLACK`` or ``WHITE`` where it is mostly one,
and writes a contact sheet. A raster view takes about two seconds, so it serves as the loop for a change to how a scene is lit.

The ray-traced view has baselines of its own in ``gltf_baseline/vulkan_rays/``.
``oglc-gltf-regression --rays`` draws, on Vulkan, the scenes whose ``SceneSpec``
sets ``rays``, with the raster pass's traced shadows, reflections and bounce
light and with glowing surfaces made into lights
(``OPENGLCONTEXT_SHADOW_METHOD``, ``OPENGLCONTEXT_REFLECTIONS``,
``OPENGLCONTEXT_GI`` and ``OPENGLCONTEXT_EMISSIVE_LIGHTS``; see
:doc:`vulkan`). Bounce light is traced at every pixel with 16 rays
(``OPENGLCONTEXT_RAY_GI_FAR=0``, ``OPENGLCONTEXT_RAY_GI_RAYS=16``), where an
interactive view traces one ray and takes the irradiance cache past 6 m. A scene whose ``SceneSpec`` sets ``rays_averaged`` is drawn with
``quality.temporalAA``, which averages the grain of the sampled shadows of its lamps. It cannot be combined with ``--api gl``. ``--rays --bless``
blesses only renders whose JSON records ``"rays": true``, and a raster
``--bless`` leaves them. The suite compares each such view in
``test_ray_traced_view_matches_baseline``, and holds it to the Vulkan
tolerances and waivers.
A run that draws stops with the reason on a device that traces no rays.

The roster's rendering research scenes (``Research*``) are members of the
``openglcontext/gltf-research-scenes`` content pack, a 1.3 GB release of 31
scenes made for rendering research
(`gltf-research-scenes <https://github.com/ErfanMo77/gltf-research-scenes>`__).
A run that draws one installs the pack first if it is not installed, as
``oglc-view --pack`` does, and the report shows the picture each scene was
published with (most drawn with Blender's Cycles) in the upstream column.
Each is shot from its own camera and drawn in the ray-traced view as well. A
scene is lit and tone mapped as its published picture was, by the
``reference_render`` of its ``conversion.yaml``: the Khronos PBR Neutral curve
at the picture's exposure (``SceneSpec.tone_mapping`` and ``exposure``, passed
to the viewer as ``OPENGLCONTEXT_TONE_MAPPING`` and ``--exposure``),
and the panorama it was rendered in, a member of the pack, at the picture's
strength (``environment`` and ``environment_intensity``). A panorama's sun is
drawn as a directional light that casts shadows, and the sky without it as the
image-based light (``sun_light``, the viewer's ``--sun-light``). Each is
captured with its shadows, since its picture is path traced, and with no light
but its own (``lights='off'``): the viewer's default rig is not added to a
document with no punctual lights. A scene rendered with no environment is drawn
against black with no image-based light, lit by its glowing surfaces alone.
In the raster views each is drawn with screen-space reflections and ambient
occlusion (``SceneSpec.screen_reflections`` and ``ambient_occlusion``, the
viewer's ``--screen-reflections`` and ``--ambient-occlusion``); the ray-traced
view traces its own.
Desktop GL has no traced bounce light, so each scene is drawn there with a
light-probe grid over it (``SceneSpec.probe_grid``, passed to the viewer as
``OPENGLCONTEXT_SCENE_PROBE_GRID``; :ref:`probegrid-scene`), and its capture
waits for the grid's light to settle.
Each scene keeps its source's
licence. The two whose terms restrict their use, ``sss-dragon`` (the Stanford
3D Scanning Repository's research terms) and ``transparent-machines``
(Beeple's project terms), have no committed baseline.

What a glTF view is held to is in ``OpenGLContext.testing.gltfconformance``, which the
suite and the command both read, so a view has one standing under both:

* ``TOLERANCES`` - scenes whose frame differs between drivers by more than the
  general 2% of pixels (a pixel differs when a channel is more than 8 apart), each
  with its percentage and the reason beside it.
* ``VULKAN_TOLERANCES`` - scenes, or single views by slug (``Parthenon__cam06``), whose
  frame differs between Vulkan devices by more than the general tolerance. A run drawn
  on Vulkan is held to these and to the general tolerance, against the Vulkan
  baselines, and not to ``TOLERANCES``, which are differences between desktop GL
  drivers.
* ``WAIVERS`` - scenes whose glTF feature is not implemented. The suite draws each
  and compares it under a strict ``xfail``, so a view that matches its baseline
  fails the run until its waiver is removed. The command compares them and
  reports the difference as ``WAIVED`` without failing the run.
* ``GL_WAIVERS`` - scenes waived against desktop GL's baselines, in the same way:
  on desktop GL, OpenGL ES and WebGPU.
* ``VULKAN_WAIVERS`` - scenes Vulkan's raster pass draws short of what they show,
  waived on Vulkan only and given no Vulkan baseline; a Vulkan run reports each as
  ``WAIVED`` and shows it beside desktop GL's baseline. The ray-traced view of such
  a scene is compared with its own baseline.

A waived scene may have no baseline. The suite then draws it, fails if it draws
nothing, and otherwise records an expected failure.

Four views are drawn at a time, each in a process of its own; ``--jobs N`` sets how
many. ``--jobs 1`` is for a machine short of memory, since a large research scene
holds a few gigabytes while it is drawn.

The command prints one line per view as it is drawn (``DREW``, which says the
viewer wrote an image and nothing about how it compares) and, once the report is
built, one verdict line per view: ``MATCH``, ``REGRESSED``, ``WAIVED``,
``UNBASELINED`` or ``ERROR``, with the percentage of the frame that differs
and the percentage allowed. A run ends with the counts of each, and exits 1 where any
view regressed or failed to draw. A baseline directory with no images in it
(a checkout without the reference-images submodule) fails the run: nothing was
compared, and ``--first-run`` says that the baselines are yet to be made from
the run's renders (``oglc-x3d-regression`` takes it too). ``--tolerance`` is the least a view is held to, so a scene's own tolerance
raises it and never lowers it; ``--api vulkan`` selects the Vulkan baselines and
tolerances, with ``--report-only`` and ``--bless`` as with a drawing run.

``x3d_baseline/`` holds the same for Web3D's X3D examples, one PNG and one
JSON record per document, which ``oglc-x3d-regression`` compares against
(``OPENGLCONTEXT_X3D_BASELINE`` for a copy elsewhere).

Without the submodule the unit suite still runs: its glTF conformance tests skip, naming the
repository, and ``oglc-gltf-regression`` fails with the directory it found empty. A view with no
reference image among the others is reported as ``UNBASELINED`` and does not fail.

.. _testing-regression-status:

Every check on one page
-----------------------

``oglc-regression-status`` writes one HTML page of every regression check on
every graphics API:

.. code-block:: bash

   oglc-regression-status --run                                  # draw every check on every API, then write the page
   oglc-regression-status --run --check samples --api vulkan     # draw one again; the others stay as they were
   oglc-regression-status --run --check gltf --only Duck
   oglc-regression-status                                        # write the page from what is drawn

.. list-table::
   :header-rows: 1

   * - ``--check``
     - Views
   * - ``gltf``
     - The glTF scenes of ``oglc-gltf-regression``
   * - ``samples``
     - The X3D node samples, as ``oglc-x3d-regression --samples`` draws them
   * - ``x3d``
     - Web3D's X3D examples, as ``oglc-x3d-regression`` draws them
   * - ``scripts``
     - The scripts and tutorials of ``tests/test_all_scripts.py``

Each check is drawn with every ``--api``: ``gl``, ``gles``, ``webgpu``, ``vulkan``, and
``rays``, which is Vulkan with traced shadows, reflections and bounce light. The glTF
scenes ray traced are those whose ``SceneSpec`` sets ``rays``. The ray-traced view has
baselines of its own, in the ``vulkan_rays`` folder of each check's reference images.

The table at the top of the page counts the verdicts of each check on each API,
with the time they were drawn, and the revision where it is not the present one.
A check that has not been drawn on an API reads ``not run``. Below the table each view is a row holding its
render on every API and the reference render where the check has one. The row is
chosen by check, API, verdict and part of a name. Click a render to see it large
with its baseline, its difference and the reference; the left and right arrow
keys go from one API to the next.

The renders, the verdicts and the page (``index.html``) are under
``tests/regression_status``, one folder for each check and API, which git ignores.
``--root`` names another directory. The output of each run is in ``run.log`` in
its folder. The page links to the images beside it, so it is moved with the
directory.

The command exits 1 where any view on the page is ``ERROR`` or ``REGRESSED``, where
a check it was asked to draw left no verdict, and where nothing has been drawn. It
blesses nothing: use the check's own command for that.

``oglc-gltf-regression`` and ``oglc-x3d-regression`` record their verdicts in the
``verdicts`` folder of ``--out-dir``, and the script suite in the directory given
by ``--script-results`` (``tests/result_images`` by default), one JSON file for each view
(``OpenGLContext.testing.verdicts``). The page holds the verdicts of runs made straight
into its folders as well:

.. code-block:: bash

   oglc-gltf-regression --api gles --out-dir tests/regression_status/gltf-gles
   oglc-regression-status

.. _testing-scripts-api:

The script suite and the graphics API
-------------------------------------

``tests/test_all_scripts.py`` runs each script as it runs from a shell. With
``OPENGLCONTEXT_API`` unset, a script that declares its API
(:ref:`rendering-apis-declaring`) runs on that API, and any other on the
:ref:`default <rendering-apis-default>`: ``vulkan`` on Windows and Linux, with
``gl`` where Vulkan is unusable, and ``gl`` elsewhere. Set
``OPENGLCONTEXT_API`` to run every script on one API:

.. code-block:: console

   python -m pytest tests/test_all_scripts.py                          # each script's own default
   OPENGLCONTEXT_API=gl python -m pytest tests/test_all_scripts.py     # desktop OpenGL

Every run compares with the same reference images, so a failure on one API that
passes on another is a difference between the two APIs' pictures.
``oglc-gltf-regression`` and ``oglc-x3d-regression`` draw on ``gl``, whatever
``OPENGLCONTEXT_API`` names, unless ``--api`` or ``--rays`` says
otherwise, and fail a render whose process reports drawing on another API. ``hidden_window`` and the ``gl_context`` fixtures make GL contexts.
A context a test builds itself takes the engine's default, so a test about GL
says ``api='gl'`` or asks for the ``desktop_gl`` fixture.
Where the variable names an API, the suite skips the scripts that cannot run on
it, as ``OpenGLContext.testing.scriptapi.script_api_reason`` reads them from
their declarations and source:

- a script whose declared APIs do not include it;
- a script that sets ``profile = 'compatibility'``, or calls a ``gl``, ``glu``
  or ``glut`` function, or ``OpenGL.GL.shaders``, from a desktop OpenGL package
  (``gl`` only). Importing a package for its enums does not count;
- a script with GLSL shader nodes (``GLSLObject``, ``GLSLShader``, or an X3D
  document's ``ComposedShader`` in GLSL) or ``renderer = 'vrml97'`` (``gl`` and
  ``gles`` only).

A module beside a script that the script imports counts as part of it.

``tests/unit/tooling/test_script_api_needs.py`` fails for a demo script or
``OpenGLContext.bin`` command that needs one of those APIs and declares none.
It reads source, so a script that depends on desktop OpenGL through an engine
node or pass is declared by hand, after the suite shows it.

.. _teardown:

Releasing contexts
------------------

A window is closed through the context that owns it, and the engine's caches
are released while that context is still current. The render pass, the
shader programs, the text renderers and the teapot's vertex arrays hold GL
*names*, and a name is only valid in the context that created it. Closing
one of two windows without making it current first releases names in the
wrong context: the live context loses its programs, and the caches keep the
closed context's names, which can then refer to whatever the driver reuses
them for.

Some driver stacks crash while freeing a context, inside the driver. Two are
known, both under GLFW's Wayland backend, which reaches the driver through
EGL:

- an NVIDIA driver, which crashes in about one teardown in ten inside
  ``libnvidia-eglcore``;
- a Mesa driver, which aborts on an invalid free.

A crash at teardown shows up in whichever test runs next, so it looks like
interference between tests. A ``SIGABRT`` cannot be caught, so one bad
teardown ends the whole run. A test process does not need to release its
contexts, because the operating system reclaims them when the process
exits. On an affected stack, the plugin therefore skips both teardown calls
for the session, and the leaked windows use some memory until the run ends.

The plugin tests the machine rather than assuming.
``OpenGLContext.testing.glfwteardown`` creates and frees windows in a child
process before any test opens a window. If the child aborts, the machine is
affected. On an unaffected machine the engine's normal release path, the
same code an application runs on exit, runs as usual and stays under test.
The workaround applies only on machines that have the defect.

The probe frees 100 contexts, not one. The crash happens in a fraction of
teardowns, so a single teardown would usually pass on an affected stack.
With 100 cycles, the chance of missing a one-in-ten fault is about three in
a hundred thousand. The probe takes about a third of a second, most of it
spent starting the child and opening the first window.

``OPENGLCONTEXT_GLFW_TEARDOWN`` sets the answer for a run on a known stack,
and skips the probe:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Value
     - Effect
   * - ``auto`` (the default)
     - Probe the machine once and act on the result.
   * - ``native``
     - Release every context.
   * - ``neutralised``
     - Leak the contexts: destroy no window and do not terminate GLFW.

.. _ngg-culling:

Back faces with a vertex at clip w = 0
--------------------------------------

Mesa's radeonsi driver culls triangles in the vertex stage (NGG culling) on
GFX10 and later GPUs, and turns the rasterizer's own face culling off while
it does. A triangle with a vertex exactly on the plane through the eye (clip
w = 0) comes out of its face test as infinite or NaN and is drawn whichever
way it faces. On Mesa 25.2.8 with a Radeon 8060S (gfx1151), a solid Cone
centred on the viewpoint has its apex and base centre on that plane, so seen
from inside it fills the view instead of drawing nothing, and
``glCullFace(GL_FRONT_AND_BACK)`` does not stop it. ``AMD_DEBUG=nonggc``
turns the vertex-stage culling off, and the same draws then cull. Moving the
viewpoint 0.01 units along the view axis culls them as well.

The driver compiles the culled variant of a shader after its first draw of
more than 128 vertices, and frames drawn before that variant is ready are
correct. The tests that look at a solid shape from inside
(``tests/unit/scenegraph/test_primitive_solid.py``) draw a frame or two each, so beside
the rest of the suite they meet the fault in a few of every 1,000 runs.
``OpenGLContext.testing.drivercull`` draws a solid Cone from inside in a
second window, with the first open, in a child process before the session
opens its first window; on an affected stack that draw shows the cone on
every run. Where it does, the plugin adds ``nonggc`` to ``AMD_DEBUG`` for
the session. The driver reads the variable as it starts, and the xdist
workers and script tests the run starts inherit it. Where the draw is black,
or the driver is not radeonsi, the driver is left as an application runs it.
The probe takes about 1.3 seconds. ``tests/unit/passes/test_driver_culling.py``
draws the second window in the test process and fails if its back faces are
drawn.

The plugin's switch applies to test sessions only. An application on an
affected stack draws the same faces wherever a culled triangle has a vertex
at clip w = 0, in its first window or any other. Set ``AMD_DEBUG=nonggc`` in
its environment before it starts, at the cost of the driver's vertex-stage
culling (:ref:`radeonsi-back-faces`). The Mesa report, with a C program that
shows the fault without the engine, is ``plans/MESA-NGG-CULLING-W0.md``.

``OPENGLCONTEXT_NGG_CULLING`` sets the answer for a run on a known stack,
and skips the probe. The plugin writes the decision back into it, so a child
process does not probe again:

.. list-table::
   :widths: auto
   :header-rows: 1

   * - Value
     - Effect
   * - ``auto`` (the default)
     - Probe the machine once and act on the result.
   * - ``on``
     - Leave the driver's vertex-stage culling on.
   * - ``off``
     - Add ``nonggc`` to ``AMD_DEBUG``.

.. _timeouts:

Test timeouts
-------------

The suite runs under ``pytest-timeout``, set in ``pyproject.toml`` to
``timeout = 300`` with ``timeout_method = "thread"``. The slowest test that
completes normally takes about 25 seconds, so the limit only catches hangs.

The thread method is required. The default *signal* method raises from a
``SIGALRM`` handler, and Python runs signal handlers only when the main
thread next executes bytecode. A thread waiting on CPython's import lock
never does, because that lock is taken with the GIL released and cannot be
interrupted. A process in that state ignores the timeout and ``SIGTERM``;
only ``SIGKILL`` ends it. The thread method uses a watchdog thread that
prints every thread's stack and ends the process, so a hang becomes a failed
run with the stacks in its output. It ends the whole session, not only the
one test. Treat any timeout as a defect to fix.

A test that waits for a background resource load should wait on the loader
pool, not on a thread name or a sleep; see :ref:`Loading without stopping
the frame <background-loading>`.

.. _skipping:

When a test may skip
--------------------

A skip says the machine lacks something the test needs. Decide it with a
check that does not run the code under test, before that code runs: the
``gl_context`` fixtures and ``gl_available()`` for a GL target,
``profile_unavailable(profile)`` for a context of one profile,
``offscreen_unavailable(profile)`` for a windowless one (all three in
``OpenGLContext.testing.glcontext``), ``pytest.importorskip`` for an optional
package, ``sys.platform`` for a platform. The two ``*_unavailable`` functions
return the reason to skip, or ``None``, and ask once per profile for the
process. Do not catch an exception from the code under test and skip on it.
A loader that raises, a viewer that hangs or a renderer that crashes is then
reported as skipped, in a run that reads green.

A test that reads a published sample, such as a Khronos model or a Poly
Haven panorama, needs a copy in the resolver's cache or a connection to the
host that serves it. ``OpenGLContext.testing.network.unreachable(url)``
answers that without fetching anything, and returns the reason to skip or
``None``. A host that answered is not asked again in the run; one that did not
is asked again after ``RETRY_SECONDS`` (30), so a moment without a network
early in a run does not skip every later test that needs it:

.. code-block:: python

   from OpenGLContext.testing.network import unreachable

   def test_the_duck_loads():
       reason = unreachable(DUCK_URL)
       if reason:
           pytest.skip(reason)
       scene = load(fetch_to_cache(DUCK_URL))

The fetch then runs unguarded, so a defect in the resolver or the loader
fails the test. A host's answer is kept for the life of the process, and a
host that does not accept a connection within five seconds counts as
unreachable.

A physics handler that raises
-----------------------------

The plugin sets ``OPENGLCONTEXT_PHYSICS_HANDLER_ERRORS=raise`` where the
variable is unset, so a physics handler, step code or posted function that
raises makes the next ``Physics.frame`` or ``step`` raise it, and the test
fails on it. A test of the logging itself makes its service with
``PhysicsDefinition(handlerErrors='log')``.

.. _conventions:

Test conventions
----------------

Each convention is a function in a module of ``OpenGLContext.testing`` and a
fixture of the plugin of the same name, so a test either imports it or asks
for it. Each raises an ``AssertionError`` subclass saying what it found, and
each name starts with ``check_``, which is how the ``openglcontext-checks``
rule OGC222 counts a test calling it as one that asserts. The engine's own
use of each is named below; those tests are the fuller examples.

A scene drawn in the test
~~~~~~~~~~~~~~~~~~~~~~~~~

``OpenGLContext.testing.scenes.scene_context(children, size=(96, 96))`` is a
context drawing a scenegraph of ``children``, current for a ``with`` block
and released when it ends. It draws with desktop OpenGL unless
``api``, ``OPENGLCONTEXT_API`` or the ``base`` class names another API. The context is the interactive context of the
backend the run uses, or ``base`` where a project has its own. It is hidden,
does not wait for the display's refresh, draws no frame-rate counter and pins
image-based lighting to ``analytic``; ``environment`` sets further
``OPENGLCONTEXT_*`` values for the block and puts the old ones back, and any
other keyword is a ``ContextDefinition`` field. ``context.OnDraw(force=1)``
draws a frame, and ``drawn_image(context)`` draws one and returns it as a
top-down ``(H, W, 3)`` array. ``settled_image(context)`` draws frames until
the context wants no more (``shapesPreparing()`` and ``framesToConverge()``
are 0) and returns the last, for a scene the pass makes over several frames
(:ref:`vulkan-build-pace`) or a ``quality.temporalAA`` history; it raises
``AssertionError`` after ``limit`` frames, 600 by default; a scene with ``gi.method='rays'`` wants 400 frames of its bounce light after its ray scene is built
(:ref:`vulkan-ray-gi`), on top of the frames the build takes, so a test of one names a ``limit`` that allows for both. The Vulkan and WebGPU pass builds in slices of wall-clock time, so the number of frames before a scene is whole depends on the machine's load; the ``built_at_once`` fixture of ``tests/unit`` lifts the slices, for a test whose picture settles over frames after the scene is whole. The ``scene_context`` fixture skips the test
where no core-profile context can be made.

``draw_scene(children, frames=1, each=None, settle=False, **definition)`` is the
context opened, drawn and released in one call, returning the last frame::

   picture = draw_scene([shape], size=(96, 96), frames=3, api='vulkan')

``definition`` is ``scene_context``'s arguments. ``settle=True`` reads the last
frame with ``settled_image``. ``each`` is called with the context after each
frame, to check what the context holds while it is open.

.. _testing-software-rasteriser:

A scene drawn on a CPU rasteriser
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``scene_context(children, software=True)`` draws the scene on a CPU rasteriser whatever the
machine's GPU is: desktop GL on the software device of an EGL display (the EGL window system with
``LIBGL_ALWAYS_SOFTWARE`` set for the context, so the process keeps a GPU for the contexts that do
not ask), and WebGPU on the software adapter (``OPENGLCONTEXT_WEBGPU_ADAPTER=software`` for the
block, which outranks an adapter the definition or the run's environment names).  Where the run's
GL is a CPU rasteriser already, desktop GL is drawn as it would be without the keyword.

The CPU rasterisers are Mesa's: llvmpipe for GL and lavapipe for WebGPU and Vulkan (the
``mesa-vulkan-drivers`` package on Debian and Ubuntu).  The tests that compile GLSL for Vulkan
need ``glslangValidator`` (``glslang-tools``).  The tests of the guide's pass listings need
the native recorder, ``pip install ./native/render_core`` (a Rust build), and skip without it.  The glTF baselines are in the
``tests/reference_images`` submodule, which ``git submodule update`` brings to the commit this
checkout records.

A test that compares the pictures of two APIs asks for it on both sides, so that the comparison is
between two devices of one class.  A GPU's driver draws a few pixels of a picture differently from
another driver and from a CPU rasteriser: where a point sprite lands, which side of a zone's edge a
fragment is on, a triangle's edge pixel.  Those pixels differ by up to 255 of 255; on the 527 scenes
of the parity suites on a Radeon 8060S, radeonsi's GL differs from llvmpipe's by more than 2 in 138, and from RADV's
WebGPU in 96.  ``test_webgpu_parity.py``, ``test_webgpu_layers_parity.py`` and
``test_webgpu_volume.py`` hold llvmpipe and lavapipe to 2 of 255 (a few scenes to a tolerance of their
own) and draw both pictures with ``software=True``; ``test_webgpu_backends.py`` pairs each wgpu backend
with the desktop GL that draws as it does.

``glcontext.software_unavailable(api)`` answers why a machine cannot, or ``None``, and
``api_unavailable(api, software=True)`` asks it before the profile; a skip says so.  The Vulkan and WebGPU
adapter variables outrank the adapter a call asks for, so ``vulkan_unavailable(prefer='software')`` under
``OPENGLCONTEXT_VULKAN_ADAPTER=nvidia`` finds the GPU and answers ``None``.  A test that needs a CPU device
asks ``software_unavailable``, which asks under the environment ``software_settings`` gives the scene, and
skips on a machine whose only devices are GPUs; a test that prefers the CPU rasteriser and can run on any
device asks ``vulkan_unavailable(prefer='software')`` or ``webgpu_unavailable('software')`` and runs on the
GPU the variable names.  The probes remember an answer for each adapter asked for and each value of the adapter
variable and ``LIBGL_ALWAYS_SOFTWARE``, so a test that sets the variable gets the answer for it.  Desktop GL has a
CPU device only on an EGL display, so Windows and macOS skip these comparisons when their desktop GL is a GPU,
with that reason.  ``glcontext.software_settings(api)`` is the definition fields and
environment the keyword adds, for a test that makes its context another way.

A Vulkan test of buffers, uploads or the audit does not assume that a buffer is host-visible: on a discrete card
a buffer that is not staging or read-back memory is reached by copies, and a stream buffer is reached in place only
where the card has resizable BAR.  Such a test takes the memory layout the device places its buffers by from the ``MEMORY``
parameters of ``glcontext.VULKAN_MEMORY`` (the device's own, ``window`` and ``resizable``, which
``VulkanDevice.create(memory=...)`` gives any device) so that it runs the same paths on a machine whose memory is shared
with the host.  A test that writes a buffer in place uses a staging buffer (``BufferUsage.COPY_SRC``), which is
host memory on every layout; a test that counts submissions waits for the device first, since reading a buffer the host
cannot reach is a submission of its own.

A picture whose pixels come from a hash (an X3D noise generator, the start of a volume's ray in its
step) is the same on a GPU and on a CPU rasteriser, because the hash is made of integer arithmetic; a
sine of a large number is rounded by each device, and its fractional part is a different pattern on each.
``tests/unit/backends/webgpu/test_webgpu_device_agreement.py`` draws such scenes on both classes of device and compares them.

A memo follows every input
~~~~~~~~~~~~~~~~~~~~~~~~~~

A memo keeps an answer against what it was made from. An input it does not
compare is an edit it does not see, and the next frame is drawn from the
stale answer. ``OpenGLContext.testing.memo.check_memo_inputs(ask, inputs,
fresh=...)`` takes a way to ask the memo, one edit per input (a mapping of
name to callable, or ``(name, edit)`` pairs, applied in order), and the
computation with no memo in the way. It applies each edit and fails naming
every input whose edit the memo did not follow, every edit after which the
memo answers differently from ``fresh``, and every edit that changes nothing:

.. code-block:: python

   from OpenGLContext.testing.memo import check_memo_inputs

   def test_the_level_memo_follows_its_fields():
       check_memo_inputs(ask, [
           ('LOD.range', lambda: setattr(node, 'range', [20.0, 30.0])),
           ('LOD.hysteresis', lambda: setattr(node, 'hysteresis', 0.0)),
       ], fresh=lambda: [node.levelAt(distance, 1.0, 1.0)])

Make the nodes an edit sets before the edits start: making a node sets its
fields, and a field set moves the generation counts memos compare, which
would hide a missed input. ``same`` compares two answers where ``==`` does
not. ``tests/unit/scenegraph/test_memo_inputs.py`` holds the batching, mirror,
level-of-detail and zone placement memos to it.

A still frame asks nothing new of GL
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A frame of a scene nothing has changed in should find every buffer, texture
and program made and filled. ``OpenGLContext.testing.stillframe.
check_still_frame(draw, allocations=0, uploads=0, compiles=0, warmup=3)``
draws ``warmup`` frames, counts the GL calls of the next, and fails where the
frame made more GL objects, filled more buffers or textures, or compiled or
linked more than the floors given. The failure names each call and the line
that made it:

.. code-block:: python

   from OpenGLContext.testing.stillframe import check_still_frame

   def test_the_menu_over_the_level_costs_nothing(scene_context):
       with scene_context(level_children) as context:
           check_still_frame(lambda: context.OnDraw(force=1), warmup=8)

``counting_gl(names)`` is the shim underneath: it replaces each named entry
point wherever a loaded module or PyOpenGL's buffer implementation holds it,
counts the calls from any thread, and puts every one back. A function that
bound an entry point to a local name before the count began is not counted.
``tests/unit/passes/test_still_frames.py`` holds six scenes to a floor of nothing.

Cost that grows with the scene
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

``OpenGLContext.testing.scaling.check_scaling(prepare, n=..., most=...,
factor=4, measure='time')`` builds the scene at ``n`` and at ``factor * n``
with ``prepare(size)``, which returns the work as a callable, runs the work
once at each size and then measures it, timing the two sizes in turn so
that both see the same load, and fails where the larger costs more
than ``most`` times the smaller. ``measure='count'`` takes the number the work
returns (objects touched, records built) instead of its time; a count is the
same on every machine and is the better measure where the work can give one.
A timed test carries the ``serial`` marker, and the fixture refuses one that
does not. Linear work at a factor of 4 costs about 4 times as much, work
independent of the scene about 1, and work growing as the square about 16:

.. code-block:: python

   @pytest.mark.serial
   def test_classifying_grows_with_the_objects(check_scaling):
       def prepare(objects):
           table, lows, highs = road(objects)
           return lambda: table.classify_many(lows, highs)
       check_scaling(prepare, n=5000, most=6.0)

The larger scene is the smaller one extended: a road four times as long and
as wide as before, so the objects near any one of them are as many at both
sizes. A scene that grows in every direction changes the work per object as
well as the number of objects, and the ratio then measures both.

``tests/unit/passes/test_scaling.py`` holds zone classification, the mirror planner
and ground cover to it.

An optional layer that fails
~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Reflections, bloom and zone captures add to a frame that is complete without
them, and one that fails is switched off and reported once
(``passes/layerguard.LayerGuard``). A part that has to be tried again, such as
the overlay that holds an application's menus, logs the first failure of each
run of them (``layerguard.FailureLog``). ``OpenGLContext.testing.layers.
check_failing_layer(frame, owner, name, frames=10, context=None)`` replaces
``owner.name`` with a method that raises, draws ``frames`` frames, and fails
where the layer was entered more than once, its failure was logged other than
once, or it asked for a frame (``context.triggerRedraw``) after it failed:

.. code-block:: python

   def test_reflections_that_fail_are_switched_off(scene_context):
       with scene_context(mirror_room) as context:
           for _ in range(8):
               context.OnDraw(force=1)
           check_failing_layer(lambda: context.OnDraw(force=1),
                               renderpass.FLAT.mirrors, '_renderReflections',
                               context=context)

``attempts``, ``reports`` and ``most_asked`` change the bounds for a layer
that is tried once per item. ``tests/unit/passes/test_failing_layers.py`` holds
reflections, bloom and zone captures to it.

Geometry under a mirror
~~~~~~~~~~~~~~~~~~~~~~~

A transform with a negative determinant turns every triangle's winding over,
and a geometry that culls its back faces must turn its front face with it.
``OpenGLContext.testing.mirrored.check_mirrored_render(geometry)`` draws the
geometry in front of a camera at the origin, and again inside
``Transform(scale=(-1, 1, 1))``, and fails where the second picture differs
from the first turned left to right over more than ``most_differing`` of the
frame (default 2%), or where the geometry covers less than ``least_drawn`` of
it. ``appearance``, ``distance``, ``size`` and ``environment`` (a renderer,
say) are passed through. ``tests/unit/scenegraph/test_mirrored_geometry.py`` holds every
geometry the engine registers to it and fails when a new one has neither a
case nor a stated reason.

Floating-point errors
~~~~~~~~~~~~~~~~~~~~~

The plugin's ``numpy_errors`` setting runs each test inside
``numpy.errstate`` with that action for division by zero, overflow and
invalid operations: ``raise`` makes a NaN or an infinity made from numbers a
``FloatingPointError`` where it is made. Underflow is left alone, since a
result too small for its type becoming zero is the answer. Unset, NumPy's own
setting stands; ``--numpy-errors`` overrides the ini value. It holds on the
test's own thread. A test that means to make a NaN says so with
``numpy.errstate`` around it. OpenGLContext's suite runs with ``raise``:

.. code-block:: toml

   [tool.pytest.ini_options]
   numpy_errors = "raise"

Files opened outside the sanctioned openers
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A path a document names reaches the disk through the resolver, which holds
it to the directory it was named in, and a file is written through
``OpenGLContext.atomicfiles``. The open audit (``OpenGLContext.testing.
openaudit``) is a ``sys.audit`` hook that charges each file opened to the
innermost module of a checked package on the stack, and records it where
that module is not a sanctioned opener. Opens made on a module's behalf by
the import system, by ``ctypes`` searching for a shared library, or by
traceback formatting are not recorded, and neither are a package's own data
files and file descriptors. A package name sanctions every module in it.

``open_audit = "fail"`` fails the test that opened such a file, at teardown,
naming the module, the line and the path; ``"report"`` lists each as an
``OpenAuditWarning`` in the run's warnings summary; ``"off"``, the default,
installs nothing. ``open_audit_checked`` defaults to ``OpenGLContext``, and
``open_audit_sanctioned`` to the engine's openers:

.. code-block:: toml

   [tool.pytest.ini_options]
   open_audit = "fail"
   open_audit_checked = ["OpenGLContext", "mygame"]
   open_audit_sanctioned = [
       "OpenGLContext.loaders.resolver",
       "OpenGLContext.contentpacks",
       "OpenGLContext.atomicfiles",
       "OpenGLContext.testing",
       "mygame.savegames",
   ]

A project listing its own openers names the engine's as well. The hook costs
about 4 microseconds an open that reaches a checked module; over the engine's
unit suite the difference is inside the run-to-run spread. OpenGLContext's
suite runs with ``fail``, and its ``pyproject.toml`` lists which modules open
files and why.

.. _testing-vehicle:

A car to drive
~~~~~~~~~~~~~~

``OpenGLContext.testing.vehicle`` makes a :ref:`car <gltf-vehicles>` in code,
with every vehicle extension and no meshes, so it loads with no GL context and
no model file. ``car_document()`` returns the glTF JSON, to edit as a test
needs, and ``glb()`` packs it:

.. code-block:: python

   from OpenGLContext.loaders.gltf.vehicle import load_vehicle
   from OpenGLContext.testing.vehicle import car_document, glb

   model = load_vehicle( glb( car_document() ) )

.. _audio-testing-calls:

Sounds a game plays
~~~~~~~~~~~~~~~~~~~

``OpenGLContext.testing.RecordingAudio`` has the interface of ``context.audio``
(:ref:`audio-play`), plays nothing and records every call. Give it to the code
under test in place of ``context.audio`` and ask what was played:

.. code-block:: python

   from OpenGLContext.testing import RecordingAudio

   def test_a_broken_crate_cracks_where_it_was():
       audio = RecordingAudio()
       crate = Crate(audio, position=(1.0, 2.0, 3.0))
       crate.break_open()
       [call] = audio.played('crack.ogg')
       assert call.at == (1.0, 2.0, 3.0)
       assert call.gain == 0.8

``audio.calls`` lists every call as a ``Call`` with a ``kind`` (``play``,
``load``, ``update`` for a voice's gain or rate, ``stop``, ``volume``,
``muffle``) and the arguments of the call. ``audio.played(source)`` returns the
plays of one sound, or of every sound with no argument. A path matches the
same path as ``str`` or ``Path``, a name given to ``load`` matches its path,
and a clip matches that clip or one with its name. The voices it returns play
until stopped, so ``call.voice.playing`` shows whether the code stopped a
sound. ``audio.clear()`` forgets the calls.

It opens no device, needs no frame and records from any thread at the moment
of the call, so a test of code that plays from a physics callback needs no
extra step. The thread rule and the queue behind it are tested against the real
engine on a silent device in ``tests/unit/audio/test_audio_manager.py``.

.. _testing-physics:

Physics in a test
-----------------

A ``Physics`` holds no GL and needs no context, so a test makes one, adds
bodies and steps it with no window. ``mode='inline'`` steps the world in the
caller's thread, which makes every run the same:

.. code-block:: python

   from OpenGLContext.physics.service import Physics
   from OpenGLContext.physics.settings import PhysicsDefinition
   from OpenGLContext.testing import RecordingAudio

   def test_a_dropped_crate_thuds_once():
       audio = RecordingAudio()
       physics = Physics(PhysicsDefinition(mode='inline', tickHz=120.0),
                         audio=lambda: audio)
       yard = Yard(physics, audio)               # the object under test
       yard.drop_crate()
       for _ in range(180):
           physics.frame(1 / 60)                 # three seconds in frames of 1/60 s
       assert len(audio.played('thud.ogg')) == 1
       physics.close()

``physics.frame(dt)`` is what the context's frame hook calls: it steps the
whole fixed steps ``dt`` seconds hold (up to ``maxCatchUp``, 0.1 s by default
and so a test of longer frames raises it), writes the poses onto the nodes and
delivers the events to their handlers. ``physics.step(dt)`` steps without
delivering anything. A test that checks a body reads ``body.position`` and
``body.velocity``, which answer the last frame, or ``physics.poses(bodies)``
for many at once; those reads are the same on every engine.

``OpenGLContext.testing.physics`` also makes and drives such a service.
``inline_physics(**settings)`` is a ``Physics`` in ``'inline'`` mode at 100
ticks a second with ``maxCatchUp=2.0``, any of which a setting replaces, and
``run_for(physics, seconds, frame=1/60, setup=None)`` passes that much time to
it in frames, calling ``setup`` before each:

.. code-block:: python

   physics = inline_physics(tickHz=120.0)
   run_for(physics, 3.0)

A test of what the engine holds reads it through
``OpenGLContext.testing.physics``, which is not exported by
``OpenGLContext.physics``. ``settle``, ``holds``, ``shape_kind``,
``shape_count``, ``mass``, ``material``, ``material_index``,
``material_count``, ``pair_friction``, ``filter_count``, ``joint_count``,
``step_dt``, ``world_position``, ``wait_ticks``, ``ticks``, ``idle``,
``stepping`` and ``event_backlog`` (the events the engine holds that the
service has not taken, and those it dropped) read the Jolt engine's world.

Scenery becomes bodies as the render pass finds it, which a test with no
window does not have: add what the test collides with by name
(``add_static(node, proxy='box')``) or call ``physics.scenery_changed(root,
generation)`` and ``physics.wait_cooked()``. A body that needs a window is
tested through ``gl_context``; ``tests/unit/physics/test_physics_tutorials.py`` runs a
tutorial's ``TestContext`` that way, on a ``FixedStepClock`` and with
``OPENGLCONTEXT_PHYSICS_MODE=inline``, so a run takes the time its frames take
to draw and gives the same bodies on every machine.

A world on a thread (``mode='thread'``) is tested with the same calls. The
frame delivers what the worker has published, so a test of it waits for the
condition it needs, with a time limit, rather than for a number of frames.

The world steps in wall-clock time from the frame that starts it, whatever the
frames take, and a window's first frame can take seconds (a cold shader cache
compiles every program in it). A test that draws frames for a fixed number of
seconds, or a fixed number of frames, reads a world that has run for a
different time on each machine. A test waits for the world to reach what it
reads (``physics.time`` past the seconds it compares, a handler heard, a pose
past a point) and gives up after a time limit generous enough that only a run
that cannot get there reaches it. ``Run.wait_for`` in
``tests/unit/physics/test_physics_tutorials.py`` draws a frame every ``1/fps`` seconds
until a condition holds. Hooks a test installs on a world that starts with
the first frame (a recorder around ``physics.render.set``) go in before it.
A world that has not yet started waits for its scenery to cook; a test that
means to run through a slow cook holds the finished cooks back for a time
(``slow_cooking`` in ``tests/unit/physics/test_physics_tutorials_stalled.py``).

Where a test measures what the frames draw (poses between ticks, a late tick),
the rule is in ``OpenGLContext.events.framestep.TickBlend``, which takes the
newest snapshot and the frame's time as arguments and is tested with
snapshots the test makes (``tests/unit/context/test_tickblend.py``). The one test that
runs the real thread (``tests/unit/physics/test_physics_interpolation.py``) draws
until it has seen frames between two ticks.

.. _what-to-test:

What to put in a test
---------------------

Move logic out of windowed classes. A rule, loop or state machine inside a
class whose setup opens a GL surface is hard to test in isolation. Move it
into a plain object that takes its time step and inputs as arguments and
holds no GL. Keep the windowed class as a thin shell that creates the
object, feeds it and draws the result. ``gl_context`` is then needed only
for the part that has to draw.

Test the real code. Prefer real geometry, real nodes and a real context to
mocks. A test that replaces every collaborator with a stub only tests the
stubs. Use mocks for conditions that are hard to produce, such as a specific
GL error, missing hardware or a network failure.

Use smoke tests for anything random. A reference image of a particle system
is a picture of one random sequence. Assert that pixels changed where they
should have changed instead.
