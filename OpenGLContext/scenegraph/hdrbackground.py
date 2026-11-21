"""High-dynamic-range (equirectangular) Background node.

Draws a high-dynamic-range equirectangular panorama (a Radiance ``.hdr`` or an
OpenEXR ``.exr``, the two HDRI interchange formats) as the skybox, and registers the same
panorama as the image-based-lighting environment so metals and glass reflect the
scene they sit in. The panorama is loaded from a URL (fetched and cached through
the Resolver) or a local path.

Unlike :class:`CubeBackground` (six LDR JPEG faces), this node carries the full
HDR radiance, so both the visible sky and the reflections it drives keep values
well above 1.0 -- the reason to use an HDRI in the first place. The visible skybox
is exposure-scaled and filmic-tone-mapped to match how the PBR pass finishes lit
geometry, so the background and the objects lit by it share one response.
"""
import logging
import os
import weakref
from typing import Any, Optional

import numpy as np
from OpenGL.GL import (
    GL_CLAMP_TO_EDGE, GL_COLOR_BUFFER_BIT, GL_CULL_FACE, GL_DEPTH_BUFFER_BIT,
    GL_DEPTH_TEST, GL_ELEMENT_ARRAY_BUFFER, GL_FALSE, GL_FLOAT, GL_FRAGMENT_SHADER,
    GL_LIGHTING, GL_LINEAR, GL_REPEAT, GL_RGB, GL_RGB16F, GL_RGBA, GL_RGBA8,
    GL_STENCIL_BUFFER_BIT, GL_TEXTURE0, GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER,
    GL_TEXTURE_MIN_FILTER, GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_TRIANGLES, GL_TRUE,
    GL_UNSIGNED_BYTE, GL_UNSIGNED_SHORT, GL_VERTEX_SHADER, glActiveTexture,
    glBindTexture, glClear, glDeleteTextures, glDepthMask, glDisable,
    glDisableVertexAttribArray, glDrawElements, glEnable, glEnableVertexAttribArray,
    glGenTextures, glGetAttribLocation, glGetUniformLocation, glIsEnabled, glTexImage2D,
    glTexParameteri, glUniform1f, glUniform1i, glUniformMatrix4fv, glUseProgram,
    glVertexAttribPointer,
)
from OpenGLContext.renderapi import shaders as GL_shaders
from OpenGL.GL import glGenVertexArrays, glBindVertexArray, glDeleteVertexArrays
from OpenGL.arrays import vbo

from vrml import field, fieldtypes, node
from vrml.vrml97 import nodetypes
from vrml.x3d import binding

from OpenGLContext import context, contextresources
from OpenGLContext.passes import tonemapping
from OpenGLContext.scenegraph import bindable
from OpenGLContext.loaders import background


#: ``vbo.VBO`` types as ``None``: PyOpenGL binds the name late, to whichever of
#: the accelerated and the pure-Python class it loaded.
VBO: Any = vbo.VBO


log = logging.getLogger(__name__)


def prepare_panorama_loading() -> None:
    """Make a background panorama load's imports, here on the calling thread.

    The fetch and the decode run on a loader thread, and a first-use import
    taken there is one nothing can interrupt -- see
    :mod:`OpenGLContext.loaders.background`.  A decoded panorama is handed
    straight to the image-based lighting probe, so that comes too, and so do
    the OpenEXR bindings where they are installed.
    """
    from OpenGLContext.loaders import panorama
    from OpenGLContext.loaders import resolver
    try:
        import OpenEXR  # noqa: F401 imported here so an .exr load on the loader thread finds it loaded
    except ImportError:
        pass
    from OpenGLContext.passes import ibl


