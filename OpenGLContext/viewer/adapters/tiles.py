"""Opening an OGC 3D Tiles dataset (``tileset.json``) in a viewer.

Reading is :class:`~OpenGLContext.loaders.tiles3d.reader.TilesReader`'s; this
adds what a viewer asks of the scene: the dataset as a :class:`ViewerScene`
that opens inside it, and the per-frame work of paging tiles in against the
camera, from the viewer's idle loop (:meth:`TilesAdapter.update`).  An adapter
is instantiated per scene because the streaming runtime lives on it.
"""
import math
import time
from typing import Any, Optional

import numpy as np

from OpenGLContext.loaders.tiles3d.reader import (
    TilesReader, leaf_tile, opening_aim, opening_eye,
)
from OpenGLContext.passes import drawingsize
from OpenGLContext.viewer import framing
from OpenGLContext.viewer.adapters.base import SceneAdapter, ViewerScene

__all__ = ['TilesAdapter', 'WALKING_NEAR_PLANE', 'leaf_tile', 'opening_aim', 'opening_pose']


#: The farthest near plane, in metres, of a dataset whose units are known.  A
#: person is a capsule 0.3 m across; a near plane beyond it lets a walker stand
#: at a wall and see through it, which a near plane taken from the size of the
#: dataset does (a city's is metres).
WALKING_NEAR_PLANE = 0.1

#: The farthest near plane, in metres, of the frustum tiles are culled against.  A tile nearer than it is outside
#: that frustum, so a near plane taken from the size of a dataset culls what a walker is standing beside.
CULLING_NEAR_LIMIT = 1.0


def opening_pose(center: Any, radius: float, tile_radius: float = 0.0) -> Any:
    """The camera pose that arrives *in* a dataset rather than outside it.

    Looks at the content from :func:`~OpenGLContext.loaders.tiles3d.reader.opening_eye`.
    The near plane comes from the height rather than from the whole dataset, or
    a camera a few hundred metres up over a city would clip away everything
    below it.
    """
    from OpenGLContext.viewer import framing
    center = np.asarray(center, dtype='d')
    eye, height = opening_eye(center, radius, tile_radius)
    pose = framing.look_from(eye, center, radius)
    if pose is None:                    # pragma: no cover - height is never 0
        return None
    return pose._replace(near=max(0.05, height * 0.005), far=max(radius * 8.0,
                                                                height * 100.0))


class TilesAdapter(TilesReader, SceneAdapter):
    """A streamed 3D Tiles dataset: bigger than memory, and still arriving."""

    #: Never re-centred.  A tileset's coordinates are the world's -- often
    #: Earth-centred, already shifted to the origin by the runtime for float
    #: precision -- and its tiles are placed in them.
    recentres = False

    #: The time the last frame's update was made at, which ``--target-fps`` measures a frame by.
    _framed: Optional[float] = None

    def present(self, native: Any) -> ViewerScene:
        """The dataset as a scene, opening over its content when it is big enough.

        The stand-off follows the tile aimed at, so a dataset that is one
        object is seen whole rather than from inside it.
        """
        return self.sceneFor(native)

    def sceneFor(self, group: Any) -> ViewerScene:
        declared = self.declaredCamera()
        if declared is not None:
            eye, target = (tuple(float(v) for v in point) for point in declared)
            pose = framing.look_from(eye, target, self.radius)
        else:
            pose = opening_pose(self.aim, self.radius, self.aimRadius)
        metric = self.isGeospatial() or self.declaresMetres()
        if metric and pose is not None:
            pose = pose._replace(near=min(pose.near, WALKING_NEAR_PLANE))
        return ViewerScene(group=group, center=tuple(self.center),
                           radius=self.radius, pose=pose, metric=metric)

    def settled(self) -> bool:
        """Whether every tile the camera's view asks for has loaded and uploaded"""
        return self.terrain is None or bool(self.terrain.runtime.settled())

    def update(self, viewer: Any) -> bool:
        """Page tiles in for wherever the camera now is.  Once a frame."""
        if self.terrain is None:
            return False
        self.terrain.use_uploads(viewer)
        platform = getattr(viewer, 'platform', None)
        eye = self._eye(platform)
        self.terrain.runtime.fovy = self._fieldOfView(platform)
        # Geometry is judged by the error it shows in the picture it is drawn into, which a frame drawn at a ``quality.renderScale`` is smaller than the window.
        scale = drawingsize.current_scale(viewer)
        self._hold_frame_rate()
        self.terrain.update_for_camera(
            eye, (viewer.getViewPort()[1] or 700) * scale,
            view_projection=self._viewProjection(viewer, platform, eye))
        return True

    def _hold_frame_rate(self) -> None:
        """Move the screen-space error the runtime selects tiles by toward the frame rate ``--target-fps`` asks for."""
        if not self.targetFps:
            return
        now = time.perf_counter()
        if self.governor is None:
            from OpenGLContext.loaders.tiles3d.detail import DetailGovernor  # noqa: PLC0415 only a run with a target makes one
            self.governor = DetailGovernor(1000.0 / self.targetFps)
        elif self._framed is not None:
            self.terrain.runtime.max_sse = self.sse * self.governor.observe((now - self._framed) * 1000.0)
        self._framed = now

    # -- where the camera is ----------------------------------------------
    def _eye(self, platform: Any) -> tuple[float, ...]:
        if platform is None:
            return tuple(float(v) for v in self.center)
        return tuple(float(v) for v in platform.position[:3])

    def _fieldOfView(self, platform: Any) -> float:
        """The vertical field of view, radians, the camera draws with; the reader's own where there is no platform.

        A platform keeps its frustum's angle in degrees.
        """
        frustum = getattr(platform, 'frustum', None)
        return math.radians(float(frustum[0])) if frustum is not None else float(self.fov)

    def _viewProjection(self, viewer: Any, platform: Any,
                        eye: tuple[float, ...]) -> np.ndarray:
        """The matrix the streamer culls and measures error against.

        Built here rather than read from the renderer because the streamer runs
        *before* the frame it is preparing tiles for, and because a dataset
        spanning metres to kilometres needs near and far planes scaled to its
        own size rather than the viewer's defaults.
        """
        from OpenGLContext.loaders.tiles3d.frustum import view_projection
        if platform is not None and getattr(platform, 'quaternion', None) is not None:
            forward = np.asarray(platform.forward())
        else:
            forward = self.center - np.asarray(eye)
            if not np.asarray(forward).any():       # the eye is at the centre
                forward = np.array([0.0, 0.0, -1.0])
        target = np.asarray(eye) + np.asarray(forward) * self.radius
        width, height = viewer.getViewPort()
        aspect = (width / max(1, height)) or 1.0
        return view_projection(eye, tuple(target), (0, 1, 0), self._fieldOfView(platform), aspect,
                               min(max(1e-4, self.radius * 0.02), CULLING_NEAR_LIMIT), self.radius * 60.0)
