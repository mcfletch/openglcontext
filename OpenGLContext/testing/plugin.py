"""Pytest fixtures for tests that render, for this project and for yours.

A game or an application built on OpenGLContext has the same testing problem the
engine has: some of what it draws can only be checked by drawing it, and that
needs a current GL context in the test process. Turn the fixtures on from the
project's ``conftest.py``::

    pytest_plugins = ['OpenGLContext.testing.plugin']

and a test can then ask for a window::

    def test_the_glow_spreads(gl_context):
        ...                                   # gl_context is current

    @pytest.fixture
    def gl_context(gl_window):                # a bigger one, or another profile
        return gl_window('bloom', size=(96, 96))

:func:`gl_context` is a hidden core-profile 3.3 window; :func:`gl_context_compat`
is the same in the compatibility profile, for the fixed-function render arms;
:func:`gl_window` is the factory both are built on, for a test that wants a
different size, profile or hint. All three **skip** rather than fail where no GL
target exists, which is what a headless runner without an offscreen platform
should get -- see :mod:`OpenGLContext.testing.display` for what counts as one.

:func:`webgpu_device` is a WebGPU device on the software adapter for one test, and
:func:`webgpu_device_shared` one for a module.  :func:`conformance` is a
:class:`~OpenGLContext.testing.conformance.ConformanceTarget` for each registered graphics API in turn,
which the cases of :mod:`OpenGLContext.testing.conformance` take.

The plugin also supplies the ``performance`` marker. A test that measures how
*fast* something draws is asking about the renderer as much as about the code,
so on a CPU rasteriser -- a CI runner with no GPU, say -- those are skipped
instead of held to a speed no CPU reaches. A test that holds anything to a
number of seconds takes the marker too: such a run is on a shared machine::

    @pytest.mark.performance
    def test_instancing_is_faster(gl_context):
        ...

``OPENGLCONTEXT_PERFORMANCE_TESTS=1`` runs them anyway, and ``=0`` skips them
whatever the renderer, which is what a shared or throttled machine wants.

A test whose subject a CPU rasteriser does not have -- a hardware decoder's
frame imported as a texture, say -- is marked ``gpu`` with what it needs one
for, and is skipped there with that reason.  A test that can do part of its
work on either calls :func:`skip_without_gpu` before the part that cannot, as a
comparison with a picture drawn on a GPU does after drawing its own::

    @pytest.mark.gpu('the decoder gives GPU buffers')
    def test_the_movie_is_drawn(gl_context):
        ...

**Which context the run gets is settled here**, before anything imports
``OpenGL``: the PyOpenGL platform from the OS, the windowing backend from what
will actually import.  So no test module has to set either, and none may -- a
module-scope ``os.environ`` write happens while pytest is still collecting, and
becomes the answer for the whole session and for every child process it
launches.  The plugin puts the ``OPENGLCONTEXT_*`` and ``PYOPENGL_*``
configuration back to the run's after collection and after every test.

A test that is about **one kind** of context and no other says so, and is
skipped where that kind cannot be had rather than failing on a machine that was
never going to serve it::

    @pytest.mark.gl_context(profile='compatibility')
    def test_the_old_pipeline_still_lights(gl_context_compat):
        ...

What the marker names is set for the test, reaches any child process it
launches, and is put back afterwards.  See :mod:`OpenGLContext.testing.gl_env`
for the rule that tells configuration from the machine, and ``docs/testing.rst``
for the whole of it.

The window machinery itself is in :mod:`OpenGLContext.testing.glcontext` and has
no pytest in it, so a test runner that is not pytest can use it too.
"""
from __future__ import annotations

import contextlib
import functools
import os
import time
import warnings
from collections.abc import Callable, Generator, Iterator, Mapping, Sequence
from typing import Any, Literal, Optional, get_args

import pytest

from OpenGLContext import renderoptions, strictfailures
from OpenGLContext.render import api as render_api
from OpenGLContext.testing import drivercull, gl_env, glfwteardown, tiers
from OpenGLContext.testing.desktopgl import DesktopGLImported, desktop_gl_forbidden, desktop_gl_is_refused, forbid_desktop_gl, refusal_message

# Before anything here imports OpenGL, because the platform module is chosen at
# import and cannot be changed afterwards.  This is why no test module needs to
# name it, and why none may: ten of them once did, each on its own account, and
# the value reached every child the suite launched.
gl_env.settle_gl_platform()
gl_env.settle_gl_backend()

from OpenGLContext.testing import glcontext
from OpenGLContext.testing.glcontext import (
    GLDescription,
    DriverGone,
    GLUnavailable,
    describe_gl,
    hidden_window,
    profile_unavailable,
)

#: Runs the ``performance`` tests, or refuses to, whatever the renderer is.
PERFORMANCE_TESTS = 'OPENGLCONTEXT_PERFORMANCE_TESTS'

#: ``1`` refuses every import of desktop OpenGL for the whole run, as ``--forbid-desktop-gl`` does.
FORBID_DESKTOP_GL = 'OPENGLCONTEXT_FORBID_DESKTOP_GL'

_TRUE = ('1', 'true', 'yes', 'on')
_FALSE = ('0', 'false', 'no', 'off')

#: What this session settled on for GLFW teardown, so a run can say which.
_TEARDOWN: dict[str, str] = {}

#: What this session settled on for the driver's vertex-stage culling.
_CULLING: dict[str, str] = {}

#: The exit status a test's child process gives when it could not draw.
NO_CONTEXT_STATUS = 3


