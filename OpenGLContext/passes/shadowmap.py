"""Framebuffer Objects for rendering shadow maps.

To keep the lit program inside the baseline GL 3.3 fragment texture-unit budget
, the maps are packed rather than allocated one-per-light:

- :class:`ShadowMapArray` -- one layered depth texture holding every spot map and
  directional CSM cascade (slot ``s`` cascade ``c`` -> layer ``s*MAX_CASCADES+c``;
  spot lights use cascade 0). Sampled through a single ``sampler2DArrayShadow``.
- :class:`ShadowMapCubeArray` -- one cube-map-array holding every point light's
  cube (cube ``c`` face ``f`` -> layer-face ``c*6+f``), sampled through a single
  ``samplerCubeArrayShadow``. Needs GL 4.0 / ARB_texture_cube_map_array.
- :class:`ShadowMapCube` -- a single-cube fallback for drivers without cube-arrays.

Every depth texture uses hardware shadow comparison so the lit shader gets free
2x2 PCF. Each follows the create / resize / completeness-check / cleanup
lifecycle of ``SelectionFBO`` in :mod:`OpenGLContext.passes._flat`.
"""
from __future__ import annotations

from OpenGLContext.render import state as render_state
from OpenGLContext.render import immediate
import numpy as np
import logging
from typing import Any, Optional

from OpenGL.GL import (
    GL_FRAMEBUFFER, GL_FRAMEBUFFER_COMPLETE, GL_DEPTH_ATTACHMENT,
    GL_DEPTH_BUFFER_BIT, GL_TEXTURE_CUBE_MAP_POSITIVE_X,
    glGenFramebuffers, glBindFramebuffer,
    glFramebufferTexture2D, glFramebufferTextureLayer,
    glCheckFramebufferStatus, glDeleteFramebuffers,
    glClear, glGetIntegerv,
    GL_FRAMEBUFFER_BINDING, GL_VIEWPORT,
)
from OpenGLContext.render import resources
from OpenGLContext.render.device import (
    CompareFunction, FilterMode, MipmapMode, SamplerDescription, TextureDescription, TextureFormat,
    TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject

log = logging.getLogger(__name__)


def _save_target() -> tuple[int, tuple[int, ...]]:
    fbo = int(glGetIntegerv(GL_FRAMEBUFFER_BINDING))
    viewport = tuple(int(v) for v in glGetIntegerv(GL_VIEWPORT))
    return fbo, viewport


def _restore_target(fbo: int, viewport: Optional[tuple[int, ...]]) -> None:
    glBindFramebuffer(GL_FRAMEBUFFER, fbo)
    if viewport is not None:
        render_state.set_viewport(*viewport)


def _shadow_sampling(wrap: WrapMode = WrapMode.CLAMP_TO_EDGE,
                     border: Optional[tuple[float, float, float, float]] = None) -> SamplerDescription:
    """Linear filter and hardware depth comparison for shadow sampling, wrapping as ``wrap`` says."""
    return SamplerDescription(
        FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE, wrap, wrap, wrap,
        compare=CompareFunction.LESS_EQUAL, border_color=border)


def _depth_texture(size: int, **shape: Any) -> TextureObject:
    """A depth texture of ``size`` texels a side with storage for every layer ``shape`` names."""
    return resources.create_texture(TextureDescription(
        size, size, TextureFormat.DEPTH24, TextureUsage.SAMPLED | TextureUsage.RENDER, **shape))


class ShadowMapArray:
    """A layered depth texture (GL_TEXTURE_2D_ARRAY) for directional CSM cascades.

    One layer per cascade; sampled in the shader through a sampler2DArrayShadow.
    """

    def __init__(self, size: int = 2048, layers: int = 4) -> None:
        self.size = int(size)
        self.layers = int(layers)
        self.fbo: Optional[int] = None
        self.depth_texture: Optional[TextureObject] = None
        self._initialized = False
        self._saved = None
        self._validated = False  # FBO completeness checked once, then trusted

    @property
    def texture(self) -> Optional[int]:
        """The GL name of the depth texture."""
        return None if self.depth_texture is None else self.depth_texture.id

    def _names(self) -> Optional[tuple[int, int]]:
        """The framebuffer and depth texture, or None while either is missing."""
        if self.fbo is None or self.depth_texture is None:
            return None
        return (self.fbo, self.depth_texture.id)

    def _ensure(self, size: int, layers: int) -> Optional[tuple[int, int]]:
        """The framebuffer and depth texture, made if they are not there yet.

        None where the driver would not make them.  Handing back the names
        rather than a flag is what lets a caller use them: the attributes are
        Optional because there is a moment before the objects exist, and a
        caller past this point is past that moment.
        """
        if self._initialized and size == self.size and layers == self.layers:
            return self._names()
        self.cleanup()
        self.size, self.layers = int(size), int(layers)
        try:
            self.fbo = glGenFramebuffers(1)
            # Immutable storage: mutable depth arrays miss the GPU fast depth-clear
            # path per array layer, which made each extra cascade ~6-13ms instead
            # of ~0.2ms. Immutable storage restores fast clear.
            self.depth_texture = _depth_texture(self.size, layers=self.layers)
            self.depth_texture.set_sampling(
                _shadow_sampling(WrapMode.CLAMP_TO_BORDER, (1.0, 1.0, 1.0, 1.0)))
            self._initialized = True
            return self._names()
        except Exception as err:
            log.warning("Failed to create CSM array FBO: %s", err)
            self.cleanup()
            return None

    def bind_layer(self, layer: int, size: Optional[int] = None,
                   layers: Optional[int] = None) -> bool:
        """Bind one cascade layer for depth rendering (clears it)."""
        names = self._ensure(size or self.size, layers or self.layers)
        if names is None:
            return False
        fbo, depth = names
        glBindFramebuffer(GL_FRAMEBUFFER, fbo)
        glFramebufferTextureLayer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                  depth, 0, int(layer))
        immediate.select_no_colour()
        if not self._validated:
            status = glCheckFramebufferStatus(GL_FRAMEBUFFER)
            if status != GL_FRAMEBUFFER_COMPLETE:
                log.warning("CSM layer FBO incomplete: status=%s", status)
                return False
            self._validated = True
        render_state.set_viewport(0, 0, self.size, self.size)
        glClear(GL_DEPTH_BUFFER_BIT)
        return True

    def unbind(self) -> None:
        pass  # target restored once per batch by the caller

    def cleanup(self) -> None:
        if self.fbo is not None:
            try:
                glDeleteFramebuffers(1, np.array([self.fbo], dtype=np.uint32))
            except Exception:
                pass
            self.fbo = None
        if self.depth_texture is not None:
            try:
                self.depth_texture.delete()
            except Exception:
                pass
            self.depth_texture = None
        self._initialized = False
        self._validated = False


