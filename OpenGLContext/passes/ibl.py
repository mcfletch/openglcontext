"""Image-based lighting for the PBR pass: mode resolution + probe precompute.

Metals are almost entirely their reflected environment, so realistic metal needs
a real environment probe, not a flat ambient term. This module provides:

* :func:`resolve_ibl_mode` -- pick ``'full'`` / ``'analytic'`` / ``'off'`` from the
  GL renderer string, overridable by ``OPENGLCONTEXT_IBL`` (the same capability
  pattern as :mod:`OpenGLContext.passes.transmission`).
* :class:`IBLProbe` -- builds (once) and holds the GPU textures the ``full`` path
  samples: an irradiance cube (diffuse), a roughness-mip prefiltered specular cube,
  and a split-sum BRDF integration LUT. The source environment is a procedural
  *studio* cube (gradient + soft "softbox" panels), so the probe is self-contained
  -- no external HDR asset required.
* :class:`IBLController` -- resolves the effective mode per frame with fps-adaptive
  degradation (``full`` -> ``analytic`` -> ``off`` when the frame rate sags,
  re-upgrading after sustained headroom), mirroring the shadow cascades' adaptive
  logic.

The ``analytic`` path needs no probe: it evaluates the same procedural environment
plus Karis's analytic env-BRDF directly in ``pbr.frag``. It is both the software-
rasteriser fallback and the degraded tier, and is a correct fix in its own right
(the pre-fix ambient specular used bare Fresnel, omitting the BRDF integral).
"""
from __future__ import annotations

from OpenGLContext.renderapi import glcompat
import os
import logging
from collections.abc import Callable
from typing import Any, NamedTuple, Optional, Protocol

import numpy as np

from OpenGL.GL import (
    GL_TRIANGLES, GL_TEXTURE_2D, GL_TEXTURE0,
    GL_RGBA, GL_RGBA16F, GL_RGB16F, GL_TEXTURE_CUBE_MAP, GL_TEXTURE_CUBE_MAP_POSITIVE_X,
    GL_TEXTURE_CUBE_MAP_SEAMLESS,
    GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_MAX_LEVEL,
    GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_TEXTURE_WRAP_R,
    GL_LINEAR, GL_LINEAR_MIPMAP_LINEAR, GL_CLAMP_TO_EDGE, GL_REPEAT,
    GL_TEXTURE_CUBE_MAP_ARRAY,
    GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_COMPLETE,
    GL_FRAMEBUFFER_BINDING, GL_TEXTURE_BINDING_2D,
    GL_VIEWPORT, GL_DEPTH_TEST, GL_CULL_FACE, GL_BLEND, GL_CURRENT_PROGRAM,
    GL_VERTEX_SHADER, GL_FRAGMENT_SHADER,
    GL_RGB, GL_FLOAT,
    glGenTextures, glDeleteTextures, glBindTexture, glActiveTexture,
    glTexStorage2D, glTexStorage3D, glTexSubImage2D, glTexSubImage3D, glTexParameteri,
    glGenerateMipmap, glGenFramebuffers, glDeleteFramebuffers, glBindFramebuffer,
    glFramebufferTexture2D, glFramebufferTextureLayer, glCheckFramebufferStatus,
    glCopyImageSubData,
    glGenVertexArrays, glDeleteVertexArrays, glBindVertexArray,
    glDrawArrays, glViewport, glUseProgram, glEnable, glDisable, glIsEnabled,
    glGetIntegerv, glGetUniformLocation, glUniform1i, glUniform1f, glUniform3f,
    glUniformMatrix3fv, GL_FALSE,
    glGetString, GL_VERSION,
)
from OpenGLContext.renderapi import shaders as GL_shaders

from OpenGLContext import renderoptions
from OpenGLContext.passes.shaderpass import preprocess_shader

log = logging.getLogger(__name__)

# IBL probe sampler units, kept within the 16-unit budget; see the
# unit map in pbrpass.PBR_UNITS. These sit at the top of the free range (13-15).
IBL_UNITS = {'irradiance': 13, 'prefilter': 14, 'brdf': 15}
_IBL_SAMPLER = {'irradiance': 'irradianceMap', 'prefilter': 'prefilterMap',
                'brdf': 'brdfLUT'}

_SOFTWARE = ('llvmpipe', 'softpipe', 'swrast', 'software')

# iblMode integer uploaded to pbr.frag.
MODE_CODE = {'off': 0, 'analytic': 1, 'full': 2}


# Image-based environment cubemap: face suffix -> GL cube-face offset
# (GL_TEXTURE_CUBE_MAP_POSITIVE_X + offset). A face set named
# ``<prefix>{RT,LF,UP,DN,FR,BK}.<ext>`` becomes the ``full``-IBL environment, so
# metals reflect a real scene instead of the procedural studio env.
_CUBE_FACES = (('RT', 0), ('LF', 1), ('UP', 2), ('DN', 3), ('FR', 4), ('BK', 5))
_CUBE_EXTS = ('.jpg', '.jpeg', '.png', '.bmp')


#: The default of ``ContextDefinition.iblStudioFill``: the factor on what the
#: built-in studio environment gives a non-metal, its diffuse light and its
#: reflection, in a scene that has lights of its own. The
#: studio is bright so that metal reflects something; a matte or glossy
#: dielectric lit at that brightness is lifted close to white, and the shadow of
#: every light in the scene is filled in. A metal's reflection is not scaled. A
#: scene with no lights of its own is lit by the studio and the default headlight
#: alone, so the studio keeps its strength there, as does an environment the
#: scene supplies.
STUDIO_FILL = 0.15


class HasStudio(Protocol):
    """An environment that is, or is not, the built-in studio: an :class:`IBLProbe`, or a WebGPU probe."""

    @property
    def studio(self) -> bool:
        """Whether the environment is the built-in studio rather than one the scene supplied."""


def fill_scale(mode: str, probe: Optional[HasStudio], scene_lit: bool = True,
               strength: float = STUDIO_FILL) -> float:
    """The factor on the environment's fill of a non-metal for ``mode`` and its ``probe``.

    ``strength`` (``ContextDefinition.iblStudioFill``) where the environment is the built-in studio (the
    analytic sky, or a probe built from it) and ``scene_lit`` says the scene
    has lights of its own. 1.0 otherwise: for a probe holding an environment
    the scene supplied, for a scene with no lights, and with the environment off.
    """
    if not scene_lit:
        return 1.0
    if mode == 'analytic':
        return strength
    if mode == 'full' and probe is not None and probe.studio:
        return strength
    return 1.0


def scene_mode(mode: str, probe: Optional[HasStudio], document: bool) -> str:
    """The environment-lighting mode a scene is drawn with

    A scene read from a VRML97 or X3D document is lit by its own lights
    alone, as those standards light it: the built-in studio (the analytic sky,
    or a probe built from it) is off there, and an environment the scene
    supplies is kept.
    """
    if document and (mode == 'analytic' or (mode == 'full' and probe is not None
                                             and probe.studio)):
        return 'off'
    return mode


