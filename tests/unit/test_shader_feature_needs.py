"""Which optional parts of the PBR program a draw needs, worked out from what it is drawn with.

The answer is read without GL and agrees with the program's own conditions: a part is
needed wherever its code in the fragment shader can change what a fragment looks like.
A part that is not needed can be compiled out of the program the draw is made with.
"""
import types

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.passes import shaderfeatures
from OpenGLContext.passes.shaderfeatures import (
    SHADER_FEATURES, appearance_needs, frame_needs, shape_needs, shader_features,
)
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.lightmap import Lightmap
from OpenGLContext.scenegraph.multitexture import MultiTexture
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph.reflector import PlanarReflector
from OpenGLContext.scenegraph.shaders import Shader
from OpenGLContext.scenegraph.water.surface import WaterStyle
from OpenGLContext.testing.memo import check_memo_inputs


def _texture():
    return ImageDataTexture(image=Image.fromarray(np.full((4, 4, 3), 200, np.uint8), 'RGB'))


def _appearance(**material):
    return Appearance(material=PhysicalMaterial(**material))


def _mesh(**named):
    return PBRMesh(positions=np.zeros((3, 3), 'f'), normals=np.zeros((3, 3), 'f'),
                   indices=np.array([0, 1, 2], np.uint32), **named)


class TestTheNamesAreParsed:
    @pytest.mark.parametrize('text', [None, '', '  ', 'all', 'ALL', 'auto', 'Auto'])
    def test_all_or_automatic_is_every_feature_in_the_full_program(self, text):
        assert shader_features(text) is None

    def test_none_is_no_optional_feature(self):
        assert shader_features('none') == frozenset()

    def test_a_list_is_those_features(self):
        assert shader_features(' Clearcoat, planar-reflection ') == frozenset(
            {'clearcoat', 'planar-reflection'})

    def test_automatic_is_asked_by_name(self):
        assert shaderfeatures.is_automatic('auto')
        assert shaderfeatures.is_automatic(' AUTO ')
        assert not shaderfeatures.is_automatic('all')
        assert not shaderfeatures.is_automatic(None)
        assert not shaderfeatures.is_automatic('clearcoat')


