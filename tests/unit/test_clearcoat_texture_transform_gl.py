"""clearcoatTexture drawn through its KHR_texture_transform, from either coordinate set.

A quad wearing a map that is black in its left half (no coat) and white in its right half (a full coat). The transform
shrinks the coordinates into one half of the map, so the whole quad is drawn with a coat or without one.
"""
import base64
import io

import numpy as np
import pytest

from PIL import Image

from OpenGLContext.loaders.gltf import load_gltf
from OpenGLContext.loaders.gltf.writer import _pack_glb
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.scenes import drawn_image, scene_context

QUAD = np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0]], np.float32)
NORMAL = np.array([[0, 0, 1]] * 4, np.float32)
UV = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], np.float32)
INDICES = np.array([0, 1, 2, 0, 2, 3], np.uint16)
#: Offsets that put the shrunk coordinates in the middle of the map's black half and of its white half.
BLACK, WHITE = 0.2, 0.7


def _halves_uri():
    picture = Image.new('RGB', (8, 8), (0, 0, 0))
    picture.paste((255, 255, 255), (4, 0, 8, 8))
    out = io.BytesIO()
    picture.save(out, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(out.getvalue()).decode()


def _document(factor, offset=None, texcoord=0):
    """The quad's glTF with a coat of ``factor``, its map moved to ``offset`` and read from set ``texcoord``; None for no map."""
    blob = QUAD.tobytes() + NORMAL.tobytes() + UV.tobytes() + INDICES.tobytes()
    coat = {'clearcoatFactor': factor, 'clearcoatRoughnessFactor': 0.0}
    if offset is not None:
        coat['clearcoatTexture'] = {
            'index': 0, 'texCoord': texcoord,
            'extensions': {'KHR_texture_transform': {'offset': [offset, 0.0], 'scale': [0.1, 1.0]}}}
    doc = {
        'asset': {'version': '2.0'},
        'extensionsUsed': ['KHR_materials_clearcoat', 'KHR_texture_transform'],
        'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'NORMAL': 1, 'TEXCOORD_%d' % texcoord: 2},
                                    'indices': 3, 'material': 0}]}],
        'materials': [{'pbrMetallicRoughness': {
            'baseColorFactor': [0.0, 0.0, 0.1, 1.0], 'metallicFactor': 0.0, 'roughnessFactor': 1.0},
            'extensions': {'KHR_materials_clearcoat': coat}}],
        'textures': [{'source': 0}], 'images': [{'uri': _halves_uri()}],
        'accessors': [
            {'bufferView': 0, 'componentType': 5126, 'type': 'VEC3', 'count': 4, 'min': [-1, -1, 0], 'max': [1, 1, 0]},
            {'bufferView': 1, 'componentType': 5126, 'type': 'VEC3', 'count': 4},
            {'bufferView': 2, 'componentType': 5126, 'type': 'VEC2', 'count': 4},
            {'bufferView': 3, 'componentType': 5123, 'type': 'SCALAR', 'count': 6}],
        'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': 48},
                        {'buffer': 0, 'byteOffset': 48, 'byteLength': 48},
                        {'buffer': 0, 'byteOffset': 96, 'byteLength': 32},
                        {'buffer': 0, 'byteOffset': 128, 'byteLength': 12}],
        'buffers': [{'byteLength': len(blob)}],
    }
    return _pack_glb(doc, blob)


def _drawn(*document):
    scene = load_gltf(_document(*document))
    children = [basenodes.Viewpoint(position=(0, 0, 2.5)), scene.group]
    with scene_context(children, size=(64, 64)) as context:
        drawn_image(context)
        return drawn_image(context).astype(float)[16:48, 16:48, :3]


@pytest.mark.parametrize('texcoord', [0, 1])
def test_the_coat_map_is_read_through_its_transform(gl_context, texcoord):  # noqa: ARG001 the context the scenes are drawn in
    bare, coated = _drawn(0.0), _drawn(1.0)
    assert np.abs(coated - bare).mean() > 3.0, 'the coat shows in this light'
    assert np.abs(_drawn(1.0, WHITE, texcoord) - coated).mean() < 1.0
    assert np.abs(_drawn(1.0, BLACK, texcoord) - bare).mean() < 1.0
