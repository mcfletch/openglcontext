"""What more than one test module takes from ``tests/unit/backends/webgpu/test_webgpu_device_loss.py``."""

import contextlib


def lose(device):
    """Take ``device`` away as a driver does, and make wgpu report it: it logs the records when the device is next used."""
    device.wgpu.destroy()
    with contextlib.suppress(Exception):
        device.wgpu.create_command_encoder()