def environment_cubemap_prefix() -> Optional[str]:
    """Path prefix of an environment cubemap face set, or None.

    ``OPENGLCONTEXT_ENV_CUBEMAP=/path/pimbackground_`` selects the six faces
    ``/path/pimbackground_RT.jpg`` ... ``_BK.jpg``.
    """
    return renderoptions.env_text_once('OPENGLCONTEXT_ENV_CUBEMAP') or None


# Registered equirectangular HDR environment (H, W, 3 linear float32), set by the
# HDR background node once its panorama has loaded. A generation counter lets a
# probe that was already built notice the env changed and rebuild -- the panorama
# loads asynchronously, after the first 'full' frame may already have built the
# procedural probe.
class _EquirectEnv:
    """The registered panorama and the counter that says it has changed."""

    array: Optional[np.ndarray] = None
    generation: int = 0


_EQUIRECT_ENV = _EquirectEnv()


def set_equirect_env(array: Optional[np.ndarray]) -> int:
    """Register an equirectangular HDR panorama as the IBL probe env source.

    ``array`` is an ``(H, W, 3)`` linear float32 image (2:1 equirectangular), or
    None to clear. Returns the new generation number; every call bumps it so a
    built :class:`IBLProbe` rebuilds against the new environment.
    """
    if array is None:
        _EQUIRECT_ENV.array = None
    else:
        _EQUIRECT_ENV.array = np.ascontiguousarray(array, dtype=np.float32)
    _EQUIRECT_ENV.generation += 1
    return _EQUIRECT_ENV.generation


def get_equirect_env() -> Optional[np.ndarray]:
    """The registered equirectangular HDR env array, or None."""
    return _EQUIRECT_ENV.array


def equirect_env_generation() -> int:
    """Monotonic counter bumped on every :func:`set_equirect_env` call."""
    return _EQUIRECT_ENV.generation


def equirect_hdr_path() -> Optional[str]:
    """Path or URL of an equirect HDR env from ``OPENGLCONTEXT_ENV_HDR``, or None.

    Lets the regression/capture harness point the probe at a ``.hdr`` without a
    scenegraph node. A URL is fetched and cached on first use by
    :func:`load_equirect_hdr`.
    """
    return renderoptions.env_text_once('OPENGLCONTEXT_ENV_HDR') or None


def load_equirect_hdr(source: str) -> np.ndarray:
    """Decode an equirect ``.hdr`` or ``.exr`` panorama from a path or http(s) URL.

    A URL is fetched into the shared asset cache (origin-locked, size-capped) via
    the Resolver, so repeated loads of the same panorama hit the disk cache.
    Returns an ``(H, W, 3)`` linear float32 array.
    """
    from OpenGLContext.loaders import panorama
    path = source
    if source.startswith(('http://', 'https://')):
        from OpenGLContext.loaders.resolver import checked_url, fetch_to_cache
        path = fetch_to_cache(checked_url(source))
    return panorama.load_panorama(path, name=source)


def resolve_equirect_source() -> Optional[np.ndarray]:
    """The equirect HDR env to build the probe from, or None.

    A node-registered panorama (:func:`set_equirect_env`) wins; otherwise
    ``OPENGLCONTEXT_ENV_HDR`` is decoded. Returns an ``(H, W, 3)`` float32 array or
    None when no equirect source is configured. Never raises -- a bad
    ``OPENGLCONTEXT_ENV_HDR`` is logged and treated as unset.
    """
    arr = get_equirect_env()
    if arr is not None:
        return arr
    src = equirect_hdr_path()
    if src:
        try:
            return load_equirect_hdr(src)
        except Exception as err:
            log.error("failed to load OPENGLCONTEXT_ENV_HDR %r: %s", src, err)
    return None


def _srgb_to_linear(a: np.ndarray) -> np.ndarray:
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def load_cubemap_faces(prefix: str, size: int) -> Optional[dict[int, np.ndarray]]:
    """Load a 6-face cubemap into ``{gl_face_offset: (size,size,3) linear float32}``.

    Faces are resized to ``size`` and decoded sRGB->linear (the env feeds linear
    lighting math). Returns None if the face files are not all present.
    """
    from PIL import Image
    faces: dict[int, np.ndarray] = {}
    for suffix, offset in _CUBE_FACES:
        path = None
        for ext in _CUBE_EXTS:
            cand = prefix + suffix + ext
            if os.path.exists(cand):
                path = cand
                break
        if path is None:
            return None
        img = Image.open(path).convert('RGB')
        if img.size != (size, size):
            img = img.resize((size, size), Image.Resampling.BILINEAR)
        arr = np.asarray(img, dtype=np.float32) / 255.0
        faces[offset] = np.ascontiguousarray(
            _srgb_to_linear(arr).astype(np.float32))
    return faces


# Whether this GL context can render the RGBA16F cube the 'full' probe builds.
# Probed once against the live context and cached, so a driver that passes the
# renderer-name check but still cannot render a float cube degrades to analytic
# up front instead of when IBLProbe._build's completeness check raises.
_FLOAT_RENDER_CAP: dict[str, bool] = {'checked': False, 'ok': False}


def _gl_context_present() -> bool:
    """True if a current GL context can answer queries.

    ``glGetString(GL_VERSION)`` returns None with no current context, letting the
    probe tell 'no context to test yet' (assume capable, don't cache) apart from
    'a context that fails the test' (degrade).
    """
    try:
        return bool(glGetString(GL_VERSION))
    except Exception:
        return False


def _run_float_render_capability_probe() -> bool:
    """Trial an RGBA16F FBO: create 4x4 RGBA16F, attach, check completeness.

    Assumes a current context. Restores the prior FBO binding and frees the trial
    objects before returning. Any failure (missing immutable storage, an
    incomplete framebuffer, a raised GL error) yields False.
    """
    if not bool(glTexStorage2D):
        return False
    # Restore the caller's FBO and GL_TEXTURE_2D binding: the probe may run in the
    # middle of another routine's texture setup (the HDR skybox upload), so leaving
    # a different texture/FBO bound would corrupt that in-progress work.
    prev_fbo = int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
    prev_tex = int(glGetIntegerv(GL_TEXTURE_BINDING_2D))
    tex = fbo = None
    try:
        # int(), because glGenTextures answers a numpy scalar for a count of one.
        tex = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_2D, tex)
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA16F, 4, 4)
        fbo = glGenFramebuffers(1)
        glBindFramebuffer(GL_FRAMEBUFFER, fbo)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                               GL_TEXTURE_2D, tex, 0)
        return int(glCheckFramebufferStatus(GL_FRAMEBUFFER)) == GL_FRAMEBUFFER_COMPLETE
    except Exception as err:
        log.warning("RGBA16F render capability probe failed: %s", err)
        return False
    finally:
        glBindFramebuffer(GL_FRAMEBUFFER, prev_fbo)
        glBindTexture(GL_TEXTURE_2D, prev_tex)
        if fbo is not None:
            glDeleteFramebuffers(1, np.array([fbo], dtype=np.uint32))
        if tex is not None:
            glDeleteTextures(1, np.array([tex], dtype=np.uint32))


