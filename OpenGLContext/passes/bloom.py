"""Optional HDR bloom post-process (``OPENGLCONTEXT_BLOOM``).

Off by default: the scene renders straight to the framebuffer, tone-mapped in the
geometry shaders exactly as before, so the visual-regression suite is unaffected.
When enabled, the pass instead:

  1. renders the scene into a linear ``RGBA16F`` HDR target (the PBR shader emits
     linear HDR via its ``hdrOutput`` uniform, so >1 emissive survives),
  2. extracts the bright pixels, blurs them (separable Gaussian, ping-pong),
  3. composites ``toneMap(scene + strength*bloom)`` back to the framebuffer.

This is what makes ``KHR_materials_emissive_strength`` read as a glow whose spread
grows with strength (EmissiveStrengthTest), instead of clamping flat to white.

With several views on the window (:mod:`OpenGLContext.multiview.views`) each stage runs
once per view, over that view's rectangle, and every sample is clamped inside
it, so a bright object at the edge of one view does not glow into the next.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, replace
from collections.abc import Sequence
from typing import Any, Optional

from OpenGLContext.render import state as render_state
from OpenGLContext.render.device import DepthState, PrimitiveTopology
from OpenGLContext.render import blocks, programs, resources, targets, uniforms
from OpenGLContext.render.device import (
    ColorOps, DepthOps, FilterMode, LoadOp, MipmapMode, Renderbuffer, SamplerDescription, TextureDescription,
    TextureFormat, TextureTarget, TextureUsage, WrapMode,
)
from OpenGLContext.render.resources import TextureObject, VertexArrayObject
from OpenGLContext.render.targets import RenderPass, RenderTarget

from OpenGLContext.passes import tonemapping
from OpenGLContext.passes.gbuffer import GBufferTextures
from OpenGLContext.passes.shadersource import resolve_includes
from OpenGLContext.render import draws

log = logging.getLogger(__name__)

#: Records of the block's ring: a tile takes twelve draws, so a frame of five tiles fits.
RING_RECORDS = 64


def bloom_enabled(source: Any = None) -> bool:
    """Whether the bloom post-process runs (ContextDefinition.bloom).

    ``source`` is the render pass asking, from which the context definition is
    found; without one the environment default stands, which is what a bare
    unit test gets.
    """
    from OpenGLContext import renderoptions
    default = renderoptions.env_flag('OPENGLCONTEXT_BLOOM', False)
    if source is None:
        return default
    return renderoptions.flag(source, 'bloom', default)


#: Every program of the chain declares this block, which each draw writes whole
#: (``render.blocks.BLOOM``).
_BLOCK = """layout(std140) uniform BloomBlock {
    vec4 region;      // the part of the target the viewport covers: offset and size in texture coordinates
    vec4 bounds;      // the texel centres a sample may reach: min.xy, max.xy
    vec2 direction;   // the blur's texel-sized step along one axis
    float threshold;  // luminance above which pixels bloom
    float strength;   // the bloom's add-back weight
};
"""

_FS_VERT = """#version 330 core
out vec2 uv;
""" + _BLOCK + """
void main(){
    // fullscreen triangle from gl_VertexID (no VBO)
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    uv = region.xy + p * region.zw;
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}"""

_BRIGHT_FRAG = """#version 330 core
in vec2 uv; out vec4 frag;
""" + _BLOCK + """
uniform sampler2D scene;
void main(){
    vec3 c = texture(scene, clamp(uv, bounds.xy, bounds.zw)).rgb;
    float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
    // soft knee above the threshold so the bloom ramps in smoothly
    float k = clamp((l - threshold) / max(threshold, 1e-3), 0.0, 1.0);
    frag = vec4(c * k, 1.0);
}"""

_BLUR_FRAG = """#version 330 core
in vec2 uv; out vec4 frag;
""" + _BLOCK + """
uniform sampler2D image;
vec3 tap(vec2 at){ return texture(image, clamp(at, bounds.xy, bounds.zw)).rgb; }
void main(){
    float w[5] = float[](0.227027, 0.194594, 0.121621, 0.054054, 0.016216);
    vec3 c = tap(uv) * w[0];
    for(int i = 1; i < 5; ++i){
        c += tap(uv + direction * float(i)) * w[i];
        c += tap(uv - direction * float(i)) * w[i];
    }
    frag = vec4(c, 1.0);
}"""

#: The composite: the frame's tone curve and, where the frame is encoded,
#: the sRGB encoding (``_tonemap_inc.glsl``, ``toneMapping`` and ``colorSpace``).
_COMPOSITE_FRAG = """#version 330 core
#include "_common_inc.glsl"
#include "_tonemap_inc.glsl"
in vec2 uv; out vec4 frag;
""" + _BLOCK + """
uniform sampler2D scene; uniform sampler2D bloom;
void main(){
    vec3 hdr = texture(scene, uv).rgb
             + strength * texture(bloom, clamp(uv, bounds.xy, bounds.zw)).rgb;
    vec3 shown = toneCurve(hdr);
    frag = vec4(frameLinear() ? linearToSRGB(shown) : clamp(shown, 0.0, 1.0), 1.0);
}"""


#: ``(x, y, width, height)`` in pixels, from the bottom left.
Rect = tuple[int, int, int, int]


def scaled_rect(rect: Rect, size: tuple[int, int],
                scaled: tuple[int, int]) -> Rect:
    """``rect`` of a ``size`` target, in the pixels of a ``scaled`` one.

    Edges are rounded, so rectangles that meet in the one meet in the other.
    """
    (x, y, width, height), (full_w, full_h), (to_w, to_h) = rect, size, scaled
    left, right = round(x * to_w / full_w), round((x + width) * to_w / full_w)
    bottom, top = round(y * to_h / full_h), round((y + height) * to_h / full_h)
    return (int(left), int(bottom), int(right - left), int(top - bottom))


def tile_uniforms(rect: Rect, size: tuple[int, int]) -> tuple[
        tuple[float, float, float, float], tuple[float, float, float, float]]:
    """``(region, bounds)`` for drawing into ``rect`` of a ``size`` target.

    ``region`` is the rectangle as ``(offset, size)`` in texture coordinates,
    which is where the full-screen triangle's ``uv`` runs; ``bounds`` is the
    first and last texel centre inside it, which every sample is clamped to.
    For the whole target those bounds are where ``GL_CLAMP_TO_EDGE`` stops a
    sample, so one view blurs as a window with no views does.
    """
    x, y, width, height = rect
    full_w, full_h = float(size[0]), float(size[1])
    region = (x / full_w, y / full_h, width / full_w, height / full_h)
    bounds = ((x + 0.5) / full_w, (y + 0.5) / full_h,
              (x + width - 0.5) / full_w, (y + height - 0.5) / full_h)
    return region, bounds


def _compile(vert: str, frag: str) -> Any:
    return programs.build_program(vertex=vert, fragment=frag, label='bloom').id


def _color_tex(w: int, h: int) -> TextureObject:
    """A linear-filtered RGBA16F texture of ``w`` by ``h``, clamped at its edges."""
    texture = resources.create_texture(TextureDescription(
        w, h, TextureFormat.RGBA16_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
    texture.set_sampling(SamplerDescription(
        FilterMode.LINEAR, FilterMode.LINEAR, MipmapMode.NONE,
        WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
    texture.unbind()
    return texture


@dataclass(frozen=True)
class _Chain:
    """The vertex array and the three programs a bloom draws with.

    Made once and kept: nothing about them depends on the window size.
    """

    vao: VertexArrayObject
    bright: int
    blur: int
    composite: int


@dataclass(frozen=True)
class _Targets:
    """The render targets and textures a frame of one size is drawn into.

    One record rather than seven attributes because they are made together and
    released together, and a half-built set is not a thing a frame can be drawn
    with: a scene texture that outlived the size it was made at would be drawn
    into at the wrong one.
    """

    size: tuple[int, int]
    #: The size the scene is drawn at: ``size``, or the smaller one a temporal upscale draws at.
    scene_size: tuple[int, int]
    bloom_size: tuple[int, int]
    scene: RenderTarget
    scene_tex: TextureObject
    #: The scene's depth, as a renderbuffer, or as a texture where a resolve reads it.
    depth_rb: Optional[Renderbuffer]
    depth_tex: Optional[TextureObject]
    #: The attachments the screen-space passes read, where the frame writes them.
    gbuffer: Optional[GBufferTextures]
    ping: tuple[RenderTarget, RenderTarget]
    ping_tex: tuple[TextureObject, TextureObject]


class BloomPass(object):
    """Per-context HDR scene target + bloom chain (created lazily, resized on demand)."""

    THRESHOLD = 1.0        # luminance above which pixels bloom (linear; emissive>1 blooms)
    STRENGTH = 0.6         # bloom add-back weight
    BLUR_ITERATIONS = 5    # ping-pong passes (each = one H + one V blur)

    def __init__(self) -> None:
        #: The target that was bound when :meth:`begin` ran, which the glow goes to, and the pass drawing the scene.
        self._previous: Optional[RenderTarget] = None
        self._scene_pass: Optional[RenderPass] = None
        self._chain: Optional[_Chain] = None
        self._targets: Optional[_Targets] = None
        #: The picture last copied over the scene's colour (:meth:`replace_scene`) and the target it is copied from.
        self._replacing: Optional[tuple[TextureObject, RenderTarget]] = None
        #: Every draw of the chain takes a record of its own.
        self._block = uniforms.BlockState(blocks.BLOOM, records=RING_RECORDS)

    def abandon(self) -> None:
        """End the scene pass without compositing, which binds what was bound when :meth:`begin` ran."""
        ended, self._scene_pass = self._scene_pass, None
        if ended is not None:
            ended.end()

    @property
    def size(self) -> Optional[tuple[int, int]]:
        """What the scene target is sized for, or None while there is none."""
        return self._targets.size if self._targets else None

    @property
    def scene_size(self) -> Optional[tuple[int, int]]:
        """The size the scene is drawn at, or None while there is no target."""
        return self._targets.scene_size if self._targets else None

    @property
    def bloom_size(self) -> Optional[tuple[int, int]]:
        """The half-resolution size the blur works at."""
        return self._targets.bloom_size if self._targets else None

    # -- lifecycle --------------------------------------------------------
    def _ensure(self, w: int, h: int, sample_depth: bool = False,
                gbuffer: bool = False, scene_size: Optional[tuple[int, int]] = None) -> tuple[_Chain, _Targets]:
        """The chain and the targets for a frame this size, made if need be.

        ``sample_depth`` gives the scene a depth texture a shader can read, in place of a renderbuffer.
        ``gbuffer`` adds the G-buffer attachments (:mod:`OpenGLContext.passes.gbuffer`) to the scene target.
        ``scene_size`` is the size the scene is drawn at where that is not ``(w, h)``.
        """
        sw, sh = scene_size if scene_size is not None else (w, h)
        if self._chain is None:
            self._chain = _Chain(
                vao=resources.create_vertex_array(),
                bright=_compile(_FS_VERT, _BRIGHT_FRAG),
                blur=_compile(_FS_VERT, _BLUR_FRAG),
                composite=_compile(_FS_VERT, resolve_includes(_COMPOSITE_FRAG)),
            )
            uniforms.set_sampler_units(self._chain.bright, {'scene': 0})
            uniforms.set_sampler_units(self._chain.blur, {'image': 0})
            uniforms.set_sampler_units(self._chain.composite, {'scene': 0, 'bloom': 1})
        if (self._targets is not None and self._targets.size == (w, h)
                and self._targets.scene_size == (sw, sh)
                and (self._targets.depth_tex is not None) == sample_depth
                and (self._targets.gbuffer is not None) == gbuffer):
            return self._chain, self._targets
        self._release_targets()
        scene_tex = _color_tex(sw, sh)
        depth_rb: Optional[Renderbuffer] = None
        depth_tex: Optional[TextureObject] = None
        if sample_depth:
            depth_tex = resources.create_texture(TextureDescription(
                sw, sh, TextureFormat.DEPTH32_FLOAT, TextureUsage.SAMPLED | TextureUsage.RENDER))
            depth_tex.set_sampling(SamplerDescription(
                FilterMode.NEAREST, FilterMode.NEAREST, MipmapMode.NONE,
                WrapMode.CLAMP_TO_EDGE, WrapMode.CLAMP_TO_EDGE))
            depth_tex.unbind()
            depth_target = TextureTarget(depth_tex)
        else:
            depth_rb = targets.create_renderbuffer(sw, sh, TextureFormat.DEPTH24)
            depth_target = TextureTarget(depth_rb)
        extra = GBufferTextures.make(sw, sh) if gbuffer else None
        colours = [TextureTarget(scene_tex)]
        if extra is not None:
            colours += [TextureTarget(texture) for texture in extra.attachments]
        scene = targets.create_target(colours, depth_target, 'bloom scene')
        bw, bh = max(1, w // 2), max(1, h // 2)     # half-res bloom
        ping_tex = (_color_tex(bw, bh), _color_tex(bw, bh))
        ping = tuple(targets.create_target([TextureTarget(texture)], None, 'bloom blur') for texture in ping_tex)
        self._targets = _Targets(
            size=(w, h), scene_size=(sw, sh), bloom_size=(bw, bh), scene=scene, scene_tex=scene_tex, depth_rb=depth_rb,
            depth_tex=depth_tex, gbuffer=extra, ping=(ping[0], ping[1]), ping_tex=ping_tex,
        )
        return self._chain, self._targets

    @property
    def scene_texture(self) -> Optional[TextureObject]:
        """The colour the scene is drawn into, or None while there is no target."""
        return self._targets.scene_tex if self._targets else None

    @property
    def depth_texture(self) -> Optional[TextureObject]:
        """The scene's depth where :meth:`begin` was asked for a readable one, else None."""
        return self._targets.depth_tex if self._targets else None

    @property
    def gbuffer_textures(self) -> Optional[GBufferTextures]:
        """The G-buffer attachments where :meth:`begin` was asked for them, else None."""
        return self._targets.gbuffer if self._targets else None

    def begin(self, w: int, h: int, sample_depth: bool = False, gbuffer: bool = False,
              scene_size: Optional[tuple[int, int]] = None) -> bool:
        """Begin a pass on the HDR scene target, cleared; returns True if bloom is active.

        ``w`` and ``h`` are the window's; the glow and the composite work at that size.
        ``sample_depth`` makes the scene's depth a texture, :attr:`depth_texture`. ``gbuffer`` adds the
        attachments :attr:`gbuffer_textures` holds, cleared to zero; they are masked from every draw
        until the pass lets one write them (:func:`OpenGLContext.passes.gbuffer.set_writing`).
        ``scene_size`` is the size the scene is drawn at where a temporal resolve brings it up to the window's.
        """
        _chain, held = self._ensure(w, h, sample_depth, gbuffer, scene_size)
        self.abandon()
        self._previous = targets.current_target()
        clears = [ColorOps(clear=(0.0, 0.0, 0.0, 1.0))]
        if held.gbuffer is not None:
            clears += GBufferTextures.clears()
        self._scene_pass = held.scene.begin(clears, DepthOps(), viewport=(0, 0, *held.scene_size))
        return True

    def replace_scene(self, picture: TextureObject) -> None:
        """Copy ``picture``, which is of the scene's size and format, over the scene's colour; its depth and G-buffer stay as they are."""
        held = self._targets
        assert held is not None, 'begin() makes the targets'
        if self._replacing is None or self._replacing[0] is not picture:
            self._release_replacing()
            self._replacing = (picture, targets.create_target([TextureTarget(picture)], None, 'corrected scene'))
        self._replacing[1].copy_color(held.scene_tex, 0, 0, *held.scene_size)

    def composite(self, rects: Optional[Sequence[Rect]] = None,
                  clear: bool = False,
                  display: Optional[tonemapping.Display] = None,
                  source: Optional[TextureObject] = None,
                  glow: bool = True) -> None:
        """Bright-pass + blur the HDR scene and composite it to the previous target.

        ``rects`` are the views' rectangles in window pixels; each is blurred
        and composited on its own, its samples clamped inside it. None is the
        whole window as one. ``clear`` clears the previous target to black
        first, for rectangles that leave part of the window uncovered, which
        the composite would otherwise leave holding an earlier frame.
        ``display`` gives the tone curve and colour space the frame is
        written with; None is the engine's default (:class:`tonemapping.Display`).
        ``source`` is the HDR image to show where it is not the one the scene was drawn into: a
        temporal resolve's result, which is the scene's size. ``glow`` False leaves the
        bloom out and only tone-maps the image.

        Does nothing where :meth:`begin` has not run: there is no scene to
        composite, and every name below would be missing.
        """
        chain, held = self._chain, self._targets
        if chain is None or held is None:
            return
        self.abandon()
        previous = self._previous
        assert previous is not None
        w, h = held.size
        bw, bh = held.bloom_size
        shown_tex = source if source is not None else held.scene_tex
        tiles = list(rects) if rects else [(0, 0, w, h)]
        pipeline = render_state.cache()
        before = pipeline.snapshot()
        pipeline.apply(before.but(depth=None, blend=None))
        chain.vao.bind()

        blurred = 0
        for tile in (tiles if glow else ()):
            half = scaled_rect(tile, (w, h), (bw, bh))
            region, half_bounds = tile_uniforms(half, (bw, bh))
            _region, full_bounds = tile_uniforms(tile, (w, h))

            # 1. bright pass -> ping[0] (half res)
            with held.ping[0].begin([ColorOps(load=LoadOp.LOAD)], viewport=half) as render:
                programs.use_program(chain.bright)
                self._bind_tex(chain.bright, 'scene', shown_tex, 0)
                self._draw_values(region, full_bounds, threshold=self.THRESHOLD)
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)

                # 2. separable Gaussian blur, ping-ponging between the two half-res
                # targets in the same pass, which puts the framebuffer back once. Every
                # tile takes the same number of steps, so every tile's result ends in
                # the same one.
                programs.use_program(chain.blur)
                src, dst = 0, 1
                for i in range(self.BLUR_ITERATIONS * 2):
                    horizontal = (i % 2 == 0)
                    render.switch(held.ping[dst], [ColorOps(load=LoadOp.LOAD)], viewport=half)
                    self._bind_tex(chain.blur, 'image', held.ping_tex[src], 0)
                    dx = (1.0 / bw) if horizontal else 0.0
                    dy = 0.0 if horizontal else (1.0 / bh)
                    self._draw_values(region, half_bounds, direction=(dx, dy))
                    draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)
                    src, dst = dst, src
                blurred = src

        # 3. composite scene + bloom -> the target that was bound before begin()
        if clear:
            pipeline.set_scissor_test(False)
        ops = ColorOps(clear=(0.0, 0.0, 0.0, 1.0)) if clear else ColorOps(load=LoadOp.LOAD)
        with previous.begin([ops], DepthOps() if clear else None, viewport=(0, 0, w, h)) as drawing:
            programs.use_program(chain.composite)
            self._bind_tex(chain.composite, 'scene', shown_tex, 0)
            self._bind_tex(chain.composite, 'bloom', held.ping_tex[blurred] if glow else shown_tex, 1)
            shown = display if display is not None else tonemapping.Display()
            tonemapping.commit_display(replace(shown, hdr=True))     # the frame the composite reads is HDR
            for tile in tiles:
                region, _full = tile_uniforms(tile, (w, h))
                _half_region, half_bounds = tile_uniforms(
                    scaled_rect(tile, (w, h), (bw, bh)), (bw, bh))
                drawing.set_viewport(*tile)
                self._draw_values(region, half_bounds, strength=self.STRENGTH if glow else 0.0)
                draws.draw_arrays(PrimitiveTopology.TRIANGLE_LIST, 3)

        resources.unbind_vertex_array()
        programs.use_program(0)
        resources.select_texture_unit(0)
        pipeline.apply(before.but(depth=before.depth or DepthState()))

    def _draw_values(self, region: Sequence[float], bounds: Sequence[float],
                     direction: Sequence[float] = (0.0, 0.0), threshold: float = 0.0,
                     strength: float = 0.0) -> None:
        """Give the next draw its record of the block: the tile, the clamp and the pass's own value."""
        block = self._block
        block.set('region', region)
        block.set('bounds', bounds)
        block.set('direction', direction)
        block.set('threshold', threshold)
        block.set('strength', strength)
        block.commit()

    @staticmethod
    def _bind_tex(prog: int, name: str, tex: TextureObject, unit: int) -> None:
        """Bind ``tex`` on ``unit``; the program's sampler ``name`` reads that unit from its link."""
        tex.bind(unit)

    # -- cleanup ----------------------------------------------------------
    def release(self) -> None:
        """Give back every GL object: the targets, the programs and the vertex array.

        The next :meth:`begin` makes them again.
        """
        self._release_targets()
        self._block.release()
        chain, self._chain = self._chain, None
        if chain is None:
            return
        for program in (chain.bright, chain.blur, chain.composite):
            try:
                programs.delete_program(program)
            except Exception:
                log.debug('deleting a bloom program failed', exc_info=True)
        try:
            chain.vao.delete()
        except Exception:
            log.debug('deleting the bloom vertex array failed', exc_info=True)

    def _release_replacing(self) -> None:
        """Give back the target :meth:`replace_scene` copies from; its picture belongs to the pass that made it."""
        held, self._replacing = self._replacing, None
        if held is not None:
            try:
                held[1].delete()
            except Exception:
                log.debug('deleting the corrected scene target failed', exc_info=True)

    def _release_targets(self) -> None:
        """Give the size-dependent objects back, whatever the driver says.

        A delete that fails leaks one name; stopping here would leave the pass
        holding names it has already half-freed, which is worse.
        """
        self.abandon()
        self._release_replacing()
        held, self._targets = self._targets, None
        if held is None:
            return
        for target in (held.scene,) + held.ping:
            try:
                target.delete()
            except Exception:
                pass
        for tex in (held.scene_tex,) + held.ping_tex:
            try:
                tex.delete()
            except Exception:
                pass
        if held.gbuffer is not None:
            held.gbuffer.delete()
        for depth in (held.depth_rb, held.depth_tex):
            if depth is not None:
                try:
                    depth.delete()
                except Exception:
                    pass
