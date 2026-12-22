"""The grid of lights a reflection's hit finds its lights in (:mod:`OpenGLContext.passes.webgpulightgrid`).

A mirror floor, and above and behind it, out of view, a white wall with dozens of small lamps along it: what the floor shows of the
wall is lit by the lamps that reach each point of it, chosen among all the frame's.
"""
import math

import numpy as np
import pytest

pytest.importorskip('OpenGL.vk')

from OpenGLContext.debug.passlog import PassLog  # noqa: E402 after the skip
from OpenGLContext.passes import webgpulightgrid, webgpulights  # noqa: E402 after the skip
from OpenGLContext.passes.webgpuscene import LightRecord  # noqa: E402 after the skip
from OpenGLContext.scenegraph.basenodes import (  # noqa: E402 after the skip
    Appearance, Box, DirectionalLight, NavigationInfo, PointLight, Shape, SpotLight, Transform, Viewpoint,
)
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial  # noqa: E402 after the skip
from OpenGLContext.testing.glcontext import vulkan_unavailable  # noqa: E402 after the skip
from OpenGLContext.testing.scenes import drawn_image, scene_context  # noqa: E402 after the skip

SIZE = (96, 96)
POINT, DIRECTIONAL = 2, 1


def rows(*records):
    return webgpulights.rows_of(list(records))


def lamp(at, reach=2.0, **more):
    return LightRecord(kind=POINT, position=at, light_range=reach, **more)


def test_the_grid_covers_the_lights_that_end():
    shape = webgpulightgrid.shape_of(rows(*[lamp((x, 0.0, z)) for x in (-30.0, 30.0) for z in (-80.0, -2.0)]))
    assert shape is not None
    assert int(np.prod(shape.dims)) <= webgpulightgrid.CELLS and min(shape.dims) >= 1
    assert shape.origin[0] <= -30.0 and shape.origin[0] + shape.dims[0] * shape.cell[0] >= 30.0
    assert shape.origin[2] <= -80.0 and shape.origin[2] + shape.dims[2] * shape.cell[2] >= -2.0


def test_the_grid_of_lights_in_one_place_has_one_cell_each_way():
    shape = webgpulightgrid.shape_of(rows(*[lamp((1.0, 2.0, 3.0))] * 40))
    assert shape is not None and all(each > 0.0 for each in shape.cell)


def test_lights_that_never_end_have_no_grid():
    sun = LightRecord(kind=DIRECTIONAL)
    everywhere = LightRecord(kind=POINT, light_range=0.0, radius=0.0)
    assert webgpulightgrid.shape_of(rows(sun, everywhere)) is None


def scattered_rows(seed, count):
    """Rows of ``count`` lights about a view: some off, some directional, some that never end and one at no finite place."""
    rng = np.random.default_rng(seed)
    made = np.zeros((count, webgpulights.ROW_FLOATS), np.float32)
    made[:, webgpulights.KIND] = rng.integers(0, 4, count)
    made[:, webgpulights.POSITION] = rng.uniform(-1.0, 1.0, (count, 3)) * rng.uniform(0.0, 200.0, 3)
    made[:, webgpulights.RANGE] = rng.choice([0.0, 3.0], count)
    made[:, webgpulights.RADIUS] = rng.choice([0.0, 5.0], count)
    if count > 3:
        made[3, webgpulights.POSITION] = (np.nan, 0.0, 0.0)
    return made


@pytest.mark.parametrize('seed, count', [(1, 1), (2, 5), (3, 70), (4, 400), (5, 1500)])
def test_the_native_grid_is_the_numpy_grid(monkeypatch, seed, count):
    native = pytest.importorskip('opengl_render_core')
    made = scattered_rows(seed, count)
    monkeypatch.setattr(webgpulightgrid, 'NATIVE', None)
    expected = webgpulightgrid.shape_of(made)
    monkeypatch.setattr(webgpulightgrid, 'NATIVE', native)
    found = webgpulightgrid.shape_of(made)
    if expected is None:
        assert found is None
        return
    assert found.dims == expected.dims
    assert found.origin == pytest.approx(expected.origin, rel=1e-12)
    assert found.cell == pytest.approx(expected.cell, rel=1e-12)


def test_the_native_core_makes_the_grid_where_it_is_there(monkeypatch):
    native = pytest.importorskip('opengl_render_core')
    if not hasattr(native, 'light_grid_shape'):
        pytest.skip('the installed opengl_render_core is built without light_grid_shape')
    asked = []

    class Native:
        @staticmethod
        def light_grid_shape(*arguments):
            asked.append(len(arguments[0]))
            return native.light_grid_shape(*arguments)

    monkeypatch.setattr(webgpulightgrid, 'NATIVE', Native)
    webgpulightgrid.shape_of(row_of_lamps((10.0, 3.0, 10.0)))
    assert asked


class RecordingDevice:
    """A device that makes buffers which record what is written to them."""

    def __init__(self):
        self.buffers = []

    def create_buffer(self, usage, size=0, data=None):
        made = RecordingBuffer(size)
        self.buffers.append(made)
        return made

    def create_compute_pipeline(self, description):
        return object()

    def create_bind_group(self, pipeline, index, bindings):
        return object()


class RecordingBuffer:
    def __init__(self, size):
        self.size = size
        self.writes = []

    def write(self, data, offset=0):
        self.writes.append(bytes(data))


class RecordingFrame:
    """A frame whose compute passes count their dispatches."""

    def __init__(self):
        self.dispatches = 0

    def compute_pass(self):
        frame = self

        class Encoder:
            def __enter__(self):
                return self

            def __exit__(self, *details):
                return False

            def set_pipeline(self, pipeline):
                pass

            def set_bind_group(self, index, group):
                pass

            def dispatch(self, x, y, z):
                frame.dispatches += 1

        return Encoder()