def probe_float_render_capability(force: bool = False) -> bool:
    """Whether the GPU can drive the 'full' IBL path (render an RGBA16F cube).

    Runs :func:`_run_float_render_capability_probe` once and caches the verdict
    for the process. With no current context the check is deferred (returns True,
    uncached) so headless mode resolution stays on the renderer-name path; a later
    call with a live context does the real probe. ``force`` re-probes (tests).
    """
    if _FLOAT_RENDER_CAP['checked'] and not force:
        return _FLOAT_RENDER_CAP['ok']
    if not _gl_context_present():
        return True
    ok = _run_float_render_capability_probe()
    _FLOAT_RENDER_CAP['checked'] = True
    _FLOAT_RENDER_CAP['ok'] = ok
    return ok


def resolve_ibl_mode(renderer: str = '',
                     probe: Optional[Callable[[], bool]] = None,
                     requested: str = '') -> str:
    """Choose the base IBL path: 'full', 'analytic', or 'off'.

    ``requested`` is ``ContextDefinition.ibl``; 'auto' or empty falls back to
    ``OPENGLCONTEXT_IBL`` (full/on, analytic/approx, off/none).
    Unset or 'auto': full on a hardware GPU, analytic on a software rasteriser
    (the prefilter/importance-sample precompute is too slow on llvmpipe).

    'full' -- whether reached by the auto path or an explicit override -- is kept
    only when the GPU can actually render the RGBA16F cube the probe builds.
    ``probe`` (a no-arg callable returning bool, defaulting to
    :func:`probe_float_render_capability`) that reports False degrades the result
    to 'analytic' up front, rather than letting the shortfall surface mid-build.
    """
    env = (requested or '').strip().lower()
    if env in ('', 'auto'):
        env = renderoptions.env_text_once('OPENGLCONTEXT_IBL').lower()
    if env in ('off', 'none', '0'):
        return 'off'
    if env in ('analytic', 'approx', 'analytical'):
        return 'analytic'
    forced_full = env in ('full', 'on', '1', 'ibl')
    r = (renderer or '').lower()
    if not forced_full and any(s in r for s in _SOFTWARE):
        return 'analytic'
    if probe is None:
        probe = probe_float_render_capability
    if not probe():
        return 'analytic'
    return 'full'


def ibl_is_adaptive(requested: str = '', capturing: bool = False) -> bool:
    """Whether IBL should fps-adaptively degrade.

    An explicitly chosen mode (full/analytic/off), from the context definition
    or from ``OPENGLCONTEXT_IBL``, pins that mode; only ``auto``/unset adapts.
    Pinning matters for a loaded environment cubemap, which only the ``full``
    probe samples.

    **A capture never adapts.** Adaptation is a live-session courtesy -- it
    keeps a scene above 60 fps for somebody watching it -- and a run whose
    whole purpose is one image has nobody watching. Left adaptive, what that
    image shows depends on where the climb back to ``full`` had got to when the
    frame was taken, which makes a reference render a coin toss on how fast the
    machine happened to be. The shadow cascades are pinned for a capture for
    the same reason (``OPENGLCONTEXT_SHADOW_CASCADES``).
    """
    if capturing:
        return False
    env = (requested or '').strip().lower()
    if env not in ('', 'auto'):
        return False
    env = renderoptions.env_text_once('OPENGLCONTEXT_IBL').lower()
    return env in ('', 'auto')


def _compile(frag_name: str) -> int:
    # preprocess_shader resolves the shared #includes (_common/_brdf/_cubemap);
    # the fullscreen vert has none but round-trips unchanged.
    vert = preprocess_shader('ibl_fullscreen.vert')
    frag = preprocess_shader(frag_name)
    v = GL_shaders.compileShader(vert, GL_VERTEX_SHADER)
    fr = GL_shaders.compileShader(frag, GL_FRAGMENT_SHADER)
    return GL_shaders.compileProgram(v, fr, validate=False)


def _uni1i(prog: int, name: str, value: int) -> None:
    loc = glGetUniformLocation(prog, name)
    if loc != -1:
        glUniform1i(loc, int(value))


def _uni1f(prog: int, name: str, value: float) -> None:
    loc = glGetUniformLocation(prog, name)
    if loc != -1:
        glUniform1f(loc, float(value))


def roughness_lod(level: int, count: int, levels: int) -> float:
    """The level of a light's ``count``-level mip chain that a probe's
    ``level`` (of ``levels``) reads, fractional between two of them.

    Both chains span perceptual roughness 0 to 1 evenly, as
    ``EXT_lights_image_based`` lays out a light's mips and as the probe's own
    prefilter and ``pbr.frag``'s lookup (``lod = roughness * maxLod``) lay out
    the probe's: probe level ``j`` is roughness ``j / (levels - 1)``.
    """
    if count <= 1 or levels <= 1:
        return 0.0
    return level * (count - 1) / (levels - 1)


def _resized(pixels: np.ndarray, size: int) -> np.ndarray:
    """Square float RGB ``pixels`` resampled bilinearly to ``size`` a side."""
    if pixels.shape[0] == size and pixels.shape[1] == size:
        return pixels
    from PIL import Image
    return np.stack([np.asarray(Image.fromarray(
        np.ascontiguousarray(pixels[..., channel])).resize(
            (size, size), Image.Resampling.BILINEAR))
        for channel in range(3)], -1)


class EnvironmentRead(NamedTuple):
    """How a convolution reads its environment cube: turned and scaled

    ``turn`` is a 3x3 rotation, as :class:`~OpenGLContext.scenegraph.imagebasedlight.ImageBasedLight`
    turns its faces (a direction ``d`` reads the cube at ``d @ turn``);
    ``scale`` multiplies each channel.
    """

    turn: Any = None
    scale: tuple[float, float, float] = (1.0, 1.0, 1.0)


#: The environment read as it is.
PLAIN_READ = EnvironmentRead()


def _read_uniforms(prog: int, read: EnvironmentRead) -> None:
    loc = glGetUniformLocation(prog, 'envTurn')
    if loc != -1:
        turn = np.identity(3) if read.turn is None else np.asarray(read.turn, np.float64)
        glUniformMatrix3fv(loc, 1, GL_FALSE, np.ascontiguousarray(turn, np.float32))
    loc = glGetUniformLocation(prog, 'envScale')
    if loc != -1:
        glUniform3f(loc, *(float(value) for value in read.scale))