class TestWhatAMaterialNeeds:
    def test_a_plain_material_needs_no_optional_part(self):
        assert appearance_needs(_appearance(baseColor=(0.2, 0.5, 0.1), metallic=0.5)) == frozenset()

    def test_a_shape_with_no_appearance_needs_none(self):
        assert appearance_needs(None) == frozenset()

    def test_a_material_of_maps_the_program_always_reads_needs_none(self):
        material = PhysicalMaterial(baseTexture=_texture(), normalTexture=_texture(),
                                    metallicRoughnessTexture=_texture(),
                                    occlusionTexture=_texture(), emissiveTexture=_texture())
        assert appearance_needs(Appearance(material=material)) == frozenset()

    @pytest.mark.parametrize('field, value', [
        ('iridescence', 1.0), ('anisotropyStrength', 0.5), ('retroreflection', 0.3),
        ('diffuseTransmission', 0.4), ('attenuationDistance', 2.0)])
    def test_a_material_that_sets_an_extension_lobe_needs_the_extension_lobes(self, field, value):
        assert appearance_needs(_appearance(**{field: value})) == {'extension-lobes'}

    def test_a_material_with_every_lobe_at_rest_needs_none_of_them(self):
        assert appearance_needs(_appearance(
            iridescence=0.0, anisotropyStrength=0.0, retroreflection=0.0, diffuseTransmission=0.0)) == frozenset()

    def test_an_absorption_of_infinite_distance_is_none(self):
        from OpenGLContext.passes.pbrpass import NO_ATTENUATION
        assert appearance_needs(_appearance(attenuationDistance=NO_ATTENUATION)) == frozenset()

    def test_a_vrml97_material_needs_the_phong_equation(self):
        assert appearance_needs(Appearance(material=basenodes.Material(diffuseColor=(0.2, 0.4, 0.6)))) == {'phong'}

    def test_a_physical_material_does_not_need_the_phong_equation(self):
        assert 'phong' not in appearance_needs(_appearance(baseColor=(0.2, 0.4, 0.6)))

    def test_a_clearcoat_needs_the_clearcoat_lobe(self):
        assert appearance_needs(_appearance(clearcoat=0.8)) == {'clearcoat'}

    def test_a_clearcoat_of_none_needs_nothing(self):
        assert appearance_needs(_appearance(clearcoat=0.0)) == frozenset()

    def test_a_sheen_colour_needs_the_sheen_lobe(self):
        assert appearance_needs(_appearance(sheenColor=(0.2, 0.1, 0.0))) == {'sheen'}

    def test_a_transmissive_material_needs_the_transmission_lobe(self):
        assert appearance_needs(_appearance(transmission=0.5)) == {'transmission'}

    def test_an_extension_map_needs_the_extension_maps(self):
        assert appearance_needs(_appearance(clearcoatTexture=_texture())) == {'extension-textures'}

    def test_a_clearcoat_with_its_map_needs_both(self):
        assert appearance_needs(_appearance(clearcoat=0.5, clearcoatTexture=_texture())) == {
            'clearcoat', 'extension-textures'}

    def test_a_map_read_through_another_maps_sampler_needs_the_extension_maps(self):
        material = PhysicalMaterial(retroreflectionTexture=_texture())
        assert appearance_needs(Appearance(material=material)) == {'extension-textures'}

    def test_a_chain_of_texture_layers_needs_the_layers_and_the_maps_their_slots_use(self):
        layered = Appearance(material=PhysicalMaterial(),
                             texture=MultiTexture(texture=[_texture(), _texture()]))
        assert appearance_needs(layered) == {'texture-layers', 'extension-textures'}

    def test_a_lightmap_needs_the_lightmap_part_before_its_pictures_have_loaded(self):
        material = PhysicalMaterial(lightmap=Lightmap(texture=ImageDataTexture()))
        assert appearance_needs(Appearance(material=material)) == {'lightmap'}

    def test_a_lightmap_texture_needs_the_lightmap_part(self):
        assert appearance_needs(_appearance(lightmapTexture=_texture())) == {'lightmap'}

    def test_an_x3d_material_with_an_ambient_texture_needs_the_lightmap_part(self):
        # X3D's ambientTexture is read through the lightmap's sampler.
        from OpenGLContext import lighting
        lighting.use('x3d')
        try:
            material = basenodes.Material(ambientTexture=_texture())
            assert 'lightmap' in appearance_needs(Appearance(material=material))
            assert 'lightmap' not in appearance_needs(Appearance(material=basenodes.Material()))
            appearance = Appearance(material=basenodes.Material())
            assert 'lightmap' not in appearance_needs(appearance)
            appearance.material.ambientTexture = _texture()
            assert 'lightmap' in appearance_needs(appearance)
        finally:
            lighting.use('auto')

    def test_a_material_that_scatters_needs_the_scatter_buffer(self):
        assert appearance_needs(_appearance(multiscatterColor=(0.5, 0.2, 0.1))) == {'volume-scatter'}

    def test_an_alpha_masked_appearance_needs_the_alpha_test(self):
        assert 'alpha-test' in appearance_needs(Appearance(material=PhysicalMaterial(), alphaMode='MASK'))

    @pytest.mark.parametrize('mode', ['OPAQUE', 'BLEND', 'AUTO'])
    def test_an_appearance_that_is_not_masked_needs_no_alpha_test(self, mode):
        assert 'alpha-test' not in appearance_needs(Appearance(material=PhysicalMaterial(), alphaMode=mode))

    def test_an_appearance_with_fill_properties_needs_the_alpha_test(self):
        appearance = types.SimpleNamespace(material=PhysicalMaterial(), fillProperties=object())
        assert 'alpha-test' in shaderfeatures.compute_needs(appearance)

    def test_the_back_faces_material_counts(self):
        both = Appearance(material=PhysicalMaterial(), backMaterial=PhysicalMaterial(sheenColor=(1.0, 1.0, 1.0)))
        assert appearance_needs(both) == {'sheen'}

    def test_an_x3d_appearance_with_a_texture_and_no_physical_material_needs_none(self):
        assert appearance_needs(Appearance(texture=_texture())) == frozenset()

    def test_every_answer_is_a_feature_the_program_has(self):
        everything = _appearance(clearcoat=1.0, sheenColor=(1.0, 1.0, 1.0), transmission=1.0,
                                 clearcoatTexture=_texture(), multiscatterColor=(1.0, 1.0, 1.0))
        assert appearance_needs(everything) <= set(SHADER_FEATURES)


