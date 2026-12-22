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
from typing import TYPE_CHECKING, Any, NamedTuple, Optional

import numpy as np
from OpenGLContext.render import compat as render_compat
from OpenGLContext.render import targets as render_targets
from OpenGLContext.render.compat import Feature

from vrml import field, fieldtypes, node
from vrml.vrml97 import nodetypes
from vrml.x3d import binding, components

from OpenGLContext import context, contextresources
from OpenGLContext.passes import tonemapping
from OpenGLContext.render import blocks, programs, resources, uniforms
from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import CullMode, IndexFormat, PrimitiveTopology
from OpenGLContext.render.device import (
    BufferUsage, FilterMode, MipmapMode, SamplerDescription, TextureFormat, VertexFormat, WrapMode,
)
from OpenGLContext.scenegraph import bindable
from OpenGLContext.loaders import background
from OpenGLContext.render import draws

if TYPE_CHECKING:
    from OpenGLContext.loaders import panoramasun


#: How the panorama is sampled: smooth, wrapping around the horizon and clamped at the poles.
PANORAMA_SAMPLING = SamplerDescription(
    FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE, WrapMode.REPEAT, WrapMode.CLAMP_TO_EDGE)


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


class _Skybox(NamedTuple):
    """The GL objects one context draws a node's sky with."""
    #: The panorama as it is drawn behind the scene.
    texture: Any
    vertices: Any
    indices: Any
    #: The program, shared by every node drawing in the context, and its attribute locations.
    program: Any
    locations: dict[str, int]
    vao: Any
    #: The sky without its sun, which a capture draws, or None without ``sunLight``; and the split it was made from.
    sky: Any
    split: Any


def _free_render_data(render_data: Optional[_Skybox]) -> None:
    """Delete the GL objects of one compiled skybox (textures, cube VBOs, VAO).

    The program is left alone: it is shared between every node drawing in that
    context. Must run on the GL thread with the owning context current, so a
    decode-thread env change queues its stale data rather than deleting here."""
    if not render_data:
        return
    for texture in (render_data.texture, render_data.sky):
        if texture is None:
            continue
        try:
            texture.delete()
        except Exception as err:
            log.debug("HDR skybox texture teardown: %s", err)
    vao = render_data.vao
    for buffer in (render_data.vertices, render_data.indices):
        try:
            buffer.delete()
        except Exception as err:
            log.debug("HDR skybox buffer teardown: %s", err)
    try:
        vao.delete()
    except Exception as err:
        log.debug("HDR skybox VAO teardown: %s", err)


