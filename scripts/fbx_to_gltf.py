#! /usr/bin/env python
"""Convert an FBX scene to a GLB with Blender, rebuilding its materials from the textures the FBX names.

::

    python scripts/fbx_to_gltf.py Scene.fbx Scene.glb
    python scripts/fbx_to_gltf.py Scene.fbx Scene.glb --texture-dir textures --animations camera --report Scene.report.json
    python scripts/fbx_to_gltf.py Scene.fbx Scene.glb --material-overrides glass.json --max-texture-size 1024

The conversion has two halves.  A headless Blender (``--blender``, ``$BLENDER`` or ``blender`` on the path) imports the FBX, writes down
which image feeds which input of each material, folds a scaled root into the geometry, and exports the geometry, the node hierarchy,
the shared meshes, the cameras and the lights with plain materials.  This script then reads the GLB back and gives each material its
textures, converted to the formats a glTF viewer reads.  Blender's own export of the materials is not used because the FBX importer
wires a Phong material into the Principled BSDF by name (a specular map into "Specular IOR Level", a fixed metallic of 1), which the
glTF exporter turns into a different material from the one the asset was authored with.

What a material takes from the FBX, by the Principled input the importer connects an image to:

``Base Color``
    ``baseColorTexture``.  The alpha channel is read: a map with none below 250 is written as a JPEG with ``alphaMode`` ``OPAQUE``,
    one with alpha as a PNG with ``alphaMode`` ``MASK`` at ``--alpha-cutoff``.  An opacity below 1 on the material itself is the
    alpha of ``baseColorFactor`` and makes the material ``BLEND``.  A material whose name ends in ``.DoubleSided``, and every ``MASK``
    material, is double sided.
``Normal Map``
    ``normalTexture``.  A two channel map (BC5, ``ATI2``) gets its blue channel from the other two.  ``--normal-convention directx``
    (the default) inverts the green channel into glTF's OpenGL convention.
``Specular IOR Level``
    the map's red, green and blue channels are occlusion, roughness and metalness (``--specular-map orm``, the default; ``none``
    ignores the map).  The green and blue channels are ``metallicRoughnessTexture``; the red channel is ``occlusionTexture`` where it
    varies.  A map of one colour becomes ``roughnessFactor`` and ``metallicFactor``.
``Emission Color``
    ``emissiveTexture``, with ``emissiveFactor`` 1, or ``KHR_materials_emissive_strength`` for ``--emissive-strength`` other than 1.

``--material-overrides FILE`` is a JSON object from a regular expression, matched against the material's name, to a dictionary that is
merged into the glTF material, so a glass or water material takes ``KHR_materials_transmission`` and ``KHR_materials_ior``.

Textures are decoded with Pillow (DDS in the BC1, BC3 and BC5 forms, TGA, PNG, JPEG), embedded in the GLB, or written to
``--texture-dir`` and referenced by URI, where scenes that share a texture folder share the converted files too.  ``--report`` writes
what the conversion did: counts, sizes, and each thing it dropped or approximated.  The same list is printed when the run ends.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import hashlib
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Optional

#: The sockets of the Principled BSDF an image can feed, and the role each plays in the glTF material.
SOCKET_ROLES = {
    'Base Color': 'baseColor',
    'Alpha': 'alpha',
    'Specular IOR Level': 'specular',
    'Specular': 'specular',
    'Roughness': 'roughness',
    'Metallic': 'metallic',
    'Emission Color': 'emissive',
    'Emission': 'emissive',
}
#: A material name that ends this way is double sided: the ORCA scenes mark their foliage and glass so.
DOUBLE_SIDED_SUFFIX = '.DoubleSided'
#: Marker the Blender half's argument list starts with.
INNER = '--blender-inner'
GLB_MAGIC = 0x46546C67
JSON_CHUNK, BIN_CHUNK = 0x4E4F534A, 0x004E4942
#: glTF sampler constants: linear magnification, trilinear minification, repeat.
LINEAR, LINEAR_MIPMAP_LINEAR, REPEAT = 9729, 9987, 10497
#: Alpha values between these (of 255) count as partial coverage when a base colour map is classified.
SOFT_LOW, SOFT_HIGH = 16, 239
#: The share of a map's pixels with partial alpha above which the material blends instead of cutting out.
SOFT_SHARE = 0.02


@dataclasses.dataclass
class Options:
    """What the conversion does where the FBX leaves a choice."""

    textures: str = 'auto'
    jpeg_quality: int = 90
    normal_format: str = 'jpeg'
    max_texture_size: int = 0
    texture_dir: Optional[str] = None
    specular_map: str = 'orm'
    normal_convention: str = 'directx'
    alpha: str = 'auto'
    alpha_cutoff: float = 0.5
    soft_alpha: str = 'mask'
    double_sided: str = 'auto'
    emissive_strength: float = 1.0
    overrides: dict[str, Any] = dataclasses.field(default_factory=dict)
    animations: str = 'none'
    cameras: bool = True
    lights: bool = True
    camera_near: float = 0.05
    camera_far: float = 0.0
    light_units: str = 'compat'
    light_scale: float = 1.0
    bake_scale: bool = True
    workers: int = 0

    def as_json(self) -> dict[str, Any]:
        """The options as the Blender half reads them."""
        return {'animations': self.animations, 'cameras': self.cameras, 'lights': self.lights, 'light_units': self.light_units, 'bake_scale': self.bake_scale}


class Report:
    """What a conversion did: counters, sizes and the things it dropped or approximated."""

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.notes: list[str] = []
        self.seconds: dict[str, float] = {}

    def count(self, name: str, amount: int = 1) -> None:
        self.counts[name] += amount

    def note(self, text: str) -> None:
        """Record one dropped or approximated thing, once."""
        if text not in self.notes:
            self.notes.append(text)

    def as_json(self) -> dict[str, Any]:
        return {'counts': dict(sorted(self.counts.items())), 'seconds': self.seconds, 'notes': self.notes}

    def lines(self) -> list[str]:
        rows = ['%-34s %s' % (name, value) for name, value in sorted(self.counts.items())]
        rows += ['%-34s %.1f s' % (name, value) for name, value in self.seconds.items()]
        return rows + ['- ' + note for note in self.notes]


# ---------------------------------------------------------------------------------------------------------------------------------
# GLB files

def read_glb(data: bytes) -> tuple[dict[str, Any], bytes]:
    """The JSON document and the binary chunk of a GLB."""
    magic, version, length = struct.unpack_from('<III', data, 0)
    if magic != GLB_MAGIC or version != 2:
        raise ValueError('not a version 2 GLB')
    document: dict[str, Any] = {}
    binary = b''
    offset = 12
    while offset < min(length, len(data)):
        size, kind = struct.unpack_from('<II', data, offset)
        body = data[offset + 8: offset + 8 + size]
        if kind == JSON_CHUNK:
            document = json.loads(body.decode('utf-8'))
        elif kind == BIN_CHUNK:
            binary = bytes(body)
        offset += 8 + size
    return document, binary


def write_glb(document: Mapping[str, Any], binary: bytes) -> bytes:
    """The bytes of a GLB holding ``document`` and the binary chunk ``binary``."""
    text = json.dumps(document, separators=(',', ':')).encode('utf-8')
    text += b' ' * (-len(text) % 4)
    binary += b'\0' * (-len(binary) % 4)
    total = 12 + 8 + len(text) + (8 + len(binary) if binary else 0)
    out = [struct.pack('<III', GLB_MAGIC, 2, total), struct.pack('<II', len(text), JSON_CHUNK), text]
    if binary:
        out += [struct.pack('<II', len(binary), BIN_CHUNK), binary]
    return b''.join(out)


# ---------------------------------------------------------------------------------------------------------------------------------
# Textures

@dataclasses.dataclass
class Texture:
    """One converted image: its bytes or file, its mime type, and what its pixels say about the material that uses it."""

    mime: str = ''
    data: bytes = b''
    uri: str = ''
    size: tuple[int, int] = (0, 0)
    #: The colour of an image whose pixels are all the same, as 0 to 255 channels; the material uses a factor and no texture.
    uniform: Optional[tuple[int, ...]] = None
    #: For a base colour map, ``opaque``, ``mask`` or ``blend``.
    alpha: str = 'opaque'
    #: For a specular map, whether the red channel varies enough to be an occlusion map.
    occlusion: bool = False
    #: For an emissive map, whether it is black everywhere.
    black: bool = False
    source_bytes: int = 0


def alpha_class(alpha: Any) -> str:
    """``opaque``, ``mask`` or ``blend`` for the alpha channel ``alpha`` of a base colour map, a 2D array of 0 to 255."""
    import numpy as np
    if int(alpha.min()) >= 250:
        return 'opaque'
    soft = np.count_nonzero((alpha >= SOFT_LOW) & (alpha <= SOFT_HIGH)) / alpha.size
    return 'blend' if soft > SOFT_SHARE else 'mask'


def load_pixels(path: str, limit: int = 0) -> Any:
    """The image at ``path`` as an ``(h, w, 4)`` uint8 array, scaled to fit ``limit`` pixels on a side where ``limit`` is set."""
    import numpy as np
    from PIL import Image
    with Image.open(path) as image:
        image.load()
        rgba = image.convert('RGBA')
    if limit and max(rgba.size) > limit:
        scale = limit / max(rgba.size)
        rgba = rgba.resize((max(1, round(rgba.width * scale)), max(1, round(rgba.height * scale))), Image.Resampling.LANCZOS)
    return np.asarray(rgba)


def encode(pixels: Any, kind: str, quality: int) -> tuple[str, bytes]:
    """``(mime type, bytes)`` of ``pixels`` as a ``png`` of its four channels or a ``jpeg`` of its first three."""
    from PIL import Image
    out = io.BytesIO()
    if kind == 'png':
        Image.fromarray(pixels, 'RGBA').save(out, 'PNG', compress_level=6)
        return 'image/png', out.getvalue()
    Image.fromarray(pixels[..., :3], 'RGB').save(out, 'JPEG', quality=quality, optimize=True, subsampling=0 if quality >= 95 else 2)
    return 'image/jpeg', out.getvalue()


def uniform_colour(pixels: Any) -> Optional[tuple[int, ...]]:
    """The channels of ``pixels`` where every pixel is the same, else ``None``."""
    first = pixels.reshape(-1, pixels.shape[-1])[0]
    return tuple(int(each) for each in first) if bool((pixels == first).all()) else None


def convert_texture(job: tuple[str, str, Options]) -> tuple[str, str, Texture]:
    """Convert the image at ``path`` for ``role`` and answer ``(path, role, Texture)``.

    The roles are ``baseColor``, ``normal``, ``specular`` and ``emissive``.  A map of one colour is answered with
    its colour and no image, since the material says the same with a factor.
    """
    path, role, options = job
    import numpy as np
    pixels = load_pixels(path, options.max_texture_size)
    height, width = pixels.shape[:2]
    result = Texture(size=(width, height), source_bytes=os.path.getsize(path))
    result.uniform = uniform_colour(pixels)
    kind, quality = 'jpeg', options.jpeg_quality
    if role == 'baseColor':
        result.alpha = alpha_class(pixels[..., 3])
        if options.textures == 'png' or (options.textures == 'auto' and result.alpha != 'opaque'):
            kind = 'png'
        if options.textures == 'jpeg' and result.alpha != 'opaque':
            pixels = pixels.copy()
            pixels[..., 3] = 255
    elif role == 'normal':
        pixels = pixels.copy()
        if not pixels[..., 2].any():
            x = pixels[..., 0].astype(np.float32) / 127.5 - 1.0
            y = pixels[..., 1].astype(np.float32) / 127.5 - 1.0
            z = np.sqrt(np.clip(1.0 - x * x - y * y, 0.0, 1.0))
            pixels[..., 2] = np.clip(np.rint((z + 1.0) * 127.5), 0, 255).astype(np.uint8)
        if options.normal_convention == 'directx':
            pixels[..., 1] = 255 - pixels[..., 1]
        result.uniform = uniform_colour(pixels)
        kind = 'png' if options.normal_format == 'png' else 'jpeg'
        quality = max(quality, 92)
    elif role == 'specular':
        pixels = pixels.copy()
        result.occlusion = int(pixels[..., 0].max()) - int(pixels[..., 0].min()) > 8
        if not result.occlusion:
            pixels[..., 0] = 255
        result.uniform = uniform_colour(pixels)
    elif role == 'emissive':
        result.black = int(pixels[..., :3].max()) < 3
    if result.uniform is None and not result.black:
        if options.texture_dir:
            result.mime, name = texture_file(path, role, kind, pixels, quality, options)
            result.uri = name
        else:
            result.mime, result.data = encode(pixels, kind, quality)
    return path, role, result


def texture_file(path: str, role: str, kind: str, pixels: Any, quality: int, options: Options) -> tuple[str, str]:
    """Write the converted image into the texture directory, unless a file of that name is there, and answer ``(mime, file name)``."""
    assert options.texture_dir
    stem = os.path.splitext(os.path.basename(path))[0]
    digest = hashlib.sha1(('%s|%s|%s|%d|%d|%s' % (os.path.realpath(path), role, kind, quality, options.max_texture_size, options.normal_convention)).encode()).hexdigest()[:8]
    name = '%s.%s.%s.%s' % (stem, role, digest, 'png' if kind == 'png' else 'jpg')
    target = os.path.join(options.texture_dir, name)
    mime = 'image/png' if kind == 'png' else 'image/jpeg'
    if not os.path.exists(target):
        _mime, data = encode(pixels, kind, quality)
        os.makedirs(options.texture_dir, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=options.texture_dir, delete=False) as handle:
            handle.write(data)
        os.replace(handle.name, target)
    return mime, name


# ---------------------------------------------------------------------------------------------------------------------------------
# Materials

def merge(target: dict[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    """``target`` with the entries of ``patch`` merged in, dictionaries within dictionaries."""
    for key, value in patch.items():
        if isinstance(value, Mapping) and isinstance(target.get(key), dict):
            merge(target[key], value)
        else:
            target[key] = json.loads(json.dumps(value))
    return target


class Assembler:
    """Adds converted textures and rebuilt materials to a glTF document."""

    def __init__(self, document: dict[str, Any], binary: bytearray, options: Options, report: Report, base: str = '') -> None:
        self.document, self.binary, self.options, self.report = document, binary, options, report
        #: The directory the GLB is written to, which a texture file's URI is relative to.
        self.base = base
        self.images: dict[tuple[str, str], Optional[int]] = {}
        document.setdefault('samplers', []).append({'magFilter': LINEAR, 'minFilter': LINEAR_MIPMAP_LINEAR, 'wrapS': REPEAT, 'wrapT': REPEAT})
        self.sampler = len(document['samplers']) - 1
        self.slots: dict[tuple[str, str], int] = {}

    def texture_index(self, path: str, role: str, texture: Texture) -> int:
        """The index of the glTF texture for the converted image, adding the image the first time."""
        key = (path, 'orm' if role == 'specular' else role)
        if key in self.slots:
            return self.slots[key]
        image: dict[str, Any] = {'name': os.path.splitext(os.path.basename(path))[0], 'mimeType': texture.mime}
        if texture.uri:
            assert self.options.texture_dir
            image['uri'] = urllib.parse.quote(os.path.relpath(os.path.join(self.options.texture_dir, texture.uri), self.base).replace(os.sep, '/'))
        else:
            offset = len(self.binary)
            self.binary += texture.data
            self.binary += b'\0' * (-len(self.binary) % 4)
            views = self.document.setdefault('bufferViews', [])
            views.append({'buffer': 0, 'byteOffset': offset, 'byteLength': len(texture.data)})
            image['bufferView'] = len(views) - 1
        images = self.document.setdefault('images', [])
        images.append(image)
        textures = self.document.setdefault('textures', [])
        textures.append({'source': len(images) - 1, 'sampler': self.sampler})
        self.slots[key] = len(textures) - 1
        return self.slots[key]

    def material(self, name: str, entry: Mapping[str, Any], converted: Mapping[tuple[str, str], Texture]) -> dict[str, Any]:
        """The glTF material for the manifest ``entry`` of the Blender material ``name``."""
        options, report = self.options, self.report
        paths = entry.get('textures', {})
        factors = entry.get('factors', {})
        base = list(factors.get('baseColor', (1.0, 1.0, 1.0, 1.0)))
        pbr: dict[str, Any] = {}
        material: dict[str, Any] = {'name': name, 'pbrMetallicRoughness': pbr}
        mode = 'OPAQUE'

        path = paths.get('baseColor')
        if path:
            texture = converted[(path, 'baseColor')]
            if texture.uniform is not None:
                base = [c * u / 255.0 for c, u in zip(base, texture.uniform, strict=False)]
                if texture.uniform[3] < 250:
                    mode = 'BLEND'
                report.count('textures folded into factors')
            else:
                pbr['baseColorTexture'] = {'index': self.texture_index(path, 'baseColor', texture)}
                mode = {'opaque': 'OPAQUE', 'mask': 'MASK', 'blend': 'MASK' if options.soft_alpha == 'mask' else 'BLEND'}[texture.alpha]
                if texture.alpha == 'blend' and mode == 'MASK':
                    report.count('base colour maps with soft alpha cut at the cutoff')
        opacity = float(factors.get('alpha', 1.0))
        if opacity < 0.99:
            base[3] *= opacity
            if mode == 'OPAQUE':
                mode = 'BLEND'
        pbr['baseColorFactor'] = [round(float(c), 5) for c in base]

        path = paths.get('specular')
        pbr['metallicFactor'], pbr['roughnessFactor'] = (float(factors.get('metallic', 0.0)), float(factors.get('roughness', 0.5)))
        if path and options.specular_map == 'orm':
            texture = converted[(path, 'specular')]
            if texture.uniform is not None:
                pbr['roughnessFactor'] = round(texture.uniform[1] / 255.0, 5)
                pbr['metallicFactor'] = round(texture.uniform[2] / 255.0, 5)
                report.count('textures folded into factors')
            else:
                index = self.texture_index(path, 'specular', texture)
                pbr['metallicRoughnessTexture'] = {'index': index}
                pbr['metallicFactor'] = pbr['roughnessFactor'] = 1.0
                if texture.occlusion:
                    material['occlusionTexture'] = {'index': index}
        elif path:
            report.note('specular maps ignored (--specular-map none): materials use the factors Blender derived from the FBX')
        elif not entry.get('has_specular_input'):
            report.count('materials without a specular map')

        path = paths.get('normal')
        if path:
            texture = converted[(path, 'normal')]
            if texture.uniform is None:
                material['normalTexture'] = {'index': self.texture_index(path, 'normal', texture)}
            else:
                report.count('flat normal maps dropped')

        path = paths.get('emissive')
        if path:
            texture = converted[(path, 'emissive')]
            if texture.black:
                report.count('black emissive maps dropped')
            elif texture.uniform is not None:
                material['emissiveFactor'] = [round(c / 255.0, 5) for c in texture.uniform[:3]]
            else:
                material['emissiveTexture'] = {'index': self.texture_index(path, 'emissive', texture)}
                material['emissiveFactor'] = [1.0, 1.0, 1.0]
            if 'emissiveTexture' in material or 'emissiveFactor' in material:
                report.count('emissive materials')
                if options.emissive_strength != 1.0:
                    material.setdefault('extensions', {})['KHR_materials_emissive_strength'] = {'emissiveStrength': options.emissive_strength}

        if options.alpha != 'auto':
            mode = {'opaque': 'OPAQUE', 'mask': 'MASK', 'blend': 'BLEND'}[options.alpha]
        material['alphaMode'] = mode
        if mode == 'MASK':
            material['alphaCutoff'] = options.alpha_cutoff
        material['doubleSided'] = {'auto': mode == 'MASK' or name.endswith(DOUBLE_SIDED_SUFFIX), 'all': True, 'none': False}[options.double_sided]
        report.count('materials: ' + mode.lower())
        for pattern, patch in options.overrides.items():
            if re.search(pattern, name):
                merge(material, patch)
                report.count('materials with overrides')
        for key in ('unrecognised', 'unresolved'):
            for item in entry.get(key, ()):
                report.note('material %s: %s %s' % (name, key, item))
        return material


def wanted_textures(manifest: Mapping[str, Any], options: Options, report: Report) -> list[tuple[str, str]]:
    """The ``(path, role)`` pairs the manifest's materials use, once each, for the files that exist."""
    wanted: dict[tuple[str, str], None] = {}
    for name, entry in manifest.get('materials', {}).items():
        textures = entry.get('textures', {})
        for role in ('baseColor', 'normal', 'specular', 'emissive'):
            path = textures.get(role)
            if not path:
                continue
            if not os.path.isfile(path):
                report.note('texture missing: %s (material %s)' % (path, name))
                entry.setdefault('unresolved', []).append(path)
                textures.pop(role)
                continue
            if role == 'specular' and options.specular_map != 'orm':
                continue
            wanted[(path, role)] = None
    return list(wanted)


