"""Baking a scene's static shapes into directional lightmaps.

::

    class Baker(Context):
        api = 'gl'
        windowSystemName = 'offscreen'
        renderer = 'pbr'
        def OnInit(self):
            self.sg = sceneGraph(children=[lamp, room, table])

    with Baker(size=(64, 64), ibl='off') as context:
        for baked in bake_lightmaps(context, [room, table], bounces=1):
            baked.install()

:func:`bake_lightmaps` gives each shape a :class:`~OpenGLContext.scenegraph.lightmap.Lightmap`. The
direct light of the scene's lamps is worked out for every texel, with shadows
(:func:`~OpenGLContext.passes.lightmapbake.direct_irradiance`). The light that arrives after
bouncing off other surfaces is read from radiance cubes captured at a coarse lattice of texels and
spread over the texels between. Each bounce draws the scene lit by the lightmaps the bounce before made:
:mod:`~OpenGLContext.passes.lightmapgpu` draws every face of a batch of cubes in one draw of each shape, and
:func:`capture_cubes` has the render pass draw the scene (through
:meth:`~OpenGLContext.passes.zonepass.ZonesMixin.requestMirrorProbe`), the first bounce lit by the scene's
lamps and the later ones by lightmaps with the lamps off. The arithmetic is
:mod:`OpenGLContext.passes.lightmapbake`; ``docs/lightmaps.rst`` has the limits.

The context needs the PBR pass. A scene capture reads its environment as the scene draws it, so a bake of
an enclosed room wants ``ibl='off'``: the sky's diffuse light reaches every surface of the scene
unshadowed, and a room baked under it holds that light. A GPU capture does not draw the environment; a sky the
background draws is seen by the captures through the openings it is visible through.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
from PIL import Image

from OpenGLContext.passes import lightmapbake, lightmapcoding, lightmapgpu
from OpenGLContext.scenegraph import nodepath
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.lightmap import Lightmap
from OpenGLContext.scenegraph.meshdata import geometry_arrays

__all__ = ['BakedShape', 'bake_lightmaps', 'bake_lights', 'capture_cubes', 'metered_exposure', 'scene_shapes', 'scene_solids']

log = logging.getLogger(__name__)

#: How far above a texel's surface its radiance cube is captured from, in the world's units.
CAPTURE_LIFT = 0.004

#: The near plane of a radiance cube. It is past :data:`CAPTURE_LIFT`, so the texel's own surface is not in the
#: picture, and short of half a texel, so a surface a texel from the texel's is.
CAPTURE_NEAR = 0.01

#: Frames a capture is given before it is given up.
#: The cubes :func:`capture_cubes` has one frame draw together.
CUBES_PER_FRAME = 16

FRAMES_PER_CAPTURE = 10


@dataclass
class BakedShape:
    """One shape's bake: the lightmap, and the geometry that carries its texture coordinates."""

    shape: Any
    lightmap: Lightmap
    #: The shape's geometry where it had a second set of texture coordinates, else a copy of it
    #: with the set the bake laid out (its vertices split along the charts).
    geometry: Any
    #: The layout generated for the shape; None where the shape brought its own coordinates.
    layout: Optional[lightmapbake.Layout]
    #: The texels some triangle covers: where each is in the atlas, its position and normal in the world.
    texels: lightmapbake.Texels
    #: The light each of those texels holds, a luminance in the lightmap's units (the irradiance on the
    #: texel's own normal, averaged over the colour channels).
    irradiance: np.ndarray = field(default_factory=lambda: np.zeros(0))

    @property
    def holds_light(self) -> bool:
        """Whether any texel of the lightmap holds light: an ambient value, or a direction image that leaves its zero byte (128)."""
        ambient = getattr(self.lightmap.texture, 'image', None)
        if ambient is not None and bool(np.asarray(ambient.convert('RGB')).any()):
            return True
        direction = getattr(getattr(self.lightmap, 'directionTexture', None), 'image', None)
        return direction is not None and bool((np.asarray(direction.convert('RGB')).astype(int) != 128).any())

    def install(self) -> None:
        """Draw the shape with its baked geometry and lightmap, on an appearance of its own."""
        self.shape.geometry = self.geometry
        self.lightmap.apply(self.shape)


def _nodes(nodes: Sequence[Any], parent: Any) -> Iterator[tuple[Any, Any]]:
    for node in nodes:
        path = parent + node
        yield node, path
        children = getattr(node, 'renderedChildren', None)
        if children is not None:
            yield from _nodes(children(), path)