def skip_if_child_had_no_context(returncode: int, stderr: str,
                                 profile: str = 'core') -> None:
    """Skip a test whose child could not draw, where this machine has no context

    A child exiting with :data:`NO_CONTEXT_STATUS` is a skip when
    :func:`~OpenGLContext.testing.glcontext.profile_unavailable` gives a
    reason this machine has no ``profile`` context. Where it has one, the
    child could have drawn, and the test fails with the child's error output.
    Any other status is the test's own to judge.
    """
    if returncode != NO_CONTEXT_STATUS:
        return
    refusal = glcontext.profile_unavailable(profile)
    if refusal:
        pytest.skip(refusal)
    pytest.fail('the child process could not draw, though a %s context is '
                'available here:\n%s' % (profile, stderr), pytrace=False)


def performance_skip_reason(description: GLDescription | None,
                            env: Mapping[str, str] | None = None) -> str | None:
    """Why ``performance`` tests are passed over here, or ``None`` to run them.

    The renderer decides unless :data:`PERFORMANCE_TESTS` overrules it. A value
    that is neither a yes nor a no is reported rather than swallowed: this
    variable is how a CI run pins the behaviour, and a typo that quietly
    reversed the pin would make that run's result a lie. An unset variable and
    an empty one agree, since that is what an unexported shell variable expands
    to.
    """
    env = os.environ if env is None else env
    setting = env.get(PERFORMANCE_TESTS, '').strip().lower()
    if setting:
        if setting in _TRUE:
            return None
        if setting not in _FALSE:
            raise ValueError(
                '%s=%r is neither a yes nor a no; use one of %s or %s'
                % (PERFORMANCE_TESTS, env[PERFORMANCE_TESTS],
                   ', '.join(_TRUE), ', '.join(_FALSE)))
        return '%s asks for no performance tests on this run' % (PERFORMANCE_TESTS,)
    if description is None:
        return 'there is no GL here to measure'
    reason = cpu_rasteriser_reason(description)
    if reason is not None:
        return '%s, so what it takes to draw a frame is not what this measures' % (reason,)
    return None


def cpu_rasteriser_reason(description: GLDescription | None) -> str | None:
    """That ``description``'s renderer rasterises on the CPU, as a reason to skip, or ``None`` where it does not.

    ``None`` is also the answer where there is no description, so a test on a machine that could not be asked
    runs and fails on what it cannot draw.
    """
    if description is not None and description.software:
        return '%s rasterises on the CPU' % (description.renderer,)
    return None


@functools.lru_cache(maxsize=1)
def vulkan_device_name() -> str:
    """The Vulkan device a render is drawn on, asked once a run in a process of its own; ``'unknown'`` where there is none."""
    from OpenGLContext.testing import renderregression  # noqa: PLC0415 only for a test that asks about Vulkan

    return renderregression.vulkan_device()['vulkan_device']


def skip_without_gpu(why: str, api: str = 'gl') -> None:
    """Skip the running test where the device that draws ``api`` rasterises on the CPU; ``why`` says what needed the GPU.

    ``api`` is ``'gl'``, the run's OpenGL, or ``'vulkan'``, its Vulkan device: a machine may have a GPU for one and not
    the other.
    """
    if api == 'vulkan':
        reason = cpu_rasteriser_reason(GLDescription(vendor='', renderer=vulkan_device_name(), version=''))
    else:
        reason = cpu_rasteriser_reason(describe_gl())
    if reason is not None:
        pytest.skip('%s: %s' % (reason, why))


#: How a ``gl_context`` marker's keywords are spelled in the environment. A
#: marker says ``profile='compatibility'``; the engine reads
#: ``OPENGLCONTEXT_PROFILE``. Any name already in full is passed through, so a
#: setting with no short spelling still has one place to be written.
_CONTEXT_PREFIX = 'OPENGLCONTEXT_'


def context_asked_for(marker: Any) -> dict[str, str]:
    """The configuration a ``gl_context`` marker names, ready for the environment.

    ``profile='core'`` becomes ``OPENGLCONTEXT_PROFILE='core'``; a name given
    in full is left alone. Values are stringified, since that is what an
    environment holds.
    """
    if marker is None:
        return {}
    asked = {}
    for name, value in marker.kwargs.items():
        if not name.startswith(_CONTEXT_PREFIX):
            name = _CONTEXT_PREFIX + name.upper()
        asked[name] = str(value)
    return asked


def context_skip_reason(asked: Mapping[str, str],
                        available: Callable[[str], bool] | None = None,
                        profile_available: Callable[[str], str | None] | None = None,
                        ) -> str | None:
    """Why this machine cannot serve the context a test asked for, or ``None``.

    Only what was asked for is checked, and only where something was: a test
    that wants *a* context takes whatever the run settled on, and asking the
    driver on its behalf would open a probe window to answer a question it did
    not put.
    """
    backend = asked.get(gl_env.GL_BACKEND_VARIABLE)
    if backend:
        if available is None:
            available = gl_env.backend_available
        if not available(backend):
            return ('this test is about the %s backend and its toolkit is not '
                    'installed here' % (backend,))
    profile = asked.get('OPENGLCONTEXT_PROFILE')
    if profile:
        if profile_available is None:
            profile_available = profile_unavailable
        refused = profile_available(profile)
        if refused:
            return refused
    return None


#: The engine's own openers: the resolver and its checked paths, content
#: packs, whole-file writes, the image loaders, and this test machinery.
SANCTIONED_OPENERS = (
    'OpenGLContext.loaders.resolver',
    'OpenGLContext.contentpacks',
    'OpenGLContext.atomicfiles',
    'OpenGLContext.loaders.hdr',
    'OpenGLContext.loaders.hdri',
    'OpenGLContext.testing',
)

#: What ``open_audit`` may say.
OPEN_AUDIT_MODES = ('off', 'report', 'fail')

NumpyErrorAction = Literal['raise', 'warn', 'ignore', 'call', 'print', 'log']

#: What ``numpy_errors`` may say: the actions ``numpy.errstate`` takes.
NUMPY_ERROR_ACTIONS: tuple[NumpyErrorAction, ...] = get_args(NumpyErrorAction)


