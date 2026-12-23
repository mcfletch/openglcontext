"""Make importing desktop OpenGL an error, to prove a process runs on OpenGL ES alone.

On a platform that has only OpenGL ES (ANGLE on Windows, Android, an embedded
Linux with no desktop libGL) ``OpenGL.GL`` cannot load a library, so an ES
process must never import it. :class:`DesktopGLGuard` is a finder for the front
of ``sys.meta_path`` that refuses ``OpenGL.GL``, ``OpenGL.GLU``,
``OpenGL.GLUT`` and the function and constant tables under ``OpenGL.raw.GL``,
``OpenGL.raw.GLU`` and ``OpenGL.raw.GLUT``, from any importer. The type
definitions every API shares (:data:`SHARED`) are allowed. Each refusal is
recorded in :attr:`DesktopGLGuard.refused`, so a refusal that the importing
code catches and ignores is still reported.

Three ways to use it, from the whole process to one test:

- :func:`run_without_desktop_gl` runs code in a new interpreter that installs
  the guard before anything imports OpenGLContext, and checks it afterwards.
  This is the complete one: a module imported before the guard holds the names
  it bound.
- :func:`forbid_desktop_gl` installs the guard in the running process, which
  must not have imported desktop OpenGL yet.
- :func:`desktop_gl_forbidden` guards a block of a process that has: the
  desktop modules already imported are hidden from ``import`` statements
  inside the block and put back after it, so code that imports them where it
  uses them is refused. Names a module bound before the block stay bound. The
  ``no_desktop_gl`` fixture and marker of the pytest plugin are this.

``OPENGLCONTEXT_API=gles`` is what makes the engine take the ES path. The guard
is for that process only: a desktop context needs ``OpenGL.GL``.
"""

import contextlib
import importlib.abc
import os
import subprocess
import sys
import textwrap
from collections.abc import Iterator, Mapping
from importlib.machinery import ModuleSpec
from types import FrameType, ModuleType
from typing import Optional

#: The modules whose import means the process needs a desktop OpenGL library.
FORBIDDEN = (
    'OpenGL.GL',
    'OpenGL.GLU',
    'OpenGL.GLUT',
    'OpenGL.raw.GL',
    'OpenGL.raw.GLU',
    'OpenGL.raw.GLUT',
)

#: Modules under a forbidden root that hold no desktop entry point: the ctypes
#: types and the glGet size lookup that the ES bindings are built from.
SHARED = (
    'OpenGL.raw.GL',
    'OpenGL.raw.GL._types',
    'OpenGL.raw.GL._lookupint',
)

#: The environment of a process that renders ES on this machine's software rasteriser, offscreen.
OFFSCREEN_ES_ENVIRONMENT = {
    'OPENGLCONTEXT_API': 'gles',
    'PYOPENGL_PLATFORM': 'egl',
    'EGL_PLATFORM': 'surfaceless',
    'LIBGL_ALWAYS_SOFTWARE': '1',
    'OPENGLCONTEXT_TEST_WINDOWING': 'offscreen',
    'OPENGLCONTEXT_BACKEND': 'egl',
}


class DesktopGLImported(ImportError):
    """A desktop OpenGL module was imported where only OpenGL ES is allowed."""


def refusal_message(fullname: str, who: str) -> str:
    """The message of the :class:`DesktopGLImported` raised for ``fullname`` imported from ``who``."""
    return '%s is desktop OpenGL and this process is OpenGL ES only (imported from %s)' % (fullname, who)


def is_forbidden(name: str) -> bool:
    """Whether ``name`` is a desktop OpenGL module or a submodule of one, other than a :data:`SHARED` one."""
    if name in SHARED:
        return False
    return any(name == root or name.startswith(root + '.') for root in FORBIDDEN)


def _importer(depth: int = 5) -> str:
    """The files and lines of the import statement and of the calls that led to it, nearest first."""
    places: list[str] = []
    frame: Optional[FrameType] = sys._getframe(1)
    while frame is not None and len(places) < depth:
        name = frame.f_globals.get('__name__', '')
        if name != 'importlib' and not name.startswith(('importlib.', '_frozen_importlib', __name__)):
            places.append('%s:%d' % (frame.f_globals.get('__file__', name), frame.f_lineno))
        frame = frame.f_back
    return ' <- '.join(places) or '<unknown>'


