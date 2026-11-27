"""A material's lightmap in glTF: ``OGLC_materials_lightmap`` written and read back (no GL)."""
import json

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.loaders import gltf
from OpenGLContext.loaders.gltf.writer import SceneNode, write_glb
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.lightmap import Lightmap, LightmapAtlas
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.scenegraph.shape import Shape
from tests.unit.lightmap_scenes import brick_wall, directional_lightmap, irradiance_lightmap


def _glb(lightmap):
    shape = brick_wall(lightmap)[-1]
    return write_glb(SceneNode(mesh=shape.geometry))


def _json(blob):
    length = int.from_bytes(blob[12:16], 'little')
    return json.loads(blob[20:20 + length])


def _material(blob):
    scene = gltf.load_gltf(blob)
    found = []

    def walk(node):
        if isinstance(node, Shape):
            found.append(node)
        for child in getattr(node, 'children', None) or []:
            walk(child)
    walk(scene.group)
    return found[0].appearance.material


def test_the_extension_is_written_with_both_textures_the_set_and_the_intensity():
    blob = _glb(directional_lightmap((0.2, 0.3, 0.4), (0, 1, 0), (1, 1, 1), uvSet=1, intensity=2.5))
    document = _json(blob)
    block = document['materials'][0]['extensions']['OGLC_materials_lightmap']
    assert block['intensity'] == 2.5
    assert block['lightmapTexture']['texCoord'] == 1
    assert block['directionTexture']['texCoord'] == 1
    assert block['lightmapTexture']['index'] != block['directionTexture']['index']
    assert 'OGLC_materials_lightmap' in document['extensionsUsed']


def test_a_lightmap_reads_back_with_its_images_set_and_intensity():
    lightmap = directional_lightmap((0.2, 0.3, 0.4), (0, 1, 0), (1, 1, 1), intensity=2.5)
    sent = np.asarray(lightmap.texture.image)
    back = _material(_glb(lightmap)).lightmap
    assert isinstance(back, Lightmap)
    assert (back.uvSet, back.intensity) == (1, 2.5)
    assert np.array_equal(np.asarray(back.texture.image.convert('RGBA')), sent)
    assert back.directional
    assert isinstance(back.texture_for_pass(), LightmapAtlas)


def test_an_irradiance_lightmap_has_no_direction_texture():
    back = _material(_glb(irradiance_lightmap((0.5, 0.5, 0.5)))).lightmap
    assert back.texture and not back.directionTexture
    assert not back.directional


def test_a_material_without_a_lightmap_writes_no_extension():
    lightmap = None
    shape = brick_wall(lightmap)[-1]
    document = _json(write_glb(SceneNode(mesh=shape.geometry)))
    assert 'OGLC_materials_lightmap' not in document.get('extensionsUsed', [])
    assert not _material(write_glb(SceneNode(mesh=shape.geometry))).lightmap
