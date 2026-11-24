"""OpenGLContext plugin classes

A plug-in is a name and the dotted path of what it names; the path is imported
when something matches the name, so registering costs no import.  The classes
here are the registries: :class:`Plugin` is the base, each subclass holds its
own ``registry`` list, and instantiating one registers it.
"""
import logging
from collections.abc import Iterable, Mapping, Sequence
from importlib import metadata
from typing import Any, ClassVar

__all__ = [
    'Adapter', 'Context', 'InteractiveContext', 'Loader', 'MovementMode',
    'Node', 'Plugin', 'RenderAPI', 'VRMLContext', 'ViewGestures', 'WindowSystem', 'discover',
    'importByName', 'registered_modules',
]

log = logging.getLogger(__name__)


def importByName( fullName: str ) -> Any:
    """The object ``package.module.name`` names, importing its module"""
    *moduleName, className = fullName.split( '.' )
    module = __import__( '.'.join( moduleName ), {}, {}, moduleName )
    return getattr( module, className )


class Plugin:
    """A name registered against the dotted path of what it names

    ``check`` and any further keyword arguments are kept as attributes for the
    subclass's :meth:`match`.  A subclass declares its own ``registry`` list.
    """
    registry: ClassVar[list['Plugin']] = []
    loaded = False
    type_key = ''

    def __init__( self, name: str, import_path: str, check: Any = None, **named: Any ) -> None:
        self.name = name
        self.import_path = import_path
        self.check = check
        self.registry.append( self )
        self.__dict__.update( named )

    def load( self ) -> Any:
        """The object the path names, or None, with a warning logged, where its module cannot be imported"""
        try:
            return importByName( self.import_path )
        except ImportError as err:
            log.warning( 'Unable to import %s: %s', self.import_path, err )
            return None

    @classmethod
    def match( cls, *args: Any ) -> 'Plugin | None':
        """The plug-in suited to ``args``; each registry says what that means"""
        return None

    @classmethod
    def all( cls ) -> list['Plugin']:
        """Every plug-in registered in this class's registry, as a new list"""
        return cls.registry[:]

    @classmethod
    def by_name( cls, name: str ) -> 'Plugin | None':
        """The plug-in registered as ``name``, or None"""
        for instance in cls.all():
            if instance.name == name:
                return instance
        return None


def _registries() -> list[list[Plugin]]:
    """Every distinct registry a :class:`Plugin` subclass declares"""
    seen: list[list[Plugin]] = []
    pending: list[type[Plugin]] = [Plugin]
    while pending:
        cls = pending.pop()
        pending.extend( cls.__subclasses__() )
        registry = getattr( cls, 'registry', None )
        if registry is not None and not any( registry is known for known in seen ):
            seen.append( registry )
    return seen


def registered_modules( prefix: str | None = None ) -> list[str]:
    """The modules the registered plug-ins import, sorted

    A freezer follows import statements, so it misses a module a plug-in names
    by string; this is the list to hand it.  ``prefix`` keeps the modules of
    one package, matched on whole dotted components.
    """
    modules = set()
    for registry in _registries():
        for plugin in registry:
            module = plugin.import_path.rpartition( '.' )[0]
            if module:
                modules.add( module )
    if prefix is not None:
        modules = {
            module for module in modules
            if module == prefix or module.startswith( prefix + '.' )
        }
    return sorted( modules )


#: What :meth:`Context.match` and :meth:`Loader.match` will search for: one
#: name, or a sequence of names any of which will do.
Key = bytes | str | Sequence[object]


class Context( Plugin ):
    """Data-type storage-format handler"""
    registry: ClassVar[list[Plugin]] = []
    type_key = 'context'
    @classmethod
    def match( cls, key: Key ) -> Plugin:
        """Determine what platform module to load

        key -- name of GUI system for which to load
        """
        if isinstance( key, (bytes,str)):
            key = [key]
        for plugin in cls.registry:
            if plugin.name in key:
                return plugin
        raise KeyError( """No %s plugin registered for any of %s"""%(cls.__name__, key,))

class InteractiveContext( Context ):
    """Interaction-providing context"""
    type_key = 'interactive'
    registry: ClassVar[list[Plugin]] = []

class VRMLContext( InteractiveContext ):
    """VRML parser/rendering context"""
    registry: ClassVar[list[Plugin]] = []
    type_key = 'vrml'

