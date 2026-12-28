#! /usr/bin/env python
"""Time and error of two ways to gather the light that bounces once, on one room.

The room is the test room of ``tests/helpers/lightmap_scenes.py`` with flat colours: brick red walls, a wood
floor, a plaster ceiling and a sandstone table, and one point lamp. For a set of points on its surfaces the
irradiance that arrives after one bounce off the lamp-lit surfaces is gathered two ways:

* the render pass draws the scene into a radiance cube at the point and the cube is reduced to the six
  irradiances of an ambient cube (``lightmapcapture.capture_cubes``, faces of 8 to 64 texels);
* a CPU path tracer sends cosine-weighted rays from the point, takes the nearest hit of each, and averages the
  hit's radiance (the albedo times the lamp's direct light there, shadowed).

The reference is the path tracer at 65 536 rays a point (8 192 where the scene has clutter). The error is
the sum of the absolute differences over the points as a share of the reference's sum. Both gather the
same quantity, in the engine's units.
The engine's dielectric reflects 96 per cent of its albedo diffusely at normal incidence (``1 - F0``); the path
tracer's albedo carries that factor, so the two are compared on equal terms.

    PYOPENGL_PLATFORM=egl python tools/lightmap_spike.py     # offscreen, a table of time and error
"""
from __future__ import annotations

import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

#: What a dielectric of base colour A returns diffusely: ``(1 - F0) * A`` at normal incidence.
DIFFUSE = 0.96


def nearest_hit(origins, directions, triangles):
    """Each ray's nearest crossing of ``triangles`` (``(T, 3, 3)``): ``(t, triangle)``, ``t`` inf and triangle -1 where none."""
    v0 = triangles[:, 0]
    edge1 = triangles[:, 1] - v0
    edge2 = triangles[:, 2] - v0
    best = np.full(len(origins), np.inf)
    which = np.full(len(origins), -1)
    step = max(1, (1 << 20) // len(triangles))
    for start in range(0, len(origins), step):
        o = origins[start:start + step, None, :]
        d = directions[start:start + step, None, :]
        pvec = np.cross(d, edge2[None])
        det = np.einsum('ntj,tj->nt', pvec, edge1)
        valid = np.abs(det) > 1e-14
        inverse = 1.0 / np.where(valid, det, 1.0)
        tvec = o - v0[None]
        u = np.einsum('ntj,ntj->nt', tvec, pvec) * inverse
        qvec = np.cross(tvec, edge1[None])
        v = np.einsum('ntj,ntj->nt', d, qvec) * inverse
        t = np.einsum('tj,ntj->nt', edge2, qvec) * inverse
        hit = valid & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6)
        t = np.where(hit, t, np.inf)
        choice = t.argmin(axis=1)
        best[start:start + step] = t[np.arange(len(choice)), choice]
        which[start:start + step] = np.where(np.isfinite(best[start:start + step]), choice, -1)
    return best, which


def cosine_rays(normals, count, rng):
    """``count`` cosine-weighted directions about each of ``normals``: ``(N, count, 3)``."""
    n = normals / np.linalg.norm(normals, axis=1, keepdims=True)
    helper = np.where(np.abs(n[:, 1:2]) < 0.9, [[0.0, 1.0, 0.0]], [[1.0, 0.0, 0.0]])
    u = np.cross(helper, n)
    u /= np.linalg.norm(u, axis=1, keepdims=True)
    v = np.cross(n, u)
    r1 = rng.random((len(n), count))
    r2 = rng.random((len(n), count))
    radius = np.sqrt(r1)
    angle = 2 * np.pi * r2
    return (u[:, None, :] * (radius * np.cos(angle))[..., None] + v[:, None, :] * (radius * np.sin(angle))[..., None]
            + n[:, None, :] * np.sqrt(1 - r1)[..., None])


def path_traced(points, normals, rays, scene, rng):
    """The irradiance after one bounce at each point (``(N, 3)``), from ``rays`` rays a point."""
    from OpenGLContext.passes import lightmapbake
    triangles, albedo, lights = scene
    out = np.zeros((len(points), 3))
    for i in range(len(points)):
        directions = cosine_rays(normals[i:i + 1], rays, rng)[0]
        origins = np.repeat(points[i:i + 1] + normals[i:i + 1] * 1e-3, rays, axis=0)
        t, which = nearest_hit(origins, directions, triangles)
        hit = which >= 0
        if not hit.any():
            continue
        at = origins[hit] + directions[hit] * t[hit, None]
        face = triangles[which[hit]]
        n = np.cross(face[:, 1] - face[:, 0], face[:, 2] - face[:, 0])
        n /= np.linalg.norm(n, axis=1, keepdims=True)
        n = np.where((np.einsum('nj,nj->n', n, directions[hit]) < 0)[:, None], n, -n)
        direct, _ = lightmapbake.direct_irradiance(at, n, lights, triangles, bias=1e-3)
        out[i] = (albedo[which[hit]] * DIFFUSE * direct).sum(axis=0) / rays
    return out


