"""The scenes an OpenGL ES process draws with no desktop OpenGL module importable.

:func:`run` is the body of the child process that
``test_gles_without_desktop_gl.py`` starts under
:func:`~OpenGLContext.testing.desktopgl.run_without_desktop_gl`.  It draws each
scene in :data:`SCENES` in an ES context and prints one line of JSON saying
how each went, so the test can name the scene that failed.
"""
import json
import logging
import traceback
from typing import Any

import numpy as np
from OpenGL.platform import ctypesloader

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context

from tests.helpers import es_parity as parity
from tests.helpers import webgpu_layer_scenes as layers

SIZE = (96, 96)
FRAMES = 4

#: Where a scene needs a definition the parity table does not give it.
DEFINITIONS = dict(parity.DEFINITIONS)
DEFINITIONS['shadows'] = {'shadows': True}
DEFINITIONS['transmission'] = {'transmission': 'screen'}


def _pickable():
    return [
        parity.sun(),
        basenodes.Shape(
            geometry=basenodes.Sphere(radius=2.0),
            appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.2, 0.7, 0.3)))),
    ]


def _glb_scene():
    """A grid mesh written as a binary glTF and read back by the glTF loader."""
    from OpenGLContext.loaders.gltf import load_gltf
    from OpenGLContext.loaders.tiles3d import sample

    positions, normals, indices = sample._grid_mesh(-3, 3, -3, 3, 5)  # noqa: SLF001 the sample module offers no public grid mesh or GLB writer
    glb = sample._glb(positions, normals, indices, color=(0.2, 0.5, 0.8, 1.0))  # noqa: SLF001 the sample module offers no public grid mesh or GLB writer
    return [parity.sun(), load_gltf(glb).group]


#: ``name -> (children, definition, context class or None, size)``, each made when the scene is drawn.
def _plain(name, maker):
    return lambda: (maker(), DEFINITIONS.get(name, {}), None, SIZE)


SCENES = {name: _plain(name, maker) for name, maker in parity.SCENES.items()}
SCENES['shadows'] = _plain('shadows', parity.SCENES['shadows'])
SCENES['transmission'] = lambda: (parity.glass(), DEFINITIONS['transmission'], None, SIZE)
SCENES['gltf load'] = lambda: (_glb_scene(), {}, None, SIZE)
for _name in ('two_layers', 'under_canopy', 'some_cards', 'some_clumps', 'some_trees',
              'additive_sprites', 'x3d_quads', 'x3d_points'):
    _maker = getattr(layers, _name)
    SCENES['layer: ' + _name] = (lambda maker: lambda: (maker(), {'ibl': 'off'}, None, SIZE))(_maker)
for _name in layers.OVERLAY:
    SCENES['overlay: ' + _name] = (
        lambda name: lambda: (layers.OVERLAY[name](), {'ibl': 'off'}, layers.CONTEXTS[name](), layers.SIZES[name]))(_name)


