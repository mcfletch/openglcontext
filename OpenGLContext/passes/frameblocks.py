"""Writing the frame's shared uniform blocks: fog, clip planes and the pass flags.

Each function writes every member of its block into the current context's shared
state and commits it, so a program that declares the block reads the values
whoever wrote them last.  ``before`` is called ahead of a change to the buffer, for
a caller that holds draws made with the old values (the shader program's draw queue).
There is no cache of the last value: a block shared by several writers holds what
the last of them wrote, and the commit compares against the buffer.
"""
from __future__ import annotations

import contextlib
from collections.abc import Iterator, Sequence
from typing import Any, Callable, Optional

import numpy as np

from OpenGLContext.passes.lightchoice import GROUP_SHIFT
from OpenGLContext.render import blocks, uniforms

__all__ = [
    'SharedLights', 'commit_clip_planes', 'commit_fog', 'commit_oit', 'commit_view_route',
    'restore_lights', 'set_clusters', 'set_light', 'set_lights_off', 'set_no_clusters',
    'set_num_lights', 'set_scene_ambient',
    'snapshot_lights', 'writing_lights',
]

Before = Optional[Callable[[], None]]

#: Distinct clip plane sets the clip block keeps at once: draws that alternate between clipped and
#: unclipped, or between two sets of planes, bind a record each frame and write none.
_CLIP_RECORDS = 8


def commit_fog(mode: int, density: float, colour: Sequence[float], before: Before = None) -> None:
    """Set the frame's fog: ``mode`` is one of :mod:`OpenGLContext.scenegraph.fog`'s codes."""
    state = uniforms.shared_blocks().state(blocks.FOG)
    state.set('fogMode', int(mode))
    state.set('fogDensity', float(density))
    state.set('fogColor', np.asarray(tuple(colour)[:3], np.float32))
    state.commit(before)


def commit_clip_planes(planes: Any, before: Before = None) -> int:
    """Clip the draws that follow by ``planes``, ``(n, 4)``; the number of them that clip.

    At most :data:`~OpenGLContext.render.blocks.MAX_CLIP_PLANES` are taken.  The planes are in
    the frame the caller draws in; none leaves a draw unclipped.
    """
    found = np.asarray(planes, np.float32).reshape(-1, 4)[:blocks.MAX_CLIP_PLANES]
    count = len(found)
    state = uniforms.shared_blocks().state(blocks.CLIP, _CLIP_RECORDS)
    state.set('clipPlaneCount', count)
    padded = np.zeros((blocks.MAX_CLIP_PLANES, 4), np.float32)
    padded[:count] = found
    state.set('clipPlanes', padded)
    state.commit(before)
    return count


def commit_oit(enabled: bool, before: Before = None) -> None:
    """Have the programs write the order-independent transparency targets' values, or stop."""
    state = uniforms.shared_blocks().state(blocks.PASS)
    state.set('oitPass', int(bool(enabled)))
    state.commit(before)


def commit_view_route(mask: int, strategy: str, before: Before = None) -> None:
    """Say which views the shared draws that follow reach: ``mask`` is a bit mask of view indices.

    The ``'vertex'`` strategy reads the views as a count and a list, which
    :func:`OpenGLContext.multiview.strategy.view_list` makes of the mask; any other reads the mask.
    """
    state = uniforms.shared_blocks().state(blocks.ROUTE)
    if strategy == 'vertex':
        from OpenGLContext.multiview.strategy import view_list  # noqa: PLC0415 multiview imports the passes
        count, indices = view_list(int(mask))
        state.set('viewCount', count)
        state.set('viewList', np.asarray(indices, np.int32))
    else:
        state.set('viewMask', int(mask))
    state.commit(before)


# -- lights ---------------------------------------------------------------------------------------

#: The shaders' code for each kind of light.
LIGHT_TYPES = {'off': 0, 'directional': 1, 'point': 2, 'spot': 3}


