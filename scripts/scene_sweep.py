#! /usr/bin/env python
"""Frame time of generated scenes that differ in one structural property at a time, on GL and Vulkan, offscreen.

::

    python scripts/scene_sweep.py list                                     # the axes and the scenes of each
    python scripts/scene_sweep.py run --axes unique,lights --apis gl --out run.jsonl
    python scripts/scene_sweep.py run --scenes shadows/spot4,tiny/cube --apis gl    # single scenes
    python scripts/scene_sweep.py run --tree base=/old/checkout:/pyopengl --tree head=/new/checkout:/pyopengl --repeats 3 --out ab.jsonl
    python scripts/scene_sweep.py report ab.jsonl                          # a table an axis, trees side by side

A scene is a :class:`Params`: a field of ``shapes`` spheres on a ground plane, seen from one fixed camera, with one setting changed
from the defaults.  ``AXES`` names the settings: the number of distinct meshes among the shapes, the triangles a shape has, the
lights and their kind, the share of shapes that blend, the materials and textures, the nodes that move each frame, skinned figures,
particle emitters, full-screen layers, a room round the camera, mirrors, a probe grid and the screen-space passes.  Every other
setting stays at the default, so the difference between two scenes of an axis is that setting.  The scene is built from a seeded
generator and is the same on every run and every machine.

A measurement is a process of its own: it builds the scene, draws it for ``--settle`` seconds, times ``--seconds`` of frames
(at least ``--min-frames``) and prints one JSON line.  A frame is the per-frame update of the scene (moving nodes, figures) and
``Context.OnDraw``; frames are timed in blocks of ten that end on a wait for the GPU, so a block's time per frame is what the pair
sustains.  The line's fields are in ``docs/guide/performance.rst``, "Scenes that vary one thing".

``--tree LABEL=PATH[:PATH...]`` names a ``PYTHONPATH``: the engine checkout first, then what it needs.  With two or more, each
case runs in every tree in turn, ``--repeats`` times, so the trees see the machine in the same state; ``report`` reads the
median of each tree's repeats.  A tree whose engine lacks an API (Vulkan before it was added) reports an ``error`` for that case.
With none, the checkout this script is in is drawn.

The measurement holds the lock ``--lock`` names (``/tmp/gpu.lock`` where there are file locks) and waits up to ``--busy-wait``
seconds for a Linux AMD card or ``nvidia-smi`` to read 5 per cent busy or less, so two measurements on one machine never overlap.
"""
from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import math
import os
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, Optional

#: The marker the worker's report line starts with.
REPORT = 'SWEEP '
SIZE = '1920x1080'
APIS = ('gl', 'vulkan')
#: The quality target, in milliseconds, of a pinned ladder: far above any frame time, so the ladder never gives anything up.
PINNED_TARGET = '100'
#: Frames drawn before the clock starts, whatever the settle time.
WARMUP_FRAMES = 60
#: Frames in a timed block, which ends on a wait for the GPU.
BLOCK = 10
#: Half the side, in metres, of the square the shapes stand on.
FIELD = 15.0
CAMERA = (0.0, 12.0, 24.0)
#: The camera looks at the middle of the field: a turn about X.
PITCH = -math.atan2(CAMERA[1], CAMERA[2])
FOV = math.radians(45.0)


@dataclasses.dataclass(frozen=True)
class Params:
    """One scene: the defaults are a field of 400 shapes of 192 triangles under one directional light, nothing moving."""

    #: Shapes in the field.
    shapes: int = 400
    #: Distinct meshes among them; the shapes take turns, so 1 is one mesh used ``shapes`` times.
    unique: int = 1
    #: Triangles in a shape's mesh; the nearest sphere of whole rings and segments.
    triangles: int = 192
    #: Lights, their kind (``directional``, ``point`` or ``spot``) and whether they cast shadows.
    lights: int = 1
    light_kind: str = 'directional'
    shadows: bool = False
    #: How far a point or spot light reaches, in metres; the field is 30 m across.
    light_radius: float = 22.0
    #: Whether the meshes are marked static, as a loaded glTF's are: they are kept in the pools of static meshes and drawn in runs.
    static: bool = False
    #: The share of shapes that blend (``blend``) and that are alpha-masked cut-outs (``mask``).
    blend: float = 0.0
    mask: float = 0.0
    #: Distinct materials the shapes take turns in, and whether each carries a 64 by 64 colour texture of its own.
    materials: int = 1
    textured: bool = False
    #: Shapes whose transform is set every frame.
    moving: int = 0
    #: Skinned figures and particle emitters (with ``particles`` each).
    figures: int = 0
    emitters: int = 0
    particles: int = 256
    #: Full-screen layers in front of the camera, and whether they blend.
    layers: int = 0
    layers_blend: bool = False
    #: A room of six walls round the field, with the camera inside it.
    room: bool = False
    #: Planar mirrors, an explicit probe grid node, and the engine's scene probe grid.
    mirrors: int = 0
    probe_grid: bool = False
    scene_probe_grid: bool = False
    #: Screen-space passes on: any of ``ssr``, ``ao``, ``bloom``, ``taa``, ``taau``.
    screen: tuple[str, ...] = ()
    #: One cube and one light: what a frame costs when there is nothing in it.
    tiny: bool = False
    #: Whether the camera sways about its place by half a metre every frame (``sway``), as a player's does, or holds still.
    camera: str = 'sway'
    #: Whether a light's shadows are those the engine draws by default (the lights' own ``shadows`` field is true).
    default_shadows: bool = False


def _each(prefix: str, values: Sequence[Any], field: str, **extra: Any) -> tuple[tuple[str, dict[str, Any]], ...]:
    return tuple(('%s%s' % (prefix, value), {field: value, **extra}) for value in values)