def scene_shapes(root: Any) -> list[tuple[Any, np.ndarray]]:
    """Every shape under ``root`` that draws triangles, with the row-vector matrix that places it in the world."""
    found = []
    for node, path in _nodes([root], nodepath.NodePath([])):
        if getattr(node, 'geometry', None) is not None and geometry_arrays(node.geometry) is not None:
            found.append((node, np.asarray(path.transformMatrix(), dtype=np.float64)))
    return found


def scene_solids(placed: Iterable[tuple[Any, np.ndarray]], about: Optional[np.ndarray] = None) -> tuple[np.ndarray, np.ndarray]:
    """``(triangles, facing)`` of the shapes ``placed`` (the pairs :func:`scene_shapes` answers).

    ``triangles`` is ``(T, 3, 3)`` in the world and ``facing`` ``(T, 3)`` the unit direction each triangle's front looks
    along, from its vertex normals: the side it is lit on, which is not always the side its winding gives.

    ``about`` is points ``(P, 3)`` to be asked about. A geometry that is not ``solid`` and whose bounds hold every one of
    them is a room drawn from both sides about those points, whichever way its normals point: it has no back, so its
    triangles look along nought and no ray meets them from behind.
    """
    points = None if about is None else np.asarray(about, dtype=np.float64).reshape(-1, 3)
    occluders, fronts = [], []
    for shape, matrix in placed:
        positions, normals, triangles = _world(geometry_arrays(shape.geometry), matrix)
        occluders.append(positions[triangles])
        sides = normals[triangles].sum(axis=1)
        if (points is not None and len(points) and len(positions) and not getattr(shape.geometry, 'solid', True)
                and (positions.min(axis=0) <= points.min(axis=0)).all() and (positions.max(axis=0) >= points.max(axis=0)).all()):
            sides = np.zeros_like(sides)
        fronts.append(sides)
    solids = np.concatenate(occluders) if occluders else np.zeros((0, 3, 3))
    facing = np.concatenate(fronts) if fronts else np.zeros((0, 3))
    facing /= np.maximum(np.linalg.norm(facing, axis=1, keepdims=True), 1e-12)
    return solids, facing


def _triple(values: Any) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))


def bake_lights(root: Any) -> list[lightmapbake.BakeLight]:
    """The punctual lights under ``root`` that are on, as the baker reads them, in the world."""
    from OpenGLContext.passes.shaderpass import GLTF_ATTENUATION_FLOOR
    from OpenGLContext.scenegraph import light as lights
    found: list[lightmapbake.BakeLight] = []
    for node, path in _nodes([root], nodepath.NodePath([])):
        if not isinstance(node, (lights.DirectionalLight, lights.PointLight)) or not node.on:
            continue
        matrix = np.asarray(path.transformMatrix(), dtype=np.float64)
        colour = _triple([float(c) * float(node.intensity) for c in node.color])
        if isinstance(node, lights.DirectionalLight):
            aim = np.asarray(node.direction, dtype=np.float64) @ matrix[:3, :3]
            if np.linalg.norm(aim) > 0.0:
                found.append(lightmapbake.BakeLight('directional', colour, direction=_triple(aim / np.linalg.norm(aim))))
            continue
        where = np.append(np.asarray(node.location, dtype=np.float64), 1.0) @ matrix
        scale = float(max(np.linalg.norm(row) for row in matrix[:3, :3]))
        radius = float(node.radius)
        glTF = hasattr(node, '_gltf_range')
        common: dict[str, Any] = dict(
            position=_triple(where[:3]), attenuation=_triple(node.attenuation),
            floor=GLTF_ATTENUATION_FLOOR if glTF else 1.0,
            radius=radius * scale if np.isfinite(radius) else 0.0,
            range=float(getattr(node, '_gltf_range', 0.0)))
        if isinstance(node, lights.SpotLight):
            aim = np.asarray(node.direction, dtype=np.float64) @ matrix[:3, :3]
            if np.linalg.norm(aim) > 0.0:
                cutoff = float(node.cutOffAngle)
                found.append(lightmapbake.BakeLight(
                    'spot', colour, direction=_triple(aim / np.linalg.norm(aim)),
                    beam_width=float(getattr(node, 'beamWidth', cutoff)), cutoff=cutoff, **common))
        else:
            found.append(lightmapbake.BakeLight('point', colour, **common))
    return found


