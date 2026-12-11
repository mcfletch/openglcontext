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
