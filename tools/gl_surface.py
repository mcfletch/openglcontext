"""How much of OpenGLContext still names a graphics API outside a backend.

Counts, for each package under ``OpenGLContext/``, the modules that import from
``OpenGL`` (or ``wgpu``) and the calls they make to ``gl*`` functions. The
backends (``OpenGLContext/backends/``) and the files listed with
``--allow`` are not counted: they are where an API belongs. The extraction in
``plans/RENDERING-BACKENDS.md`` ("Backends as packages") is finished when the
total is zero.

    python tools/gl_surface.py                  # a table by package
    python tools/gl_surface.py --files scenegraph   # the files of one package, largest first
    python tools/gl_surface.py --functions 30   # the commonest gl functions
    python tools/gl_surface.py --json           # the same as JSON
    python tools/gl_surface.py --ignores        # the OGC171 per-file-ignores lines for pyproject.toml
"""
from __future__ import annotations

import argparse
import ast
import collections
import json
import re
import sys
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib  # the same reader, which the dev extra installs on 3.10

ROOT = Path(__file__).resolve().parent.parent / 'OpenGLContext'
BACKENDS = ('backends',)
API_MODULES = ('OpenGL', 'wgpu')
#: ``glX`` is GLX, a windowing library; the other ``gl`` names are the GL family's.
GL_NAME = re.compile(r'gl(?!X[A-Z])[A-Z]')
#: Names that match ``GL_NAME`` and are not calls into an API: the window systems' ``glHandle`` answers a context's handle.
NOT_API_CALLS = frozenset({'glHandle'})