class TestWhatAShapeNeedsBeyondItsMaterial:
    def test_a_mirror_needs_the_reflection_atlas(self):
        look = _appearance(reflector=PlanarReflector())
        assert shape_needs(basenodes.Shape(geometry=_mesh(), appearance=look)) == {'planar-reflection'}

    def test_a_reflector_switched_off_leaves_the_surface_reading_the_probe(self):
        look = _appearance(reflector=PlanarReflector(enabled=False))
        assert shape_needs(basenodes.Shape(geometry=_mesh(), appearance=look)) == frozenset()

    def test_water_is_a_mirror_whatever_its_material(self):
        water = basenodes.Shape(geometry=_mesh(waveStyle=WaterStyle()), appearance=_appearance())
        assert shape_needs(water) == {'planar-reflection', 'water'}

    def test_a_surface_with_a_wave_style_needs_the_water_ripple(self):
        water = basenodes.Shape(geometry=_mesh(waveStyle=WaterStyle()), appearance=_appearance())
        assert 'water' in shape_needs(water)

    def test_a_surface_with_no_wave_style_does_not(self):
        assert 'water' not in shape_needs(basenodes.Shape(geometry=_mesh(), appearance=_appearance()))

    def test_a_plain_shape_needs_none(self):
        assert shape_needs(basenodes.Shape(geometry=_mesh(), appearance=_appearance())) == frozenset()

    def test_the_materials_parts_come_with_the_mirror(self):
        look = _appearance(reflector=PlanarReflector(), clearcoat=1.0)
        assert shape_needs(basenodes.Shape(geometry=_mesh(), appearance=look)) == {
            'planar-reflection', 'clearcoat'}

    def test_a_node_that_is_not_a_shape_needs_none(self):
        assert shape_needs(object()) == frozenset()

    def test_a_shape_drawn_by_a_shader_node_needs_none(self):
        shape = basenodes.Shape(geometry=_mesh(), appearance=Shader())
        assert appearance_needs(shape.drawnAppearance) == frozenset()
        assert shape_needs(shape) == frozenset()

    def test_a_shader_nodes_answer_is_kept_and_cleared_with_its_shape(self):
        shape = basenodes.Shape(geometry=_mesh(), appearance=Shader())
        shape_needs(shape)
        shape.appearance = _appearance(clearcoat=1.0)
        assert shape_needs(shape) == {'clearcoat'}


class TestWhatAFrameAddsForEveryDraw:
    def test_a_frame_with_nothing_special_adds_nothing(self):
        assert frame_needs() == frozenset()

    def test_environment_zones_need_the_zone_probes_and_the_loops_over_a_draws_zones(self):
        assert frame_needs(environment_zones=True) == {'zone-probes', 'zone-loops'}

    def test_a_zone_with_a_probe_of_its_own_adds_the_reads_of_it(self):
        assert frame_needs(environment_zones=True, own_zone_probes=True) == {'zone-probes', 'zone-loops', 'zone-own-probes'}
        assert frame_needs(own_zone_probes=True) == frozenset()

    def test_texture_projectors_need_the_layer_samplers_and_the_maps_their_slots_use(self):
        assert frame_needs(projectors=True) == {'texture-layers', 'extension-textures'}


