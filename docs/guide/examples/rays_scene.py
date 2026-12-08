"""Two triangles in a ray scene on a Vulkan device: how the scene is built, kept and changed, and the two ways a shader traces it.

The script uses the device interface directly, with no scenegraph and no frame passes:

* :func:`scene_changes` places the triangles in a :class:`~OpenGLContext.render.device.RayScene` and changes the placements, which shows when
  the scene is built in place (``set`` answers False, ``version`` counts the change) and when it is another structure (``set`` answers True),
  and how many bottom level structures the changes made;
* :func:`ray_query_picture` traces the scene from a fragment shader with a ray query, the way every pass of a frame does, and reads back
  which pixels met a triangle and the ``data`` of the placement;
* :func:`pipeline_picture` draws two other triangles with :class:`~OpenGLContext.backends.vulkan.raytracing.RayTracer`, the ray tracing pipeline
  with a shader binding table, which is what ``oglc-raytrace`` uses.

``software=False`` selects the machine's graphics card.

Run it with ``python docs/guide/examples/rays_scene.py [--size 16] [--hardware]``.
"""
from __future__ import annotations

import argparse
import contextlib
from unittest import mock
from collections.abc import Iterator
from typing import Any, Optional

import numpy as np

__all__ = ['SQUARE_DATA', 'TRIANGLE', 'counting_bottom_levels', 'main', 'moved', 'open_device', 'pipeline_picture', 'ray_query_picture', 'scene_changes']

#: The placements' ``data``, which a shader reads as the custom index of the instance it hit.
SQUARE_DATA = (7, 200)

#: A ray down -z through each pixel of a ``size`` square target spanning -1 to 1: red where it meets a triangle, the placement's data in green.
RAY_QUERY_SHADER = """
enable wgpu_ray_query;
@group(0) @binding(0) var scene: acceleration_structure;
@vertex fn place(@location(0) position: vec3<f32>) -> @builtin(position) vec4<f32> {
    return vec4<f32>(position, 1.0);
}
@fragment fn paint(@builtin(position) at: vec4<f32>) -> @location(0) vec4<f32> {
    let origin = vec3<f32>(at.x / %(half)s - 1.0, 1.0 - at.y / %(half)s, 1.0);
    var query: ray_query;
    rayQueryInitialize(&query, scene, RayDesc(0u, 0xffu, 0.001, 10.0, origin, vec3<f32>(0.0, 0.0, -1.0)));
    while (rayQueryProceed(&query)) {}
    let found = rayQueryGetCommittedIntersection(&query);
    if (found.kind == RAY_QUERY_INTERSECTION_NONE) { return vec4<f32>(0.0, 0.0, 0.0, 1.0); }
    return vec4<f32>(1.0, f32(found.instance_custom_data) / 255.0, 0.0, 1.0);
}
"""


def open_device(software: bool = True) -> Any:
    """A Vulkan device, on the CPU rasteriser where ``software`` is true; :class:`~OpenGLContext.render.device.DeviceUnavailable` where there is none."""
    from OpenGLContext.backends.vulkan.device import VulkanDevice

    return VulkanDevice.create('software' if software else '')


def moved(x: float, y: float, z: float = 0.0) -> np.ndarray:
    """A row-vector 4x4 transform that moves to ``(x, y, z)``: the engine's matrices keep the translation in the last row."""
    matrix = np.eye(4)
    matrix[3, :3] = (x, y, z)
    return matrix


#: A triangle in its own frame: the right angle at the origin, legs of 0.8 along x and y.
TRIANGLE = (np.array([(0.0, 0.0, 0.0), (0.8, 0.0, 0.0), (0.0, 0.8, 0.0)], np.float32), np.array([(0, 1, 2)], np.uint32))


@contextlib.contextmanager
def counting_bottom_levels() -> Iterator[mock.MagicMock]:
    """A mock that counts the calls the device makes to build a bottom level structure while the block runs: ``call_count`` is the number built."""
    from OpenGLContext.backends.vulkan import acceleration

    with mock.patch.object(acceleration, 'bottom_level', wraps=acceleration.bottom_level) as counted:
        yield counted


def scene_changes(device: Any) -> list[tuple[str, bool, int, int]]:
    """Five calls of ``RayScene.set`` and what each did: ``(what was given, set's answer, scene.version, bottom levels built so far)``.

    The same geometry object is placed again each time, so its bottom level structure is made once.  A placement that moves, or that
    another placement joins, is a new top level build; the top level is another structure only where the placements outgrow its room.
    """
    from OpenGLContext.render.device import RayGeometry, RayPlacement

    geometry = RayGeometry(*TRIANGLE)
    scene = device.create_ray_scene()
    steps = [
        ('two placements', [RayPlacement(geometry, moved(-0.9, -0.4), data=7), RayPlacement(geometry, moved(0.1, -0.4), data=200)]),
        ('the same two', [RayPlacement(geometry, moved(-0.9, -0.4), data=7), RayPlacement(geometry, moved(0.1, -0.4), data=200)]),
        ('one of them moved', [RayPlacement(geometry, moved(-0.9, -0.4), data=7), RayPlacement(geometry, moved(0.1, -0.2), data=200)]),
        ('a third placement', [RayPlacement(geometry, moved(-0.9, -0.4), data=7), RayPlacement(geometry, moved(0.1, -0.2), data=200),
                               RayPlacement(geometry, moved(0.1, 0.5), data=9)]),
        ('200 placements', [RayPlacement(geometry, moved(0.01 * number, 0.9), data=number) for number in range(200)]),
    ]
    found = []
    with counting_bottom_levels() as built:
        for name, placements in steps:
            answer = scene.set(placements)
            found.append((name, bool(answer), scene.version, built.call_count))
    return found


