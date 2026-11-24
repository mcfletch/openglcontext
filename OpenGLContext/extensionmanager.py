"""Object managing OpenGL extension loading for a Context"""
from typing import Any
import traceback
import logging

from OpenGLContext.render import backend as render_backend

log = logging.getLogger(__name__)


class ExtensionManager(object):
    """Object managing OpenGL extension loading and initialisation

    There are a large number of OpenGL extensions available,
    and it is generally necessary to initialize the extension
    for each OpenGL context.  This class attempts to provide
    a generic interface for instantiating and querying for the
    extension's current status with regard to a particular
    Context.

    This object is normally accessed via ContextObject.extensions,
    which is set up by the setupExtensionManager method of the
    base Context class, which is called before the OnInit method.

    Attributes:
        modules -- mapping from "cleaned" module name to module
            object (that is, the actual python module representing
            the extension)
    """

    def __init__(self, backend: Any = None) -> None:
        """Initialise the extension manager

        ``backend`` is the context's backend, which lists the extensions; the
        calling thread's current backend answers where it is None.
        """
        self.modules: dict[str, Any] = {}
        self._backend = backend

    def _names(self, listing: str) -> list[bytes]:
        """What the backend's ``listing`` method answers; a backend with no such list, WebGPU's, has no extensions to name."""
        backend = self._backend if self._backend is not None else render_backend.current()
        method = getattr(backend, listing, None)
        names: list[bytes] = method() if method is not None else []
        return names

    def hasExtension(self, moduleName: str) -> bool:
        """Query whether an extension is currently loaded

        moduleName -- the "cleaned" module name being queried
        """
        return moduleName in self.modules and (not not self.modules.get(moduleName))

    def initExtension(self, moduleName: str) -> Any:
        """Initialise an extension module for the context

        This must be called within a "setcurrent" environment
        to ensure that the owning context is the one that's
        initialised...

        moduleName -- the module name being queried, will be
            "cleaned" before processing.  Format should be:
                "GLU.EXT.object_space_tess"
                "GL.ARB.multitexture"
            that is, with OpenGL. prepended, represents the
            Python module for the extension implementation.

        If the extension has already been loaded, this just
        returns a pointer to the already existing module.
        """
        # check here to see if already loaded for context...
        log.debug("""initExtension %r""", moduleName)
        moduleName = cleanModuleName(moduleName)
        if moduleName in self.modules:
            log.debug("""already have extension %r initialised""", moduleName)
            return self.modules.get(moduleName)
        try:
            module = importFromString(moduleName)
        except ImportError:
            # record fact of failure XXX should use logs...
            log.warning("""Unable to load module for extension %r""", moduleName)
            traceback.print_exc()
            self.modules[moduleName] = None
            return None
        else:
            initMethod = getattr(module, initialiser(moduleName))
            if initMethod():
                # record success
                log.info("""Module %r loaded""", moduleName)
                self.modules[moduleName] = module
                return module
            else:
                # record failure
                log.info(
                    """Module %r unavailable (initialisation failure)""", moduleName
                )
                self.modules[moduleName] = None
                return None

    # convenience queries...
    def listGL(self) -> list[bytes]:
        """Return list of OpenGL extension names"""
        return self._names('list_extensions')

    def listGLU(self) -> list[bytes]:
        """Return list of GLU extension names, empty where GLU is not installed"""
        return self._names('list_glu_extensions')

    def listWGL(self) -> list[bytes]:
        """Return list of WGL extension names"""
        extensions_string = self.initExtension(
            "OpenGL.WGL.EXT.extensions_string",
        )
        if extensions_string:
            names: list[bytes] = \
                extensions_string.wglGetExtensionsStringEXT().split()
            return names
        else:
            return []


def cleanModuleName(moduleName: str) -> str:
    """Get a valid PyOpenGL module name for given string

    Needs to deal with '_' vs '.' creating a result that's
    OpenGL.Package.SubPackage.extension_name
    """
    if not moduleName.find("OpenGL") == 0:
        moduleName = "OpenGL_" + moduleName
    parts = moduleName.replace(".", "_").split("_")
    return ".".join(parts[:3]) + "." + "_".join(parts[3:])


def importFromString(moduleName: str) -> Any:
    """Import a fully-specified extension-module name"""
    return __import__(moduleName, {}, {}, moduleName.split("."))


def initialiser(moduleName: str) -> str:
    """Compute the initialiser function name from module name"""
    moduleName = moduleName.replace(".", "_")
    parts = moduleName.split("_")[1:]  # strip OpenGL prefix
    return "".join(
        [parts[0].lower(), "Init"] + [x.title() for x in parts[2:]] + [parts[1]]
    )


if __name__ == "__main__":
    from OpenGLContext import testingcontext

    #: The backend is chosen at run time, so the class this subclasses is not

    #: one a checker can name -- which is what Any says here.

    BaseContext: Any = testingcontext.getInteractive()
    class TestContext(BaseContext):
        def OnInit(self) -> None:
            e = self.extensions
            print(e.listGL())
            print(e.listGLU())
            print(e.listWGL())
            module = self.extensions.initExtension("WGL.ARB.pixel_format")
            print(module)
            d = dir(module)
            d.sort()
            for name in d:
                print("%r," % (name))

    TestContext.ContextMainLoop()