def pytest_addoption(parser: Any) -> None:
    parser.addini(
        'numpy_errors',
        'What a division by zero, overflow or invalid operation in NumPy does '
        'during each test: raise, warn, ignore (numpy.errstate); unset leaves '
        'NumPy\'s own setting')
    parser.addini(
        'open_audit',
        'off, report or fail: whether a file opened from a module of '
        'open_audit_checked outside open_audit_sanctioned is listed at the end '
        'of the run or fails the test that opened it',
        default='off')
    parser.addini('open_audit_checked', 'the packages whose opens are audited',
                  type='linelist', default=['OpenGLContext'])
    parser.addini('open_audit_sanctioned',
                  'the modules and packages that may open files',
                  type='linelist', default=list(SANCTIONED_OPENERS))
    parser.addoption(
        '--open-audit', choices=OPEN_AUDIT_MODES, default=None,
        help='off, report or fail; overrides the open_audit ini setting')
    parser.addoption(
        '--forbid-desktop-gl', action='store_true', default=False,
        help='refuse every import of desktop OpenGL for the whole run, for a '
             'run on OpenGL ES (OPENGLCONTEXT_API=gles); a test that imports '
             'it itself or makes the desktop backend is skipped, one that '
             'reaches it through the engine or PyOpenGL fails. %s=1 does the '
             'same' % FORBID_DESKTOP_GL)
    parser.addoption(
        '--numpy-errors', choices=NUMPY_ERROR_ACTIONS, default=None,
        help='what a floating-point error in NumPy does during each test; '
             'overrides the numpy_errors ini setting')
    parser.addoption(
        '--tier', choices=list(tiers.TIERS), default='full',
        help='run the tests of a tier, chosen from the cost table: canary (about a '
             'minute), commit (about fifteen minutes across ten workers) or full')
    parser.addoption(
        '--tier-costs', default=None, metavar='PATH',
        help='the cost table --tier chooses from; tests/test-costs.json under '
             'the root directory by default')
    parser.addoption(
        '--tier-seed', type=int, default=0,
        help='which sample of the tests past the cheap ones a tier takes')
    parser.addoption(
        '--record-costs', default=None, metavar='PATH',
        help='write what each test of the run cost to this table, keeping the '
             'entries of tests the run did not run')


def numpy_errors(config: Any) -> NumpyErrorAction | None:
    """The ``numpy.errstate`` action the run asked for, or None for NumPy's own."""
    asked = config.getoption('numpy_errors', None) or config.getini('numpy_errors')
    if not asked:
        return None
    named = str(asked).strip()
    for action in NUMPY_ERROR_ACTIONS:
        if action == named:
            return action
    raise ValueError('numpy_errors = %r is not one of %s'
                     % (named, ', '.join(NUMPY_ERROR_ACTIONS)))


def open_audit_mode(config: Any) -> str:
    """``'off'``, ``'report'`` or ``'fail'``: what the run does with an unsanctioned open."""
    mode = (config.getoption('open_audit', None) or config.getini('open_audit')
            or 'off').strip()
    if mode not in OPEN_AUDIT_MODES:
        raise ValueError('open_audit = %r is not one of %s'
                         % (mode, ', '.join(OPEN_AUDIT_MODES)))
    return mode


class OpenAuditWarning(UserWarning):
    """A file opened from outside the sanctioned openers, under ``open_audit = report``."""


#: The session's open audit, where the run asked for one.
_AUDIT: dict[str, Any] = {}


def _start_open_audit(config: Any) -> None:
    mode = open_audit_mode(config)
    if mode == 'off':
        return
    from OpenGLContext.testing import openaudit
    _AUDIT['audit'] = openaudit.installed(config.getini('open_audit_checked'),
                                          config.getini('open_audit_sanctioned'))
    _AUDIT['mode'] = mode


@pytest.fixture(autouse=True)
def open_audit(request: Any) -> Iterator[None]:
    """Fail a test that opened a file from outside the sanctioned openers.

    Under ``open_audit = fail``; under ``report`` each is an
    :class:`OpenAuditWarning`, which the run's warnings summary lists. What each test opened is taken after it, so one test's
    finding is not charged to the next.
    """
    audit = _AUDIT.get('audit')
    if audit is None:
        yield
        return
    audit.take()
    yield
    found = audit.take()
    if not found:
        return
    if _AUDIT['mode'] == 'report':
        for finding in dict.fromkeys(found):
            warnings.warn(OpenAuditWarning(str(finding)), stacklevel=1)
        return
    pytest.fail('files were opened from outside the sanctioned openers '
                '(open_audit_sanctioned):\n  ' + '\n  '.join(
                    str(finding) for finding in dict.fromkeys(found)),
                pytrace=False)


@pytest.fixture(autouse=True)
def numpy_error_state(request: Any) -> Iterator[None]:
    """Hold NumPy's floating-point errors to the run's ``numpy_errors`` for each test.

    With ``raise``, a division by zero, an overflow or an invalid operation
    (a NaN made from numbers) raises ``FloatingPointError`` where it happens,
    rather than a NaN travelling on into a picture or a position. A test that
    means to make one says so with ``numpy.errstate`` around it. Underflow is
    left alone: a result too small for its type becomes zero or a denormal,
    which is the answer (``exp(-x * x)`` far from its centre, the square of a
    tiny component in a length). The setting holds on the test's own thread.
    """
    action = numpy_errors(request.config)
    if action is None:
        yield
        return
    import numpy
    with numpy.errstate(divide=action, over=action, invalid=action, under='ignore'):
        yield


#: The environment variable ``needs_api(validation=True)`` sets for its test.
VULKAN_VALIDATION = 'OPENGLCONTEXT_VULKAN_VALIDATION'


