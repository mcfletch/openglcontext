"""glTF materials as PhysicalMaterial nodes, with the KHR extension stack

Assembles a :class:`~OpenGLContext.scenegraph.physicalmaterial.PhysicalMaterial` from a glTF
material: base metallic/roughness factors and textures, then every supported KHR
material extension (specular, clearcoat, sheen, iridescence, transmission, volume,
anisotropy, ior, emissive strength, unlit, dispersion). The extensions are
table-driven -- one small handler per extension in ``_MATERIAL_EXT_HANDLERS`` reads
its factor block and registers its textures -- so :func:`_build_material` stays a
readable sequence rather than a wall of near-identical blocks.

``_TextureCollector`` accumulates a material's texture holders, its UV-set mask and
any shared ``KHR_texture_transform`` while the handlers run. A material in the
archived spec/gloss workflow with no metallic/roughness fallback is a
:class:`~OpenGLContext.scenegraph.specularglossiness.SpecularGlossinessMaterial`;
texture decoding lives in :mod:`textures`.
"""
from __future__ import annotations

import logging
import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Optional

import numpy as np
from vrml.node import NULL
from vrml.x3d import nodes as x3d

from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagedata import ImageDataTexture
from OpenGLContext.scenegraph.lightmap import Lightmap
from OpenGLContext.scenegraph.physicalmaterial import (
    CHANNEL_FIELDS, NO_ATTENUATION, PhysicalMaterial, uv_transform_matrix,
)
from OpenGLContext.scenegraph.unlitmaterial import UnlitMaterial
from OpenGLContext.loaders.documentvalues import DocumentValues
from OpenGLContext.loaders.resolver import Resolver
from OpenGLContext.loaders.gltf import hooks
from OpenGLContext.loaders.gltf.textures import _info, _texture_holder
from OpenGLContext.scenegraph.specularglossiness import SpecularGlossinessMaterial

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    import pygltflib

# collector.add(channel, textureInfo) -> None; the extension handlers call it
# to register their textures.
AddTexture = Callable[..., None]


_ALPHA_MODE = {None: 'OPAQUE', 'OPAQUE': 'OPAQUE', 'MASK': 'MASK', 'BLEND': 'BLEND'}
#: Each channel's textureInfo key in a glTF material: the core ones in the
#: material and its pbrMetallicRoughness, the rest in their extensions.
GLTF_TEXTURE_KEYS = {
    'baseColor': 'baseColorTexture', 'metallicRoughness': 'metallicRoughnessTexture',
    'normal': 'normalTexture', 'occlusion': 'occlusionTexture',
    'emissive': 'emissiveTexture',
    'specular': 'specularTexture', 'specularColor': 'specularColorTexture',
    'clearcoat': 'clearcoatTexture', 'clearcoatRoughness': 'clearcoatRoughnessTexture',
    'clearcoatNormal': 'clearcoatNormalTexture',
    'sheenColor': 'sheenColorTexture', 'sheenRoughness': 'sheenRoughnessTexture',
    'transmission': 'transmissionTexture', 'thickness': 'thicknessTexture',
    'iridescence': 'iridescenceTexture',
    'iridescenceThickness': 'iridescenceThicknessTexture',
    'anisotropy': 'anisotropyTexture',
    'diffuseTransmission': 'diffuseTransmissionTexture',
    'diffuseTransmissionColor': 'diffuseTransmissionColorTexture',
    'retroreflection': 'retroreflectionTexture',
    'scatterStrength': 'scatterStrengthTexture',
    'multiscatterColor': 'multiscatterColorTexture',
}


