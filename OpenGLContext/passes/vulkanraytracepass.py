"""The frame of an ``api='vulkan'`` context with ``rayTracing`` on.

:class:`VulkanRayTracePass` walks the context's scenegraph each frame: every
shape that draws triangles becomes an instance of its geometry's mesh, placed by
its transforms and drawn with its material's base colour, metalness, roughness
and emission; the scene's directional, point and spot lights light it with
traced shadows, and a headlight from the camera where the scene has no light and
its NavigationInfo asks for one.  A ray that leaves the scene takes the first
sky colour of the Background.  The camera is the context's view platform, moved
to the bound Viewpoint as the other passes move it.

Textures, transparency, fog and the nodes that draw themselves (text, points,
lines, terrain, vegetation, particles) are not drawn.

The module imports no graphics API: the tracing is
:mod:`OpenGLContext.backends.vulkan.raytracing`.
"""
from __future__ import annotations

import logging
import weakref
from typing import Any, NamedTuple, Optional

import numpy as np

from OpenGLContext import renderoptions
from OpenGLContext.backends.vulkan.raytracing import RayInstance, RayLight, RayMaterial, RayMesh, RayTracer
from OpenGLContext.move import navigationinfo
from OpenGLContext.passes import lightmapcapture, pbrpass
from OpenGLContext.scenegraph.meshdata import geometry_arrays

log = logging.getLogger(__name__)

__all__ = ['VulkanRayTracePass', 'linear_from_srgb', 'material_of', 'mesh_of']

#: The light arriving from everywhere, so that what no light reaches is not black.
AMBIENT = (0.03, 0.03, 0.03)


def linear_from_srgb(colour: Any) -> tuple[float, float, float]:
    """A displayed (sRGB) colour as linear light."""
    values = np.clip(np.asarray(colour, dtype=np.float64)[:3], 0.0, 1.0)
    linear = np.where(values <= 0.04045, values / 12.92, ((values + 0.055) / 1.055) ** 2.4)
    return (float(linear[0]), float(linear[1]), float(linear[2]))


def _triple(values: Any) -> tuple[float, float, float]:
    return (float(values[0]), float(values[1]), float(values[2]))


def material_of(shape: Any) -> RayMaterial:
    """The :class:`~OpenGLContext.backends.vulkan.raytracing.RayMaterial` a shape is drawn with."""
    factors = pbrpass._material_factors(
        pbrpass.drawn_material(getattr(shape, 'appearance', None), shape.geometry))
    unlit = bool(factors.get('unlit'))
    base = _triple(factors['base_color'])
    flags = int(factors.get('flags', 0))
    if flags & (pbrpass.PHONG_BIT | pbrpass.DISPLAYED_BIT):
        # An X3D document's colours are what the display shows.
        base = linear_from_srgb(base)
    emissive = _triple(factors.get('emissive', (0.0, 0.0, 0.0)))
    if flags & pbrpass.PHONG_BIT:
        emissive = linear_from_srgb(emissive)
        return RayMaterial(base=base, metallic=0.0, roughness=1.0 - float(factors.get('phong_shininess', 0.2)),
                           emissive=emissive, unlit=unlit)
    strength = float(factors.get('emissive_strength', 1.0))
    return RayMaterial(
        base=base, metallic=float(factors.get('metallic', 0.0)), roughness=float(factors.get('roughness', 0.8)),
        emissive=_triple([part * strength for part in emissive]), unlit=unlit)


class _Cached(NamedTuple):
    positions: np.ndarray
    normals: np.ndarray
    mesh: Optional[RayMesh]