class _Errors(logging.Handler):
    """The engine's ERROR records during a scene: a layer switched off, a node that failed."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.messages = []

    def emit(self, record):
        self.messages.append('%s: %s' % (record.name, record.getMessage()[:300]))


def draw(name):
    """The last of :data:`FRAMES` frames of scene ``name`` and the errors logged drawing them."""
    children, definition, base, size = SCENES[name]()
    errors = _Errors()
    logging.getLogger('OpenGLContext').addHandler(errors)
    try:
        with scene_context(children, size=size, api='gles', base=base, **definition) as context:
            image = None
            for _ in range(FRAMES):
                image = drawn_image(context)
    finally:
        logging.getLogger('OpenGLContext').removeHandler(errors)
    return image, errors.messages


def pick():
    """The node a click at the middle of a sphere resolves to."""
    from OpenGLContext.events import synthetic

    children = _pickable()
    found = []
    with scene_context(children, size=SIZE, api='gles', pickAsync=True) as context:
        def clicked(event):
            found.append(event)

        context.addEventHandler('mousebutton', button=0, state=1, function=clicked)
        for _ in range(2):
            drawn_image(context)
        synthetic.dispatch(context, {'type': 'mousebutton', 'x': SIZE[0] // 2, 'y': SIZE[1] // 2,
                                     'button': 0, 'state': 1, 'pick': True})
        for _ in range(3):
            drawn_image(context)
    paths = found[0].getObjectPaths() if found else []
    return [type(path[-1]).__name__ for path in paths if path]


def still_frame():
    """The GL objects, uploads and compiles a settled frame of the lit box makes: none."""
    from OpenGLContext.testing.stillframe import check_still_frame

    with scene_context(parity.box(), size=SIZE, api='gles') as context:
        work = check_still_frame(lambda: context.OnDraw(force=1), warmup=6)
    return [work.allocations, work.uploads, work.compiles]


def mapped_desktop_libraries():
    """The desktop OpenGL libraries this process has mapped (Linux); an empty list elsewhere.

    ``libGLX`` is not one: it is the X11 window-system dispatch library, which PyOpenGL's Linux
    platform maps when it asks whether a GLX context is current.
    """
    try:
        with open('/proc/self/maps') as maps:
            names = {line.split()[-1].rsplit('/', 1)[-1] for line in maps if line.rstrip().endswith('.so') or '.so.' in line}
    except OSError:
        return []
    return sorted(name for name in names if name.startswith(('libGL.so', 'libOpenGL.so')))


#: What mapped each desktop library: a line for the load or the step it appeared in.
LOADED_BY: list[str] = []

_seen: set[str] = set()


def note_desktop_libraries(step):
    """Add a line to :data:`LOADED_BY` for desktop libraries mapped since the last call, naming ``step``."""
    new = sorted(set(mapped_desktop_libraries()) - _seen)
    if new:
        _seen.update(new)
        LOADED_BY.append('%s: %s' % (', '.join(new), step))


def _watch_library_loads():
    """Record in :data:`LOADED_BY` the calls behind each library PyOpenGL loads that maps a desktop one."""
    load = ctypesloader.loadLibrary

    def watched(dll_type: Any, name: str, *args: Any, **named: Any) -> Any:
        note_desktop_libraries('before loadLibrary(%r)' % (name,))
        try:
            return load(dll_type, name, *args, **named)
        finally:
            note_desktop_libraries('loadLibrary(%r) from\n%s' % (name, ''.join(traceback.format_stack(limit=12)[:-1])))

    ctypesloader.loadLibrary = watched


def run():
    """Draw every scene and the pick; print the outcome of each as one JSON line."""
    outcome = {}
    note_desktop_libraries('the imports')
    _watch_library_loads()
    for name in SCENES:
        try:
            image, errors = draw(name)
            note_desktop_libraries('the scene %r, by no loadLibrary call' % (name,))
        except Exception as failure:  # noqa: BLE001 the outcome names the scene whatever went wrong in it
            outcome[name] = {'drawn': False, 'errors': ['%s: %s' % (type(failure).__name__, failure)]}
            continue
        outcome[name] = {'drawn': bool(np.asarray(image).any()), 'errors': errors}
    try:
        outcome['pick'] = {'drawn': True, 'errors': [], 'hit': pick()}
    except Exception as failure:  # noqa: BLE001 the outcome names the scene whatever went wrong in it
        outcome['pick'] = {'drawn': False, 'errors': ['%s: %s' % (type(failure).__name__, failure)]}
    try:
        outcome['still frame'] = {'drawn': True, 'errors': [], 'work': still_frame()}
    except Exception as failure:  # noqa: BLE001 the outcome names the scene whatever went wrong in it
        outcome['still frame'] = {'drawn': False, 'errors': ['%s: %s' % (type(failure).__name__, failure)]}
    note_desktop_libraries('the pick or the still frame, by no loadLibrary call')
    outcome['libraries'] = {'drawn': True, 'errors': [], 'mapped': mapped_desktop_libraries(), 'loaded_by': LOADED_BY}
    print('OUTCOME ' + json.dumps(outcome))
