"""The screen-space stage of a device pass: the G-buffer, the corrections read from it, the volumetric fog, the water
and the temporal resolve.

:class:`DeviceScreen` keeps each pass's object and targets, and the frame before, from frame to frame.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from typing import Any, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.passes import (
    glowlights, webgpuglass, webgpurays, webgpurayreflections, webgpurayocclusion, webgputemporal, webgpugbuffer,
        webgpuambientocclusion, webgpureflections,
        webgpuscreenapply, webgpugi, webgpuraygi, webgpuframehistory)
from OpenGLContext.passes import webgpuquality
from OpenGLContext.passes.devicedraw import (Draw, Planned)
from OpenGLContext.passes.devicepipelines import (
    DevicePipelines)
from OpenGLContext.passes.devicestate import FrameState
from OpenGLContext.passes.deviceenvironment import DeviceEnvironment
from OpenGLContext.passes import webgpufog
from OpenGLContext.backends.webgpu.targets import begin_pass
from OpenGLContext.render.device import (
    Device, Frame, Texture,
)
from OpenGLContext.passes import (webgpuwater)
from OpenGLContext.passes.webgpupassstate import PassReads, PassState

log = logging.getLogger(__name__)


class DeviceScreen:
    """The screen-space passes of a pass's frames, kept from frame to frame on one device."""

    def __init__(self, state: FrameState, pacer: webgpuquality.QualityPacer, drawing: DevicePipelines,
                 environment: DeviceEnvironment, scene_rays: Callable[[Device], webgpurays.FrameRays],
                 traced_frame: Callable[[Device, Planned], webgpurayreflections.TracedFrame],
                     rays_settling: Callable[[], bool],
                 pass_state: Callable[..., PassState], pass_reads: Callable[..., PassReads]) -> None:
        self.state = state
        self._quality = pacer
        self._pipelines = drawing
        self._environment = environment
        #: What the pass's traced passes meet, and whether the scene they meet is still being built.
        self._scene_rays = scene_rays
        self._traced_frame = traced_frame
        self._rays_settling = rays_settling
        #: The pass's ``pass_state`` and ``pass_reads``: what the frame is and what its draws read.
        self._pass_state = pass_state
        self._pass_reads = pass_reads
        #: The camera's ``cuts`` as the frame before saw them; None before the first frame.
        self.cuts_seen: Optional[int] = None
        #: Temporal anti-aliasing (``quality.temporalAA``), made when the option is first on, and whether the plan being
        #: made is the frame's own.
        self.temporal: Optional[webgputemporal.WebGPUTemporal] = None
        #: The G-buffer the last frame wrote for the screen-space passes, None where it wrote none.
        self.gbuffer: Optional[webgpugbuffer.GBufferTextures] = None
        #: Ambient occlusion (``occlusion.method``), made when the option is first on, and the frames it has been run
        #: for.
        self.occlusion: Optional[webgpuambientocclusion.WebGPUAmbientOcclusion] = None
        #: Screen-space reflections (``reflections.method``), made when the option is first on, and why this device
        #: cannot trace them.
        self.reflections: Optional[webgpureflections.WebGPUReflections] = None
        #: The reflections of the glass, the G-buffer they read, and what puts a corrected picture back under the glass.
        self.glass_reflections: Optional[webgpureflections.WebGPUReflections] = None
        self.glass_gbuffer: Optional[webgpugbuffer.GBufferTextures] = None
        self.copier: Optional[webgpuglass.Backdrop] = None
        self.reflections_reason: Optional[str] = None
        #: The one draw that applies both where the reflections and the occlusion are on and no bounce light is added
        #: between them.
        self.screen_apply: Optional[webgpuscreenapply.WebGPUScreenApply] = None
        #: Bounce light (``gi.method``), and the frame before, which it and the reflections shade with.
        self.bounce: Optional[webgpugi.WebGPUGI] = None
        self.traced_bounce: Optional[webgpuraygi.WebGPURayGI] = None
        self.frame_history: Optional[webgpuframehistory.WebGPUFrameHistory] = None
        #: Volumetric fog (``fog.enabled``), made when a frame first has it.
        self.fog: Optional[webgpufog.WebGPUFog] = None
        self.screen_frames = 0
        #: Water shaded by ray query (``water.traced``), made when a frame first has some, and whether the frame being
        #: planned shades its water so.
        self.water: Optional[webgpuwater.TracedWater] = None
        #: Why this device writes no G-buffer, or None where it can.
        self.screen_space_reason: Optional[str] = None

    @staticmethod
    def traced_reflections(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their reflections."""
        return (webgpurayreflections.supported(device)
                and renderoptions.option_choice(context, 'reflections.method',
                    renderoptions.Drawing(device=True)) == 'rays')

    @staticmethod
    def traced_occlusion(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their ambient occlusion."""
        return device.ray_queries and renderoptions.option_choice(context, 'occlusion.method',
            renderoptions.Drawing(device=True)) == 'rays'

    @staticmethod
    def traced_gi(context: Any, device: Device) -> bool:
        """Whether the frames of ``context`` on ``device`` trace their bounce light."""
        return webgpurayreflections.supported(device) and renderoptions.option_choice(context, 'gi.method',
            renderoptions.Drawing(device=True)) == 'rays'

    def copier_for(self, device: Device, target: Texture) -> webgpuglass.Backdrop:
        """What writes a corrected picture back over ``target``, made again when its size or format changes."""
        size = (target.width, target.height)
        if self.copier is None or self.copier.size != size or self.copier.format != target.format:
            self.copier = webgpuglass.Backdrop(device, *size, target.format)
        return self.copier

    def encode_glass_reflections(self, context: Any, device: Device, frame: Frame, plan: 'Planned',
        glass: Sequence[Draw], target: Texture,
                                 depth: Texture, reads: PassReads) -> Texture:
        """``target`` with the reflections of the ``glass`` just drawn into it: the pass's reflections over a G-buffer
        of the glass alone.

        The glass is drawn again at the depth it wrote, so what each pane shows of the environment is replaced by what
        its
        reflected ray meets, as an opaque surface's is.
        """
        size = (depth.width, depth.height)
        if self.glass_gbuffer is None or self.glass_gbuffer.size != size:
            self.glass_gbuffer = webgpugbuffer.GBufferTextures(device, size)
        gbuffer = self.glass_gbuffer
        gbuffer.written += 1
        state = self._pass_state(gbuffering=True, weighing=plan.traced_reflections)
        with begin_pass(frame, gbuffer.diffuse_colour, depth, clear=(0.0, 0.0, 0.0, 0.0),
            extra_colors=gbuffer.attachments[1:],
                        depth_read_only=True) as encoder:
            self._pipelines.encode(device, encoder, list(glass), plan.frame_slot, reads, state)
        assert self.frame_history is not None
        if self.glass_reflections is None:
            self.glass_reflections = webgpureflections.WebGPUReflections(device, self.frame_history)
        corrected, _specular = self.glass_reflections.apply(
            frame, target, depth, gbuffer, plan.clip_projection, plan.model_view,
            renderoptions.option_number(context, 'reflections.maxRoughness'), number=self.screen_frames - 1,
            traced_frame=self._traced_frame(device, plan) if plan.traced_reflections else None,
            share=self._quality.number(context, 'reflections.rayShare'), unjittered=plan.projection)
        return corrected

    def screen_space_options(self, context: Any) -> tuple[bool, bool, bool]:
        """Whether the frame being planned applies ``occlusion.method``, ``reflections.method`` and ``gi.method``: the
        option is on and the device can.

        An option the device cannot apply says why once and is drawn as off.
        """
        device = self.state.device
        assert device is not None
        wanted = (renderoptions.option_choice(context, 'occlusion.method') != 'off'
            or self.traced_occlusion(context, device),
                  renderoptions.option_choice(context, 'reflections.method',
                      renderoptions.Drawing(device=True)) != 'off' or self.traced_reflections(context, device),
                  renderoptions.option_choice(context, 'gi.method', renderoptions.Drawing(device=True)) != 'off'
                      or self.traced_gi(context, device))
        reasons = (self.screen_space_reason, self.screen_space_reason or self.reflections_reason,
                   self.screen_space_reason or (self.reflections_reason if self.traced_gi(context, device) else None))
        names = (('ambient-occlusion', 'occlusion.method'), ('screen-space-reflections', 'reflections.method'),
                 ('screen-space-gi', 'gi.method'))
        for on, reason, (key, name) in zip(wanted, reasons, names):
            if on and reason is not None:
                self.state.note(key, '%s is off: %s' % (name, reason))
        if not webgpurayreflections.supported(device) and renderoptions.option_choice(context, 'reflections.method',
            renderoptions.Drawing(device=True)) == 'rays':
            self.state.note('ray-reflections',
                'reflections.method rays is off: %s traces no rays over a table of textures' % (device.description,))
        if renderoptions.option_choice(context, 'gi.method',
            renderoptions.Drawing(device=True)) == 'rays' and not webgpurayreflections.supported(device):
            self.state.note('ray-gi',
                'gi.method rays is off: %s traces no rays over a table of textures' % (device.description,))
        if not device.ray_queries and renderoptions.option_choice(context, 'occlusion.method',
            renderoptions.Drawing(device=True)) == 'rays':
            self.state.note('ray-occlusion', 'occlusion.method rays is off: %s traces no rays' % (device.description,))
        occlusion, reflections, bounce = (on and reason is None for on, reason in zip(wanted, reasons))
        return occlusion, reflections, bounce

    @staticmethod
    def temporal_wanted(context: Any) -> bool:
        """Whether the definition asks for ``quality.temporalAA``."""
        return renderoptions.option_choice(context, 'quality.temporalAA') in ('taa', 'taau')

    def note_camera_cut(self, context: Any, platform: Any) -> None:
        """Give up what the frames before left the screen-space passes and the water when the camera was cut
        (``ViewPlatform.cut``).

        Their histories were drawn from another view; they are made again from this frame.
        """
        if platform is None:
            platform = getattr(context, 'getViewPlatform', lambda: None)()
        cuts = int(getattr(platform, 'cuts', 0))
        seen, self.cuts_seen = self.cuts_seen, cuts
        if seen is None or seen == cuts:
            return
        self.release_screen_space(keep_gbuffer=True)
        if self.water is not None:
            self.water.reset()

    def begin_temporal(self, context: Any, scene: Any, platform: Any, projection: np.ndarray, model_view: np.ndarray,
                       window: tuple[int, int]) -> Optional[tuple[int, int]]:
        """Plan the frame being prepared for the temporal resolve; the size its colour passes draw at, or None for a
        frame drawn without it.

        A frame with pointer events is drawn without it: the pick pass draws the same blocks and its texels are the
        window's.
        """
        device = self.state.device
        assert device is not None
        if self.temporal is None:
            if not self.temporal_wanted(context):
                return None
            self.temporal = webgputemporal.WebGPUTemporal(device, self.state.note)
            self.temporal.readable = self.state.keeps_targets
        if self.state.picking:
            if self.temporal_wanted(context):
                self.state.note('temporal-picks', 'a frame with pointer events is drawn without quality.temporalAA')
            return None
        if platform is None:
            platform = getattr(context, 'getViewPlatform', lambda: None)()
        return self.temporal.begin(context, scene, platform, projection, model_view, window)

    def temporal_bias(self) -> float:
        """The level-of-detail bias the frame's material maps are sampled with: log2 of ``quality.renderScale`` and
        ``quality.textureLodBias``."""
        assert self.temporal is not None
        return float(self.temporal.driver.mip_bias)

    @property
    def gbuffer_textures(self) -> Optional[webgpugbuffer.GBufferTextures]:
        """The G-buffer the last frame wrote, or None where it wrote none."""
        return self.gbuffer

    def gbuffer_for(self, device: Device, size: tuple[int, int]) -> webgpugbuffer.GBufferTextures:
        """The G-buffer's textures for a view ``size`` pixels, made again where it changed."""
        if self.gbuffer is None or self.gbuffer.size != size:
            self.gbuffer = webgpugbuffer.GBufferTextures(device, size)
        return self.gbuffer

    def encode_gbuffer(self, device: Device, frame: Frame, plan: Planned, depth: Texture, maps: Texture, cubes: Texture,
                       prepassed: bool = False) -> webgpugbuffer.GBufferTextures:
        """The G-buffer pass: the opaque lit draws of ``plan`` drawn again into the G-buffer's targets, against
        ``depth`` as the colour passes left it.

        The textures are those of ``depth``'s size, made again where it changed. A pixel no draw writes stays zero,
        which is surface class 0.
        Where the frame was ``prepassed`` its meshes are there already, and the layer nodes' surfaces are added to them.
        """
        gbuffer = self.gbuffer_for(device, (depth.width, depth.height))
        gbuffer.written += 1
        # Testing EQUAL, every surface at the depth the colour passes left writes: in reverse order the last is the one
        # they drew first, which is the one they show.
        draws = [each for each in plan.gbuffer_draws if each.kind == 'node'] if prepassed else plan.gbuffer_draws[::-1]
        if prepassed and not draws:
            return gbuffer
        state = self._pass_state(gbuffering=True, weighing=plan.traced_reflections)
        with begin_pass(frame, gbuffer.diffuse_colour, depth, clear=None if prepassed else (0.0, 0.0, 0.0, 0.0),
                        extra_colors=gbuffer.attachments[1:], depth_read_only=True) as encoder:
            self._pipelines.encode(device, encoder, draws, plan.frame_slot, self._pass_reads(plan, maps, cubes), state,
                backwards=not prepassed)
        return gbuffer

    def encode_screen_space(self, context: Any, device: Device, frame: Frame, plan: Planned, lit: Texture,
        depth: Texture,
                            gbuffer: webgpugbuffer.GBufferTextures) -> Optional[Texture]:
        """The corrections of the screen-space options that are on, recorded over the lit colour ``lit``; the corrected
        colour, or None where none is on.

        The projection is the one the frame was drawn with, the jitter of a frame resolved over time included. A
        correction reads the G-buffer
        and the depth the colour passes left.
        """
        number = self.screen_frames
        self.screen_frames += 1
        occlusion, reflections, bounce = plan.screen_space_options
        if self.frame_history is None:
            self.frame_history = webgpuframehistory.WebGPUFrameHistory(device)
        corrected: Optional[Texture] = None
        probe_specular: Optional[Texture] = None
        probe_diffuse: Optional[Texture] = None
        fused = reflections and occlusion and webgpuscreenapply.FUSE
        reflected: Optional[Texture] = None
        reflected_block = b''
        bounced: Optional[Texture] = None
        max_roughness = renderoptions.option_number(context, 'reflections.maxRoughness') if reflections else 0.0
        if reflections:
            if self.reflections is None:
                self.reflections = webgpureflections.WebGPUReflections(device, self.frame_history)
            reflected_by: Optional[webgpurayreflections.TracedFrame] = None
            if plan.traced_reflections:
                # The hits are lit by the cache the bounce light wrote a frame before, which this frame's is written
                # after them.
                held = (self.traced_bounce.held_cache()
                        if bounce and plan.traced_gi and self.traced_bounce is not None else None)
                reflected_by = self._traced_frame(device, plan)._replace(cache=held)
            reflection_arguments: dict[str, Any] = dict(
                number=number, traced_frame=reflected_by, share=self._quality.number(context, 'reflections.rayShare'),
                unjittered=plan.projection)
            if fused:
                reflected, reflected_block = self.reflections.trace(
                    frame, lit, depth, gbuffer, plan.clip_projection, plan.model_view, max_roughness,
                        **reflection_arguments)
            else:
                corrected, probe_specular = self.reflections.apply(
                    frame, lit, depth, gbuffer, plan.clip_projection, plan.model_view, max_roughness,
                        **reflection_arguments)
        elif self.reflections is not None:
            self.reflections.release()
            self.reflections = None
        if bounce and plan.traced_gi:
            if self.traced_bounce is None:
                self.traced_bounce = webgpuraygi.WebGPURayGI(device, self.frame_history)
            self._scene_rays(device)
            source = corrected if corrected is not None else lit
            bounced = self.traced_bounce.trace(
                frame, source, depth, gbuffer, plan.clip_projection, plan.model_view,
                plan.projection, self._traced_frame(device, plan), not self._rays_settling(),
                renderoptions.option_integer(context, 'gi.rays'),
                renderoptions.option_number(context, 'gi.range'),
                renderoptions.option_number(context, 'gi.intensity'), number,
                cell=renderoptions.option_number(context, 'gi.cell'),
                lamps=glowlights.lamp_threshold(context), reference=renderoptions.option_integer(context,
                    'gi.reference'),
                far=renderoptions.option_number(context, 'gi.far'))
            if not fused:
                corrected, probe_diffuse, probe_specular = self.traced_bounce.correct(
                    frame, source, depth, gbuffer, plan.clip_projection, bounced, number,
                        ambient_specular=probe_specular)
        elif self.traced_bounce is not None:
            self.traced_bounce.release()
            self.traced_bounce = None
        if bounce and not plan.traced_gi:
            if self.bounce is None:
                self.bounce = webgpugi.WebGPUGI(device, self.frame_history)
            source = corrected if corrected is not None else lit
            # The clip projection is jittered under temporalAA, so what says the view is as it was is the one without.
            seen = (np.asarray(plan.projection).tobytes() + np.asarray(plan.model_view).tobytes()
                    + plan.view_lights.rows.tobytes())
            bounced = self.bounce.trace(frame, source, depth, gbuffer, plan.clip_projection, plan.model_view,
                webgpugi.DEFAULT_RADIUS, number, seen=seen)
            if not fused:
                corrected, probe_diffuse, probe_specular = self.bounce.correct(
                    frame, source, depth, gbuffer, plan.clip_projection, bounced, webgpugi.DEFAULT_RADIUS, number,
                        ambient_specular=probe_specular)
        elif self.bounce is not None:
            self.bounce.release()
            self.bounce = None
        if occlusion:
            if self.occlusion is None:
                self.occlusion = webgpuambientocclusion.WebGPUAmbientOcclusion(device)
            radius = renderoptions.option_number(context, 'occlusion.radius')
            traced = (webgpurayocclusion.TracedOcclusion(self._scene_rays(device), plan.model_view, plan.projection)
                      if plan.traced_occlusion else None)
            share = self._quality.number(context, 'occlusion.rayShare')
            found: Optional[Texture] = None
            if fused:
                assert reflected is not None
                found = self.occlusion.search(frame, depth, gbuffer, plan.clip_projection, radius, number, traced,
                    share)
                fused = webgpuscreenapply.can_fuse(reflected, found, *(() if bounced is None else (bounced,)))
                if not fused:
                    assert self.reflections is not None
                    corrected, probe_specular = self.reflections.correct(frame, lit, depth, gbuffer, reflected,
                        reflected_block)
                    held_by = self.traced_bounce if plan.traced_gi else self.bounce
                    if bounced is not None and held_by is not None:
                        corrected, probe_diffuse, probe_specular = held_by.correct(
                            frame, corrected, depth, gbuffer, plan.clip_projection, bounced, number=number,
                                ambient_specular=probe_specular)
            if fused:
                assert found is not None and reflected is not None
                if self.screen_apply is None:
                    self.screen_apply = webgpuscreenapply.WebGPUScreenApply(device)
                corrected = self.screen_apply.apply(frame, lit, depth, gbuffer, plan.clip_projection, max_roughness,
                                                     plan.traced_reflections, 1.0, reflected, found, bounced,
                                                         plan.traced_gi)
            elif found is not None:
                corrected = self.occlusion.correct(frame, corrected if corrected is not None else lit, depth, gbuffer,
                    plan.clip_projection,
                                                    found, radius, 1.0, number, ambient_specular=probe_specular,
                                                        ambient_diffuse=probe_diffuse)
            else:
                corrected = self.occlusion.apply(frame, corrected if corrected is not None else lit, depth, gbuffer,
                    plan.clip_projection,
                                                  radius, 1.0, number, ambient_specular=probe_specular,
                                                      ambient_diffuse=probe_diffuse,
                                                  traced=traced, share=share)
        elif self.occlusion is not None:
            self.occlusion.release()
            self.occlusion = None
        if not fused and self.screen_apply is not None:
            self.screen_apply.release()
            self.screen_apply = None
        return corrected

    def encode_fog(self, device: Device, frame: Frame, plan: Planned, lit: Texture, depth: Texture, maps: Texture,
        cubes: Texture) -> Texture:
        """The volumetric fog of the frame recorded over the lit colour ``lit``: the colour with the medium's light and
        transmittance applied.

        A light's visibility in the grid is traced where the frame traces its shadows and read from the shadow maps
        where it does not.
        """
        assert plan.fog is not None
        if self.fog is None:
            self.fog = webgpufog.WebGPUFog(device)
        rays = self._scene_rays(device) if self.state.traced else None
        _irradiance, prefilter, _table, sampler = self._environment.environment_probe(device, self._environment.lit_by)
        source = (webgpufog.FogSource(rays=rays, settling=self._rays_settling(), environment=(prefilter, sampler))
            if rays is not None
                  else webgpufog.FogSource(shadows=(plan.shadow_block, maps, cubes), environment=(prefilter, sampler)))
        return self.fog.apply(frame, lit, depth, plan.fog, source)

    def encode_water(self, device: Device, frame: Frame, plan: Planned, target: Texture, depth: Texture,
        mask: Optional[Texture] = None,
                     surface: Optional[Texture] = None,
                         options: webgpuwater.WaterOptions = webgpuwater.DEFAULT_OPTIONS) -> None:
        """Record the water of ``plan`` over ``target``, the lit opaque colour of the frame, when it has some; ``mask``
        is the frame's shadow mask.

        ``surface`` is the G-buffer's surface attachment of a frame with screen-space passes, which the sheet marks
        surface class 0 where it covers the bed,
        and ``options`` what the definition asks of the reflection rays
        (:func:`~OpenGLContext.passes.webgpuwater.options_of`).
        """
        if not plan.water_draws:
            if self.water is not None:
                self.water.reset()
            return
        if self.water is None:
            self.water = webgpuwater.TracedWater(device)
        self.water.run(frame, target, depth, [webgpuwater.sheet_of(each) for each in plan.water_draws],
            self._traced_frame(device, plan),
                        plan.model_view, plan.clip_projection, mask, surface, options)

    def release_screen_space(self, keep_gbuffer: bool = False) -> None:
        """Give back what the screen-space options hold: the passes' targets, the frame before and, unless
        ``keep_gbuffer``, the G-buffer, which a frame with the options off does not use."""
        if not keep_gbuffer:
            self.gbuffer = None
        self.glass_gbuffer = None
        for name in ('occlusion', 'reflections', 'glass_reflections', 'screen_apply', 'bounce', 'traced_bounce',
                     'frame_history'):
            held = getattr(self, name)
            setattr(self, name, None)
            if held is not None:
                held.release()

    def remember_frame(self, frame: Frame, plan: Planned, shown: Optional[Texture],
        unfogged: Optional[Texture] = None) -> None:
        """Keep the finished colour of the frame, ``shown`` being the HDR image before the bloom composite, for the
        passes of the next that read it.

        A frame with a medium keeps ``unfogged``, the lit colour the medium was applied to, in the place of ``shown``:
        what the reflections and the bounce
        light read from the frame before is then fogged once, by the distance of the pixel they are drawn at.  It is the
        frame as it was drawn, at the
        render size and with the jitter of the temporal resolve, which its camera has.
        """
        if self.water is not None and plan.water_draws and shown is not None:
            self.water.remember(frame, shown, np.asarray(plan.model_view,
                dtype=np.float64) @ np.asarray(plan.projection, dtype=np.float64))
        if self.frame_history is not None and (plan.screen_space_options[1]
            or plan.screen_space_options[2]) and shown is not None:
            if plan.traced_gi and self._rays_settling():
                # A frame drawn while the ray scene is built was shadowed by part of it, and the rays of the next gather
                # its colour.
                self.frame_history.reset()
                return
            kept, projection = (shown, plan.projection) if unfogged is None else (unfogged, plan.clip_projection)
            self.frame_history.remember(frame, kept, np.asarray(plan.model_view,
                dtype=np.float64) @ np.asarray(projection, dtype=np.float64))

    def fit(self, device: Device) -> None:
        """Note why ``device`` cannot apply the screen-space options, where it cannot."""
        self.screen_space_reason = webgpugbuffer.unsupported_reason(device)
        self.reflections_reason = webgpureflections.unsupported_reason(device)

    def converging(self) -> int:
        """The frames the screen-space passes and the temporal resolve need to settle, 0 when they have."""
        wanted = self.temporal.converging() if self.temporal is not None else 0
        for held in (self.occlusion, self.reflections, self.glass_reflections, self.traced_bounce, self.bounce):
            if held is not None:
                wanted = max(wanted, held.converging)
        return wanted

    def restart(self) -> None:
        """Drop what is accumulated from the frames before; a frame shown in a window keeps the history of the temporal
        resolve."""
        self.release_screen_space(keep_gbuffer=True)
        for held in (self.fog, self.water):
            if held is not None:
                held.restart()
        if self.temporal is not None:
            shown = not (self.state.context.windowsystem.offscreen or webgpuquality.read_back(self.state.context))
            self.temporal.restart(keep_history=shown)
        self.screen_frames = 0

    def debug_textures(self, add: Callable[[str, dict[str, Texture]], None], found: dict[str, Texture]) -> None:
        """Give ``add`` the textures of each screen-space pass held, and put the reflection pyramid's in ``found`` by
        the same names."""
        device = self.state.device
        if self.gbuffer is not None:
            add('gbuffer.', self.gbuffer.debug_textures())
        if device is not None and webgpureflections.has_pair(device):
            add('hiz.', webgpureflections.hiz_of(device).debug_textures())
        for prefix, held in (('reflections.', self.reflections), ('occlusion.', self.occlusion),
            ('screen-apply.', self.screen_apply),
                             ('gi.', self.bounce), ('ray-gi.', self.traced_bounce), ('fog.', self.fog)):
            if held is not None:
                add(prefix, held.debug_textures())
        if self.temporal is not None:
            add('temporal.', {name: texture for name, texture in self.temporal.debug_textures().items()
                if name == 'history'})
