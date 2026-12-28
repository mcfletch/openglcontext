"""``load_gltf(clips=...)`` builds the animations it names and reads no keyframes for the others.  No GL, no network."""
import numpy as np
import pytest

from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.loaders.gltf.writer import _pack_glb

FLOAT = 5126
TRIANGLE = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.float32)


def _document():
    """A triangle moved by three clips named walk, idle and wave; each clip has its own times and values."""
    data = bytearray()
    views = []
    accessors = []

    def add(array, kind, count, **extra):
        data.extend(b'\0' * (-len(data) % 8))
        raw = np.ascontiguousarray(array).tobytes()
        views.append({'buffer': 0, 'byteOffset': len(data), 'byteLength': len(raw)})
        data.extend(raw)
        accessors.append({'bufferView': len(views) - 1, 'componentType': FLOAT, 'type': kind, 'count': count, **extra})
        return len(accessors) - 1

    add(TRIANGLE, 'VEC3', 3, min=[0, 0, 0], max=[1, 1, 0])
    animations = []
    for name, shift in (('walk', 1.0), ('idle', 2.0), ('wave', 3.0)):
        times = add(np.array([0.0, 1.0], np.float32), 'SCALAR', 2, min=[0.0], max=[1.0])
        values = add(np.array([[0, 0, 0], [shift, 0, 0]], np.float32), 'VEC3', 2)
        animations.append({'name': name, 'samplers': [{'input': times, 'output': values}],
                           'channels': [{'sampler': 0, 'target': {'node': 0, 'path': 'translation'}}]})
    document = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
                'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}], 'accessors': accessors,
                'bufferViews': views, 'buffers': [{'byteLength': len(data)}], 'animations': animations}
    return _pack_glb(document, bytes(data))


def _names(scene):
    return sorted(clip.name for clip in scene.animations)


class TestClipSelection:
    def test_every_clip_is_built_by_default(self):
        assert _names(load_gltf(_document())) == ['idle', 'walk', 'wave']

    def test_only_the_named_clips_are_built(self):
        assert _names(load_gltf(_document(), clips=['walk', 'wave'])) == ['walk', 'wave']

    def test_a_clip_that_was_built_is_the_one_in_the_file(self):
        scene = load_gltf(_document(), clips=['wave'])
        assert scene.animations[0].channels[0].sampler.values[-1][0] == pytest.approx(3.0)

    def test_the_keyframes_of_the_clips_left_out_are_never_read(self):
        shared = parse_gltf(_document())
        load_gltf(document=shared, clips=['idle'])
        decoded = {index for kind, index in shared.reads if kind == 'precise'}
        assert decoded == {3, 4}

    def test_a_name_the_file_does_not_have_builds_nothing(self):
        assert load_gltf(_document(), clips=['run']).animations == []

    def test_an_empty_selection_builds_no_clips(self):
        assert load_gltf(_document(), clips=[]).animations == []