@pytest.fixture
def recorded(monkeypatch):
    monkeypatch.setattr(webgpulightgrid.slang, 'module_program', lambda *a, **k: object())
    monkeypatch.setattr(webgpulightgrid, 'ComputePipelineDescription', lambda *a: object())
    device = RecordingDevice()
    return webgpulightgrid.LightGrid(device), device, RecordingFrame()


def row_of_lamps(spread):
    return rows(*[lamp((spread[0] * i / 99.0, spread[1] * (i % 7) / 6.0, spread[2] * (i % 11) / 10.0)) for i in range(100)])


def test_a_view_with_no_grid_has_nothing_written_to_it(recorded):
    grid, device, frame = recorded
    for _ in range(3):
        buffer = grid.run(frame, object(), rows(lamp((0.0, 0.0, 0.0))), 0)
    # A new buffer holds zeros, which is the header of no grid.
    assert len(device.buffers) == 1 and buffer.writes == [] and frame.dispatches == 0


def test_a_view_that_loses_its_grid_says_so_once(recorded):
    grid, device, frame = recorded
    lights = object()
    grid.run(frame, lights, row_of_lamps((30.0, 3.0, 8.0)), 0)
    for _ in range(3):
        buffer = grid.run(frame, lights, rows(lamp((0.0, 0.0, 0.0))), 0)
    assert buffer.writes[-1] == bytes(4 * webgpulightgrid.HEADER_WORDS) and len(buffer.writes) == 2
    assert frame.dispatches == 1


def test_a_grid_that_changes_shape_keeps_its_buffer(recorded):
    grid, device, frame = recorded
    lights = object()
    for spread in ((30.0, 3.0, 8.0), (2.0, 40.0, 41.0), (77.0, 1.0, 1.0), (13.0, 17.0, 19.0), (300.0, 200.0, 100.0)):
        grid.run(frame, lights, row_of_lamps(spread), 0)
    assert len(device.buffers) == 1 and frame.dispatches == 5


def test_a_released_grid_writes_its_header_to_the_new_buffer(recorded):
    grid, device, frame = recorded
    lights, same = object(), row_of_lamps((30.0, 3.0, 8.0))
    first = grid.run(frame, lights, same, 0)
    grid.release()
    second = grid.run(frame, lights, same, 0)
    assert second is not first and second.writes == first.writes[:1]


def wall_of_lamps():
    white = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=0.0, roughness=0.8))
    mirror = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.9), metallic=1.0, roughness=0.12))
    lamps = []
    for column in range(-5, 6):
        for line in range(7):
            colour = (0.3 + 0.7 * (column % 2), 0.3 + 0.7 * (line % 2), 0.3 + 0.7 * ((column + line) % 3 == 0))
            place = (column * 0.9, 2.5 + line * 0.9, -4.4)
            if (column + line) % 5 == 0:
                lamps.append(SpotLight(location=place, direction=(0.0, 0.0, -1.0), color=colour, intensity=0.6, radius=1.6,
                                       cutOffAngle=1.2, beamWidth=1.0))
            else:
                lamps.append(PointLight(location=place, color=colour, intensity=0.25, radius=1.0 + 0.2 * (line % 3),
                                        attenuation=(1.0, 0.0, 0.5)))
    return [
        Viewpoint(position=(0.0, 3.0, 6.0), orientation=(1.0, 0.0, 0.0, -math.radians(35.0))),
        NavigationInfo(headlight=False),
        DirectionalLight(direction=(-0.2, -1.0, -0.4), intensity=0.15),
        Transform(translation=(0.0, -0.1, 0.0), children=[Shape(geometry=Box(size=(20.0, 0.2, 20.0)), appearance=mirror)]),
        Transform(translation=(0.0, 5.0, -5.0), children=[Shape(geometry=Box(size=(12.0, 8.0, 0.2)), appearance=white)]),
        *lamps,
    ]


def drawn(monkeypatch, grid_from):
    """The settled picture of the wall of lamps with the grid made from ``grid_from`` lights, and the passes of its last frame."""
    reason = vulkan_unavailable(prefer='software')
    if reason:
        pytest.skip(reason)
    monkeypatch.setenv('OPENGLCONTEXT_VULKAN_VALIDATION', '1')
    monkeypatch.setattr(webgpulightgrid, 'GRID_FROM', grid_from)
    with scene_context(wall_of_lamps(), size=SIZE, api='vulkan', software=True, ibl='off', rayTracedReflections=True,
                       maximumLights=128) as context:
        device = context.windowsystem.device
        if not (device.ray_queries and device.texture_table_size):
            pytest.skip('%s offers no ray queries over a texture table' % (device.description,))
        log = PassLog.attach(device)
        for _ in range(4):
            picture = drawn_image(context)
        assert not list(getattr(device, 'messages', []))
        return picture.astype(float), [each.name for each in log.frame_with(3)]


def test_a_hit_that_reads_the_grid_is_lit_as_one_that_reads_every_light(monkeypatch):
    everywhere, passes = drawn(monkeypatch, 10 ** 9)
    assert 'light_grid:build_grid' not in passes
    gridded, passes = drawn(monkeypatch, 16)
    assert 'light_grid:build_grid' in passes
    assert passes.index('light_grid:build_grid') < passes.index('rt_reflect:trace_compute')
    # The floor shows the lit wall, so a hit with lights left out would be darker.
    assert everywhere[60:90, 20:76].mean() > 25.0
    assert np.abs(gridded - everywhere).max() <= 1.0
