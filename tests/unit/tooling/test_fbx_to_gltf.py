"""``scripts/fbx_to_gltf.py``: the materials it rebuilds from an FBX's textures, and the conversion of a small FBX Blender writes.

The texture and material arithmetic runs on generated images and a hand-made GLB.  The conversion of a whole FBX needs Blender and is
skipped where there is none.
"""
from __future__ import annotations

import importlib.util
import io
import json
import pathlib
import shutil
import subprocess
import sys
import textwrap
import urllib.parse
from types import ModuleType
from typing import Any

import numpy as np
import pytest
from PIL import Image
from OpenGLContext.testing.paths import tests_root

SCRIPT = tests_root(__file__).parent / 'scripts' / 'fbx_to_gltf.py'


@pytest.fixture(scope='module')
def converter() -> ModuleType:
    spec = importlib.util.spec_from_file_location('fbx_to_gltf_under_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def save(path: pathlib.Path, pixels: Any, mode: str = 'RGBA') -> str:
    Image.fromarray(np.asarray(pixels, dtype=np.uint8), mode).save(path)
    return str(path)


def noise(width: int = 16, height: int = 16, channels: int = 4, seed: int = 1) -> Any:
    return np.random.default_rng(seed).integers(0, 256, (height, width, channels), dtype=np.uint8)


def shell(converter: ModuleType, materials: list[str]) -> bytes:
    """A GLB with no geometry and the named materials, as Blender writes them."""
    document = {'asset': {'version': '2.0'}, 'materials': [{'name': name, 'pbrMetallicRoughness': {}} for name in materials]}
    return converter.write_glb(document, b'')


def finish(converter: ModuleType, entries: dict[str, Any], tmp_path: pathlib.Path, **options: Any) -> tuple[dict[str, Any], bytes, Any]:
    """The materials of ``entries`` rebuilt: ``(document, binary, report)``."""
    report = converter.Report()
    given = converter.Options(workers=1, **options)
    glb = converter.finish(shell(converter, list(entries)), {'materials': entries}, given, report, str(tmp_path))
    document, binary = converter.read_glb(glb)
    return document, binary, report


class TestGlb:
    def test_a_document_and_a_binary_chunk_survive_a_round_trip(self, converter):
        data = converter.write_glb({'asset': {'version': '2.0'}, 'extra': [1, 2, 3]}, b'abcde')
        document, binary = converter.read_glb(data)
        assert document['extra'] == [1, 2, 3]
        assert binary.startswith(b'abcde') and len(binary) % 4 == 0
        assert len(data) % 4 == 0

    def test_a_file_that_is_not_a_glb_is_refused(self, converter):
        with pytest.raises(ValueError, match='GLB'):
            converter.read_glb(b'glTF-not-really-a-glb-file')


class TestAlphaClass:
    def test_a_map_with_no_alpha_below_250_is_opaque(self, converter):
        assert converter.alpha_class(np.full((8, 8), 255, np.uint8)) == 'opaque'

    def test_a_cutout_of_0_and_255_is_a_mask(self, converter):
        alpha = np.zeros((8, 8), np.uint8)
        alpha[:, 4:] = 255
        assert converter.alpha_class(alpha) == 'mask'

    def test_a_map_of_gradients_is_soft(self, converter):
        assert converter.alpha_class(np.tile(np.arange(0, 256, 4, dtype=np.uint8), (64, 1))) == 'blend'


class TestTextures:
    def convert(self, converter, path, role, tmp_path, **options):
        return converter.convert_texture((str(path), role, converter.Options(workers=1, **options)))[2]

    def test_a_base_colour_map_with_alpha_is_a_png_and_one_without_is_a_jpeg(self, converter, tmp_path):
        pixels = noise()
        pixels[..., 3] = 255
        opaque = self.convert(converter, save(tmp_path / 'opaque.png', pixels), 'baseColor', tmp_path)
        pixels[:8, :, 3] = 0
        cutout = self.convert(converter, save(tmp_path / 'cutout.png', pixels), 'baseColor', tmp_path)
        assert (opaque.mime, opaque.alpha) == ('image/jpeg', 'opaque')
        assert (cutout.mime, cutout.alpha) == ('image/png', 'mask')

    def test_a_map_of_one_colour_is_answered_as_its_colour_and_no_image(self, converter, tmp_path):
        path = save(tmp_path / 'flat.png', np.tile(np.array([0, 188, 255, 255], np.uint8), (16, 16, 1)))
        texture = self.convert(converter, path, 'specular', tmp_path)
        assert texture.uniform == (255, 188, 255, 255)
        assert texture.data == b''

    def test_a_directx_normal_map_has_its_green_channel_inverted(self, converter, tmp_path):
        pixels = np.tile(np.array([200, 30, 255, 255], np.uint8), (16, 16, 1))
        pixels[0, 0] = (10, 10, 255, 255)
        path = save(tmp_path / 'n.png', pixels)
        flipped = self.convert(converter, path, 'normal', tmp_path, normal_format='png')
        kept = self.convert(converter, path, 'normal', tmp_path, normal_format='png', normal_convention='opengl')
        green = np.asarray(Image.open(io.BytesIO(flipped.data)))[8, 8, 1]
        assert green == 225
        assert np.asarray(Image.open(io.BytesIO(kept.data)))[8, 8, 1] == 30

    def test_a_two_channel_normal_map_gets_its_blue_channel_from_the_other_two(self, converter, tmp_path):
        pixels = noise(channels=3)
        pixels[..., 0] = 128
        pixels[..., 1] = 128
        pixels[..., 2] = 0
        pixels[0, 0] = (255, 128, 0)
        path = save(tmp_path / 'bc5.png', pixels, 'RGB')
        texture = self.convert(converter, path, 'normal', tmp_path, normal_format='png')
        blue = np.asarray(Image.open(io.BytesIO(texture.data)))[8, 8, 2]
        assert blue > 250

    def test_a_specular_map_with_a_constant_red_channel_has_no_occlusion(self, converter, tmp_path):
        pixels = noise()
        pixels[..., 0] = 0
        texture = self.convert(converter, save(tmp_path / 'orm.png', pixels), 'specular', tmp_path)
        assert not texture.occlusion
        varied = self.convert(converter, save(tmp_path / 'orm2.png', noise()), 'specular', tmp_path)
        assert varied.occlusion

    def test_textures_are_scaled_to_the_size_limit(self, converter, tmp_path):
        path = save(tmp_path / 'big.png', noise(64, 32))
        texture = self.convert(converter, path, 'baseColor', tmp_path, max_texture_size=16)
        assert texture.size == (16, 8)

    def test_a_black_emissive_map_is_marked_black(self, converter, tmp_path):
        path = save(tmp_path / 'e.png', np.zeros((8, 8, 4), np.uint8))
        assert self.convert(converter, path, 'emissive', tmp_path).black


class TestMaterials:
    def entry(self, tmp_path, **paths):
        return {'textures': paths, 'factors': {'baseColor': [1.0, 1.0, 1.0, 1.0], 'metallic': 1.0, 'roughness': 0.55, 'alpha': 1.0}}

    def test_the_maps_become_the_materials_textures(self, converter, tmp_path):
        pixels = noise()
        pixels[..., 3] = 255
        entry = self.entry(tmp_path, baseColor=save(tmp_path / 'c.png', pixels), normal=save(tmp_path / 'n.png', noise()),
                           specular=save(tmp_path / 'm.png', noise(seed=2)), emissive=save(tmp_path / 'e.png', noise(seed=3)))
        document, _binary, report = finish(converter, {'Wall': entry}, tmp_path)
        material = document['materials'][0]
        pbr = material['pbrMetallicRoughness']
        assert material['name'] == 'Wall'
        assert 'baseColorTexture' in pbr and 'normalTexture' in material and 'emissiveTexture' in material
        assert pbr['metallicRoughnessTexture']['index'] == material['occlusionTexture']['index']
        assert (pbr['metallicFactor'], pbr['roughnessFactor']) == (1.0, 1.0)
        assert material['emissiveFactor'] == [1.0, 1.0, 1.0]
        assert (material['alphaMode'], material['doubleSided']) == ('OPAQUE', False)
        assert len(document['textures']) == len(document['images']) == 4
        assert report.counts['materials: opaque'] == 1

    def test_a_constant_specular_map_becomes_roughness_and_metalness_factors(self, converter, tmp_path):
        entry = self.entry(tmp_path, specular=save(tmp_path / 'm.png', np.tile(np.array([0, 188, 255, 255], np.uint8), (16, 16, 1))))
        material = finish(converter, {'Metal': entry}, tmp_path)[0]['materials'][0]
        pbr = material['pbrMetallicRoughness']
        assert pbr['roughnessFactor'] == pytest.approx(188 / 255, abs=1e-4)
        assert pbr['metallicFactor'] == 1.0
        assert 'metallicRoughnessTexture' not in pbr and 'occlusionTexture' not in material

    def test_specular_maps_are_left_out_when_asked(self, converter, tmp_path):
        entry = self.entry(tmp_path, specular=save(tmp_path / 'm.png', noise()))
        material = finish(converter, {'M': entry}, tmp_path, specular_map='none')[0]['materials'][0]
        assert 'metallicRoughnessTexture' not in material['pbrMetallicRoughness']
        assert material['pbrMetallicRoughness']['roughnessFactor'] == 0.55

    def test_a_cutout_base_colour_is_a_double_sided_mask(self, converter, tmp_path):
        pixels = noise()
        pixels[:8, :, 3] = 0
        pixels[8:, :, 3] = 255
        material = finish(converter, {'Leaf': self.entry(tmp_path, baseColor=save(tmp_path / 'l.png', pixels))}, tmp_path)[0]['materials'][0]
        assert (material['alphaMode'], material['alphaCutoff'], material['doubleSided']) == ('MASK', 0.5, True)

    def test_a_base_colour_with_soft_alpha_is_cut_out_unless_blending_is_asked_for(self, converter, tmp_path):
        pixels = noise()
        pixels[..., 3] = np.tile(np.arange(0, 256, 16, dtype=np.uint8), (16, 1))
        path = save(tmp_path / 's.png', pixels)
        cut = finish(converter, {'Soft': self.entry(tmp_path, baseColor=path)}, tmp_path)
        blended = finish(converter, {'Soft': self.entry(tmp_path, baseColor=path)}, tmp_path, soft_alpha='blend')
        assert cut[0]['materials'][0]['alphaMode'] == 'MASK'
        assert cut[2].counts['base colour maps with soft alpha cut at the cutoff'] == 1
        assert blended[0]['materials'][0]['alphaMode'] == 'BLEND'

    def test_an_opacity_below_one_makes_the_material_blend(self, converter, tmp_path):
        entry = self.entry(tmp_path)
        entry['factors']['alpha'] = 0.2
        material = finish(converter, {'Glass': entry}, tmp_path)[0]['materials'][0]
        assert material['alphaMode'] == 'BLEND'
        assert material['pbrMetallicRoughness']['baseColorFactor'][3] == pytest.approx(0.2)

    def test_the_double_sided_suffix_of_a_name_is_read(self, converter, tmp_path):
        entries = {'Plant.DoubleSided': self.entry(tmp_path), 'Wall': self.entry(tmp_path)}
        sides = [each['doubleSided'] for each in finish(converter, entries, tmp_path)[0]['materials']]
        assert sides == [True, False]

    def test_double_sided_can_be_set_for_every_material(self, converter, tmp_path):
        material = finish(converter, {'Wall': self.entry(tmp_path)}, tmp_path, double_sided='all')[0]['materials'][0]
        assert material['doubleSided'] is True

    def test_an_override_is_merged_into_the_materials_it_names(self, converter, tmp_path):
        overrides = {'^Glass': {'alphaMode': 'OPAQUE', 'extensions': {'KHR_materials_transmission': {'transmissionFactor': 1.0}}}}
        entries = {'Glass1': self.entry(tmp_path), 'Wall': self.entry(tmp_path)}
        document = finish(converter, entries, tmp_path, overrides=overrides)[0]
        glass, wall = document['materials']
        assert glass['extensions']['KHR_materials_transmission']['transmissionFactor'] == 1.0
        assert 'extensions' not in wall
        assert 'KHR_materials_transmission' in document['extensionsUsed']

    def test_the_emissive_strength_is_written_as_the_extension(self, converter, tmp_path):
        entry = self.entry(tmp_path, emissive=save(tmp_path / 'e.png', noise(seed=3)))
        document = finish(converter, {'Lamp': entry}, tmp_path, emissive_strength=5.0)[0]
        assert document['materials'][0]['extensions']['KHR_materials_emissive_strength']['emissiveStrength'] == 5.0
        assert 'KHR_materials_emissive_strength' in document['extensionsUsed']

    def test_a_missing_texture_is_reported_and_the_material_has_none(self, converter, tmp_path):
        entry = self.entry(tmp_path, baseColor=str(tmp_path / 'gone.png'))
        document, _binary, report = finish(converter, {'Wall': entry}, tmp_path)
        assert 'baseColorTexture' not in document['materials'][0]['pbrMetallicRoughness']
        assert any('texture missing' in note for note in report.notes)

    def test_a_texture_two_materials_share_is_one_image(self, converter, tmp_path):
        path = save(tmp_path / 'shared.png', noise())
        entries = {'A': self.entry(tmp_path, baseColor=path), 'B': self.entry(tmp_path, baseColor=path)}
        document = finish(converter, entries, tmp_path)[0]
        assert len(document['images']) == 1
        assert [m['pbrMetallicRoughness']['baseColorTexture']['index'] for m in document['materials']] == [0, 0]

    def test_light_intensities_are_multiplied(self, converter, tmp_path):
        document = {'asset': {'version': '2.0'}, 'extensions': {'KHR_lights_punctual': {'lights': [{'type': 'point', 'intensity': 10.0}]}}}
        report = converter.Report()
        glb = converter.finish(converter.write_glb(document, b''), {'materials': {}}, converter.Options(light_scale=0.5, workers=1), report)
        assert converter.read_glb(glb)[0]['extensions']['KHR_lights_punctual']['lights'][0]['intensity'] == 5.0

    def test_cameras_lose_their_scale_and_get_the_clip_planes(self, converter, tmp_path):
        document = {'asset': {'version': '2.0'}, 'nodes': [{'camera': 0, 'scale': [0.01, 0.01, 0.01]}],
                    'cameras': [{'type': 'perspective', 'perspective': {'yfov': 0.6, 'znear': 1e-5, 'zfar': 16.0}}],
                    'animations': [{'channels': [{'sampler': 0, 'target': {'node': 0, 'path': 'scale'}},
                                                 {'sampler': 1, 'target': {'node': 0, 'path': 'translation'}}], 'samplers': []}]}
        glb = converter.finish(converter.write_glb(document, b''), {'materials': {}}, converter.Options(workers=1), converter.Report())
        result = converter.read_glb(glb)[0]
        assert 'scale' not in result['nodes'][0]
        assert result['cameras'][0]['perspective'] == {'yfov': 0.6, 'znear': 0.05}
        assert [c['target']['path'] for c in result['animations'][0]['channels']] == ['translation']


class TestTextureDirectory:
    def test_textures_are_written_beside_the_glb_and_named_by_a_relative_uri(self, converter, tmp_path):
        pixels = noise()
        pixels[..., 3] = 255
        source = save(tmp_path / 'My Wall.png', pixels)
        out = tmp_path / 'out'
        out.mkdir()
        entry = {'textures': {'baseColor': source}, 'factors': {}}
        report = converter.Report()
        glb = converter.finish(shell(converter, ['Wall']), {'materials': {'Wall': entry}},
                               converter.Options(texture_dir=str(out / 'tex'), workers=1), report, str(out))
        document, binary = converter.read_glb(glb)
        uri = document['images'][0]['uri']
        assert not binary
        assert uri.startswith('tex/My%20Wall.baseColor.')
        assert (out / urllib.parse.unquote(uri)).is_file()

    def test_a_texture_already_in_the_directory_is_not_written_again(self, converter, tmp_path):
        source = save(tmp_path / 'wall.png', noise())
        job = (source, 'baseColor', converter.Options(texture_dir=str(tmp_path / 'tex'), workers=1))
        first = converter.convert_texture(job)[2]
        target = tmp_path / 'tex' / first.uri
        stamp = target.stat().st_mtime_ns
        converter.convert_texture(job)
        assert target.stat().st_mtime_ns == stamp


def blender_path() -> str | None:
    return shutil.which('blender')


def make_fbx(path: pathlib.Path, texture: pathlib.Path, normal: pathlib.Path) -> None:
    """Write an FBX of a 2 m cube, with a textured material, a camera and a light, from Blender."""
    script = path.parent / 'make_fbx.py'
    script.write_text(textwrap.dedent('''
        import bpy, sys
        out, color, normal = sys.argv[-3:]
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.mesh.primitive_cube_add(size=2.0)
        cube = bpy.context.object
        cube.name = 'Crate'
        material = bpy.data.materials.new('Crate.DoubleSided')
        material.use_nodes = True
        tree = material.node_tree
        bsdf = tree.nodes['Principled BSDF']
        image = tree.nodes.new('ShaderNodeTexImage')
        image.image = bpy.data.images.load(color)
        tree.links.new(image.outputs['Color'], bsdf.inputs['Base Color'])
        nmap = tree.nodes.new('ShaderNodeNormalMap')
        nimage = tree.nodes.new('ShaderNodeTexImage')
        nimage.image = bpy.data.images.load(normal)
        tree.links.new(nimage.outputs['Color'], nmap.inputs['Color'])
        tree.links.new(nmap.outputs['Normal'], bsdf.inputs['Normal'])
        cube.data.materials.append(material)
        bpy.ops.object.camera_add(location=(0, -8, 2))
        bpy.ops.object.light_add(type='POINT', location=(2, 2, 4))
        bpy.ops.export_scene.fbx(filepath=out, path_mode='ABSOLUTE')
        '''))
    subprocess.run([str(blender_path()), '-b', '--factory-startup', '-P', str(script), '--', str(path), str(texture), str(normal)],
                   check=True, capture_output=True)


@pytest.fixture(scope='module')
def converted(converter, tmp_path_factory):
    """``(document, binary, report)`` of a crate FBX converted by Blender."""
    if blender_path() is None:
        pytest.skip('Blender is not installed')
    folder = tmp_path_factory.mktemp('fbx')
    color, normal = folder / 'crate_color.png', folder / 'crate_normal.png'
    pixels = noise(32, 32)
    pixels[..., 3] = 255
    save(color, pixels)
    save(normal, noise(32, 32, seed=5))
    fbx = folder / 'crate.fbx'
    make_fbx(fbx, color, normal)
    target = folder / 'crate.glb'
    report = converter.convert(str(fbx), str(target), converter.Options(workers=1, animations='none'), blender_path())
    document, binary = converter.read_glb(target.read_bytes())
    return document, binary, report


@pytest.mark.skipif(blender_path() is None, reason='Blender is not installed')
class TestConversion:
    def test_the_cube_is_two_metres_wide_with_no_scale_left_on_a_node(self, converter, converted):
        document = converted[0]
        crate = next(n for n in document['nodes'] if n.get('name') == 'Crate')
        assert 'scale' not in crate or crate['scale'] == [1.0, 1.0, 1.0]
        position = document['accessors'][document['meshes'][crate['mesh']]['primitives'][0]['attributes']['POSITION']]
        assert np.array(position['max']) - np.array(position['min']) == pytest.approx([2.0, 2.0, 2.0], abs=1e-4)

    def test_the_material_has_the_textures_the_fbx_names(self, converted):
        document = converted[0]
        material = next(m for m in document['materials'] if m['name'].startswith('Crate'))
        assert 'baseColorTexture' in material['pbrMetallicRoughness']
        assert 'normalTexture' in material
        assert material['doubleSided'] is True
        assert document['images'][0]['mimeType'] in ('image/jpeg', 'image/png')

    def test_the_camera_and_the_light_are_kept(self, converted):
        document = converted[0]
        assert len(document['cameras']) == 1
        assert len(document['extensions']['KHR_lights_punctual']['lights']) == 1

    def test_the_report_counts_what_was_written(self, converted):
        counts = converted[2].counts
        assert counts['triangles (as placed)'] == 12
        assert counts['materials'] == 1
        assert counts['texture files read'] == 2

    def test_the_command_line_writes_the_glb_and_the_report(self, converter, tmp_path_factory):
        folder = tmp_path_factory.mktemp('cli')
        save(folder / 'c.png', noise(8, 8))
        save(folder / 'n.png', noise(8, 8, seed=2))
        make_fbx(folder / 'a.fbx', folder / 'c.png', folder / 'n.png')
        status = converter.main([str(folder / 'a.fbx'), str(folder / 'a.glb'), '--blender', str(blender_path()), '--report', str(folder / 'r.json'),
                                 '--texture-dir', str(folder / 'tex'), '--workers', '1'])
        assert status == 0
        assert (folder / 'a.glb').is_file()
        assert json.loads((folder / 'r.json').read_text())['counts']['materials'] == 1
        assert list((folder / 'tex').glob('*.jp*g')) or list((folder / 'tex').glob('*.png'))