class WindowSystem( Plugin ):
    """A window system a context can open on (glfw, glut, egl, ...)

    Names a :class:`OpenGLContext.windowsystem.WindowSystem` subclass by its
    dotted path, so the toolkit behind it is imported only when a context asks
    for it by name.  A package outside the engine registers one through the
    ``openglcontext.windowsystems`` entry-point group; see
    :func:`OpenGLContext.windowsystem.registered`.
    """
    registry: ClassVar[list[Plugin]] = []
    type_key = 'windowsystem'

class RenderAPI( Plugin ):
    """A graphics API (gl, gles, webgpu, ...), by name

    Names the dotted path of the API's ``Backend`` class
    (:mod:`OpenGLContext.render.backend`), imported when a context asks for the
    name.  The keyword arguments are what must be known without importing it:

    install -- what to install where the backend's package will not import
    compatibility -- whether the API has a fixed-function compatibility
        profile; a context for one that has not settles on the core profile
    windowsystem -- the window system an empty request opens for this API
        where no GL toolkit serves it; ``''`` where the toolkits do
    windowsystems -- the window system this API opens in place of a toolkit
        the definition names, as ``{'glfw': 'webgpu-glfw'}``

    A package outside the engine registers one through the
    ``openglcontext.renderapis`` entry-point group, which names the backend
    only, or by calling this class at import with the keywords as well.  See
    :mod:`OpenGLContext.render.api`.
    """
    registry: ClassVar[list[Plugin]] = []
    type_key = 'renderapi'
    install = ''
    compatibility = False
    windowsystem = ''
    windowsystems: Mapping[str, str] = {}

    def window_system_for( self, name: str ) -> str:
        """The window system this API opens where a definition names ``name``; ``name`` itself where it has no other"""
        return self.windowsystems.get( name, name )

class MovementMode( Plugin ):
    """A way of moving a camera (walk, fly, examine, ...), by name

    Names a factory, ``factory(scale=1.0)``, that makes a new
    :class:`OpenGLContext.move.modes.MovementMode` node, so a navigation
    declaration can say ``modes=['walk', 'fly']``.  A game registers its own
    at import, or through the ``openglcontext.movementmodes`` entry-point
    group; see :func:`OpenGLContext.move.navigationdefinition.movementMode`.
    """
    registry: ClassVar[list[Plugin]] = []
    type_key = 'movementmode'

class ViewGestures( Plugin ):
    """What the pointer does in one view (plan, examine, ...), by name

    Names a factory, ``factory()``, that makes a new
    :class:`OpenGLContext.multiview.navigation.ViewNavigationMode`.  An editor
    registers its own at import, or through the ``openglcontext.viewgestures``
    entry-point group.
    """
    registry: ClassVar[list[Plugin]] = []
    type_key = 'viewgestures'

#: The registries whose entry points have been read, and so are not read again.
_DISCOVERED: set[str] = set()

def _entryPoints( group: str ) -> Iterable[metadata.EntryPoint]:
    """The installed distributions' entry points in ``group``"""
    return metadata.entry_points( group=group )

def discover( registry: type[Plugin], group: str ) -> None:
    """Register what installed distributions declare in the entry-point ``group``

    Read once per group, from the distributions' metadata and without
    importing them; a name already registered keeps its registration.  A
    value ``package.module:name`` is registered as the dotted path
    ``package.module.name``.
    """
    if group in _DISCOVERED:
        return
    _DISCOVERED.add( group )
    known = { plugin.name for plugin in registry.all() }
    for entry in _entryPoints( group ):
        if entry.name not in known:
            registry( entry.name, entry.value.replace( ':', '.' ) )
            known.add( entry.name )

class Loader( Plugin ):
    """A data-format loader (e.g. vrml97 or obj)"""
    registry: ClassVar[list[Plugin]] = []
    @classmethod
    def match( cls, key: Key ) -> Plugin:
        """Determine what platform module to load

        key -- file-extension or mime-type to load from
        """
        if isinstance( key, (bytes,str)):
            key = [key]
        for plugin in cls.registry:
            if plugin.name in key:
                return plugin
        raise KeyError( """No %s plugin registered for any of %s"""%(cls.__name__, key,))

class Adapter( Plugin ):
    """A viewer scene adapter (e.g. gltf, vrml97 or tiles3d)

    Registered against the file suffixes and content types it opens, so
    ``oglc-view`` picks one from the source rather than from which command was
    typed, and a third party adds a format without editing the viewer.  See
    OpenGLContext.viewer.adapters.
    """
    registry: ClassVar[list[Plugin]] = []
    type_key = 'adapter'

class Node( Plugin ):
    """A particular scenegraph node to be rendered"""
    registry: ClassVar[list[Plugin]] = []