class ShadowMapCubeArray:
    """A cube-map-array depth texture packing every point light's cube shadow.

    Holds ``num_cubes`` cubes (``6 * num_cubes`` layer-faces); cube ``c`` face
    ``f`` is layer-face ``c*6 + f``. Sampled through a single
    ``samplerCubeArrayShadow``, so all point shadows cost one
    fragment texture image unit regardless of light count. Requires GL 4.0 /
    GL_ARB_texture_cube_map_array.
    """

    def __init__(self, size: int = 1024, num_cubes: int = 4) -> None:
        self.size = int(size)
        self.num_cubes = int(num_cubes)
        self.fbo: Optional[int] = None
        self.depth_texture: Optional[TextureObject] = None
        self._initialized = False
        self._validated = False

    @property
    def texture(self) -> Optional[int]:
        """The GL name of the depth texture."""
        return None if self.depth_texture is None else self.depth_texture.id

    def _names(self) -> Optional[tuple[int, int]]:
        """The framebuffer and depth texture, or None while either is missing."""
        if self.fbo is None or self.depth_texture is None:
            return None
        return (self.fbo, self.depth_texture.id)

    def _ensure(self, size: int, num_cubes: int) -> Optional[tuple[int, int]]:
        """The framebuffer and depth texture, made if they are not there yet.

        None where the driver would not make them.  Handing back the names
        rather than a flag is what lets a caller use them: the attributes are
        Optional because there is a moment before the objects exist, and a
        caller past this point is past that moment.
        """
        if self._initialized and size == self.size and num_cubes == self.num_cubes:
            return self._names()
        self.cleanup()
        self.size, self.num_cubes = int(size), int(num_cubes)
        try:
            immediate.set_seamless_cube_maps(True)
            self.fbo = glGenFramebuffers(1)
            self.depth_texture = _depth_texture(
                self.size, layers=6 * self.num_cubes, cube=True, array=True)
            self.depth_texture.set_sampling(_shadow_sampling())
            self._initialized = True
            return self._names()
        except Exception as err:
            log.warning("Failed to create cube-array shadow FBO: %s", err)
            self.cleanup()
            return None

    def bind_face(self, cube_index: int, face: int, size: Optional[int] = None,
                  num_cubes: Optional[int] = None) -> bool:
        """Bind one cube's one face (layer-face cube*6+face) for depth rendering."""
        names = self._ensure(size or self.size, num_cubes or self.num_cubes)
        if names is None:
            return False
        fbo, depth = names
        glBindFramebuffer(GL_FRAMEBUFFER, fbo)
        glFramebufferTextureLayer(
            GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, depth, 0,
            int(cube_index) * 6 + int(face),
        )
        immediate.select_no_colour()
        if not self._validated:
            status = glCheckFramebufferStatus(GL_FRAMEBUFFER)
            if status != GL_FRAMEBUFFER_COMPLETE:
                log.warning("Cube-array face FBO incomplete: status=%s", status)
                return False
            self._validated = True
        render_state.set_viewport(0, 0, self.size, self.size)
        glClear(GL_DEPTH_BUFFER_BIT)
        return True

    def unbind(self) -> None:
        pass  # target restored once per batch by the caller

    def cleanup(self) -> None:
        if self.fbo is not None:
            try:
                glDeleteFramebuffers(1, np.array([self.fbo], dtype=np.uint32))
            except Exception:
                pass
            self.fbo = None
        if self.depth_texture is not None:
            try:
                self.depth_texture.delete()
            except Exception:
                pass
            self.depth_texture = None
        self._initialized = False
        self._validated = False


