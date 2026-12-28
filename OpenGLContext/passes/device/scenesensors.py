"""What the scene's environmental and pick sensors sense in a device frame, as the GL pass has them sense it"""
from __future__ import annotations

import contextlib
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np

from OpenGLContext import frustum
from OpenGLContext.passes.device.frameparts import PartCamera
from OpenGLContext.scenegraph import x3dpicking, x3dsensors

__all__ = ['sense']


def sense(walked: Any, node_paths: Callable[[], Mapping[Any, Any]],
          cameras: Callable[[], Sequence[PartCamera]]) -> bool:
    """Tell the sensors of ``walked`` what they sense this frame; whether there are any, and so whether the scene may
    have changed.

    ``node_paths`` answers the paths to each node of the scene and ``cameras`` the cameras of the frame's parts, each
    asked only where a sensor needs it.  The viewer is the camera navigation drives, and a box is in view where it is
    within any part's frustum.
    """
    if walked.environment_sensors:
        seen = cameras()
        viewer = next((each for each in seen if each.part is None or each.part.navigated), seen[0])
        with contextlib.suppress(np.linalg.LinAlgError):  # a view scaled to nothing has no pose to sense
            pose = np.linalg.inv(np.asarray(viewer.model_view, dtype=np.float64))
            x3dsensors.sense(walked.environment_sensors, node_paths(), pose, [
                frustum.Frustum.fromViewingMatrix(
                    np.dot(each.model_view, each.projection).astype('f'), normalize=1).planes for each in seen])
    if walked.pick_sensors:
        x3dpicking.sense(walked.pick_sensors, node_paths())
    return bool(walked.environment_sensors or walked.pick_sensors)
