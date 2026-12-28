"""PBR housekeeping -- cache the renderer env read, make
transmission_mode a per-instance attribute (not a shared mutable class attr),
name the glass-opacity floor, and keep the test-only uncached draw path out of
the shipped node.
"""
import pytest

from OpenGLContext.passes import pbrpass
from OpenGLContext.scenegraph import pbrmesh


class TestTransmissionModeInstance:
    def test_default_is_off_per_instance(self):
        a = pbrpass.PBRShaderProgram()
        b = pbrpass.PBRShaderProgram()
        assert a.transmission_mode == 'off'
        a.transmission_mode = 'full'
        # setting one instance must not leak into a freshly built one
        assert pbrpass.PBRShaderProgram().transmission_mode == 'off'
        assert b.transmission_mode == 'off'


class TestNamedConstants:
    def test_glass_min_opacity_named(self):
        assert pbrpass.GLASS_MIN_OPACITY == 0.08


class TestDrawUncachedFencedOut:
    def test_production_node_has_no_test_draw_path(self):
        assert not hasattr(pbrmesh._MeshGPU, 'draw_uncached')  # noqa: SLF001 the GPU record a PBRMesh draws through is what must carry no test path


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
