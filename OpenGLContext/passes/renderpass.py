"""Choosing the rendering pass for a context.

One decision lives here: which :class:`~OpenGLContext.passes._flat.FlatPass`
subclass renders a given context, given its profile and the renderer it asked
for, and the caching of that pass across frames.

The pass itself does the work -- ``_flat.FlatPass`` observes the scenegraph's
structure and renders from the paths it knows are active. This module only picks
one and hands the context to it.
"""
from collections.abc import Callable
from typing import Any, Optional

from OpenGLContext import contextresources, renderoptions
from OpenGLContext.move import navigationinfo
from OpenGLContext.passes import viewpointbinding
from vrml.x3d.scene import X3DScene
import logging
import weakref
log = logging.getLogger( __name__ )


USE_FLAT = True

#: One pass per GL context.  A pass holds GL object *names* -- programs,
#: buffers, shadow-map textures -- which the context that issued them is the
#: only place they mean anything; handing them to a second context draws
#: through names its driver never issued.
#:
#: A mapping rather than one slot, because a program holding two windows draws
#: both of them.  With one slot each frame of each context displaces the other's
#: pass and rebuilds its own, and the displaced pass is dropped still holding
#: shadow maps in a context that is alive -- which nothing can then be told to
#: delete, since deleting them needs that context current.
#: ``shaderpass.get_shader_program`` is keyed the same way, for the same reason.
_passes: dict[Optional[contextresources.ContextKey], Any] = {}

#: The pass that rendered most recently, whatever context that was in.  For the
#: demos that toggle ``use_shaders`` on it and for :func:`report_render_failures`;
#: :data:`_passes` is what dispatch reads.
FLAT: Optional[Any] = None


def current_pass() -> Optional[Any]:
    """The pass that draws the context that is current, or ``None``.

    Keyed on the context, as :data:`_passes` is, so a program holding several
    windows gets the one belonging to the window it is drawing rather than
    whichever drew last.  There is none before the context's first frame.
    """
    return _passes.get( contextresources.context_key() )


def require_gl(context: Any) -> None:
    """``RuntimeError`` where ``context`` has no GL context, naming what to set; for the bakes, which draw with the OpenGL flat pass."""
    backend = getattr(context, 'backend', None)
    if backend is not None and not backend.drives_current_context:
        raise RuntimeError(
            "baking draws with the OpenGL render pass, and this context draws with api=%r: set api = 'gl' "
            "on its class, or OPENGLCONTEXT_API=gl" % (backend.api,))


def report_render_failures() -> None:
    """Say what the session rendered from and could not draw.

    A pass catches each node's exceptions so one bad node cannot take the frame
    with it, which leaves a scene able to draw nothing while the process exits
    successfully.  Called as a context quits, this is the line that names the
    nodes behind an otherwise silent black window.
    """
    if FLAT is not None:
        FLAT.reportFailures()


def _core_flatpass_class( context: Any = None ) -> type:
    """Core-profile pass class, guarding the experimental PBR import.

    The PBR pass where ``context`` names it as its :attr:`renderer
    <OpenGLContext.context.Context.renderer>`, or where
    ``OPENGLCONTEXT_RENDERER`` does.

    The dispatcher must not name ``pbrpass`` unconditionally: an import-time fault
    anywhere in the PBR chain (pbrpass -> physicalmaterial/transmission/ibl/flatcore)
    would otherwise break plain core rendering for every user, PBR or not. The PBR
    path is attempted defensively and falls back to the base core ``FlatPass``.
    """
    # What the context's class asks for outranks its definition, whose field
    # always holds a value (the environment's, or PBR).
    explicit = getattr( context, 'renderer', None ) or getattr(
        getattr(context,'contextDefinition',None),
        'renderer',
        None
    )
    if explicit is None:
        # No definition to ask: the environment names the renderer, and PBR
        # where it names none.
        explicit = renderoptions.env_text( 'OPENGLCONTEXT_RENDERER', 'pbr' ).lower()
    want_pbr = explicit == 'pbr'
    if want_pbr:
        try:
            from OpenGLContext.passes.pbrpass import PBRPass
            log.info('Using core profile (PBR renderer)')
            return PBRPass
        except Exception as err:
            log.warning("PBR pass unavailable (%s); using plain core", err)
    else:
        log.info('Using core profile')
    from OpenGLContext.passes.flatcore import FlatPass
    return FlatPass