class TestTheAnswerFollowsEveryInputItIsMadeFrom:
    def test_each_edit_turns_the_answer_over_and_the_next_puts_it_back(self):
        material = PhysicalMaterial()
        appearance = Appearance(material=material)
        other = PhysicalMaterial(sheenColor=(1.0, 0.0, 0.0))
        check_memo_inputs(lambda: appearance_needs(appearance), [
            ('material.clearcoat', lambda: setattr(material, 'clearcoat', 0.5)),
            ('material.clearcoat, cleared', lambda: setattr(material, 'clearcoat', 0.0)),
            ('material.sheenColor', lambda: setattr(material, 'sheenColor', (0.3, 0.3, 0.3))),
            ('material.sheenColor, cleared', lambda: setattr(material, 'sheenColor', (0.0, 0.0, 0.0))),
            ('material.transmission', lambda: setattr(material, 'transmission', 0.4)),
            ('material.transmission, cleared', lambda: setattr(material, 'transmission', 0.0)),
            ('material.clearcoatTexture', lambda: setattr(material, 'clearcoatTexture', _texture())),
            ('material.clearcoatTexture, cleared', lambda: setattr(material, 'clearcoatTexture', None)),
            ('material.multiscatterColor', lambda: setattr(material, 'multiscatterColor', (0.5, 0.5, 0.5))),
            ('material.iridescence', lambda: setattr(material, 'iridescence', 0.7)),
            ('material.iridescence, cleared', lambda: setattr(material, 'iridescence', 0.0)),
            ('material.anisotropyStrength', lambda: setattr(material, 'anisotropyStrength', 0.7)),
            ('material.anisotropyStrength, cleared', lambda: setattr(material, 'anisotropyStrength', 0.0)),
            ('material.retroreflection', lambda: setattr(material, 'retroreflection', 0.7)),
            ('material.retroreflection, cleared', lambda: setattr(material, 'retroreflection', 0.0)),
            ('material.diffuseTransmission', lambda: setattr(material, 'diffuseTransmission', 0.7)),
            ('material.diffuseTransmission, cleared', lambda: setattr(material, 'diffuseTransmission', 0.0)),
            ('material.attenuationDistance', lambda: setattr(material, 'attenuationDistance', 3.0)),
            ('material.attenuationDistance, cleared', lambda: setattr(material, 'attenuationDistance', 0.0)),
            ('material.lightmap', lambda: setattr(material, 'lightmap', Lightmap(texture=ImageDataTexture()))),
            ('material.lightmap, cleared', lambda: setattr(material, 'lightmap', None)),
            ('appearance.material, a VRML97 Material', lambda: setattr(appearance, 'material', basenodes.Material())),
            ('appearance.material, a physical one again', lambda: setattr(appearance, 'material', material)),
            ('appearance.texture', lambda: setattr(appearance, 'texture', MultiTexture(texture=[_texture()]))),
            ('appearance.texture, cleared', lambda: setattr(appearance, 'texture', None)),
            ('appearance.material', lambda: setattr(appearance, 'material', other)),
            ('appearance.material, put back', lambda: setattr(appearance, 'material', material)),
            ('appearance.alphaMode', lambda: setattr(appearance, 'alphaMode', 'MASK')),
            ('appearance.alphaMode, cleared', lambda: setattr(appearance, 'alphaMode', 'OPAQUE')),
            ('appearance.backMaterial', lambda: setattr(appearance, 'backMaterial', other)),
            ('appearance.backMaterial, cleared', lambda: setattr(appearance, 'backMaterial', None)),
        ], fresh=lambda: shaderfeatures.compute_needs(appearance))


class TestAShapesAnswerFollowsEveryInputItIsMadeFrom:
    def test_each_edit_turns_the_answer_over_and_the_next_puts_it_back(self):
        reflector = PlanarReflector()
        material = PhysicalMaterial(reflector=reflector)
        appearance = Appearance(material=material)
        mesh = _mesh()
        shape = basenodes.Shape(geometry=mesh, appearance=appearance)
        plain = Appearance(material=PhysicalMaterial())
        check_memo_inputs(lambda: shape_needs(shape), [
            ('reflector.enabled', lambda: setattr(reflector, 'enabled', False)),
            ('reflector.enabled, back', lambda: setattr(reflector, 'enabled', True)),
            ('shape.appearance', lambda: setattr(shape, 'appearance', plain)),
            ('shape.appearance, put back', lambda: setattr(shape, 'appearance', appearance)),
            ('material.reflector', lambda: setattr(material, 'reflector', None)),
            ('material.reflector, put back', lambda: setattr(material, 'reflector', reflector)),
            ('material.clearcoat', lambda: setattr(material, 'clearcoat', 0.5)),
            ('material.clearcoat, cleared', lambda: setattr(material, 'clearcoat', 0.0)),
            ('shape.appearance, plain', lambda: setattr(shape, 'appearance', plain)),
            ('geometry.waveStyle', lambda: setattr(mesh, 'waveStyle', WaterStyle())),
            ('geometry.waveStyle, cleared', lambda: setattr(mesh, 'waveStyle', None)),
            ('shape.geometry', lambda: setattr(shape, 'geometry', _mesh(waveStyle=WaterStyle()))),
        ], fresh=lambda: shaderfeatures._compute_shape_needs(shape))  # noqa: SLF001 the uncached answer the memo is checked against