def finish(glb: bytes, manifest: Mapping[str, Any], options: Options, report: Report, base: str = '') -> bytes:
    """The GLB Blender wrote, with each material rebuilt from ``manifest`` and its textures converted.

    ``base`` is the directory the result is written to, which the URIs of the texture directory's files are relative to.
    """
    document, binary = read_glb(glb)
    started = time.monotonic()
    wanted = wanted_textures(manifest, options, report)
    jobs = [(path, role, options) for path, role in wanted]
    converted: dict[tuple[str, str], Texture] = {}
    workers = options.workers or min(len(jobs) or 1, os.cpu_count() or 1)
    if workers > 1 and len(jobs) > 1:
        with concurrent.futures.ProcessPoolExecutor(workers) as pool:
            for path, role, texture in pool.map(convert_texture, jobs, chunksize=4):
                converted[(path, role)] = texture
    else:
        for job in jobs:
            path, role, texture = convert_texture(job)
            converted[(path, role)] = texture
    report.seconds['textures converted'] = time.monotonic() - started
    report.count('texture files read', len(jobs))
    report.count('texture bytes read', sum(t.source_bytes for t in converted.values()))
    report.count('texture bytes written', sum(len(t.data) for t in converted.values()) + sum(
        os.path.getsize(os.path.join(options.texture_dir, t.uri)) for t in converted.values() if t.uri and options.texture_dir))

    assembler = Assembler(document, bytearray(binary), options, report, base)
    entries = manifest.get('materials', {})
    for index, material in enumerate(document.get('materials', [])):
        name = material.get('name', '')
        if name in entries:
            document['materials'][index] = assembler.material(name, entries[name], converted)
        else:
            report.note('material %r is not in the FBX manifest; Blender\'s version is kept' % name)
    normalise_cameras(document, options, report)
    if options.light_scale != 1.0:
        for light in document.get('extensions', {}).get('KHR_lights_punctual', {}).get('lights', ()):
            light['intensity'] = light.get('intensity', 1.0) * options.light_scale
        report.note('light intensities multiplied by %g' % options.light_scale)
    report.count('materials', len(document.get('materials', [])))
    report.count('images', len(document.get('images', [])))
    used = {key for each in document.get('materials', ()) for key in each.get('extensions', {})}
    if used:
        document['extensionsUsed'] = sorted(set(document.get('extensionsUsed', ())) | used)
    document.setdefault('buffers', [{}])[0]['byteLength'] = len(assembler.binary)
    return write_glb(document, bytes(assembler.binary))