def capture_cubes(context: Any, centres: Any, size: int = 16,
                  frames_per_capture: int = FRAMES_PER_CAPTURE,
                  progress: Optional[Callable[[int, int], None]] = None,
                  per_frame: int = CUBES_PER_FRAME) -> np.ndarray:
    """The scene's radiance seen from each of ``centres``: ``(N, 6, size, size, 3)``, linear, in
    :mod:`~OpenGLContext.passes.mirrorprobe`'s face order.

    ``context`` is an open context whose pass captures probes. ``per_frame`` cubes are asked for
    at a time and drawn together by one frame, their faces views of one shared submission where the
    driver allows it; 1 draws a cube at a time. A capture that is not drawn within ``frames_per_capture``
    frames raises ``RuntimeError``.
    """
    from OpenGLContext.passes import renderpass
    renderpass.require_gl(context)
    context.OnDraw(force=1)
    flat = renderpass.current_pass()
    if flat is None or not hasattr(flat, 'requestMirrorProbe'):
        raise RuntimeError('the context drew no render pass that captures probes')
    out = np.zeros((len(centres), 6, size, size, 3), dtype=np.float32)
    per_frame = max(1, int(per_frame))
    held = flat.captureBatch, flat.captureNear
    # The cube a texel is captured from stands closer to its neighbours than a camera's near plane reaches.
    flat.captureBatch, flat.captureNear = per_frame, CAPTURE_NEAR
    try:
        for first in range(0, len(centres), per_frame):
            group = [(index, flat.requestMirrorProbe(tuple(float(c) for c in centres[index]), size))
                     for index in range(first, min(first + per_frame, len(centres)))]
            for _ in range(max(1, int(frames_per_capture))):
                context.OnDraw(force=1)
                if all(request.settled for _index, request in group):
                    break
            for index, request in group:
                if request.faces is None:
                    raise RuntimeError('the radiance at %r was not captured' % (tuple(centres[index]),))
                out[index] = request.faces
            if progress is not None:
                progress(group[-1][0] + 1, len(centres))
    finally:
        flat.captureBatch, flat.captureNear = held
    return out


#: Frames a bake gives the shapes' textures to load before it draws a capture without them.
FRAMES_FOR_TEXTURES = 30


def _use_gpu(capture: str) -> bool:
    """Whether a bake draws its cubes with :mod:`~OpenGLContext.passes.lightmapgpu`, for the ``capture`` it was asked for."""
    if capture not in ('auto', 'gpu', 'scene'):
        raise ValueError("capture is 'auto', 'gpu' or 'scene', not %r" % (capture,))
    if capture == 'scene':
        return False
    available = lightmapgpu.layer_stage_available() is not None
    if capture == 'gpu' and not available:
        raise RuntimeError('the driver cannot draw into the layers of an array texture')
    return available


class _GpuBounces:
    """A bake's GPU capture: the scene's shapes gathered once, the sky captured once, and the lightmap each draw is lit by."""

    def __init__(self, capture: lightmapgpu.GpuCubeCapture, flat: Any, sky: Optional[np.ndarray],
                 receiver_of: list[Optional[int]], size: int) -> None:
        self.capture_ = capture
        self.flat = flat
        self.sky = sky
        self.receiver_of = receiver_of
        self.size = size

    @classmethod
    def start(cls, context: Any, placed: dict[Any, tuple[Any, np.ndarray]], receivers: Sequence[Any],
              size: int) -> '_GpuBounces':
        from OpenGLContext.passes import renderpass
        from OpenGLContext.passes.mirrorprobecapture import capture_exposure
        renderpass.require_gl(context)
        context.OnDraw(force=1)
        flat = renderpass.current_pass()
        if flat is None:
            raise RuntimeError('the context drew no render pass')
        baked = {receiver.shape: index for index, receiver in enumerate(receivers)}
        shapes = []
        for shape, matrix in placed.values():
            index = baked.get(shape)
            shapes.append((shape, matrix, shape.geometry if index is None else receivers[index].geometry))
        scene = lightmapgpu.CaptureScene.gather(shapes)
        for _frame in range(FRAMES_FOR_TEXTURES):
            if not scene.pending_textures(flat):
                break
            context.OnDraw(force=1)
        else:
            log.warning('%d textures of the scene have not loaded; they are left off the capture', scene.pending_textures(flat))
        sky = flat.captureSky(size) if hasattr(flat, 'captureSky') else None
        if sky is not None:
            sky = sky / capture_exposure(flat)
        receiver_of = []
        for draw in scene.draws:
            receiver_of.append(baked.get(draw.shape))
        return cls(lightmapgpu.GpuCubeCapture(scene), flat, sky, receiver_of, size)

    def capture(self, centres: np.ndarray, lightmaps: Sequence[Lightmap],
                progress: Callable[[int, int], None]) -> np.ndarray:
        """The radiance cubes at ``centres``, with each baked shape lit by its entry of ``lightmaps``."""
        lit = [None if index is None else lightmaps[index] for index in self.receiver_of]
        return self.capture_.capture(centres, self.size, lit, mode=self.flat, sky=self.sky, near=CAPTURE_NEAR, progress=progress)

    def close(self) -> None:
        self.capture_.close()