def api_skip_reason(apis: Sequence[str], *, software: bool = False, prefer: str = '',
                    profile: str = 'core', validation: bool = False) -> str | None:
    """Why this machine lacks one of ``apis``, the arguments of a ``needs_api`` marker, or ``None``.

    Each API is asked in turn with :func:`~OpenGLContext.testing.glcontext.api_unavailable`, for desktop GL about
    ``profile`` and with ``software`` about a CPU rasteriser.  ``prefer`` names the adapter a WebGPU or Vulkan
    device is asked for, as :func:`~OpenGLContext.testing.glcontext.vulkan_unavailable` takes it.  ``validation``
    changes no answer.
    """
    for api in apis:
        if prefer and api == 'webgpu':
            reason = glcontext.webgpu_unavailable(prefer)
        elif prefer and api == 'vulkan':
            reason = glcontext.vulkan_unavailable(prefer=prefer)
        else:
            reason = glcontext.api_unavailable(api, profile, software=software)
        if reason:
            return reason
    return None


def pytest_configure(config: Any) -> None:
    config._failures_were_strict = strictfailures.set_strict(True)
    config.addinivalue_line(
        'markers',
        'tolerates_failures: the test makes a node or a layer fail on purpose, '
        'so the engine logs and goes on as it does in an application; see '
        'OpenGLContext.strictfailures')
    config.addinivalue_line(
        'markers',
        'needs_api(*apis, software=False, prefer=\'\', profile=\'core\', validation=False): '
        'the test needs a context of each API named, and is skipped with the reason where '
        'the machine has none; validation=True switches the Vulkan validation layer on for it')
    config.addinivalue_line(
        'markers',
        'performance: asserts how fast something draws, so it needs a GPU to '
        'draw it; skipped on a CPU rasteriser unless %s says otherwise'
        % (PERFORMANCE_TESTS,))
    config.addinivalue_line(
        'markers',
        'gpu(why): needs a GPU for the reason given; skipped where the run\'s '
        'GL rasterises on the CPU')
    config.addinivalue_line(
        'markers',
        'gl_context(profile=..., backend=..., **options): this test is about '
        'one kind of context and no other. The options are set for the test '
        'and put back afterwards, and it is skipped where this machine cannot '
        'give that kind. A test with no marker takes whatever the run settled '
        'on -- see OpenGLContext.testing.gl_env.')
    config.addinivalue_line(
        'markers',
        'no_desktop_gl: the test imports no desktop OpenGL module; an import of '
        'OpenGL.GL, OpenGL.GLU or OpenGL.GLUT fails it. Meant for tests of the '
        'OpenGL ES path (OPENGLCONTEXT_API=gles); see '
        'OpenGLContext.testing.desktopgl for what the guard can and cannot see')
    config.addinivalue_line(
        'markers',
        'serial: measures against the clock, so it needs the machine to '
        'itself; run these alone with -m serial after a -m "not serial" pass')
    chosen = tiers.tier(config.getoption('tier', 'full') or 'full')
    if chosen is not None:
        config.pluginmanager.register(TierChooser(chosen, tier_costs_path(config), config.getoption('tier_seed', 0) or 0),
                                      'openglcontext-tier-chooser')
    recording = config.getoption('record_costs', None)
    if recording and not hasattr(config, 'workerinput'):
        config.pluginmanager.register(CostRecorder(str(recording)), 'openglcontext-cost-recorder')
    _keep_last_words(config)
    # Before any fixture runs, because what it settles is what happens when the
    # first window closes.  Only where this run makes GLFW windows: a run on an
    # offscreen backend frees nothing through GLFW, and asking would spend a
    # child process to learn something it cannot act on.
    if glcontext.windowing() == 'glfw':
        _TEARDOWN['decided'] = glfwteardown.settle_for_session()
        # Before this process makes a GL context, because the driver reads
        # AMD_DEBUG once, as it starts.
        _CULLING['decided'] = drivercull.settle()
    # A run that refuses desktop OpenGL keeps the one thing that answers the
    # suite's RGB reads out of this process: it reads through OpenGL.GL.
    forbidding = bool(config.getoption('forbid_desktop_gl', False)
                      or os.environ.get(FORBID_DESKTOP_GL, '').lower() in _TRUE)
    if forbidding:
        config._desktop_gl_guard = forbid_desktop_gl()
    # A run on OpenGL ES answers the suite's RGB pixel reads, which ES refuses.
    # A session run inside a process that refuses desktop OpenGL does without.
    elif render_api.default_api() == 'gles' and not desktop_gl_is_refused():
        from OpenGLContext.testing import esreadback
        esreadback.install()
    # A handler that raises fails the test that runs it, rather than being logged.
    os.environ.setdefault('OPENGLCONTEXT_PHYSICS_HANDLER_ERRORS', 'raise')
    _start_open_audit(config)


def _keep_last_words(config: Any) -> None:
    """In a ``-n`` run, have what a worker wrote to standard error outlive it: :mod:`OpenGLContext.testing.lastwords`."""
    from OpenGLContext.testing import lastwords

    given = getattr(config, 'workerinput', None)
    if given is not None:
        path = given.get(lastwords.INPUT)
        if path:
            lastwords.capture_to(config, path)
    elif config.pluginmanager.hasplugin('dsession') or getattr(config.option, 'numprocesses', None):
        config.pluginmanager.register(lastwords.LastWords(), 'openglcontext-last-words')


@pytest.hookimpl(tryfirst=True, optionalhook=True)
def pytest_xdist_make_scheduler(config: Any, log: Any) -> Any:
    """A ``--dist loadgroup`` run's scheduler: :mod:`OpenGLContext.testing.groups`."""
    from OpenGLContext.testing import groups

    return groups.scheduler_for(config, log)