class ShadowMapCube:
    """A cube-map depth texture for omnidirectional point-light shadows.

    Six faces of projective depth; sampled in the shader via a samplerCubeShadow.
    """

    def __init__(self, size: int = 1024) -> None:
        self.size = int(size)
        self.fbo: Optional[int] = None
        self.depth_texture: Optional[TextureObject] = None
        self._initialized = False
        self._saved = None
        self._validated = False  # FBO completeness checked once, then trusted

    @property
    def texture(self) -> Optional[int]:
        """The GL name of the depth texture."""
        return None if self.depth_texture is None else self.depth_texture.id

    def _names(self) -> Optional[tuple[int, int]]:
        """The framebuffer and depth texture, or None while either is missing."""
        if self.fbo is None or self.depth_texture is None:
            return None
        return (self.fbo, self.depth_texture.id)

    def _ensure(self, size: int) -> Optional[tuple[int, int]]:
        """The framebuffer and depth texture, made if they are not there yet.

        None where the driver would not make them.  Handing back the names
        rather than a flag is what lets a caller use them: the attributes are
        Optional because there is a moment before the objects exist, and a
        caller past this point is past that moment.
        """
        if self._initialized and size == self.size:
            return self._names()
        self.cleanup()
        self.size = int(size)
        try:
            immediate.set_seamless_cube_maps(True)
            self.fbo = glGenFramebuffers(1)
            # Immutable storage allocates all six faces at once and keeps the GPU
            # depth fast-clear path, as the array rationale above.
            self.depth_texture = _depth_texture(self.size, layers=6, cube=True)
            self.depth_texture.set_sampling(_shadow_sampling())
            self._initialized = True
            return self._names()
        except Exception as err:
            log.warning("Failed to create cube shadow FBO: %s", err)
            self.cleanup()
            return None

    def bind_face(self, face: int, size: Optional[int] = None) -> bool:
        """Bind one cube face for depth rendering (clears it).

        Does not save/restore the render target -- the caller brackets the whole
        shadow batch with one save/restore -- and validates completeness only
        once, so the six faces don't each stall the pipeline with a
        glCheckFramebufferStatus + glGetIntegerv round-trip every frame.
        """
        names = self._ensure(size or self.size)
        if names is None:
            return False
        fbo, depth = names
        glBindFramebuffer(GL_FRAMEBUFFER, fbo)
        glFramebufferTexture2D(
            GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
            GL_TEXTURE_CUBE_MAP_POSITIVE_X + int(face), depth, 0,
        )
        immediate.select_no_colour()
        if not self._validated:
            status = glCheckFramebufferStatus(GL_FRAMEBUFFER)
            if status != GL_FRAMEBUFFER_COMPLETE:
                log.warning("Cube face FBO incomplete: status=%s", status)
                return False
            self._validated = True
        render_state.set_viewport(0, 0, self.size, self.size)
        glClear(GL_DEPTH_BUFFER_BIT)
        return True

    def unbind(self) -> None:
        pass  # target restored once per batch by the caller

    def cleanup(self) -> None:
        if self.fbo is not None:
            try:
                glDeleteFramebuffers(1, np.array([self.fbo], dtype=np.uint32))
            except Exception:
                pass
            self.fbo = None
        if self.depth_texture is not None:
            try:
                self.depth_texture.delete()
            except Exception:
                pass
            self.depth_texture = None
        self._initialized = False
        self._validated = False