def _lights() -> uniforms.BlockState:
    return uniforms.shared_blocks().state(blocks.LIGHTS)


def set_light(
    index: int, light_type: str = 'directional', color: Sequence[float] = (1.0, 1.0, 1.0),
    position: Sequence[float] = (0.0, 0.0, 1.0, 0.0),
    direction: Sequence[float] = (0.0, 0.0, -1.0),
    attenuation: Sequence[float] = (1.0, 0.0, 0.0), intensity: float = 1.0,
    beam_width: float = 1.57, cutoff_angle: float = 0.785, light_range: float = 0.0,
    light_radius: float = 0.0, attenuation_floor: float = 1.0, ambient_intensity: float = 0.0,
    facing: bool = False, before: Before = None,
) -> None:
    """Write light slot ``index`` into the ``LightBlock`` and commit it.

    ``light_type`` is ``'off'``, ``'directional'``, ``'point'`` or ``'spot'``.  A ``facing``
    spot light falls off with the cosine of the angle from its direction, as a glowing panel's
    light does, in place of the cone's ramp.  A slot past
    :data:`~OpenGLContext.render.blocks.MAX_LIGHTS` is left alone.  Inside :func:`writing_lights`
    the slot is written to the values and not committed.
    """
    if index >= blocks.MAX_LIGHTS:
        return
    state = _lights()
    state.set('lightType[%d]' % index, LIGHT_TYPES.get(light_type, 0))
    state.set('lightColor[%d]' % index, color)
    state.set('lightPosition[%d]' % index, position)
    state.set('lightDirection[%d]' % index, direction)
    state.set('lightAttenuation[%d]' % index, attenuation)
    state.set('lightAttenuationFloor[%d]' % index, float(attenuation_floor))
    state.set('lightRange[%d]' % index, float(light_range))
    state.set('lightRadius[%d]' % index, float(light_radius))
    state.set('lightBeamWidth[%d]' % index, float(beam_width))
    state.set('lightCutOffAngle[%d]' % index, float(cutoff_angle))
    state.set('lightIntensity[%d]' % index, float(intensity))
    state.set('lightAmbientIntensity[%d]' % index, float(ambient_intensity))
    state.set('lightFacing[%d]' % index, 1.0 if facing else 0.0)
    if not _lights_held:
        state.commit(before)


#: The depth of the :func:`writing_lights` blocks being run, on the render thread that writes the lights.
_lights_held = 0


@contextlib.contextmanager
def writing_lights(before: Before = None) -> Iterator[None]:
    """Lights set inside the block are committed once, as it ends: a frame that sets the slots of 8 lights writes the
    buffer once and not 8 times.
    """
    global _lights_held
    _lights_held += 1
    try:
        yield
    finally:
        _lights_held -= 1
        if not _lights_held:
            _lights().commit(before)


def set_num_lights(count: int, before: Before = None) -> None:
    """Make ``count`` slots (at most the block holds) the lights, and commit the block unless inside
    :func:`writing_lights`.
    """
    state = _lights()
    state.set('numLights', min(int(count), blocks.MAX_LIGHTS))
    if not _lights_held:
        state.commit(before)


def set_scene_ambient(ambient: Sequence[float], before: Before = None) -> None:
    """Set the pass's flat ambient fill and commit the block."""
    state = _lights()
    state.set('sceneAmbient', ambient)
    state.commit(before)


def set_lights_off(mask: int, before: Before = None) -> None:
    """Switch off the lights, projectors and environment scopes whose bits are set in ``mask``, for the next draws.

    The bits from :data:`~OpenGLContext.passes.lightchoice.GROUP_SHIFT` up are the groups of
    the lights listed by cell, which are in the ``ClusterBlock``.
    """
    state = _lights()
    state.set('lightsOff', _signed(mask))
    state.commit(before)
    groups = int(mask) >> GROUP_SHIFT
    clusters = _clusters()
    # The block is made only for a context that lists lights.
    if groups or clusters.buffer is not None:
        clusters.set('localLightsOff', [_signed(groups >> shift) for shift in (0, 32, 64, 96)])
        clusters.commit(before)