@pytest.hookimpl(wrapper=True)
def pytest_make_collect_report(collector: Any) -> Generator[None, Any, Any]:
    """A module that imports desktop OpenGL where a run refuses it is skipped, not failed.

    Such a module is a test of desktop OpenGL, which an ES run has nothing to
    say about; see :mod:`OpenGLContext.testing.desktopgl`.
    """
    before = _refusals(collector)
    report = yield
    guard = getattr(collector.config, '_desktop_gl_guard', None)
    if (report.failed and guard is not None and _stopped_by_a_refusal(report, guard.refused[before:])
            and _refused_for_desktop_gl(collector, before, str(collector.path.parent))):
        report.outcome = 'skipped'
        report.longrepr = (str(collector.path), 0, 'Skipped: imports desktop OpenGL, which this run refuses')
        _count_a_desktop_skip(collector.config)
    return report


def _stopped_by_a_refusal(report: Any, refused: list[tuple[str, str]]) -> bool:
    """Whether a failed collection's report carries the message of one of the imports the guard ``refused``.

    A refusal that was raised, or wrapped by the code that imported it, is in the report's text
    as the guard worded it, with the place that asked; a report that only mentions the guard's
    name is not one.
    """
    text = str(report.longrepr)
    return any(refusal_message(*each) in text for each in refused)


def _count_a_desktop_skip(config: Any) -> None:
    config._desktop_gl_skips = getattr(config, '_desktop_gl_skips', 0) + 1


def pytest_terminal_summary(terminalreporter: Any, config: Any) -> None:
    """Say how many tests and modules were skipped for importing desktop OpenGL."""
    skipped = getattr(config, '_desktop_gl_skips', 0)
    if skipped:
        terminalreporter.write_line('%d skipped because they import desktop OpenGL, which this run refuses' % skipped)


def tier_costs_path(config: Any) -> str:
    """The cost table ``--tier`` chooses from: ``--tier-costs``, or ``tests/test-costs.json`` under the root directory."""
    named = config.getoption('tier_costs', None)
    return str(named) if named else os.path.join(str(config.rootpath), 'tests', 'test-costs.json')


class TierChooser:
    """Deselects what a ``--tier`` leaves out, from what is left once ``-m`` and ``-k`` have deselected theirs."""

    def __init__(self, chosen: tiers.Tier, path: str, seed: int) -> None:
        self.chosen, self.path, self.seed = chosen, path, seed

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config: Any, items: list) -> None:
        table = tiers.read_costs(self.path)
        kept = set(tiers.choose([item.nodeid for item in items], table, budget=self.chosen.budget,
                                cheap=self.chosen.cheap, dearest=self.chosen.dearest, seed=self.seed))
        left = [item for item in items if item.nodeid not in kept]
        if left:
            config.hook.pytest_deselected(items=left)
            items[:] = [item for item in items if item.nodeid in kept]


class CostRecorder:
    """The seconds of each test of a ``--record-costs`` run, by phase (:func:`~OpenGLContext.testing.tiers.split_setup`).

    Registered in the process that reports the run: a worker of a parallel run sends its reports there. The table is written
    every ``every`` seconds of ``clock`` as tests finish, and once more as the run ends, so a run that hangs or is killed keeps
    the costs of the tests it finished.
    """

    def __init__(self, path: str, *, every: float = 60.0, clock: Callable[[], float] = time.monotonic) -> None:
        self.path = path
        self.every = every
        self.clock = clock
        self.phases: dict[str, dict[str, float]] = {}
        self.written = clock()

    def pytest_runtest_logreport(self, report: Any) -> None:
        self.phases.setdefault(report.nodeid, {})[report.when] = float(report.duration)
        if report.when == 'teardown' and self.clock() - self.written >= self.every:
            self.write()

    def pytest_sessionfinish(self, session: Any) -> None:
        self.write()

    def write(self) -> None:
        """Merge the costs measured so far into the table at :attr:`path`."""
        self.written = self.clock()
        if self.phases:
            spent, overheads = tiers.split_setup(self.phases)
            tiers.write_costs(self.path, spent, overheads=overheads, merge=True)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: Any, nextitem: Any) -> Generator[None, Any, None]:
    """A ``tolerates_failures`` test runs as an application does, its fixtures included."""
    if item.get_closest_marker('tolerates_failures') is None:
        yield
        return
    with strictfailures.tolerating():
        yield


def pytest_unconfigure(config: Any) -> None:
    strictfailures.set_strict(getattr(config, '_failures_were_strict', False))
    guard = getattr(config, '_desktop_gl_guard', None)
    if guard is not None:
        guard.remove()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item: Any) -> Iterator[None]:
    """A test body that raises :class:`GLUnavailable` is skipped with its reason.

    The fixtures already turn it into a skip where they make the context; a
    test that makes its own (a scene, a window, a probe) raises it from inside
    the body, and the machine's inability to give the context asked for is not
    a failure of the test.  In a run that refuses desktop OpenGL, a test that
    fails after importing it for its own reasons is skipped.
    """
    before = _refusals(item)
    try:
        return (yield)
    except GLUnavailable as err:
        pytest.skip(str(err))
    except Exception as err:
        _skip_a_desktop_test(item, before, err)
        raise


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item: Any) -> Iterator[None]:
    """Skip a ``needs_api`` test where an API is missing, before any fixture of it is made.

    In a run that refuses desktop OpenGL, a fixture that makes a desktop backend also skips its test.
    """
    for marker in item.iter_markers('needs_api'):
        reason = api_skip_reason(marker.args, **marker.kwargs)
        if reason:
            raise pytest.skip.Exception(reason, _use_item_location=True)
    before = _refusals(item)
    try:
        return (yield)
    except Exception as err:
        _skip_a_desktop_test(item, before, err)
        raise