def normalise_cameras(document: dict[str, Any], options: Options, report: Report) -> None:
    """Give the cameras the clip planes ``options`` name and take the scale off their nodes.

    The importer leaves the FBX unit as a scale of 0.01 on a camera node, which a camera's view matrix must not carry, and
    clip planes in the unit of the file.
    """
    nodes = document.get('nodes', [])
    cameras = {index for index, node in enumerate(nodes) if 'camera' in node}
    for index in cameras:
        if nodes[index].pop('scale', None) is not None:
            report.count('camera scales removed')
    for animation in document.get('animations', ()):
        animation['channels'] = [each for each in animation.get('channels', ())
                                 if not (each['target'].get('node') in cameras and each['target'].get('path') == 'scale')]
    for camera in document.get('cameras', ()):
        perspective = camera.get('perspective')
        if perspective is not None:
            perspective['znear'] = options.camera_near
            if options.camera_far > 0:
                perspective['zfar'] = options.camera_far
            else:
                perspective.pop('zfar', None)
    if cameras:
        report.note('camera clip planes set to near %g, far %s' % (options.camera_near, options.camera_far or 'infinite'))


def summarise_glb(glb: bytes, report: Report) -> None:
    """Add the scene's size to the report: nodes, meshes, primitives, triangles, and the bounding box of the positions."""
    import numpy as np
    document, _binary = read_glb(glb)
    nodes = document.get('nodes', [])
    report.count('nodes', len(nodes))
    report.count('meshes', len(document.get('meshes', [])))
    report.count('node references to a mesh', sum(1 for node in nodes if 'mesh' in node))
    report.count('cameras', len(document.get('cameras', [])))
    report.count('lights', len(document.get('extensions', {}).get('KHR_lights_punctual', {}).get('lights', [])))
    report.count('animations', len(document.get('animations', [])))
    accessors = document.get('accessors', [])
    unique = total = 0
    per_mesh = []
    for mesh in document.get('meshes', []):
        triangles = 0
        for primitive in mesh.get('primitives', []):
            index = primitive.get('indices')
            position = primitive.get('attributes', {}).get('POSITION')
            if primitive.get('mode', 4) == 4:
                triangles += (accessors[index]['count'] if index is not None else accessors[position]['count']) // 3
        per_mesh.append(triangles)
        unique += triangles
        report.count('primitives', len(mesh.get('primitives', [])))
    for node in nodes:
        if 'mesh' in node:
            total += per_mesh[node['mesh']]
    report.count('triangles (unique meshes)', unique)
    report.count('triangles (as placed)', total)
    low = np.full(3, np.inf)
    high = np.full(3, -np.inf)
    for node, matrix in world_matrices(document):
        if 'mesh' not in node:
            continue
        for primitive in document['meshes'][node['mesh']].get('primitives', []):
            position = accessors[primitive['attributes']['POSITION']]
            if 'min' in position and 'max' in position:
                corners = np.array([[x, y, z, 1.0] for x in (position['min'][0], position['max'][0]) for y in (position['min'][1], position['max'][1])
                                    for z in (position['min'][2], position['max'][2])]) @ matrix.T
                low = np.minimum(low, corners[:, :3].min(0))
                high = np.maximum(high, corners[:, :3].max(0))
    if np.isfinite(low).all():
        report.note('bounding box (metres, Y up): min %s max %s' % (np.round(low, 2).tolist(), np.round(high, 2).tolist()))