class HDRURLField(fieldtypes.MFString):
    """URL field that kicks off an async load+decode of the panorama on assignment.

    Mirrors :class:`imagetexture.ImageURLField`: the network fetch and RGBE decode
    run off the render thread, and the decoded panorama is handed back to the node
    (which registers it with the IBL probe and triggers a redraw)."""

    fieldType = "MFString"

    def __set__(self, client: Any, value: Any, notify: bool = True) -> Any:
        value = super(HDRURLField, self).fset(client, value, notify=True)
        if value:
            background.load_in_background(
                value, client.loadBackground, value,
                context.Context.allContexts,
                prepare=prepare_panorama_loading,
            )
        return value

    fset = __set__

    def fdel(self, client: Any, notify: int = 1) -> Any:
        value = super(HDRURLField, self).fdel(client, notify)
        client.setImage(None)
        return value

    __delete__ = fdel


# A large cube whose vertices double as sky directions; drawn with depth writes
# masked and the depth buffer cleared afterwards, so it sits behind everything.
_CUBE_VERTICES = np.array([
    -100.0,  100.0,  100.0,  -100.0, -100.0,  100.0,
     100.0, -100.0,  100.0,   100.0,  100.0,  100.0,
    -100.0,  100.0, -100.0,  -100.0, -100.0, -100.0,
     100.0, -100.0, -100.0,   100.0,  100.0, -100.0,
], 'f')
_CUBE_INDICES = np.array([
    3, 2, 1,  3, 1, 0,   0, 1, 5,  0, 5, 4,
    7, 6, 2,  7, 2, 3,   4, 5, 6,  4, 6, 7,
    4, 7, 3,  4, 3, 0,   1, 2, 6,  1, 6, 5,
], 'H')


#: The skybox program, per GL context that compiled one. A program is a name
#: its own context issues, so a second window handed the first one's program
#: draws through a name its driver never gave out.
_shaders: dict[Optional[contextresources.ContextKey], tuple] = {}

#: Every node holding compiled skybox objects, so a context's death can reach
#: the ones that belong to it.
_compiled_nodes: "weakref.WeakSet[Any]" = weakref.WeakSet()


@contextresources.on_context_lost
def _drop_context_resources() -> None:
    """Free the skybox objects of the context now being destroyed.

    Keying alone leaves them reachable by the next context the driver gives the
    same address to; letting go as the context dies is what makes the key
    trustworthy.
    """
    key = contextresources.context_key()
    _shaders.pop(key, None)
    delete = contextresources.deletable()
    for compiled in list(_compiled_nodes):
        compiled._drop_render_data(key, delete=delete)


def _free_render_data(render_data: Any) -> None:
    """Delete the GL objects of one compiled skybox (texture, cube VBOs, VAO).

    The program is left alone: it is shared between every node drawing in that
    context. Must run on the GL thread with the owning context current, so a
    decode-thread env change queues its stale data rather than deleting here."""
    if not render_data:
        return
    tex, vert_vbo, index_vbo, program, locations, vao = render_data
    try:
        glDeleteTextures(1, np.array([tex], dtype=np.uint32))
    except Exception as err:
        log.debug("HDR skybox texture teardown: %s", err)
    for buffer in (vert_vbo, index_vbo):
        try:
            buffer.delete()
        except Exception as err:
            log.debug("HDR skybox buffer teardown: %s", err)
    try:
        glDeleteVertexArrays(1, np.array([vao], dtype=np.uint32))
    except Exception as err:
        log.debug("HDR skybox VAO teardown: %s", err)