#: The window-system modules that make desktop GL contexts.
_DESKTOP_WINDOWING = ('tk', 'glut', 'glx', 'wgl', 'cgl')


def _refusals(item: Any) -> int:
    """How many imports the run's guard has refused so far; 0 where the run has no guard."""
    guard = getattr(item.config, '_desktop_gl_guard', None)
    return 0 if guard is None else len(guard.refused)


def _is_desktop_import(chain: str, tests: str) -> bool:
    """Whether an import refused at ``chain`` (the places that led to it, nearest first) was a test's or the desktop backend's.

    A test's own import statement, the desktop backend being made, and the
    desktop window systems are about desktop OpenGL.  The nearest place that is
    not pytest's own applies first.
    """
    places = [place.rpartition(':')[0].replace(os.sep, '/') for place in chain.split(' <- ')]
    if any('/backends/gl/' in place
           or any(place.endswith('/backends/windowing/%s.py' % name) for name in _DESKTOP_WINDOWING)
           for place in places):
        return True
    own = [place for place in places if '/_pytest/' not in place and '/pluggy/' not in place]
    return bool(own) and os.path.dirname(own[0]) == tests.replace(os.sep, '/')


def _refused_for_desktop_gl(holder: Any, before: int, tests: str) -> bool:
    """Whether the guard refused an import since ``before`` and every one it refused was made for desktop OpenGL's own sake."""
    guard = getattr(holder.config, '_desktop_gl_guard', None)
    if guard is None or len(guard.refused) <= before:
        return False
    return all(_is_desktop_import(chain, tests) for _, chain in guard.refused[before:])


def _caused_by_a_refusal(error: BaseException) -> bool:
    """Whether ``error``, or an exception it was raised from or while handling, is a refused import."""
    seen: list[BaseException] = []
    pending: list[Optional[BaseException]] = [error]
    while pending:
        found = pending.pop()
        if found is None or any(found is each for each in seen):
            continue
        seen.append(found)
        if isinstance(found, DesktopGLImported):
            return True
        pending.extend((found.__cause__, found.__context__))
    return False


def _skip_a_desktop_test(item: Any, before: int, error: BaseException) -> None:
    """Skip ``item`` where ``error`` came from an import the guard refused, and every refusal since ``before`` was made for desktop OpenGL's own sake.

    Such a test is about desktop OpenGL and a run that refuses it has nothing to
    say about it. An import made from the engine or from PyOpenGL is the defect
    the run is looking for, and the test stays a failure, as does one that
    failed for another reason after a refusal it caught.
    """
    if _caused_by_a_refusal(error) and _refused_for_desktop_gl(item, before, str(item.path.parent)):
        _count_a_desktop_skip(item.config)
        new = item.config._desktop_gl_guard.refused[before]
        pytest.skip('imports desktop OpenGL, which this run refuses (%s)' % new[1].split(' <- ')[0])


def glfw_teardown() -> str:
    """``'native'``, ``'neutralised'``, ``'unavailable'`` -- or ``''`` unasked.

    See :mod:`OpenGLContext.testing.glfwteardown` for what each means and what
    decides between them.
    """
    return _TEARDOWN.get('decided', '')


def ngg_culling() -> str:
    """``'on'``, ``'off'`` -- or ``''`` unasked.

    See :mod:`OpenGLContext.testing.drivercull` for what each means and what
    decides between them.
    """
    return _CULLING.get('decided', '')


def pytest_collection_modifyitems(config: Any, items: list) -> None:
    """Skip the ``performance`` and ``gpu`` tests where the renderer cannot answer them.

    The renderer is asked only where something is marked: a suite with no such
    tests in it should not open a probe window to discover that it has none.
    """
    measured = [item for item in items if item.get_closest_marker('performance')]
    drawn = [(item, marker) for item in items if (marker := item.get_closest_marker('gpu'))]
    if not measured and not drawn:
        return
    description = describe_gl()
    reason = performance_skip_reason(description) if measured else None
    if reason is not None:
        skip = pytest.mark.skip(reason=reason)
        for item in measured:
            item.add_marker(skip)
    software = cpu_rasteriser_reason(description) if drawn else None
    if software is not None:
        for item, marker in drawn:
            why = marker.args[0] if marker.args else 'the test needs a GPU'
            item.add_marker(pytest.mark.skip(reason='%s: %s' % (software, why)))


#: What collection changed, if anything, so a test can say which module did it.
_COLLECTION_CHANGED: dict[str, str] = {}


def collection_changed() -> dict[str, str]:
    """Configuration that appeared while the test modules were being imported."""
    return dict(_COLLECTION_CHANGED)


#: The session of an xdist worker process, which :func:`unavailable` asks to stop; empty in any other process.
_WORKER_SESSION: dict[str, Any] = {}


def pytest_collection(session: Any) -> None:
    """Settle the run's configuration, before a single test module is imported.

    *Before*, because importing is when the damage is done and after it there
    is no way to tell a deliberate session setting from something a module did
    on its own account. A project's ``conftest.py`` has already run by now,
    which is right: configuring the session is what a conftest is for.
    """
    if hasattr(session.config, 'workerinput'):
        _WORKER_SESSION['session'] = session
    gl_env.settle_run()


def pytest_collection_finish(session: Any) -> None:
    """Put the configuration back to the run's, and record what moved it.

    A test module must not configure the renderer as it is imported, and
    OGC161 of ``openglcontext-checks`` holds this project's own to that. What
    no reading of a test module can catch is a module that *imports a
    program* -- ``OpenGLContext.bin.view`` settles the renderer as it loads,
    because it is about to draw one. Left standing, that program's choice
    would be the run's, and every child process launched afterwards would
    render under it.
    """
    _COLLECTION_CHANGED.clear()
    settled = gl_env.run_configuration()
    for name, value in gl_env.configuration().items():
        if settled.get(name) != value:
            _COLLECTION_CHANGED[name] = value
    _restore(settled)


