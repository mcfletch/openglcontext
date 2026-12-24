"""Physically-based render pass and shader program.

``PBRPass`` is a :class:`flatcore.FlatPass` subclass whose ``shader_program`` is a
:class:`PBRShaderProgram` rendering a Cook-Torrance metallic/roughness BRDF. It
inherits the shadow subsystem (shadows on by default) and the whole render flow;
only the bound program and per-shape material configuration differ.

Both ``PhysicalMaterial`` nodes and legacy VRML97 ``Material`` nodes render through the
single PBR program -- the latter via up-conversion -- so existing scenes draw
under the PBR pass without per-shape program switches.
"""
from __future__ import annotations

import logging
import math
import weakref
from types import MappingProxyType
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, NamedTuple, Optional, cast

import numpy as np

from vrml import cache
from vrml.x3d import xite

from OpenGLContext import contextresources, renderoptions
from OpenGLContext.render.device import PrimitiveTopology
from OpenGLContext.passes import flatcore, frameblocks, materialpool, shaderfeatures, shapestate, tonemapping
from OpenGLContext.render import backend as render_backend
from OpenGLContext.render import programs, resources, uniforms
from OpenGLContext.render.capabilities import RenderCapabilities
from OpenGLContext.render.device import BufferHint, BufferUsage, TextureKind
from OpenGLContext.render.resources import BufferObject
from OpenGLContext.passes.shaderfeatures import (  # noqa: F401 re-exported: callers import them from here
    CUTOUT_DEPTH, SHADER_FEATURES, VERTEX_LIT, appearance_needs, frame_needs, is_automatic, lighting_class, shader_features, shape_needs,
)
from OpenGLContext.passes.depthprepass import DepthPrepassMixin
from OpenGLContext.passes.shapedraw import ShapeDrawMixin
from OpenGLContext.passes import drawruns, instanceruns
from OpenGLContext.passes.drawruns import DRAW_RECORD_UNIT
from OpenGLContext.passes.instancemotion import INSTANCE_MOTION_UNIT, InstanceMotionBuffer, instance_motion_supported
from OpenGLContext.passes.instancing import instance_collapse_is_enabled
from OpenGLContext.passes.lightclusterpass import LIGHT_CLUSTER_UNIT
from OpenGLContext.passes.shaderpass import (
    SceneShaderProgram, link_program, load_fragment_source, resolve_shadow_config,
    preprocess_shader, shadow_defines, _NOT_SET,
)
from OpenGLContext.scenegraph import vertexsemantics
from OpenGLContext.scenegraph.lightmap import lightmap_strength
from OpenGLContext.scenegraph.materialextensions import extension_of
from OpenGLContext.passes.scatter import (
    SCATTER_UNIT, ScatterBuffer, has_volume_scatter, scatter_samples,
)
from OpenGLContext.passes.transmission import TransmissionBuffer
from OpenGLContext.passes import probegridpass
from OpenGLContext.passes import reflection
from OpenGLContext.passes.reflection import REFLECTION_UNIT, REFLECTION_UNITS_NEEDED
from OpenGLContext.scenegraph.physicalmaterial import (
    NO_ATTENUATION, AppearanceMaterial, ChannelMaterial, PhysicalMaterial, appearance_alpha,
    source_of, two_sided,
    material_to_pbr, pbr_material,
)
from OpenGLContext.scenegraph.material_fields import read_material_fields
from OpenGLContext.scenegraph.fogcoordinate import FOG_DEPTH_UNIT, bind_depths
from OpenGLContext.scenegraph.specularglossiness import SpecularGlossinessMaterial
from OpenGLContext.scenegraph.texgen import TexGen
from OpenGLContext.scenegraph.texturemapping import TextureMapping, texture_mapping
from OpenGLContext.scenegraph.texturelayers import drawn_singly, is_layered, texture_layers
from OpenGLContext.passes.texturelayerpass import LayerUnits
from OpenGLContext.scenegraph.unlitmaterial import UnlitMaterial
from OpenGLContext import lighting
from OpenGLContext.passes.ibl import IBL_UNITS, _IBL_SAMPLER
from OpenGLContext.passes.zonelayers import MAX_ZONE_LAYERS, ZonePack
from OpenGLContext.scenegraph.skinning import PREVIOUS_PALETTE_UNIT, SKIN_PALETTE_UNIT, palette_supported
from OpenGLContext.scenegraph.winding import apply_winding_cull

log = logging.getLogger(__name__)

# Sentinel distinct from any real material (including None) so the first shape of
# each frame always reconfigures.
_APPEARANCE_UNSET = object()


class _NoMaterial:
    """The owner of the block drawn for a shape with no material"""


_NO_MATERIAL = _NoMaterial()

#: What a shape with no appearance is drawn with under X3D's rules: unlit white.
_DOCUMENT_UNLIT = UnlitMaterial(emissiveColor=(1.0, 1.0, 1.0))

#: Each material's factor block in each context, as ``{'block': (buffer,
#: version)}``: deleted when the material is collected or the context is lost.
_MATERIAL_BLOCKS = contextresources.ContextNames(
    '_materialBlocks',
    lambda buffer: buffer.delete(),
    names=lambda entry: (entry[0],))

# Fragment texture-unit budget. GL 3.3 core only guarantees 16 units
# (valid indices 0..15), so every sampler the PBR program uses must fit under 16.
# The shared shadow samplers occupy 4-5 (spot/CSM array + raw view) and 6..6+N-1
# (point-light cubes: one unit for the packed cube-array, up to MAX_SHADOW_LIGHTS
# for the per-slot fallback). That leaves units 0-3 and 10-15 free on every path.
# The PBR-specific samplers are packed into those: material maps below/above the
# shadow block, then transmission + the three IBL probes. Max index stays at 15.
#
# The lightmap takes unit 0 -- the conventional scratch/bind unit -- because every
# other index inside the guaranteed 16 is spoken for and a baked-lighting workflow
# must work on min-spec hardware, not only where the extension budget applies.
# Nothing binds to unit 0 between bind_pbr_textures and the draw, and a material
# without a lightmap clears hasLightmap, so a stray bind there is never sampled.
PBR_UNITS = {
    'baseColor': 1, 'metallicRoughness': 2, 'normal': 3,
    'occlusion': 10, 'emissive': 11, 'lightmap': 0,
}
# IBL probe samplers (transmission is 12). Assigned to distinct units even when
# IBL is analytic/off: the PBR program has both samplerCube and sampler2D uniforms,
# and leaving them at the default unit 0 collides with the 2D material samplers,
# which the driver rejects at draw time (same reason the shadow samplers are
# pre-assigned).
_PBR_SAMPLER = {
    'baseColor': 'baseColorTexture', 'metallicRoughness': 'metallicRoughnessTexture',
    'normal': 'normalTexture', 'occlusion': 'occlusionTexture',
    'emissive': 'emissiveTexture', 'lightmap': 'lightmapTexture',
}
# The shader's name for each map's bit of ``materialTextures``.
_PBR_HAS = {
    'baseColor': 'hasBaseColor', 'metallicRoughness': 'hasMetallicRoughness',
    'normal': 'hasNormal', 'occlusion': 'hasOcclusion', 'emissive': 'hasEmissive',
    'lightmap': 'hasLightmap',
}

# --- Extension material textures, gated by the sampler budget ------------------
# The core material maps + shadows + transmission backdrop + IBL probes fill units
# 0..15 -- the GL 3.3 core *guaranteed* minimum (and what llvmpipe exposes). Any
# extra KHR-extension texture therefore only fits on hardware that reports more
# than 16 fragment samplers (GL_MAX_TEXTURE_IMAGE_UNITS). These are assigned units
# 16+ and are enabled only when the budget allows; on min-spec they are compiled
# out (PBR_EXT_TEXTURES=0) so the shader still fits 16 units.
PBR_EXT_UNITS = {
    'transmission': 16,          # KHR_materials_transmission transmissionTexture (.r)
    'iridescenceThickness': 17,  # KHR_materials_iridescence thickness (.g -> min..max)
    'clearcoat': 18,             # KHR_materials_clearcoat clearcoatTexture (.r)
    'clearcoatRoughness': 19,    # clearcoatRoughnessTexture (.g)
    'thickness': 20,             # KHR_materials_volume thicknessTexture (.g)
    'anisotropy': 21,            # KHR_materials_anisotropy (.rg dir, .b strength)
    'specular': 22,              # KHR_materials_specular specularTexture (.a)
    'specularColor': 23,         # KHR_materials_specular specularColorTexture (.rgb)
    'sheenColor': 24,            # KHR_materials_sheen sheenColorTexture (.rgb)
    'sheenRoughness': 25,        # KHR_materials_sheen sheenRoughnessTexture (.a)
    'iridescence': 26,           # KHR_materials_iridescence iridescenceTexture (.r)
    'clearcoatNormal': 27,       # KHR_materials_clearcoat clearcoatNormalTexture
    'diffuseTransmissionColor': 28,  # KHR_materials_diffuse_transmission colour (.rgb)
    'diffuseTransmission': 29,   # KHR_materials_diffuse_transmission factor (.a)
}
_PBR_EXT_SAMPLER = {
    'transmission': 'transmissionMap', 'iridescenceThickness': 'iridescenceThicknessMap',
    'clearcoat': 'clearcoatMap', 'clearcoatRoughness': 'clearcoatRoughnessMap',
    'thickness': 'thicknessMap', 'anisotropy': 'anisotropyMap',
    'specular': 'specularMap', 'specularColor': 'specularColorMap',
    'sheenColor': 'sheenColorMap', 'sheenRoughness': 'sheenRoughnessMap',
    'iridescence': 'iridescenceMap', 'clearcoatNormal': 'clearcoatNormalMap',
    'diffuseTransmissionColor': 'diffuseTransmissionColorMap',
    'diffuseTransmission': 'diffuseTransmissionMap',
}
_PBR_EXT_HAS = {
    'transmission': 'hasTransmissionMap',
    'iridescenceThickness': 'hasIridescenceThicknessMap',
    'clearcoat': 'hasClearcoatMap', 'clearcoatRoughness': 'hasClearcoatRoughnessMap',
    'thickness': 'hasThicknessMap', 'anisotropy': 'hasAnisotropyMap',
    'specular': 'hasSpecularMap', 'specularColor': 'hasSpecularColorMap',
    'sheenColor': 'hasSheenColorMap', 'sheenRoughness': 'hasSheenRoughnessMap',
    'iridescence': 'hasIridescenceMap', 'clearcoatNormal': 'hasClearcoatNormalMap',
    'diffuseTransmissionColor': 'hasDiffuseTransmissionColorMap',
    'diffuseTransmission': 'hasDiffuseTransmissionMap',
}

#: Extension maps with no sampler of their own, each read through another
#: extension map's sampler where the material has no map of that channel:
#: the fragment stage's 32 samplers are all spoken for. Each host is a
#: channel rarely used with its guest (a retroreflective sign with no
#: iridescence map, skin with no anisotropy or clearcoat normal map); a
#: material with both maps draws the host's, and the guest's factor alone.
PBR_SHARED_CHANNELS = {
    'retroreflection': 'iridescence',      # .r scales the retroreflection factor
    'scatterStrength': 'anisotropy',       # .a scales the scatter strength
    'multiscatterColor': 'clearcoatNormal',  # .rgb tints the multiscatter colour (sRGB)
}

#: The bit of the shader's ``materialTextures`` mask that says a map is
#: sampled. The core maps take the bits ``uvFor`` in pbr.frag numbers them by,
#: the extension maps follow in the order of :data:`PBR_EXT_UNITS`, and the
#: shared ones after them.
PBR_TEXTURE_BITS = {channel: 1 << index for index, channel in
                    enumerate(list(PBR_UNITS) + list(PBR_EXT_UNITS)
                              + list(PBR_SHARED_CHANNELS))}

#: The bit of ``materialTextures`` after the maps' that says the lightmap's texture is a directional
#: lightmap (:mod:`~OpenGLContext.passes.lightmapcoding`) and not irradiance: ``lightmapDirectional``
#: in pbr.frag.
LIGHTMAP_DIRECTIONAL_BIT = 1 << len(PBR_TEXTURE_BITS)

# Highest unit any extension texture wants; the program needs a budget past it.
_EXT_UNITS_MAX = max(PBR_EXT_UNITS.values()) if PBR_EXT_UNITS else 15


#: The units a texture layer's cube map and 3D texture are bound on. Past the
#: fragment stage's 32: a unit's number may run to the combined budget (at
#: least 48 in GL 3.3), and what the stage counts is its samplers.
LAYER_CUBE_UNIT = 32
LAYER_VOLUME_UNIT = 33
#: The unit the texture projectors' pictures are bound on.
PROJECTOR_UNIT = 34
#: The samplers the texture layers and the texture projectors add to the
#: program: a cube map, a 3D texture and the projectors' images.
LAYER_SAMPLERS_NEEDED = 3
#: The extension maps whose samplers read a texture layer's 2D texture, in
#: slot order after the base colour map (``slotTexture`` in pbr.frag).
LAYER_CHANNELS = ('transmission', 'iridescenceThickness', 'clearcoat')

#: The slots of ``slotTexture`` in pbr.frag: 2D samplers a draw reads a
#: texture through when its material leaves them free. 0 is the base colour
#: map's and 1 to 3 the :data:`LAYER_CHANNELS`' (where the extension maps are
#: compiled in); then the lightmap's, the metallic/roughness map's, the
#: split-sum table's, which a Phong draw does not read, and the normal,
#: occlusion and emissive maps'.
SLOT_BASE = 0
SLOT_LIGHTMAP = 4
SLOT_METALLIC_ROUGHNESS = 5
SLOT_BRDF = 6
SLOT_NORMAL = 7
SLOT_OCCLUSION = 8
SLOT_EMISSIVE = 9
#: The core maps' slots a draw frees where its material has no map of that channel, in the order they are taken.
_SPARE_CORE_SLOTS = (('normal', SLOT_NORMAL), ('occlusion', SLOT_OCCLUSION), ('emissive', SLOT_EMISSIVE))
#: The unit the split-sum table's sampler is pointed at while a draw borrows it.
BORROWED_BRDF_UNIT = 35


class DrawSlots(NamedTuple):
    """Which samplers one draw reads its extra 2D textures through"""

    #: The slot a Phong material's ``specularTexture`` is read through where
    #: the specular colour map's own sampler is not compiled in; None where
    #: that sampler reads it, or none was free, or there is no such map.
    specular: Optional[int]
    #: The slots of the texture layers' 2D textures, in order.
    layers: tuple[int, ...]


def draw_slots(sampled: Iterable[str], ext: Iterable[str], phong: bool,
               specular: bool) -> DrawSlots:
    """The slots a draw reads its specular map and 2D layers through

    `sampled` names the channels the material's own maps are bound on, `ext`
    the extension channels compiled in; `phong` says the draw is a Material
    under X3D's lighting, and `specular` that it has a ``specularTexture``.
    A core map's sampler is free where the draw samples no map of that
    channel, and a Phong draw also frees the split-sum table's. A specular map
    without its own sampler takes the first free one, and the layers the rest
    after the base colour map's and the extension maps'.
    """
    sampled = set(sampled)
    ext = set(ext)
    free = []
    if 'lightmap' not in sampled:
        free.append(SLOT_LIGHTMAP)
    if 'metallicRoughness' not in sampled:
        free.append(SLOT_METALLIC_ROUGHNESS)
    if phong:
        free.append(SLOT_BRDF)
    free.extend(slot for channel, slot in _SPARE_CORE_SLOTS if channel not in sampled)
    found = None
    if phong and specular and 'specularColor' not in ext and free:
        found = free.pop(0)
    layers = (SLOT_BASE,) + tuple(
        index + 1 for index, channel in enumerate(LAYER_CHANNELS) if channel in ext)
    return DrawSlots(found, layers + tuple(free))


def transmission_depth_slot_free(sampled: int, slots: DrawSlots, layered: bool) -> bool:
    """Whether a glass draw can read the back faces' depth through the lightmap's sampler

    ``sampled`` is the draw's ``materialTextures`` bits, ``slots`` its
    :func:`draw_slots` and ``layered`` whether it binds texture layers. The
    sampler is free where the draw samples no lightmap and neither its Phong
    specular map nor its layers are read through it; a draw it is not free for
    keeps its material's declared thickness.
    """
    return not (sampled & PBR_TEXTURE_BITS['lightmap'] or slots.specular == SLOT_LIGHTMAP
                or (layered and SLOT_LIGHTMAP in slots.layers))


def pbr_fragment_samplers(ext: bool, planar: bool, cube_array: bool,
                          shadow_lights: int) -> int:
    """How many samplers the PBR fragment stage declares without the texture layers'

    The six core maps, the three image-based lighting maps, the transmission
    backdrop, the two shadow arrays and the point shadows (one cube array, or
    a cube a light), the extension maps and the planar reflection.
    """
    return (6 + 3 + 1 + 2 + (1 if cube_array else int(shadow_lights))
            + (len(PBR_EXT_UNITS) if ext else 0) + (1 if planar else 0))