class _HDRBackground(object):
    """Mix-in implementing the equirectangular-HDR skybox + IBL registration."""

    url = HDRURLField('url')
    exposure = field.newField('exposure', 'SFFloat', 1, 1.0)
    bound = bindable.bound_field()

    # Load-thread / render-thread contract for _equirect and _render_data:
    # the daemon loader thread (HDRURLField) decodes off the render thread and
    # calls setImage, which stores the new _equirect reference and nulls
    # _render_data so the next frame re-uploads. The render thread only ever
    # *reads* these two references. Each is a single attribute store, atomic under
    # the GIL, so the render thread sees either the whole old reference or the
    # whole new one -- never a torn value. There is no lock: the worst case is one
    # stale frame (the previous sky, or a skipped draw) between the store and the
    # triggerRedraw setImage issues. GL object *deletion* must stay on the render
    # thread, so setImage queues the superseded compiled skybox in
    # _stale_render_data instead of deleting it.
    # Decoded (H, W, 3) linear float32 panorama, or None until it loads.
    _equirect: Optional[np.ndarray] = None

    # Compiled skybox GL objects from a superseded panorama, awaiting deletion
    # on the GL thread, as (context key, render data) pairs -- the objects mean
    # nothing outside the context that issued them, so the drain takes only the
    # pairs belonging to whichever context is current.
    _stale_render_data: Optional[list[Any]] = None

    # -- loading -----------------------------------------------------------
    def loadBackground(self, url: Any, contexts: Any = ()) -> Any:
        """Fetch + decode the panorama (off the render thread) and install it.

        ``url`` is an MFString; the first entry that decodes wins. http(s) URLs are
        fetched into the shared asset cache (origin-locked, size-capped) via the
        Resolver; a local path is decoded directly. On success the panorama is
        registered as the IBL environment and every live context is redrawn.
        """
        from OpenGLContext.loaders import panorama
        from OpenGLContext.loaders.resolver import checked_url, fetch_to_cache

        urls = [url] if isinstance(url, str) else list(url)
        for u in urls:
            try:
                path: str
                if u.startswith(('http://', 'https://')):
                    path = fetch_to_cache(checked_url(u))
                else:
                    path = os.path.abspath(u)
                image = panorama.load_panorama(path, name=u)
            except Exception as err:
                log.warning("HDR background: failed to load %s: %s", u, err)
                continue
            return self.setImage(image, contexts)
        log.warning("HDR background: no usable url in %s", urls)

    def setImage(self, image: Any, contexts: Any = ()) -> Any:
        """Install a decoded ``(H, W, 3)`` float panorama (or None to clear).

        Registers it as the IBL probe environment and triggers a redraw of every
        live context so the new sky and reflections appear.
        """
        from OpenGLContext.passes import ibl

        self._equirect = None if image is None else np.ascontiguousarray(
            image, dtype=np.float32)
        # Invalidate the compiled skybox so the next frame re-uploads. This may run
        # on the async loader thread, so the old GL objects cannot be deleted here;
        # queue them for the GL thread to free (else every env change leaks a float
        # panorama texture plus its cube VBOs/VAO).
        compiled = self._render_data
        if compiled:
            # A single store, so the render thread reads either the whole old
            # mapping or the whole new one.
            self._render_data = {}
            stale = self._stale_render_data
            if stale is None:
                stale = self._stale_render_data = []
            stale.extend(compiled.items())
        ibl.set_equirect_env(self._equirect)
        for c_reference in contexts:
            c = c_reference()
            if c is not None:
                c.triggerRedraw(1)
        return self._equirect

    # -- shader ------------------------------------------------------------
    @staticmethod
    def _compile_shader() -> tuple[Any, Any]:
        """The skybox program and its uniform locations, for the current context."""
        key = contextresources.context_key()
        compiled = _shaders.get(key)
        if compiled is not None:
            return compiled
        from OpenGLContext.passes.shaderpass import preprocess_shader
        vert = preprocess_shader('hdr_background.vert')
        frag = preprocess_shader('hdr_background.frag')
        program = GL_shaders.compileProgram(
            GL_shaders.compileShader(vert, GL_VERTEX_SHADER),
            GL_shaders.compileShader(frag, GL_FRAGMENT_SHADER),
            validate=False)
        compiled = (program, {
            'aPosition': glGetAttribLocation(program, 'aPosition'),
            'mvpMatrix': glGetUniformLocation(program, 'mvpMatrix'),
            'equirectMap': glGetUniformLocation(program, 'equirectMap'),
            'exposure': glGetUniformLocation(program, 'exposure'),
            'hdrOutput': glGetUniformLocation(program, 'hdrOutput'),
        })
        _shaders[key] = compiled
        return compiled

    #: Compiled skybox objects, one entry per GL context this node has drawn in.
    _render_data: dict[Optional[contextresources.ContextKey], tuple] = {}

    def _drop_render_data(self, key: Optional[contextresources.ContextKey],
                          delete: bool = True) -> None:
        """Forget this node's skybox objects for one context, freeing them with
        ``delete`` (that context current)."""
        compiled = self._render_data.pop(key, None)
        if compiled is not None and delete:
            _free_render_data(compiled)

    def compile(self, mode: Any = None) -> Optional[tuple[Any, ...]]:
        """Build (once) the float panorama texture + cube VBOs + VAO for the skybox."""
        if self._equirect is None:
            return None
        arr = self._equirect
        h, w = arr.shape[0], arr.shape[1]
        tex = glGenTextures(1)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, tex)
        self._upload_panorama(arr, w, h)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glBindTexture(GL_TEXTURE_2D, 0)

        vert_vbo = VBO(_CUBE_VERTICES)
        index_vbo = VBO(_CUBE_INDICES, target=GL_ELEMENT_ARRAY_BUFFER)
        vao = glGenVertexArrays(1)
        program, locations = self._compile_shader()
        compiled = (tex, vert_vbo, index_vbo, program, locations, vao)
        if type(self)._render_data is self._render_data:
            # First compile for this node: give it a mapping of its own rather
            # than writing into the class's empty default.
            self._render_data = {}
        self._render_data[contextresources.context_key()] = compiled
        _compiled_nodes.add(self)
        return compiled

    def _upload_panorama(self, arr: np.ndarray, w: int, h: int) -> None:
        """Upload the panorama to the bound 2D texture, float if the GPU supports it.

        The skybox shader expects linear radiance and finishes it itself (exposure,
        tone map, sRGB), so the float path uploads GL_RGB16F untouched. A driver
        without float-render support samples such a texture as black; there the
        radiance is clamped to [0,1] and uploaded as linear GL_RGBA8 -- reduced
        dynamic range, but a visible sky that still runs through the same shader
        finish, rather than a silently-black background.
        """
        from OpenGLContext.passes import ibl
        if ibl.probe_float_render_capability():
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB16F, w, h, 0, GL_RGB, GL_FLOAT, arr)
            return
        log.warning("HDR background: float textures unsupported; uploading a "
                    "clamped LDR sky (reduced dynamic range)")
        rgba = np.ones((h, w, 4), dtype=np.float32)
        rgba[..., :3] = np.clip(arr, 0.0, 1.0)
        rgba8 = np.ascontiguousarray((rgba * 255.0 + 0.5).astype(np.uint8))
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, rgba8)

    def _drain_stale_render_data(self) -> None:
        """Delete queued skybox GL objects belonging to the current context."""
        stale = self._stale_render_data
        if not stale:
            return
        key = contextresources.context_key()
        mine = [pair for pair in stale if pair[0] == key]
        if not mine:
            return
        self._stale_render_data = [pair for pair in stale if pair[0] != key]
        for _key, render_data in mine:
            _free_render_data(render_data)

    def dispose(self) -> None:
        """Free this node's skybox GL objects for the current GL context."""
        self._drain_stale_render_data()
        self._drop_render_data(contextresources.context_key())

    # -- rendering ---------------------------------------------------------
    def _render(self, mode: Any, clear: bool = True,
                shader_mode: bool = False) -> int:
        if getattr(mode, 'passCount', 0) != 0 or binding.bound(self) is not self:
            return 0
        self._drain_stale_render_data()   # free GL objects a prior env change queued
        if self._equirect is None:
            return 0
        render_data = (self._render_data.get(contextresources.context_key())
                       or self.compile(mode))
        if render_data is None:
            return 0
        tex, vert_vbo, index_vbo, program, locations, vao = render_data

        if clear:
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT)

        # Fixed-function lighting means nothing to a program-drawn sky, and
        # naming GL_LIGHTING at all is an invalid enumerant in a core profile.
        if not shader_mode:
            glDisable(GL_LIGHTING)
        depth_test = glIsEnabled(GL_DEPTH_TEST)
        cull = glIsEnabled(GL_CULL_FACE)
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glDepthMask(GL_FALSE)

        mvp = np.dot(mode.matrix, mode.projection).astype('f')
        glUseProgram(program)
        glBindVertexArray(vao)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, tex)
        if locations['equirectMap'] != -1:
            glUniform1i(locations['equirectMap'], 0)
        if locations['mvpMatrix'] != -1:
            glUniformMatrix4fv(locations['mvpMatrix'], 1, GL_FALSE, mvp)
        shown = tonemapping.frame_display(mode)
        tonemapping.upload_display(program, shown)
        if locations['exposure'] != -1:
            glUniform1f(locations['exposure'],
                        float(self._effective_exposure(mode)) * shown.exposure)
        if locations['hdrOutput'] != -1:
            glUniform1i(locations['hdrOutput'], 1 if getattr(mode, '_bloom_active', False) else 0)

        vert_vbo.bind()
        loc = locations['aPosition']
        glEnableVertexAttribArray(loc)
        glVertexAttribPointer(loc, 3, GL_FLOAT, GL_FALSE, 0, None)
        index_vbo.bind()
        try:
            glDrawElements(GL_TRIANGLES, 36, GL_UNSIGNED_SHORT, None)
        finally:
            glDisableVertexAttribArray(loc)
            vert_vbo.unbind()
            index_vbo.unbind()
            glBindVertexArray(0)
            glUseProgram(0)
            glBindTexture(GL_TEXTURE_2D, 0)
            glDepthMask(GL_TRUE)
            # Clear depth so the skybox sits behind the scene geometry.
            glClear(GL_DEPTH_BUFFER_BIT)
            if depth_test:
                glEnable(GL_DEPTH_TEST)
            if cull:
                glEnable(GL_CULL_FACE)
            if not shader_mode:
                glEnable(GL_LIGHTING)
        return 1

    def _effective_exposure(self, mode: Any) -> float:
        """The camera exposure to render the sky at, matching the lit pass.

        A glTF scene with absolute-unit lights sets ``gltf_exposure`` on the
        context; the sky must use the same value so it is neither blown out nor
        black relative to the geometry. The node's own ``exposure`` field scales on
        top of that."""
        ctx = getattr(mode, 'context', None)
        cam = float(getattr(ctx, 'gltf_exposure', 1.0)) if ctx is not None else 1.0
        return cam * float(self.exposure)

    def RenderShader(self, mode: Any, clear: bool = True) -> int:
        """Shader-mode (core-profile) skybox render."""
        return self._render(mode, clear=clear, shader_mode=True)

    def Render(self, mode: Any, clear: bool = True) -> int:
        """Compatibility-mode render (also shader-based; HDR has no fixed path)."""
        return self._render(mode, clear=clear,
                            shader_mode=bool(getattr(mode, 'shader_mode', False)))


class HDRBackground(_HDRBackground, binding.Bindable, nodetypes.Background, nodetypes.Children,
                    node.Node):
    """Equirectangular Radiance-HDR skybox + IBL environment Background node.

    Fields:

        url -- MFString URL(s) or local path(s) of a Radiance ``.hdr`` or an
            OpenEXR ``.exr`` panorama (the latter with ``OpenGLContext[exr]``);
            the first that decodes is used. Loaded asynchronously and cached.
        exposure -- SFFloat multiplier on the sky's brightness (default 1.0).
        set_bind, isBound, bindTime -- X3D's binding (:mod:`vrml.x3d.binding`):
            the background on top of its scene's stack is the one drawn.

    The loaded panorama is registered as the IBL probe environment (see
    :mod:`OpenGLContext.passes.ibl`), so with full IBL active, scene metals reflect
    the same sky drawn behind them.
    """

    PROTO = "HDRBackground"

    def __init__(self, image: Any = None, **named: Any) -> None:
        super(HDRBackground, self).__init__(**named)
        if image is not None:
            self.setImage(image)