def mesh_of(geometry: Any, cache: weakref.WeakKeyDictionary[Any, _Cached]) -> Optional[RayMesh]:
    """The :class:`~OpenGLContext.backends.vulkan.raytracing.RayMesh` of ``geometry``, the same object while its arrays are.

    None for a geometry with no triangles.
    """
    arrays = geometry_arrays(geometry)
    if arrays is None:
        return None
    positions = arrays.attributes['POSITION']
    normals = arrays.attributes.get('NORMAL')
    if normals is None:
        return None
    found = cache.get(geometry)
    if found is not None and (
            (found.positions is positions and found.normals is normals)
            or (np.array_equal(found.positions, positions) and np.array_equal(found.normals, normals))):
        return found.mesh
    count = len(positions)
    indices = (np.arange((count // 3) * 3, dtype=np.uint32) if arrays.indices is None
               else np.asarray(arrays.indices, dtype=np.uint32).ravel())
    mesh = RayMesh(positions, normals, indices[:(len(indices) // 3) * 3]) if len(indices) >= 3 else None
    cache[geometry] = _Cached(positions, normals, mesh)
    return mesh


class _Bound(NamedTuple):
    """What :func:`~OpenGLContext.passes.viewpointbinding.publish_viewpoints` reads of a pass."""

    scene: Any
    paths: dict[Any, tuple[Any, ...]]


class VulkanRayTracePass:
    """Draws one frame of a Vulkan context; calling it with the context returns whether it drew."""

    def __init__(self, context: Any) -> None:
        self._meshes: weakref.WeakKeyDictionary[Any, _Cached] = weakref.WeakKeyDictionary()
        self._tracer: Optional[RayTracer] = None
        self.bounces = 2
        #: The instances and lights of the last frame, for a developer's overlay or a test.
        self.instances: list[RayInstance] = []
        self.lights: list[RayLight] = []

    def tracer(self, device: Any) -> RayTracer:
        """The tracer of ``device``, made again for another device."""
        if self._tracer is None or self._tracer.device is not device:
            self._tracer = RayTracer(device)
        return self._tracer

    def __call__(self, context: Any) -> bool:
        system = context.windowsystem
        device = system.liveDevice()
        if device is None:
            return False
        scene = context.getSceneGraph()
        navigation = self.bind_view(context, scene) if scene is not None else None
        self.instances = self.gather(scene) if scene is not None else []
        platform = context.getViewPlatform()
        view = np.asarray(platform.modelMatrix(), dtype=np.float64)
        projection = np.asarray(platform.viewMatrix(), dtype=np.float64)
        setting = renderoptions.choice(context, 'headlight', 'auto')
        self.lights = self.gather_lights(scene, view, navigation, setting) if scene is not None else []
        tracer = self.tracer(device)
        tracer.set_scene(self.instances)
        tracer.render(system.color, np.linalg.inv(view @ projection), self.lights,
                      sky=self.sky(scene), ambient=AMBIENT, bounces=self.bounces)
        context.presentFrame()
        return True

    def bind_view(self, context: Any, scene: Any) -> Any:
        """Move the view platform to the scene's bound Viewpoint; the bound NavigationInfo, or None."""
        from vrml.vrml97 import nodetypes
        from vrml.x3d import binding

        from OpenGLContext.passes import viewpointbinding

        viewpoints, navigations = [], []
        for node, path in lightmapcapture._nodes([scene], lightmapcapture.nodepath.NodePath([])):
            if isinstance(node, nodetypes.Viewpoint):
                viewpoints.append(path)
            elif isinstance(node, nodetypes.NavigationInfo):
                navigations.append(path)
        viewpointbinding.publish_viewpoints(context, _Bound(scene, {nodetypes.Viewpoint: tuple(viewpoints)}))
        viewpointbinding.bind_scene_viewpoint(context)
        found = binding.current_path(navigations)
        node = None if found is None else found[-1]
        navigationinfo.apply(context, node, scale=viewpointbinding.speed_scale(context))
        return node

    def gather(self, scene: Any) -> list[RayInstance]:
        """The instances of every shape of ``scene`` that draws triangles."""
        found = []
        for shape, matrix in lightmapcapture.scene_shapes(scene):
            mesh = mesh_of(shape.geometry, self._meshes)
            if mesh is not None:
                found.append(RayInstance(mesh, matrix, material_of(shape)))
        return found

    def gather_lights(self, scene: Any, view: np.ndarray, navigation: Any, setting: str = 'auto') -> list[RayLight]:
        """The scene's lights, or a headlight where it has none and ``navigation`` or the context's ``headlight`` asks for one."""
        found = [
            RayLight(kind=light.kind, color=light.color, position=light.position, direction=light.direction,
                     attenuation=light.attenuation, floor=light.floor, radius=light.radius, range=light.range,
                     beam_width=light.beam_width, cutoff=light.cutoff)
            for light in lightmapcapture.bake_lights(scene)
        ]
        if not found and navigationinfo.headlight(navigation, 0, False, setting):
            # Row vectors: the view's third column is the world direction of the camera's +z.
            backward = view[:3, 2]
            found.append(RayLight(direction=_triple(-backward / max(np.linalg.norm(backward), 1e-12))))
        return found

    def sky(self, scene: Any) -> tuple[float, float, float]:
        """The linear colour of a ray that leaves the scene: the Background's first sky colour, else black."""
        if scene is not None:
            for node, _path in lightmapcapture._nodes([scene], lightmapcapture.nodepath.NodePath([])):
                colours = getattr(node, 'skyColor', None)
                if colours is not None and len(colours):
                    return linear_from_srgb(colours[0])
        return (0.0, 0.0, 0.0)