def world_matrices(document: Mapping[str, Any]) -> Iterable[tuple[dict[str, Any], Any]]:
    """Each node of the default scene with its world matrix, as a 4 by 4 array that multiplies column vectors."""
    import numpy as np
    nodes = document.get('nodes', [])
    scenes = document.get('scenes', [])
    roots = scenes[document.get('scene', 0)].get('nodes', []) if scenes else []
    stack = [(index, np.eye(4)) for index in roots]
    while stack:
        index, parent = stack.pop()
        node = nodes[index]
        local = node_matrix(node)
        world = parent @ local
        yield node, world
        stack += [(child, world) for child in node.get('children', ())]


def node_matrix(node: Mapping[str, Any]) -> Any:
    """The local matrix of a glTF node, from ``matrix`` or from its translation, rotation and scale."""
    import numpy as np
    if 'matrix' in node:
        return np.array(node['matrix'], dtype=float).reshape(4, 4).T
    x, y, z, w = node.get('rotation', (0.0, 0.0, 0.0, 1.0))
    rotation = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    matrix = np.eye(4)
    matrix[:3, :3] = rotation * np.array(node.get('scale', (1.0, 1.0, 1.0)))
    matrix[:3, 3] = node.get('translation', (0.0, 0.0, 0.0))
    return matrix


