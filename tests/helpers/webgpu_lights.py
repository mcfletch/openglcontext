"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_lights.py``."""

import numpy as np

from OpenGLContext.passes.device import framescene as scene


AREA = (0.0, 0.0, 640.0, 480.0)


def perspective(fov=1.0, aspect=640 / 480, near=0.1, far=100.0):
    """The projection as the engine stores it: row-vector, WebGPU's depth range."""
    f = 1.0 / np.tan(fov / 2.0)
    m = np.zeros((4, 4))
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = -1.0
    m[3, 2] = 2.0 * far * near / (near - far)
    return scene.device_clip(m)


def lamp(x=0.0, y=0.0, z=-5.0, intensity=1.0, **fields):
    fields.setdefault('attenuation', (0.0, 0.0, 1.0))
    return scene.LightRecord(kind=2, position=(x, y, z), intensity=intensity, **fields)