def _signed(bits: int) -> int:
    """The low 32 bits of ``bits`` as the signed integer with the same bits."""
    low = int(bits) & 0xFFFFFFFF
    return low - 0x100000000 if low & 0x80000000 else low


# -- lights listed by cell ------------------------------------------------------------------------

def _clusters() -> uniforms.BlockState:
    return uniforms.shared_blocks().state(blocks.CLUSTERS)


def set_clusters(grid_from_eye: np.ndarray, eye_from_grid: np.ndarray, low: Sequence[int] | np.ndarray,
                 high: Sequence[int] | np.ndarray, bits: Sequence[int], base: Sequence[int],
                 cells_per_unit: float, eye_scale: float, slots: int, everywhere: int,
                 headlight: int, before: Before = None) -> None:
    """Say where the draws that follow find the lights listed by cell.

    The matrices are the engine's, for row vectors, between eye space and world units from the
    grid's origin.  ``low`` and ``high`` are the first and last cells with lights and ``bits`` the
    bucket number's bits for each axis; ``base`` is the texels the records, the everywhere list,
    the headers and the lists start at.  The first ``slots`` slots of the ``LightBlock`` and the
    ``headlight`` slot (-1 for none) light every fragment; ``everywhere`` listed lights do too.
    """
    state = _clusters()
    state.set('gridFromEye', np.asarray(grid_from_eye, np.float32))
    state.set('eyeFromGrid', np.asarray(eye_from_grid, np.float32))
    state.set('clusterLow', [int(low[0]), int(low[1]), int(low[2]), int(slots)])
    state.set('clusterHigh', [int(high[0]), int(high[1]), int(high[2]), int(everywhere)])
    state.set('clusterBits', [int(bits[0]), int(bits[1]), int(bits[2]), int(headlight)])
    state.set('clusterBase', [int(v) for v in base])
    state.set('clusterScale', [cells_per_unit, eye_scale, 1.0, 0.0])
    state.commit(before)


def set_no_clusters(before: Before = None) -> None:
    """Light the draws that follow from the ``LightBlock``'s slots alone."""
    state = _clusters()
    state.set('clusterScale', [0.0, 0.0, 0.0, 0.0])
    state.commit(before)


def snapshot_lights() -> uniforms.UniformValues:
    """A copy of the values the ``LightBlock`` holds, for :func:`restore_lights`."""
    return _lights().values.copy()


def restore_lights(held: uniforms.UniformValues, before: Before = None) -> None:
    """Put back the values :func:`snapshot_lights` copied, and commit the block."""
    state = _lights()
    state.values.data[:] = held.data
    state.commit(before)


class SharedLights:
    """Stands where a shader program stands for :func:`~OpenGLContext.passes.shaderpass.configure_light_from_node`.

    A node that draws with a program of its own lights it from the frame's lights, which every
    program reads from the one block.  ``program`` is accepted and ignored.
    """

    @staticmethod
    def set_light(index: int, light_type: str = 'directional', color: Sequence[float] = (1.0, 1.0, 1.0),
                  position: Sequence[float] = (0.0, 0.0, 1.0, 0.0),
                  direction: Sequence[float] = (0.0, 0.0, -1.0),
                  attenuation: Sequence[float] = (1.0, 0.0, 0.0), intensity: float = 1.0,
                  beam_width: float = 1.57, cutoff_angle: float = 0.785, light_range: float = 0.0,
                  light_radius: float = 0.0, attenuation_floor: float = 1.0,
                  ambient_intensity: float = 0.0, facing: bool = False, program: Optional[int] = None) -> None:
        set_light(index, light_type, color, position, direction, attenuation, intensity, beam_width,
                  cutoff_angle, light_range, light_radius, attenuation_floor, ambient_intensity, facing)
