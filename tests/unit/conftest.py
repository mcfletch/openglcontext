"""Isolation fixtures shared by the unit tests.

**Process-lifetime memos of environment variables.** ``monkeypatch`` puts the
variable back; nothing puts the memo back, so the first test to read one
decides the answer for every test after it. Clearing them around every test is
what keeps a file's result the same whether it runs alone or after two hundred
others.

The environment those memos are read from is the shipped plugin's to restore --
:mod:`OpenGLContext.testing.gl_env` -- and it does it for the whole session
rather than for this directory.
"""

import gc
import os
import shutil
import stat
import sys
from collections.abc import Iterator

import pytest

try:
    # wgpu makes its logger of its own class and asserts that it did, so a test that names the 'wgpu' logger first (caplog, getLogger)
    # makes every later import of wgpu in that process fail.  Its native backend is imported here as well: pytester restores
    # sys.modules as a test ends, and a backend first imported inside such a test would be imported again with a second ffi.
    import wgpu  # noqa: F401 -- imported for the logger it makes
    import wgpu.backends.wgpu_native  # noqa: F401 -- imported once, for the process
except ImportError:
    pass

from OpenGLContext import renderoptions
from OpenGLContext.passes import ibl, pbrpass, quality, shadersource, shadowcaps


@pytest.fixture(scope='session', autouse=True)
def session_generated_cache(tmp_path_factory) -> Iterator[None]:
    """Point the generated-data cache at a directory of the session's own.

    ``OpenGLContext.diskcache`` keeps what a function generated, and the Vulkan
    devices the module-scoped fixtures make keep their compiled pipelines, in
    the user's cache directory. A test that reached it there would read an
    earlier run's entry, and would leave its own in the account running the suite.
    The GL and Vulkan drivers' shader caches are named where they already are
    (:func:`OpenGLContext.testing.gl_env.driver_caches`) before the directory moves.
    """
    from OpenGLContext import diskcache
    from OpenGLContext.testing import gl_env

    directory = str(tmp_path_factory.mktemp('cache'))
    with pytest.MonkeyPatch.context() as patch:
        # The drivers' shader caches stay the machine's: what a driver compiled does not change what it draws.
        for name, value in gl_env.driver_caches().items():
            patch.setenv(name, value)
        patch.setenv('XDG_CACHE_HOME', directory)
        patch.setenv('LOCALAPPDATA', directory)
        patch.setattr(diskcache, '_DEFAULTS', {})
        yield


@pytest.fixture(autouse=True)
def private_generated_cache(tmp_path, monkeypatch, session_generated_cache) -> Iterator[None]:
    """Give each test a generated-data cache of its own, empty when it starts."""
    from OpenGLContext import diskcache

    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'cache'))
    monkeypatch.setattr(diskcache, '_DEFAULTS', {})
    yield


@pytest.fixture(autouse=True)
def reset_environment_memos() -> Iterator[None]:
    """Clear the cached environment and driver reads before and after each test.

    Both ends, not just one: before, so a test sees the variables it set rather
    than a value some earlier test settled; after, so a test that deliberately
    pokes a memo does not leave it holding its answer.

    The frame's quality choices (:func:`OpenGLContext.passes.quality.use`)
    go back to ``auto`` for the same reason.

    The driver's shadow capabilities are memoised for the same reason the
    environment reads are -- they cannot change while a context lives -- and a
    test that fakes a failing GL query has to reach the query to see it fail.

    The panorama a test registers as the IBL environment (an HDR background's
    ``setImage`` does it) is process-wide, and is let go for the same reason.
    """
    def clear() -> None:
        if ibl.get_equirect_env() is not None:
            ibl.set_equirect_env(None)
        renderoptions.reset_env_cache()
        shadowcaps.reset_detected()
        shadersource.reset_shadow_config()
        quality.use('auto', 'auto')

    clear()
    yield
    clear()


# Putting the renderer configuration back after every test is the shipped
# plugin's `gl_configuration` fixture, so it covers the whole session and a
# project built on the engine gets it too. This directory alone would be one
# directory short: the modules that set it at import are here, and
# `tests/test_all_scripts.py`, which inherits it into every script it launches,
# is not. See OpenGLContext.testing.gl_env.


# Whether a GLFW context can be handed back at all is a question about the
# driver, and some stacks abort the process answering it.
# `OpenGLContext.testing.glfwteardown` asks it, once per session and through
# the shipped plugin, so the answer covers the whole run rather than this
# directory: a stack that frees its contexts cleanly keeps the engine's own
# release path -- the one a user's application runs on exit -- under test.


@pytest.fixture
def render_scene(monkeypatch):
    """Build a context around a scenegraph, render frames, count what ran.

    Seven modules in this directory ask for it, so it is a fixture of the
    directory rather than one imported out of whichever test module happens to
    hold it. :mod:`tests.helpers.glrender` is the machinery, and carries the rest
    of what those modules share.
    """
    # glrender skips its importer where glfw is not installed, which at the
    # top of this conftest would stop the directory's collection.
    from tests.helpers import glrender  # noqa: PLC0415 skips without glfw

    yield from glrender.render_scene_factory(monkeypatch)