#: The axes: for each, the scenes in order, as a label and the :class:`Params` fields it changes.
AXES: dict[str, tuple[tuple[str, dict[str, Any]], ...]] = {
    'camera': (('sway', {'camera': 'sway'}), ('still', {'camera': 'still'})),
    # The same 1000 shapes of 96 triangles drawn from 1, 10, 100 and 1000 distinct meshes.
    'unique': (*_each('u', (1, 10, 100, 1000), 'unique', shapes=1000, triangles=96),
               ('u1000-static', {'unique': 1000, 'shapes': 1000, 'triangles': 96, 'static': True})),
    # The same 96000 triangles as a few big shapes and as many small ones.
    'size': tuple(('t%d' % tri, {'triangles': tri, 'shapes': 96000 // tri, 'unique': 1}) for tri in (12, 96, 960, 9600)),
    'lights': (
        *_each('point', (0, 1, 4, 16, 64), 'lights', light_kind='point'),
        *_each('spot', (1, 4, 16, 64), 'lights', light_kind='spot'),
        *_each('sun', (1, 4), 'lights', light_kind='directional'),
        # 64 lights that each reach a few metres: a fragment is lit by the few it is near.
        ('point64-near', {'lights': 64, 'light_kind': 'point', 'light_radius': 4.0}),
        ('spot64-near', {'lights': 64, 'light_kind': 'spot', 'light_radius': 4.0}),
    ),
    'shadows': (
        ('sun1', {'lights': 1, 'light_kind': 'directional', 'shadows': True}),
        ('sun1-moving100', {'lights': 1, 'light_kind': 'directional', 'shadows': True, 'moving': 100}),
        ('point1', {'lights': 1, 'light_kind': 'point', 'shadows': True}),
        ('point4', {'lights': 4, 'light_kind': 'point', 'shadows': True}),
        ('point4-moving100', {'lights': 4, 'light_kind': 'point', 'shadows': True, 'moving': 100}),
        ('spot4', {'lights': 4, 'light_kind': 'spot', 'shadows': True}),
        ('point16', {'lights': 16, 'light_kind': 'point', 'shadows': True}),
        ('default-point1', {'lights': 1, 'light_kind': 'point', 'default_shadows': True}),
    ),
    'transparency': (
        *_each('blend', (0.0, 0.1, 0.5), 'blend'),
        *_each('mask', (0.1, 0.5), 'mask'),
    ),
    'materials': (
        *_each('m', (1, 10, 100, 1000), 'materials'),
        *_each('tex', (1, 10, 100, 1000), 'materials', textured=True),
        ('tex1000-static', {'materials': 1000, 'textured': True, 'static': True}),
    ),
    'moving': _each('n', (0, 10, 100, 400), 'moving'),
    'figures': _each('f', (1, 10, 50, 200), 'figures', shapes=100),
    'particles': (
        ('e1', {'emitters': 1}), ('e10', {'emitters': 10}), ('e50', {'emitters': 50}),
        ('e1x5000', {'emitters': 1, 'particles': 5000}), ('e10x2000', {'emitters': 10, 'particles': 2000}),
    ),
    'overdraw': (
        *tuple(('opaque%d' % n, {'layers': n}) for n in (4, 16)),
        *tuple(('blend%d' % n, {'layers': n, 'layers_blend': True}) for n in (4, 16, 64)),
        ('room', {'room': True}),
    ),
    'tiny': (
        ('cube', {'tiny': True}),
        ('cube-shadows', {'tiny': True, 'default_shadows': True}),
    ),
    'reflections': (
        ('mirror1', {'mirrors': 1}), ('mirror4', {'mirrors': 4}),
        ('probe-grid', {'probe_grid': True}), ('scene-probe-grid', {'scene_probe_grid': True}),
    ),
    # A cube and a light, with the passes on one at a time and all together.
    'screen': (
        ('none', {'tiny': True}),
        *tuple((name, {'tiny': True, 'screen': (name,)}) for name in ('ssr', 'ao', 'bloom', 'taa', 'taau')),
        ('all', {'tiny': True, 'screen': ('ssr', 'ao', 'bloom', 'taau')}),
        ('all-field', {'screen': ('ssr', 'ao', 'bloom', 'taau')}),
    ),
}
#: The scene every axis is read against: the defaults.
REFERENCE: tuple[str, dict[str, Any]] = ('default', {})
#: What each screen-space name sets in the environment.
SCREEN_ENVIRONMENT = {'ssr': {'OPENGLCONTEXT_SSR': '1'}, 'ao': {'OPENGLCONTEXT_AO': 'gtao'}, 'bloom': {'OPENGLCONTEXT_BLOOM': '1'},
                      'taa': {'OPENGLCONTEXT_TAA': 'taa'}, 'taau': {'OPENGLCONTEXT_TAA': 'taau', 'OPENGLCONTEXT_RENDER_SCALE': '0.5'}}
#: The settings every scene is drawn with unless the scene turns them on.
OFF_ENVIRONMENT = {'OPENGLCONTEXT_SSR': '0', 'OPENGLCONTEXT_AO': 'off', 'OPENGLCONTEXT_BLOOM': '0', 'OPENGLCONTEXT_TAA': 'off'}


def scene_names() -> list[tuple[str, str]]:
    """Every ``(axis, label)``, the reference first."""
    return [('reference', REFERENCE[0]), *((axis, label) for axis, scenes in AXES.items() for label, _ in scenes)]


def params_for(axis: str, label: str) -> Params:
    """The :class:`Params` of the scene ``label`` on ``axis``; the defaults for the reference."""
    if axis == 'reference':
        return Params()
    for name, changes in AXES[axis]:
        if name == label:
            return dataclasses.replace(Params(), **changes)
    raise KeyError('axis %s has no scene %r; it has %s' % (axis, label, ', '.join(name for name, _ in AXES[axis])))


def sphere_dimensions(triangles: int) -> tuple[int, int]:
    """The ``(rings, segments)`` of the sphere with the number of triangles nearest ``triangles``, at least 4.

    A sphere of ``rings`` bands of ``segments`` has ``2 * segments * (rings - 1)`` triangles: a fan at each pole and two a quad between.
    Segments are at least rings and at most twice the rings, so the shape stays round.
    """
    best = (2, 3)
    best_error = abs(6 - triangles)
    for rings in range(2, 400):
        for segments in range(max(3, rings), 2 * rings + 1):
            error = abs(2 * segments * (rings - 1) - triangles)
            if error < best_error:
                best, best_error = (rings, segments), error
    return best


def sphere_arrays(triangles: int, seed: int, roughness: float = 0.06) -> tuple[Any, Any, Any, Any]:
    """``(positions, normals, indices, texcoords)`` of a unit sphere of about ``triangles`` triangles, its radius varied by ``roughness`` from ``seed``.

    Two meshes of different seeds share no vertex data, so a renderer that merges meshes by content does not merge them.
    """
    import numpy as np
    rings, segments = sphere_dimensions(triangles)
    rng = np.random.default_rng(seed)
    phases = rng.uniform(0.0, 2.0 * math.pi, 3)
    rows = []
    for ring in range(1, rings):
        polar = math.pi * ring / rings
        for segment in range(segments):
            azimuth = 2.0 * math.pi * segment / segments
            rows.append((math.sin(polar) * math.cos(azimuth), math.cos(polar), math.sin(polar) * math.sin(azimuth)))
    directions = np.array([(0.0, 1.0, 0.0), *rows, (0.0, -1.0, 0.0)], 'f')
    coordinates = np.array([(0.5, 0.0), *((((segment / segments) % 1.0), ring / rings) for ring in range(1, rings) for segment in range(segments)), (0.5, 1.0)], 'f')
    wobble = 1.0 + roughness * np.sin(directions[:, 0] * 3.0 + phases[0]) * np.cos(directions[:, 1] * 2.0 + phases[1]) * np.sin(directions[:, 2] * 4.0 + phases[2])
    positions = (directions * wobble[:, None]).astype('f')
    top, bottom = 0, len(directions) - 1
    indices: list[tuple[int, int, int]] = []

    def at(ring: int, segment: int) -> int:
        return 1 + (ring - 1) * segments + segment % segments

    for segment in range(segments):
        indices.append((top, at(1, segment + 1), at(1, segment)))
        indices.append((bottom, at(rings - 1, segment), at(rings - 1, segment + 1)))
    for ring in range(1, rings - 1):
        for segment in range(segments):
            a, b, c, d = at(ring, segment), at(ring, segment + 1), at(ring + 1, segment), at(ring + 1, segment + 1)
            indices.append((a, b, c))
            indices.append((b, d, c))
    return positions, directions.astype('f'), np.array(indices, np.uint32).reshape(-1), coordinates


def layout(count: int, seed: int = 7) -> list[tuple[float, float, float, float]]:
    """``(x, y, z, radius)`` of ``count`` shapes standing on a square of side ``2 * FIELD``, in a jittered grid.

    The spacing follows the count, and a shape's radius is 0.42 of it, so the field fills the same part of the picture whether it has
    ten shapes or ten thousand.
    """
    import numpy as np
    columns = max(1, math.ceil(math.sqrt(count)))
    spacing = 2.0 * FIELD / columns
    radius = 0.42 * spacing
    rng = np.random.default_rng(seed)
    places = []
    for number in range(count):
        row, column = divmod(number, columns)
        x = -FIELD + (column + 0.5) * spacing
        z = -FIELD + (row + 0.5) * spacing
        jitter = rng.uniform(-0.05, 0.05, 2) * spacing
        places.append((x + float(jitter[0]), radius * (1.0 + float(rng.uniform(0.0, 0.3))), z + float(jitter[1]), radius))
    return places


def share_of(index: int, fraction: float) -> bool:
    """Whether the shape numbered ``index`` is in the first ``fraction`` of a run of shapes: even spacing, no randomness."""
    return math.floor((index + 1) * fraction) > math.floor(index * fraction)


def _colour(number: int) -> tuple[float, float, float]:
    """A colour for material ``number``: the hue steps round the wheel by the golden ratio, so any prefix of them is spread."""
    import colorsys
    return colorsys.hsv_to_rgb((number * 0.618034) % 1.0, 0.55, 0.85)


def _texture_image(number: int, cutout: bool = False) -> Any:
    """A 64 by 64 picture of its own for ``number``: noise round a colour, or with ``cutout`` a disc on a transparent ground."""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(1000 + number)
    base = np.array(_colour(number)) * 255.0
    pixels = np.clip(base + rng.normal(0.0, 24.0, (64, 64, 3)), 0, 255).astype(np.uint8)
    if not cutout:
        return Image.fromarray(pixels, 'RGB')
    yy, xx = np.mgrid[0:64, 0:64]
    alpha = (((xx - 31.5) ** 2 + (yy - 31.5) ** 2) < 28.0 ** 2) & (((xx // 8 + yy // 8) % 2) == 0) | (((xx - 31.5) ** 2 + (yy - 31.5) ** 2) < 10.0 ** 2)
    return Image.fromarray(np.dstack([pixels, (alpha * 255).astype(np.uint8)]), 'RGBA')


@dataclasses.dataclass
class Built:
    """A scene ready to draw: its nodes, the call that moves it, the environment it needs and what it holds."""

    children: list[Any]
    update: Callable[[int, float], None]
    environment: dict[str, str]
    summary: dict[str, Any]


def environment_for(params: Params) -> dict[str, str]:
    """The ``OPENGLCONTEXT_*`` settings the scene is drawn with."""
    environment = dict(OFF_ENVIRONMENT)
    environment['OPENGLCONTEXT_SHADOWS'] = '1' if (params.shadows or params.default_shadows) else '0'
    for name in params.screen:
        environment.update(SCREEN_ENVIRONMENT[name])
    if params.scene_probe_grid:
        environment['OPENGLCONTEXT_SCENE_PROBE_GRID'] = '1'
    if params.probe_grid:
        environment['OPENGLCONTEXT_PROBE_GRID'] = '1'
    return environment


def build(params: Params) -> Built:
    """The nodes of the scene ``params`` describes.  Needs the engine, not a window."""
    import numpy as np
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.scenegraph.imagedata import ImageDataTexture
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
    Appearance, Shape, Transform = basenodes.Appearance, basenodes.Shape, basenodes.Transform

    viewpoint = basenodes.Viewpoint(position=CAMERA, orientation=(1.0, 0.0, 0.0, PITCH))
    children: list[Any] = [viewpoint, basenodes.NavigationInfo(headlight=False)]
    if params.room:
        centre = (0.0, 0.0, 0.0)
        wall = Appearance(material=PhysicalMaterial(baseColor=(0.55, 0.5, 0.45), metallic=0.0, roughness=0.8))
        reach, height = FIELD + 12.0, 26.0
        for size, at in (((2 * reach, 0.4, 2 * reach), (0.0, -0.2, 0.0)), ((2 * reach, 0.4, 2 * reach), (0.0, height, 0.0)),
                         ((0.4, height, 2 * reach), (-reach, height / 2, 0.0)), ((0.4, height, 2 * reach), (reach, height / 2, 0.0)),
                         ((2 * reach, height, 0.4), (0.0, height / 2, -reach)), ((2 * reach, height, 0.4), (0.0, height / 2, reach))):
            children.append(Transform(translation=tuple(centre[i] + at[i] for i in range(3)), children=[Shape(appearance=wall, geometry=basenodes.Box(size=size))]))
    else:
        ground = Appearance(material=PhysicalMaterial(baseColor=(0.35, 0.33, 0.3), metallic=0.0, roughness=0.9))
        children.append(Transform(translation=(0.0, -0.2, 0.0), children=[Shape(appearance=ground, geometry=basenodes.Box(size=(2 * FIELD + 8.0, 0.4, 2 * FIELD + 8.0)))]))

    moving: list[tuple[Any, tuple[float, float, float], float]] = []
    shape_count = 0
    triangle_total = 0
    if params.tiny:
        cube = Appearance(material=PhysicalMaterial(baseColor=(0.7, 0.45, 0.3), metallic=0.0, roughness=0.5))
        children.append(Transform(translation=(0.0, 1.0, 0.0), children=[Shape(appearance=cube, geometry=basenodes.Box(size=(2.0, 2.0, 2.0)))]))
        shape_count, triangle_total = 1, 12
    else:
        meshes = [PBRMesh(**dict(zip(('positions', 'normals', 'indices', 'texcoords'), sphere_arrays(params.triangles, seed), strict=True)))
                  for seed in range(max(1, min(params.unique, params.shapes)))]
        for mesh in meshes:
            mesh.static = params.static
        appearances: dict[tuple[int, str], Any] = {}
        textures: dict[tuple[int, bool], Any] = {}

        def appearance_for(index: int) -> Any:
            material = index % max(1, params.materials)
            kind = 'blend' if share_of(index, params.blend) else 'mask' if share_of(index, params.mask) else 'opaque'
            held = appearances.get((material, kind))
            if held is None:
                colour = _colour(material)
                options: dict[str, Any] = {'baseColor': colour, 'metallic': 0.1, 'roughness': 0.5}
                if kind == 'blend':
                    options['transparency'] = 0.4
                if params.textured or kind == 'mask':
                    cut = kind == 'mask'
                    key = (material if params.textured else 0, cut)
                    if key not in textures:
                        textures[key] = ImageDataTexture(image=_texture_image(key[0], cut))
                    options['baseTexture'] = textures[key]
                held = Appearance(material=PhysicalMaterial(**options))
                if kind == 'blend':
                    held.alphaMode = 'BLEND'
                elif kind == 'mask':
                    held.alphaMode = 'MASK'
                    held.alphaCutoff = 0.5
                appearances[(material, kind)] = held
            return held

        for index, (x, y, z, radius) in enumerate(layout(params.shapes)):
            node = Transform(translation=(x, y, z), scale=(radius, radius, radius),
                             children=[Shape(appearance=appearance_for(index), geometry=meshes[index % len(meshes)])])
            children.append(node)
            if index < params.moving:
                moving.append((node, (x, y, z), 0.25 * radius))
        shape_count = params.shapes
        triangle_total = params.shapes * 2 * sphere_dimensions(params.triangles)[1] * (sphere_dimensions(params.triangles)[0] - 1)

    children.extend(_lights(params, basenodes))

    figures: list[Any] = []
    if params.figures:
        helper = _load_figure_helper()
        document = helper.figure_document()
        for number in range(params.figures):
            model = helper.figure_model(document)
            model.play(helper.IDLE)
            columns = max(1, math.ceil(math.sqrt(params.figures)))
            row, column = divmod(number, columns)
            spacing = 2.0 * FIELD / columns
            children.append(Transform(translation=(-FIELD + (column + 0.5) * spacing, 0.0, -FIELD + (row + 0.5) * spacing), children=[model.group]))
            figures.append(model)

    if params.emitters:
        from OpenGLContext.scenegraph import particles
        columns = max(1, math.ceil(math.sqrt(params.emitters)))
        for number in range(params.emitters):
            row, column = divmod(number, columns)
            spacing = 2.0 * FIELD / columns
            children.append(Transform(translation=(-FIELD + (column + 0.5) * spacing, 0.5, -FIELD + (row + 0.5) * spacing),
                                      children=[particles.preset('fire', maxParticles=params.particles)]))

    if params.mirrors:
        from OpenGLContext.scenegraph.reflector import PlanarReflector
        for number in range(params.mirrors):
            glass = Appearance(material=PhysicalMaterial(baseColor=(0.9, 0.9, 0.95), metallic=1.0, roughness=0.02, reflector=PlanarReflector()))
            children.append(Transform(translation=(-FIELD * 0.6 + number * 6.0, 3.5, FIELD * 0.4),
                                      children=[Shape(appearance=glass, geometry=basenodes.Box(size=(5.0, 7.0, 0.1)))]))

    if params.probe_grid:
        from OpenGLContext.scenegraph.lightprobegrid import LightProbeGrid
        children.append(LightProbeGrid(center=(0.0, 4.0, 0.0), size=(2 * FIELD, 8.0, 2 * FIELD), resolution=(8.0, 3.0, 8.0)))

    if params.layers:
        children.extend(_layers(params, basenodes, PhysicalMaterial, Appearance, Shape))

    def update(frame: int, dt: float) -> None:
        seconds = frame * dt
        if params.camera == 'sway':
            viewpoint.position = (CAMERA[0] + 0.5 * math.sin(seconds * 1.1), CAMERA[1] + 0.2 * math.sin(seconds * 0.7), CAMERA[2])
        for number, (node, (x, y, z), amplitude) in enumerate(moving):
            node.translation = (x, y + amplitude * (1.0 + math.sin(seconds * 2.0 + number)), z)
        for model in figures:
            model.update(dt)

    summary = {'shapes': shape_count, 'triangles': int(triangle_total), 'unique': 1 if params.tiny else max(1, min(params.unique, params.shapes)),
               'moving': len(moving), 'figures': len(figures)}
    return Built(children, update, environment_for(params), summary)


def _lights(params: Params, basenodes: Any) -> list[Any]:
    """The scene's lights, spread round the field so no two are the same."""
    import numpy as np
    count = 1 if params.tiny else params.lights
    shadows = params.shadows
    lights: list[Any] = []
    if count == 0:
        return lights
    rng = np.random.default_rng(11)
    share = 1.0 / math.sqrt(count)
    options: dict[str, Any] = {} if params.default_shadows else {'shadows': shadows}
    for number in range(count):
        angle = 2.0 * math.pi * number / count
        if params.light_kind == 'directional' or params.tiny:
            lights.append(basenodes.DirectionalLight(direction=(-0.4 + 0.2 * math.cos(angle), -1.0, -0.5 + 0.2 * math.sin(angle)), intensity=2.0 * share, **options))
            continue
        ring = 0.7 * FIELD * (0.3 + 0.7 * float(rng.uniform()))
        at = (ring * math.cos(angle), 5.0 + 4.0 * float(rng.uniform()), ring * math.sin(angle))
        colour = (1.0, 0.9 - 0.2 * float(rng.uniform()), 0.7)
        if params.light_kind == 'point':
            lights.append(basenodes.PointLight(location=at, color=colour, intensity=12.0 * share, radius=params.light_radius, **options))
        else:
            lights.append(basenodes.SpotLight(location=at, direction=(0.0, -1.0, 0.0), color=colour, intensity=20.0 * share, radius=params.light_radius,
                                              cutOffAngle=0.9, beamWidth=0.5, **options))
    return lights


def _layers(params: Params, basenodes: Any, material_class: Any, appearance_class: Any, shape_class: Any) -> list[Any]:
    """``params.layers`` quads that each cover the whole picture, in front of the camera and 0.05 m apart, drawn back to front."""
    quads = []
    for number in range(params.layers):
        distance = 1.0 + 0.05 * (params.layers - number)
        extent = 3.0 * distance
        options: dict[str, Any] = {'baseColor': (0.2 + 0.6 * ((number * 0.37) % 1.0), 0.4, 0.8 - 0.5 * ((number * 0.21) % 1.0)), 'metallic': 0.0, 'roughness': 0.7}
        if params.layers_blend:
            options['transparency'] = 0.5
        look = appearance_class(material=material_class(**options))
        if params.layers_blend:
            look.alphaMode = 'BLEND'
        quads.append(basenodes.Transform(
            translation=CAMERA, rotation=(1.0, 0.0, 0.0, PITCH),
            children=[basenodes.Transform(translation=(0.0, 0.0, -distance), children=[shape_class(appearance=look, geometry=basenodes.Box(size=(extent * 1.8, extent, 0.005)))])]))
    return quads


def _load_figure_helper() -> Any:
    """``tests/helpers/rigged_figure.py`` of the checkout this script is in, which builds a skinned figure in memory."""
    import importlib.util
    path = Path(__file__).resolve().parents[1] / 'tests' / 'helpers' / 'rigged_figure.py'
    spec = importlib.util.spec_from_file_location('sweep_rigged_figure', path)
    if spec is None or spec.loader is None:
        raise SystemExit('no figure builder at %s' % path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------------------------------------------------------------
# What the numbers are.

def percentile(ordered: Sequence[float], share: float) -> float:
    """The value at ``share`` (0 to 1) of an ascending list, by nearest rank."""
    return ordered[min(len(ordered) - 1, max(0, int(math.ceil(share * len(ordered))) - 1))]


def summarise(*, blocks: Sequence[float], draws: Sequence[float], updates: Sequence[float], cpu_seconds: float, frames: int, gpu: Sequence[float]) -> dict[str, Any]:
    """The report's timings, milliseconds a frame, from the timed run.

    ``blocks`` are the time per frame of each block of :data:`BLOCK`; ``draws`` and ``updates`` the milliseconds of each frame's
    ``OnDraw`` and scene update on the main thread; ``cpu_seconds`` the process's CPU time over ``frames`` frames; ``gpu`` the GPU
    milliseconds the device reported.
    """
    if not blocks or not draws:
        raise ValueError('no frames were timed')
    ordered = sorted(blocks)
    report: dict[str, Any] = {
        'frame': round(statistics.median(blocks), 3), 'frame_min': round(ordered[0], 3), 'frame_max': round(ordered[-1], 3),
        'frame_p90': round(percentile(ordered, 0.9), 3),
        'cpu': round(cpu_seconds * 1000.0 / max(1, frames), 3), 'draw': round(statistics.median(draws), 3), 'update': round(statistics.median(updates), 3),
        'frames': frames,
    }
    if gpu:
        report['gpu'] = round(statistics.median(gpu), 3)
        report['gpu_p95'] = round(percentile(sorted(gpu), 0.95), 3)
    return report


def compare(base: Sequence[float], head: Sequence[float]) -> Optional[float]:
    """The change from the median of ``base`` to the median of ``head``, in per cent; None where either has none."""
    if not base or not head:
        return None
    first = statistics.median(base)
    if first <= 0.0:
        return None
    return round((statistics.median(head) - first) * 100.0 / first, 1)


# ---------------------------------------------------------------------------------------------------------------------------------
# The worker: one scene, in the process that draws it.

class GpuClock:
    """The GPU milliseconds of each frame, read a few frames late without waiting.

    On GL the frame is between two ``GL_TIME_ELAPSED`` queries.  On Vulkan it is the span the quality ladder's timer stamps, and a
    device with no such timer reports none.
    """

    RING = 8

    def __init__(self, api: str, context: Any) -> None:
        self.api = api
        self.samples: list[float] = []
        self._turn = 0
        self._open = False
        self._read = 0
        self._timer: Any = None
        if api == 'vulkan':
            try:
                from OpenGLContext.passes import webgpuquality
            except ImportError:
                return
            self._timer = context.windowsystem.device.create_timer()
            clock = self
            started, stopped = webgpuquality.QualityPacer.start, webgpuquality.QualityPacer.stop

            def start(pacer: Any, frame: Any) -> None:
                started(pacer, frame)
                if clock._timer is not None and clock._timer.idle:
                    frame.stamp(clock._timer, 0)
                    clock._open = True

            def stop(pacer: Any, frame: Any, scale: float) -> None:
                stopped(pacer, frame, scale)
                if clock._open:
                    clock._open = False
                    frame.stamp(clock._timer, 1)
                    frame.resolve(clock._timer, None)

            webgpuquality.QualityPacer.start, webgpuquality.QualityPacer.stop = start, stop  # type: ignore[method-assign,assignment]  # the sweep swaps the methods on the class
        else:
            from OpenGL import GL
            self._gl = GL
            self._queries = [int(v) for v in GL.glGenQueries(self.RING)]
            self._pending: list[bool] = [False] * self.RING

    def begin(self) -> None:
        if self.api == 'vulkan':
            return
        slot = self._turn % self.RING
        if self._pending[slot]:
            self.samples.append(float(self._gl.glGetQueryObjectuiv(self._queries[slot], self._gl.GL_QUERY_RESULT)) / 1e6)
        self._reserve('reserve')
        self._gl.glBeginQuery(self._gl.GL_TIME_ELAPSED, self._queries[slot])
        self._pending[slot] = True

    def end(self) -> None:
        if self.api == 'vulkan':
            timer = self._timer
            if timer is not None:
                timer.poll()
                if timer.reading != self._read and timer.milliseconds is not None:
                    self._read = timer.reading
                    self.samples.append(float(timer.milliseconds))
            return
        self._gl.glEndQuery(self._gl.GL_TIME_ELAPSED)
        self._reserve('unreserve')
        self._turn += 1

    @staticmethod
    def _reserve(call: str) -> None:
        """Tell the engine's own timers a query is running, in the trees whose GpuTimer takes the call."""
        try:
            from OpenGLContext.passes.gputimer import GpuTimer
        except ImportError:
            return
        getattr(GpuTimer, call, lambda: None)()


@contextlib.contextmanager
def counted_compiles(api: str) -> Iterator[dict[str, float]]:
    """Counts the GL shaders compiled and programs linked in the body, as ``shaders`` and ``programs``.  Vulkan has no such calls to count."""
    counts = {'shaders': 0.0, 'programs': 0.0}
    if api != 'gl':
        yield counts
        return
    from OpenGLContext.testing.stillframe import counting_gl
    with counting_gl(('glCompileShader', 'glLinkProgram')) as work:
        try:
            yield counts
        finally:
            counts['shaders'] = float(work.calls['glCompileShader'])
            counts['programs'] = float(work.calls['glLinkProgram'])


def worker(spec: Mapping[str, Any]) -> int:
    """Draw the scene the spec names, time its frames and print the report line."""
    started = time.perf_counter()
    import numpy as np  # the engine imports it; imported here so the import time below is the engine's own
    imported = time.perf_counter()
    import OpenGLContext
    from OpenGLContext.processexit import flush_and_exit
    from OpenGLContext.testing.scenes import scene_context
    api, size = str(spec['api']), str(spec['size'])
    width, height = (int(v) for v in size.split('x'))
    params = params_for(str(spec['axis']), str(spec['label']))
    settle, length, minimum = float(spec['settle']), float(spec['seconds']), int(spec['min_frames'])
    engine_imported = time.perf_counter()
    built = build(params)
    built_at = time.perf_counter()
    dt = 1.0 / 60.0
    draws: list[float] = []
    updates: list[float] = []
    blocks: list[float] = []
    report: dict[str, Any] = {}
    with scene_context(built.children, size=(width, height), api=api, environment=built.environment) as context:
        with counted_compiles(api) as compiles:
            made = time.perf_counter()
            if api == 'vulkan':
                wait = context.windowsystem.device.wait_idle
            else:
                from OpenGL.GL import glFinish as wait
            clock = GpuClock(api, context)
            built.update(0, dt)
            context.OnDraw(force=1)
            wait()
            first = time.perf_counter()
            frame = 1
            while frame < WARMUP_FRAMES or time.perf_counter() - first < settle:
                built.update(frame, dt)
                context.OnDraw(force=1)
                frame += 1
            wait()
            clock.samples.clear()
            cpu_start = time.process_time()
            run_start = block_start = time.perf_counter()
            timed = 0
            while time.perf_counter() - run_start < length or timed < minimum:
                a = time.perf_counter()
                built.update(frame, dt)
                b = time.perf_counter()
                clock.begin()
                context.OnDraw(force=1)
                c = time.perf_counter()
                clock.end()
                updates.append((b - a) * 1000.0)
                draws.append((c - b) * 1000.0)
                frame += 1
                timed += 1
                if timed % BLOCK == 0:
                    wait()
                    now = time.perf_counter()
                    blocks.append((now - block_start) * 1000.0 / BLOCK)
                    block_start = now
            wait()
            cpu_seconds = time.process_time() - cpu_start
            stats = context.renderStats
            if api == 'vulkan':
                device = str(context.windowsystem.device.description)
            else:
                from OpenGL.GL import GL_RENDERER, glGetString
                device = glGetString(GL_RENDERER).decode()
            counts = {name: int(getattr(stats, name, 0) or 0) for name in ('shapes', 'draws', 'instances', 'instanceGroups')}
            if spec.get('capture'):
                from PIL import Image
                from OpenGLContext.testing.scenes import drawn_image
                Image.fromarray(np.asarray(drawn_image(context))).save(str(spec['capture']))
    report = summarise(blocks=blocks, draws=draws, updates=updates, cpu_seconds=cpu_seconds, frames=timed, gpu=clock.samples)
    report.update({
        'gpu_device': device, 'engine': os.path.dirname(os.path.dirname(os.path.abspath(OpenGLContext.__file__))), 'scene': built.summary, 'counts': counts,
        'first_frame_s': round(first - made, 3), 'context_s': round(made - built_at, 3), 'build_s': round(built_at - engine_imported, 3),
        'import_s': round(engine_imported - imported, 3), 'startup_s': round(first - started, 3),
        'compiled_shaders': int(compiles['shaders']), 'linked_programs': int(compiles['programs']),
    })
    print(REPORT + json.dumps(report), flush=True)
    flush_and_exit(0)
    return 0


# ---------------------------------------------------------------------------------------------------------------------------------
# The runner: one process a measurement, alternating trees.

@dataclasses.dataclass(frozen=True)
class Case:
    """One measurement: a scene on an API at a size."""

    axis: str
    label: str
    api: str
    size: str = SIZE

    def name(self) -> str:
        return '%s/%s %s %s' % (self.axis, self.label, self.api, self.size)


def cases(axes: Sequence[str], apis: Sequence[str], sizes: Sequence[str], scenes: Sequence[str] = ()) -> list[Case]:
    """The cases of a run: the reference, then every scene of each axis in ``axes``, then the ``AXIS/LABEL`` scenes, on each API at each size.

    A run that names ``scenes`` and no axes leaves the reference out.
    """
    chosen = [('reference', REFERENCE[0])] if axes or not scenes else []
    for axis in axes:
        if axis not in AXES:
            raise ValueError('the axes are %s, not %r' % (', '.join(AXES), axis))
        chosen.extend((axis, label) for label, _ in AXES[axis])
    for scene in scenes:
        axis, _, label = scene.partition('/')
        if axis not in AXES or label not in dict(AXES[axis]):
            raise ValueError('a scene is AXIS/LABEL, one of %s; not %r' % (', '.join('%s/%s' % pair for pair in scene_names()), scene))
        chosen.append((axis, label))
    return [Case(axis, label, api, size) for size in sizes for api in apis for axis, label in chosen]


def child_environment(base: Mapping[str, str], api: str, tree: str, system: str, ladder_target: str = PINNED_TARGET) -> dict[str, str]:
    """The environment a measuring process runs in.

    ``tree`` is the ``PYTHONPATH``.  The quality ladder is pinned by a target of ``ladder_target`` milliseconds.  Linux gives GL the EGL
    window system on no display, and Windows the WGL pbuffer; Vulkan draws on its own offscreen window system on both.
    """
    if api not in APIS:
        raise ValueError('the APIs are %s, not %r' % (', '.join(APIS), api))
    environment = dict(base)
    environment['PYTHONPATH'] = tree
    environment['OPENGLCONTEXT_API'] = api
    environment['OPENGLCONTEXT_QUALITY_TARGET_MS'] = ladder_target
    environment['OPENGLCONTEXT_TEST_WINDOWING'] = 'offscreen'
    if api == 'gl' and system == 'linux':
        environment.update({'EGL_PLATFORM': 'surfaceless', 'PYOPENGL_PLATFORM': 'egl', 'OPENGLCONTEXT_BACKEND': 'egl'})
    else:
        environment['OPENGLCONTEXT_BACKEND'] = 'offscreen'
    if system == 'linux':
        environment.pop('WAYLAND_DISPLAY', None)
        environment.pop('DISPLAY', None)
    return environment


def parse_trees(items: Sequence[str]) -> list[tuple[str, str]]:
    """``(label, PYTHONPATH)`` from ``LABEL=PATH[:PATH...]`` items; the checkout this script is in, as ``here``, where there are none."""
    if not items:
        here = str(Path(__file__).resolve().parents[1])
        return [('here', os.pathsep.join(filter(None, [here, os.environ.get('PYTHONPATH', '')])))]
    trees = []
    for item in items:
        label, separator, path = item.partition('=')
        if not separator or not label or not path:
            raise ValueError('a tree is LABEL=PATH[:PATH...], not %r' % item)
        trees.append((label, path))
    if len({label for label, _ in trees}) != len(trees):
        raise ValueError('two trees have one label: %s' % ', '.join(label for label, _ in trees))
    return trees


def gpu_busy() -> Optional[float]:
    """The busiest GPU's share of time busy, in per cent, from ``gpu_busy_percent`` of a Linux AMD card or ``nvidia-smi``; None where neither answers."""
    readings: list[float] = []
    for path in Path('/sys/class/drm').glob('card*/device/gpu_busy_percent'):
        with contextlib.suppress(OSError, ValueError):
            readings.append(float(path.read_text().strip()))
    if not readings:
        with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
            done = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu', '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=10, check=False)
            readings = [float(line) for line in done.stdout.split() if line.strip()]
    return max(readings) if readings else None


def quiet_gpu(wait: float, limit: float = 5.0) -> Optional[float]:
    """Wait up to ``wait`` seconds for the GPU to read ``limit`` per cent busy or less; the last reading."""
    deadline = time.monotonic() + wait
    reading = gpu_busy()
    while reading is not None and reading > limit and time.monotonic() < deadline:
        time.sleep(1.0)
        reading = gpu_busy()
    return reading


@contextlib.contextmanager
def held(path: Optional[str]) -> Iterator[None]:
    """The exclusive lock on the file ``path`` for the body; none where ``path`` is empty or the platform has no file locks."""
    if not path:
        yield
        return
    try:
        import fcntl
    except ImportError:
        yield
        return
    with open(path, 'a+') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


#: The cases already pictured, so a capture is made once per case and tree.
_CAPTURED: dict[tuple[Case, str], bool] = {}


def run_case(case: Case, label: str, tree: str, options: argparse.Namespace) -> dict[str, Any]:
    """Measure ``case`` in a process of its own with ``tree`` on the path, holding the lock; its report, or ``{'error': text}``."""
    environment = child_environment(os.environ, case.api, tree, 'linux' if sys.platform.startswith('linux') else sys.platform)
    for item in options.env:
        name, _, value = item.partition('=')
        environment[name] = value
    spec = {'axis': case.axis, 'label': case.label, 'api': case.api, 'size': case.size, 'settle': options.settle, 'seconds': options.seconds,
            'min_frames': options.min_frames}
    if options.capture_dir and not _CAPTURED.get((case, label)):
        Path(options.capture_dir).mkdir(parents=True, exist_ok=True)
        spec['capture'] = os.path.join(options.capture_dir, '%s-%s-%s-%s.png' % (case.axis, case.label, case.api, label))
        _CAPTURED[(case, label)] = True
    command = [sys.executable, os.path.abspath(__file__), '--worker', json.dumps(spec)]
    with held(options.lock):
        busy = quiet_gpu(options.busy_wait)
        started = time.monotonic()
        try:
            done = subprocess.run(command, env=environment, capture_output=True, text=True, timeout=options.timeout, check=False)
            output, errors, code = done.stdout, done.stderr, done.returncode
        except subprocess.TimeoutExpired as expired:
            output, errors, code = '', 'timed out after %.0f s: %s' % (options.timeout, (expired.stderr or b'')[-300:] if isinstance(expired.stderr, str) else ''), -1
    report: dict[str, Any] = {}
    for line in output.splitlines():
        if line.startswith(REPORT):
            with contextlib.suppress(ValueError):
                report = json.loads(line[len(REPORT):])
    if not report:
        tail = (errors or output).strip().splitlines()[-6:]
        report = {'error': 'exit %d: %s' % (code, ' | '.join(tail))}
    report.update({'tree': label, 'axis': case.axis, 'label': case.label, 'api': case.api, 'size': case.size, 'gpu_busy_before': busy,
                   'seconds_taken': round(time.monotonic() - started, 1)})
    return report




def table(rows: Sequence[Mapping[str, Any]], key: str = 'frame') -> str:
    """The reports as a table: a line a scene and API, ``key`` of each tree's median over its repeats, and the change from the first tree."""
    trees: list[str] = []
    grouped: dict[tuple[str, str, str, str], dict[str, list[float]]] = {}
    for row in rows:
        if 'error' in row or key not in row:
            continue
        if row['tree'] not in trees:
            trees.append(row['tree'])
        grouped.setdefault((row['axis'], row['label'], row['api'], row['size']), {}).setdefault(row['tree'], []).append(float(row[key]))
    lines = ['%-14s %-18s %-7s ' % ('axis', 'scene', 'api') + ' '.join('%10s' % tree for tree in trees) + ''.join('%12s' % ('%s/%s' % (tree, trees[0])) for tree in trees[1:])]
    for (axis, label, api, _size), by_tree in grouped.items():
        cells = ' '.join('%10s' % ('%.2f' % statistics.median(by_tree[tree]) if tree in by_tree else '-') for tree in trees)
        changes = ''.join('%12s' % ('%+.1f%%' % change if (change := compare(by_tree.get(trees[0], []), by_tree.get(tree, []))) is not None else '-') for tree in trees[1:])
        lines.append('%-14s %-18s %-7s %s%s' % (axis, label, api, cells, changes))
    return '\n'.join(lines)


def parser() -> argparse.ArgumentParser:
    """The command line."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', nargs='?', choices=('list', 'run', 'report'), help='the scenes, a measurement run, or the table of a run\'s file')
    parser.add_argument('file', nargs='?', help='report: the JSON lines file of a run')
    parser.add_argument('--axes', default=None, help='run: comma list of axes (default all, or none where --scenes is given: %s)' % ', '.join(AXES))
    parser.add_argument('--scenes', default='', help='run: comma list of AXIS/LABEL scenes; with no --axes the reference is left out')
    parser.add_argument('--apis', default='gl', help='run: comma list of gl, vulkan (default gl)')
    parser.add_argument('--sizes', default=SIZE, help='run: comma list of WIDTHxHEIGHT (default %(default)s)')
    parser.add_argument('--tree', action='append', default=[], metavar='LABEL=PATH', help='run: a PYTHONPATH to draw with; repeat to compare trees')
    parser.add_argument('--repeats', type=int, default=1, help='run: measurements of each case and tree, alternating the trees (default %(default)s)')
    parser.add_argument('--settle', type=float, default=6.0, help='seconds of frames before timing starts (default %(default)s)')
    parser.add_argument('--seconds', type=float, default=5.0, help='seconds of frames timed (default %(default)s)')
    parser.add_argument('--min-frames', type=int, default=60, help='frames timed at the least (default %(default)s)')
    parser.add_argument('--env', action='append', default=[], metavar='NAME=VALUE', help='run: an environment variable for every measurement')
    parser.add_argument('--key', default='frame', help='report: the field to tabulate (frame, cpu, gpu, draw, update, startup_s, compiled; default %(default)s)')
    parser.add_argument('--lock', default='/tmp/gpu.lock' if os.name == 'posix' else None, help='the file locked while a measurement runs (default %(default)s; "" for none)')
    parser.add_argument('--busy-wait', type=float, default=60.0, help='seconds to wait for the GPU to read idle (default %(default)s)')
    parser.add_argument('--timeout', type=float, default=600.0, help='seconds a measurement may take (default %(default)s)')
    parser.add_argument('--capture-dir', help='run: write the last frame of the first measurement of each case and tree to a PNG in this folder')
    parser.add_argument('--out', help='run: append each measurement as a JSON line to this file')
    parser.add_argument('--worker', help=argparse.SUPPRESS)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    options = parser().parse_args(argv)
    if options.worker:
        return worker(json.loads(options.worker))
    if options.command is None:
        parser().error('a command is needed: list, run or report')
    if options.command == 'list':
        for axis, label in scene_names():
            params = params_for(axis, label)
            print('%-14s %-18s %s' % (axis, label, ' '.join('%s=%s' % (key, value) for key, value in dataclasses.asdict(params).items()
                                                         if value != getattr(Params(), key))))
        return 0
    if options.command == 'report':
        if not options.file:
            raise SystemExit('report needs the file of a run')
        rows = [json.loads(line) for line in Path(options.file).read_text().splitlines() if line.strip()]
        print(table(rows, options.key))
        return 0
    trees = parse_trees(options.tree)
    scenes = [each for each in options.scenes.split(',') if each]
    axes = options.axes if options.axes is not None else ('' if scenes else ','.join(AXES))
    todo = cases([each for each in axes.split(',') if each], options.apis.split(','), options.sizes.split(','), scenes)
    out = open(options.out, 'a', encoding='utf-8') if options.out else None
    for number, case in enumerate(todo, 1):
        for repeat in range(options.repeats):
            for label, tree in trees:
                report = run_case(case, label, tree, options)
                report['repeat'] = repeat
                if out is not None:
                    out.write(json.dumps(report) + '\n')
                    out.flush()
                print('%3d/%d %-34s %-8s %s' % (number, len(todo), case.name(), label, report.get('error') or 'frame %.2f cpu %.2f gpu %s' % (report['frame'], report['cpu'], report.get('gpu'))), flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
