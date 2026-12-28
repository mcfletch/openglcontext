"""What more than one test module takes from ``tests/unit/backends/webgpu/test_rhi_webgpu.py``."""

from OpenGLContext.render.device import DeviceUnavailable


def webgpu_unavailable():
    """Why this machine has no WebGPU software adapter, or None where it has one."""
    from OpenGLContext.backends.webgpu import device as webgpudevice

    try:
        webgpudevice.WebGPUDevice.create(prefer='software').close()
    except DeviceUnavailable as err:
        return str(err)
    return None