def ext_texture_channels(budget: int) -> dict:
    """Extension texture channels that fit in ``budget`` fragment sampler units.

    A channel at unit U is available iff ``U < budget``. On a 16-unit min-spec GPU
    (or llvmpipe) this is empty, so no extension texture is bound or sampled.
    """
    return {c: u for c, u in PBR_EXT_UNITS.items() if u < budget}


def ext_textures_supported(budget: int) -> bool:
    """Whether the sampler budget admits any extension texture at all."""
    return budget > _EXT_UNITS_MAX

# --- MaterialBlock std140 UBO ------------------------------------------------
# The per-material factor block in pbr.frag is a std140 uniform block uploaded
# once per material, so a shape switches materials with a single buffer bind
# instead of ~20 glUniform calls. The word layout below MUST match the block
# declaration in shaders/pbr.frag (validated against the driver in tests).
# 4-byte words; vec3+float pairs share a 16-byte slot in std140. The base factors
# + a reserved mat3 + the iridescence vec4 and later KHR extension factors total
# 56 words / 224 bytes.
MATERIAL_BLOCK_WORDS = 56   # 224 B; must match the Material struct in pbr.frag
MATERIAL_UBO_BINDING = 1        # glUniformBlockBinding / glBindBufferBase point

#: Loose uniforms by GLSL type: a value is one element or an array of them.
_INT = uniforms.foreign_setter('int')
_FLOAT = uniforms.foreign_setter('float')
_VEC3 = uniforms.foreign_setter('vec3')
_VEC4 = uniforms.foreign_setter('vec4')
_MAT4 = uniforms.foreign_setter('mat4')


#: The shader's code for each alpha mode.
_ALPHA_MODES = {'OPAQUE': 0, 'MASK': 1, 'BLEND': 2}

# Opacity floor for the cheap (no-backdrop) transmission fallback, so fully
# transmissive glass still shows specular highlights instead of vanishing.
GLASS_MIN_OPACITY = 0.08


#: The factors of a material that sets none of the extensions' fields.
_DEFAULT_FACTORS: "dict[str, Any]" = dict(
    base_color=(1.0, 1.0, 1.0), metallic=0.0, roughness=1.0, emissive=(0.0, 0.0, 0.0),
    occlusion=1.0, normal_scale=1.0, unlit=0, emissive_strength=1.0, specular=1.0,
    specular_color=(1.0, 1.0, 1.0), clearcoat=0.0, clearcoat_roughness=0.0,
    clearcoat_normal_scale=1.0,
    sheen_color=(0.0, 0.0, 0.0), sheen_roughness=0.0, ior=1.5, thickness=0.0,
    attenuation_color=(1.0, 1.0, 1.0), attenuation_distance=0.0,
    flags=0,
    iridescence=0.0, iridescence_ior=1.3,
    iridescence_thick_min=100.0, iridescence_thick_max=400.0,
    anisotropy_strength=0.0, anisotropy_rotation=0.0, dispersion=0.0,
    diffuse_transmission=0.0, diffuse_transmission_color=(1.0, 1.0, 1.0),
    phong_ambient=0.0, phong_shininess=0.0, retroreflection=0.0,
    scatter_strength=0.0, scatter_anisotropy=0.0, multiscatter_color=(0.0, 0.0, 0.0),
    scatter_distance=0.0,
)


def drawn_material(appearance: Any, geometry: Any, back: bool = False) -> Any:
    """What a shape of `appearance` and `geometry` is drawn with

    The appearance's material (:func:`pbr_material`); for a shape with no
    appearance, unlit white under X3D's lighting rules
    (:mod:`OpenGLContext.lighting`) and None, the engine's lit neutral grey,
    under its own.
    """
    if appearance:
        return pbr_material(appearance, back)
    return _DOCUMENT_UNLIT if lighting.x3d_lit(geometry) else None


def phong_factors(material_node: Any) -> dict:
    """The block of an X3D Material drawn by X3D's Phong equation (:data:`PHONG_BIT`)

    The colours are the Material's own, not decoded to linear light, and its
    ``ambientIntensity`` and ``shininess`` have words of their own.
    """
    f = read_material_fields(material_node)
    return dict(_DEFAULT_FACTORS, base_color=tuple(f.diffuseColor)[:3],
                emissive=tuple(f.emissiveColor)[:3],
                specular_color=tuple(f.specularColor)[:3],
                phong_ambient=float(f.ambientIntensity), phong_shininess=float(f.shininess),
                flags=PHONG_BIT)


def _absorbing(distance: float) -> float:
    """An attenuation distance as the shader reads it: 0 for no absorption

    glTF's infinite default is held as :data:`NO_ATTENUATION`.
    """
    return 0.0 if distance >= NO_ATTENUATION else distance


def _material_factors(material: Any) -> dict:
    """Uniform-ready factors for a PhysicalMaterial, an UnlitMaterial, a VRML97 Material, or None"""
    material = source_of(material)
    if isinstance(material, PhysicalMaterial):
        m = material
        return dict(
            _DEFAULT_FACTORS,
            base_color=tuple(m.baseColor)[:3], metallic=float(m.metallic),
            roughness=float(m.roughness), emissive=tuple(m.emissiveColor)[:3],
            occlusion=float(m.occlusionStrength), normal_scale=float(m.normalScale),
            emissive_strength=float(m.emissiveStrength), specular=float(m.specular),
            specular_color=tuple(float(value) * float(m.specularStrength)
                                 for value in tuple(m.specularColor)[:3]),
            clearcoat=float(m.clearcoat),
            clearcoat_roughness=float(m.clearcoatRoughness),
            clearcoat_normal_scale=float(m.clearcoatNormalScale),
            sheen_color=tuple(m.sheenColor)[:3], sheen_roughness=float(m.sheenRoughness),
            ior=float(m.ior), thickness=float(m.thickness),
            attenuation_color=tuple(m.attenuationColor)[:3],
            attenuation_distance=_absorbing(float(m.attenuationDistance)),
            flags=((BAKED_LIGHT_BIT if m.bakedLight else 0)
                   | (0 if m.wettable else DRY_BIT)
                   | (VOLUME_SCATTER_BIT if has_volume_scatter(m) else 0)),
            iridescence=float(m.iridescence), iridescence_ior=float(m.iridescenceIor),
            iridescence_thick_min=float(m.iridescenceThicknessMin),
            iridescence_thick_max=float(m.iridescenceThicknessMax),
            anisotropy_strength=float(m.anisotropyStrength),
            anisotropy_rotation=float(m.anisotropyRotation),
            dispersion=float(m.dispersion),
            diffuse_transmission=float(m.diffuseTransmission),
            diffuse_transmission_color=tuple(m.diffuseTransmissionColor)[:3],
            retroreflection=float(m.retroreflection),
            scatter_distance=(float(m.attenuationDistance)
                              if extension_of(m, xite.VolumeMaterialExtension) is not None
                              else 0.0),
            scatter_strength=float(m.scatterStrength),
            scatter_anisotropy=float(m.scatterAnisotropy),
            multiscatter_color=tuple(m.multiscatterColor)[:3],
        )
    if isinstance(material, SpecularGlossinessMaterial):
        return dict(_DEFAULT_FACTORS, base_color=tuple(material.diffuseColor)[:3],
                    metallic=0.0, roughness=float(material.glossiness),
                    emissive=tuple(material.emissiveColor)[:3],
                    occlusion=float(material.occlusionStrength),
                    normal_scale=float(material.normalScale),
                    specular_color=tuple(material.specularColor)[:3],
                    flags=SPECULAR_GLOSSINESS_BIT)
    if isinstance(material, UnlitMaterial):
        # The unlit path draws the base colour; X3D calls it the emissive colour.
        # A document's colours are display values; glTF's are linear light.
        displayed = material is _DOCUMENT_UNLIT or lighting.x3d_lit(material)
        return dict(_DEFAULT_FACTORS, base_color=tuple(material.emissiveColor)[:3],
                    normal_scale=float(material.normalScale), unlit=1,
                    flags=DISPLAYED_BIT if displayed else 0)
    if isinstance(material, AppearanceMaterial):
        if material.x3dLit:
            if not material.material:
                # X3D: an appearance with no material is unlit, white times its texture
                return dict(_DEFAULT_FACTORS, unlit=1, flags=DISPLAYED_BIT)
            if hasattr(material.material, 'diffuseColor'):
                return phong_factors(material.material)
        material = material.material
    f = material_to_pbr(material)      # None / VRML97 Material -> plausible defaults
    return dict(
        _DEFAULT_FACTORS,
        base_color=f['base_color'], metallic=f['metallic'], roughness=f['roughness'],
        emissive=f['emissive'], occlusion=f['occlusion'], normal_scale=f['normal_scale'],
    )


# Optional PBR lobes that can be compiled out of the uber-shader (the USE_* guards
# in pbr.frag). Each costs register/uniform footprint on every draw even behind a
# coherent uniform branch.
PBR_OPTIONAL_FEATURES = ('CLEARCOAT', 'SHEEN', 'TRANSMISSION', 'ALPHA-TEST', 'EXTENSION-LOBES', 'PHONG', 'WATER', 'ZONE-LOOPS', 'ZONE-OWN-PROBES', 'VERTEX-LIT', 'LIGHTMAP')


def pbr_feature_defines(enabled: Optional[Any] = None) -> list:
    """USE_* defines choosing which optional lobes the PBR uber-shader includes.

    ``enabled`` is an iterable of names from PBR_OPTIONAL_FEATURES to keep; ``None``
    keeps them all. The program is compiled with the lobes the application's
    ``shaderFeatures`` names (:func:`shader_features`), once for the whole scene,
    so the scene still binds a single program and never swaps shaders per material.
    """
    keep = set(PBR_OPTIONAL_FEATURES if enabled is None else enabled)
    return ['#define USE_%s %d' % (f.replace('-', '_'), 1 if f in keep else 0)
            for f in PBR_OPTIONAL_FEATURES]


#: The bit of the block's flags word saying the vertex colours are baked light
#: rather than a tint; the fragment shader reads it as ``bakedLightMode``.
BAKED_LIGHT_BIT = 64
#: The bit saying the block is an X3D Material drawn by X3D's Phong equation
#: (:func:`phong_factors`); the fragment shader reads it as ``phongMode``.
PHONG_BIT = 128
#: The bit saying the material scatters light beneath its surface
#: (:mod:`~OpenGLContext.passes.scatter`); the shader reads ``volumeScatterMode``.
VOLUME_SCATTER_BIT = 256
#: The bit saying the block is a SpecularGlossinessMaterial: its roughness word
#: is the glossiness, its specular colour the dielectric reflectance, and the
#: specular-colour map's alpha scales the glossiness; the shader reads
#: ``specGlossMode``.
SPECULAR_GLOSSINESS_BIT = 512
#: The bit saying an unlit block's colours are display values, as an X3D
#: document gives them, rather than linear light; the fragment shader reads
#: it as ``displayedMode``.
DISPLAYED_BIT = 1024
#: The bit saying the scene's ``Weather`` does not wet the material (``PhysicalMaterial.wettable`` false);
#: ``_lit_weather.slang`` reads it.
DRY_BIT = 2048
#: The bit of a device pass's block saying a Phong draw adds a flat fill of
#: a fifth of its ambient term (``_lit_shade.slang``).
FLAT_FILL_BIT = 4096



#: The key a material's packed block is kept under in vrml's cache, with the
#: ``factorVersion`` and the :data:`_repacks` generation it was packed at.
MATERIAL_BLOCK_KEY = 'material-block'

#: Moved by ``invalidate_material_ubo()`` to have every block packed again.
_repacks = 0


def material_repacks() -> int:
    """A count that moves whenever every material block is to be packed again (:func:`invalidate_material_ubo`)"""
    return _repacks


def pack_material_block(material: Any) -> np.ndarray:
    """Pack a material into the std140 MaterialBlock byte layout (float32 array).

    Kept in vrml's cache against the material, its ``factorVersion`` (the
    count every runtime material edit moves) and the generation
    ``invalidate_material_ubo()`` moves: an instanced group repacks its whole
    material table every frame, and a crowd of figures out of one document
    carries a material apiece that nothing is changing. None, the neutral grey
    of a shape with no material, is packed each time.
    """
    if material is None:
        return _pack_material_block(None)
    version = (int(getattr(material, 'factorVersion', 0)), _repacks)
    cached = cache.CACHE.getData(material, MATERIAL_BLOCK_KEY)
    if cached is not None and cached[0] == version:
        return np.asarray(cached[1])
    packed = _pack_material_block(material)
    cache.CACHE.holder(material, (version, packed), MATERIAL_BLOCK_KEY)
    return packed


def _pack_material_block(material: Any) -> np.ndarray:
    d = _material_factors(material)
    buf = np.zeros(MATERIAL_BLOCK_WORDS, dtype=np.float32)
    iv = buf.view(np.int32)
    buf[0:3] = d['base_color']
    buf[3] = d['metallic']
    buf[4:7] = d['emissive']
    buf[7] = d['roughness']
    buf[8:11] = d['specular_color']
    buf[11] = d['occlusion']
    buf[12:15] = d['sheen_color']
    buf[15] = d['normal_scale']
    buf[16:19] = d['attenuation_color']
    buf[19] = d['clearcoat_normal_scale']
    buf[20] = d['emissive_strength']
    buf[21] = d['specular']
    buf[22] = d['clearcoat']
    buf[23] = d['clearcoat_roughness']
    buf[24] = d['sheen_roughness']
    buf[25] = d['ior']
    buf[26] = d['thickness']
    buf[27] = d['attenuation_distance']
    iv[28] = 1 if d['unlit'] else 0
    iv[29] = int(d.get('flags', 0))
    # words 30, 31 are the std140 padding before the 16-byte-aligned mat3 -- reuse
    # them for two per-instance scalars (anisotropy strength + dispersion) for free.
    buf[30] = d.get('anisotropy_strength', 0.0)
    buf[31] = d.get('dispersion', 0.0)
    # X3D's Phong at words 32..33 (of the 32..35 vec4); 34, 35 are unused
    buf[32] = d['phong_ambient']
    buf[33] = d['phong_shininess']
    # retroreflection, scatter strength and anisotropy at 36..38; the
    # multiscatter colour at 40..42
    buf[36] = d['retroreflection']
    buf[37] = d['scatter_strength']
    buf[38] = d['scatter_anisotropy']
    buf[39] = d['scatter_distance']
    buf[40:43] = d['multiscatter_color']
    # iridescence vec4 (factor, ior, thicknessMin, thicknessMax) at words 44..47
    buf[44] = d.get('iridescence', 0.0)
    buf[45] = d.get('iridescence_ior', 1.3)
    buf[46] = d.get('iridescence_thick_min', 100.0)
    buf[47] = d.get('iridescence_thick_max', 400.0)
    # diffuse-transmission vec4 (rgb colour, a factor) at 48..51
    dtc = d.get('diffuse_transmission_color', (1.0, 1.0, 1.0))
    buf[48:51] = dtc
    buf[51] = d.get('diffuse_transmission', 0.0)
    # anisotropy direction (cos, sin) at 52..53 (of the 52..55 vec4)
    import math
    rot = float(d.get('anisotropy_rotation', 0.0))
    buf[52] = math.cos(rot)
    buf[53] = math.sin(rot)
    return buf


def _compile_file(vert_name: str, frag_name: str, validate: bool = True,
                  vertex_defines: Optional[list] = None,
                  geom_name: Optional[str] = None) -> Any:
    # preprocess_shader resolves the shared #includes, which the GLSL compiler
    # rejects unless spliced here first.
    vert = preprocess_shader(vert_name, vertex_defines)
    frag = preprocess_shader(frag_name)
    geometry = preprocess_shader(geom_name) if geom_name else None
    return link_program(vert, frag, validate, geometry_source=geometry)


def _compile_shadow_frag(vert_name: str, frag_name: str, max_shadow_lights: int,
                         cube_array: bool, validate: bool = False,
                         extra_defines: Optional[list] = None,
                         vertex_defines: Optional[list] = None,
                         views: int = 0, strategy: str = 'geometry') -> int:
    """Compile a program whose fragment shader carries the shared shadow include.

    ``views`` compiles it for a shared draw of that many views, reached by
    ``strategy``; see
    :func:`OpenGLContext.passes.shaderpass.link_program`.
    """
    vert = preprocess_shader(vert_name, vertex_defines)
    frag = load_fragment_source(frag_name, max_shadow_lights, cube_array,
                                extra_defines=extra_defines)
    return link_program(vert, frag, validate, views, strategy)


class LitParts(NamedTuple):
    """What the optional parts of the PBR program come to on this driver

    The capability each part gives the program that has it, and the defines that compile
    the parts in. :meth:`PBRShaderProgram._lit_parts` makes one for a set of parts.
    """

    ext_channels: Mapping[str, int]
    planar_reflection_supported: bool
    zone_probes_supported: bool
    layer_samplers_supported: bool
    volume_scatter_supported: bool
    defines: list[str]
    probe_grid_supported: bool = False


