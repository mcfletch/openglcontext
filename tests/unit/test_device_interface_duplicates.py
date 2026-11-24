"""``render.device`` and ``renderapi.rhi`` each define a device interface; the errors are one set.

``rhi`` is the interface WebGPU's pass modules are written against and ``render.device`` is the
one the GL-family backends and the engine's capability checks use.  An ``except`` on a device error
from either module catches the error the other raises, because the classes are the same objects.
The descriptions and protocols are still defined twice; the names are listed here so that a new
duplicate fails this test, and a class made single is taken off the list.  The plan is in
``plans/RENDERING-BACKENDS.md`` under the single device interface.
"""
import inspect

import pytest

from OpenGLContext.render import device
from OpenGLContext.renderapi import rhi

ERRORS = ('DeviceUnavailable', 'DeviceClosed', 'SurfaceLost')

#: Classes both modules define under one name, each a separate class.
DUPLICATED = frozenset({
    'BindGroup', 'BindingLayout', 'BlendState', 'Buffer', 'BufferBinding', 'BufferUsage', 'ComputePassEncoder',
    'DepthState', 'Device', 'Frame', 'Pipeline', 'PipelineDescription', 'Readback', 'RenderPassEncoder', 'Sampler',
    'SamplerBinding', 'Surface', 'SurfaceCapabilities', 'Texture', 'TextureBinding', 'TextureUsage',
    'VertexAttribute', 'VertexLayout',
})


def defined_in(module):
    return {name for name, found in vars(module).items()
            if inspect.isclass(found) and found.__module__ == module.__name__}


@pytest.mark.parametrize('name', ERRORS)
def test_an_error_is_one_class_in_both_modules(name):
    assert getattr(rhi, name) is getattr(device, name)


@pytest.mark.parametrize('name', ERRORS)
def test_an_except_on_one_module_catches_the_other_modules_error(name):
    with pytest.raises(getattr(device, name)):
        raise getattr(rhi, name)('raised through rhi')
    with pytest.raises(getattr(rhi, name)):
        raise getattr(device, name)('raised through render.device')


def test_the_classes_both_modules_define_are_the_recorded_ones():
    assert defined_in(device) & defined_in(rhi) == DUPLICATED