# ---------------------------------------------------------------------------------------------------------------------------------
# The Blender half

def blender_main(argv: Sequence[str]) -> int:
    """Import the FBX in Blender, record its materials, normalise it and export a GLB with plain materials; runs inside Blender."""
    import bpy  # type: ignore[import-not-found]  # present only inside Blender
    source, target, manifest_path, settings = argv[0], argv[1], argv[2], json.loads(argv[3])
    notes: list[str] = []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    started = time.monotonic()
    bpy.ops.import_scene.fbx(filepath=source, use_anim=settings['animations'] != 'none')
    imported = time.monotonic() - started
    manifest = {'materials': record_materials(bpy), 'notes': notes, 'import_seconds': imported}
    if settings['bake_scale']:
        bake_root_scales(bpy, notes)
    prune(bpy, settings, notes)
    plain_materials(bpy)
    started = time.monotonic()
    bpy.ops.export_scene.gltf(
        filepath=target, export_format='GLB', export_materials='EXPORT', export_image_format='NONE', export_apply=False,
        export_cameras=settings['cameras'], export_lights=settings['lights'], export_import_convert_lighting_mode=settings['light_units'].upper(), export_animations=settings['animations'] != 'none',
        export_yup=True, export_texcoords=True, export_normals=True, export_tangents=False, export_vertex_color='ACTIVE',
        export_extras=False, export_skins=True, export_morph=True, export_force_sampling=True,
    )
    manifest['export_seconds'] = time.monotonic() - started
    write_file(manifest_path, json.dumps(manifest, indent=1).encode('utf-8'))
    return 0