class IBLProbe(object):
    """Precomputed IBL textures (irradiance + prefiltered-specular cubes + BRDF LUT).

    With ``layers`` of nought the irradiance and prefiltered maps are plain
    cube maps. With ``layers`` of one or more they are cube-map arrays of that
    many layers (GL 4.0 or ``ARB_texture_cube_map_array``): layer 0 holds the
    scene's environment, and :meth:`convolve` fills any other layer from an
    environment cube of the caller's, which is how a zone's captured probe
    shares the two texture units the scene's probe is read from. See
    :mod:`OpenGLContext.passes.zoneprobes`.
    """

    ENV_SIZE = 128
    IRR_SIZE = 32
    PRE_SIZE = 128
    PRE_LEVELS = 5
    LUT_SIZE = 256

    def __init__(self, layers: int = 0) -> None:
        self._built = False
        self._failed = False
        self._source_gen: Optional[int] = None   # equirect_env_generation() at last build
        #: Cube-map array layers, or 0 for plain cube maps.
        self.layers = max(0, int(layers))
        #: Whether layer 0 holds the built-in studio rather than an
        #: environment the scene supplied.
        self.studio = True
        self.env: Optional[int] = None
        self.irradiance: Optional[int] = None
        self.prefilter: Optional[int] = None
        self.brdf: Optional[int] = None
        #: The convolution programs, kept while the probe lives once a layer
        #: other than the scene's has been filled, since zones fill theirs
        #: one at a time over many frames.
        self._convolvers: Optional[dict[str, int]] = None
        #: Counts the times the layers past the scene's were lost -- the arrays
        #: were rebuilt or grown without a copy -- so whoever filled them can
        #: tell it must fill them again.
        self.lost = 0

    @property
    def arrayed(self) -> bool:
        """Whether the maps are cube-map arrays with room for more than the scene."""
        return self.layers > 0

    @property
    def ready(self) -> bool:
        return self._built and not self._failed

    @property
    def max_lod(self) -> float:
        return float(self.PRE_LEVELS - 1)

    def ensure_built(self) -> bool:
        """Build the probe, rebuilding if the registered equirect env changed.

        A node-registered HDR panorama arrives asynchronously (after the first
        'full' frame may have built the procedural probe), so each call compares
        the env generation and rebuilds when it advanced. Returns True if usable.
        """
        gen = equirect_env_generation()
        if self._built and self._source_gen == gen:
            return self.ready
        if self._built:
            if self._source_gen is not None and self.arrayed and self.irradiance is not None:
                # The environment changed: every layer goes with the arrays.
                # A rebuild :meth:`grow` asked for has counted its loss already.
                self.lost += 1
            self.release()           # env changed -> discard and rebuild
        self._built = True
        self._failed = False
        self._source_gen = gen
        try:
            self._build()
            log.info("IBL probe built (env %d, irradiance %d, prefilter %d/%d mips, "
                     "lut %d)", self.ENV_SIZE, self.IRR_SIZE, self.PRE_SIZE,
                     self.PRE_LEVELS, self.LUT_SIZE)
        except Exception as err:
            log.error("IBL probe build failed, falling back to analytic: %s", err)
            self._failed = True
            self.release()
        return self.ready

    # -- construction ------------------------------------------------------
    def _make_map(self, size: int, levels: int = 1) -> int:
        """An irradiance or prefiltered map: a cube, or an array of :attr:`layers`."""
        if not self.arrayed:
            return self._make_cube(size, levels)
        tex = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_CUBE_MAP_ARRAY, tex)
        glTexStorage3D(GL_TEXTURE_CUBE_MAP_ARRAY, levels, GL_RGBA16F, size, size,
                       6 * self.layers)
        for name in (GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_TEXTURE_WRAP_R):
            glTexParameteri(GL_TEXTURE_CUBE_MAP_ARRAY, name, GL_CLAMP_TO_EDGE)
        minf = GL_LINEAR_MIPMAP_LINEAR if levels > 1 else GL_LINEAR
        glTexParameteri(GL_TEXTURE_CUBE_MAP_ARRAY, GL_TEXTURE_MIN_FILTER, minf)
        glTexParameteri(GL_TEXTURE_CUBE_MAP_ARRAY, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glBindTexture(GL_TEXTURE_CUBE_MAP_ARRAY, 0)
        return tex

    def _make_cube(self, size: int, levels: int = 1) -> int:
        # Immutable storage: glTexStorage2D allocates all 6 faces x all mip levels
        # consistently, so every level is attachment-complete. Per-level
        # glTexImage2D left higher mips incomplete on this driver. glTexStorage is
        # GL 4.2 core / ARB_texture_storage (present on every desktop GPU since
        # ~2012); it lifts the effective floor for the IBL path above the 3.3 the
        # shaders target. A driver without it raises here and IBL falls back to
        # analytic (ensure_built), rather than there being a glTexImage path.
        # int(), because glGenTextures answers a numpy scalar for a count of one.
        tex = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_CUBE_MAP, tex)
        glTexStorage2D(GL_TEXTURE_CUBE_MAP, levels, GL_RGBA16F, size, size)
        glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_R, GL_CLAMP_TO_EDGE)
        minf = GL_LINEAR_MIPMAP_LINEAR if levels > 1 else GL_LINEAR
        glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MIN_FILTER, minf)
        glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glBindTexture(GL_TEXTURE_CUBE_MAP, 0)
        return tex

    def _upload_env_faces(self, faces: dict[int, np.ndarray]) -> None:
        """Upload loaded cubemap faces (linear float) into ``self.env``."""
        if self.env is None:
            return                      # nothing built, so nothing to upload into
        glBindTexture(GL_TEXTURE_CUBE_MAP, self.env)
        for offset, arr in faces.items():
            # The env cube is RGBA16F, and ES takes float data for one only as RGBA.
            rgba = np.ones((arr.shape[0], arr.shape[1], 4), dtype=np.float32)
            rgba[..., :3] = arr
            glTexSubImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X + offset, 0, 0, 0,
                            arr.shape[1], arr.shape[0], GL_RGBA, GL_FLOAT, rgba)
        glBindTexture(GL_TEXTURE_CUBE_MAP, 0)

    def _render_equirect_env(self, fbo: int, equirect: np.ndarray) -> None:
        """Project an equirectangular HDR panorama onto the six env-cube faces.

        Uploads ``equirect`` (H, W, 3 linear float32) to a temporary float 2D
        texture with longitude-wrapping, then renders each cube face by sampling it
        through ``ibl_equirect.frag``. The temporary texture and program are freed
        before returning.
        """
        arr = np.ascontiguousarray(equirect, dtype=np.float32)
        h, w = arr.shape[0], arr.shape[1]
        src = glGenTextures(1)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, src)
        # A mip chain on the source panorama: the 128^2 env-cube faces minify a far
        # larger equirect, so sampling only the base level aliases the sun into a
        # jagged sparkle. glGenerateMipmap + a trilinear min filter pre-average it.
        src_levels = max(1, max(w, h).bit_length())
        glTexStorage2D(GL_TEXTURE_2D, src_levels, GL_RGB16F, w, h)
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, w, h, GL_RGB, GL_FLOAT, arr)
        # Longitude wraps around the sphere; latitude clamps at the poles.
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_REPEAT)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glGenerateMipmap(GL_TEXTURE_2D)

        prog = _compile('ibl_equirect.frag')

        def bind_equirect(p: int) -> None:
            glActiveTexture(GL_TEXTURE0)
            glBindTexture(GL_TEXTURE_2D, src)
            _uni1i(p, 'equirectMap', 0)
        env = self.env
        if env is None:
            return                      # nothing built, so no cube to render into
        try:
            self._render_cube_faces(fbo, prog, env, self.ENV_SIZE, 0,
                                    setup=bind_equirect)
        finally:
            try:
                glDeleteTextures(1, np.array([src], dtype=np.uint32))
            except Exception as err:
                log.debug("IBL equirect source-texture teardown: %s", err)
            try:
                glDeleteProgram(prog)
            except Exception as err:
                log.debug("IBL equirect program teardown: %s", err)

    def _render_cube_faces(self, fbo: int, prog: int, cube: int, size: int,
                           level: int,
                           setup: Optional[Callable[[int], None]] = None,
                           layer: Optional[int] = None) -> None:
        """Draw ``prog`` once into each face of ``cube`` at mip ``level``.

        ``layer`` is the cube to draw into when ``cube`` is a cube-map array,
        and None for a plain cube map.
        """
        for face in range(6):
            if layer is None:
                glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                       GL_TEXTURE_CUBE_MAP_POSITIVE_X + face, cube, level)
            else:
                glFramebufferTextureLayer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                          cube, level, 6 * layer + face)
            if face == 0:
                st = int(glCheckFramebufferStatus(GL_FRAMEBUFFER))
                if st != GL_FRAMEBUFFER_COMPLETE:
                    raise RuntimeError("cube FBO incomplete 0x%x (size %d level %d)"
                                       % (st, size, level))
            glViewport(0, 0, size, size)
            glUseProgram(prog)
            _uni1i(prog, 'faceIndex', face)
            if setup is not None:
                setup(prog)
            glDrawArrays(GL_TRIANGLES, 0, 3)

    def _build_env_cube(self, fbo: int, env_prog: int) -> None:
        """Build the environment cube (mip-chained) from the best available source.

        Source priority: a registered/loaded equirectangular HDR panorama
        (OPENGLCONTEXT_ENV_HDR or an HDRBackground node), then a cubemap image set
        (OPENGLCONTEXT_ENV_CUBEMAP), else the procedural studio env -- so metals
        reflect whatever real environment is configured. The mip chain lets the
        prefilter sample lower mips to suppress fireflies.
        """
        env_levels = max(1, self.ENV_SIZE.bit_length())
        self.env = env = self._make_cube(self.ENV_SIZE, levels=env_levels)
        equirect = resolve_equirect_source()
        prefix = environment_cubemap_prefix()
        faces = (load_cubemap_faces(prefix, self.ENV_SIZE)
                 if (equirect is None and prefix) else None)
        self.studio = equirect is None and faces is None
        if equirect is not None:
            self._render_equirect_env(fbo, equirect)
            log.info("IBL environment loaded from equirect HDR %s", equirect.shape)
        elif faces is not None:
            self._upload_env_faces(faces)
            log.info("IBL environment loaded from cubemap %r", prefix)
        else:
            self._render_cube_faces(fbo, env_prog, env, self.ENV_SIZE, 0)
        glBindTexture(GL_TEXTURE_CUBE_MAP, env)
        glGenerateMipmap(GL_TEXTURE_CUBE_MAP)
        glBindTexture(GL_TEXTURE_CUBE_MAP, 0)

    def _build_irradiance(self, fbo: int, irr_prog: int) -> None:
        """Convolve the env cube into a diffuse-irradiance cube (Lambertian ambient)."""
        self.irradiance = self._make_map(self.IRR_SIZE, levels=1)
        self._fill_irradiance(fbo, irr_prog, self.env, 0)

    def _layer(self, layer: int) -> Optional[int]:
        """The array layer to draw into, or None where the maps are plain cubes."""
        return layer if self.arrayed else None

    def _fill_irradiance(self, fbo: int, irr_prog: int, env: Optional[int],
                         layer: int, read: EnvironmentRead = PLAIN_READ) -> None:
        """Convolve the cube ``env``, read as ``read`` says, into the irradiance map's ``layer``."""
        irradiance = self.irradiance
        if irradiance is None:
            return

        def bind_env(prog: int) -> None:
            glActiveTexture(GL_TEXTURE0)
            glBindTexture(GL_TEXTURE_CUBE_MAP, env or 0)
            _uni1i(prog, 'envMap', 0)
            _read_uniforms(prog, read)
        self._render_cube_faces(fbo, irr_prog, irradiance, self.IRR_SIZE, 0,
                                setup=bind_env, layer=self._layer(layer))

    def _build_prefilter(self, fbo: int, pre_prog: int) -> None:
        """GGX-importance-sample the env cube into a per-roughness specular mip chain."""
        self.prefilter = self._make_map(self.PRE_SIZE, levels=self.PRE_LEVELS)
        self._fill_prefilter(fbo, pre_prog, self.env, 0)

    def _fill_prefilter(self, fbo: int, pre_prog: int, env: Optional[int],
                        layer: int, read: EnvironmentRead = PLAIN_READ,
                        resolution: Optional[int] = None) -> None:
        """Prefilter the cube ``env``, read as ``read`` says and of ``resolution``
        texels a side (:attr:`ENV_SIZE` without), into the specular map's
        ``layer``, every mip."""
        prefilter = self.prefilter
        if prefilter is None:
            return
        side = float(resolution or self.ENV_SIZE)
        for lvl in range(self.PRE_LEVELS):
            size = max(1, self.PRE_SIZE >> lvl)
            roughness = lvl / float(max(1, self.PRE_LEVELS - 1))

            def bind_env_rough(prog: int, roughness: float = roughness) -> None:
                glActiveTexture(GL_TEXTURE0)
                glBindTexture(GL_TEXTURE_CUBE_MAP, env or 0)
                _uni1i(prog, 'envMap', 0)
                _uni1f(prog, 'roughness', roughness)
                _uni1f(prog, 'envResolution', side)
                _read_uniforms(prog, read)
            self._render_cube_faces(fbo, pre_prog, prefilter, size, lvl,
                                    setup=bind_env_rough, layer=self._layer(layer))

    def _build_brdf_lut(self, fbo: int, brdf_prog: int) -> int:
        """Render the environment-independent split-sum BRDF integration LUT.

        RGBA: .rg = the GGX split-sum (scale, bias); .b = the Charlie sheen
        directional albedo (KHR_materials_sheen energy compensation + IBL sheen).
        Returns the framebuffer completeness status after the final draw; the
        caller raises on it only once GL state has been restored.
        """
        self.brdf = int(glGenTextures(1))
        glBindTexture(GL_TEXTURE_2D, self.brdf)
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA16F, self.LUT_SIZE, self.LUT_SIZE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                               GL_TEXTURE_2D, self.brdf, 0)
        glViewport(0, 0, self.LUT_SIZE, self.LUT_SIZE)
        glUseProgram(brdf_prog)
        glDrawArrays(GL_TRIANGLES, 0, 3)
        return int(glCheckFramebufferStatus(GL_FRAMEBUFFER))

    def _build(self) -> None:
        prev_fbo = int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
        prev_vp = glGetIntegerv(GL_VIEWPORT)
        # The build binds a private probe FBO/viewport and disables depth+cull. If
        # any step raises -- most importantly the framebuffer-completeness check on a
        # GPU that cannot render a float cube (exactly the case the analytic fallback
        # exists for) -- the caller's GL state and this frame's target must be
        # restored regardless, or every subsequent frame renders into the orphaned
        # probe FBO with depth testing off. So the transient objects and the state
        # restore live in a finally; the completeness verdict is raised after it.
        vao = fbo = None
        progs = []
        status = None
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glDisable(GL_BLEND)
        glcompat.set_seamless_cube_maps(True)
        try:
            vao = glGenVertexArrays(1)
            glBindVertexArray(vao)
            fbo = glGenFramebuffers(1)
            glBindFramebuffer(GL_FRAMEBUFFER, fbo)

            env_prog = _compile('ibl_env.frag')
            irr_prog = _compile('ibl_irradiance.frag')
            pre_prog = _compile('ibl_prefilter.frag')
            brdf_prog = _compile('ibl_brdf.frag')
            progs = [env_prog, irr_prog, pre_prog, brdf_prog]

            self._build_env_cube(fbo, env_prog)
            self._build_irradiance(fbo, irr_prog)
            self._build_prefilter(fbo, pre_prog)
            status = self._build_brdf_lut(fbo, brdf_prog)
        finally:
            # Free transient objects and restore the caller's target/viewport/state
            # whether the build succeeded or raised. Persistent probe textures are
            # left for release() (called by ensure_built on failure). Seamless-cube
            # and blend are intentionally left as set, matching the success path the
            # PBR sampling relies on.
            glUseProgram(0)
            glBindVertexArray(0)
            if vao is not None:
                glDeleteVertexArrays(1, np.array([vao], dtype=np.uint32))
            glBindFramebuffer(GL_FRAMEBUFFER, prev_fbo)
            if fbo is not None:
                glDeleteFramebuffers(1, np.array([fbo], dtype=np.uint32))
            for prog in progs:
                try:
                    glDeleteProgram(prog)
                except Exception as err:
                    log.debug("IBL build program teardown: %s", err)
            glActiveTexture(GL_TEXTURE0)
            glViewport(int(prev_vp[0]), int(prev_vp[1]), int(prev_vp[2]), int(prev_vp[3]))
            glEnable(GL_DEPTH_TEST)
            glEnable(GL_CULL_FACE)

        if status != GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("IBL framebuffer incomplete: 0x%x" % status)

    # -- per-frame binding -------------------------------------------------
    def bind(self, program: Any) -> None:
        """Bind the probe textures to their units and set prefilterMaxLod.

        The three are built together and let go of together, so a probe that
        has not been built has none of them and there is nothing to bind.
        """
        irradiance, prefilter, brdf = self.irradiance, self.prefilter, self.brdf
        if irradiance is None or prefilter is None or brdf is None:
            return
        target = GL_TEXTURE_CUBE_MAP_ARRAY if self.arrayed else GL_TEXTURE_CUBE_MAP
        glActiveTexture(GL_TEXTURE0 + IBL_UNITS['irradiance'])
        glBindTexture(target, irradiance)
        glActiveTexture(GL_TEXTURE0 + IBL_UNITS['prefilter'])
        glBindTexture(target, prefilter)
        glActiveTexture(GL_TEXTURE0 + IBL_UNITS['brdf'])
        glBindTexture(GL_TEXTURE_2D, brdf)
        glActiveTexture(GL_TEXTURE0)
        program._set_uniform1f('prefilterMaxLod', self.max_lod, program.program)

    # -- layers past the scene's --------------------------------------------
    def convolve_scene(self, env: int, size: int, read: EnvironmentRead = PLAIN_READ) -> bool:
        """Fill the scene's own layer 0 from the mip-mapped cube ``env`` of
        ``size`` texels a side, read as ``read`` says: an EnvironmentLight's
        generated cube map. Returns whether it was filled."""
        if not self.ready:
            return False
        if self._convolveInto(env, 0, read, size):
            self.studio = False
            return True
        return False

    def convolve(self, env: int, layer: int) -> bool:
        """Fill ``layer`` of the arrays from the environment cube ``env``.

        ``env`` is a mip-mapped ``RGBA16F`` cube of :attr:`ENV_SIZE` faces,
        which the prefilter samples at lower mips to keep fireflies out of the
        rough end. Layer 0 is the scene's own, and a plain-cube probe has no
        other layer, so either is refused. Returns whether the layer was
        filled; the caller's framebuffer, viewport, program and depth-test,
        culling and blending switches are as they were either way, and
        texture unit 0 is the active one.
        """
        if not self.arrayed or not 0 < layer < self.layers or not self.ready:
            return False
        return self._convolveInto(env, layer, PLAIN_READ, None)

    def _convolveInto(self, env: int, layer: int, read: EnvironmentRead,
                      resolution: Optional[int], irradiance: bool = True) -> bool:
        def fill(fbo: int) -> None:
            if irradiance:
                self._fill_irradiance(fbo, self._program('ibl_irradiance.frag'),
                                      env, layer, read)
            self._fill_prefilter(fbo, self._program('ibl_prefilter.frag'),
                                 env, layer, read, resolution)
        return self._drawInto(layer, fill)

    def _program(self, frag_name: str) -> int:
        """The convolution program of ``frag_name``, compiled once for the probe's life."""
        if self._convolvers is None:
            self._convolvers = {}
        program = self._convolvers.get(frag_name)
        if program is None:
            program = self._convolvers[frag_name] = _compile(frag_name)
        return program

    def _drawInto(self, layer: int, fill: Callable[[int], None]) -> bool:
        """Call ``fill`` with a framebuffer to draw ``layer``'s maps through,
        the caller's framebuffer, viewport, program and depth-test, culling and
        blending switches given back afterwards. Returns whether it drew."""
        prev_fbo = int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
        prev_vp = glGetIntegerv(GL_VIEWPORT)
        prev_program = int(glGetIntegerv(GL_CURRENT_PROGRAM))
        switches = {cap: bool(glIsEnabled(cap))
                    for cap in (GL_DEPTH_TEST, GL_CULL_FACE, GL_BLEND)}
        vao = fbo = None
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glDisable(GL_BLEND)
        try:
            vao = glGenVertexArrays(1)
            glBindVertexArray(vao)
            fbo = glGenFramebuffers(1)
            glBindFramebuffer(GL_FRAMEBUFFER, fbo)
            fill(fbo)
            return True
        except Exception as err:
            log.error("IBL layer %d could not be filled: %s", layer, err)
            return False
        finally:
            glUseProgram(prev_program)
            glBindVertexArray(0)
            if vao is not None:
                glDeleteVertexArrays(1, np.array([vao], dtype=np.uint32))
            glBindFramebuffer(GL_FRAMEBUFFER, prev_fbo)
            if fbo is not None:
                glDeleteFramebuffers(1, np.array([fbo], dtype=np.uint32))
            glActiveTexture(GL_TEXTURE0)
            glViewport(int(prev_vp[0]), int(prev_vp[1]), int(prev_vp[2]), int(prev_vp[3]))
            for cap, enabled in switches.items():
                (glEnable if enabled else glDisable)(cap)

    def upload_light(self, light: Any, layer: int = 0) -> bool:
        """Fill ``layer`` from an image-based light.

        ``light`` is an :class:`~OpenGLContext.scenegraph.imagebasedlight.ImageBasedLight`.
        Its irradiance is evaluated from its coefficients into the irradiance
        map. Its specular images are put in a cube of their own and drawn
        into the prefiltered map, turned by its rotation and scaled by its
        intensity: an already convolved chain is read at the level
        :func:`roughness_lod` places each of the probe's levels at, and one
        that is the environment itself (:attr:`ImageBasedLight.prefiltered`
        false) is GGX-filtered for each roughness. Layer 0 of a plain-cube
        probe is its only one. Returns whether it was filled.
        """
        if not self.ready or self.irradiance is None or self.prefilter is None:
            return False
        if layer and not (self.arrayed and 0 < layer < self.layers):
            return False
        if not light.specular:
            return False                 # nothing to prefilter: the layer is left as it was
        target = GL_TEXTURE_CUBE_MAP_ARRAY if self.arrayed else GL_TEXTURE_CUBE_MAP
        try:
            glBindTexture(target, self.irradiance)
            for face, pixels in enumerate(light.irradiance_faces(self.IRR_SIZE)):
                self._upload_face(target, 0, layer, face, pixels)
        except Exception as err:
            log.error("IBL layer %d could not take the image-based light: %s", layer, err)
            return False
        finally:
            glBindTexture(target, 0)
        from OpenGLContext.scenegraph.imagebasedlight import _rotation_matrix
        intensity = float(light.intensity)
        read = EnvironmentRead(_rotation_matrix(light.rotation) if light.rotated else None,
                               (intensity, intensity, intensity))
        prefiltered = getattr(light, 'prefiltered', True)
        source, size, count = self._light_cube(light.specular if prefiltered
                                               else light.specular[:1])
        try:
            if prefiltered:
                filled = self._drawInto(layer, lambda fbo: self._fill_resampled(
                    fbo, source, count, layer, read))
            else:
                filled = self._convolveInto(source, layer, read, size, irradiance=False)
        finally:
            glDeleteTextures(1, np.array([source], dtype=np.uint32))
        if filled and layer == 0:
            self.studio = False
        return filled

    def _light_cube(self, chain: list) -> tuple[int, int, int]:
        """A mip-mapped cube holding ``chain``'s levels as they are, and its
        face size and level count; a single level is mip-mapped by GL.

        Each level is half the one before, as ``EXT_lights_image_based`` lays
        them out; one that is not is resampled to that size.
        """
        size = int(chain[0][0].shape[0])
        levels = max(1, size.bit_length())
        count = min(len(chain), levels)
        cube = self._make_cube(size, levels=levels)
        glBindTexture(GL_TEXTURE_CUBE_MAP, cube)
        try:
            for level in range(count):
                wanted = max(1, size >> level)
                for face, pixels in enumerate(chain[level]):
                    self._upload_face(GL_TEXTURE_CUBE_MAP, level, 0, face,
                                      _resized(np.asarray(pixels, np.float32)[..., :3], wanted))
            if count == 1:
                glGenerateMipmap(GL_TEXTURE_CUBE_MAP)
            else:
                glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MAX_LEVEL, count - 1)
        finally:
            glBindTexture(GL_TEXTURE_CUBE_MAP, 0)
        return cube, size, count

    def _fill_resampled(self, fbo: int, source: int, count: int, layer: int,
                        read: EnvironmentRead) -> None:
        """Draw every level of ``layer``'s prefiltered map from the light's
        cube ``source`` of ``count`` levels, each at :func:`roughness_lod`."""
        prefilter = self.prefilter
        if prefilter is None:
            return
        program = self._program('ibl_resample.frag')
        for level in range(self.PRE_LEVELS):
            def bind(prog: int, lod: float = roughness_lod(level, count, self.PRE_LEVELS)
                     ) -> None:
                glActiveTexture(GL_TEXTURE0)
                glBindTexture(GL_TEXTURE_CUBE_MAP, source)
                _uni1i(prog, 'envMap', 0)
                _uni1f(prog, 'envLod', lod)
                _read_uniforms(prog, read)
            self._render_cube_faces(fbo, program, prefilter, max(1, self.PRE_SIZE >> level),
                                    level, setup=bind, layer=self._layer(layer))

    def read_layer(self, layer: int = 0) -> tuple[list[np.ndarray], list[list[np.ndarray]]]:
        """The irradiance faces and the prefiltered mip chain of one layer, as float RGB.

        What :meth:`upload_light` puts in, read back: six ``(n, n, 3)``
        irradiance faces, and for each prefilter mip six faces. This is how a
        bake keeps what a capture made (``OpenGLContext_editor.bake.probes``).
        """
        def faces_of(texture: Optional[int], level: int, size: int) -> list[np.ndarray]:
            if texture is None:
                return []
            if self.arrayed:
                return [glcompat.read_texture_rgba(
                    texture, size, size, level=level, target=GL_TEXTURE_CUBE_MAP_ARRAY,
                    layer=6 * layer + face)[..., :3] for face in range(6)]
            return [glcompat.read_texture_rgba(
                texture, size, size, level=level,
                target=GL_TEXTURE_CUBE_MAP_POSITIVE_X + face)[..., :3] for face in range(6)]
        irradiance = faces_of(self.irradiance, 0, self.IRR_SIZE)
        mips = [faces_of(self.prefilter, level, max(1, self.PRE_SIZE >> level))
                for level in range(self.PRE_LEVELS)]
        return irradiance, mips

    def _upload_face(self, target: int, level: int, layer: int, face: int,
                     pixels: np.ndarray) -> None:
        rgb = np.asarray(pixels, dtype=np.float32)
        height, width = rgb.shape[0], rgb.shape[1]
        # The textures are RGBA16F, and ES takes float data for one only as RGBA.
        data = np.ones((height, width, 4), dtype=np.float32)
        data[..., :3] = rgb
        if target == GL_TEXTURE_CUBE_MAP_ARRAY:
            glTexSubImage3D(target, level, 0, 0, 6 * layer + face, width, height, 1,
                            GL_RGBA, GL_FLOAT, data)
        else:
            glTexSubImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X + face, level, 0, 0,
                            width, height, GL_RGBA, GL_FLOAT, data)

    def grow(self, layers: int) -> None:
        """Make room for at least ``layers`` layers, keeping those already filled.

        The arrays are reallocated at the next power of two and the old layers
        copied across with ``glCopyImageSubData`` (GL 4.3). Where that call is
        missing the scene's layer is built again and the rest are lost, which
        :attr:`lost` counts.
        """
        if not self.arrayed or layers <= self.layers:
            return
        wanted = 1 << max(0, int(layers) - 1).bit_length()
        old = (self.irradiance, self.prefilter, self.layers)
        if not self.ready or old[0] is None or old[1] is None:
            self.layers = wanted
            return
        self.layers = wanted
        irradiance = self._make_map(self.IRR_SIZE, levels=1)
        prefilter = self._make_map(self.PRE_SIZE, levels=self.PRE_LEVELS)
        kept = False
        if bool(glCopyImageSubData):
            try:
                depth = 6 * old[2]
                glCopyImageSubData(old[0], GL_TEXTURE_CUBE_MAP_ARRAY, 0, 0, 0, 0,
                                   irradiance, GL_TEXTURE_CUBE_MAP_ARRAY, 0, 0, 0, 0,
                                   self.IRR_SIZE, self.IRR_SIZE, depth)
                for lvl in range(self.PRE_LEVELS):
                    size = max(1, self.PRE_SIZE >> lvl)
                    glCopyImageSubData(old[1], GL_TEXTURE_CUBE_MAP_ARRAY, lvl, 0, 0, 0,
                                       prefilter, GL_TEXTURE_CUBE_MAP_ARRAY, lvl, 0, 0, 0,
                                       size, size, depth)
                kept = True
            except Exception as err:
                log.warning("IBL layers could not be copied into the grown arrays: %s",
                            err)
        for name in old[:2]:
            glDeleteTextures(1, np.array([name], dtype=np.uint32))
        self.irradiance, self.prefilter = irradiance, prefilter
        if not kept:
            self.lost += 1
            self._rebuild_scene_layer()

    def _rebuild_scene_layer(self) -> None:
        """Fill layer 0 again from the environment cube the probe still holds."""
        if self.env is not None and self.ready:
            self._source_gen = None      # the next ensure_built rebuilds everything

    def release(self) -> None:
        """Delete the probe's textures and programs; the next build makes them again."""
        if self._convolvers is not None:
            for prog in self._convolvers.values():
                try:
                    glDeleteProgram(prog)
                except Exception as err:
                    log.debug("IBL convolution program teardown: %s", err)
            self._convolvers = None
        for attr in ('env', 'irradiance', 'prefilter'):
            tex = getattr(self, attr, None)
            if tex is not None:
                try:
                    glDeleteTextures(1, np.array([tex], dtype=np.uint32))
                except Exception as err:
                    log.debug("IBL %s texture teardown: %s", attr, err)
                setattr(self, attr, None)
        if self.brdf is not None:
            try:
                glDeleteTextures(1, np.array([self.brdf], dtype=np.uint32))
            except Exception as err:
                log.debug("IBL brdf texture teardown: %s", err)
            self.brdf = None


