"""The material extensions of a device draw, worked out with no device.

``pbr.frag`` reads the glTF material extensions (clearcoat, sheen, specular, iridescence, anisotropy,
diffuse transmission, retroreflection and the volume's thickness) from its material block and from up to
14 extension maps.  ``pbr_lit.slang`` reads the same factors from the end of its ``Mapping`` block
(:func:`pack_extension`) and the maps from one 2D array texture, a layer for each map the material has
(:func:`extension_layers`, :func:`extension_images`).  A map takes the coordinate set and transform
that :mod:`~OpenGLContext.scenegraph.texturemapping` gives its channel.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

__all__ = [
    'EXTENSION_BYTES', 'EXTENSION_CHANNELS', 'FIRST_EXTENSION_CHANNEL', 'NO_EXTENSION', 'extension_images',
    'extension_layers', 'omissions', 'pack_extension', 'wants_tangents', 'wire_winding', 'OMISSIONS', 'LAYERS_OFFSET',
]

#: The extension maps in the order the shader numbers them, which is their order in
#: :data:`~OpenGLContext.scenegraph.texturemapping.CHANNELS` from :data:`FIRST_EXTENSION_CHANNEL`.
EXTENSION_CHANNELS = (
    'transmission', 'iridescenceThickness', 'clearcoat', 'clearcoatRoughness', 'thickness', 'anisotropy',
    'specular', 'specularColor', 'sheenColor', 'sheenRoughness', 'iridescence', 'clearcoatNormal',
    'diffuseTransmissionColor', 'diffuseTransmission', 'retroreflection', 'scatterStrength', 'multiscatterColor',
)
#: The index of the first extension channel among the mapping's channels.
FIRST_EXTENSION_CHANNEL = 6
#: Ten vectors of four, after the coordinate codes, transforms and glass of a ``Mapping`` block.
EXTENSION_BYTES = 10 * 16


def extension_layers(channels: Sequence[str]) -> dict[str, int]:
    """The layer of the extension array each of the ``channels`` that is an extension map is in, in channel order."""
    return {channel: layer for layer, channel in enumerate(c for c in EXTENSION_CHANNELS if c in channels)}


def _layer_words(layers: Mapping[str, int]) -> tuple[int, int, int]:
    """The three words that say which layer holds each map: five bits a map, the layer plus one, 0 for no map.

    The first word holds the first six maps, the second the next six and the third the rest.
    """
    words = [0, 0, 0]
    for index, channel in enumerate(EXTENSION_CHANNELS):
        if channel in layers:
            words[index // 6] |= (layers[channel] + 1) << (5 * (index % 6))
    return words[0], words[1], words[2]


def pack_extension(factors: Mapping[str, Any], layers: Mapping[str, int] | None = None,
                   fill: Any = None, winding: float = 0.0) -> bytes:
    """The extension half of a ``Mapping`` block from a material's factors and the layers of its maps.

    ``factors`` is :func:`OpenGLContext.passes.pbrpass._material_factors`'s answer.  The block holds the
    layers; the clearcoat's factor, roughness and normal scale with the retroreflection; the sheen colour and
    roughness; the specular colour and factor; the iridescence factor, index and thickness range; the
    anisotropy direction (cosine and sine of its rotation) and strength; the diffuse transmission's colour
    and factor; the material's flag bits with X3D's ambient intensity and shininess and the ``winding``
    of a draw drawn as lines or points (1 culls back faces of counterclockwise triangles, -1 of clockwise
    ones, 0 culls none); and ``fill``'s hatch colour and style
    (:class:`~OpenGLContext.scenegraph.drawproperties.FillStyle`; None for filled and not hatched), with
    whether its polygons are drawn in the third word of the head; and the multiscatter colour of
    KHR_materials_volume_scatter with the distance its light scatters over.
    """
    low, high, rest = _layer_words(layers or {})
    unfilled = 0 if fill is None or fill.filled else 1
    head = np.array([low, high, unfilled, rest], dtype=np.uint32).tobytes()
    rotation = float(factors['anisotropy_rotation'])
    rows = np.array([
        (factors['clearcoat'], factors['clearcoat_roughness'], factors['clearcoat_normal_scale'],
         factors['retroreflection']),
        (*factors['sheen_color'][:3], factors['sheen_roughness']),
        (*factors['specular_color'][:3], factors['specular']),
        (factors['iridescence'], factors['iridescence_ior'], factors['iridescence_thick_min'],
         factors['iridescence_thick_max']),
        (math.cos(rotation), math.sin(rotation), factors['anisotropy_strength'], 0.0),
        (*factors['diffuse_transmission_color'][:3], factors['diffuse_transmission']),
        (float(factors['flags']), factors['phong_ambient'], factors['phong_shininess'], winding),
        (*((1.0, 1.0, 1.0) if fill is None else fill.color), 0.0 if fill is None else float(fill.hatch)),
        (*factors['multiscatter_color'][:3], factors['scatter_distance']),
    ], dtype=np.float32)
    block = head + rows.tobytes()
    assert len(block) == EXTENSION_BYTES
    return block


#: The extension of a draw whose material has none: no coat, sheen, iridescence or anisotropy, and a
#: specular reflection untinted and at full weight.
NO_EXTENSION = pack_extension(dict(
    clearcoat=0.0, clearcoat_roughness=0.0, clearcoat_normal_scale=1.0, retroreflection=0.0,
    sheen_color=(0.0, 0.0, 0.0), sheen_roughness=0.0, specular_color=(1.0, 1.0, 1.0), specular=1.0,
    iridescence=0.0, iridescence_ior=1.3, iridescence_thick_min=100.0, iridescence_thick_max=400.0,
    anisotropy_rotation=0.0, anisotropy_strength=0.0, diffuse_transmission_color=(1.0, 1.0, 1.0),
    diffuse_transmission=0.0, flags=0, phong_ambient=0.0, phong_shininess=0.0,
    multiscatter_color=(0.0, 0.0, 0.0), scatter_distance=0.0))


#: The bits of a pipeline's ``FEATURES`` that leave a part of the lit surface out of its fragment stage
#: (``_lit_frame.slang``'s ``OMIT_*``).
OMISSIONS = {
    'coat': 64, 'sheen': 128, 'anisotropy': 256, 'iridescence': 512, 'translucency': 1024, 'transmission': 2048,
    'extension maps': 4096, 'document': 8192,
}
#: Where the extension block, and the texture layers after it, start in a ``Mapping`` block: after the codes, the
#: transforms' rows and the glass.
EXTENSION_OFFSET = 16 + 8 * 16 + 2 * 16
LAYERS_OFFSET = EXTENSION_OFFSET + EXTENSION_BYTES
#: The words of a ``Mapping`` block that :func:`omissions` reads, counted in 32-bit words: the glass's transmission, the
#: extension's layer words, its rows, and the number of texture layers.
_GLASS = 144 // 4
_LAYER_WORDS = EXTENSION_OFFSET // 4
_COAT, _SHEEN, _IRIDESCENCE, _ANISOTROPY, _TRANSLUCENCY, _X3D, _HATCH = (
    _LAYER_WORDS + 4 + 4 * row for row in (0, 1, 3, 4, 5, 6, 7))
_LAYER_COUNT = LAYERS_OFFSET // 4
#: ``Mapping.x3d.x``'s bits that say a draw is lit by X3D's equation and that its material scatters light beneath its
#: surface.
_PHONG_BIT, _SCATTER_BIT = 128, 256


#: :func:`omissions` of the blocks asked about, by the block's bytes; a frame asks it of every draw, and the blocks of a
#: scene are a few.
_OMITTED: dict[bytes, int] = {}
#: Blocks kept before the table starts again.
_OMITTED_KEPT = 4096


def omissions(mapping: bytes) -> int:
    """The ``OMISSIONS`` bits of the parts of the lit surface that a draw with the ``Mapping`` block ``mapping`` makes
    nothing of.

    A part is left out where the block's factors for it are zero, which is where the shader's own arithmetic gives it
    nothing: a coat (and retroreflection), sheen, anisotropy, iridescence, diffuse transmission with the scattering
    volume, the transmission of glass, the extension maps, and what a document's draw has (X3D's lighting, its texture
    chain, hatches and unfilled polygons).
    """
    if not isinstance(mapping, bytes):
        return _omissions(mapping)
    found = _OMITTED.get(mapping)
    if found is None:
        if len(_OMITTED) >= _OMITTED_KEPT:
            _OMITTED.clear()
        found = _OMITTED[mapping] = _omissions(mapping)
    return found


def _omissions(mapping: bytes) -> int:
    reals = np.frombuffer(mapping, np.float32)
    words = np.frombuffer(mapping, np.uint32)
    flags = int(reals[_X3D])
    found = 0
    if reals[_COAT] == 0.0 and reals[_COAT + 3] == 0.0:
        found |= OMISSIONS['coat']
    if not reals[_SHEEN:_SHEEN + 3].any():
        found |= OMISSIONS['sheen']
    if reals[_ANISOTROPY + 2] == 0.0:
        found |= OMISSIONS['anisotropy']
    if reals[_IRIDESCENCE] == 0.0:
        found |= OMISSIONS['iridescence']
    if reals[_TRANSLUCENCY + 3] == 0.0 and not flags & _SCATTER_BIT:
        found |= OMISSIONS['translucency']
    if reals[_GLASS] == 0.0:
        found |= OMISSIONS['transmission']
    if not (words[_LAYER_WORDS] or words[_LAYER_WORDS + 1] or words[_LAYER_WORDS + 3]):
        found |= OMISSIONS['extension maps']
    if not (flags & _PHONG_BIT or words[_LAYER_COUNT] or words[_LAYER_WORDS + 2] or reals[_HATCH + 3] != 0.0):
        found |= OMISSIONS['document']
    return found


def wire_winding(cull: str, front_face: str) -> float:
    """The winding a draw of lines or points culls by, as ``Mapping.x3d.w`` holds it.

    1 culls the triangles that seen from the eye run clockwise, -1 those that run counterclockwise, and 0
    culls none: ``cull`` is ``back``, ``front`` or ``none`` and ``front_face`` the winding of a front face.
    """
    if cull == 'none':
        return 0.0
    return 1.0 if (cull == 'back') == (front_face == 'ccw') else -1.0


def wants_tangents(factors: Mapping[str, Any], layers: Mapping[str, int]) -> bool:
    """Whether a draw reads the mesh's tangents for its extensions: an anisotropic lobe, or a clearcoat normal map."""
    return bool(factors['anisotropy_strength']) or 'clearcoatNormal' in layers


def extension_images(texels: Mapping[str, np.ndarray]) -> list[np.ndarray]:
    """The pictures of the extension maps in layer order, each ``(height, width, 4)`` of ``uint8``, all one size.

    The size is the largest width and the largest height among them; a smaller picture is resampled
    bilinearly, so a material whose maps agree in size reads each as it is.
    """
    from PIL import Image  # noqa: PLC0415 kept with its use

    ordered = [np.asarray(texels[channel]) for channel in EXTENSION_CHANNELS if channel in texels]
    width = max(each.shape[1] for each in ordered)
    height = max(each.shape[0] for each in ordered)
    out = []
    for each in ordered:
        if each.shape[:2] != (height, width):
            each = np.asarray(Image.fromarray(each).resize((width, height), Image.Resampling.BILINEAR))
        out.append(np.ascontiguousarray(each, dtype=np.uint8))
    return out