def _restore(settled: Mapping[str, str]) -> None:
    """Make the configuration in the environment ``settled`` exactly."""
    for name in [n for n in os.environ if gl_env.is_configuration(n)]:
        if name not in settled:
            del os.environ[name]
    os.environ.update(settled)


@pytest.fixture(autouse=True)
def gl_configuration(request: Any) -> Iterator[None]:
    """Set what this test asked for, and put the run's own back afterwards.

    Every test, whether it renders or not: a test that changes the
    configuration without restoring it changes what every later test draws, and
    the ones that draw in a child process inherit it silently. One fixture for
    the whole session rather than one guard per module, so a module that
    forgets is not a hole.
    """
    asked = context_asked_for(request.node.get_closest_marker('gl_context'))
    if asked:
        reason = context_skip_reason(asked)
        if reason:
            pytest.skip(reason)
        os.environ.update(asked)
    before = gl_env.asking(asked)
    settled = gl_env.run_configuration()
    try:
        yield
    finally:
        gl_env.asking(before)
        _restore(settled)


def unavailable(error: GLUnavailable) -> None:
    """Skip for a machine with no GL to give; stop the session for one that had.

    A :class:`~OpenGLContext.testing.glcontext.DriverGone` says the driver gave
    this process contexts and has stopped -- a display driver reset. Every GL
    test after it would skip or fail for a reason that is in none of them, so
    the session ends there, with what happened, rather than reporting the driver
    a few hundred times over.

    A worker of a parallel run asks its session to stop and fails the test:
    xdist passes the reason of a session that asked to the other workers and
    prints it, and reads one that exited with tests left as an internal error.
    """
    if isinstance(error, DriverGone):
        session = _WORKER_SESSION.get('session')
        if session is not None:
            session.shouldstop = str(error)
            pytest.fail(str(error))
        pytest.exit(str(error), returncode=1)
    pytest.skip(str(error))


@pytest.fixture
def gl_window() -> Iterator[Callable[..., Any]]:
    """Make hidden GL windows; every one is destroyed when the test ends.

    The factory takes the arguments of
    :func:`~OpenGLContext.testing.glcontext.hidden_window` and returns the GLFW
    window handle, with the context current. Asking for a second window makes a
    second one and leaves *it* current, which is how a test drives two contexts
    (a resource cached against the first must not be handed to the second).
    """
    with contextlib.ExitStack() as windows:
        def make(title: str = 'OpenGLContext test', **named: Any) -> Any:
            try:
                return windows.enter_context(hidden_window(title, **named))
            except GLUnavailable as err:
                unavailable(err)
        yield make


@pytest.fixture
def gl_context(gl_window: Callable[..., Any]) -> Any:
    """A hidden core-profile 3.3 window, current for the test."""
    return gl_window('gl_context')


@pytest.fixture
def es_window() -> Iterator[Callable[..., Any]]:
    """Make OpenGL ES contexts on the EGL device; every one is destroyed when the test ends.

    The factory takes the arguments of
    :func:`~OpenGLContext.testing.glcontext.hidden_window` with ``api='gles'``
    and returns the context object, current.  Skips where the machine has no
    ES context to give.
    """
    with contextlib.ExitStack() as windows:
        def make(title: str = 'OpenGLContext ES test', **named: Any) -> Any:
            try:
                return windows.enter_context(
                    hidden_window(title, api='gles', **named))
            except GLUnavailable as err:
                unavailable(err)
        yield make


