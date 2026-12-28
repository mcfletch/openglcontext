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
2x2 PCF. Each holds a depth-only :class:`~OpenGLContext.render.targets.RenderTarget`
and draws a layer or a face at a time: ``bind_layer`` and ``bind_face`` begin a pass
on it, which clears the layer and sets the viewport, and ``unbind`` ends the pass and
puts the previous framebuffer and viewport back.
"""
from __future__ import annotations

from OpenGLContext.render import immediate
import logging
from typing import Any, Optional

from OpenGLContext.render import resources, targets
from OpenGLContext.render.device import (
    ALL_LAYERS, CompareFunction, DepthOps, FilterMode, LoadOp, MipmapMode, SamplerDescription, TargetIncomplete,
    TextureDescription, TextureFormat, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject
from OpenGLContext.render.targets import RenderPass, RenderTarget
from OpenGLContext.render.backend import current_gl
from OpenGLContext.strictfailures import release_or_log

log = logging.getLogger(__name__)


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


class _ShadowMaps:
    """What the three kinds of shadow map share: a depth texture, the depth-only target that draws into it, and the pass
    open on it.
    """

    #: Named in the log where the driver refuses the target.
    KIND = 'shadow'

    def __init__(self, size: int) -> None:
        self.size = int(size)
        self.target: Optional[RenderTarget] = None
        self.depth_texture: Optional[TextureObject] = None
        self._initialized = False
        self._pass: Optional[RenderPass] = None
        #: The last dimensions the driver would not make, which are not asked for again.
        self._refused: Optional[tuple[int, ...]] = None

    @property
    def texture(self) -> Optional[int]:
        """The GL name of the depth texture."""
        return None if self.depth_texture is None else self.depth_texture.id

    def _names(self) -> Optional[tuple[RenderTarget, TextureObject]]:
        """The target and depth texture, or None while either is missing."""
        if self.target is None or self.depth_texture is None:
            return None
        return (self.target, self.depth_texture)

    def _made(self, depth: TextureObject) -> Optional[tuple[RenderTarget, TextureObject]]:
        """Keep ``depth`` and make the target that draws into its first layer; the pair, as :meth:`_names`."""
        self.depth_texture = depth
        self.target = targets.create_target([], TextureTarget(depth), self.KIND)
        self._initialized = True
        return self._names()

    def _begin(self, depth: TextureTarget, keep: bool = False) -> bool:
        """Begin a pass that clears ``depth``, or continue the one open on the next layer or face; False where the
        target is incomplete.

        A run of layers or faces is one pass, which puts the framebuffer and viewport back once, at :meth:`unbind`.
        With ``keep`` the pass keeps what ``depth`` holds.
        """
        ops = DepthOps(load=LoadOp.LOAD) if keep else DepthOps()
        names = self._names()
        if names is None:
            return False
        target, _texture = names
        target.set_depth(depth)
        viewport = (0, 0, self.size, self.size)
        try:
            if self._pass is None:
                self._pass = target.begin([], ops, viewport=viewport)
            else:
                self._pass.switch(target, [], ops, viewport=viewport)
        except TargetIncomplete as err:
            log.warning("%s FBO incomplete: %s", self.KIND, err)
            return False
        return True

    def unbind(self) -> None:
        """End the pass, which puts the framebuffer and viewport it found back."""
        ended, self._pass = self._pass, None
        if ended is not None:
            ended.end()

    def cleanup(self) -> None:
        self.unbind()
        target, self.target = self.target, None
        if target is not None:
            release_or_log('a shadow map target', target.delete)
        if self.depth_texture is not None:
            release_or_log('a shadow map texture', self.depth_texture.delete)
            self.depth_texture = None
        self._initialized = False


class ShadowMapArray(_ShadowMaps):
    """A layered depth texture (GL_TEXTURE_2D_ARRAY) for directional CSM cascades.

    One layer per cascade; sampled in the shader through a sampler2DArrayShadow.
    """

    KIND = 'CSM layer'

    def __init__(self, size: int = 2048, layers: int = 4) -> None:
        super().__init__(size)
        self.layers = int(layers)

    def _ensure(self, size: int, layers: int) -> Optional[tuple[RenderTarget, TextureObject]]:
        """The target and depth texture, made if they are not there yet.

        None where the driver would not make them.  Handing back the pair
        rather than a flag is what lets a caller use it: the attributes are
        Optional because there is a moment before the objects exist, and a
        caller past this point is past that moment.
        """
        if self._initialized and size == self.size and layers == self.layers:
            return self._names()
        if self._refused == (int(size), int(layers)):
            return None
        self.cleanup()
        self.size, self.layers = int(size), int(layers)
        try:
            # Immutable storage: mutable depth arrays miss the GPU fast depth-clear
            # path per array layer, which made each extra cascade ~6-13ms instead
            # of ~0.2ms. Immutable storage restores fast clear.
            depth = _depth_texture(self.size, layers=self.layers)
            depth.set_sampling(_shadow_sampling(WrapMode.CLAMP_TO_BORDER, (1.0, 1.0, 1.0, 1.0)))
            return self._made(depth)
        except (current_gl().api_error, RuntimeError) as err:
            self._refused = (int(size), int(layers))
            log.warning("Failed to create CSM array FBO: %s", err)
            self.cleanup()
            return None

    def clear_all(self, size: Optional[int] = None, layers: Optional[int] = None) -> bool:
        """Begin a depth pass that clears every layer in one call; :meth:`keep_layer` draws into each.

        A driver that clears an array one layer at a time expands the depth of the whole array before the next
        pass samples it, which an array cleared as a whole does not need. The layers hold no depth afterwards,
        so only a light that draws every layer it owns this frame may call it. False where the driver cannot
        attach every layer to a target (OpenGL ES before 3.2), when :meth:`bind_layer` clears each layer.
        """
        names = self._ensure(size or self.size, layers or self.layers)
        if names is None:
            return False
        return self._begin(TextureTarget(names[1], 0, ALL_LAYERS))

    def bind_layer(self, layer: int, size: Optional[int] = None,
                   layers: Optional[int] = None) -> bool:
        """Begin a depth pass on one cascade layer, clearing it, or continue the pass on it; :meth:`unbind` ends it."""
        names = self._ensure(size or self.size, layers or self.layers)
        if names is None:
            return False
        return self._begin(TextureTarget(names[1], 0, int(layer)))

    def keep_layer(self, layer: int, size: Optional[int] = None,
                   layers: Optional[int] = None) -> bool:
        """:meth:`bind_layer` without the clear, for a layer :meth:`clear_all` cleared."""
        names = self._ensure(size or self.size, layers or self.layers)
        if names is None:
            return False
        return self._begin(TextureTarget(names[1], 0, int(layer)), keep=True)


class ShadowMapCubeArray(_ShadowMaps):
    """A cube-map-array depth texture packing every point light's cube shadow.

    Holds ``num_cubes`` cubes (``6 * num_cubes`` layer-faces); cube ``c`` face
    ``f`` is layer-face ``c*6 + f``. Sampled through a single
    ``samplerCubeArrayShadow``, so all point shadows cost one
    fragment texture image unit regardless of light count. Requires GL 4.0 /
    GL_ARB_texture_cube_map_array.
    """

    KIND = 'Cube-array face'

    def __init__(self, size: int = 1024, num_cubes: int = 4) -> None:
        super().__init__(size)
        self.num_cubes = int(num_cubes)

    def _ensure(self, size: int, num_cubes: int) -> Optional[tuple[RenderTarget, TextureObject]]:
        """The target and depth texture, made if they are not there yet; None where the driver would not make them."""
        if self._initialized and size == self.size and num_cubes == self.num_cubes:
            return self._names()
        if self._refused == (int(size), int(num_cubes)):
            return None
        self.cleanup()
        self.size, self.num_cubes = int(size), int(num_cubes)
        try:
            immediate.set_seamless_cube_maps(True)
            depth = _depth_texture(self.size, layers=6 * self.num_cubes, cube=True, array=True)
            depth.set_sampling(_shadow_sampling())
            return self._made(depth)
        except (current_gl().api_error, RuntimeError) as err:
            self._refused = (int(size), int(num_cubes))
            log.warning("Failed to create cube-array shadow FBO: %s", err)
            self.cleanup()
            return None

    def keep_layers(self, size: Optional[int] = None, num_cubes: Optional[int] = None) -> bool:
        """Begin a depth pass on every layer-face of the array, keeping what they hold, for a draw that writes
        ``gl_Layer`` (``cube*6 + face``); :meth:`unbind` ends it.
        """
        names = self._ensure(size or self.size, num_cubes or self.num_cubes)
        if names is None:
            return False
        return self._begin(TextureTarget(names[1], 0, ALL_LAYERS), keep=True)

    def bind_face(self, cube_index: int, face: int, size: Optional[int] = None,
                  num_cubes: Optional[int] = None) -> bool:
        """Begin a depth pass on one cube's one face (layer-face cube*6+face), clearing it, or continue the pass on it;
        :meth:`unbind` ends it.
        """
        names = self._ensure(size or self.size, num_cubes or self.num_cubes)
        if names is None:
            return False
        return self._begin(TextureTarget(names[1], 0, int(cube_index) * 6 + int(face)))


class ShadowMapCube(_ShadowMaps):
    """A cube-map depth texture for omnidirectional point-light shadows.

    Six faces of projective depth; sampled in the shader via a samplerCubeShadow.
    """

    KIND = 'Cube face'

    def _ensure(self, size: int) -> Optional[tuple[RenderTarget, TextureObject]]:
        """The target and depth texture, made if they are not there yet; None where the driver would not make them."""
        if self._initialized and size == self.size:
            return self._names()
        if self._refused == (int(size),):
            return None
        self.cleanup()
        self.size = int(size)
        try:
            immediate.set_seamless_cube_maps(True)
            # Immutable storage allocates all six faces at once and keeps the GPU
            # depth fast-clear path, as the array rationale above.
            depth = _depth_texture(self.size, layers=6, cube=True)
            depth.set_sampling(_shadow_sampling())
            return self._made(depth)
        except (current_gl().api_error, RuntimeError) as err:
            self._refused = (int(size),)
            log.warning("Failed to create cube shadow FBO: %s", err)
            self.cleanup()
            return None

    def keep_layers(self, size: Optional[int] = None) -> bool:
        """Begin a depth pass on all six faces, keeping what they hold, for a draw that writes ``gl_Layer`` (the face);
        :meth:`unbind` ends it.
        """
        names = self._ensure(size or self.size)
        if names is None:
            return False
        return self._begin(TextureTarget(names[1], 0, ALL_LAYERS), keep=True)

    def bind_face(self, face: int, size: Optional[int] = None) -> bool:
        """Begin a depth pass on one cube face, clearing it, or continue the pass on it; :meth:`unbind` ends it.

        The six faces of a cube are one pass, which puts the framebuffer and viewport it
        found back from what the state cache keeps, once, and the target is checked for
        completeness once, not once a face.
        """
        names = self._ensure(size or self.size)
        if names is None:
            return False
        return self._begin(TextureTarget(names[1], 0, int(face)))