# glDeleteProgram is imported lazily (not in the top GL import list on all builds).
try:
    from OpenGL.GL import glDeleteProgram
except Exception:  # pragma: no cover
    def glDeleteProgram(program: int) -> None:
        pass


class IBLController(object):
    """Resolve the effective IBL mode per frame with fps-adaptive degradation.

    The base mode comes from :func:`resolve_ibl_mode`. While in ``full`` the
    controller drops to ``analytic`` when the recent frame rate stays below a
    floor for ``DOWN_FRAMES`` frames, and steps back up after ``UP_FRAMES`` of
    headroom -- the same hysteresis the shadow cascades use, so IBL never pins
    a scene below 60 fps. A switch changes every glossy surface at once, so a
    few slow frames -- programs compiling, a mirror's first view -- do not make
    one.
    """

    FPS_DOWN = 45.0
    FPS_UP = 75.0
    DOWN_FRAMES = 30
    UP_FRAMES = 45
    COOLDOWN = 60

    _ORDER = ['off', 'analytic', 'full']

    def __init__(self, base_mode: str, adaptive: bool = True) -> None:
        self.base_mode = base_mode if base_mode in self._ORDER else 'off'
        self.adaptive = adaptive
        self._effective = self.base_mode
        self._up_streak = 0
        self._down_streak = 0
        self._cooldown = 0

    def _cap_index(self) -> int:
        return self._ORDER.index(self.base_mode)

    def effective_mode(self, fps: float = 0.0) -> str:
        cap = self._cap_index()
        # Never auto-degrade below 'analytic': it is nearly free (a few ALU) and
        # keeps metals reflecting, whereas 'off' removes reflection entirely. Only
        # an explicit OPENGLCONTEXT_IBL=off selects 'off'. So adaptation moves
        # between 'full' and 'analytic' only.
        floor = 1 if cap >= 1 else 0
        if not self.adaptive or cap <= floor:
            self._effective = self.base_mode
            return self._effective
        cur = min(self._ORDER.index(self._effective), cap)
        if self._cooldown > 0:
            self._cooldown -= 1
        if fps and fps < self.FPS_DOWN and cur > floor:
            self._up_streak = 0
            self._down_streak += 1
            if self._down_streak >= self.DOWN_FRAMES:
                cur -= 1
                self._down_streak = 0
                self._cooldown = self.COOLDOWN
        elif fps > self.FPS_UP and cur < cap and self._cooldown == 0:
            self._down_streak = 0
            self._up_streak += 1
            if self._up_streak >= self.UP_FRAMES:
                cur += 1
                self._up_streak = 0
        else:
            self._up_streak = 0
            self._down_streak = 0
        self._effective = self._ORDER[cur]
        return self._effective