@pytest.fixture
def built_at_once(monkeypatch):
    """The Vulkan and WebGPU pass makes the shapes and the ray scene of a context in its first frame.

    The pass builds in slices of wall-clock time (``framedraws.LOADING_SECONDS``, ``STATIC_SECONDS``, and ``rayrecords``' ``BUILD_SECONDS`` and ``LOADING_BUILD_SECONDS``), so how many
    frames are drawn before the scene is whole depends on the load of the machine.  A traced view starts its histories again after the first
    frame that had the whole scene, so a picture read a fixed number of frames after the context opened has had fewer to settle on a
    loaded machine: a test that reads one that way builds at once and draws the same frames on every run.
    """
    from OpenGLContext.passes.device import framedraws, rayrecords  # noqa: PLC0415 kept with its use

    for module, name in ((framedraws, 'LOADING_SECONDS'), (framedraws, 'STATIC_SECONDS'), (framedraws, 'STATIC_BUSY_SECONDS'),
                         (rayrecords, 'BUILD_SECONDS'), (rayrecords, 'LOADING_BUILD_SECONDS')):
        monkeypatch.setattr(module, name, 1e9)


@pytest.fixture
def sixteen_samplers(monkeypatch):
    """The PBR program compiled as for a fragment stage of 16 samplers, GL 3.3's least

    Two modules draw what such a driver draws: a Phong material's maps and
    a MultiTexture's layers, through the samplers a draw leaves free.
    """
    from OpenGLContext.render.capabilities import RenderCapabilities  # noqa: PLC0415 kept with its use
    real = RenderCapabilities.limit

    def reported(self, name, default=None):
        return 16 if name == 'max_texture_units' else real(self, name, default)
    monkeypatch.setattr(RenderCapabilities, 'limit', reported)


@pytest.fixture(scope='session')
def posix_modes(tmp_path_factory):
    """Whether this filesystem enforces the POSIX mode a directory asks for.

    The engine creates its private directories with ``mode=0o700``, and on a
    POSIX filesystem that is what keeps another account out of them. Windows
    ignores the mode and controls access by ACL instead, reporting 0o777 for
    every directory -- so the mode says nothing there, and a test that reads it
    is asking a question the platform does not answer.
    """
    probe = tmp_path_factory.mktemp('modes') / 'private'
    os.makedirs(str(probe), mode=0o700, exist_ok=True)
    return not stat.S_IMODE(os.stat(str(probe)).st_mode) & (stat.S_IRWXG | stat.S_IRWXO)


@pytest.fixture(scope='session')
def blender():
    """The ``blender`` executable on the path; a test asking for it is skipped
    where there is none, since Blender is an optional tool here."""
    found = shutil.which('blender')
    if found is None:
        pytest.skip('Blender is not installed')
    return found


@pytest.fixture
def no_installed_content(tmp_path, monkeypatch):
    """The per-user content store is empty: no pack fetched on this machine is found.

    A pack a developer has installed (``release-assets.py --install``, or a first run of a
    game) lives under the per-user application directory, so a test that means no pack to be
    installed moves that directory.
    """
    monkeypatch.setattr('OpenGLContext.userpaths.appdatadirectory',
                        lambda: str(tmp_path / 'appdata'))


def live_worlds() -> list[object]:
    """The pyjoltphysics worlds still alive after a collection.

    A world that survives its test is held by a reference the test left behind
    (a module list, a class attribute). Nothing fails when that happens until
    the interpreter exits and nanobind reports the instance as leaked, after
    the run has already passed.
    """
    native = sys.modules.get('pyjoltphysics')
    if native is None:
        return []
    gc.collect()
    return [found for found in gc.get_objects() if type(found) is native.World]


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Fail the run when a test left a Jolt world alive."""
    leaked = live_worlds()
    if leaked:
        print('\n%d pyjoltphysics World(s) outlived the tests; a test holds its physics '
              'service and does not close it' % len(leaked))
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture
def metrics():
    """The overlay's text measured on an 8 by 16 cell with a line gap of 2, so a layout is a sum a test can write."""
    from OpenGLContext.ui.metrics import FontMetrics  # noqa: PLC0415 kept with its use

    return FontMetrics(char_width=8, char_height=16, line_gap=2)


@pytest.fixture
def clock():
    """A :class:`~tests.helpers.doubles.FakeClock` at zero."""
    from tests.helpers.doubles import FakeClock  # noqa: PLC0415 kept with its use

    return FakeClock()


@pytest.fixture
def restore_the_wall_clock():
    """Put the engine's time source back after the test, whatever the test set it to."""
    from OpenGLContext.events import systemtime  # noqa: PLC0415 kept with its use

    original = systemtime.timeSource()
    yield
    systemtime.setTimeSource(original)


@pytest.fixture
def terrain_clock():
    """A :class:`~tests.helpers._terrain_host.Clock`: the time the terrain walking hosts read, with the hosts it makes closed afterwards."""
    from tests.helpers._terrain_host import Clock  # noqa: PLC0415 kept with its use

    made = Clock()
    yield made
    made.restore()
