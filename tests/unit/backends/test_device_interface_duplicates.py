"""``render.device`` is the one device interface: no module that describes or implements a device repeats its class names.

A second set of descriptions or abstract classes under the same names splits what a caller imports
from what a backend implements, and an ``except`` on one module's error misses the other's.  The
modules checked are the other modules of ``render``, of ``renderapi`` and of ``backends/webgpu``.
"""
import ast
import pathlib

import pytest

import OpenGLContext
from OpenGLContext.render import device

ROOT = pathlib.Path(OpenGLContext.__file__).parent
PACKAGES = ('render', 'renderapi', 'backends/webgpu')
ERRORS = ('DeviceUnavailable', 'DeviceClosed', 'SurfaceLost', 'SurfaceOccluded', 'TargetIncomplete')


def classes_defined(path):
    return {node.name for node in ast.parse(path.read_text(encoding='utf-8')).body if isinstance(node, ast.ClassDef)}


def others():
    for package in PACKAGES:
        for path in sorted((ROOT / package).rglob('*.py')):
            if path != pathlib.Path(device.__file__):
                yield path


def test_the_interface_defines_the_classes_a_device_is_made_of():
    mine = classes_defined(pathlib.Path(device.__file__))
    assert {'Device', 'Frame', 'RenderPassEncoder', 'ComputePassEncoder', 'Buffer', 'Texture', 'Sampler', 'Pipeline',
            'BindGroup', 'Readback', 'Surface', 'GpuTimer', 'PipelineDescription', 'BindingLayout', 'BlendState',
            'DepthState', 'VertexLayout', 'VertexAttribute', 'BufferUsage', 'TextureUsage'} <= mine


@pytest.mark.parametrize('path', list(others()), ids=lambda path: str(path.relative_to(ROOT)))
def test_no_other_module_defines_a_class_of_the_interface_again(path):
    repeated = classes_defined(pathlib.Path(device.__file__)) & classes_defined(path)
    assert not repeated, '%s defines %s, which render/device.py defines' % (path.relative_to(ROOT), sorted(repeated))


@pytest.mark.parametrize('name', ERRORS)
def test_an_error_of_the_interface_is_the_one_a_device_raises(name):
    assert issubclass(getattr(device, name), RuntimeError)
    with pytest.raises(getattr(device, name)):
        raise getattr(device, name)('raised')