@dataclass(eq=False)
class LitVariant:
    """One compiled lit program, with the optional parts it has

    The program for a set of parts is the program ``shaderFeatures`` naming that set
    would compile; the capability flags are what the draws made with it read in place of
    the pass's own (:meth:`PBRShaderProgram.select_variant`).
    """

    features: frozenset[str]
    program: Optional[int]
    ext_channels: Mapping[str, int]
    planar_reflection_supported: bool
    zone_probes_supported: bool
    layer_samplers_supported: bool
    volume_scatter_supported: bool
    #: Whether the program reads a light-probe grid (:mod:`~OpenGLContext.passes.probegridpass`).
    probe_grid_supported: bool = False
    #: Every material map the program samples, with its unit (:attr:`PBRShaderProgram.texture_units`).
    texture_units: tuple[tuple[str, int], ...] = field(init=False)

    def __post_init__(self) -> None:
        self.texture_units = tuple(PBR_UNITS.items()) + tuple(self.ext_channels.items())


#: Parts every program keeps while the driver has them. A program that reads zone probes
#: reads the scene's own probe as a layer of a cube-map array, which is what the pass
#: builds the probe as whenever the program has the part; one without it reads a plain
#: cube map, which the probe is not then.
ALWAYS_COMPILED = frozenset({'zone-probes'})

#: Parts a variant may hold although the base program, compiled with every part that fits, does not.
OPTIONAL_IN_BASE = frozenset({'probe-grid', CUTOUT_DEPTH, VERTEX_LIT})

_UNBUILT: Any = object()


