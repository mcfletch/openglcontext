"""Rain on WebGPU and Vulkan: the streaks of a :class:`~OpenGLContext.scenegraph.weather.Weather`, in one instanced draw.

``shaders/slang/rain.slang`` places each streak from its number and the weather's clock, so the draw has no vertex buffer and its cost is
the streaks and not the scene.  The streaks fall through a box of ``rainRadius`` metres about the camera, are lit by the lights of the frame,
and are added to it, tested against the depth of the surfaces and writing none.  Nothing is drawn where the context's ``weather`` option is
off or the node's rain is none.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from OpenGLContext.backends.webgpu import pipelines
from OpenGLContext.passes import webgpulights, webgpunodes, webgpuscene, webgpuweather
from OpenGLContext.passes.webgpunodes import NodeDraw, NodeDrawer, NodeFrame, NodeTarget, UniformRing
from OpenGLContext.render import slang
from OpenGLContext.render.device import (
    BindGroup, BindingKind, BindingLayout, Buffer, BufferBinding, CompareFunction, CullMode, DepthState, Device, Pipeline,
    PrimitiveTopology, RenderPassEncoder, ShaderStages,
)
from OpenGLContext.render.state import BLEND_ADDITIVE, PipelineState

__all__ = [
    'FAR_RATIO', 'FAR_SHARE', 'LEAST_LENGTH_PIXELS', 'LEAST_SHARE', 'LIGHTS', 'LIGHT_SCALE', 'RAIN_BYTES', 'SCATTER', 'SKY_SHARE', 'RainDrawer', 'lit_by', 'rain_block',
    'shown_streaks', 'streak_extent', 'streaks_drawn',
]

#: The lights a streak is lit by: ``RAIN_LIGHTS`` of ``rain.slang``.
LIGHTS = 8
#: The bytes of ``Rain`` in ``rain.slang``: two matrices, five vectors, the display, the far box and the lights.
RAIN_BYTES = 2 * 64 + 5 * 16 + webgpunodes.DISPLAY_BYTES + 16 + LIGHTS * 96
#: The half side of the far box of rain as a multiple of the near box's (``rainRadius``), and its streaks as a share of the near box's.
FAR_RATIO = 3.2
FAR_SHARE = 3.0
#: The least length of a streak on the screen, in pixels, and the least share of its light a streak keeps where it is thickened to a pixel.
LEAST_LENGTH_PIXELS = 6.0
LEAST_SHARE = 0.3
#: The width of a streak in metres, and the least it is drawn in pixels.
STREAK_WIDTH = 0.012
LEAST_PIXELS = 1.1
#: The multiple of a light's radiance a streak scatters toward the eye: a drop gathers the light of a patch of air much wider than itself.
SCATTER = 8.0
#: The distance in metres at which a light weighs half as much for the rain as it does beside the eye (:func:`lit_by`).
LIGHT_SCALE = 30.0
#: The share of the environment's mean radiance (:func:`~OpenGLContext.passes.webgpuibl.mean_radiance`) that falls on a streak, which makes it
#: show against a lit sky where no lamp does.
SKY_SHARE = 1.3

_GROUP = (BindingLayout(0, BindingKind.UNIFORM, ShaderStages.GRAPHICS, dynamic=True),)


def shown_streaks(weather: Any) -> int:
    """How many streaks ``weather`` draws: ``rainIntensity`` of the most there are."""
    return int(weather.streaks) if weather.enabled else 0


def lit_by(rows: np.ndarray, count: int = LIGHTS) -> list[webgpuscene.LightRecord]:
    """The ``count`` of the lamps ``rows`` (a light buffer's, eye space) that light the rain, as records: those that matter most to the part of the world about the eye, in their own order.

    A light is ranked by its importance (its brightest channel times its intensity) over ``1 + (d / LIGHT_SCALE) ** 2`` for its distance ``d``
    from the eye, and a directional light counts as the most.
    """
    if len(rows) <= count:
        return [webgpuscene.LightRecord.from_row(row) for row in rows]
    distance = np.linalg.norm(rows[:, webgpulights.POSITION].astype(np.float64), axis=1)
    weight = webgpulights.importances(rows) / (1.0 + (distance / LIGHT_SCALE) ** 2)
    ranked = np.lexsort((np.arange(len(rows)), -weight, rows[:, webgpulights.KIND] != 1))
    return [webgpuscene.LightRecord.from_row(rows[at]) for at in sorted(ranked[:count].tolist())]


def streaks_drawn(weather: Any) -> int:
    """How many streaks the draw has in all: those of the near box and those of the far box."""
    near = shown_streaks(weather)
    return near + int(round(near * FAR_SHARE))


def streak_extent(distance: float, pixel: float, length: float, width: float = STREAK_WIDTH) -> tuple[float, float, float]:
    """The width and length in metres of a streak of ``length`` at ``distance`` metres from the eye, and the share of its light it keeps.

    ``pixel`` is the size of a pixel at one metre.  A streak is at least :data:`LEAST_PIXELS` wide and :data:`LEAST_LENGTH_PIXELS` long on the screen,
    which is what ``rain.slang`` draws; the share is the width it had over the width it is given, and no less than :data:`LEAST_SHARE`: a drop
    thinner than a pixel is a streak blurred by its fall and by the exposure, which reads at a distance where its geometric coverage of the pixel would not.
    """
    one = max(distance, 0.1) * pixel
    wide = max(width, LEAST_PIXELS * one)
    return wide, max(length, LEAST_LENGTH_PIXELS * one), max(width / wide, LEAST_SHARE)


def _display(frame: NodeFrame) -> bytes:
    """The display of ``frame`` as ``rain.slang``'s ``LayerDisplay``, with no fog: an added streak is not mixed with the fog's colour."""
    return np.array([
        frame.exposure, frame.tone, 1.0 if frame.linear else 0.0, 1.0 if frame.document else 0.0,
        0.0, 0.0, 0.0, 0.0,
        0.0, 1.0 if frame.hdr else 0.0, 0.0, 0.0], dtype=np.float32).tobytes()


def rain_block(frame: NodeFrame, weather: Any, clock: float) -> bytes:
    """The ``Rain`` block of ``rain.slang`` for ``weather`` seen through ``frame`` at ``clock`` seconds."""
    view = np.asarray(frame.model_view, np.float64)
    camera = np.linalg.inv(view)[3, :3]
    wind_x, wind_z = weather.wind
    rows = np.zeros((5, 4), np.float32)
    rows[0] = (*camera, max(float(weather.rainRadius), 1.0))
    rows[1] = (max(float(weather.rainSpeed), 0.0), max(float(weather.rainLength), 0.0), clock % webgpuweather.CLOCK_WRAP, weather.streaks)
    rows[2] = (wind_x, wind_z, STREAK_WIDTH, LEAST_PIXELS)
    rows[3] = (*weather.color_of_rain(), SCATTER)
    # A pixel at one metre is 2 / (the lens's scale and the target's height) metres across.
    rows[4] = (2.0 / (max(float(np.asarray(frame.projection)[1, 1]), 1e-6) * max(frame.size[1], 1)), *(SKY_SHARE * np.asarray(frame.sky_light, dtype=np.float64)))
    near = float(max(float(weather.rainRadius), 1.0))
    far = np.array([(near * FAR_RATIO, shown_streaks(weather) * FAR_SHARE, LEAST_LENGTH_PIXELS, LEAST_SHARE)], np.float32)
    lights = lit_by(frame.lamps if frame.lamps is not None else webgpulights.rows_of(list(frame.lights)))
    packed = b''.join(light.pack() for light in lights).ljust(LIGHTS * 96, b'\0')
    return (webgpuscene.matrix_bytes(view) + webgpuscene.matrix_bytes(frame.clip) + rows.tobytes() + _display(frame) + far.tobytes() + packed)[:RAIN_BYTES]


class RainDrawer(NodeDrawer):
    """Draws the rain of a ``Weather`` node where the context has the weather option on."""

    def __init__(self, device: Device, node: Any, shared: webgpunodes.SharedResources) -> None:
        super().__init__(device, node, shared)
        self.ring = UniformRing(device, RAIN_BYTES)
        self._pipelines: dict[tuple, Pipeline] = {}
        self._groups: dict[tuple, BindGroup] = {}

    def pipeline(self, target: NodeTarget) -> Pipeline:
        key = (target.color_format, target.depth_format)
        found = self._pipelines.get(key)
        if found is None:
            state = PipelineState(topology=PrimitiveTopology.TRIANGLE_STRIP, cull=CullMode.NONE, blend=BLEND_ADDITIVE,
                                  depth=DepthState(False, CompareFunction.LESS))
            found = self._pipelines[key] = self.device.create_pipeline(pipelines.description(
                state, program=slang.module_program(self.device, 'rain', vertex='rain_vertex', fragment='rain_fragment'),
                bind_groups=(_GROUP,), color_format=target.color_format, depth_format=target.depth_format))
        return found

    def group(self, pipeline: Pipeline, buffer: Buffer) -> BindGroup:
        key = (pipeline, buffer)
        found = self._groups.get(key)
        if found is None:
            found = self._groups[key] = self.device.create_bind_group(pipeline, 0, [BufferBinding(0, buffer, size=RAIN_BYTES)])
        return found

    def draws(self, frame: NodeFrame, path: Any) -> list[NodeDraw]:
        from OpenGLContext.events import systemtime  # noqa: PLC0415 kept with its use

        weather = self.node
        count = streaks_drawn(weather)
        if not frame.weather or not count:
            return []
        self.ring.begin(frame.serial)
        block, offset = self.ring.add(rain_block(frame, weather, weather.time_at(systemtime.systemTime())))

        def record(encoder: RenderPassEncoder, target: NodeTarget) -> None:
            pipeline = self.pipeline(target)
            encoder.set_pipeline(pipeline)
            encoder.set_bind_group(0, self.group(pipeline, block), offsets=(offset,))
            encoder.draw(4, count, 0)

        return [NodeDraw(record, 0.0, blended=True)]