def _world(arrays: Any, matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(positions, normals, triangles)`` of a shape's arrays, placed in the world."""
    positions = arrays.attributes['POSITION'].astype(np.float64) @ matrix[:3, :3] + matrix[3, :3]
    normals = arrays.attributes['NORMAL'].astype(np.float64) @ np.linalg.inv(matrix[:3, :3]).T
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    count = len(positions)
    corners = (np.arange((count // 3) * 3) if arrays.indices is None
               else np.asarray(arrays.indices, dtype=np.int64).ravel())
    return positions, normals, corners.reshape(-1, 3)


def _geometry_with(shape: Any, arrays: Any, layout: lightmapbake.Layout) -> Any:
    """A mesh of ``shape``'s arrays cut along the charts of ``layout``, with the layout's coordinates as its second set."""
    from OpenGLContext.scenegraph.pbrmesh import PBRMesh
    attributes = arrays.attributes
    source = layout.source

    def taken(name: str) -> Any:
        return attributes[name][source] if name in attributes else None

    return PBRMesh(
        positions=taken('POSITION'), normals=taken('NORMAL'), texcoords=taken('TEXCOORD_0'),
        tangents=taken('TANGENT'), colors=taken('COLOR_0'), indices=layout.triangles.astype(np.uint32).ravel(),
        texcoords1=layout.uv.astype(np.float32), appearance=shape.appearance, solid=getattr(shape.geometry, 'solid', True))


def _images(texels: lightmapbake.Texels, ambient: np.ndarray, direction: np.ndarray,
            directional: np.ndarray) -> tuple[Image.Image, Image.Image, float]:
    """The two images of the terms at ``texels``, dilated, and the intensity that scales them back."""
    size = texels.size
    peak = max(float(ambient.max(initial=0.0)), float(directional.mean(axis=1).max(initial=0.0)))
    scale = max(1.0, peak / (0.98 * lightmapcoding.RANGE))
    fields = []
    for values in (ambient / scale, direction, directional / scale):
        image = np.zeros((size, size, 3))
        image[texels.pixel[:, 1], texels.pixel[:, 0]] = values
        filled, _ = lightmapbake.dilate(image, texels.mask, iterations=3)
        fields.append(filled)
    first, second = lightmapcoding.encode(fields[0], fields[1], fields[2])
    return Image.fromarray(first, 'RGBA'), Image.fromarray(second, 'RGBA'), scale


class _Receiver:
    """One shape being baked: its texels, and what a bounce adds to them."""

    def __init__(self, shape: Any, matrix: np.ndarray, arrays: Any, density: float, max_size: int, size: int) -> None:
        material = getattr(shape.appearance, 'material', None)
        if not hasattr(material, 'lightmap'):
            raise ValueError('a shape is baked into a PhysicalMaterial, and this one has %s' % (type(material).__name__,))
        positions, normals, triangles = _world(arrays, matrix)
        self.shape = shape
        self.arrays = arrays
        self.original_geometry = shape.geometry
        self.original_appearance = shape.appearance
        if 'TEXCOORD_1' in arrays.attributes:
            self.layout = None
            self.geometry = shape.geometry
            uv = arrays.attributes['TEXCOORD_1'].astype(np.float64)
            corners, atlas = triangles, int(size)
            world_positions, world_normals = positions, normals
            self.chart = lightmapbake.uv_islands(triangles)
        else:
            self.layout = lightmapbake.generate_layout(positions, normals, triangles, density, max_size)
            self.geometry = _geometry_with(shape, arrays, self.layout)
            uv, corners, atlas = self.layout.uv, self.layout.triangles, self.layout.size
            world_positions, world_normals = positions[self.layout.source], normals[self.layout.source]
            self.chart = self.layout.chart
        self.texels = lightmapbake.texel_samples(uv, corners, world_positions, world_normals, atlas)
        self.texel_chart = self.chart[self.texels.triangle]
        self.direct = np.zeros((len(self.texels.pixel), 3))
        self.vector = np.zeros((len(self.texels.pixel), 3, 3))
        self.lightmap: Optional[Lightmap] = None
        self.irradiance = np.zeros(len(self.texels.pixel))

    def lightmap_from(self, indirect: Optional[np.ndarray]) -> Lightmap:
        """The lightmap of the direct light and ``indirect`` (an ambient cube a texel, or None for none)."""
        irradiance, vector = self.direct, self.vector
        if indirect is not None:
            irradiance = irradiance + lightmapbake.cube_irradiance(indirect, self.texels.normal)
            vector = vector + lightmapbake.cube_vector(indirect)
        self.irradiance = irradiance.mean(axis=1)
        ambient, direction, directional = lightmapbake.fit_directional(vector, irradiance, self.texels.normal)
        first, second, intensity = _images(self.texels, ambient, direction, directional)
        return Lightmap(texture=ImageDataTexture(image=first), directionTexture=ImageDataTexture(image=second),
                        intensity=intensity)


def bake_lightmaps(context: Any, shapes: Sequence[Any], *, texels_per_unit: float = 16.0,
                   max_size: int = 1024, size: int = 256, bounces: int = 1, sample_step: int = 8,
                   cube_size: int = 16, capture: str = 'auto',
                   progress: Optional[Callable[[str, int, int], None]] = None) -> list[BakedShape]:
    """A :class:`BakedShape` for each of ``shapes``, which are shapes of ``context``'s scene.

    ``texels_per_unit`` and ``max_size`` lay out a shape without a second texture coordinate set
    (:func:`~OpenGLContext.passes.lightmapbake.generate_layout`); a shape that has one is baked
    into an atlas of ``size`` texels a side, and its coordinates must not overlap. ``bounces`` is
    how many times light bounces off the shapes: 0 bakes the lamps' direct light alone. Each
    bounce captures a radiance cube of ``cube_size`` texels a face at every ``sample_step``-th texel of
    each chart and spreads the result over the texels between.

    ``capture`` says how the cubes are drawn: ``'gpu'`` draws them from the lightmaps of the bounce
    before with a program of its own (:mod:`~OpenGLContext.passes.lightmapgpu`), every face of a batch of
    cubes in one draw of each shape, and it is the first bounce's too, lit by the direct light the lightmaps hold;
    ``'scene'`` has the render pass draw the scene (:func:`capture_cubes`), the first bounce lit by the scene's lamps;
    ``'auto'`` is ``'gpu'`` where the driver can draw into the layers of an array texture and ``'scene'`` otherwise.

    The scene's lamps that are on and the triangles of every shape in it are the direct light and
    the shadows. The shapes the scene is left as it was found; :meth:`BakedShape.install` gives a
    shape its lightmap. A shape the scene has that is not in ``shapes`` is not lit by the bounces,
    since each draws the scene lit by lightmaps alone.
    """
    if not shapes:
        return []
    root = context.getSceneGraph()
    placed = {shape: (shape, matrix) for shape, matrix in scene_shapes(root)}
    missing = [shape for shape in shapes if shape not in placed]
    if missing:
        raise ValueError('%d of the shapes are not in the context\'s scene or draw no triangles' % len(missing))
    solids, fronts_of = scene_solids(placed.values())
    lights = bake_lights(root)
    receivers = []
    for shape in shapes:
        _shape, matrix = placed[shape]
        receivers.append(_Receiver(shape, matrix, geometry_arrays(shape.geometry), texels_per_unit, max_size, size))
    extent = float(np.ptp(solids.reshape(-1, 3), axis=0).max()) if len(solids) else 1.0
    for index, receiver in enumerate(receivers):
        receiver.direct, receiver.vector = lightmapbake.direct_irradiance(
            receiver.texels.position, receiver.texels.normal, lights, solids,
            bias=max(1e-4, 1e-3 * extent), reach=10.0 * max(extent, 1.0))
        if progress is not None:
            progress('direct', index + 1, len(receivers))
    current = [receiver.lightmap_from(None) for receiver in receivers]
    from OpenGLContext.scenegraph import light as lamps
    switched = [light for light, _path in _nodes([root], nodepath.NodePath([]))
                if isinstance(light, (lamps.DirectionalLight, lamps.PointLight)) and light.on]
    weights = lightmapbake.ambient_cube_weights(cube_size)
    reach = 10.0 * max(extent, 1.0)
    samples = []
    for receiver in receivers:
        chosen = lightmapbake.sample_lattice(receiver.texels, receiver.texel_chart, int(sample_step))
        buried = lightmapbake.buried_points(receiver.texels.position[chosen], receiver.texels.normal[chosen],
                                            solids, fronts_of, reach, bias=max(1e-4, 1e-3 * extent))
        rim = lightmapbake.rim_texels(receiver.texels.pixel, receiver.texel_chart)[chosen]
        samples.append(lightmapbake.drop_samples(chosen, receiver.texel_chart[chosen], buried | rim))
    drawn = _GpuBounces.start(context, placed, receivers, cube_size) if _use_gpu(capture) else None
    try:
        for bounce in range(int(bounces)):
            if bounce and drawn is None:
                for light in switched:
                    light.on = False
                for receiver, lightmap in zip(receivers, current):
                    receiver.shape.geometry = receiver.geometry
                    lightmap.apply(receiver.shape)
            centres = [receiver.texels.position[chosen] + receiver.texels.normal[chosen] * CAPTURE_LIFT
                       for receiver, chosen in zip(receivers, samples)]
            stage = 'bounce %d' % (bounce + 1)

            def captured(done: int, total: int, stage: str = stage) -> None:
                if progress is not None:
                    progress(stage, done, total)

            if drawn is not None:
                faces = drawn.capture(np.concatenate(centres), current, captured)
            else:
                faces = capture_cubes(context, np.concatenate(centres), cube_size, progress=captured)
            cubes = np.einsum('ks,nsc->nkc', weights, faces.reshape(len(faces), -1, 3).astype(np.float64))
            at = 0
            current = []
            for receiver, chosen in zip(receivers, samples):
                mine = cubes[at:at + len(chosen)]
                at += len(chosen)
                indirect = lightmapbake.interpolate_samples(
                    receiver.texels.pixel[chosen], receiver.texel_chart[chosen], mine,
                    receiver.texels.pixel, receiver.texel_chart)
                current.append(receiver.lightmap_from(indirect))
    finally:
        if drawn is not None:
            drawn.close()
        for light in switched:
            light.on = True
        for receiver in receivers:
            receiver.shape.geometry = receiver.original_geometry
            receiver.shape.appearance = receiver.original_appearance
    return [BakedShape(receiver.shape, lightmap, receiver.geometry, receiver.layout, receiver.texels,
                       receiver.irradiance)
            for receiver, lightmap in zip(receivers, current)]


#: The luminance a metered exposure gives a surface of the average albedo that holds the average light: a
#: stop under middle grey (0.18), since a sunlit surface holds twenty times the light of the shade and a meter
#: that puts the average at middle grey clips the sunlit ones.
METERING_KEY = 0.09

#: The albedo the metering assumes of the surfaces it meters; a surface lighter or darker than this
#: comes out brighter or darker than the key.
AVERAGE_ALBEDO = 0.5

#: The exposures :func:`metered_exposure` answers lie between these.
EXPOSURE_RANGE = (0.125, 64.0)


def metered_exposure(baked: Sequence[BakedShape], *, key: float = METERING_KEY,
                     albedo: float = AVERAGE_ALBEDO) -> float:
    """The camera exposure that shows the average baked light at ``key``, as a light meter would set it.

    The light the lightmaps hold is physical: a room lit as a window lights it holds a few hundredths of the
    light of a sunlit wall, and drawn at exposure 1 reads as night. The exposure is ``key`` over the
    luminance a surface of ``albedo`` sends back from the log-average light of the baked texels, between
    :data:`EXPOSURE_RANGE`. A scene with no light in it is exposed at 1.
    """
    levels = [item.irradiance[item.irradiance > 1e-6] for item in baked]
    found = np.concatenate(levels) if levels else np.zeros(0)
    if not len(found):
        return 1.0
    average = float(np.exp(np.log(found).mean()))
    low, high = EXPOSURE_RANGE
    return float(min(max(key / (albedo * average), low), high))