def _dispose( pass_: Any, why: str ) -> None:
    """Delete every GL object a pass holds (:mod:`~OpenGLContext.passes.disposal`).

    Only ever called with the pass's own context current, which is what makes
    deleting the names legitimate: an FBO name means something else in another
    context, and deleting it there takes that context's object instead.
    """
    dispose = getattr( pass_, 'disposeResources', None )
    if dispose is None:
        return
    try:
        dispose()
    except Exception as err:
        log.debug( "disposing of a pass on %s failed: %s", why, err )


def _release( pass_: Any ) -> None:
    """Unbind the nodes of a pass's scene from the contexts it drew for."""
    release = getattr( pass_, 'release', None )
    if release is not None:
        release()


def cached_pass( scene: Any, build: Callable[[], Any] ) -> Any:
    """The pass for the context that is current, built by ``build`` if there is
    not one for it yet.

    Rebuilt when the scenegraph reference itself changes: wholesale replacement
    (``self.sg = new_sg``) does not fire the per-child dispatcher signals
    SGObserver listens to, so the cached pass would keep rendering the old tree.
    Not rebuilt when another context drew in between, which is the whole point
    of keying on the context.
    """
    global FLAT
    key = contextresources.context_key()
    existing = _passes.get( key )
    if existing is not None and existing.scene is scene:
        FLAT = existing
        return existing
    if existing is not None:
        # Replacing this context's own pass, with this context current, so its
        # GL objects can go rather than be leaked.
        _dispose( existing, 'pass swap' )
        _release( existing )
    FLAT = _passes[key] = build()
    return FLAT


def webgpu_pass( context: Any ) -> Any:
    """The pass that draws ``context``, a WebGPU context, made on its first frame."""
    existing = getattr( context, '_webgpuPass', None )
    if existing is None:
        from OpenGLContext.passes.webgpupass import WebGPUPass
        existing = context._webgpuPass = WebGPUPass( context )
    return existing


class _defaultRenderPasses( object ):
    def __call__( self, context: Any ) -> Any:
        if not context.backend.drives_current_context:
            # No GL context: the backend holds the pass, not the GL-keyed cache.
            return context.backend.drawing_pass( context )( context )
        sg = context.getSceneGraph()

        def build() -> Any:
            if context.contextDefinition.profile == 'core':
                FlatPass = _core_flatpass_class( context )
            else:
                log.info( 'Using compatibility profile' )
                from OpenGLContext.passes.flatcompat import FlatPass
            built = FlatPass( sg, ( weakref.ref( context ), ) )
            if sg is None:
                built.integrate( context.renderedChildren()[0] )
            return built

        pass_ = cached_pass( sg, build )
        viewpointbinding.publish_viewpoints( context, pass_ )
        # Both passes take their camera from the view platform
        viewpointbinding.bind_scene_viewpoint( context )
        navigationinfo.apply( context, pass_.currentNavigation(),
                              document=isinstance( getattr( pass_, 'scene', None ), X3DScene ),
                              scale=viewpointbinding.speed_scale( context ) )
        return pass_( context )
defaultRenderPasses = _defaultRenderPasses()


@contextresources.on_context_lost
def drop_pass() -> None:
    """Let go of this context's pass as the context dies.

    The context is still current here, so the pass's GL objects are deleted
    rather than left to the driver; the pass itself goes because the next
    window the driver hands the same address must not be given its names to
    draw through.

    Only this context's.  Another window's pass is another window's, and it is
    still drawing.
    """
    global FLAT
    key = contextresources.context_key()
    dying = _passes.pop( key, None )
    if dying is None:
        return
    _release( dying )
    if contextresources.deletable():
        _dispose( dying, 'context loss' )
    if FLAT is dying:
        FLAT = None
