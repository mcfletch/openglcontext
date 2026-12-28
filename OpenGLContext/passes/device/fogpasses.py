"""Volumetric fog and light shafts on a device with compute shaders: the grid of cells, its passes and what the frame
gives them.

:class:`DeviceFog` keeps the froxel grid of :mod:`OpenGLContext.passes.fogvolume` as storage buffers and records, for a
frame, the passes of ``shaders/slang/fog_columns.slang``, ``fog_inject.slang``, ``fog_integrate.slang`` and
``fog_apply.slang``: the depth of the nearest surface in each column of the view is read, the cells in front of it are
lit by the frame's lights and blended with the cells of the frame before, integrated along each column of the view, and
composited over the lit colour.  A frame with halo lights draws their scattering first, at one pixel of each
:data:`HALO_SCALE` by :data:`HALO_SCALE` block, and the composite takes it from the blocks about each pixel whose rays
end on that pixel's surface.  A light's visibility in a cell is a ray from it into the frame's ray scene where the frame
traces its shadows (:class:`~OpenGLContext.passes.device.rayrecords.FrameRays`), and a read of its shadow map where it
does not.

:func:`plan_for` is the pass's side: whether a frame is fogged and with what.  A frame that is fogged volumetrically
leaves the Fog's fade by distance out of its draws (:data:`NO_FOG`).
"""
from __future__ import annotations

import logging
from typing import Any, NamedTuple, Optional

import numpy as np
from vrml.x3d import binding

from OpenGLContext import renderoptions
from OpenGLContext.passes import atmosphere, fogvolume
from OpenGLContext.passes.fogvolume import FogGrid, FogPlan
from OpenGLContext.passes.device.rayrecords import FrameRays, alpha_layout
from OpenGLContext.passes.device.rayshadows import BIAS, REACH
from OpenGLContext.passes.device.shadowlayers import SHADOWS_BYTES
from OpenGLContext.passes.device.fullscreenpass import COLOUR, DEPTH, ScreenPass
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, BufferUsage, ComputePipelineDescription, Device,
    Frame, GpuTimer, Pipeline, Sampler, SamplerBinding, ShaderStages, Texture, TextureBinding, TextureFormat,
    TextureUsage,
)
from OpenGLContext.render.rays import AccelerationBinding
from OpenGLContext.scenegraph import fog as fognode

log = logging.getLogger(__name__)

__all__ = ['HALO_SCALE', 'NO_FOG', 'FogSource', 'DeviceFog', 'plan_for', 'sky_for', 'supported', 'unsupported_reason']

#: The fog the draws of a frame with volumetric fog are given: none.
NO_FOG = (fognode.FOG_NONE, 0.0, (0.0, 0.0, 0.0))

_COMPUTE = ShaderStages.COMPUTE
#: The inject pass's own group: the block, the cells of the frame before and the cells it writes.
_CELLS = (BindingLayout(0, BindingKind.UNIFORM, _COMPUTE), BindingLayout(1, BindingKind.STORAGE, _COMPUTE),
          BindingLayout(2, BindingKind.STORAGE_READ_WRITE, _COMPUTE))
#: What its cells are lit through where visibility is a ray, and where it is a shadow map: the ray scene; the
#: ``Shadows`` block, the depth array, the sampler and the cubes.
_RAY_GROUP = (BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, _COMPUTE), *alpha_layout(1, _COMPUTE))
_MAP_GROUP = (BindingLayout(0, BindingKind.UNIFORM, _COMPUTE),
              BindingLayout(1, BindingKind.DEPTH_TEXTURE_ARRAY, _COMPUTE),
              BindingLayout(2, BindingKind.COMPARISON_SAMPLER, _COMPUTE),
              BindingLayout(3, BindingKind.DEPTH_CUBE_ARRAY, _COMPUTE))
#: The depths of the nearest surfaces of the columns, which the inject pass limits its cells by.
_SURFACE_GROUP = (BindingLayout(0, BindingKind.STORAGE, _COMPUTE),)
#: The columns pass's group: the block, the frame's depth and the depths it writes, a float a column.
_COLUMNS = (BindingLayout(0, BindingKind.UNIFORM, _COMPUTE), BindingLayout(1, BindingKind.DEPTH_TEXTURE, _COMPUTE),
            BindingLayout(2, BindingKind.STORAGE_READ_WRITE, _COMPUTE))