def socket_image(socket: Any, seen: Optional[set[str]] = None) -> Optional[Any]:
    """The image an input socket reads, followed back through normal map nodes, or ``None``."""
    seen = seen or set()
    for link in socket.links:
        node = link.from_node
        if node.name in seen:
            return None
        seen.add(node.name)
        if node.bl_idname == 'ShaderNodeTexImage':
            return node.image
        if node.bl_idname == 'ShaderNodeNormalMap':
            return socket_image(node.inputs['Color'], seen)
    return None


def record_materials(bpy: Any) -> dict[str, Any]:
    """For each Blender material, the image files its Principled BSDF reads by role and the scalar inputs it sets."""
    recorded: dict[str, Any] = {}
    for material in bpy.data.materials:
        entry: dict[str, Any] = {'textures': {}, 'factors': {}, 'unrecognised': []}
        recorded[material.name] = entry
        entry['blend_method'] = getattr(material, 'blend_method', None)
        entry['backface_culling'] = bool(material.use_backface_culling)
        tree = material.node_tree
        bsdf = next((n for n in tree.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled'), None) if tree else None
        if bsdf is None:
            entry['unrecognised'].append('no Principled BSDF')
            continue
        for name in ('Base Color', 'Emission Color'):
            if name in bsdf.inputs:
                entry['factors'][{'Base Color': 'baseColor', 'Emission Color': 'emissive'}[name]] = list(bsdf.inputs[name].default_value)
        entry['factors']['alpha'] = float(bsdf.inputs['Alpha'].default_value)
        for name, key in (('Metallic', 'metallic'), ('Roughness', 'roughness')):
            entry['factors'][key] = float(bsdf.inputs[name].default_value)
        entry['has_specular_input'] = False
        for socket in bsdf.inputs:
            if not socket.links:
                continue
            role = 'normal' if socket.name == 'Normal' else SOCKET_ROLES.get(socket.name)
            image = socket_image(socket)
            if role == 'normal' and image is None:
                continue
            if role is None or image is None:
                entry['unrecognised'].append('%s input' % socket.name)
                continue
            path = os.path.normpath(bpy.path.abspath(image.filepath)) if image.filepath else ''
            if not path:
                entry['unrecognised'].append('%s image has no file' % socket.name)
                continue
            if role == 'alpha':
                continue
            if role in ('roughness', 'metallic'):
                entry['unrecognised'].append('%s map' % role)
                continue
            entry['textures'][role] = path
            if role == 'specular':
                entry['has_specular_input'] = True
    return recorded


def bake_root_scales(bpy: Any, notes: list[str]) -> None:
    """Fold the uniform scale of each root object into its meshes and its descendants' positions, and reset it to 1.

    The FBX importer carries the file's unit (centimetres) as a scale of 0.01 on the objects at the top of the scene, which a GLB
    would keep as a scale on the root nodes, with the meshes in centimetres.
    """
    from mathutils import Matrix  # type: ignore[import-not-found]  # present only inside Blender
    def descendants(root: Any) -> list[Any]:
        found, stack = [], list(root.children)
        while stack:
            each = stack.pop()
            found.append(each)
            stack += list(each.children)
        return found

    clusters: list[dict[str, Any]] = []
    for root in [o for o in bpy.data.objects if o.parent is None]:
        scale = tuple(root.scale)
        if abs(scale[0] - 1.0) < 1e-9 or max(scale) - min(scale) > 1e-6:
            continue
        if root.type in ('CAMERA', 'LIGHT'):
            root.scale = (1.0, 1.0, 1.0)
            continue
        family = [root, *descendants(root)]
        cluster = {'roots': [root], 'family': family, 'datas': {o.data for o in family if o.type == 'MESH'}, 'factor': scale[0]}
        # Roots that draw the same mesh are one cluster, scaled together.
        for other in [c for c in clusters if c['datas'] & cluster['datas']]:
            clusters.remove(other)
            cluster['roots'] += other['roots']
            cluster['family'] += other['family']
            cluster['datas'] |= other['datas']
            if abs(other['factor'] - cluster['factor']) > 1e-9:
                cluster['factor'] = 0.0
        clusters.append(cluster)

    for cluster in clusters:
        factor, family, datas = cluster['factor'], cluster['family'], cluster['datas']
        names = ', '.join(o.name for o in cluster['roots'][:3])
        members = {o.name for o in family}
        outside = [o.name for o in bpy.data.objects if o.type == 'MESH' and o.data in datas and o.name not in members]
        if factor == 0.0 or outside:
            notes.append('roots %s keep their scale: they share meshes with %s' % (names, outside[0] if outside else 'roots of another scale'))
            continue
        for data in datas:
            data.transform(Matrix.Scale(factor, 4))
        for each in family:
            if each.parent is not None:
                each.location = each.location * factor
            if each.type == 'CAMERA':
                each.data.clip_start *= factor
                each.data.clip_end *= factor
            animation = each.animation_data.action if each.animation_data and each.animation_data.action else None
            if animation is not None:
                for curve in animation.fcurves:
                    if curve.data_path == 'location':
                        for point in curve.keyframe_points:
                            point.co.y *= factor
                            point.handle_left.y *= factor
                            point.handle_right.y *= factor
        for root in cluster['roots']:
            root.scale = (1.0, 1.0, 1.0)


def prune(bpy: Any, settings: Mapping[str, Any], notes: list[str]) -> None:
    """Remove the animations and the objects the settings leave out."""
    mode = settings['animations']
    for each in list(bpy.data.objects):
        if each.animation_data is None:
            continue
        if mode == 'none' or (mode == 'camera' and each.type != 'CAMERA'):
            each.animation_data_clear()
    if mode != 'all':
        notes.append('animations kept: %s' % mode)
    for action in [a for a in bpy.data.actions if a.users == 0]:
        bpy.data.actions.remove(action)


def plain_materials(bpy: Any) -> None:
    """Give each material a lone Principled BSDF, so the exporter writes the material by name and no images."""
    for material in bpy.data.materials:
        material.use_nodes = True
        tree = material.node_tree
        for node in list(tree.nodes):
            if node.bl_idname not in ('ShaderNodeBsdfPrincipled', 'ShaderNodeOutputMaterial'):
                tree.nodes.remove(node)
        for link in list(tree.links):
            if link.from_node.bl_idname != 'ShaderNodeBsdfPrincipled':
                tree.links.remove(link)
        bsdf = next((n for n in tree.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled'), None)
        if bsdf is not None:
            for socket in bsdf.inputs:
                for link in list(socket.links):
                    tree.links.remove(link)


# ---------------------------------------------------------------------------------------------------------------------------------
# The command

def write_file(path: str, data: bytes) -> None:
    """Write ``data`` to ``path`` through a file beside it, so a write cut short leaves no part of a file."""
    with tempfile.NamedTemporaryFile(dir=os.path.dirname(os.path.abspath(path)), delete=False) as handle:
        handle.write(data)
    os.replace(handle.name, path)


def find_blender(named: Optional[str]) -> str:
    """The Blender executable: ``named``, ``$BLENDER`` or ``blender`` on the path."""
    found = named or os.environ.get('BLENDER') or shutil.which('blender')
    if not found:
        raise SystemExit('Blender is needed to read an FBX: pass --blender PATH or set $BLENDER')
    return found


def convert(source: str, target: str, options: Options, blender: Optional[str] = None, report: Optional[Report] = None) -> Report:
    """Convert the FBX ``source`` to the GLB ``target`` and answer the report of what was done."""
    report = report or Report()
    if options.texture_dir:
        options.texture_dir = os.path.abspath(options.texture_dir)
    command_blender = find_blender(blender)
    with tempfile.TemporaryDirectory(prefix='fbx_to_gltf_') as scratch:
        raw, manifest_path = os.path.join(scratch, 'raw.glb'), os.path.join(scratch, 'manifest.json')
        started = time.monotonic()
        command = [command_blender, '-b', '--factory-startup', '-P', os.path.abspath(__file__), '--', INNER, source, raw, manifest_path,
                   json.dumps(options.as_json())]
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        report.seconds['blender'] = time.monotonic() - started
        if done.returncode != 0 or not os.path.exists(manifest_path):
            raise SystemExit('Blender failed (%d):\n%s' % (done.returncode, (done.stdout + done.stderr)[-4000:]))
        with open(manifest_path, encoding='utf-8') as handle:
            manifest = json.load(handle)
        report.seconds['blender import'] = manifest.get('import_seconds', 0.0)
        report.seconds['blender export'] = manifest.get('export_seconds', 0.0)
        for each in manifest.get('notes', ()):
            report.note(each)
        with open(raw, 'rb') as handle:
            raw_bytes = handle.read()
    glb = finish(raw_bytes, manifest, options, report, os.path.dirname(os.path.abspath(target)))
    summarise_glb(glb, report)
    write_file(target, glb)
    report.count('output bytes', len(glb))
    return report


def parser() -> argparse.ArgumentParser:
    """The command line."""
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('source', help='the FBX file')
    p.add_argument('target', nargs='?', help='the GLB to write (default: the FBX\'s name with .glb)')
    p.add_argument('--blender', help='the Blender executable (default $BLENDER, then blender on the path)')
    p.add_argument('--textures', choices=('auto', 'jpeg', 'png'), default='auto', help='image format: auto is PNG where a base colour map has alpha and JPEG elsewhere (default %(default)s)')
    p.add_argument('--jpeg-quality', type=int, default=90, help='JPEG quality, 1 to 100 (default %(default)s)')
    p.add_argument('--normal-format', choices=('jpeg', 'png'), default='jpeg', help='format of normal maps (default %(default)s)')
    p.add_argument('--max-texture-size', type=int, default=0, help='scale textures down to this many pixels on a side (default: not scaled)')
    p.add_argument('--texture-dir', help='write the converted textures here and reference them by URI instead of embedding them')
    p.add_argument('--specular-map', choices=('orm', 'none'), default='orm', help='what an FBX specular map holds: orm is occlusion, roughness, metalness (default %(default)s)')
    p.add_argument('--normal-convention', choices=('directx', 'opengl'), default='directx', help='the green channel convention of the normal maps (default %(default)s)')
    p.add_argument('--alpha', choices=('auto', 'opaque', 'mask', 'blend'), default='auto', help='alpha mode of every material (default: from each base colour map)')
    p.add_argument('--alpha-cutoff', type=float, default=0.5, help='alphaCutoff of MASK materials (default %(default)s)')
    p.add_argument('--soft-alpha', choices=('mask', 'blend'), default='mask', help='what a base colour map with soft alpha becomes: mask cuts it at the cutoff, as an alpha-tested renderer does (default %(default)s)')
    p.add_argument('--double-sided', choices=('auto', 'all', 'none'), default='auto', help='auto makes a MASK material and one whose name ends in .DoubleSided double sided (default %(default)s)')
    p.add_argument('--emissive-strength', type=float, default=1.0, help='KHR_materials_emissive_strength of emissive materials (default %(default)s: none written)')
    p.add_argument('--material-overrides', help='JSON file: material name pattern to glTF material fields to merge in')
    p.add_argument('--animations', choices=('none', 'camera', 'all'), default='none', help='animations to keep (default %(default)s)')
    p.add_argument('--light-units', choices=('spec', 'compat', 'raw'), default='compat',
                   help='how Blender writes light power: spec is photometric (candela and lux, 683 lumens a watt), compat is watts over 4 pi for points and watts a square metre for suns, raw is the number as it stands (default %(default)s)')
    p.add_argument('--light-scale', type=float, default=1.0, help='multiply the intensity of every light by this (default %(default)s)')
    p.add_argument('--camera-near', type=float, default=0.05, help='znear of the cameras, in metres (default %(default)s)')
    p.add_argument('--camera-far', type=float, default=0.0, help='zfar of the cameras, in metres; 0 leaves it out, an infinite far plane (default %(default)s)')
    p.add_argument('--no-cameras', dest='cameras', action='store_false', help='leave the FBX cameras out')
    p.add_argument('--no-lights', dest='lights', action='store_false', help='leave the FBX lights out')
    p.add_argument('--no-bake-scale', dest='bake_scale', action='store_false', help='keep the scale of the FBX root empties on the nodes')
    p.add_argument('--workers', type=int, default=0, help='processes converting textures (default: one a core)')
    p.add_argument('--report', help='write the report as JSON to this file')
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the command line; 0 where the GLB was written."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == [INNER]:
        return blender_main(arguments[1:])
    given = parser().parse_args(arguments)
    options = Options(textures=given.textures, jpeg_quality=given.jpeg_quality, normal_format=given.normal_format, max_texture_size=given.max_texture_size,
                      texture_dir=given.texture_dir, specular_map=given.specular_map, normal_convention=given.normal_convention, alpha=given.alpha,
                      alpha_cutoff=given.alpha_cutoff, soft_alpha=given.soft_alpha, double_sided=given.double_sided, emissive_strength=given.emissive_strength,
                      animations=given.animations, cameras=given.cameras, lights=given.lights, camera_near=given.camera_near, camera_far=given.camera_far, light_units=given.light_units, light_scale=given.light_scale, bake_scale=given.bake_scale, workers=given.workers)
    if given.material_overrides:
        with open(given.material_overrides, encoding='utf-8') as handle:
            options.overrides = json.load(handle)
    target = given.target or os.path.splitext(given.source)[0] + '.glb'
    report = convert(given.source, target, options, given.blender)
    print('\n'.join(report.lines()))
    if given.report:
        write_file(given.report, json.dumps(report.as_json(), indent=1).encode('utf-8'))
    return 0


if __name__ == '__main__':
    # Blender runs this file with its own arguments before ``--``; the converter's start after it.
    raise SystemExit(main(sys.argv[sys.argv.index('--') + 1:] if INNER in sys.argv else None))
