"""An OpenGL ES process draws, picks and reads back with no desktop OpenGL module imported.

On a platform that has only OpenGL ES (ANGLE on Windows, Android, an embedded
Linux with no desktop libGL) there is no desktop library for ``OpenGL.GL`` to
load.  The child process here refuses every import of ``OpenGL.GL``,
``OpenGL.GLU``, ``OpenGL.GLUT`` and the desktop tables under ``OpenGL.raw``
before it imports the engine (:func:`~OpenGLContext.testing.desktopgl.forbid_desktop_gl`),
makes an ES context on a software rasteriser and draws the scenes in
``_es_only_driver``.  Each scene is a case; the last case is that nothing of
desktop OpenGL was imported, caught or not.

The desktop suite and the legacy tests import ``OpenGL.GL`` themselves and are
not subject to this.
"""
import json
import re

import pytest

from OpenGLContext.testing.desktopgl import run_without_desktop_gl
from OpenGLContext.testing.paths import tests_root

pytest.importorskip('OpenGL.EGL', exc_type=ImportError)

# The child draws about forty scenes, each compiling its own programs. Its tests read one run of it, so a parallel run
# keeps them on one worker.
pytestmark = [pytest.mark.slow, pytest.mark.timeout(1200), pytest.mark.xdist_group('gles without desktop gl')]

CODE = 'from tests.helpers import _es_only_driver; _es_only_driver.run()'


@pytest.fixture(scope='module')
def child():
    """The completed child process, run once for the module."""
    return run_without_desktop_gl(CODE, cwd=str(tests_root(__file__).parent), timeout=900)


@pytest.fixture(scope='module')
def outcome(child):
    """What each scene did, by name, as the child reported it."""
    found = re.search(r'^OUTCOME (.*)$', child.stdout, re.M)
    if found is None:
        if 'GLUnavailable' in child.stderr or 'will not give an OpenGL ES context' in child.stderr:
            pytest.skip('no OpenGL ES context on this machine')
        pytest.fail('the child reported no outcome (exit %s):\n%s' % (child.returncode, child.stderr[-4000:]))
    result: dict[str, dict] = json.loads(found.group(1))
    return result


def scene_names():
    from tests.helpers import _es_only_driver

    return sorted(_es_only_driver.SCENES) + ['pick', 'still frame', 'libraries']


@pytest.mark.parametrize('name', scene_names())
def test_the_scene_draws_on_es_with_desktop_opengl_refused(outcome, name):
    scene = outcome[name]
    assert not scene['errors'], scene['errors']
    assert scene['drawn'], 'the picture is empty'


def test_a_click_on_the_sphere_picks_the_sphere(outcome):
    assert outcome['pick']['hit'] == ['Shape']


def test_a_settled_frame_makes_no_gl_objects_uploads_or_compiles(outcome):
    assert outcome['still frame']['work'] == [0, 0, 0]


def test_no_desktop_opengl_library_was_loaded(outcome):
    libraries = outcome['libraries']
    assert libraries['mapped'] == [], '\n'.join(libraries['loaded_by'])


def test_no_desktop_opengl_module_was_imported(child):
    assert child.returncode == 0, child.stderr[-4000:]