#: The apply pass's group 2: the integrated cells and the cells of the frame, the environment the haze is read from and
#: its sampler, and the halo lights' scattering.
_APPLY_GROUP = (BindingLayout(0, BindingKind.STORAGE, ShaderStages.FRAGMENT),
                BindingLayout(1, BindingKind.STORAGE, ShaderStages.FRAGMENT),
                BindingLayout(2, BindingKind.TEXTURE_CUBE_ARRAY, ShaderStages.FRAGMENT),
                BindingLayout(3, BindingKind.SAMPLER, ShaderStages.FRAGMENT),
                BindingLayout(4, BindingKind.TEXTURE, ShaderStages.FRAGMENT))
#: The pixels across and down the block of the frame each texel of the halo lights' target stands for.  The scattering
#: of a lamp changes slowly across a surface, and the composite takes a texel only where its ray ends on the pixel's own
#: surface.
HALO_SCALE = 2
#: The bytes of a cell: four floats.
_CELL_BYTES = 16
_GROUP = 8
_USAGE = TextureUsage.RENDER | TextureUsage.SAMPLED | TextureUsage.COPY_SRC
_FORMAT = TextureFormat.RGBA16_FLOAT


class FogSource(NamedTuple):
    """What the visibility of a light in the grid is read from: the frame's ray scene, or its shadow maps (the
    ``Shadows`` block, the depth array and the cubes).

    ``settling`` says the ray scene is still being built, so that what its rays meet is incomplete and the cells it
    lights are not kept for the frames after it.  ``environment`` is what
    :class:`~OpenGLContext.passes.atmosphere.SkyLight` describes.
    """

    rays: Optional[FrameRays] = None
    shadows: Optional[tuple[bytes, Texture, Texture]] = None
    settling: bool = False
    #: The frame's prefiltered environment cubes and their sampler, which the haze beyond the grid is read from.
    environment: Optional[tuple[Texture, Sampler]] = None


def unsupported_reason(device: Device) -> Optional[str]:
    """Why ``device`` cannot fog volumetrically, or None where it can: the passes are SPIR-V compute and fragment
    shaders.
    """
    if device.shader_language != 'spirv':
        return 'its shaders are %s and the fog is written in SPIR-V' % (device.shader_language,)
    return None


def supported(device: Device) -> bool:
    """Whether ``device`` runs the fog passes."""
    return unsupported_reason(device) is None


def sky_for(probe: Optional[Any], walked: Any) -> atmosphere.SkyLight:
    """The sky the haze is read from in a frame lit by ``probe``: its environment where it is not the studio, drawn at
    the bound HDRBackground's exposure.

    A frame with no probe, or the built-in studio, has no sky of its own and the haze takes the medium's own colour.
    """
    if probe is None or probe.studio:
        return atmosphere.NO_SKY
    path = binding.current_path([p for _n, p in walked.backgrounds])
    drawn = getattr(path[-1], 'exposure', 1.0) if path is not None and hasattr(path[-1], 'setImage') else 1.0
    return atmosphere.sky_of(True, float(drawn), min(atmosphere.HAZE_LOD, probe.max_lod))