class DesktopGLGuard(importlib.abc.MetaPathFinder):
    """Refuses the desktop OpenGL modules and records who asked."""

    def __init__(self) -> None:
        #: ``(module name, importing file and calls)`` for each import refused, in order.
        self.refused: list[tuple[str, str]] = []
        self._hidden: list[tuple[str, ModuleType, Optional[ModuleType]]] = []

    def find_spec(
        self,
        fullname: str,
        path: Optional[object] = None,
        target: Optional[ModuleType] = None,
    ) -> Optional[ModuleSpec]:
        if is_forbidden(fullname):
            who = _importer()
            self.refused.append((fullname, who))
            raise DesktopGLImported(refusal_message(fullname, who))
        return None

    def install(self, *, hide_loaded: bool = False) -> None:
        """Put the finder at the front of ``sys.meta_path``.

        ``hide_loaded`` takes the desktop modules already imported out of
        ``sys.modules`` and off their packages until :meth:`remove`, so an
        import statement that finds one is refused like a first import.
        """
        sys.meta_path.insert(0, self)
        if hide_loaded:
            for name in sorted((n for n in sys.modules if is_forbidden(n)), reverse=True):
                module = sys.modules.pop(name)
                parent_name, _, leaf = name.rpartition('.')
                parent = sys.modules.get(parent_name)
                if parent is not None and getattr(parent, leaf, None) is module:
                    delattr(parent, leaf)
                else:
                    parent = None
                self._hidden.append((name, module, parent))

    def remove(self) -> None:
        """Take the finder off ``sys.meta_path`` and put back the modules :meth:`install` hid."""
        with contextlib.suppress(ValueError):
            sys.meta_path.remove(self)
        while self._hidden:
            name, module, parent = self._hidden.pop()
            sys.modules[name] = module
            if parent is not None:
                setattr(parent, name.rpartition('.')[2], module)

    def check(self) -> None:
        """Raises :class:`DesktopGLImported` naming every refused import, if there was one."""
        if self.refused:
            raise DesktopGLImported(
                'desktop OpenGL was imported by:\n%s'
                % '\n'.join('  %s from %s' % pair for pair in self.refused)
            )


def desktop_gl_is_refused() -> bool:
    """Whether a :class:`DesktopGLGuard` is installed in this process."""
    return any(isinstance(finder, DesktopGLGuard) for finder in sys.meta_path)


def forbid_desktop_gl() -> DesktopGLGuard:
    """The guard, installed in this process.

    Raises :class:`DesktopGLImported` when a desktop OpenGL module is already
    imported: the guard could not see what that module's importers do with it.
    Call it before the first import of OpenGLContext.
    """
    loaded = sorted(name for name in sys.modules if is_forbidden(name))
    if loaded:
        raise DesktopGLImported(
            'desktop OpenGL is already imported (%s); the guard needs a process that has not'
            % ', '.join(loaded[:3])
        )
    guard = DesktopGLGuard()
    guard.install()
    return guard


@contextlib.contextmanager
def desktop_gl_forbidden() -> Iterator[DesktopGLGuard]:
    """Refuse desktop OpenGL imports for a block, in a process that may have imported it.

    Raises :class:`DesktopGLImported` on leaving the block when an import was
    refused, including one the importing code caught.
    """
    guard = DesktopGLGuard()
    guard.install(hide_loaded=True)
    try:
        yield guard
    finally:
        guard.remove()
    guard.check()


_PRELUDE = '''\
import sys
from OpenGLContext.testing.desktopgl import forbid_desktop_gl
_guard = forbid_desktop_gl()
'''

_EPILOGUE = '''\
from OpenGLContext.testing.desktopgl import is_forbidden
_guard.check()
_loaded = sorted(name for name in sys.modules if is_forbidden(name))
assert not _loaded, _loaded
'''


def run_without_desktop_gl(
    code: str,
    *,
    environment: Optional[Mapping[str, str]] = None,
    timeout: float = 300,
    cwd: Optional[str] = None,
) -> 'subprocess.CompletedProcess[str]':
    """The result of running ``code`` in a new interpreter that is OpenGL ES only.

    The process starts from the parent's environment with ``DISPLAY`` and
    ``WAYLAND_DISPLAY`` removed and :data:`OFFSCREEN_ES_ENVIRONMENT` set, then
    ``environment`` over it. The guard is installed before ``code`` runs, and
    checked, along with ``sys.modules``, after it: the exit status is non-zero
    when ``code`` fails or any desktop OpenGL import was tried.
    """
    env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
    env.update(OFFSCREEN_ES_ENVIRONMENT)
    env.update(environment or {})
    program = _PRELUDE + textwrap.dedent(code) + '\n' + _EPILOGUE
    return subprocess.run(
        [sys.executable, '-c', program],
        env=env,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
