"""A figure as a skinned glTF 2.0 binary the engine loads as a ``CharacterModel``.

The skeleton is the rig's bones as nodes under ``root``, named as VRM humanoid
bones with identity rest rotations; each part (body, eyes, garments) is a mesh
skinned to it; the retargeted clips are animations on it. Textures are
embedded as PNG.
"""

from __future__ import annotations

import io
import json
import struct
from typing import Optional

import numpy as np
from PIL import Image

from figure import Figure, Part

FLOAT, UNSIGNED_SHORT, UNSIGNED_INT = 5126, 5123, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963
WIDTH = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}

__all__ = ['export_glb']


class _Builder:
    """Accumulates one binary buffer and the accessors into it."""

    def __init__(self) -> None:
        self.blob = bytearray()
        self.views: list[dict] = []
        self.accessors: list[dict] = []

    def view(self, data: bytes, target: Optional[int] = None) -> int:
        self.blob += b'\0' * (-len(self.blob) % 4)
        entry = {'buffer': 0, 'byteOffset': len(self.blob), 'byteLength': len(data)}
        if target:
            entry['target'] = target
        self.blob += data
        self.views.append(entry)
        return len(self.views) - 1

    def accessor(self, array: np.ndarray, component: int, kind: str,
                 target: Optional[int] = None, bounds: bool = False) -> int:
        dtype = {FLOAT: '<f4', UNSIGNED_SHORT: '<u2', UNSIGNED_INT: '<u4'}[component]
        data = np.ascontiguousarray(array, dtype=dtype).reshape(-1, WIDTH[kind])
        entry = {'bufferView': self.view(data.tobytes(), target), 'componentType': component,
                 'count': len(data), 'type': kind}
        if bounds:
            entry['min'] = [float(v) for v in data.min(axis=0)]
            entry['max'] = [float(v) for v in data.max(axis=0)]
        self.accessors.append(entry)
        return len(self.accessors) - 1


def _png(picture: Image.Image) -> bytes:
    out = io.BytesIO()
    picture.save(out, format='PNG')
    return out.getvalue()


def export_glb(figure: Figure, skin: Optional[Image.Image], clips: Optional[list[str]] = None,
               in_place: bool = True) -> bytes:
    """The figure as a ``.glb``, in its rest pose, with ``clips`` (all of them by default)."""
    rig = figure.rig
    build = _Builder()
    count = len(rig.names)
    nodes: list[dict] = [{'name': name, 'translation': [float(v) for v in figure.rest[i]]}
                         for i, name in enumerate(rig.names)]
    for bone, up in enumerate(rig.parent):
        if up >= 0:
            nodes[int(up)].setdefault('children', []).append(bone)
    inverse = np.tile(np.eye(4), (count, 1, 1))
    inverse[:, 3, :3] = -figure.heads        # column-major translation of the inverse bind
    skin_index = build.accessor(inverse.reshape(count, 16), FLOAT, 'MAT4')
    gltf: dict = {'asset': {'version': '2.0', 'generator': 'people spike'},
                  'skins': [{'joints': list(range(count)), 'inverseBindMatrices': skin_index,
                             'skeleton': 0}]}
    images: list[dict] = []
    textures: list[dict] = []
    materials: list[dict] = []
    meshes: list[dict] = []

    def material_for(part: Part) -> int:
        picture = skin if part.garment is None else part.garment.texture
        spec: dict = {'name': part.name, 'doubleSided': bool(part.garment and part.garment.transparent),
                      'pbrMetallicRoughness': {'metallicFactor': 0.0, 'roughnessFactor': 0.7}}
        if picture is not None:
            images.append({'bufferView': build.view(_png(picture)), 'mimeType': 'image/png'})
            textures.append({'source': len(images) - 1})
            spec['pbrMetallicRoughness']['baseColorTexture'] = {'index': len(textures) - 1}
        if part.garment is not None and part.garment.transparent:
            spec['alphaMode'] = 'MASK'
            spec['alphaCutoff'] = 0.5
        materials.append(spec)
        return len(materials) - 1

    for part in figure.parts:
        flipped = part.mesh.texcoords * np.array([1.0, -1.0], np.float32) + np.array([0.0, 1.0], np.float32)
        attributes = {
            'POSITION': build.accessor(part.rest_positions, FLOAT, 'VEC3', ARRAY_BUFFER, bounds=True),
            'NORMAL': build.accessor(part.rest_normals, FLOAT, 'VEC3', ARRAY_BUFFER),
            'TEXCOORD_0': build.accessor(flipped, FLOAT, 'VEC2', ARRAY_BUFFER),
            'JOINTS_0': build.accessor(part.bones, UNSIGNED_SHORT, 'VEC4', ARRAY_BUFFER),
            'WEIGHTS_0': build.accessor(part.weights, FLOAT, 'VEC4', ARRAY_BUFFER),
        }
        indices = build.accessor(part.triangles.ravel(), UNSIGNED_INT, 'SCALAR', ELEMENT_ARRAY_BUFFER)
        meshes.append({'name': part.name, 'primitives': [
            {'attributes': attributes, 'indices': indices, 'material': material_for(part)}]})
        nodes.append({'name': part.name, 'mesh': len(meshes) - 1, 'skin': 0})

    animations: list[dict] = []
    for name in (clips if clips is not None else figure.clips.names()):
        clip = figure.clips.clips[name]
        samplers: list[dict] = []
        channels: list[dict] = []
        tracks = [(bone, 'rotation', times, keys) for bone, (times, keys) in clip.rotations.items()]
        for bone in clip.translations:
            times, keys = figure.clips.translation_track(name, bone, figure.rest, figure.hips, in_place)
            tracks.append((bone, 'translation', times, keys))
        for bone, path, times, keys in tracks:
            samplers.append({
                'input': build.accessor(times, FLOAT, 'SCALAR', bounds=True),
                'output': build.accessor(keys, FLOAT, 'VEC4' if path == 'rotation' else 'VEC3'),
                'interpolation': 'LINEAR'})
            channels.append({'sampler': len(samplers) - 1, 'target': {'node': bone, 'path': path}})
        animations.append({'name': name, 'samplers': samplers, 'channels': channels})

    gltf.update({
        'scene': 0,
        'scenes': [{'nodes': [0] + list(range(count, len(nodes)))}],
        'nodes': nodes, 'meshes': meshes, 'materials': materials,
        'textures': textures, 'images': images, 'animations': animations,
        'accessors': build.accessors, 'bufferViews': build.views,
        'buffers': [{'byteLength': len(build.blob)}]})
    text = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    text += b' ' * (-len(text) % 4)
    blob = bytes(build.blob) + b'\0' * (-len(build.blob) % 4)
    body = (struct.pack('<II', len(text), 0x4E4F534A) + text
            + struct.pack('<II', len(blob), 0x004E4942) + blob)
    return struct.pack('<4sII', b'glTF', 2, 12 + len(body)) + body