@pytest.fixture
def desktop_gl(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make desktop OpenGL the API of this test, whatever ``OPENGLCONTEXT_API`` says.

    A test of what a desktop context or a compatibility definition does asks
    for this, so a run with ``OPENGLCONTEXT_API=gles`` leaves it as written.
    """
    monkeypatch.setenv('OPENGLCONTEXT_API', 'gl')
    renderoptions.reset_env_cache()


@pytest.fixture
def no_desktop_gl() -> Iterator[Any]:
    """Refuse every import of desktop OpenGL while the test runs, and fail it if one was tried.

    Takes a :class:`~OpenGLContext.testing.desktopgl.DesktopGLGuard`.  The desktop
    modules this process has already imported are hidden for the test, so code
    that imports them where it uses them is refused; a module that bound
    their names at import keeps them.  A test of the whole ES path in a process
    of its own is :func:`~OpenGLContext.testing.desktopgl.run_without_desktop_gl`.
    """
    with desktop_gl_forbidden() as guard:
        yield guard


@pytest.fixture(autouse=True)
def _no_desktop_gl_marker(request: pytest.FixtureRequest) -> None:
    """Apply :func:`no_desktop_gl` to a test marked ``no_desktop_gl``, before the fixtures it asks for."""
    if request.node.get_closest_marker('no_desktop_gl') is not None:
        request.getfixturevalue('no_desktop_gl')


@pytest.fixture(autouse=True)
def _needs_api_validation(request: pytest.FixtureRequest) -> None:
    """Switch the Vulkan validation layer on for a test marked ``needs_api(..., validation=True)``."""
    if any(marker.kwargs.get('validation') for marker in request.node.iter_markers('needs_api')):
        request.getfixturevalue('monkeypatch').setenv(VULKAN_VALIDATION, '1')


@pytest.fixture
def api_unnamed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make nothing name the API for this test: ``OPENGLCONTEXT_API`` is unset.

    A test of what a definition, a window or a command line carries when the
    user chose no API asks for this, so a run with ``OPENGLCONTEXT_API=gles``
    leaves it as written.
    """
    monkeypatch.delenv('OPENGLCONTEXT_API', raising=False)
    renderoptions.reset_env_cache()


@pytest.fixture
def es_context(es_window: Callable[..., Any]) -> Any:
    """An OpenGL ES 3 context on the EGL device, current for the test."""
    return es_window('es_context')


def _software_device() -> Iterator[Any]:
    """A WebGPU device on the software adapter for the body of a fixture, skipping the test where there is none."""
    reason = glcontext.webgpu_unavailable('software')
    if reason:
        pytest.skip(reason)
    with glcontext.webgpu_device() as device:
        yield device


@pytest.fixture
def webgpu_device() -> Iterator[Any]:
    """A WebGPU device on the software adapter, closed when the test ends; a fresh one for each test.

    The adapter is the CPU rasteriser unless ``OPENGLCONTEXT_WEBGPU_ADAPTER`` names another.  Skips where
    the machine has no such adapter, with the reason.
    """
    yield from _software_device()


@pytest.fixture(scope='module')
def webgpu_device_shared() -> Iterator[Any]:
    """:func:`webgpu_device`, one for every test of a module, for a module whose tests only read the device.

    A test that closes the device, loses it or leaves state in it takes :func:`webgpu_device`.
    """
    yield from _software_device()


@contextlib.contextmanager
def _open_vulkan_device(prefer: str = 'software', *, ray_queries: bool = False, **named: Any) -> Iterator[Any]:
    """:func:`~OpenGLContext.testing.glcontext.vulkan_device`, skipping where there is no such device."""
    reason = glcontext.vulkan_unavailable(prefer=prefer)
    if reason:
        pytest.skip(reason)
    with glcontext.vulkan_device(prefer, **named) as device:
        if ray_queries and not device.ray_queries:
            pytest.skip('%s offers no ray queries' % (device.description,))
        yield device


@pytest.fixture(scope='session')
def open_vulkan_device() -> Callable[..., Any]:
    """Open a Vulkan device for a ``with`` block, skipping the test where there is none.

    ``with open_vulkan_device(prefer='software', validation=False, ray_queries=False, **create) as device:``
    takes the arguments of :func:`~OpenGLContext.testing.glcontext.vulkan_device`; ``ray_queries`` also skips a
    device without them.  A fixture of any scope may ask for it, to hold a device as long as that scope lasts.
    """
    return _open_vulkan_device


@pytest.fixture
def vulkan_device() -> Iterator[Any]:
    """A validating Vulkan device on the CPU rasteriser, closed when the test ends; a fresh one for each test.

    A message from the validation layer fails the test.  Skips where the machine has no such device.
    """
    reason = glcontext.software_unavailable('vulkan')
    if reason:
        pytest.skip(reason)
    with glcontext.vulkan_device(validation=True) as device:
        yield device


@pytest.fixture(params=render_api.names())
def conformance(request: pytest.FixtureRequest) -> Iterator[Any]:
    """A :class:`~OpenGLContext.testing.conformance.ConformanceTarget` for each registered graphics API in turn.

    The API has a context current (a device, for an API driven through one) for the test.  The case skips,
    saying why, where the machine cannot make one.  The cases are the classes of
    :mod:`OpenGLContext.testing.conformance`.
    """
    from OpenGLContext.testing import conformance as checks

    with checks.open_target(request.param) as target:
        yield target


@pytest.fixture
def gl_context_compat(gl_window: Callable[..., Any]) -> Any:
    """A hidden compatibility-profile 3.3 window, current for the test.

    Compatibility *and* 3.3, so the fixed-function state the legacy render arms
    touch is valid while GLSL 330 still compiles. Skips where the driver
    answers with a core-only context, since nothing the fixture exists for
    would work in one.
    """
    return gl_window('gl_context_compat', profile='compatibility')


# --- the test conventions -----------------------------------------------------
#
# Each is an ordinary function in its own module of OpenGLContext.testing, and a
# fixture here as well, so a test takes it by name the way it takes gl_context.


@pytest.fixture
def check_memo_inputs() -> Callable[..., None]:
    """:func:`OpenGLContext.testing.memo.check_memo_inputs`."""
    from OpenGLContext.testing.memo import check_memo_inputs as check
    return check


@pytest.fixture
def check_scaling(request: Any) -> Callable[..., Any]:
    """:func:`OpenGLContext.testing.scaling.check_scaling`, for this test.

    A test that measures time must carry the ``serial`` marker: a clock read
    while the rest of the suite runs beside it measures the machine.
    """
    from OpenGLContext.testing import scaling

    def check(*args: Any, **named: Any) -> scaling.Scaling:
        if (named.get('measure', 'time') == 'time'
                and request.node.get_closest_marker('serial') is None):
            pytest.fail('%s measures time and has no serial marker; mark it '
                        '@pytest.mark.serial, or measure a count'
                        % (request.node.nodeid,))
        return scaling.check_scaling(*args, **named)
    return check


@pytest.fixture
def check_failing_layer() -> Callable[..., Any]:
    """:func:`OpenGLContext.testing.layers.check_failing_layer`."""
    from OpenGLContext.testing.layers import check_failing_layer as check
    return check


@pytest.fixture
def check_still_frame() -> Callable[..., Any]:
    """:func:`OpenGLContext.testing.stillframe.check_still_frame`."""
    from OpenGLContext.testing.stillframe import check_still_frame as check
    return check


@pytest.fixture
def scene_context() -> Callable[..., Any]:
    """:func:`OpenGLContext.testing.scenes.scene_context`, skipping where there is no GL.

    ``with scene_context(children) as context:`` in a test; the test is
    skipped where no core-profile context can be made here.
    """
    from OpenGLContext.testing import scenes
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    return scenes.scene_context


@pytest.fixture
def check_mirrored_render() -> Callable[..., Any]:
    """:func:`OpenGLContext.testing.mirrored.check_mirrored_render`, skipping where there is no GL."""
    from OpenGLContext.testing.mirrored import check_mirrored_render as check
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)
    return check