class PBRShaderProgram(ShapeDrawMixin, SceneShaderProgram):
    """Cook-Torrance metallic/roughness program (+ the inherited shadow machinery)."""

    #: Every material map this program samples, with its unit: the core maps,
    #: and the extension maps :attr:`ext_channels` says the driver has units for.
    texture_units: tuple[tuple[str, int], ...] = tuple(PBR_UNITS.items())
    _ext_channels: Mapping[str, int] = MappingProxyType({})
    #: The optional parts compiled in (:data:`SHADER_FEATURES`): None for every one the
    #: driver can run. Read when the program compiles.
    features: Optional[frozenset[str]] = None

    @property
    def ext_channels(self) -> Mapping[str, int]:
        """The extension maps this driver has texture units for, by channel."""
        return self._ext_channels

    @ext_channels.setter
    def ext_channels(self, channels: Mapping[str, int]) -> None:
        self._ext_channels = dict(channels)
        self.texture_units = tuple(PBR_UNITS.items()) + tuple(self._ext_channels.items())

    MATERIAL_UBO_BINDING: int = MATERIAL_UBO_BINDING

    #: Whether the lit program writes linear HDR for bloom to composite
    #: (:meth:`set_hdr_output`). A node drawing display colours through a
    #: program of its own reads it.
    hdr_output: bool = False

    def __init__(self) -> None:
        super().__init__()
        # Per-instance so two programs (or two passes) never share transmission /
        # material-cache state through the class.
        self.transmission_mode = 'off'
        # Set when the program is compiled, from the driver's texture units.
        self.planar_reflection_supported = False
        self._appearance_material = _APPEARANCE_UNSET
        self._appearance_seen: Any = _APPEARANCE_UNSET
        self._appearance_tmode = None
        self.repeatState = None
        self.drawState = None
        #: The programs made for the parts a draw needs, by those parts; None for one
        #: that would not compile.
        self._variants: dict[frozenset[str], Optional[LitVariant]] = {}
        #: Whether the frame being drawn can read the palette of the frame before.
        self._previous_palette = False
        #: Moves whenever a variant is made or refused, which changes the program a set of parts is drawn with.
        self.variants_version = 0
        #: The programs being compiled on another thread, with the parts they hold.
        self._pending: dict[frozenset[str], tuple[Any, LitParts]] = {}

    def release(self) -> None:
        """Delete the programs; the materials' blocks stay with their materials."""
        if self._base is not None:
            self._apply_variant(self._base)     # `program` is the one the base compiled
        for variant in self._variants.values():
            if variant is not None and variant.program:
                try:
                    programs.delete_program(int(variant.program))
                except Exception:
                    log.debug('deleting program %s failed', variant.program, exc_info=True)
        for future, _parts in self._pending.values():
            try:
                programs.delete_program(int(future.result()))
            except Exception:
                log.debug('deleting a program compiled on another thread failed', exc_info=True)
        self._pending.clear()
        self._variants.clear()
        self._base = self._selected = None
        self._appearance_material = _APPEARANCE_UNSET
        self.repeatState = None
        self.drawState = None
        self._impostor = PBRShaderProgram._impostor
        super().release()

    def _lit_parts(self, wanted: Optional[frozenset[str]]) -> LitParts:
        """The capabilities and defines of the lit program holding the parts ``wanted``

        None is every part the driver has units for. Reads the driver's sampler budget,
        so the program's ``texture_budget`` is set first.
        """
        def wants(name: str) -> bool:
            return wanted is None or name in wanted
        budget = self.texture_budget
        # Sampler-budget gate: extension textures (units 16+) only exist on a GPU
        # reporting more than the 16-unit GL 3.3 minimum (llvmpipe reports 16).
        ext_textures = wants('extension-textures') and ext_textures_supported(budget)
        ext_channels = ext_texture_channels(budget) if wants('extension-textures') else {}
        # Reflections of the scene are read from a unit past the joint
        # palette; where the fragment stage stops short of it every
        # mirror reflects the environment probe alone.
        planar = wants('planar-reflection') and budget >= REFLECTION_UNITS_NEEDED
        # A zone's own environment probe is a layer of the cube-map array
        # the scene's probe then lives in, which needs the same GL 4.0 /
        # ARB_texture_cube_map_array support the point-shadow cube arrays
        # do -- and the #extension line that support already enables.
        zone_probes = wants('zone-probes') and bool(self.shadow_cube_array)
        # The texture layers' cube map and 3D texture, and the texture
        # projectors' images, where the fragment stage has samplers left.
        declared = pbr_fragment_samplers(
            ext_textures, planar, bool(self.shadow_cube_array), self.MAX_SHADOW_LIGHTS)
        # The lights listed by cell are every light of the scene, so their
        # sampler is taken before the optional parts'.
        declared += 1 if self.clustered else 0
        layers = wants('texture-layers') and declared + LAYER_SAMPLERS_NEEDED <= budget
        # The volume-scatter buffer's sampler, where one is left after those.
        scatter = (wants('volume-scatter')
                   and declared + (LAYER_SAMPLERS_NEEDED if layers else 0) + 1 <= budget)
        # The light-probe grid's two samplers, where one is left after those and the driver has
        # the units they are bound to.
        probe_grid = (wants('probe-grid')
                      and declared + (LAYER_SAMPLERS_NEEDED if layers else 0) + (1 if scatter else 0) + 2 <= budget
                      and probegridpass.units_available())
        defines = ['#define TEXTURE_LAYER_SAMPLERS %d' % (1 if layers else 0),
                   '#define TEXTURE_PROJECTORS %d' % (1 if layers else 0),
                   '#define PBR_EXT_TEXTURES %d' % (1 if ext_textures else 0),
                   '#define PBR_PLANAR_REFLECTION %d' % (1 if planar else 0),
                   '#define PBR_VOLUME_SCATTER %d' % (1 if scatter else 0),
                   '#define PBR_ZONE_PROBES %d' % (1 if zone_probes else 0),
                   '#define PBR_GBUFFER %d' % (1 if self.gbuffer else 0),
                   '#define PBR_PROBE_GRID %d' % (1 if probe_grid else 0),
                   '#define CLUSTERED_LIGHTS %d' % (1 if self.clustered else 0),
                   '#define SHADOW_READS_EAGER %d' % (1 if self.shadow_reads == 'eager' else 0),
                   '#define PBR_DEBUG_VIEWS %d' % (1 if self.debug_views else 0),
                   '#define SHADOW_SOFT_CODE %d' % (1 if self.soft_shadows else 0),
                   '#define TONE_CURVE %d' % (self.tone_curve,),
                   '#define USE_TEXTURE_LAYERS %d' % (1 if wants('texture-layers') else 0),
                   '#define MAX_ZONE_LAYERS %d' % (MAX_ZONE_LAYERS,)]
        if wanted is not None:
            defines += pbr_feature_defines(
                [lobe for lobe in PBR_OPTIONAL_FEATURES if lobe.lower() in wanted])
            if CUTOUT_DEPTH in wanted:
                defines.append('#define USE_CUTOUT_DEPTH 1')
        return LitParts(ext_channels, planar, zone_probes, layers, scatter, defines, probe_grid)

    @staticmethod
    def _with_scene_parts(wanted: Optional[frozenset[str]]) -> Optional[frozenset[str]]:
        """``wanted`` with the alpha test and the lightmap: a fixed program is made for the whole scene, which may draw a cutout or a lightmapped shape"""
        return None if wanted is None else wanted | {'alpha-test', 'lightmap'}

    @staticmethod
    def _features_of(wanted: Optional[frozenset[str]], parts: LitParts) -> frozenset[str]:
        """The parts of :data:`SHADER_FEATURES` the program compiled for ``wanted`` holds

        ``wanted`` less what the driver has no units for.
        """
        held = {lobe.lower() for lobe in PBR_OPTIONAL_FEATURES
                if (lobe != 'VERTEX-LIT' if wanted is None else lobe.lower() in wanted)}
        if wanted is not None and CUTOUT_DEPTH in wanted:
            held.add(CUTOUT_DEPTH)
        for name, present in (('extension-textures', bool(parts.ext_channels)),
                              ('texture-layers', parts.layer_samplers_supported),
                              ('planar-reflection', parts.planar_reflection_supported),
                              ('zone-probes', parts.zone_probes_supported),
                              ('volume-scatter', parts.volume_scatter_supported),
                              ('probe-grid', parts.probe_grid_supported)):
            if present:
                held.add(name)
        return frozenset(held)

    def _vertex_lit_defines(self, wanted: Optional[frozenset[str]], parts: LitParts) -> list[str]:
        """The defines the vertex stage needs to work out the diffuse light, for a program holding the ``vertex-lit`` part

        The stage reads the lights, the shadow maps and the environment the fragment stage does, so it is
        given what those are compiled with. None for a program without the part.
        """
        if wanted is None or VERTEX_LIT not in wanted:
            return []
        skin = self._defines[1] if self._defines[1] else []
        return [define for define in shadow_defines(self.MAX_SHADOW_LIGHTS, bool(self.shadow_cube_array)) + parts.defines
                if define not in skin and not define.startswith('#define USE_')] + ['#define USE_VERTEX_LIT 1']

    def _current_variant(self, features: frozenset[str]) -> LitVariant:
        """The program and capabilities in this object's attributes, as a variant"""
        return LitVariant(
            features, self.program, self.ext_channels, self.planar_reflection_supported,
            self.zone_probes_supported, self.layer_samplers_supported,
            self.volume_scatter_supported, self.probe_grid_supported)

    #: Whether the lit program writes the G-buffer attachments (``shaders/pbr.frag``,
    #: :mod:`OpenGLContext.passes.gbuffer`). A program is compiled one way or the other.
    gbuffer: bool = False

    #: This frame's projection and the frame before's, without jitter, which the lit pass's motion is made with.
    _motion_projections: Optional[tuple[Any, Any]] = None

    def set_motion_projections(self, current: Any, previous: Any) -> None:
        """Make the programs draw this frame's motion between ``previous`` and ``current``, both unjittered projections."""
        self._motion_projections = (current, previous)

    def set_projection(self, projection: Any, program: int) -> None:
        """The projection, and with the G-buffer the two the motion is made with."""
        super().set_projection(projection, program)
        if self.gbuffer and self._motion_projections is not None:
            current, previous = self._motion_projections
            self._set_matrix_cached('motionProjection', current, program)
            self._set_matrix_cached('previousProjection', previous, program)
            if self.skinning_supported:
                self._set_uniform1i('hasPreviousPalette', 1 if self._previous_palette else 0, program)

    def set_previous_matrices(self, program: int, modelview: Any, row: Optional[int]) -> None:
        """The draw's modelview a frame ago: its row of the run's previous matrices, or ``modelview`` where it has none."""
        if not self.gbuffer:
            return
        records = self._draw_records
        before = getattr(records, 'previous', None)
        matrix = before[row] if before is not None and row is not None else modelview
        self._set_matrix_cached('previousModelViewMatrix', matrix, program)

    def set_record_draws(self, base: Optional[int], program: Optional[int] = None) -> None:
        """Have the draws that follow read their modelview, the one a frame ago and their material from records,
        the first draw of a call reading record ``base``; with ``None`` they read the program's uniforms."""
        target = program if program is not None else (getattr(self, '_active_program', 0) or self.program)
        self._set_uniform1i('recordsEnabled', 0 if base is None else 1, target)
        if base is not None:
            self._set_uniform1i('recordBase', int(base), target)

    def set_instance_motion(self, base: Optional[int], program: Optional[int] = None) -> None:
        """Draw the next instanced group with the modelviews its instances had a frame ago, from instance ``base`` of the
        instance motion buffer; with ``None`` the group is drawn without motion of its own."""
        if not self.gbuffer:
            return
        target = program if program is not None else (getattr(self, '_active_program', 0) or self.program)
        self._set_uniform1i('hasInstanceMotion', 0 if base is None else 1, target)
        if base is not None:
            self._set_uniform1i('instanceMotionBase', int(base), target)

    def set_gbuffer(self, wanted: bool) -> bool:
        """Have the lit programs write the G-buffer, or not, from the next draw; True where that changed them.

        The programs are deleted and compile again on first use.
        """
        wanted = bool(wanted)
        if wanted == self.gbuffer:
            return False
        self.gbuffer = wanted
        if self._compiled:
            self.release()
        self.variants_version += 1
        return True

    #: When the lit programs read a light's shadow map: ``lazy`` where the light reaches the fragment, ``eager`` for every slot before
    #: the light walk. A program is compiled one way or the other; the frame is the same.
    shadow_reads: str = 'lazy'

    def set_shadow_reads(self, order: str) -> bool:
        """Have the lit programs read shadow maps in ``order`` (``lazy`` or ``eager``) from the next draw; True where that changed them.

        The programs are deleted and compile again on first use.
        """
        if order not in ('lazy', 'eager'):
            raise ValueError('a shadow read order is lazy or eager, not %r' % (order,))
        if order == self.shadow_reads:
            return False
        self.shadow_reads = order
        if self._compiled:
            self.release()
        self.variants_version += 1
        return True

    #: Whether the lit programs hold the code of soft shadows: the blocker search and the filter that widens with the penumbra. A program
    #: is compiled one way or the other; a hard shadow is the same frame either way.
    soft_shadows: bool = False

    def set_soft_shadows(self, wanted: bool) -> bool:
        """Have the lit programs hold the code of soft shadows, or not, from the next draw; True where that changed them.

        The programs are deleted and compile again on first use.
        """
        wanted = bool(wanted)
        if wanted == self.soft_shadows:
            return False
        self.soft_shadows = wanted
        if self._compiled:
            self.release()
        self.variants_version += 1
        return True

    #: The tone curve the lit programs are compiled for (:func:`~OpenGLContext.passes.tonemapping.operator_code`), -1 for a program that
    #: reads it from the display block and holds every curve and its inverse.
    tone_curve: int = -1

    def set_tone_curve(self, code: int) -> bool:
        """Have the lit programs hold the one tone curve ``code`` names, or every curve for -1, from the next draw; True where that changed them.

        The programs are deleted and compile again on first use.
        """
        code = int(code)
        if code == self.tone_curve:
            return False
        self.tone_curve = code
        if self._compiled:
            self.release()
        self.variants_version += 1
        return True

    #: Whether the lit programs hold the code of the debug views (``debugView`` of the context). A program is
    #: compiled one way or the other; a frame drawn as the scene is uses the one without.
    debug_views: bool = False

    def set_debug_views(self, wanted: bool) -> bool:
        """Have the lit programs hold the code of the debug views, or not, from the next draw; True where that changed them.

        The programs are deleted and compile again on first use.
        """
        wanted = bool(wanted)
        if wanted == self.debug_views:
            return False
        self.debug_views = wanted
        if self._compiled:
            self.release()
        self.variants_version += 1
        return True

    #: Whether the lit programs read the lights listed by cell
    #: (:mod:`OpenGLContext.passes.lightclusters`) beside the slots. A program is
    #: compiled one way or the other.
    clustered: bool = False

    def set_clustered(self, wanted: bool) -> bool:
        """Have the lit programs read listed lights, or not, from the next draw; True where that changed them.

        The programs are deleted and compile again on first use.
        """
        wanted = bool(wanted)
        if wanted == self.clustered:
            return False
        self.clustered = wanted
        if self._compiled:
            self.release()
        self.variants_version += 1
        return True

    def clusters_supported(self) -> bool:
        """Whether the fragment stage has a sampler for the listed lights beside what every program declares"""
        budget = int(RenderCapabilities.detect().limit('max_texture_units', 16) or 16)
        shadow_lights, cube_array = resolve_shadow_config()
        return pbr_fragment_samplers(False, False, cube_array, shadow_lights) + 1 <= budget

    #: Whether the pass draws each shape with the program holding the parts it needs
    #: (``shaderFeatures`` of ``auto``); :meth:`variant_for` answers the one program
    #: otherwise.
    automatic: bool = False
    #: The program compiled for every part the driver has, which everything but the
    #: opaque draws of an automatic pass is drawn with.
    _base: Optional[LitVariant] = None
    #: The variant whose program and capabilities are in this object's attributes.
    _selected: Optional[LitVariant] = None
    #: The parts of the programs compiled for shared views (:meth:`_shared_parts`), once worked out for this compile.
    _shared: Optional[LitParts] = None
    #: The parts of :data:`SHAPE_PARTS` those programs give up for :data:`FRAME_PARTS`.
    _given_up: frozenset[str] = frozenset()

    @property
    def variant(self) -> Optional[LitVariant]:
        """The variant being drawn with"""
        return self._selected

    @property
    def base_variant(self) -> Optional[LitVariant]:
        """The variant holding every part the driver has: the program draws fall back to"""
        return self._base

    def variant_key(self, needs: frozenset[str]) -> frozenset[str]:
        """The parts of the program a draw needing ``needs`` is drawn with

        ``needs`` and the parts every program keeps (:data:`ALWAYS_COMPILED`), less what
        the driver has no units for, with the extension maps a texture layer's slots are
        read through. The probe grid is asked of the driver by the variant's own parts, since the
        base program, which holds every part that fits, may have no samplers left for it.
        """
        base = self._base
        assert base is not None  # a variant is asked for once the program is compiled
        wanted = (lighting_class(needs) | ALWAYS_COMPILED) & (base.features | OPTIONAL_IN_BASE)
        if 'texture-layers' in wanted:
            wanted |= base.features & {'extension-textures'}
        return frozenset(wanted)

    def variant_for(self, needs: frozenset[str]) -> LitVariant:
        """The lit program holding the parts ``needs`` names, compiled on first use

        The base program where this is not an automatic program, where the parts are all
        of the driver's, where a view-shared draw is selected, or where the program
        would not compile (which is logged once).
        """
        base = self._base
        if base is None:
            raise RuntimeError('variant_for called before the program was compiled')
        if not self.automatic or self.program_set:
            return base
        key = self.variant_key(needs)
        if key == base.features:
            return base
        found = self._variants.get(key, _UNBUILT)
        if found is _UNBUILT:
            found = self._finish_pending(key) if key in self._pending else self._build_variant(key)
        built: Optional[LitVariant] = found
        return built if built is not None else base

    #: Where the programs are compiled when that is not on the render thread: answers the
    #: context's upload thread, or None. The pass sets it.
    compile_thread: Optional[Callable[[], Any]] = None

    def _build_variant(self, key: frozenset[str]) -> Optional[LitVariant]:
        """Compile the lit program holding ``key`` and set it up; None where it fails or is still compiling

        On the upload thread where the context has one, which leaves the program the
        draws fall back to in use until it is made (:meth:`_finish_pending`).
        """
        try:
            parts = self._lit_parts(key)
            arguments = ('pbr.vert', 'pbr.frag', self.MAX_SHADOW_LIGHTS, self.shadow_cube_array)
            options: dict[str, Any] = {'extra_defines': parts.defines,
                                       'vertex_defines': self._defines[1] + self._vertex_lit_defines(key, parts)}
            thread = self.compile_thread() if self.compile_thread is not None else None
            if thread is not None:
                try:
                    self._pending[key] = (thread.submit(
                        lambda: _compile_shadow_frag(*arguments, **options)), parts)
                except RuntimeError:        # a thread already closed: made here
                    thread = None
                else:
                    return None
            program = _compile_shadow_frag(*arguments, **options)
        except Exception as err:
            self._refused(key, err)
            return None
        return self._install(key, program, parts)

    def _finish_pending(self, key: frozenset[str]) -> Optional[LitVariant]:
        """The variant compiling on another thread, once it is made; None until then"""
        future, parts = self._pending[key]
        if not future.done():
            return None
        del self._pending[key]
        try:
            program = future.result()
        except Exception as err:
            self._refused(key, err)
            return None
        return self._install(key, program, parts)

    def _refused(self, key: frozenset[str], err: BaseException) -> None:
        log.error("Failed to compile the PBR program for %s: %s; drawing with the full one",
                  ', '.join(sorted(key)) or 'no optional parts', err)
        self._variants[key] = None
        self.variants_version += 1

    def _install(self, key: frozenset[str], program: int, parts: LitParts) -> LitVariant:
        """Set up a compiled program for drawing: its samplers, blocks and the state it starts from"""
        variant = LitVariant(self._features_of(key, parts), program, parts.ext_channels,
                             parts.planar_reflection_supported, parts.zone_probes_supported,
                             parts.layer_samplers_supported, parts.volume_scatter_supported,
                             parts.probe_grid_supported)
        self._variants[key] = variant
        self.variants_version += 1
        previous = self._selected
        assert previous is not None
        self._apply_variant(variant)
        try:
            self._init_program_set()
        finally:
            self._apply_variant(previous)
        return variant

    def _apply_variant(self, variant: LitVariant) -> None:
        """Put ``variant``'s program and capabilities in this object's attributes"""
        self.program = variant.program
        self.ext_channels = variant.ext_channels
        self.planar_reflection_supported = variant.planar_reflection_supported
        self.zone_probes_supported = variant.zone_probes_supported
        self.layer_samplers_supported = variant.layer_samplers_supported
        self.volume_scatter_supported = variant.volume_scatter_supported
        self.probe_grid_supported = variant.probe_grid_supported
        self._selected = variant

    def select_variant(self, variant: LitVariant) -> Optional[int]:
        """Draw with ``variant``'s program from here on; the program

        Draws held for the program being left are made first. What the next draw
        configures is configured again for the new program: the material it follows
        was bound to the last one.
        """
        if variant is self._selected:
            return self.program
        self.flushDraws()
        self._apply_variant(variant)
        self._bind_program(variant.program)
        self._appearance_material = _APPEARANCE_UNSET
        self._appearance_seen = _APPEARANCE_UNSET
        self.repeatState = None
        self.drawState = None
        return self.program

    def prepare_variants(self, variants: Iterable[LitVariant]) -> None:
        """Give each of ``variants`` the state the base program holds, then bind the base program

        The frame's lights, shadows, environment, fog and the rest are set on the base
        program, which is the one the frame is set up on; a variant that is drawn with
        holds its own copy of each value (:meth:`_copy_uniforms`).
        """
        base = self._base
        assert base is not None
        previous = self._selected
        try:
            for variant in variants:
                if variant is base:
                    continue
                self.flushDraws()
                self._apply_variant(variant)
                self._bind_program(variant.program)
                self._copy_uniforms(base.program, variant.program or 0)
        finally:
            if previous is not None:
                self._apply_variant(previous)
                self._bind_program(previous.program)

    def compile(self) -> bool:
        if self._compiled:
            return self._ok
        try:
            # Bake the driver's shadow-light budget / cube path into pbr.frag.
            self.MAX_SHADOW_LIGHTS, self.shadow_cube_array = resolve_shadow_config()
            # What the application declared (``shaderFeatures``); None is every
            # feature the driver has units for.
            self.texture_budget = int(RenderCapabilities.detect().limit('max_texture_units', 16) or 16)
            fixed = self._with_scene_parts(self.features)
            parts = self._lit_parts(fixed)
            self.ext_channels = parts.ext_channels
            self.planar_reflection_supported = parts.planar_reflection_supported
            self.zone_probes_supported = parts.zone_probes_supported
            self.layer_samplers_supported = parts.layer_samplers_supported
            self.volume_scatter_supported = parts.volume_scatter_supported
            self.probe_grid_supported = parts.probe_grid_supported
            ext_defines = parts.defines
            # Vertex-shader skinning needs a texture unit of its own for the
            # joint palette; a driver whose combined budget does not reach it
            # compiles the skinning out and the deform stays on the CPU.
            self.skinning_supported = palette_supported()
            skin_defines = ['#define PBR_SKINNING %d'
                            % (1 if self.skinning_supported else 0),
                            '#define PBR_GBUFFER %d' % (1 if self.gbuffer else 0),
                            '#define PBR_DRAW_RECORDS %d' % (1 if drawruns.draw_runs_supported() else 0)]
            self._defines = (ext_defines, skin_defines)
            self._shared = None
            # validate=False: PBR + shadow samplers of several targets default to
            # unit 0 at link time; real units are assigned before drawing.
            self.program = _compile_shadow_frag(
                'pbr.vert', 'pbr.frag', self.MAX_SHADOW_LIGHTS, self.shadow_cube_array,
                extra_defines=ext_defines, vertex_defines=skin_defines + self._vertex_lit_defines(fixed, parts))
            # Selection and auxiliary geometry.  Each compiles by itself: one that
            # does not costs its own feature.
            self.unlit_program = self._compile_helper(
                'unlit', lambda: _compile_file('unlit.vert', 'unlit.frag'))
            # vertex_color #includes _shadow_inc, so it takes the same shadow budget
            # the pbr program uses.
            self.vertex_color_program = self._compile_helper(
                'vertex colour', lambda: _compile_shadow_frag(
                    'vertex_color.vert', 'vertex_color.frag',
                    self.MAX_SHADOW_LIGHTS, self.shadow_cube_array,
                    extra_defines=self._light_defines()))
            self.point_program = self._compile_helper(
                'point', lambda: _compile_file('point.vert', 'point.frag'))
            self.line_program = self._compile_helper(
                'line', lambda: _compile_file('line.vert', 'line.frag'))
            self.wide_line_program = self._compile_helper(
                'wide line', lambda: _compile_file('line.vert', 'wide_line.frag', geom_name='wide_line.geom'))
            # Minimal position-only program for shadow depth passes (22+ per frame
            # with several lights); avoids running the full PBR fragment shader
            # just to write depth.
            self.depth_program = _compile_file('shadow_depth.vert', 'shadow_depth.frag',
                                               vertex_defines=skin_defines)

            self._init_program_set()
            programs.use_program(self.depth_program)
            self._init_skinning(self.depth_program)
            self._init_draw_records(self.depth_program)
            programs.use_program(0)
            self._compiled = True
            self._ok = True
            self._base = self._selected = self._current_variant(self._features_of(fixed, parts))
            log.info("PBR shader program compiled successfully")
            return True
        except Exception as err:
            log.error("Failed to compile PBR shader: %s", err)
            self._compiled = True
            self._clear_programs()  # null every handle; leave _ok False
            return False

    def _compile_helper(self, label: str, build: Callable[[], Any]) -> Optional[int]:
        """``build()``'s program, or None where it does not compile, which is logged"""
        try:
            return cast('Optional[int]', build())
        except Exception as err:
            log.error("Failed to compile the %s shader: %s", label, err)
            return None

    def _compile_layered_depth(self) -> Optional[int]:
        """The depth program that writes a copy of each instance to every face of a cube map, in the vertex stage."""
        ext_defines, skin_defines = self._defines
        defines = [define for define in skin_defines if 'PBR_DRAW_RECORDS' not in define]
        defines += ['#define PBR_DRAW_RECORDS 0', '#define SHADOW_LAYERS 1',
                    '#extension GL_ARB_shader_viewport_layer_array : require']
        program = _compile_file('shadow_depth.vert', 'shadow_depth.frag', vertex_defines=defines)
        programs.use_program(program)
        self._init_skinning(program)
        self._set_uniform1i('instancingEnabled', 1, program)
        programs.use_program(0)
        return cast('Optional[int]', program)

    #: Whether this driver has the texture unit the joint palette needs; False
    #: until a program has been compiled against a real context.
    skinning_supported: bool = False

    #: Whether the fragment stage has a sampler for the volume-scatter buffer;
    #: False until a program has been compiled against a real context.
    volume_scatter_supported: bool = False

    #: Whether the fragment stage has samplers for a light-probe grid's coefficients and
    #: visibility records; False until a program has been compiled against a real context.
    probe_grid_supported: bool = False

    #: Whether the fragment stage has samplers for a texture layer's cube map
    #: and 3D texture and for the texture projectors; False until a program
    #: has been compiled against a real context.
    layer_samplers_supported: bool = False

    def layer_units(self) -> LayerUnits:
        """Where the PBR program reads texture layers

        The first 2D layer on the base colour map's unit and three more on
        extension maps' units, which a material drawn with layers does not
        use; the cube map and 3D texture on units of their own where the
        stage has samplers for them.
        """
        return self.slot_units(draw_slots((), self.ext_channels, False, False).layers)

    def slot_unit(self, slot: int) -> int:
        """The texture unit `slot`'s sampler reads (``slotTexture`` in pbr.frag)"""
        if slot == SLOT_LIGHTMAP:
            return PBR_UNITS['lightmap']
        if slot == SLOT_METALLIC_ROUGHNESS:
            return PBR_UNITS['metallicRoughness']
        if slot == SLOT_BRDF:
            return BORROWED_BRDF_UNIT
        for channel, spare in _SPARE_CORE_SLOTS:
            if slot == spare:
                return PBR_UNITS[channel]
        if slot == SLOT_BASE:
            return PBR_UNITS['baseColor']
        return self.ext_channels[LAYER_CHANNELS[slot - 1]]

    def slot_units(self, slots: Sequence[int]) -> LayerUnits:
        """The layer units of a draw whose 2D layers read `slots`"""
        flat = tuple(self.slot_unit(slot) for slot in slots)
        if not self.layer_samplers_supported:
            return LayerUnits(flat, slots=tuple(slots))
        return LayerUnits(flat, LAYER_CUBE_UNIT, LAYER_VOLUME_UNIT, tuple(slots))

    def _draw_slots(self, material: Any) -> DrawSlots:
        """The slots this draw of `material` reads its extra 2D textures through"""
        sampled = [channel for channel, bit in PBR_TEXTURE_BITS.items() if self._sampled & bit]
        phong = (isinstance(material, AppearanceMaterial) and material.x3dLit
                 and hasattr(material.material, 'diffuseColor'))
        specular = phong and 'specularColor' in (getattr(material, 'textures', None) or {})
        return draw_slots(sampled, self.ext_channels, phong, specular)

    def _bind_borrowed(self, material: Any, slots: DrawSlots, mode: Any) -> None:
        """Bind a Phong specular map on its borrowed slot, and point the
        split-sum table's sampler where this draw wants it"""
        borrowing = slots.specular == SLOT_BRDF or SLOT_BRDF in slots.layers
        self._set_uniform1i('brdfLUT', BORROWED_BRDF_UNIT if borrowing else IBL_UNITS['brdf'],
                            self.program)
        if slots.specular is None:
            self._set_uniform1i('phongSpecularSlot', -1, self.program)
            return
        holder = material.textures.get('specularColor')
        tex = holder.cached(mode) if holder is not None else None
        if tex is None or not getattr(tex, 'texture', None):
            self._set_uniform1i('phongSpecularSlot', -1, self.program)
            return
        backend = render_backend.current_gl()
        backend.bind_texture(TextureKind.TEXTURE_2D, tex.texture, self.slot_unit(slots.specular))
        backend.select_texture_unit(0)
        self._set_uniform1i('phongSpecularSlot', slots.specular, self.program)
        # The unit holds a map of this draw's, which the next material's own
        # binds have to put back
        self._boundTextures = None

    def projector_unit(self) -> Optional[int]:
        """The unit the program reads projectors' pictures from; None where it has no sampler"""
        return PROJECTOR_UNIT if self.layer_samplers_supported else None

    def _init_lit_layers(self, program: int) -> None:
        """Point the program's cube map, 3D layer and projector samplers at their units"""
        if self.layer_samplers_supported:
            self.init_layer_samplers(program)
            self._set_uniform1i('projectorImages', PROJECTOR_UNIT, program)
        else:
            self._set_uniform1i('textureLayerCount', 0, program)
        self._set_uniform1i('projectorCount', 0, program)

    #: Whether zones may have environment probes of their own: the scene's
    #: probe is then a cube-map array, and must be built as one. False until a
    #: program has been compiled against a real context.
    zone_probes_supported: bool = False

    #: The fragment and vertex defines the lit program was compiled with, so a
    #: set compiled for several views is compiled the same way.
    _defines: tuple[list, list] = ([], [])

    #: The parts only the shapes that have one draw with, given up in this order where a program for shared views
    #: has too few samplers for :data:`FRAME_PARTS` as well (:meth:`_shared_parts`).
    SHAPE_PARTS: tuple[str, ...] = ('volume-scatter', 'texture-layers')
    #: The parts that light every shape of a frame that has them.
    FRAME_PARTS: tuple[str, ...] = ('probe-grid', 'zone-probes')

    def _shared_parts(self) -> LitParts:
        """The parts of the programs compiled for shared views: every part the driver has where the pass is automatic.

        A shared draw is made with one program for every shape in it, with no variant chosen for each
        (:meth:`variant_for`), so the program holds what any shape or the frame can need. Where the driver's
        samplers do not reach every part, the parts of :data:`SHAPE_PARTS` are given up, in turn, for those of
        :data:`FRAME_PARTS`, which light every shape rather than the few that have one; a shape needing a part
        given up is drawn a view at a time (:meth:`shares_needs`).
        """
        if self._shared is None:
            self._shared, self._given_up = self._lit_parts(None if self.automatic else self.features), frozenset()
            if self.automatic:
                every = frozenset(shaderfeatures.SHADER_FEATURES)
                for count in range(1, len(self.SHAPE_PARTS) + 1):
                    if self._holds_frame_parts(self._shared):
                        break
                    given_up = frozenset(self.SHAPE_PARTS[:count])
                    parts = self._lit_parts(every - given_up)
                    if self._holds_frame_parts(parts):
                        self._shared, self._given_up = parts, given_up
        return self._shared

    def shares_needs(self, needs: frozenset[str]) -> bool:
        """Whether a shape needing the parts ``needs`` is drawn by the programs for shared views as it is by its own"""
        self._shared_parts()
        return not needs & self._given_up

    def _holds_frame_parts(self, parts: LitParts) -> bool:
        """Whether ``parts`` has every part of :data:`FRAME_PARTS` the driver could hold alone"""
        alone = self._lit_parts(frozenset(self.FRAME_PARTS))
        return ((parts.probe_grid_supported or not alone.probe_grid_supported)
                and (parts.zone_probes_supported or not alone.zone_probes_supported))

    def _use_capabilities(self, parts: Any) -> None:
        """Put the capability flags of ``parts``, a :class:`LitParts` or :class:`LitVariant`, in this object's attributes"""
        self.ext_channels = parts.ext_channels
        self.planar_reflection_supported = parts.planar_reflection_supported
        self.zone_probes_supported = parts.zone_probes_supported
        self.layer_samplers_supported = parts.layer_samplers_supported
        self.volume_scatter_supported = parts.volume_scatter_supported
        self.probe_grid_supported = parts.probe_grid_supported

    def select_program_set(self, views: int, strategy: str = 'geometry') -> bool:
        """:meth:`~OpenGLContext.passes.shaderpass.SceneShaderProgram.select_program_set`, with the capabilities of the programs in place.

        A set for shared views has the flags of :meth:`_shared_parts`; 0 views puts back those of the variant selected.
        """
        if self._selected is None:
            return super().select_program_set(views, strategy)
        before = self._shared_parts() if self.program_set else self._selected
        self._use_capabilities(self._shared_parts() if int(views) > 0 else self._selected)
        try:
            chosen = super().select_program_set(views, strategy)
        except BaseException:
            self._use_capabilities(before)
            raise
        if not chosen:
            self._use_capabilities(before)
        return chosen

    def _compile_program_set(self, views: int,
                             strategy: str = 'geometry') -> dict[str, Optional[int]]:
        """The PBR and vertex-colour programs compiled for ``views`` shared views, holding :meth:`_shared_parts`."""
        ext_defines, skin_defines = self._shared_parts().defines, self._defines[1]
        try:
            return {
                'program': _compile_shadow_frag(
                    'pbr.vert', 'pbr.frag', self.MAX_SHADOW_LIGHTS,
                    self.shadow_cube_array, extra_defines=ext_defines,
                    vertex_defines=skin_defines, views=views, strategy=strategy),
                'vertex_color_program': _compile_shadow_frag(
                    'vertex_color.vert', 'vertex_color.frag',
                    self.MAX_SHADOW_LIGHTS, self.shadow_cube_array, views=views,
                    strategy=strategy, extra_defines=self._light_defines()),
            }
        except Exception as err:
            log.error("Failed to compile the PBR programs for %d views: %s", views, err)
            return {}

    def _light_defines(self) -> list[str]:
        """The defines of a lit program that say how it reads the lights"""
        return ['#define CLUSTERED_LIGHTS 1'] if self.clustered else []

    def _init_program_set(self) -> None:
        """Shadow and material samplers, the material block and the skin palette."""
        super()._init_program_set()
        if self.clustered:
            for lit in (self.vertex_color_program, self.program):
                programs.use_program(lit or 0)
                self._set_uniform1i('lightClusters', LIGHT_CLUSTER_UNIT, lit)
        programs.use_program(self.program or 0)
        self._init_pbr_samplers()
        self._init_skinning(self.program)
        programs.use_program(0)

    # Transmission render path for this frame: 'off' | 'full' | 'blend'. Set by
    # the pass before drawing; configure_appearance consults it per shape.
    transmission_mode: str = 'off'

    # Last appearance configured this frame, so repeated shapes of one material
    # (the norm in CAD assemblies -- hundreds of parts, a handful of materials)
    # skip the whole re-box-and-upload. Reset each frame by reset_appearance_cache
    # so per-frame material edits are still picked up.
    _appearance_material: Any = _APPEARANCE_UNSET
    #: The appearance that was configured, whose alpha mode and cutoff are set.
    _appearance_seen: Any = _APPEARANCE_UNSET
    _appearance_tmode: Optional[str] = None

    #: What the last shape drawn this frame left the program set for, as
    #: ``(appearance, signature)`` (:meth:`Shape.repeatsDrawState
    #: <OpenGLContext.scenegraph.shape.Shape.repeatsDrawState>`); None where it
    #: left nothing a following shape may rely on.
    repeatState: Optional[tuple[Any, Any]] = None

    def reset_appearance_cache(self) -> None:
        """Forget the last-configured material (call once per frame/pass)."""
        self._pool_page = None
        self._appearance_material = _APPEARANCE_UNSET
        self.repeatState = None
        self.drawState = None

    def _init_pbr_samplers(self) -> None:
        for channel, unit in PBR_UNITS.items():
            self._set_uniform1i(_PBR_SAMPLER[channel], unit, self.program)
        for channel, unit in IBL_UNITS.items():
            self._set_uniform1i(_IBL_SAMPLER[channel], unit, self.program)
        self._set_uniform1i('transmissionTexture', TransmissionBuffer.UNIT, self.program)
        self._set_uniform1i('phongSpecularSlot', -1, self.program)
        self._set_uniform1i('hasTransmissionBackdrop', 0, self.program)
        self._set_uniform1i('hasTransmissionDepth', 0, self.program)
        if self.planar_reflection_supported:
            self._set_uniform1i('planarReflection', REFLECTION_UNIT, self.program)
            self._set_uniform1i('hasPlanarReflection', 0, self.program)
        # A GLSL uniform starts at zero, which would make every lightmap black;
        # the neutral multiplier has to be uploaded once up front.
        self.set_lightmap_strength(1.0)
        # Likewise the environment's turn, which a zero matrix would read as a collapse of every direction.
        self.set_environment_turn(np.identity(4, dtype='f'))
        # Extension-texture samplers exist only when the budget admitted them
        # (PBR_EXT_TEXTURES).
        for channel, unit in getattr(self, 'ext_channels', {}).items():
            self._set_uniform1i(_PBR_EXT_SAMPLER[channel], unit, self.program)
        self._set_uniform1i('materialTextures', 0, self.program)
        self._set_uniform1i('scatterPass', 0, self.program)
        self._set_uniform1i('fogDepths', FOG_DEPTH_UNIT, self.program)
        self._set_uniform1i('hasFogDepths', 0, self.program)
        # A program that has the records' part reads them from a unit of their own; its buffer sampler left at unit 0
        # would share it with a 2D one, which a draw refuses.
        self._init_draw_records(self.program)
        if self.gbuffer:
            # A buffer sampler left at unit 0 would share it with the lightmap's 2D one, which a draw refuses.
            self._set_uniform1i('instanceBefore', INSTANCE_MOTION_UNIT, self.program)
            self._set_uniform1i('hasInstanceMotion', 0, self.program)
            self._set_uniform1i('instanceMotionBase', 0, self.program)
        if self.volume_scatter_supported:
            self._set_uniform1i('scatterBuffer', SCATTER_UNIT, self.program)
            self._set_uniform1i('hasScatterBuffer', 0, self.program)
            samples, least = scatter_samples()
            loc = self._get_location('scatterSamples[0]', self.program)
            if loc != -1:
                _VEC3(loc, samples)
            self._set_uniform1f('scatterMinRadius', least, self.program)
        if self.probe_grid_supported:
            self._set_uniform1i('probeGridSH', probegridpass.PROBE_GRID_UNITS[0], self.program)
            self._set_uniform1i('probeGridVisibility', probegridpass.PROBE_GRID_UNITS[1], self.program)
            self._set_uniform1i('hasProbeGrid', 0, self.program)

    def set_fog_depths(self, owner: Any, depths: Optional[np.ndarray]) -> None:
        """Fog the next draw by `owner`'s per-vertex FogCoordinate `depths`, or by distance

        `depths` None fogs by distance, as every geometry without a
        FogCoordinate is.
        """
        found = depths is not None and bind_depths(owner, depths)
        self._set_uniform1i('hasFogDepths', 1 if found else 0, self.program)

    def set_scatter_pass(self, drawing: bool) -> None:
        """Whether the next draws fill the volume-scatter buffer rather than the frame"""
        self._set_uniform1i('scatterPass', 1 if drawing else 0, self.program)

    def bind_scatter_buffer(self, buffer: Optional[ScatterBuffer]) -> None:
        """Have scattering materials read `buffer`, or nothing where it is None"""
        if not self.volume_scatter_supported:
            return
        if buffer is not None:
            buffer.bind()
        self._set_uniform1i('hasScatterBuffer', 1 if buffer is not None else 0, self.program)

    # -- per-material uniform block (UBO) ----------------------------------
    def _upload_material_ubo(self, material: Any, buf: Optional[BufferObject] = None) -> BufferObject:
        """Fill ``buf``, or a new buffer, with ``material``'s block; the buffer filled."""
        data = pack_material_block(material)
        if buf is None:
            return resources.create_buffer(BufferUsage.UNIFORM, data=data)
        buf.replace(data)
        return buf

    def _material_ubo(self, material: Any) -> BufferObject:
        """The GL buffer holding ``material``'s factor block in this context.

        Built on first use and shared by every program in the context. A live
        edit (KHR_animation_pointer driving a material factor, a route into a
        VRML97 Material) moves ``material.factorVersion``, and the block is
        packed again into the buffer the material already has; an edit that
        does not needs :meth:`invalidate_material_ubo`.
        """
        owner = _NO_MATERIAL if material is None else material
        entries = _MATERIAL_BLOCKS.entries(owner)
        if entries is None:
            raise TypeError('%r cannot hold a material block' % (material,))
        version = (_repacks, int(getattr(material, 'factorVersion', 0)))
        entry = entries.get('block')
        if entry is None or entry[1] != version:
            buf = self._upload_material_ubo(material, entry[0] if entry is not None else None)
            entries['block'] = (buf, version)
            return buf
        found: BufferObject = entry[0]
        return found

    def invalidate_material_ubo(self, material: Any = None) -> None:
        """Have ``material``'s block packed again at its next draw; every block's where None"""
        global _repacks
        shapestate.touched()
        if material is None:
            _repacks += 1
            return
        materialpool.stale(material)
        held = cache.CACHE.getHolder(material, MATERIAL_BLOCK_KEY)
        if held is not None:
            held.data = None
        for entries in _MATERIAL_BLOCKS.in_every_context(material):
            if 'block' in entries:
                entries['block'] = (entries['block'][0], None)

    def material_slot(self, material: Any) -> materialpool.Slot:
        """The record of ``material``'s factor block in the current context's pool

        Written again where the material has been edited (``factorVersion``) or its
        blocks invalidated (:meth:`invalidate_material_ubo`); the page is uploaded
        when a draw next uses it.
        """
        owner = _NO_MATERIAL if material is None else material
        version = (_repacks, int(getattr(material, 'factorVersion', 0)))
        return materialpool.slot_of(owner, version, lambda: pack_material_block(material))

    #: The page of the pool bound at the material binding, or None where something else may be bound there.
    _pool_page: Optional[materialpool.Page] = None

    def use_material_slot(self, slot: materialpool.Slot) -> None:
        """Have the draws that follow read ``slot``'s record: bind its page where it is not bound, and set ``materialIndex`` to its index"""
        page = slot.page
        if page is not self._pool_page:
            page.bind(self.MATERIAL_UBO_BINDING)
            self._pool_page = page
        else:
            page.upload()
        self._set_uniform1i('materialIndex', slot.index, self.program)

    def use_material_buffer(self, buffer: BufferObject) -> None:
        """Have the draws that follow read ``buffer``, a block of one material, as record 0"""
        buffer.bind_base(self.MATERIAL_UBO_BINDING)
        self._pool_page = None
        self._set_uniform1i('materialIndex', 0, self.program)

    def bind_material_block(self, material: Any, mode: Any = None) -> None:
        """Bind ``material``'s factor block for the shapes that follow."""
        self.flushDraws()
        if self.program is None:
            return
        if materialpool.pooled_now(mode):
            self.use_material_slot(self.material_slot(material))
        else:
            self.use_material_buffer(self._material_ubo(material))

    def bind_transmission_backdrop(self, buffer: TransmissionBuffer) -> None:
        """Make the captured opaque backdrop available to the transmission path

        Where the buffer holds the back faces of this frame's glass
        (:attr:`TransmissionBuffer.measured`), each glass draw that leaves the
        lightmap's sampler free reads them through it (:meth:`_point_transmission_depth`).
        """
        buffer.bind()
        self._set_uniform1i('hasTransmissionBackdrop', 1, self.program)
        self._set_uniform1f('transmissionMaxLod', buffer.max_lod, self.program)
        self._transmission_depth = bool(buffer.measured and buffer.depth is not None)

    def set_planar_reflection(self, lookup: Any = None, program: Any = None) -> None:
        """Have the next draws read a mirror's reflection, or none.

        ``lookup`` is a :class:`~OpenGLContext.passes.reflectionplanner.Lookup`:
        the matrix a fragment's world position is projected through, the
        tile it lands in, the mirror's normal, and how the reflection is
        applied. None reads no reflection, which is every shape that is not
        a mirror.
        """
        self.flushDraws()
        if not self.planar_reflection_supported:
            return
        target = program if program is not None else self.program
        if lookup is None:
            self._set_uniform1i('hasPlanarReflection', 0, target)
            return
        self._set_uniform1i('hasPlanarReflection', 1, target)
        loc = self._get_location('planarMatrix', target)
        if loc != -1:
            _MAT4(loc, np.asarray(lookup.matrix, 'f').reshape(4, 4))
        self._set_uniform4f('planarTile', lookup.transform, target)
        self._set_uniform4f('planarBounds', lookup.bounds, target)
        self._set_uniform3f('planarNormal', lookup.normal, target)
        self._set_uniform1f('planarDistortion', lookup.distortion, target)
        self._set_uniform1i('planarReplace', 1 if lookup.replace else 0, target)
        self._set_uniform1f('planarReflectance', float(lookup.reflectance), target)

    def set_planar_levels(self, levels: float) -> None:
        """How many blurred mip levels of the reflection atlas a rough mirror may read."""
        if self.planar_reflection_supported:
            self._set_uniform1f('planarLevels', float(levels), self.program)

    def set_mirror_probe(self, lookup: Any = None, levels: float = 0.0, program: Any = None) -> None:
        """Have the next draws read a mirror's probe, or none.

        ``lookup`` is a :class:`~OpenGLContext.passes.mirrorprobe.ProbeLookup`: where the probe was
        captured from, the box about it and the share of the light the mirror reflects. ``levels`` is
        the blurred mip levels of the picture on the reflection unit a rough mirror may read; the
        picture is put there by :class:`~OpenGLContext.passes.mirrorprobetextures.MirrorProbePictures`.
        None reads no probe, which is every shape that is not a probed mirror.
        """
        if not self.planar_reflection_supported:
            return
        target = program if program is not None else self.program
        if lookup is None:
            self._set_uniform1i('hasMirrorProbe', 0, target)
            return
        self._set_uniform1i('hasMirrorProbe', 1, target)
        self._set_uniform3f('mirrorProbeCentre', lookup.centre, target)
        self._set_uniform3f('mirrorProbeExtent', lookup.extent, target)
        self._set_uniform1f('mirrorProbeReflectance', lookup.reflectance, target)
        self._set_uniform1f('mirrorProbeLevels', float(levels), target)

    def clear_transmission_backdrop(self) -> None:
        """Stop the draws reading the backdrop and the back faces, and point the lightmap's sampler at its own unit"""
        self._set_uniform1i('hasTransmissionBackdrop', 0, self.program)
        if self._transmission_depth:
            self._transmission_depth = False
            self._set_uniform1i('hasTransmissionDepth', 0, self.program)
            self._set_uniform1i('lightmapTexture', PBR_UNITS['lightmap'], self.program)

    #: Whether the glass draws read the back faces' depth (:meth:`bind_transmission_backdrop`).
    _transmission_depth: bool = False

    def _point_transmission_depth(self, layered: bool) -> None:
        """Have the next glass draw read the back faces through the lightmap's sampler, where it is free

        A draw it is not free for (:func:`transmission_depth_slot_free`) reads its
        lightmap there and is drawn with its declared thickness.
        """
        if not self._transmission_depth:
            return
        free = transmission_depth_slot_free(self._sampled, self._slots, layered)
        self._set_uniform1i('hasTransmissionDepth', 1 if free else 0, self.program)
        self._set_uniform1i('lightmapTexture', TransmissionBuffer.DEPTH_UNIT if free else PBR_UNITS['lightmap'],
                            self.program)

    def set_lightmap_strength(self, strength: float = 1.0) -> None:
        """Scale the baked irradiance a lightmap contributes (1.0 = as authored).

        A loose uniform rather than a UBO field, so an instanced draw shares one
        value across the batch; lightmapped geometry is per-surface unique and
        does not instance.
        """
        self._set_uniform1f('lightmapStrength', float(strength), self.program)

    def set_light_grid(self, ambient: Any = None, directional: Any = None,
                       direction: Any = None, program: Any = None) -> None:
        """Light the next draw from a baked grid, or from none.

        Called with nothing, the next draw takes no grid light -- which is what
        a scene with no grid, and every draw of a surface that carries its own
        lightmap, wants.  Otherwise the three are the light at this object's
        own position: the pass has already done the lookup, so the shader is
        handed an answer rather than a grid to search.

        A loose uniform rather than a UBO field, because it belongs to the
        object rather than to the material -- two pickups of one kind are lit
        differently by standing in different places.

        See :class:`OpenGLContext.scenegraph.lightgrid.LightGrid`.
        """
        self.flushDraws()
        target = program if program is not None else self.program
        if ambient is None:
            self._set_uniform1i('hasLightGrid', 0, target)
            return
        self._set_uniform1i('hasLightGrid', 1, target)
        self._set_uniform3f('lightGridAmbient', ambient, target)
        self._set_uniform3f('lightGridDirectional', directional, target)
        self._set_uniform3f('lightGridDirection', direction, target)

    def set_probe_grid(self, frame: Optional[probegridpass.GridFrame] = None, program: Any = None) -> None:
        """Light the frame's draws from a probe grid, or from none.

        ``frame`` is what :func:`~OpenGLContext.passes.probegridpass.frame_grid` made of the frame's
        :class:`~OpenGLContext.scenegraph.lightprobegrid.LightProbeGrid`; its textures are on their units
        (:class:`~OpenGLContext.passes.probegridpass.ProbeGridTextures`). None leaves every draw to the
        environment. The values are set through the uniform cache, so a variant of the lit program
        takes them from the program the frame is set up on.
        """
        self.flushDraws()
        target = program if program is not None else self.program
        if frame is None:
            self._set_uniform1i('hasProbeGrid', 0, target)
            return
        self._set_uniform1i('hasProbeGrid', 1, target)
        self._set_uniform1i('probeGridHasVisibility', int(frame.visibility), target)
        self._set_uniform1i('probeGridTetrahedral', int(frame.tetrahedral), target)
        self._set_uniform3f('probeGridCounts', frame.counts, target)
        self._set_uniform3f('probeGridMinimum', frame.minimum, target)
        self._set_uniform3f('probeGridSpacing', frame.spacing, target)
        self._set_uniform3f('probeGridBoxMinimum', frame.box_minimum, target)
        self._set_uniform3f('probeGridBoxMaximum', frame.box_maximum, target)
        self._set_uniform1f('probeGridFade', frame.fade, target)
        self._set_uniform1f('probeGridBias', frame.bias, target)
        self._set_uniform1f('probeGridIntensity', frame.intensity, target)

    def set_zones(self, pack: Optional[ZonePack] = None, program: Any = None) -> None:
        """Hand the next draw the zones reaching it, or none.

        ``pack`` is what :func:`~OpenGLContext.passes.zonelayers.environment_layers`
        worked out for the object. Loose uniforms rather than a block, for the
        reason the light grid's are: they belong to the object, and the pass
        uploads them only when the object's zones differ from the last draw's.
        """
        self.flushDraws()
        target = program if program is not None else self.program
        if pack is None or pack.count == 0:
            self._set_uniform1i('zoneLayers', 0, target)
            return
        loc = self._get_location('zoneKind', target)
        if loc != -1:
            _INT(loc, pack.kinds)
        loc = self._get_location('zoneToLocal', target)
        if loc != -1:
            # Row-vector, as the engine's matrices are, which GL reads as the
            # column-vector matrix the shader multiplies by.
            _MAT4(loc, pack.to_local)
        loc = self._get_location('zoneShape', target)
        if loc != -1:
            _VEC4(loc, pack.shape)
        loc = self._get_location('zoneLight', target)
        if loc != -1:
            _VEC4(loc, pack.light)
        loc = self._get_location('zoneVolume', target)
        if loc != -1:
            _INT(loc, pack.volumes if pack.volumes is not None else np.zeros_like(pack.kinds))
        loc = self._get_location('zoneCapture', target)
        if loc != -1:
            _VEC4(loc, pack.captures if pack.captures is not None else np.zeros_like(pack.light))
        self._set_uniform1i('zoneLayers', pack.count, target)

    def set_vertex_color(self, enabled: bool) -> None:
        """Enable/disable per-vertex color (glTF COLOR_0) modulation of baseColor.

        Only the lit program has the switch: a draw made with another program bound
        (selection's unlit one) leaves it alone.
        """
        if self._active_program not in (None, self.program):
            return
        self._set_uniform1i('hasVertexColor', 1 if enabled else 0, self.program)

    def holdsPlainMeshState(self, has_colors: bool) -> bool:
        """Whether the program already holds what an unskinned mesh without fog depths is drawn in

        Skinning off, the vertex colour switch `has_colors` and no fog depths, which
        :meth:`set_skinning`, :meth:`set_vertex_color` and :meth:`set_fog_depths` would set
        and leave unchanged.
        """
        if not self.skinning_supported or self._active_program not in (None, self.program):
            return False
        held = self._uniform_value_cache.get(self.program)
        return (held is not None and held.get('skinningEnabled', _NOT_SET) == 0
                and held.get('hasVertexColor', _NOT_SET) == (1 if has_colors else 0)
                and held.get('hasFogDepths', _NOT_SET) == 0)

    #: What :meth:`set_impostor` last set, and on which program.
    _impostor: tuple[Optional[int], int, bool] = (None, 0, True)

    def set_impostor(self, views: int, hemi: bool = True) -> None:
        """Draw this material's geometry as an octahedral impostor, or not.

        ``views`` is how many baked views a side its base colour holds, and 0 --
        every ordinary material -- turns the whole thing off. The vertex shader
        does the rest: it turns the quad to the viewer and moves its texture
        coordinate into the tile for the direction it is being seen from.
        Called for every shape drawn, so a run of shapes asking what the
        program already has costs one comparison.
        """
        state = (self.program, int(views), bool(hemi))
        if state == self._impostor:
            return
        self._set_uniform1i('impostorGrid', state[1], self.program)
        self._set_uniform1i('impostorHemi', 1 if state[2] else 0, self.program)
        self._impostor = state

    #: What :meth:`set_texgen` last set, and on which program.
    _texgen: tuple[Optional[int], int, tuple[float, ...]] = (None, 0, ())

    def set_texgen(self, generator: Optional[TexGen], modelview: Any = None) -> None:
        """Make the first texture coordinate set with `generator`, or read it from the arrays

        X3D's TextureCoordinateGenerator, as :mod:`OpenGLContext.scenegraph.texgen`
        numbers its modes; None reads ``aTexCoord``. `modelview` is the
        draw's, which places the camera in the shape's own space for the
        local modes; an instanced draw leaves it None. Called for every shape
        drawn, since the uniform outlives the draw that set it.
        """
        if generator is None:
            state: tuple[Optional[int], int, tuple[float, ...]] = (self.program, 0, ())
        else:
            state = (self.program, generator.mode, generator.parameters)
            if modelview is not None:
                # Row vectors: the eye at the origin, taken back through the model-view
                eye = np.linalg.inv(np.asarray(modelview, dtype=np.float64))[3, :3]
                self._set_uniform3f('texGenLocalEye',
                                    (float(eye[0]), float(eye[1]), float(eye[2])), self.program)
        if state == self._texgen:
            return
        self._set_uniform1i('texGenMode', state[1], self.program)
        if state[2]:
            loc = self._get_location('texGenParameter', self.program)
            if loc != -1:
                _FLOAT(loc, state[2])
        self._texgen = state

    # -- skinning ----------------------------------------------------------
    def _init_draw_records(self, program: Any) -> None:
        """Point a program's draw records sampler at its unit and have it read its matrices from uniforms, once at compile time"""
        self._set_uniform1i('drawRecords', DRAW_RECORD_UNIT, program)
        self._set_uniform1i('recordsEnabled', 0, program)
        self._set_uniform1i('recordBase', 0, program)

    def _init_skinning(self, program: Any) -> None:
        """Point a program's palette sampler at its unit, once at compile time."""
        if not self.skinning_supported or not program:
            return
        self._set_uniform1i('jointPalette', SKIN_PALETTE_UNIT, program)
        self._set_uniform1i('previousJointPalette', PREVIOUS_PALETTE_UNIT, program)
        self._set_uniform1i('hasPreviousPalette', 0, program)
        self._set_uniform1i('skinningEnabled', 0, program)
        self._set_uniform1i('skinningInstanced', 0, program)

    def set_previous_palette(self, present: bool) -> None:
        """Say whether the palette of the frame before is readable; each program is told as the frame sets its projection."""
        if not self.skinning_supported or not self.gbuffer:
            return
        self._previous_palette = present

    def set_skinning(self, base: Optional[int], program: Any = None,
                     instanced: bool = False) -> None:
        """Skin the next draw from ``base`` in the joint palette, or not at all.

        ``None`` turns skinning off for the draws that follow, which is what
        every unskinned shape in the scene wants; the uniform is a branch the
        whole draw takes together, so an unskinned mesh pays nothing for the
        skinned one beside it.
        """
        if not self.skinning_supported:
            return
        target = program if program is not None else (
            getattr(self, '_active_program', 0) or self.program)
        if base is None:
            self._set_uniform1i('skinningEnabled', 0, target)
            return
        self._set_uniform1i('skinningInstanced', 1 if instanced else 0, target)
        if not instanced:
            self._set_uniform1i('jointBase', int(base), target)
        self._set_uniform1i('skinningEnabled', 1, target)

    # -- water ------------------------------------------------------------
    def set_wave(self, style: Any, when: float = 0.0,
                 program: Any = None, spacing: float = 0.0) -> None:
        """Move the next draw as ``style`` says, or not at all.

        ``None`` turns the wave off for the draws that follow, which is what
        every other shape in the scene wants; the uniform is a branch the whole
        draw takes together, so a hillside pays nothing for the lake beside it.

        ``spacing`` is the metres between the mesh's vertices, which the swell is
        drawn to the limit of (``PBRMesh.wave_spacing``).

        The mesh is uploaded once and only these uniforms change, which is what
        makes a moving surface cost nothing per frame -- the same arrangement
        skinning uses for a pose.
        """
        target = program if program is not None else (
            getattr(self, '_active_program', 0) or self.program)
        if style is None:
            self._set_uniform1i('waveEnabled', 0, target)
            return
        self._set_uniform1f('waveAmplitude', float(style.amplitude), target)
        self._set_uniform1f('waveLength', float(style.wavelength), target)
        self._set_uniform1f('waveSpeed', float(style.speed), target)
        self._set_uniform1f('waveSteepness', float(style.steepness), target)
        self._set_uniform1f('waveRippleScale', float(style.ripple), target)
        self._set_uniform2f('waveFlow', (float(style.flow[0]),
                                         float(style.flow[1])), target)
        self._set_uniform1f('waveTime', float(when), target)
        self._set_uniform1f('waveSpread', float(style.spread), target)
        self._set_uniform1f('waveCrest', float(style.crest), target)
        self._set_uniform1f('waveSeed', float(style.seed), target)
        self._set_uniform1f('waveWind', float(style.wind), target)
        self._set_uniform1f('waveSpacing', float(spacing), target)
        self._set_uniform1i('waveEnabled', 1, target)

    # -- material / appearance --------------------------------------------
    def set_alpha(self, alpha: float, alpha_mode: int, cutoff: float = 0.5) -> None:
        """Opacity, alpha mode and cutoff: the appearance's, set per draw"""
        self._set_uniform1f('alphaValue', float(alpha), self.program)
        self._set_uniform1i('alphaMode', int(alpha_mode), self.program)
        self._set_uniform1f('alphaCutoff', float(cutoff), self.program)
        self._alpha = (float(alpha), float(cutoff))

    #: The opacity and cutoff :meth:`set_alpha` last set.
    _alpha: tuple[float, float] = (1.0, 0.5)

    def bind_coverage(self, texture: int) -> None:
        """Draw the next shapes through `texture`, white with the coverage of
        text in its alpha, as their only map, blended

        The material's own maps are put back when the next shape is set up.
        """
        backend = render_backend.current_gl()
        backend.bind_texture(TextureKind.TEXTURE_2D, texture, PBR_UNITS['baseColor'])
        backend.select_texture_unit(0)
        self._set_uniform1i('materialTextures', PBR_TEXTURE_BITS['baseColor'], self.program)
        alpha, cutoff = self._alpha
        self.set_alpha(alpha, _ALPHA_MODES['BLEND'], cutoff)
        self._boundTextures = None
        self.reset_appearance_cache()

    def release_coverage(self) -> None:
        """Have the next shape set its material and maps up again"""
        self._boundTextures = None
        self.reset_appearance_cache()

    def bind_pbr_textures(self, material: Any, mode: Any) -> None:
        """Put ``material``'s images on the texture units the shaders read.

        Skipped outright when the units already hold this material's images.
        The render set is sorted by texture, so a level's shapes arrive in runs
        sharing one material; without the memo each channel of each of them
        costs an active-texture, a bind and a uniform whether or not anything
        changed -- a couple of dozen GL calls a draw, hundreds of draws a frame.

        The memo is cleared whenever a program is bound, because the overlay and
        the depth maps bind these units for themselves and what they left is not
        this pass's to assume.
        """
        self.flushDraws()
        if not self.program:
            # Nothing compiled to read these units, so there is nothing to put
            # on them. The uniform setters already return on a null program;
            # this is the same rule for the binds and the active-unit reset,
            # which are GL calls whether or not a texture was found for a
            # channel.
            return
        bound = (id(material), self.program)
        if self._boundTextures == bound:
            return
        self._boundTextures = bound
        # Sampler -> texture-unit assignments are constant; they are set once at
        # compile time (see _init_pbr_samplers in compile), so don't re-set them
        # per draw.
        textures = getattr(material, 'textures', {}) or {}
        # Every map is found before any is bound: the first draw of a map
        # uploads it, and an upload binds the new texture on the active unit,
        # which would be the unit of the map bound before it.
        found = []
        for channel, unit in self.texture_units:
            holder = textures.get(channel)
            if is_layered(holder):
                # A stage chain, bound by set_texture_layers
                continue
            tex = holder.cached(mode) if holder is not None else None
            if tex is not None and getattr(tex, 'texture', None):
                found.append((channel, unit, tex.texture))
        # A shared map takes its host's unit where the material leaves it free.
        hosts = {channel for channel, _unit, _texture in found}
        for guest, host in PBR_SHARED_CHANNELS.items():
            holder = textures.get(guest)
            shared = self.ext_channels.get(host)
            if holder is None or shared is None or host in hosts or is_layered(holder):
                continue
            tex = holder.cached(mode)
            if tex is not None and getattr(tex, 'texture', None):
                found.append((guest, shared, tex.texture))
                hosts.add(host)
        # Which maps are sampled is one uniform, a bit per map, rather than a
        # uniform per map: a draw of a new material sets one value.
        sampled = 0
        backend = render_backend.current_gl()
        bind = backend.bind_texture
        for channel, unit, texture in found:
            bind(TextureKind.TEXTURE_2D, texture, unit)
            sampled |= PBR_TEXTURE_BITS[channel]
        if sampled & PBR_TEXTURE_BITS['lightmap'] and getattr(textures.get('lightmap'), 'directional', False):
            sampled |= LIGHTMAP_DIRECTIONAL_BIT
        self._sampled = sampled
        self._set_uniform1i('materialTextures', sampled, self.program)
        backend.select_texture_unit(0)

    #: The ``materialTextures`` bits :meth:`bind_pbr_textures` last set.
    _sampled: int = 0
    #: The slots :meth:`configure_appearance` last gave a draw's extra textures.
    _slots: DrawSlots = DrawSlots(None, (SLOT_BASE,))

    @staticmethod
    def layerBits() -> int:
        """The ``materialTextures`` bits of the maps whose units texture layers use"""
        found = PBR_TEXTURE_BITS['baseColor']
        for channel in LAYER_CHANNELS:
            found |= PBR_TEXTURE_BITS[channel]
        return found

    def set_texture_mapping(self, mapping: TextureMapping) -> None:
        """Each material channel's texture coordinates and transform, for the next draw"""
        self._set_uniform('channelCodes', mapping.codes, self.program, self.setters.int)
        self._set_uniform('uvTransformRows', mapping.rows, self.program,
                          self.setters.vec4)

    def configure_appearance(self, appearance: Any, mode: Any, geometry: Any = None,
                             back: bool = False) -> None:
        """Configure PBR material + textures from a Shape's appearance.

        Routes both PhysicalMaterial (directly) and a VRML97 appearance -- its
        Material up-converted, its texture as the base colour map -- through
        this single PBR program; :func:`pbr_material` says which. ``geometry``
        is what is drawn with it, whose coordinate sets the appearance's
        mapping labels name. ``back`` configures the back faces' material
        (:func:`~OpenGLContext.scenegraph.physicalmaterial.side_material`).
        A shape with no appearance is drawn unlit white under X3D's lighting
        rules (:mod:`OpenGLContext.lighting`), and in the engine's lit neutral
        grey under its own.
        """
        material = drawn_material(appearance, geometry, back)
        # The coordinates depend on the geometry as well as the appearance, so
        # they are set before the same-material early-out, as are the texture
        # layers, which are bound after the material's maps share their units.
        self.set_texture_mapping(texture_mapping(appearance, geometry, back))
        layers = texture_layers(appearance, geometry, back)
        # An octahedral impostor is a property of the material rather than of
        # the draw, so it is set here beside the rest of it. Before the
        # same-material early-out: the previous shape may have been an ordinary
        # one, and a stale `impostorGrid` would billboard it.
        self.set_impostor(int(getattr(material, 'octahedralViews', 0) or 0),
                          bool(getattr(material, 'octahedralHemi', True)))
        # Same material as the previous shape this frame -> its uniforms and bound
        # textures are already live; skip the re-box entirely. Identity compare is
        # safe within a frame (materials aren't mutated mid-frame) and the cache is
        # cleared each frame, so per-frame edits still take effect.
        if (material is self._appearance_material
                and appearance is self._appearance_seen
                and self.transmission_mode == self._appearance_tmode):
            self.set_texture_layers(layers, mode, geometry,
                                    units=self.slot_units(self._slots.layers))
            return
        self._appearance_material = material
        self._appearance_seen = appearance
        self._appearance_tmode = self.transmission_mode
        # Static factors (base color, metallic/roughness, KHR extensions, volume)
        # come from the material's cached UBO -- one bind, no per-shape re-box.
        self.bind_material_block(material, mode)
        alpha_mode, cutoff = appearance_alpha(appearance)
        code = _ALPHA_MODES[alpha_mode]
        alpha = 1.0 - float(getattr(material, 'transparency', 0.0) or 0.0)
        if isinstance(source_of(material), ChannelMaterial):
            tf = float(getattr(material, 'transmission', 0.0) or 0.0)
            if tf > 0.0 and self.transmission_mode == 'blend':
                # Cheap fallback: no backdrop refraction -- approximate the glass
                # as an alpha-blended surface with opacity (1 - transmission). Keep
                # a small floor so fully-transmissive glass still shows highlights.
                alpha, code, tf = max(1.0 - tf, GLASS_MIN_OPACITY), 2, 0.0
            elif self.transmission_mode != 'full':
                tf = 0.0                        # off, or not a transmissive frame
            self.set_alpha(alpha, code, cutoff)
            self.set_transmission(tf)
            self.set_lightmap_strength(lightmap_strength(material))
            # anisotropy / dispersion / diffuse-transmission are per-instance UBO
            # fields (see pack_material_block), so they need no loose-uniform set.
        else:
            self.set_alpha(alpha, code, cutoff)
            self.set_transmission(0.0)
        self.bind_pbr_textures(material, mode)
        self._slots = self._draw_slots(material)
        self._bind_borrowed(material, self._slots, mode)
        layered = bool(self.set_texture_layers(layers, mode, geometry,
                                               units=self.slot_units(self._slots.layers)))
        if layered:
            # Units the layers took from extension maps are not sampled as them,
            # and the next material binds its own maps on them again.
            self._set_uniform1i('materialTextures', self._sampled & ~self.layerBits(),
                                self.program)
            self._boundTextures = None
        self._point_transmission_depth(layered)

    def set_ibl_mode(self, mode_code: int, intensity: float = 1.0,
                     fill_scale: float = 1.0) -> None:
        """Set the environment-lighting path (0=off, 1=analytic, 2=full).

        ``fill_scale`` multiplies what the environment gives a non-metal; the
        built-in studio environment is lowered this way (see
        :func:`OpenGLContext.passes.ibl.fill_scale`).
        """
        self._set_uniform1i('iblModeSet', int(mode_code), self.program)
        self._set_uniform1f('iblIntensity', float(intensity), self.program)
        self._set_uniform1f('iblFill', float(fill_scale), self.program)

    def set_exposure(self, exposure: float = 1.0) -> None:
        """Set the camera exposure multiplier (1.0 = neutral). Scenes lit by
        absolute-unit KHR_lights_punctual lights stop down from here so they don't
        clip to white; everything else stays at 1.0."""
        self._set_uniform1f('cameraExposure', float(exposure), self.program)

    def set_display(self, display: tonemapping.Display, metered: float = 1.0) -> None:
        """Set the tone curve, the colour space and the exposure a frame is written with

        ``metered`` is the exposure a glTF scene's light meter asks for; the
        display's own exposure multiplies it.
        """
        self.set_exposure(float(metered) * display.exposure)
        tonemapping.commit_display(display)

    def set_oit(self, enabled: bool) -> None:
        """Have the scene's programs write the order-independent targets' values (_oit_inc.glsl)"""
        frameblocks.commit_oit(enabled, before=self.flushDraws)

    def set_shading(self, shading: str) -> None:
        """Shade the frame by ``shading``, one of :data:`OpenGLContext.passes.shading.SHADINGS`

        ``flat`` lights each face with its own normal; every shading but
        ``phong`` textures a document's Material as Gouraud does.
        """
        self._set_uniform1i('flatShading', int(shading == 'flat'), self.program)
        self._set_uniform1i('gouraudShading', int(shading != 'phong'), self.program)

    def set_debug_view(self, view: str) -> None:
        """Draw ``view``, one of :data:`OpenGLContext.renderoptions.DEBUG_VIEWS`, in place of the lit colour; ``off`` draws the scene"""
        self._set_uniform1i('debugView', renderoptions.DEBUG_VIEWS.index(view), self.program)

    def set_transmission(self, transmission_factor: float, material: Any = None) -> None:
        """Set the frame-gated transmission factor (volume params are in the UBO)."""
        self._set_uniform1f('transmissionFactor', float(transmission_factor), self.program)

    def set_diffuse_transmission(self, factor: float,
                                 color: Sequence[float] = (1.0, 1.0, 1.0)) -> None:
        """Set KHR_materials_diffuse_transmission factor + colour (0 = opaque)."""
        self._set_uniform1f('diffuseTransmissionFactor', float(factor), self.program)
        self._set_uniform3f('diffuseTransmissionColor',
                            (color[0], color[1], color[2]), self.program)

    def set_anisotropy(self, strength: float, rotation: float = 0.0) -> None:
        """Set KHR_materials_anisotropy strength + rotation direction (0 = isotropic).

        The shader wants the rotation as a (cos, sin) tangent-plane direction so it
        needs no trig; the per-fragment anisotropyTexture (if any) rotates it further.
        """
        import math
        self._set_uniform1f('anisotropyStrength', float(strength), self.program)
        self._set_uniform2f('anisotropyDirection',
                            (math.cos(rotation), math.sin(rotation)), self.program)

    def set_hdr_output(self, enabled: bool) -> None:
        """Emit linear HDR (bloom pass) rather than tone-mapping in the shader."""
        self.hdr_output = bool(enabled)
        self._set_uniform1i('hdrOutput', 1 if enabled else 0, self.program)

    def set_glow_cutoff(self, cutoff: float) -> None:
        """Leave out the glow of a material whose emissive colour times its strength reaches `cutoff` in a channel; 0 draws every glow.

        A probe grid's capture with ``emissiveLights`` on is drawn with the option's threshold: the lights of those shapes
        (:mod:`~OpenGLContext.passes.glowlights`) light their surroundings directly, and the grid would light them a second time.
        """
        value = float(cutoff)
        self._set_uniform1f('glowCutoff', value if math.isfinite(value) and value > 0.0 else 0.0, self.program)