class _TextureCollector:
    """Accumulates a material's textures, their mapping labels and transforms

    ``add()`` records a channel's texture node and its mapping label: empty
    for the first coordinate set untransformed, ``TEXCOORD_n`` for set n, and
    ``TEXCOORD_n:k`` for set n through the material's k-th distinct
    KHR_texture_transform, which becomes a ``TextureTransformMatrix3D`` with
    that label for the material's Appearance.
    """

    def __init__(self, g: "pygltflib.GLTF2", resolver: Resolver, tex_cache: dict) -> None:
        self._g = g
        self._resolver = resolver
        self._tex_cache = tex_cache
        self.textures: dict = {}
        #: Each channel's mapping label.
        self.labels: "dict[str, str]" = {}
        #: The transforms, one per distinct (set, transform) pair, by label.
        self.transforms: "dict[str, Any]" = {}
        self._values = DocumentValues(logger=log)

    def add(self, channel: str, info: Any) -> None:
        if info is None or getattr(info, 'index', None) is None:
            return
        holder = _texture_holder(self._g, info.index, self._resolver, self._tex_cache)
        if holder is None:
            return
        self.textures[channel] = holder
        tt = (getattr(info, 'extensions', None) or {}).get('KHR_texture_transform')
        # UV set: the texture's texCoord, unless KHR_texture_transform overrides it.
        tex_coord = int(getattr(info, 'texCoord', 0) or 0)
        if tt and tt.get('texCoord') is not None:
            tex_coord = self._values.integer(tt.get('texCoord'), tex_coord,
                                             'KHR_texture_transform texCoord', minimum=0)
        if not tt:
            self.labels[channel] = 'TEXCOORD_%d' % tex_coord if tex_coord else ''
            return
        matrix = khr_transform_matrix(
            offset=tuple(tt.get('offset', [0, 0])),
            rotation=self._values.number(tt.get('rotation'), 0.0,
                                         'KHR_texture_transform rotation'),
            scale=tuple(tt.get('scale', [1, 1])))
        for label, existing in self.transforms.items():
            if label.startswith('TEXCOORD_%d:' % tex_coord) and np.allclose(
                    existing.matrix, matrix):
                self.labels[channel] = label
                return
        label = 'TEXCOORD_%d:%d' % (tex_coord, len(self.transforms))
        self.transforms[label] = x3d.TextureTransformMatrix3D(mapping=label, matrix=matrix)
        self.labels[channel] = label


def khr_transform_matrix(offset: "tuple[float, float]" = (0.0, 0.0), rotation: float = 0.0,
                         scale: "tuple[float, float]" = (1.0, 1.0)) -> np.ndarray:
    """A KHR_texture_transform as a TextureTransformMatrix3D's 4x4 matrix

    The rows for s and t are :func:`uv_transform_matrix`'s, with the
    translation in the last column.
    """
    affine = np.asarray(uv_transform_matrix(offset, rotation, scale), 'f')
    matrix = np.identity(4, 'f')
    matrix[0, [0, 1, 3]] = affine[0]
    matrix[1, [0, 1, 3]] = affine[1]
    return matrix


def khr_transform_params(matrix: Any) -> dict:
    """A TextureTransformMatrix3D's matrix as KHR_texture_transform's offset, rotation, scale"""
    m = np.asarray(matrix, 'd').reshape(4, 4)
    return {'offset': [float(m[0, 3]), float(m[1, 3])],
            # uv_transform_matrix negates the angle; see its docstring.
            'rotation': float(-math.atan2(m[1, 0], m[0, 0])),
            'scale': [float(math.hypot(m[0, 0], m[1, 0])),
                      float(math.hypot(m[0, 1], m[1, 1]))]}


# --- KHR material-extension handlers ----------------------------
# Each handler reads one extension's factor block into PhysicalMaterial kwargs and adds
# its textures via the collector; the table below drives them so _build_material
# no longer inlines ~15 near-identical blocks. Absent extensions fall back to
# _MATERIAL_EXT_DEFAULTS.