def ray_query_picture(device: Any, size: int = 16) -> Optional[np.ndarray]:
    """The ``(size, size, 4)`` picture of two triangles seen by a ray query from a fragment shader, or None where the shader cannot be translated here.

    The left triangle's placement has data 7 and the right one's 200, which the picture holds in its green channel.
    """
    from OpenGLContext.backends.vulkan.shaders import translator_found
    from OpenGLContext.render.device import (
        AccelerationBinding, BindingKind, BindingLayout, BufferUsage, PipelineDescription, RayGeometry, RayPlacement, ShaderStages, SourceProgram,
        TextureFormat, TextureUsage, VertexAttribute, VertexFormat, VertexLayout,
    )

    if not translator_found():
        return None
    geometry = RayGeometry(*TRIANGLE)
    scene = device.create_ray_scene()
    scene.set([RayPlacement(geometry, moved(-0.9, -0.4), data=SQUARE_DATA[0]), RayPlacement(geometry, moved(0.1, -0.4), data=SQUARE_DATA[1])])
    pipeline = device.create_pipeline(PipelineDescription(
        program=SourceProgram.of(RAY_QUERY_SHADER % {'half': '%.1f' % (size / 2.0)}, vertex='place', fragment='paint'),
        vertex_layouts=(VertexLayout(12, (VertexAttribute(VertexFormat.FLOAT32X3, 0, 0),)),),
        bind_groups=((BindingLayout(0, BindingKind.ACCELERATION_STRUCTURE, ShaderStages.FRAGMENT),),),
        color_formats=(TextureFormat.RGBA8_UNORM,)))
    group = device.create_bind_group(pipeline, 0, [AccelerationBinding(0, scene)])
    color = device.create_texture(size, size, TextureFormat.RGBA8_UNORM, TextureUsage.RENDER)
    corners = np.array([(-1, -1, 0.5), (1, -1, 0.5), (1, 1, 0.5), (-1, 1, 0.5)], np.float32)
    frame = device.begin_frame()
    with frame.render_pass(color) as pass_:
        pass_.set_pipeline(pipeline)
        pass_.set_bind_group(0, group)
        pass_.set_vertex_buffer(0, device.create_buffer(BufferUsage.VERTEX, data=corners))
        pass_.set_index_buffer(device.create_buffer(BufferUsage.INDEX, data=np.array([0, 1, 2, 0, 2, 3], np.uint32)))
        pass_.draw_indexed(6)
    device.submit(frame)
    return np.asarray(device.read_texture(color))


def pipeline_picture(device: Any, size: int = 32) -> np.ndarray:
    """The ``(size, size, 4)`` picture ``RayTracer`` makes of a red and a green triangle, each unlit, on a black sky.

    The camera looks down -z at x and y from -2 to 2 (``world_from_clip`` is the diagonal ``2, 2, -5, 1``).  The red triangle is at z = 0 and the
    green one 1 m nearer, so where they overlap the green one shows.
    """
    from OpenGLContext.backends.vulkan.raytracing import RayInstance, RayMaterial, RayMesh, RayTracer
    from OpenGLContext.render.device import TextureFormat, TextureUsage

    positions, indices = TRIANGLE
    mesh = RayMesh(positions, np.tile((0.0, 0.0, 1.0), (3, 1)), indices)
    tracer = RayTracer(device)
    tracer.set_scene([
        RayInstance(mesh, moved(-1.2, -0.5), RayMaterial(base=(1.0, 0.0, 0.0), unlit=True)),
        RayInstance(mesh, moved(-0.9, -0.3, 1.0), RayMaterial(base=(0.0, 1.0, 0.0), unlit=True)),
    ])
    target = device.create_texture(size, size, TextureFormat.RGBA8_UNORM, TextureUsage.STORAGE)
    tracer.render(target, np.diag([2.0, 2.0, -5.0, 1.0]), sky=(0.0, 0.0, 0.0))
    return np.asarray(device.read_texture(target))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--size', type=int, default=16, help='the side of the ray query picture in pixels')
    parser.add_argument('--hardware', action='store_true', help='use the machine\'s graphics card in place of the software rasteriser')
    options = parser.parse_args()
    device = open_device(not options.hardware)
    try:
        print('device: %s, ray queries %s, ray tracing pipeline %s' % (device.description, device.ray_queries, device.ray_tracing))
        if not device.ray_queries:
            print('this device has no ray queries')
            return
        print('RayScene.set:')
        for name, answer, version, built in scene_changes(device):
            print('  %-18s answers %-5s version %d, bottom levels built %d' % (name, answer, version, built))
        picture = ray_query_picture(device, options.size)
        if picture is None:
            print('no translator from WGSL to SPIR-V (naga) is installed: the ray query shader is not run')
        else:
            hit = picture[..., 0] == 255
            print('ray query picture %dx%d: %d pixels met a triangle; placement data read: %s'
                  % (options.size, options.size, int(hit.sum()), sorted({int(value) for value in picture[..., 1][hit]})))
        if device.ray_tracing:
            traced = pipeline_picture(device)
            print('RayTracer picture %dx%d: %d red pixels, %d green pixels' % (traced.shape[1], traced.shape[0],
                  int((traced[..., 0] > 200).sum()), int((traced[..., 1] > 200).sum())))
    finally:
        device.close()


if __name__ == '__main__':
    main()