def instancing_is_enabled(source: Any = None) -> bool:
    """Whether instanced-geometry batching is on.

    ``ContextDefinition.instancing`` when a pass asks (``source``), otherwise
    ``OPENGLCONTEXT_INSTANCING``, which is read once. Default on; off forces
    the per-shape path, which is how the performance win is A/B'd. The field
    is read per call, so a settings screen can toggle it between frames.
    """
    default = renderoptions.env_flag_once('OPENGLCONTEXT_INSTANCING', True)
    if source is None:
        return default
    return renderoptions.flag(source, 'instancing', default)




class PBRPass(DepthPrepassMixin, flatcore.FlatPass):
    """Render pass using the PBR metallic/roughness shader."""

    use_shaders: bool = True
    toneMapped = True
    #: No flat fill: the light that is not from a lamp comes from the environment
    #: (:meth:`iblPrepare`), and with the environment off there is none.
    #: ``context.gltf_scene_ambient`` adds one.
    DEFAULT_AMBIENT: tuple[float, float, float] = (0.0, 0.0, 0.0)
    #: The one buffer every instanced group's material array is uploaded to.
    _instance_material_ubo: Optional[BufferObject] = None
    #: What :attr:`_instance_material_ubo` was last filled with.
    _instance_material_data: Optional[np.ndarray] = None
    #: The modelviews the instanced groups' instances had a frame ago, made when a group first moves in a resolved frame.
    _instance_motion: Optional[InstanceMotionBuffer] = None
    #: The records of the runs of draws a frame makes, made when the first run is drawn; and the number of the last frame's write.
    _draw_record_buffer: Optional[drawruns.DrawRecordBuffer] = None
    _draw_run_frame = 0
    #: The groups of the frame and where each one's members stood a frame ago, worked out together (:meth:`prepareGroupMotion`).
    _group_before: Optional[tuple[Sequence[Any], dict[Any, np.ndarray]]] = None
    #: The keys of the rows the last frame formed runs from and the runs they made.
    _run_memo: Optional[tuple[list[Any], dict[int, int]]] = None
    #: The buffers neighbouring instanced groups are drawn with in one call, made when the first such run is drawn.
    _group_runs: Optional[instanceruns.RunBuffers] = None
    #: What the last run of groups packed for its material array, and the packed arrays of the groups it was made from.
    _run_materials: Optional[tuple[tuple[Any, ...], np.ndarray]] = None
    #: Set where a run of groups failed to draw: the groups are drawn one at a time from then on.
    _group_runs_failed = False
    #: Where in the record buffer the records of the opaque pass's runs begin.
    recordsBase = 0

    def disposeResources(self) -> None:
        """Release the instanced groups' material buffer and motion buffer, then the rest."""
        buffer, self._instance_material_ubo = self._instance_material_ubo, None
        if buffer is not None:
            try:
                buffer.delete()
            except Exception:
                log.debug('deleting the instance material buffer failed', exc_info=True)
        motion, self._instance_motion = self._instance_motion, None
        if motion is not None:
            motion.release()
        records, self._draw_record_buffer = self._draw_record_buffer, None
        if records is not None:
            records.release()
        runs, self._group_runs = self._group_runs, None
        if runs is not None:
            runs.release()
        super().disposeResources()

    def drawRunsOn(self, shader: Any, id_map: Optional[dict]) -> bool:
        """Whether the opaque loop draws neighbouring meshes of a pool with one call each: ``drawRuns`` and ``meshPool``, a driver that can, and a lit program that has the records' part"""
        if id_map is not None or not renderoptions.flag(self, 'drawRuns', renderoptions.env_flag_once('OPENGLCONTEXT_DRAW_RUNS', True)):
            return False
        if not renderoptions.flag(self, 'meshPool', renderoptions.env_flag('OPENGLCONTEXT_MESH_POOL', False)):
            return False
        return bool(drawruns.draw_runs_supported() and shader.program and shader._get_location('drawRecords', shader.program) != -1)

    def formDrawRuns(self, planned: list, singles: list, records: Any) -> dict[int, int]:
        """The place in ``singles`` where each run of draws begins, mapped to where it ends; the frame's records are written for them

        Draws that the zones reach alike are neighbours of one run.
        """
        apart = None
        if self._zones:
            apart = [self.zoneKey(record[4], record[2], record[3]) if row is not None and row.piece is not None and row.piece.slot is not None
                     else None for row, (_obj_index, record) in zip(planned, singles, strict=True)]
        # Which neighbours run together is a function of their keys, which a frame that plans what it planned before has again.
        keys = drawruns.run_keys(planned, apart=apart)
        held = self._run_memo
        if held is not None and held[0] == keys:
            runs = held[1]
        else:
            runs = dict(drawruns.runs_of(keys))
            self._run_memo = (keys, runs)
        if not runs:
            return {}
        packed = drawruns.pack_draw_records(records.modelview, records.previous, [row.material_index if row is not None else 0 for row in planned])
        base = self.appendDrawRecords(packed)
        if base is None:
            return {}
        self.recordsBase = base
        return dict(runs)

    def appendDrawRecords(self, packed: np.ndarray) -> Optional[int]:
        """Put the records ``packed`` in the pass's record buffer, as the records of one call: the place of the first, None where they do not fit"""
        buffer = self._draw_record_buffer
        if buffer is None:
            buffer = self._draw_record_buffer = drawruns.DrawRecordBuffer()
        self._draw_run_frame += 1
        return buffer.append(self._draw_run_frame, packed)

    def depthRunsOn(self, shader: Any, depth_program: Optional[int]) -> bool:
        """Whether a shadow depth pass draws the casters in a pool with one call each: ``drawRuns``, a driver that can, a depth program that has the records' part, and nothing that is told of each caster"""
        if (not depth_program or not renderoptions.flag(self, 'drawRuns', renderoptions.env_flag_once('OPENGLCONTEXT_DRAW_RUNS', True))
                or self.clipPlanes or self.viewCopies or self.viewerEyes is not None):
            return False
        return bool(drawruns.draw_runs_supported() and shader._get_location('drawRecords', depth_program) != -1)

    def instanceMinimum(self) -> int:
        """Smallest group worth collapsing into one instanced draw.

        Overridable for benchmarking and small test scenes with
        OPENGLCONTEXT_INSTANCE_MIN, read once per process rather than at import
        so an application -- or a test -- can still set it.
        """
        return int(renderoptions.env_number_once(
            'OPENGLCONTEXT_INSTANCE_MIN', 4, integer=True))

    @property
    def instancing_enabled(self) -> bool:
        return bool(self.frameAnswer('instancing', lambda: instancing_is_enabled(self)))

    def _compile_thread(self) -> Any:
        """The context's upload thread, which compiles the lit program's variants; None where it has none"""
        found = getattr(getattr(self, 'context', None), 'uploadThread', None)
        return found() if callable(found) else None

    def getShaderProgram(self) -> SceneShaderProgram:
        if self._shader_program_instance is None:
            program = PBRShaderProgram()
            text = renderoptions.choice(
                self, 'shaderFeatures',
                renderoptions.env_text_once('OPENGLCONTEXT_SHADER_FEATURES', 'auto'))
            program.features = shader_features(text)
            program.automatic = is_automatic(text)
            program.compile_thread = self._compile_thread
            self._shader_program_instance = program
        return self._shader_program_instance

    # Must match MAX_INSTANCE_MATERIALS in pbr.frag (sized to the 16 KB UBO min:
    # 73 * 224 B = 16352 B, within the guaranteed 16384-byte UBO block).
    MAX_INSTANCE_MATERIALS: int = 73   # 224 B/material fits the 16 KB UBO min

    def _instanceable(self, shape: Any) -> bool:
        """Any geometry exposing ``instanceGPU(mode)`` (PBRMesh, Box, Sphere, ...).

        A **skinned** mesh counts where the shader poses it: figures of a build
        then hold the same rest-pose vertices, so they batch on content, and
        each instance carries the place its own joints start in the palette. A
        figure the processor skins does not: its buffers hold its *posed*
        vertices, so no two of them are the same geometry and there is nothing
        to collapse.
        """
        geometry = getattr(shape, 'geometry', None)
        if getattr(geometry, 'skin_joints', None) is not None:
            # Settle where this mesh is skinned before asking, not at its first
            # draw: a mesh that batches has no draw of its own to settle it in,
            # and would have gone on assuming the shader would skin it however
            # the renderer was configured.
            resolve = getattr(geometry, '_resolve_skin_path', None)
            if resolve is not None:
                resolve(self, self.getShaderProgram())
            if not getattr(geometry, 'skin_on_gpu', False):
                return False
        # A mirror is drawn singly: each one reads a reflection of its own.
        if reflection.shape_reflector(shape) is not None:
            return False
        # So is a surface with a back material: it is drawn a side at a time.
        if two_sided(getattr(shape, 'appearance', None)):
            return False
        # And a surface of texture layers, or wearing a rendered texture.
        if drawn_singly(getattr(getattr(shape, 'appearance', None), 'texture', None)):
            return False
        return hasattr(geometry, 'instanceGPU')

    def _keyFor(self, shape: Any, collapse: bool) -> Any:
        from OpenGLContext.passes.instancing import (
            geometry_texture_key, geometry_content_key,
        )
        return geometry_content_key(shape) if collapse else geometry_texture_key(shape)

    def _instanceKey(self, shape: Any) -> Any:
        """Batch by geometry + texture set: materials differing only by FACTORS
        share one instanced draw (each instance indexes the material array). With
        opportunistic collapse on, key geometry by CONTENT so distinct nodes with
        identical vertex data batch too."""
        return self._keyFor(shape, instance_collapse_is_enabled())

    def _material_chunks(self, members: list, materials: list, indices: list,
                         max_mats: int) -> Iterator[tuple]:
        """Split a group so no draw needs more materials than the UBO array holds.

        Yields (members, materials, indices) chunks, each with <= max_mats distinct
        materials and indices re-based to 0..len(chunk_materials)-1. The common
        case (few materials) yields a single chunk.
        """
        if len(materials) <= max_mats:
            yield members, materials, indices
            return
        cm: list = []
        cmat: list = []
        cidx: list = []
        slot: dict = {}
        for member, gi in zip(members, indices, strict=True):
            mat = materials[gi]
            if id(mat) not in slot:
                if len(cmat) >= max_mats:
                    yield cm, cmat, cidx
                    cm, cmat, cidx, slot = [], [], [], {}
                slot[id(mat)] = len(cmat)
                cmat.append(mat)
            cm.append(member)
            cidx.append(slot[id(mat)])
        if cm:
            yield cm, cmat, cidx

    def _packed_materials(self, materials: list, group: Any = None) -> np.ndarray:
        """The std140 array of ``materials``' blocks

        ``group`` is the group whose whole material table ``materials`` is: the packed array is kept on it
        while the table is (``group.table``).
        """
        stamp = group.table[0] if group is not None and group.table is not None else None
        if stamp is not None and group.packed is not None and group.packed[0] == stamp:
            data: np.ndarray = group.packed[1]
            return data
        blocks = [pack_material_block(m) for m in materials]
        data = np.ascontiguousarray(np.concatenate(blocks), dtype=np.float32)
        if stamp is not None:
            group.packed = (stamp, data)
        return data

    def _bind_material_array(self, materials: list, group: Any = None) -> BufferObject:
        """Pack N materials into one std140 array UBO and bind it at the material
        binding. Reuses one persistent buffer on the pass, filled (orphaning the
        previous storage) only when the packed materials differ from what it
        holds, so a still frame of one group fills nothing. The array element
        layout matches the single-material block, so the shader indexes
        ``materials[i]`` for instance material i. Returns the buffer.

        ``group`` is the group whose whole material table ``materials`` is: the
        packed array is kept on it while the table is (``group.table``), and a
        frame that finds the buffer holding that array compares nothing.
        """
        return self._bind_packed_materials(self._packed_materials(materials, group))

    def _bind_packed_materials(self, data: np.ndarray) -> BufferObject:
        """Bind the buffer of the material array ``data`` at the material binding, filled where it holds another"""
        buf = self._instance_material_ubo
        if buf is None:
            buf = resources.create_buffer(BufferUsage.UNIFORM, hint=BufferHint.DYNAMIC)
            self._instance_material_ubo = buf
            self._instance_material_data = None
        held = self._instance_material_data
        if held is not data and (held is None or held.shape != data.shape or not np.array_equal(held, data)):
            # New storage, not a sub-upload, orphans the previous: a still-in-
            # flight draw from an earlier chunk this frame keeps its own data.
            buf.replace(data)
            self._instance_material_data = data
        buf.bind_base(MATERIAL_UBO_BINDING)
        return buf

    def prepareGroupMotion(self, groups: Sequence[Any]) -> None:
        """Work out together where the members of ``groups`` stood a frame ago; ``()`` lets what was kept go

        Each group is then drawn from its share of the answer (:meth:`_instanceMotionBase`), where it asked
        the history for its own members. A frame with no motion drawn keeps nothing.
        """
        self._group_before = None
        if not groups or self._motion is None or not instance_motion_supported():
            return
        members = [record for group in groups for record in group.members]
        stack = [group.stack if group.stack is not None else np.array([record[1] for record in group.members], dtype=np.float32)
                 for group in groups]
        before = self.previousMatrices(members, np.concatenate(stack) if len(stack) > 1 else stack[0])
        if before is None:
            return
        shares: dict[Any, np.ndarray] = {}
        start = 0
        for group in groups:
            shares[group] = before[start:start + len(group.members)]
            start += len(group.members)
        self._group_before = (groups, shares)

    def _instancePrevious(self, members: list, stack: Optional[np.ndarray],
                          before: Optional[np.ndarray] = None) -> Optional[np.ndarray]:
        """The modelviews the instances of ``members`` had a frame ago; None where the frame draws no motion

        The matrices of a frame ago are each member's, placed within as the members' placement sets were then;
        ``before`` is the members' own where they have been asked for.
        """
        from OpenGLContext.passes.instancing import instance_matrices, stand_for_sets
        history = self._motion
        if before is None:
            before = self.previousMatrices(members, stack if stack is not None else [record[1] for record in members])
        if history is None or before is None or not instance_motion_supported():
            return None
        within = self.previousPlacements(members) if stand_for_sets(members) else None
        return instance_matrices(members, visible=self.visiblePlacements, placed=before, within=within)

    def _writeInstanceMotion(self, previous: np.ndarray) -> Optional[int]:
        """Put ``previous``, the modelviews of instances a frame ago, in the instance motion buffer; where it put them, None where it is full"""
        history = self._motion
        assert history is not None, 'previous modelviews come from the motion history'
        buffer = self._instance_motion
        if buffer is None:
            buffer = self._instance_motion = InstanceMotionBuffer()
        return buffer.write(history.frame, previous)

    def _instanceMotionBase(self, members: list, modelviews: np.ndarray, stack: Optional[np.ndarray],
                            before: Optional[np.ndarray] = None) -> Optional[int]:
        """Where in the instance motion buffer the instances of ``members`` find the modelviews they had a frame ago.

        None where the frame draws no motion, the instances stand where they stood, the driver has no unit for the
        buffer or the buffer is full: the group is then drawn without motion of its own. ``modelviews`` is what the
        instances are drawn with now.
        """
        previous = self._instancePrevious(members, stack, before)
        if previous is None or np.array_equal(previous, modelviews):
            return None
        return self._writeInstanceMotion(previous)

    def _groupBefore(self, group: Any, members: list) -> Optional[np.ndarray]:
        """What :meth:`prepareGroupMotion` found for ``group`` where ``members`` are the whole of it"""
        held = self._group_before
        if held is None or members is not group.members:
            return None
        return held[1].get(group)

    def _drawInstanceGroup(self, group: Any, shader: Any, prog: Any,
                           id_map: Optional[dict]) -> None:
        """Draw a whole InstanceGroup with one glDrawElementsInstanced per chunk.

        Instances in a group share geometry and textures but may differ by
        material FACTORS: each instance's material is packed into a per-group
        material-array UBO and selected by a per-instance index. Textures and
        pass-level state (alpha mode, transmission) come from the representative
        appearance (the group key guarantees they agree). Each instance keeps a
        distinct pick id via ``_objectIdFor``; a non-pickable instance packs 0.
        """
        shader.flushDraws()
        from OpenGLContext.passes.instancing import (
            carries_colours, draw_instanced_mesh, group_material_table, instance_counts,
            instance_joint_bases, instance_matrices, member_joint_bases,
            per_instance,
        )
        geom = group.geometry
        gpu = geom.instanceGPU(self)
        if PrimitiveTopology.from_mode(getattr(gpu, 'draw_mode', 0)) is PrimitiveTopology.LINE_LIST:
            self._drawLineGroup(group, shader, gpu, id_map)
            return
        materials, indices = group_material_table(group)

        # Textures + pass uniforms from the representative appearance; the material
        # array (bound below) overrides the single-material factor UBO.
        shader.configure_appearance(group.appearance, self, group.geometry)
        self.renderPath = group.members[0][4]
        self.matrix = group.members[0][1]
        shader.set_matrices(self.matrix, self.projection, program=prog)
        if hasattr(geom, '_apply_draw_state'):
            geom._apply_draw_state(self)
        else:
            # A geometry with no draw state of its own still says how its
            # faces wind and whether its back is ever seen; a single-sided
            # surface (a VRML ``solid FALSE``) is drawn from both sides.
            apply_winding_cull(self, bool(getattr(geom, 'ccw', True)),
                               bool(getattr(geom, 'solid', True)))
        if hasattr(shader, 'set_vertex_color'):
            shader.set_vertex_color(carries_colours(gpu))
        if hasattr(shader, 'set_texgen'):
            shader.set_texgen(getattr(geom, 'texGen', None))

        # The whole group draws as one, reached by the zones any member is.
        apply_zones = getattr(self, 'applyZonesToGroup', None)
        if apply_zones is not None:
            apply_zones(shader, group.members, prog, key=group.key)

        bases = instance_joint_bases(self, group)
        shader.set_instancing(True, program=prog)
        if hasattr(shader, 'set_skinning'):
            shader.set_skinning(0 if bases is not None else None, program=prog,
                                instanced=True)
        try:
            for members, chunk_mats, chunk_idx in self._material_chunks(
                    group.members, materials, indices, self.MAX_INSTANCE_MATERIALS):
                # A member standing for a whole placement set expands to one
                # instance per placement; its pick id and its material go to all
                # of them, since they are one node.
                stack = group.stack if members is group.members else None
                modelviews = instance_matrices(members, visible=self.visiblePlacements, stack=stack)
                shader.set_instance_motion(self._instanceMotionBase(members, modelviews, stack, self._groupBefore(group, members)), program=prog)
                counts = instance_counts(members, visible=self.visiblePlacements)
                if id_map is not None:
                    oids = [self._objectIdFor(rec[4]) if self._shapePickable(rec[5])
                            else 0 for rec in members]
                else:
                    oids = [0] * len(members)
                self._bind_material_array(chunk_mats, group if chunk_mats is materials else None)
                member_bases = (member_joint_bases(bases, members, counts)
                                if bases is not None else None)
                draw_instanced_mesh(gpu, modelviews,
                                    per_instance(oids, counts),
                                    material_indices=per_instance(chunk_idx, counts),
                                    joint_bases=member_bases,
                                    copies=self.viewCopies)
        finally:
            shader.set_instancing(False, program=prog)
            shader.set_instance_motion(None, program=prog)
            # The transient array UBO replaced the single-material binding; force
            # the next single shape to rebind its own material block.
            shader._appearance_material = _APPEARANCE_UNSET
            shader._pool_page = None
            shader.repeatState = None
            shader.drawState = None

    def _drawLineGroup(self, group: Any, shader: Any, gpu: Any, id_map: Optional[dict]) -> None:
        """Draw a group of line sets in one call, unlit in the colours of their vertices"""
        from OpenGLContext.passes.instancing import (  # noqa: PLC0415 kept with its use
            draw_instanced_mesh, instance_counts, instance_matrices, per_instance,
        )
        program = getattr(shader, 'line_program', None)
        if not program:
            return
        members = group.members
        self.renderPath = members[0][4]
        self.matrix = members[0][1]
        modelviews = instance_matrices(members, visible=self.visiblePlacements)
        oids = ([self._objectIdFor(rec[4]) if self._shapePickable(rec[5]) else 0 for rec in members]
                if id_map is not None else [0] * len(members))
        shader.use_line()
        shader.set_matrices(self.matrix, self.projection, program=program)
        shader.set_instancing(True, program=program)
        try:
            draw_instanced_mesh(gpu, modelviews, per_instance(oids, instance_counts(members, visible=self.visiblePlacements)),
                                copies=self.viewCopies)
        finally:
            shader.set_instancing(False, program=program)
            shader.use(lit=True)

    def instanceRunsOn(self, shader: Any, id_map: Optional[dict]) -> bool:
        """Whether neighbouring instanced groups are drawn with one call: draw runs are on, the driver has multi-draw indirect, and nothing is told of each group but its zones

        A local fog or a clip plane is applied to a group as it is drawn, and a pass drawing views by copies
        draws each instance several times; the groups are drawn singly then.
        """
        if (self._group_runs_failed or self.localFogs or self.clipPlanes or self.viewCopies
                or self.viewerEyes is not None or not self.drawRunsOn(shader, id_map)):
            return False
        return bool(RenderCapabilities.detect().has('multi_draw_indirect'))

    def _instanceRunKey(self, group: Any, selection: Any, stamp: int) -> Optional[Any]:
        """What ``group`` must share with its neighbours to be drawn with them in one call; None for a group drawn alone

        The mesh's place in its pool and the state the group's key holds do not change while the shapes' state does not
        (``stamp``, :func:`~OpenGLContext.passes.shapestate.generation`) and are kept on the group.
        """
        held = group.run
        if held is None or held[0] != stamp:
            geometry = group.geometry
            slot = geometry.instance_slot(self) if hasattr(geometry, 'instance_slot') else None
            held = group.run = (stamp, None if slot is None else (group.key[1:], slot.pool, bool(geometry.solid)), slot)
        if held[1] is None:
            return None
        geometry = group.geometry
        return (held[1], None if selection is None else selection.variant_of_group(group),
                geometry._front_face(group.members[0][1], bool(getattr(self, 'mirroredDraw', False))),
                self.groupZoneKey(group.members, group.key) if self._zones or self.lightScopes else None)

    def instanceRuns(self, groups: list, selection: Any, shader: Any, id_map: Optional[dict]) -> list[list]:
        """``groups`` in order, cut into the runs that are each drawn with one call; a group that has no neighbour to share state with is a run of itself"""
        if len(groups) < 2 or not self.instanceRunsOn(shader, id_map):
            return [[group] for group in groups]
        from OpenGLContext.passes.instancing import group_material_table
        stamp = shapestate.generation()
        keys = [self._instanceRunKey(group, selection, stamp) for group in groups]
        wants = [len(group_material_table(group)[0]) for group in groups]
        return [groups[start:stop] for start, stop in instanceruns.run_bounds(keys, wants, self.MAX_INSTANCE_MATERIALS)]

    def _drawInstanceRun(self, groups: list, shader: Any, prog: Any) -> bool:
        """Draw ``groups``, neighbours of one run (:meth:`instanceRuns`), with one multi-draw; False, with nothing drawn, where a group has no place in the run's mesh pool

        The state of the first group is set once for all. Each group's meshes are drawn for its own instances,
        which are consecutive in one buffer, with its materials after those of the group before in one array.
        """
        shader.flushDraws()
        from OpenGLContext.passes.instancing import (
            group_material_table, instance_counts, instance_matrices, pack_instance_buffer,
        )
        slots = [group.run[2] if group.run is not None else None for group in groups]
        pool = slots[0].pool if slots[0] is not None else None
        if pool is None or any(slot is None or slot.released or slot.pool is not pool for slot in slots):
            return False
        first = groups[0]
        geom = first.geometry
        shader.configure_appearance(first.appearance, self, geom)
        self.renderPath = first.members[0][4]
        self.matrix = first.members[0][1]
        shader.set_matrices(self.matrix, self.projection, program=prog)
        geom._apply_draw_state(self)
        if hasattr(shader, 'set_vertex_color'):
            shader.set_vertex_color(any(location == vertexsemantics.location('COLOR_0') for _name, location, _size in pool.layout))
        if hasattr(shader, 'set_texgen'):
            shader.set_texgen(None)
        self.applyZonesToGroup(shader, first.members, prog, key=first.key)
        shader.set_instancing(True, program=prog)
        if hasattr(shader, 'set_skinning'):
            shader.set_skinning(None, program=prog, instanced=True)
        try:
            visible = self.visiblePlacements
            tables = [group_material_table(group) for group in groups]
            modelviews = [instance_matrices(group.members, visible=visible, stack=group.stack) for group in groups]
            counts = [instance_counts(group.members, visible=visible) for group in groups]
            every = np.concatenate(modelviews)
            previous = [self._instancePrevious(group.members, group.stack, self._groupBefore(group, group.members)) for group in groups]
            motion = None
            if any(each is not None for each in previous):
                before = np.concatenate([now if each is None else each for each, now in zip(previous, modelviews, strict=True)])
                if not np.array_equal(before, every):
                    motion = self._writeInstanceMotion(before)
            shader.set_instance_motion(motion, program=prog)
            found = instanceruns.merge_tables(tables)[1]
            self._bind_packed_materials(self._run_material_array(tables, groups))
            indices = np.concatenate([np.repeat(each, many) for each, many in zip(found, counts, strict=True)])
            packed = pack_instance_buffer(every, np.zeros(len(every), dtype=np.uint32), indices)
            runs = self._group_runs
            if runs is None:
                runs = self._group_runs = instanceruns.RunBuffers()
            runs.write(packed, instanceruns.commands(slots, [len(each) for each in modelviews]))
            runs.draw(pool, len(groups))
        finally:
            shader.set_instancing(False, program=prog)
            shader.set_instance_motion(None, program=prog)
            shader._appearance_material = _APPEARANCE_UNSET
            shader._pool_page = None
            shader.repeatState = None
            shader.drawState = None
        return True

    def _run_material_array(self, tables: list, groups: list) -> np.ndarray:
        """The material array of a run: the groups' own arrays one after another; the array of the frame before where each is still the same"""
        parts = tuple(self._packed_materials(table[0], group) for table, group in zip(tables, groups, strict=True))
        held = self._run_materials
        if held is not None and len(held[0]) == len(parts) and all(each is part for each, part in zip(held[0], parts, strict=True)):
            return held[1]
        data = np.ascontiguousarray(np.concatenate(parts), dtype=np.float32)
        self._run_materials = (parts, data)
        return data