def plan_for(context: Any, device: Device, walked: Any, rows: np.ndarray, headlight: bool, casting: int,
             exposure: float, model_view: np.ndarray, projection: np.ndarray, drawn: np.ndarray,
             more: Optional[np.ndarray] = None,
             sky: atmosphere.SkyLight = atmosphere.NO_SKY, rays: bool = False,
             halos: Optional[int] = None) -> Optional[FogPlan]:
    """The fog of the frame being planned, or None where it has none: the option is off, the device cannot run it or no
    Fog is bound.

    ``walked`` is the walk of the scene, ``rows`` the frame's lamps in the light buffer (``headlight`` whether the last
    is the headlight), ``more`` the rows that follow them there (the emissive shapes') and ``casting`` a bit for each
    lamp that has a ray of its own. ``model_view`` and ``projection`` are the camera's, with no jitter, and ``drawn``
    the projection the frame is drawn with. ``sky`` is the environment the haze beyond the grid is read from
    (:func:`sky_for`) and ``rays`` whether the frame traces its shadows. ``halos`` is how many lamps have a halo of
    their own, None for what ``fog.haloLights`` says.
    """
    if not renderoptions.option_flag(context, 'fog.enabled'):
        return None
    path = binding.current_path([p for _n, p in walked.fogs])
    if path is None or not hasattr(path[-1], 'volumetricMedium'):
        return None
    medium = path[-1].volumetricMedium(path.transformMatrix())
    if medium is None:
        return None
    density = max(renderoptions.option_number(context, 'fog.density'), 0.0)
    if density <= 0.0:
        return None
    if halos is None:
        halos = renderoptions.option_integer(context, 'fog.haloLights')
    return FogPlan(medium, fogvolume.grid_of(context), density,
                   fogvolume.halo_split(fogvolume.fog_lights(rows, headlight, casting, more), casting, rays, halos),
                   exposure, np.asarray(model_view, dtype=np.float64),
                   np.asarray(projection, dtype=np.float64), np.asarray(drawn, dtype=np.float64), sky)


