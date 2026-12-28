"""The material extensions of a WebGPU draw: the block the shader reads, and the array of maps.

The packing is checked with no device.  The picture the shader makes of it is compared with desktop GL in
``test_webgpu_parity.py``.
"""

import math

import numpy as np
import pytest

from OpenGLContext.passes import pbrpass
from OpenGLContext.passes.device import materialextensions as material
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial


def factors_of(**fields):
    return pbrpass._material_factors(PhysicalMaterial(**fields))


def rows_of(block):
    return np.frombuffer(block[16:], np.float32).reshape(9, 4)


class TestTheLayersOfTheMaps:
    def test_a_material_with_no_extension_map_has_no_layers(self):
        assert material.extension_layers(['baseColor', 'normal']) == {}

    def test_each_extension_map_has_a_layer_in_channel_order(self):
        layers = material.extension_layers(['sheenColor', 'baseColor', 'clearcoat', 'thickness'])
        assert layers == {'clearcoat': 0, 'thickness': 1, 'sheenColor': 2}

    def test_every_extension_map_fits_the_five_bits_a_layer_has_in_the_block(self):
        assert len(material.EXTENSION_CHANNELS) == 17
        layers = material.extension_layers(list(material.EXTENSION_CHANNELS))
        block = material.pack_extension(factors_of(), layers)
        words = np.frombuffer(block[:16], np.uint32)
        # The first six maps are in the first word, the next six in the second and the rest in the fourth.
        decoded = [(int(words[(0, 1, 3)[i // 6]]) >> (5 * (i % 6))) & 31 for i in range(17)]
        assert decoded == [layer + 1 for layer in range(17)]

    def test_the_channels_are_in_the_order_the_mapping_numbers_them(self):
        from OpenGLContext.scenegraph import texturemapping

        first = material.FIRST_EXTENSION_CHANNEL
        assert texturemapping.CHANNELS[first:first + 17] == material.EXTENSION_CHANNELS


class TestTheBlock:
    def test_a_material_without_extensions_packs_the_default_block(self):
        assert material.pack_extension(factors_of(baseColor=(0.2, 0.3, 0.4))) == material.NO_EXTENSION

    def test_the_factors_are_in_the_rows_the_shader_reads(self):
        block = material.pack_extension(factors_of(
            clearcoat=0.7, clearcoatRoughness=0.2, clearcoatNormalScale=1.5, retroreflection=0.4,
            sheenColor=(0.1, 0.2, 0.3), sheenRoughness=0.6, specular=0.5, specularColor=(0.9, 0.8, 0.7),
            iridescence=0.8, iridescenceIor=1.4, iridescenceThicknessMin=120.0, iridescenceThicknessMax=480.0,
            anisotropyStrength=0.9, anisotropyRotation=0.5, diffuseTransmission=0.3,
            diffuseTransmissionColor=(0.4, 0.5, 0.6)))
        rows = rows_of(block)
        assert rows[0].tolist() == pytest.approx([0.7, 0.2, 1.5, 0.4])
        assert rows[1].tolist() == pytest.approx([0.1, 0.2, 0.3, 0.6])
        assert rows[2].tolist() == pytest.approx([0.9, 0.8, 0.7, 0.5])
        assert rows[3].tolist() == pytest.approx([0.8, 1.4, 120.0, 480.0])
        assert rows[4].tolist() == pytest.approx([math.cos(0.5), math.sin(0.5), 0.9, 0.0])
        assert rows[5].tolist() == pytest.approx([0.4, 0.5, 0.6, 0.3])

    def test_the_multiscatter_colour_and_the_distance_are_the_last_row(self):
        block = material.pack_extension(factors_of(multiscatterColor=(0.1, 0.2, 0.3), attenuationDistance=0.25, thickness=1.0))
        assert rows_of(block)[8].tolist() == pytest.approx([0.1, 0.2, 0.3, 0.25])

    def test_a_material_that_does_not_scatter_has_no_distance(self):
        assert rows_of(material.pack_extension(factors_of()))[8].tolist() == [0.0, 0.0, 0.0, 0.0]

    def test_the_layers_are_in_the_first_words(self):
        block = material.pack_extension(factors_of(), {'clearcoat': 0, 'diffuseTransmission': 1, 'multiscatterColor': 2})
        low, high, _unfilled, rest = np.frombuffer(block[:16], np.uint32)
        assert low == 1 << (5 * 2) and high == 0 and rest == (2 << 5) | (3 << (5 * 4))


class TestTangents:
    def test_an_anisotropic_material_wants_tangents(self):
        assert material.wants_tangents(factors_of(anisotropyStrength=0.5), {})

    def test_a_clearcoat_normal_map_wants_tangents(self):
        assert material.wants_tangents(factors_of(), {'clearcoatNormal': 0})

    def test_other_materials_do_not(self):
        assert not material.wants_tangents(factors_of(clearcoat=1.0), {'clearcoat': 0})


class TestThePictures:
    def test_maps_of_one_size_are_kept_as_they_are(self):
        first = np.arange(4 * 4 * 4, dtype=np.uint8).reshape(4, 4, 4)
        second = first[::-1].copy()
        found = material.extension_images({'thickness': second, 'clearcoat': first})
        assert [each.tolist() for each in found] == [first.tolist(), second.tolist()]

    def test_a_smaller_map_is_resampled_to_the_largest_width_and_height(self):
        small = np.full((2, 2, 4), 200, np.uint8)
        large = np.zeros((8, 4, 4), np.uint8)
        found = material.extension_images({'clearcoat': small, 'thickness': large})
        assert [each.shape for each in found] == [(8, 4, 4), (8, 4, 4)]
        assert found[0].min() == found[0].max() == 200


class TestDocumentLighting:
    def test_a_documents_material_has_its_flag_and_its_ambient_and_shininess_in_the_x3d_row(self):
        from OpenGLContext.scenegraph.basenodes import Material

        factors = pbrpass.phong_factors(Material(ambientIntensity=0.4, shininess=0.25))
        row = rows_of(material.pack_extension(factors))[6]
        assert row.tolist() == pytest.approx([pbrpass.PHONG_BIT, 0.4, 0.25, 0.0])

    @pytest.mark.parametrize('cull, front, winding', [
        ('none', 'ccw', 0.0), ('none', 'cw', 0.0), ('back', 'ccw', 1.0), ('back', 'cw', -1.0),
        ('front', 'ccw', -1.0), ('front', 'cw', 1.0)])
    def test_the_winding_a_draw_of_lines_culls_by(self, cull, front, winding):
        assert material.wire_winding(cull, front) == winding
        assert rows_of(material.pack_extension(factors_of(), None, None, winding))[6][3] == winding

    def test_a_hatch_is_a_colour_and_a_style(self):
        from OpenGLContext.scenegraph.drawproperties import FillStyle

        row = rows_of(material.pack_extension(factors_of(), None, FillStyle(True, 5, (0.1, 0.2, 0.3))))[7]
        assert row.tolist() == pytest.approx([0.1, 0.2, 0.3, 5.0])

    def test_no_fill_properties_is_filled_and_not_hatched(self):
        block = material.pack_extension(factors_of())
        assert np.frombuffer(block[:16], np.uint32).tolist() == [0, 0, 0, 0]
        assert rows_of(block)[7][3] == 0.0

    def test_polygons_that_are_not_filled_are_flagged_in_the_head(self):
        from OpenGLContext.scenegraph.drawproperties import FillStyle

        block = material.pack_extension(factors_of(), None, FillStyle(False, 6, (1.0, 1.0, 1.0)))
        assert np.frombuffer(block[:16], np.uint32)[2] == 1


class TestOmissions:
    """The parts of the lit surface a draw's mapping block leaves out of its pipeline."""

    @staticmethod
    def mapping_of(extension=None, glass=None, layers=None):
        from OpenGLContext.passes.device import layerplan, framescene
        from OpenGLContext.scenegraph import texturemapping

        return framescene.mapping_bytes(
            texturemapping.IDENTITY, framescene.NO_GLASS if glass is None else glass,
            material.NO_EXTENSION if extension is None else extension, layerplan.NO_LAYERS if layers is None else layers)

    @staticmethod
    def kept(found):
        return {name for name, bit in material.OMISSIONS.items() if not found & bit}

    def test_a_material_with_no_extension_omits_every_part(self):
        found = material.omissions(self.mapping_of())
        assert found == sum(material.OMISSIONS.values())

    @pytest.mark.parametrize('fields, name', [
        ({'clearcoat': 0.5}, 'coat'), ({'retroreflection': 0.5}, 'coat'), ({'sheenColor': (0.1, 0.0, 0.0)}, 'sheen'),
        ({'anisotropyStrength': 0.4}, 'anisotropy'), ({'iridescence': 0.3}, 'iridescence'),
        ({'diffuseTransmission': 0.2}, 'translucency')])
    def test_a_factor_keeps_its_own_part(self, fields, name):
        found = material.omissions(self.mapping_of(material.pack_extension(factors_of(**fields))))
        assert self.kept(found) == {name}

    def test_volume_scatter_keeps_the_translucent_part(self):
        flagged = dict(factors_of(), flags=pbrpass.VOLUME_SCATTER_BIT)
        found = material.omissions(self.mapping_of(material.pack_extension(flagged)))
        assert self.kept(found) == {'translucency'}

    def test_glass_keeps_the_transmission_part(self):
        from OpenGLContext.passes.device import framescene

        found = material.omissions(self.mapping_of(glass=framescene.pack_glass(transmission=0.8)))
        assert self.kept(found) == {'transmission'}

    def test_an_extension_map_keeps_the_extension_maps(self):
        layers = material.extension_layers(['thickness'])
        found = material.omissions(self.mapping_of(material.pack_extension(factors_of(), layers)))
        assert self.kept(found) == {'extension maps'}

    def test_a_documents_lighting_keeps_the_document_part(self):
        from OpenGLContext.scenegraph.basenodes import Material
        from OpenGLContext.scenegraph.drawproperties import FillStyle

        phong = material.pack_extension(pbrpass.phong_factors(Material()))
        assert self.kept(material.omissions(self.mapping_of(phong))) == {'document'}
        hatched = material.pack_extension(factors_of(), None, FillStyle(True, 5, (0.1, 0.2, 0.3)))
        assert self.kept(material.omissions(self.mapping_of(hatched))) == {'document'}
        unfilled = material.pack_extension(factors_of(), None, FillStyle(False, 6, (1.0, 1.0, 1.0)))
        assert self.kept(material.omissions(self.mapping_of(unfilled))) == {'document'}

    def test_a_texture_chain_keeps_the_document_part(self):
        from OpenGLContext.passes.device import layerplan

        layers = bytearray(self.mapping_of()[material.LAYERS_OFFSET:material.LAYERS_OFFSET + layerplan.LAYER_BYTES])
        layers[:4] = np.array([2], np.uint32).tobytes()
        found = material.omissions(self.mapping_of(layers=bytes(layers)))
        assert self.kept(found) == {'document'}

    def test_the_bits_are_the_shaders(self):
        from pathlib import Path

        import OpenGLContext

        source = (Path(OpenGLContext.__file__).parent / 'shaders' / 'slang' / '_lit_frame.slang').read_text()
        for name, bit in material.OMISSIONS.items():
            constant = 'OMIT_' + name.upper().replace(' ', '_')
            assert 'static const uint %s = %du;' % (constant, bit) in source