def room(clutter):
    """The test room with flat colours, and ``clutter`` small blocks merged into one shape standing on its floor; ``(children, receivers)``."""
    from OpenGLContext.scenegraph import surfaces
    from tests.helpers.lightmap_scenes import lit_room

    children, receivers = lit_room()
    for shape in receivers:
        for channel in ('baseColor', 'normal', 'metallicRoughness'):
            shape.appearance.material.setTexture(channel, None)
    brick = (0.55, 0.3, 0.22)
    colours = [(0.45, 0.32, 0.18), (0.7, 0.66, 0.58), brick, brick, brick, brick, (0.7, 0.6, 0.42)]
    for shape, colour in zip(receivers, colours):
        shape.appearance.material.baseColor = colour
    if clutter:
        rng = np.random.default_rng(3)
        blocks = [surfaces.moved(surfaces.block((0.15, 0.15, 0.15)), (x, 0.075, z))
                  for x, z in zip(rng.uniform(-1.8, -0.3, clutter), rng.uniform(-1.8, 1.8, clutter))]
        holder = surfaces.shape(surfaces.merge(blocks), surfaces.pbr_material(
            surfaces.plaster(32), metallic=0.0, roughness=1.0, baseColor=(0.5, 0.5, 0.5)))
        holder.children[0].appearance.material.setTexture('baseColor', None)
        holder.children[0].appearance.material.setTexture('normal', None)
        holder.children[0].appearance.material.setTexture('metallicRoughness', None)
        children.append(holder)
    return children, receivers


def scene_of(context, receivers):
    """``(triangles, albedo, lights)`` of the scene in ``context``, and the placed shapes."""
    from OpenGLContext.passes import lightmapcapture
    placed = lightmapcapture.scene_shapes(context.getSceneGraph())
    triangles, albedo = [], []
    for shape, matrix in placed:
        positions, _normals, tris = lightmapcapture._world(  # noqa: SLF001 a tool of the module
            lightmapcapture.geometry_arrays(shape.geometry), matrix)
        triangles.append(positions[tris])
        albedo.append(np.tile(np.asarray(shape.appearance.material.baseColor, dtype=float), (len(tris), 1)))
    return (np.concatenate(triangles), np.concatenate(albedo), lightmapcapture.bake_lights(context.getSceneGraph())), placed


def sample_points(receivers, placed, rng, per_shape):
    """Points and normals on the receivers: ``per_shape`` texels of a coarse layout of each."""
    from OpenGLContext.passes import lightmapbake, lightmapcapture
    points, normals = [], []
    for shape in receivers:
        _shape, matrix = next(item for item in placed if item[0] is shape)
        positions, vertex_normals, tris = lightmapcapture._world(  # noqa: SLF001 a tool of the module
            lightmapcapture.geometry_arrays(shape.geometry), matrix)
        layout = lightmapbake.generate_layout(positions, vertex_normals, tris, 3.0)
        texels = lightmapbake.texel_samples(layout.uv, layout.triangles, positions[layout.source],
                                            vertex_normals[layout.source], layout.size)
        pick = rng.choice(len(texels.pixel), size=min(per_shape, len(texels.pixel)), replace=False)
        points.append(texels.position[pick])
        normals.append(texels.normal[pick])
    return np.concatenate(points), np.concatenate(normals)


def main() -> None:
    from OpenGLContext.passes import lightmapbake, lightmapcapture
    from OpenGLContext.testing.scenes import scene_context
    from tests.helpers.lightmap_scenes import DARK

    rng = np.random.default_rng(7)
    for clutter in (0, 30, 150):
        children, receivers = room(clutter)
        with scene_context(children, size=(32, 32), environment=DARK) as context:
            context.OnDraw(force=1)
            scene, placed = scene_of(context, receivers)
            points, normals = sample_points(receivers, placed, rng, 6)
            print('--- %d points on %d shapes, %d triangles in the scene' % (len(points), len(receivers), len(scene[0])))
            started = time.perf_counter()
            reference = path_traced(points, normals, 65536 if clutter == 0 else 8192, scene, np.random.default_rng(1))
            print('reference: %.2f s a point' % ((time.perf_counter() - started) / len(points)))

            def error(found, reference=reference):
                return float(np.abs(found - reference).sum() / reference.sum())

            print('%-28s %10s %12s' % ('method', 'ms a point', 'mean error'))
            for rays in ((64, 256, 1024, 4096, 16384) if clutter == 0 else (256, 1024)):
                started = time.perf_counter()
                found = path_traced(points, normals, rays, scene, np.random.default_rng(100 + rays))
                milliseconds = (time.perf_counter() - started) * 1000 / len(points)
                print('%-28s %10.1f %11.1f%%' % ('path tracer, %d rays' % rays, milliseconds, 100 * error(found)))
            centres = points + normals * lightmapcapture.CAPTURE_LIFT
            lightmapcapture.capture_cubes(context, centres[:1], 16)      # the first capture makes the target
            for size in ((8, 16, 32, 64) if clutter == 0 else (16,)):
                weights = lightmapbake.ambient_cube_weights(size)
                started = time.perf_counter()
                faces = lightmapcapture.capture_cubes(context, centres, size)
                milliseconds = (time.perf_counter() - started) * 1000 / len(points)
                cubes = np.einsum('ks,nsc->nkc', weights, faces.reshape(len(faces), -1, 3).astype(np.float64))
                found = lightmapbake.cube_irradiance(cubes, normals)
                print('%-28s %10.1f %11.1f%%   mean %+.1f%%' % (
                    'hemicube, %d texel faces' % size, milliseconds, 100 * error(found),
                    100 * float(found.mean() / reference.mean() - 1)))


if __name__ == '__main__':
    main()