class DeviceFog:
    """The grid of one view's fog and the passes that fill and apply it, recorded into the frame being encoded."""

    def __init__(self, device: Device) -> None:
        self._device = device
        self._grid: Optional[FogGrid] = None
        self._cells: Optional[tuple[Buffer, Buffer]] = None
        self._integrated: Optional[Buffer] = None
        #: The depth of the nearest surface of each column of the grid.
        self._surfaces: Optional[Buffer] = None
        self._params = device.create_buffer(BufferUsage.UNIFORM, fogvolume.PARAMS_BYTES)
        self._shadows = device.create_buffer(BufferUsage.UNIFORM, SHADOWS_BYTES)
        self._sampler: Optional[Sampler] = None
        self._inject: dict[bool, Pipeline] = {}
        self._integrate: Optional[Pipeline] = None
        self._columns: Optional[Pipeline] = None
        self._compose = ScreenPass(device, 'fog_apply', 'apply_fragment', (_FORMAT,), (COLOUR, DEPTH),
                                   fogvolume.APPLY_BYTES, further=_APPLY_GROUP)
        self._halo_pass = ScreenPass(device, 'fog_apply', 'halo_fragment', (_FORMAT,), (COLOUR, DEPTH),
                                     fogvolume.APPLY_BYTES)
        self._halos: Optional[Texture] = None
        self._no_halos: Optional[Texture] = None
        self._groups: dict[tuple[Any, ...], BindGroup] = {}
        self._corrected: Optional[Texture] = None
        self._blank: Optional[tuple[Texture, Sampler]] = None
        #: The camera of the frame before, row-vector model-view times projection, where its cells are still the grid's.
        self._previous: Optional[np.ndarray] = None
        #: Whether the cells of the frame before were lit with a complete ray scene, so that the frame after may blend
        #: into them.
        self._kept = False
        self._frames = 0
        self._ping = 0
        self._timer: Optional[GpuTimer] = None
        self._measure = False

    @property
    def milliseconds(self) -> Optional[float]:
        """The GPU time of the newest frame's fog passes, once :meth:`measure` has been asked for and a frame has been
        read.
        """
        return None if self._timer is None else self._timer.milliseconds

    def measure(self) -> None:
        """Time the passes with the device's timestamp queries, where it has them: read as :attr:`milliseconds`."""
        self._measure = True
        if self._timer is None:
            self._timer = self._device.create_timer()

    # -- what is kept ------------------------------------------------------
    def _fit(self, grid: FogGrid, size: tuple[int, int]) -> Texture:
        device = self._device
        if grid != self._grid:
            self._grid = grid
            self._cells = (device.create_buffer(BufferUsage.STORAGE, grid.cells * _CELL_BYTES),
                           device.create_buffer(BufferUsage.STORAGE, grid.cells * _CELL_BYTES))
            self._integrated = device.create_buffer(BufferUsage.STORAGE, grid.cells * _CELL_BYTES)
            self._surfaces = device.create_buffer(BufferUsage.STORAGE, grid.columns * grid.rows * 4)
            self._groups.clear()
            self._previous = None
            self._kept = False
        if self._corrected is None or (self._corrected.width, self._corrected.height) != size:
            self._corrected = device.create_texture(*size, _FORMAT, _USAGE)
            self._halos = device.create_texture(-(-size[0] // HALO_SCALE), -(-size[1] // HALO_SCALE), _FORMAT, _USAGE)
            self._compose.release()
            self._halo_pass.release()
            self._groups.clear()
        return self._corrected

    def _halo_target(self, plan: FogPlan) -> Texture:
        """The texture of the halo lights' scattering the composite reads: the frame's where it has halo lights, a texel
        it does not read where it has none.
        """
        if len(plan.lights.halos):
            assert self._halos is not None
            return self._halos
        if self._no_halos is None:
            self._no_halos = self._device.create_texture(1, 1, _FORMAT, _USAGE)
        return self._no_halos

    def _pipeline(self, traced: bool) -> Pipeline:
        found = self._inject.get(traced)
        if found is None:
            found = self._inject[traced] = self._device.create_compute_pipeline(ComputePipelineDescription(
                slang.module_program(self._device, 'fog_inject', compute='inject_cells', defines={'RAYS': int(traced)}),
                (_CELLS, _RAY_GROUP if traced else _MAP_GROUP, _SURFACE_GROUP)))
        return found

    def _integrator(self) -> Pipeline:
        if self._integrate is None:
            self._integrate = self._device.create_compute_pipeline(ComputePipelineDescription(
                slang.module_program(self._device, 'fog_integrate', compute='integrate_columns'), (_CELLS,)))
        return self._integrate

    def _column_reader(self) -> Pipeline:
        if self._columns is None:
            self._columns = self._device.create_compute_pipeline(ComputePipelineDescription(
                slang.module_program(self._device, 'fog_columns', compute='column_depths'), (_COLUMNS,)))
        return self._columns

    def _visibility_group(self, source: FogSource) -> BindGroup:
        """The bind group of what a cell's light is seen through: the ray scene, or the shadow block with its maps and
        cubes.
        """
        if source.rays is not None:
            rays = source.rays
            return self._group(('rays', rays.serial), lambda: self._device.create_bind_group(
                self._pipeline(True), 1, [AccelerationBinding(0, rays.scene), *rays.alpha_bindings(1)]))
        if source.shadows is None:
            raise ValueError('fog with no rays reads shadow maps')
        block, maps, cubes = source.shadows
        self._shadows.write(block)
        if self._sampler is None:
            self._sampler = self._device.create_sampler(filter='linear', wrap='clamp', compare='less-equal')
        sampler = self._sampler
        return self._group(('maps', maps, cubes), lambda: self._device.create_bind_group(
            self._pipeline(False), 1, [BufferBinding(0, self._shadows, size=SHADOWS_BYTES), TextureBinding(1, maps),
                                       SamplerBinding(2, sampler), TextureBinding(3, cubes)]))

    def _stand_in(self) -> tuple[Texture, Sampler]:
        """A one-texel cube and a sampler, for a frame with no environment: the shader reads them only where the plan
        has a sky.
        """
        if self._blank is None:
            from OpenGLContext.passes.device import environmentprobe  # noqa: PLC0415 kept with its use

            self._blank = (environmentprobe.dummy_probe_textures(self._device)[0],
                           self._device.create_sampler(filter='linear', wrap='clamp'))
        return self._blank

    def _group(self, key: tuple[Any, ...], make: Any) -> BindGroup:
        found = self._groups.get(key)
        if found is None:
            if len(self._groups) > 64:
                self._groups.clear()
            found = self._groups[key] = make()
        return found

    # -- the frame ---------------------------------------------------------
    def apply(self, frame: Frame, scene: Texture, depth: Texture, plan: FogPlan, source: FogSource) -> Texture:
        """Record the passes; ``scene`` as the medium leaves it, valid until the next call.

        ``depth`` is the frame's depth and ``source`` what the lights' visibility is read from.
        """
        corrected = self._fit(plan.grid, (scene.width, scene.height))
        assert self._integrated is not None and self._cells is not None and self._surfaces is not None
        traced = source.rays is not None
        written, before = self._cells[self._ping], self._cells[1 - self._ping]
        camera = np.asarray(plan.model_view, dtype=np.float64) @ np.asarray(plan.projection, dtype=np.float64)
        history = self._previous if self._kept else None
        weight = 1.0 if history is None else (0.0 if source.settling else fogvolume.HISTORY_WEIGHT)
        timer = self._timer
        stamped = False
        if timer is not None:
            timer.poll()
            stamped = timer.idle
        if timer is not None and stamped:
            frame.stamp(timer, 0)
        self._params.write(fogvolume.params_block(
            plan, history, self._frames, (BIAS, REACH), weight))
        further = self._visibility_group(source)
        grid = plan.grid
        groups = ((grid.columns + _GROUP - 1) // _GROUP, (grid.rows + _GROUP - 1) // _GROUP)
        inject_cells = self._group(('inject', traced, self._ping),
                                   lambda: self._device.create_bind_group(self._pipeline(traced), 0, [
            BufferBinding(0, self._params, size=fogvolume.PARAMS_BYTES), BufferBinding(1, before),
            BufferBinding(2, written)]))
        nearest = self._surfaces
        surfaces = self._group(
            ('surfaces', traced),
            lambda: self._device.create_bind_group(self._pipeline(traced), 2, [BufferBinding(0, nearest)]),
        )
        columns = self._group(('columns', depth), lambda: self._device.create_bind_group(self._column_reader(), 0, [
            BufferBinding(0, self._params, size=fogvolume.PARAMS_BYTES), TextureBinding(1, depth),
            BufferBinding(2, nearest)]))
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(self._column_reader())
            encoder.set_bind_group(0, columns)
            encoder.dispatch(groups[0], groups[1], 1)
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(self._pipeline(traced))
            encoder.set_bind_group(0, inject_cells)
            encoder.set_bind_group(1, further)
            encoder.set_bind_group(2, surfaces)
            encoder.dispatch(grid.slices, groups[0], groups[1])
        integrated = self._integrated
        integrate_cells = self._group(('integrate', self._ping),
                                      lambda: self._device.create_bind_group(self._integrator(), 0, [
            BufferBinding(0, self._params, size=fogvolume.PARAMS_BYTES), BufferBinding(1, written),
            BufferBinding(2, integrated)]))
        with frame.compute_pass() as encoder:
            encoder.set_pipeline(self._integrator())
            encoder.set_bind_group(0, integrate_cells)
            encoder.dispatch(groups[0], groups[1], 1)
        environment = source.environment or self._stand_in()
        block = fogvolume.apply_block(plan, (scene.width, scene.height), HALO_SCALE)
        halos = self._halo_target(plan)
        if len(plan.lights.halos):
            self._halo_pass.run(frame, (halos,), block, (scene, depth), clear=(0.0,) * 4)
        composed = self._group(('compose', self._ping, environment[0], environment[1], halos),
                               lambda: self._compose.group([
            BufferBinding(0, integrated), BufferBinding(1, written), TextureBinding(2, environment[0]),
            SamplerBinding(3, environment[1]),
            TextureBinding(4, halos)]))
        self._compose.run(frame, (corrected,), block, (scene, depth), further=composed)
        if timer is not None and stamped:
            frame.stamp(timer, 1)
            frame.resolve(timer)
        self._previous = camera
        self._kept = not source.settling
        self._frames += 1
        self._ping = 1 - self._ping
        return corrected

    def debug_textures(self) -> dict[str, Texture]:
        """The colour with the medium applied, as ``corrected``, for :mod:`~OpenGLContext.passes.device.debugtargets`.
        """
        return {} if self._corrected is None else {'corrected': self._corrected}

    def restart(self) -> None:
        """Have the next frame take nothing from the frames before, as the first frame does."""
        self._frames = self._ping = 0
        self._kept = False

    def release(self) -> None:
        """Give back the grid and the output; the next call makes them again, with no frame before."""
        self._compose.release()
        self._halo_pass.release()
        self._groups.clear()
        self._grid = None
        self._cells = self._integrated = self._surfaces = self._corrected = self._previous = self._halos = None
        self._frames = self._ping = 0
        self._kept = False