class _HDRBackground(object):
    """Mix-in implementing the equirectangular-HDR skybox + IBL registration."""

    url = HDRURLField('url')
    exposure = field.newField('exposure', 'SFFloat', 1, 1.0)
    #: Take the panorama's sun out of the light it registers (:mod:`OpenGLContext.loaders.panoramasun`): the scene is lit by
    #: the sky without it, and :meth:`sunLightNode` is the sun as a directional light.
    sunLight = field.newField('sunLight', 'SFBool', 1, False)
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

    # The panorama the sun was looked for in and what was found, None where it had no sun; replaced in one store.
    _split: Optional[tuple[np.ndarray, Optional['panoramasun.SunSplit']]] = None

    @property
    def panorama(self) -> Optional[np.ndarray]:
        """The ``(H, W, 3)`` linear float32 panorama the scene is lit and reflected by, or None before it has loaded.

        The decoded panorama, or with ``sunLight`` the sky without its sun where it has one.  The sky drawn behind the scene is the
        decoded panorama either way.
        """
        split = self.sunSplit()
        return self._equirect if split is None else split.sky

    def sunSplit(self) -> Optional['panoramasun.SunSplit']:
        """The loaded panorama's sun and the sky without it, or None without ``sunLight``, before it loads or where it has no sun"""
        image = self._equirect
        if image is None or not self.sunLight:
            return None
        found = self._split
        if found is None or found[0] is not image:
            from OpenGLContext.loaders import panoramasun
            found = self._split = (image, panoramasun.split_sun(image))
        return found[1]

    @property
    def sun(self) -> Optional['panoramasun.Sun']:
        """The panorama's sun, or None (:meth:`sunSplit`)"""
        split = self.sunSplit()
        return None if split is None else split.sun

    def sunLightNode(self, intensity: float = 1.0, shadows: bool = True) -> Any:
        """The sun as a ``DirectionalLight``, or None where there is no sun.

        Its intensity is the sun's illuminance times ``intensity``, the scale the image-based light is drawn at
        (``iblIntensity``), so the sun and the sky keep the share of the light they have in the panorama.  The application adds
        it to its scene.
        """
        sun = self.sun
        if sun is None:
            return None
        from OpenGLContext.scenegraph.basenodes import DirectionalLight
        return DirectionalLight(direction=tuple(float(-v) for v in sun.direction), color=sun.colour,
                                intensity=sun.illuminance * float(intensity), shadows=shadows)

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

    @staticmethod
    def prepare(image: Any) -> np.ndarray:
        """The panorama ``image`` as the array :meth:`setImage` installs, with what a Vulkan or WebGPU frame reads of it made ready.

        Safe on any thread: it touches no GL and no scenegraph.  A frame that installs the returned array with :meth:`setImage` then finds the
        environment light's mip chain and mean radiance made, where it would make them itself on the thread that draws.
        """
        from OpenGLContext.passes import webgpuibl

        pixels = np.ascontiguousarray(image, dtype=np.float32)
        webgpuibl.prepare_panorama(pixels)
        return pixels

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
        ibl.set_equirect_env(self.panorama, owner=self)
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
        program = programs.build_program(vertex=vert, fragment=frag, label='hdr background')
        uniforms.set_sampler_units(program.id, {'equirectMap': 0})
        compiled = (program.id, {'aPosition': program.attribute_location('aPosition')})
        _shaders[key] = compiled
        return compiled

    #: Compiled skybox objects, one entry per GL context this node has drawn in.
    _render_data: dict[Optional[contextresources.ContextKey], _Skybox] = {}

    def _drop_render_data(self, key: Optional[contextresources.ContextKey],
                          delete: bool = True) -> None:
        """Forget this node's skybox objects for one context, freeing them with
        ``delete`` (that context current)."""
        compiled = self._render_data.pop(key, None)
        if compiled is not None and delete:
            _free_render_data(compiled)

    def compile(self, mode: Any = None) -> Optional[_Skybox]:
        """Build (once) the float panorama texture + cube VBOs + VAO for the skybox, and with ``sunLight`` a texture of the sky without
        its sun, which a capture draws."""
        if self._equirect is None:
            return None
        tex = self._panorama_texture(self._equirect)
        split = self.sunSplit()
        sky_tex = None if split is None else self._panorama_texture(split.sky)

        vert_vbo = resources.array_buffer(_CUBE_VERTICES)
        index_vbo = resources.array_buffer(_CUBE_INDICES, BufferUsage.INDEX)
        vao = resources.create_vertex_array()
        program, locations = self._compile_shader()
        compiled = _Skybox(tex, vert_vbo, index_vbo, program, locations, vao, sky_tex, split)
        if type(self)._render_data is self._render_data:
            # First compile for this node: give it a mapping of its own rather
            # than writing into the class's empty default.
            self._render_data = {}
        self._render_data[contextresources.context_key()] = compiled
        _compiled_nodes.add(self)
        return compiled

    def _panorama_texture(self, panorama: np.ndarray) -> Any:
        """A texture of the ``(H, W, 3)`` linear ``panorama``, sampled as the sky is."""
        tex = resources.new_texture()
        self._upload_panorama(tex, np.ascontiguousarray(panorama, dtype=np.float32), panorama.shape[1], panorama.shape[0])
        tex.set_sampling(PANORAMA_SAMPLING)
        tex.unbind()
        return tex

    def _upload_panorama(self, tex: Any, arr: np.ndarray, w: int, h: int) -> None:
        """Upload the panorama to the 2D texture ``tex``, float if the GPU supports it.

        The skybox shader expects linear radiance and finishes it itself (exposure,
        tone map, sRGB), so the float path uploads GL_RGB16F untouched. A driver
        without float-render support samples such a texture as black; there the
        radiance is clamped to [0,1] and uploaded as linear GL_RGBA8 -- reduced
        dynamic range, but a visible sky that still runs through the same shader
        finish, rather than a silently-black background.
        """
        from OpenGLContext.passes import ibl
        if ibl.probe_float_render_capability():
            tex.specify(w, h, TextureFormat.RGB16_FLOAT, arr)
            return
        log.warning("HDR background: float textures unsupported; uploading a "
                    "clamped LDR sky (reduced dynamic range)")
        rgba = np.ones((h, w, 4), dtype=np.float32)
        rgba[..., :3] = np.clip(arr, 0.0, 1.0)
        rgba8 = np.ascontiguousarray((rgba * 255.0 + 0.5).astype(np.uint8))
        tex.specify(w, h, TextureFormat.RGBA8_UNORM, rgba8)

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
        key = contextresources.context_key()
        render_data = self._render_data.get(key)
        if render_data is not None and render_data.split is not self.sunSplit():
            # ``sunLight`` was set since the sky was made.
            self._drop_render_data(key)
            render_data = None
        if render_data is None:
            render_data = self.compile(mode)
        if render_data is None:
            return 0
        tex, vert_vbo, index_vbo, program, locations, vao = render_data[:6]
        # A capture holds the light of surfaces (ZonesMixin.capturingLight): linear radiance, and the sky without a sun that lights
        # them as a directional light.
        capturing = bool(getattr(mode, 'capturingLight', False))
        if capturing and render_data.sky is not None:
            tex = render_data.sky

        if clear:
            render_targets.clear(color=(0.0, 0.0, 0.0, 1.0), depth=1.0, stencil=0)

        # Fixed-function lighting means nothing to a program-drawn sky, and
        # naming GL_LIGHTING at all is an invalid enumerant in a core profile.
        compat = None if shader_mode else render_compat.of_mode(mode)
        if compat is not None:
            compat.disable(Feature.LIGHTING)
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        pipeline.apply(before.but(depth=None, cull=CullMode.NONE))

        mvp = np.dot(mode.matrix, mode.projection).astype('f')
        programs.use_program(program)
        vao.bind()
        tex.bind(0)
        shown = tonemapping.frame_display(mode)
        tonemapping.commit_display(shown)
        sky = uniforms.shared_blocks().state(blocks.SKY)
        sky.set('mvpMatrix', mvp)
        sky.set('skyExposure', float(self._effective_exposure(mode)) * shown.exposure)
        sky.set('hdrOutput', 1 if capturing or getattr(mode, '_bloom_active', False) else 0)
        sky.commit()

        vao.attribute(locations['aPosition'], vert_vbo, VertexFormat.FLOAT32X3)
        vao.set_index_buffer(index_vbo)
        try:
            draws.draw_elements(PrimitiveTopology.TRIANGLE_LIST, 36, IndexFormat.UINT16)
        finally:
            vert_vbo.unbind()
            index_vbo.unbind()
            vao.unbind()
            programs.use_program(0)
            tex.unbind()
            # Clear depth so the skybox sits behind the scene geometry; the mask is on for the clear.
            pipeline.set_depth_write(True)
            render_targets.clear(depth=1.0)
            pipeline.apply(before)
            if compat is not None:
                compat.enable(Feature.LIGHTING)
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
        sunLight -- SFBool: the panorama's sun is taken out of the light it
            registers, and :meth:`sunLightNode` answers it as a directional
            light (default FALSE).
        set_bind, isBound, bindTime -- X3D's binding (:mod:`vrml.x3d.binding`):
            the background on top of its scene's stack is the one drawn.

    The loaded panorama is registered as the IBL probe environment (see
    :mod:`OpenGLContext.passes.ibl`), so with full IBL active, scene metals reflect
    the same sky drawn behind them. The render pass keeps the environment that of
    the bound background (:func:`~OpenGLContext.passes.ibl.follow_background`):
    while another background is bound, this one's panorama neither lights nor
    is reflected.
    """

    PROTO = "HDRBackground"
    COMPONENT = ('OpenGLContext', 1)
    SINCE = '3.0'

    def __init__(self, image: Any = None, **named: Any) -> None:
        super(HDRBackground, self).__init__(**named)
        if image is not None:
            self.setImage(image)


components.register(HDRBackground)
