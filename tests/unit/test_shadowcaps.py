"""Unit tests for shadow capability detection logic (no GL context)."""
import pytest
import OpenGL.GL as GL

from OpenGLContext.passes.shadowcaps import ShadowCapabilities


class TestTechniqueSelection:
    def test_baseline_33_has_cube_and_csm(self):
        caps = ShadowCapabilities.from_features(set(), (3, 3))
        assert caps.has_cube_shadow is True
        assert caps.point_technique == 'cube'
        # 3.3 (>= 3.2) has depth clamp
        assert caps.has_depth_clamp is True
        # but not 4.0-era features without the extension
        assert caps.has_texture_gather is False
        assert caps.has_cube_array is False

    def test_texture_gather_via_extension(self):
        caps = ShadowCapabilities.from_features({'GL_ARB_texture_gather'}, (3, 3))
        assert caps.has_texture_gather is True

    def test_texture_gather_via_version_40(self):
        caps = ShadowCapabilities.from_features(set(), (4, 0))
        assert caps.has_texture_gather is True
        assert caps.has_cube_array is True

    def test_the_layer_from_the_vertex_stage_comes_by_extension_or_version(self):
        assert ShadowCapabilities.from_features(set(), (4, 5)).has_vertex_layer is False
        assert ShadowCapabilities.from_features({'GL_ARB_shader_viewport_layer_array'}, (3, 3)).has_vertex_layer is True
        assert ShadowCapabilities.from_features({'GL_AMD_vertex_shader_layer'}, (3, 3)).has_vertex_layer is True
        assert ShadowCapabilities.from_features(set(), (4, 6)).has_vertex_layer is True

    def test_extension_name_without_gl_prefix(self):
        caps = ShadowCapabilities.from_features({'ARB_texture_cube_map_array'}, (3, 3))
        assert caps.has_cube_array is True

    def test_old_context_no_cube(self):
        caps = ShadowCapabilities.from_features(set(), (2, 1))
        assert caps.has_cube_shadow is False
        assert caps.point_technique == 'none'


class TestUnitBudget:
    # Packed layout: fixed cost is shadowArray + shadowArrayRaw = 2
    # fragment units; point shadows add one cube-array unit total, or one cube
    # sampler per light in the 3.3 fallback.

    def test_baseline_16_units_supports_full_four(self):
        # 16 - 4 reserved = 12 avail; fallback caps at HARD_MAX (4).
        caps = ShadowCapabilities.from_features(set(), (3, 3), max_texture_units=16)
        assert caps.max_shadow_lights(reserved_units=4) == 4

    def test_fallback_scales_with_units(self):
        # 10 units, 4 reserved -> 6 avail; minus the 2 array samplers = 4 cubes.
        caps = ShadowCapabilities.from_features(set(), (3, 3), max_texture_units=10)
        assert caps.max_shadow_lights(reserved_units=4) == 4
        # 9 units -> 5 avail -> 3 cube samplers -> 3 lights
        caps9 = ShadowCapabilities.from_features(set(), (3, 3), max_texture_units=9)
        assert caps9.max_shadow_lights(reserved_units=4) == 3

    def test_cube_array_independent_of_light_count(self):
        # With a cube-array all point shadows cost one unit, so a tight budget
        # still allows the most lights a cube-array driver has: eight, where
        # the written-out slots of the fallback hold four.
        caps = ShadowCapabilities.from_features(
            {'ARB_texture_cube_map_array'}, (3, 3), max_texture_units=8)
        assert caps.has_cube_array is True
        assert caps.max_shadow_lights(reserved_units=4) == 8

    def test_max_shadow_lights_never_zero(self):
        caps = ShadowCapabilities.from_features(set(), (3, 3), max_texture_units=4)
        assert caps.max_shadow_lights(reserved_units=4) == 1


class TestNoPhantomTiers:
    """3.17: only capabilities the renderer actually consumes are exposed; the
    detected-but-never-implemented tiers were removed so callers can't branch on
    a phantom feature."""

    def test_dropped_unimplemented_capability_fields(self):
        caps = ShadowCapabilities.from_features(set(), (3, 3))
        for dead in ('has_geometry_layered', 'has_float_color', 'has_seamless_cube',
                     'has_aniso', 'max_array_layers'):
            assert not hasattr(caps, dead), f"{dead} is unimplemented; should be gone"

    def test_dropped_phantom_technique_selectors(self):
        caps = ShadowCapabilities.from_features(set(), (3, 3))
        # 'single' directional technique and a pcf_kernel size were never consumed
        assert not hasattr(caps, 'directional_technique')
        assert not hasattr(caps, 'pcf_kernel')

    def test_retained_fields_are_the_consumed_ones(self):
        caps = ShadowCapabilities.from_features(set(), (3, 3))
        for kept in ('has_texture_gather', 'has_cube_shadow', 'has_cube_array',
                     'has_depth_clamp', 'max_texture_units', 'total_vram_mb'):
            assert hasattr(caps, kept)


class TestVramReading:
    """The video memory a driver reports becomes ``total_vram_mb``, and none is zero."""

    @staticmethod
    def detect_with(monkeypatch, limits):
        from OpenGLContext.render.capabilities import RenderCapabilities

        device = RenderCapabilities.from_strings('4.6', limits=limits, detected=True)
        monkeypatch.setattr(RenderCapabilities, 'detect', classmethod(lambda cls, *a, **k: device))
        return ShadowCapabilities._detect()  # noqa: SLF001 replaces a driver query, or tests its parse

    def test_kilobytes_become_megabytes(self, monkeypatch):
        assert self.detect_with(monkeypatch, {'video_memory_kb': 8 * 1024 * 1024}).total_vram_mb == 8 * 1024

    def test_no_report_is_unknown(self, monkeypatch):
        assert self.detect_with(monkeypatch, {}).total_vram_mb == 0


class TestDetectErrorPaths:
    def test_unit_query_failure_defaults_to_16(self, monkeypatch):
        """If GL_MAX_TEXTURE_IMAGE_UNITS can't be read, detect assumes 16."""
        monkeypatch.setattr(GL, 'glGetString', lambda _enum: b"3.3.0 NVIDIA")

        def boom(_enum):
            raise RuntimeError("no GL")

        monkeypatch.setattr(GL, 'glGetIntegerv', boom)
        caps = ShadowCapabilities.detect(None)
        assert caps.max_texture_units == 16
        assert caps.gl_version == (3, 3)

    def test_total_failure_uses_baseline(self, monkeypatch):
        """A GL query that raises outright degrades to the default 3.3 caps."""

        def boom(_enum):
            raise RuntimeError("no context")

        monkeypatch.setattr(GL, 'glGetString', boom)
        caps = ShadowCapabilities.detect(None)
        # cls() baseline
        assert caps.gl_version == (3, 3)
        assert caps.max_texture_units == 16
        assert caps.has_cube_shadow is True


if __name__ == '__main__':
    raise SystemExit(pytest.main([__file__, '-v']))