def _ext_baked_light(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    """Ours: ``COLOR_0`` on this material is light, not a tint.

    Written by a baker that worked the light out when the world was built --
    the pool a tunnel's luminaires throw along its lining, say. A reader adds
    it as emission and lights the surface underneath as it lights anything
    else, so the baked lamps are there at any distance and a torch still
    plays across them.
    """
    return {'bakedLight': True}


def _ext_emissive_strength(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    return {'emissiveStrength': _factor(values, ext, 'emissiveStrength', 1.0, minimum=0.0)}


def _ext_ior(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    return {'ior': _factor(values, ext, 'ior', 1.5, minimum=0.0)}


def _ext_dispersion(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    return {'dispersion': _factor(values, ext, 'dispersion', 0.0, minimum=0.0)}


def _ext_specular(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('specular', _info(ext.get('specularTexture')))          # .a
    add('specularColor', _info(ext.get('specularColorTexture')))  # .rgb
    # The colour factor is not limited to 1 (25 lifts a dielectric's 0.04 reflectance to a mirror's 1), and a colour field is: the
    # factor is held as a colour up to 1 and the strength that multiplies it.
    factor = tuple(float(c) for c in ext.get('specularColorFactor', [1, 1, 1]))
    strength = max(1.0, *factor)
    return {'specular': _factor(values, ext, 'specularFactor', 1.0, minimum=0.0, maximum=1.0),
            'specularColor': tuple(c / strength for c in factor),
            'specularStrength': strength}


def _ext_clearcoat(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('clearcoat', _info(ext.get('clearcoatTexture')))
    add('clearcoatRoughness', _info(ext.get('clearcoatRoughnessTexture')))
    normal = ext.get('clearcoatNormalTexture')
    add('clearcoatNormal', _info(normal))
    return {'clearcoat': _factor(values, ext, 'clearcoatFactor', 0.0, minimum=0.0, maximum=1.0),
            'clearcoatRoughness': _factor(values, ext, 'clearcoatRoughnessFactor', 0.0, minimum=0.0, maximum=1.0),
            'clearcoatNormalScale': _factor(values, normal, 'scale', 1.0)
            if isinstance(normal, dict) else 1.0}


def _ext_sheen(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('sheenColor', _info(ext.get('sheenColorTexture')))          # .rgb
    add('sheenRoughness', _info(ext.get('sheenRoughnessTexture')))  # .a
    return {'sheenColor': tuple(ext.get('sheenColorFactor', [0, 0, 0])),
            'sheenRoughness': _factor(values, ext, 'sheenRoughnessFactor', 0.0, minimum=0.0, maximum=1.0)}


def _ext_iridescence(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('iridescence', _info(ext.get('iridescenceTexture')))
    add('iridescenceThickness', _info(ext.get('iridescenceThicknessTexture')))
    return {'iridescence': _factor(values, ext, 'iridescenceFactor', 0.0, minimum=0.0, maximum=1.0),
            'iridescenceIor': _factor(values, ext, 'iridescenceIor', 1.3, minimum=1.0),
            'iridescenceThicknessMin': _factor(values, ext, 'iridescenceThicknessMinimum', 100.0, minimum=0.0),
            'iridescenceThicknessMax': _factor(values, ext, 'iridescenceThicknessMaximum', 400.0, minimum=0.0)}


def _ext_transmission(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('transmission', _info(ext.get('transmissionTexture')))
    return {'transmission': _factor(values, ext, 'transmissionFactor', 0.0, minimum=0.0, maximum=1.0)}


def _ext_diffuse_transmission(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    # Colour texture (.rgb, sRGB) tints transmitted light; factor texture (.a)
    # modulates the factor.
    add('diffuseTransmissionColor',
        _info(ext.get('diffuseTransmissionColorTexture')))
    add('diffuseTransmission',
        _info(ext.get('diffuseTransmissionTexture')))
    return {'diffuseTransmission': _factor(values, ext, 'diffuseTransmissionFactor', 0.0, minimum=0.0, maximum=1.0),
            'diffuseTransmissionColor': tuple(
                ext.get('diffuseTransmissionColorFactor', [1.0, 1.0, 1.0]))[:3]}


def _ext_volume(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('thickness', _info(ext.get('thicknessTexture')))
    return {'thickness': _factor(values, ext, 'thicknessFactor', 0.0, minimum=0.0),
            'attenuationColor': tuple(ext.get('attenuationColor', [1, 1, 1])),
            'attenuationDistance': _factor(values, ext, 'attenuationDistance', NO_ATTENUATION,
                                           minimum=0.0)}


def _ext_retroreflection(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('retroreflection', _info(ext.get('retroreflectionTexture')))  # .r
    return {'retroreflection': _factor(values, ext, 'retroreflectionFactor', 0.0,
                                       minimum=0.0, maximum=1.0)}


def _ext_scatter(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('scatterStrength', _info(ext.get('scatterStrengthTexture')))      # .a
    add('multiscatterColor', _info(ext.get('multiscatterColorTexture')))  # .rgb
    return {'scatterStrength': _factor(values, ext, 'scatterStrengthFactor', 0.0,
                                       minimum=0.0, maximum=1.0),
            'multiscatterColor': tuple(ext.get('multiscatterColorFactor', [0, 0, 0]))[:3],
            'scatterAnisotropy': _factor(values, ext, 'scatterAnisotropy', 0.0,
                                         minimum=-1.0, maximum=1.0)}


def _ext_anisotropy(ext: dict, add: AddTexture, values: DocumentValues) -> dict:
    add('anisotropy', _info(ext.get('anisotropyTexture')))
    return {'anisotropyStrength': _factor(values, ext, 'anisotropyStrength', 0.0, minimum=0.0, maximum=1.0),
            'anisotropyRotation': _factor(values, ext, 'anisotropyRotation', 0.0)}


def _factor(values: DocumentValues, ext: dict, key: str, default: float,
            minimum: Optional[float] = None, maximum: Optional[float] = None) -> float:
    """One of an extension's numbers, checked: the default where it is not one."""
    return values.number(ext.get(key), default, 'material %s' % (key,),
                         minimum=minimum, maximum=maximum)


#: Each material extension's factors as (extension, {JSON key: (PhysicalMaterial
#: field, glTF default)}): what the writer writes where a field differs from the
#: default, and what a KHR_animation_pointer under the extension drives.
MATERIAL_EXTENSION_FIELDS: tuple[tuple[str, dict[str, tuple[str, Any]]], ...] = (
    # Ours: the vertex colours on this material are light worked out when the
    # world was built rather than a tint on the surface, so a reader adds them
    # as emission and lets its own lights shade the surface underneath.
    ('OGLC_materials_baked_light', {}),
    ('KHR_materials_emissive_strength',
     {'emissiveStrength': ('emissiveStrength', 1.0)}),
    ('KHR_materials_ior', {'ior': ('ior', 1.5)}),
    ('KHR_materials_specular', {'specularFactor': ('specular', 1.0),
                                'specularColorFactor': ('specularColor', (1.0, 1.0, 1.0))}),
    ('KHR_materials_clearcoat', {'clearcoatFactor': ('clearcoat', 0.0),
                                 'clearcoatRoughnessFactor': ('clearcoatRoughness', 0.0)}),
    ('KHR_materials_sheen', {'sheenColorFactor': ('sheenColor', (0.0, 0.0, 0.0)),
                             'sheenRoughnessFactor': ('sheenRoughness', 0.0)}),
    ('KHR_materials_transmission', {'transmissionFactor': ('transmission', 0.0)}),
    ('KHR_materials_volume', {'thicknessFactor': ('thickness', 0.0),
                              'attenuationColor': ('attenuationColor', (1.0, 1.0, 1.0)),
                              'attenuationDistance': ('attenuationDistance', NO_ATTENUATION)}),
    ('KHR_materials_diffuse_transmission',
     {'diffuseTransmissionFactor': ('diffuseTransmission', 0.0),
      'diffuseTransmissionColorFactor': ('diffuseTransmissionColor', (1.0, 1.0, 1.0))}),
    ('KHR_materials_anisotropy', {'anisotropyStrength': ('anisotropyStrength', 0.0),
                                  'anisotropyRotation': ('anisotropyRotation', 0.0)}),
    ('KHR_materials_dispersion', {'dispersion': ('dispersion', 0.0)}),
    ('KHR_materials_retroreflection', {'retroreflectionFactor': ('retroreflection', 0.0)}),
    ('KHR_materials_scatter', {'scatterStrengthFactor': ('scatterStrength', 0.0),
                               'multiscatterColorFactor': ('multiscatterColor', (0.0, 0.0, 0.0)),
                               'scatterAnisotropy': ('scatterAnisotropy', 0.0)}),
    ('KHR_materials_iridescence',
     {'iridescenceFactor': ('iridescence', 0.0),
      'iridescenceIor': ('iridescenceIor', 1.3),
      'iridescenceThicknessMinimum': ('iridescenceThicknessMin', 100.0),
      'iridescenceThicknessMaximum': ('iridescenceThicknessMax', 400.0)}),
)

_MATERIAL_EXT_HANDLERS = {
    'OGLC_materials_baked_light': _ext_baked_light,
    'KHR_materials_emissive_strength': _ext_emissive_strength,
    'KHR_materials_specular': _ext_specular,
    'KHR_materials_ior': _ext_ior,
    'KHR_materials_clearcoat': _ext_clearcoat,
    'KHR_materials_sheen': _ext_sheen,
    'KHR_materials_iridescence': _ext_iridescence,
    'KHR_materials_transmission': _ext_transmission,
    'KHR_materials_diffuse_transmission': _ext_diffuse_transmission,
    'KHR_materials_volume': _ext_volume,
    'KHR_materials_anisotropy': _ext_anisotropy,
    'KHR_materials_dispersion': _ext_dispersion,
    'KHR_materials_retroreflection': _ext_retroreflection,
    # The extension's name in its draft, and the name it has since.
    'KHR_materials_volume_scatter': _ext_scatter,
    'KHR_materials_scatter': _ext_scatter,
}

_MATERIAL_EXT_DEFAULTS = dict(
    bakedLight=False, emissiveStrength=1.0, specular=1.0,
    specularColor=(1.0, 1.0, 1.0),
    ior=1.5, clearcoat=0.0, clearcoatRoughness=0.0, clearcoatNormalScale=1.0,
    sheenColor=(0.0, 0.0, 0.0),
    sheenRoughness=0.0, iridescence=0.0, iridescenceIor=1.3,
    iridescenceThicknessMin=100.0, iridescenceThicknessMax=400.0,
    transmission=0.0, diffuseTransmission=0.0, diffuseTransmissionColor=(1.0, 1.0, 1.0),
    thickness=0.0, attenuationColor=(1.0, 1.0, 1.0), attenuationDistance=NO_ATTENUATION,
    anisotropyStrength=0.0, anisotropyRotation=0.0, dispersion=0.0, retroreflection=0.0,
    scatterStrength=0.0, multiscatterColor=(0.0, 0.0, 0.0), scatterAnisotropy=0.0,
)


def _read_material_extensions(exts: dict, add: AddTexture) -> dict:
    """Merge every present KHR material extension into PhysicalMaterial kwargs (5d)."""
    kwargs = dict(_MATERIAL_EXT_DEFAULTS)
    values = DocumentValues(logger=log)
    for name, handler in _MATERIAL_EXT_HANDLERS.items():
        if name in exts:
            kwargs.update(handler(exts[name] or {}, add, values))
    return kwargs


#: What a material's ``extras`` call an octahedral impostor's atlas. Not an
#: extension: ``extras`` is where the format puts what an application knows and
#: a reader that does not is meant to step over, and only a reader that
#: understood ``MSFT_lod`` reaches an impostor at all -- it is a chain's
#: coarsest level, and a reader without the extension draws the finest.
IMPOSTOR_VIEWS = 'octahedralViews'
IMPOSTOR_HEMI = 'octahedralHemi'


def _octahedral_impostor(mat: Any) -> dict:
    """``octahedralViews``/``octahedralHemi`` where the material declares them.

    A grid of fewer than two views a side is one picture, which is an ordinary
    textured card and wants none of this. A count that is no whole number is
    reported and the material is an ordinary one; a layout is a flag, written
    as a boolean, a number or a word such as ``"false"``.
    """
    extras = getattr(mat, 'extras', None)
    if not isinstance(extras, dict):
        return {}
    values = DocumentValues(logger=log)
    views = values.integer(extras.get(IMPOSTOR_VIEWS), 0, 'the impostor views',
                           minimum=0, maximum=2 ** 31 - 1)
    if views < 2:
        return {}
    return {'octahedralViews': views,
            'octahedralHemi': values.flag(extras.get(IMPOSTOR_HEMI), True,
                                          'the impostor hemisphere')}


#: Ours: a material's baked light (:class:`~OpenGLContext.scenegraph.lightmap.Lightmap`).
LIGHTMAP_EXTENSION = 'OGLC_materials_lightmap'


def _read_lightmap(ext: Any, g: "pygltflib.GLTF2", resolver: Resolver, tex_cache: dict) -> Optional[Lightmap]:
    """The lightmap an ``OGLC_materials_lightmap`` block describes, or None where it names no readable image.

    ``lightmapTexture`` and ``directionTexture`` are textureInfo records; the coordinate set is the
    first one's ``texCoord``, which is 0 where it says none, as in glTF.
    """
    if not isinstance(ext, dict):
        return None
    values = DocumentValues(logger=log)
    found: dict[str, Any] = {}
    coordinates = None
    for key in ('lightmapTexture', 'directionTexture'):
        info = _info(ext.get(key))
        if info is None or getattr(info, 'index', None) is None:
            continue
        holder = _texture_holder(g, info.index, resolver, tex_cache)
        if holder is not None:
            found[key] = holder
            if coordinates is None:
                coordinates = values.integer(getattr(info, 'texCoord', 0), 0, 'the lightmap texCoord', minimum=0, maximum=1)
    if 'lightmapTexture' not in found:
        return None
    return Lightmap(texture=found['lightmapTexture'], directionTexture=found.get('directionTexture', NULL),
                    uvSet=coordinates or 0, intensity=_factor(values, ext, 'intensity', 1.0, minimum=0.0))


def _build_material(g: "pygltflib.GLTF2", material_index: Optional[int],
                    resolver: Resolver, tex_cache: dict) -> Any:
    """The material of a glTF material index"""
    return _material_and_transforms(g, material_index, resolver, tex_cache)[0]


def _material_and_transforms(g: "pygltflib.GLTF2", material_index: Optional[int],
                             resolver: Resolver, tex_cache: dict) -> "tuple[Any, list]":
    """A glTF material as a material node and the texture transforms its Appearance holds"""
    if material_index is None:
        return PhysicalMaterial(baseColor=(0.8, 0.8, 0.8), metallic=0.0, roughness=0.7), []
    mat = g.materials[material_index]
    pbr = mat.pbrMetallicRoughness
    base = list(pbr.baseColorFactor) if (pbr and pbr.baseColorFactor) else [1, 1, 1, 1]
    metallic = pbr.metallicFactor if (pbr and pbr.metallicFactor is not None) else 1.0
    roughness = pbr.roughnessFactor if (pbr and pbr.roughnessFactor is not None) else 1.0
    emissive = list(mat.emissiveFactor) if mat.emissiveFactor else [0, 0, 0]

    # Each texture's node, mapping label and transform accumulate on the
    # collector; ``add`` records a channel.
    collector = _TextureCollector(g, resolver, tex_cache)
    add = collector.add

    exts = mat.extensions or {}

    # KHR_materials_pbrSpecularGlossiness: drawn as a SpecularGlossinessMaterial
    # where the material gives no pbrMetallicRoughness, the fallback a document
    # gives for viewers without the extension, which is drawn where it is there.
    sg = exts.get('KHR_materials_pbrSpecularGlossiness')
    if isinstance(sg, dict) and pbr is None:
        return _specular_glossiness(mat, sg, collector)

    if pbr:
        add('baseColor', pbr.baseColorTexture)
        add('metallicRoughness', pbr.metallicRoughnessTexture)
    add('normal', mat.normalTexture)
    add('occlusion', mat.occlusionTexture)
    add('emissive', mat.emissiveTexture)

    # KHR material extensions -> PhysicalMaterial kwargs, table-driven.
    ext_kwargs = _read_material_extensions(exts, add)
    lightmap = _read_lightmap(exts.get(LIGHTMAP_EXTENSION), g, resolver, tex_cache)
    if lightmap is not None:
        ext_kwargs['lightmap'] = lightmap

    # glTF ignores the base colour's alpha for an OPAQUE material; MASK compares
    # it with the cutoff and BLEND blends by it. The Appearance carries the mode.
    alpha_mode = _ALPHA_MODE.get(mat.alphaMode, 'OPAQUE')
    base_alpha = base[3] if len(base) > 3 else 1.0
    transparency = float(1.0 - base_alpha) if alpha_mode != 'OPAQUE' else 0.0

    if 'KHR_materials_unlit' in exts:
        unlit = UnlitMaterial(emissiveColor=tuple(base[:3]), transparency=transparency,
                              emissiveTexture=collector.textures.get('baseColor', NULL),
                              emissiveTextureMapping=collector.labels.get('baseColor', ''),
                              **_octahedral_impostor(mat))
        _carry_application_data(unlit, mat, exts)
        return unlit, list(collector.transforms.values())

    channels: dict[str, Any] = {CHANNEL_FIELDS[channel]: texture
                                for channel, texture in collector.textures.items()}
    channels.update((CHANNEL_FIELDS[channel] + 'Mapping', label)
                    for channel, label in collector.labels.items() if label)
    result = PhysicalMaterial(
        baseColor=tuple(base[:3]),
        metallic=float(metallic),
        roughness=float(roughness),
        emissiveColor=tuple(emissive[:3]),
        transparency=transparency,
        normalScale=float(getattr(mat.normalTexture, 'scale', 1.0) or 1.0)
        if mat.normalTexture else 1.0,
        occlusionStrength=float(getattr(mat.occlusionTexture, 'strength', 1.0) or 1.0)
        if mat.occlusionTexture else 1.0,
        **ext_kwargs,   # KHR extension factors
        **_octahedral_impostor(mat),
        **channels,
    )
    _carry_application_data(result, mat, exts)
    return result, list(collector.transforms.values())


def _specular_glossiness(mat: Any, sg: dict, collector: "_TextureCollector") -> "tuple[Any, list]":
    """A KHR_materials_pbrSpecularGlossiness material and its texture transforms"""
    values = DocumentValues(logger=log)
    diffuse = list(sg.get('diffuseFactor', [1, 1, 1, 1]))
    alpha_mode = _ALPHA_MODE.get(mat.alphaMode, 'OPAQUE')
    alpha = float(diffuse[3]) if len(diffuse) > 3 else 1.0
    add = collector.add
    add('baseColor', _info(sg.get('diffuseTexture')))
    add('specularColor', _info(sg.get('specularGlossinessTexture')))
    add('normal', mat.normalTexture)
    add('occlusion', mat.occlusionTexture)
    add('emissive', mat.emissiveTexture)
    fields = SpecularGlossinessMaterial.CHANNELS
    channels: dict[str, Any] = {fields[channel]: texture
                                for channel, texture in collector.textures.items()}
    channels.update((fields[channel] + 'Mapping', label)
                    for channel, label in collector.labels.items() if label)
    result = SpecularGlossinessMaterial(
        diffuseColor=tuple(float(value) for value in diffuse[:3]),
        transparency=1.0 - alpha if alpha_mode != 'OPAQUE' else 0.0,
        specularColor=tuple(float(value) for value in sg.get('specularFactor', [1, 1, 1])[:3]),
        glossiness=_factor(values, sg, 'glossinessFactor', 1.0, minimum=0.0, maximum=1.0),
        emissiveColor=tuple(mat.emissiveFactor or (0.0, 0.0, 0.0))[:3],
        normalScale=float(getattr(mat.normalTexture, 'scale', 1.0) or 1.0)
        if mat.normalTexture else 1.0,
        occlusionStrength=float(getattr(mat.occlusionTexture, 'strength', 1.0) or 1.0)
        if mat.occlusionTexture else 1.0,
        **channels,
    )
    _carry_application_data(result, mat, mat.extensions or {})
    return result, list(collector.transforms.values())


def _build_appearance(g: "pygltflib.GLTF2", material_index: Optional[int],
                      resolver: Resolver, tex_cache: dict) -> Any:
    """The Appearance a glTF material is drawn with

    Its material, alpha mode and cutoff, and a ``MultiTextureTransform`` of
    the material's texture transforms. Where the document is loaded through a
    :class:`~OpenGLContext.loaders.gltf.pool.MaterialPool`, the pool's own for
    a material it has met in another document.
    """
    pool = getattr(tex_cache, 'pool', None)
    if pool is None or material_index is None:
        return _new_appearance(g, material_index, resolver, tex_cache)
    return pool.shared(g, material_index, resolver, tex_cache,
                       lambda: _new_appearance(g, material_index, resolver, tex_cache))


def _new_appearance(g: "pygltflib.GLTF2", material_index: Optional[int],
                    resolver: Resolver, tex_cache: dict) -> Any:
    """A new Appearance for a glTF material"""
    material, transforms = _material_and_transforms(g, material_index, resolver, tex_cache)
    if material_index is None:
        return Appearance(material=material, alphaMode='OPAQUE')
    mat = g.materials[material_index]
    appearance = Appearance(
        material=material,
        alphaMode=_ALPHA_MODE.get(mat.alphaMode, 'OPAQUE'),
        alphaCutoff=float(mat.alphaCutoff if mat.alphaCutoff is not None else 0.5),
    )
    if transforms:
        appearance.textureTransform = x3d.MultiTextureTransform(textureTransform=transforms)
    return appearance


def _double_sided(g: "pygltflib.GLTF2", material_index: Optional[int]) -> bool:
    """Whether a glTF material is double-sided: its geometry is not solid"""
    if material_index is None or not 0 <= material_index < len(g.materials or []):
        return False
    return bool(g.materials[material_index].doubleSided)


def _carry_application_data(material: Any, mat: Any, exts: dict) -> None:
    """Keep what the document said that the engine's own fields have no room for.

    ``extras`` is the format's slot for what an application knows, and an
    ``OGLC_hook`` block is what an application was told to make of the surface
    (:mod:`OpenGLContext.loaders.gltf.hooks`). Neither is a shading parameter,
    so neither is a field; they travel beside the material as plain attributes
    and the writer puts them back, which is what lets a world be loaded, edited
    and baked again with its tags intact.
    """
    extras = getattr(mat, 'extras', None)
    if isinstance(extras, dict) and extras:
        material.extras = dict(extras)
    hook = exts.get(hooks.EXTENSION)
    if isinstance(hook, dict) and hook:
        material.hook = dict(hook)
    elif isinstance(hook, str) and hook.strip():
        material.hook = {'kind': hook.strip()}