def imports_an_api(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split('.')[0] in API_MODULES:
                return True
        elif isinstance(node, ast.Import):
            if any(alias.name.split('.')[0] in API_MODULES for alias in node.names):
                return True
    return False


def imported_modules(tree: ast.AST) -> list[str]:
    """Every module an import statement names, ``from OpenGL import GL`` as ``OpenGL.GL``."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.append(node.module)
            found.extend('%s.%s' % (node.module, alias.name) for alias in node.names)
        elif isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
    return found


#: What each backend may import of ``OpenGL`` besides its own binding: the ES backend loads no desktop
#: binding, so these top-level names under ``OpenGL`` are refused to it.
DESKTOP_BINDINGS = ('GL', 'GLU', 'GLUT', 'GLE', 'GLX', 'WGL', 'AGL', 'CGL')


#: The entry points that exist only in the fixed-function pipeline (and the GLUT, GLE and WGL calls that
#: draw with it).  ``backends/gl/compat`` is the one place that calls them.
FIXED_FUNCTION = frozenset("""
    glBegin glEnd glVertex2f glVertex2d glVertex3f glVertex3d glVertex3dv glVertex3fv glVertex glNormal3f glNormal3d
    glNormal glColor3f glColor3d glColor4f glColor4ub glColor4ubv glColor glTexCoord2f glTexCoord2d glTexCoord3f
    glMatrixMode glLoadIdentity glLoadMatrixf glLoadMatrixd glMultMatrixf glMultMatrixd glPushMatrix glPopMatrix
    glTranslate glTranslatef glTranslated glRotate glRotatef glRotated glScale glScalef glScaled glOrtho glFrustum
    glMaterialf glMaterialfv glLightf glLightfv glLightModeli glLightModelfv glColorMaterial glShadeModel
    glTexEnvi glTexEnvf glTexEnvfv glTexGeni glTexGenfv glBitmap glDrawPixels glDrawPixelsub glRasterPos3f glRasterPos2f
    glNewList glEndList glCallList glCallLists glGenLists glDeleteLists glListBase
    glPushAttrib glPopAttrib glPushClientAttrib glPopClientAttrib glEnableClientState glDisableClientState
    glVertexPointer glVertexPointerd glVertexPointerf glNormalPointer glColorPointer glColorPointerf glTexCoordPointer
    glInterleavedArrays glLineStipple glPolygonStipple glClipPlane glFogf glFogfv glFogi glAlphaFunc
    glutBitmapCharacter glutBitmapWidth glutSolidTeapot glutWireTeapot gleExtrusion gleSetJoinStyle
    wglUseFontBitmapsW wglUseFontOutlinesW
""".split())


def fixed_function_calls(tree: ast.AST) -> list[str]:
    """The fixed-function entry points ``tree`` calls."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = node.func
            name = (function.id if isinstance(function, ast.Name)
                    else function.attr if isinstance(function, ast.Attribute) else '')
            if name in FIXED_FUNCTION:
                found.append(name)
    return found


#: The backend packages that belong to one API.  Code outside ``backends/`` reaches them through
#: ``OpenGLContext.render.backend.current`` and the ``render/`` protocols; ``common`` and ``windowing``
#: hold nothing of one API's and are open to every module.
API_BACKENDS = ('gl', 'gles', 'vulkan', 'webgpu')

#: The WebGPU pass modules.  Each builds its pipelines with ``backends.webgpu.pipelines`` (and the larger
#: ones begin their passes through ``backends.webgpu.targets``), which have no GL
#: counterpart, since a GL pass draws through ``render/``.  The paths are relative to ``OpenGLContext/``.
WEBGPU_PASSES = 'a WebGPU pass module: it builds its pipelines with backends.webgpu'

#: The modules outside ``backends/`` that may import a backend package of one API, each with its reason.
#: A module that stops importing one is taken off the list, and one that starts is refused until it is
#: listed or reaches the backend through ``render/``.
BACKEND_IMPORTERS: dict[str, str] = {
    'passes/webgpu%s.py' % name: WEBGPU_PASSES for name in (
        'generated', 'glass', 'grid', 'ibl', 'mirrors', 'oit', 'overlay', 'particles', 'pass', 'probecapture',
        'reflections', 'rain', 'screenpass', 'splats', 'temporal', 'terrain', 'text', 'vegetation', 'volume', 'water')
} | {
    'passes/devicebloom.py': WEBGPU_PASSES,
    'passes/devicemirrors.py': WEBGPU_PASSES,
    'passes/devicemotion.py': WEBGPU_PASSES,
    'passes/devicepipelines.py': WEBGPU_PASSES,
    'passes/devicescreen.py': WEBGPU_PASSES,
} | {
    'windowsystem/vulkan%s.py' % name: 'a Vulkan window system: it makes the VulkanDevice and its surface'
    for name in ('', 'pygame', 'tk', 'window', 'wx')
} | {
    'testing/glcontext.py': 'the test harness asks whether this machine has a Vulkan device and a CPU rasteriser',
}


#: The modules of ``scenegraph/`` and ``character/`` that import a render pass, each with what it takes from it.  A node
#: draws through what a pass registers (``render/passhooks.py``): a module that stops importing a pass is taken off the
#: list, and one that starts is refused.  The paths are relative to ``OpenGLContext/``.
PASS_IMPORTERS: dict[str, str] = {
    'scenegraph/indexedlineset.py': 'shaderpass: the colour a line set takes from its appearance',
    'scenegraph/instancedgl.py': 'shaderpass: links its GL program',
    'scenegraph/particles.py': "shaderpass and volumepass: the normal matrix and the frame's lights of a lit particle draw",
    'scenegraph/pointset.py': 'shaderpass: the colour a point set takes from its appearance',
    'scenegraph/shaders.py': 'shaderpass: the program of an authored Shader node',
    'scenegraph/shape.py': 'shaderpass: the colour a shape takes from its appearance',
    'scenegraph/texture3d.py': 'texturelayerpass: the box a layer of a 3D texture is drawn into',
    'scenegraph/volumedata.py': 'volumepass: draws the volume',
    'scenegraph/x3dparticles.py': 'shaderpass: the colour a particle system takes from its appearance',
    'scenegraph/x3dshaders.py': 'shaderpass: compiles and links authored programs',
}


def _is_render_pass(module: str) -> bool:
    """Whether ``module`` is a module of ``OpenGLContext/passes/`` that draws: a ``*pass`` or ``webgpu*`` module."""
    parts = module.split('.')
    return (parts[:2] == ['OpenGLContext', 'passes'] and len(parts) > 2
            and (parts[2].endswith('pass') or parts[2].startswith('webgpu')))


def render_pass_imports(tree: ast.AST) -> list[str]:
    """The render passes ``tree`` imports when it runs: an ``if TYPE_CHECKING:`` block is not looked at."""
    found = set()
    pending = [tree]
    while pending:
        node = pending.pop()
        if isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == 'TYPE_CHECKING':
            pending.extend(node.orelse)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            found.update('.'.join(module.split('.')[:3]) for module in imported_modules(node) if _is_render_pass(module))
        pending.extend(ast.iter_child_nodes(node))
    return sorted(found)


def pass_importers(root: Path = ROOT) -> list[str]:
    """The modules of ``scenegraph/`` and ``character/`` under ``root`` that import a render pass."""
    found = []
    for package in ('character', 'scenegraph'):
        for path in sorted((root / package).rglob('*.py')):
            try:
                tree = ast.parse(path.read_text(encoding='utf-8'))
            except (SyntaxError, UnicodeDecodeError):
                continue
            if render_pass_imports(tree):
                found.append(path.relative_to(root).as_posix())
    return sorted(found)


def _backend_of(module: str) -> str | None:
    """The backend package ``OpenGLContext.backends.<name>`` names, or None for any other module."""
    parts = module.split('.')
    if parts[:2] == ['OpenGLContext', 'backends'] and len(parts) > 2:
        return parts[2]
    return None


def api_backend_imports(tree: ast.AST) -> list[str]:
    """The backend packages of one API (:data:`API_BACKENDS`) that ``tree`` imports, each named once per statement."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            if _backend_of(node.module) in API_BACKENDS:
                found.append(node.module)
            elif node.module == 'OpenGLContext.backends':
                found.extend('OpenGLContext.backends.%s' % alias.name for alias in node.names
                             if alias.name in API_BACKENDS)
        elif isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names if _backend_of(alias.name) in API_BACKENDS)
    return found


def backend_importers(root: Path = ROOT) -> list[str]:
    """The paths under ``root``, outside ``backends/``, of the modules that import a backend package of one API."""
    found = []
    for path in sorted(root.rglob('*.py')):
        relative = path.relative_to(root)
        if relative.parts[0] == 'backends':
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except (SyntaxError, UnicodeDecodeError):
            continue
        if api_backend_imports(tree):
            found.append(relative.as_posix())
    return found


def boundary_violations(root: Path = ROOT) -> list[str]:
    """What the tree imports that the layering forbids, one sentence each.

    ``render/`` and ``backends/common/`` import no graphics API, ``render/`` imports no
    backend, a backend imports no other backend but ``common``, ``backends/gles`` imports
    no desktop binding, nothing outside ``backends/gl/compat`` calls a fixed-function entry point,
    a module outside ``backends/`` imports a backend package of one API only where
    :data:`BACKEND_IMPORTERS` lists it, and a module of ``scenegraph/`` or ``character/`` imports a render pass
    only where :data:`PASS_IMPORTERS` lists it.
    """
    problems: list[str] = []
    for path in sorted(root.rglob('*.py')):
        relative = path.relative_to(root)
        parts = relative.parts
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except (SyntaxError, UnicodeDecodeError):
            continue
        modules = imported_modules(tree)
        where = relative.as_posix()
        if parts[:3] != ('backends', 'gl', 'compat'):
            problems.extend('%s calls %s: only backends/gl/compat calls a fixed-function entry point' % (where, name)
                            for name in sorted(set(fixed_function_calls(tree))))
        if parts[0] != 'backends' and parts[0] != 'render' and relative.as_posix() not in BACKEND_IMPORTERS:
            problems.extend('%s imports %s: code outside backends/ reaches an API backend through render/' % (where, m)
                            for m in api_backend_imports(tree))
        if parts[0] in ('character', 'scenegraph') and where not in PASS_IMPORTERS:
            problems.extend('%s imports %s: a node imports no render pass, and draws through render/passhooks.py' % (where, m)
                            for m in render_pass_imports(tree))
        if parts[0] == 'render':
            problems.extend('%s imports %s: render/ names no API' % (where, m)
                            for m in modules if m.split('.')[0] in API_MODULES)
            problems.extend('%s imports %s: render/ names no backend' % (where, m)
                            for m in modules if _backend_of(m) is not None or m == 'OpenGLContext.backends')
        elif parts[0] == 'backends' and len(parts) > 2:
            own = parts[1]
            if own == 'common':
                problems.extend('%s imports %s: backends/common names no API' % (where, m)
                                for m in modules if m.split('.')[0] in API_MODULES)
            for module in modules:
                other = _backend_of(module)
                if other is not None and other not in (own, 'common'):
                    problems.append('%s imports %s: a backend never imports another backend' % (where, module))
            if own == 'gles':
                for module in modules:
                    pieces = module.split('.')
                    if pieces[0] == 'OpenGL' and len(pieces) > 1 and pieces[1] in DESKTOP_BINDINGS:
                        problems.append('%s imports %s: the ES backend loads no desktop binding' % (where, module))
    return problems


def api_importers(root: Path = ROOT) -> list[str]:
    """The ``OpenGLContext/``-relative paths of the modules outside ``backends/`` that import an API."""
    return sorted('OpenGLContext/' + name for name, entry in survey(root).items() if entry['imports'])


PYPROJECT = ROOT.parent / 'pyproject.toml'
BEGIN = '# BEGIN graphics-api imports'
END = '# END graphics-api imports'


def listed_ignores(pyproject: Path = PYPROJECT) -> dict[str, list[str]]:
    """The ``per-file-ignores`` entries between the markers in pyproject.toml, path to codes."""
    block = pyproject.read_text(encoding='utf-8').split(BEGIN, 1)[1].split(END, 1)[0]
    return tomllib.loads(block)


def ignores_block(root: Path = ROOT, listed: dict[str, list[str]] | None = None) -> str:
    """The ``per-file-ignores`` lines that exempt ``api_importers`` from OGC171.

    A module that has another rule's ignore keeps it: TOML allows one entry per path, so the
    line for that module carries both codes, taken from ``listed`` (default: pyproject.toml).
    """
    if listed is None:
        listed = listed_ignores()
    lines = []
    for name in api_importers(root):
        codes = sorted({'OGC171', *listed.get(name, [])})
        lines.append('"%s" = [%s]\n' % (name, ', '.join('"%s"' % code for code in codes)))
    return ''.join(lines)


def gl_calls(tree: ast.AST) -> list[str]:
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = node.func
            name = (function.id if isinstance(function, ast.Name)
                    else function.attr if isinstance(function, ast.Attribute) else '')
            if GL_NAME.match(name) and name not in NOT_API_CALLS:
                found.append(name)
    return found


def survey(root: Path = ROOT) -> dict[str, dict]:
    """``{path: {'package': ..., 'imports': bool, 'calls': [names]}}`` for each module that names an API."""
    result = {}
    for path in sorted(root.rglob('*.py')):
        relative = path.relative_to(root)
        parts = relative.parts
        if parts[0] in BACKENDS:
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'))
        except (SyntaxError, UnicodeDecodeError):
            continue
        imports, calls = imports_an_api(tree), gl_calls(tree)
        if imports or calls:
            result[relative.as_posix()] = {
                'package': parts[0] if len(parts) > 1 else '(top level)',
                'imports': imports, 'calls': calls,
            }
    return result


def by_package(modules: dict[str, dict]) -> dict[str, tuple[int, int]]:
    table: dict[str, list[int]] = collections.defaultdict(lambda: [0, 0])
    for entry in modules.values():
        row = table[entry['package']]
        row[0] += 1
        row[1] += len(entry['calls'])
    return {package: (row[0], row[1]) for package, row in table.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--files', metavar='PACKAGE', help='list the files of one package')
    parser.add_argument('--functions', type=int, metavar='N', help='the N commonest gl functions')
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--ignores', action='store_true',
                        help='print the OGC171 per-file-ignores block of modules that import an API')
    arguments = parser.parse_args(argv)
    if arguments.ignores:
        sys.stdout.write(ignores_block())
        return 0
    modules = survey()
    table = by_package(modules)
    if arguments.json:
        json.dump({'packages': table, 'total_files': sum(r[0] for r in table.values()),
                   'total_calls': sum(r[1] for r in table.values())}, sys.stdout, indent=1)
        print()
        return 0
    if arguments.files:
        rows = sorted(((len(e['calls']), name) for name, e in modules.items()
                       if e['package'] == arguments.files), reverse=True)
        for count, name in rows:
            print('%5d  %s' % (count, name))
        return 0
    if arguments.functions:
        names = collections.Counter(c for e in modules.values() for c in e['calls'])
        for name, count in names.most_common(arguments.functions):
            print('%5d  %s' % (count, name))
        return 0
    print('%-16s %6s %7s' % ('package', 'files', 'calls'))
    for package, (files, calls) in sorted(table.items(), key=lambda item: -item[1][1]):
        print('%-16s %6d %7d' % (package, files, calls))
    print('%-16s %6d %7d' % ('total', sum(r[0] for r in table.values()), sum(r[1] for r in table.values())))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
