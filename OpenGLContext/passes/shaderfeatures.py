"""Which optional parts of the PBR program a draw needs.

The PBR fragment shader has parts a scene may never use: the clearcoat and sheen
lobes, transmission, the extension materials' maps, texture layers, planar
reflections, zone probes and volume scattering. Each adds to the registers every
fragment is shaded with, so a program compiled without a part is faster for every
draw that does not use it (``docs/renderpasses.rst``).

:func:`appearance_needs` and :func:`shape_needs` say which parts a draw's material
needs, from the material alone and without GL. A part is needed wherever its code in
``pbr.frag`` can change what a fragment looks like: the answer is the parts a draw
may use, so a program with those parts and no others draws it as the program with all
of them does. :func:`frame_needs` is what the frame adds for every draw.

``ContextDefinition.shaderFeatures`` chooses how a pass uses them: ``auto`` has the
pass draw each shape with a program holding the parts that shape needs
(:class:`~OpenGLContext.passes.pbrpass.PBRShaderProgram` makes and keeps them), a
list of parts compiles one program with those parts, and ``all`` one with every part.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

from vrml import cache, node, protofunctions

from OpenGLContext.passes import shapestate
from OpenGLContext.scenegraph.physicalmaterial import ChannelMaterial, PhysicalMaterial, appearance_alpha, side_material
from OpenGLContext.scenegraph.shape import Shape

__all__ = [
    'AUTOMATIC', 'SHADER_FEATURES', 'appearance_needs', 'compute_needs', 'depend_on_appearance', 'depend_on_nodes',
    'frame_needs', 'is_automatic', 'lighting_class', 'shader_features', 'shape_needs',
]

log = logging.getLogger(__name__)

#: The optional parts of the PBR program, by the names ``ContextDefinition.shaderFeatures``
#: gives them. Each is compiled in where the driver has the texture units for it, and each
#: adds to the registers every pixel of every draw is shaded with, so a program that never
#: draws a mirror is faster without the mirror's code in it.
#:
#: ``clearcoat``, ``sheen`` and ``transmission`` are the lobes of
#: :data:`~OpenGLContext.passes.pbrpass.PBR_OPTIONAL_FEATURES`; ``extension-textures`` the maps of the glTF material
#: extensions (iridescence thickness, transmission and the like); ``texture-layers`` an X3D appearance's texture layers
#: and projectors; ``planar-reflection`` the reflection atlas; ``zone-probes`` a zone's own environment probe;
#: ``volume-scatter`` the volume scattering buffer; ``probe-grid`` a LightProbeGrid's coefficients and visibility
#: records; ``alpha-test`` the ``discard`` of an alpha-masked material and of an unfilled polygon, which a program of
#: opaque surfaces does without so that the depth test runs before the fragment is shaded; ``extension-lobes``
#: iridescence, anisotropy, retroreflection, diffuse transmission and the absorption of a volume; ``phong`` X3D's Phong
#: equation for a document's Material; ``water`` the ripple of a surface with a wave style; ``zone-loops`` the loops
#: over the zones a draw is inside, which a frame with no environment zone does without; ``zone-own-probes`` the reads
#: of the probes that zones carry of their own, which a frame whose zones only scale the scene's environment does
#: without; ``vertex-lit`` the diffuse light of the class that works it out at the vertices (:func:`lighting_class`),
#: which no program holds unless it is named; ``lightmap`` the baked light of a material's lightmap.
SHADER_FEATURES: tuple[str, ...] = (
    'clearcoat', 'sheen', 'transmission', 'extension-textures', 'texture-layers',
    'planar-reflection', 'zone-probes', 'volume-scatter', 'probe-grid', 'alpha-test',
    'extension-lobes', 'phong', 'water', 'zone-loops', 'zone-own-probes', 'vertex-lit', 'lightmap')

#: The part of the program whose diffuse light is made in the vertex stage.
VERTEX_LIT = 'vertex-lit'

#: What a material that says its lighting is per pixel adds to its needs; :func:`lighting_class` removes it.
PIXEL_LIT = 'pixel-lit'

#: What a frame adds to every draw's needs for each value of ``drawing.vertexLighting`` but ``off``;
#: :func:`lighting_class` removes it.
POLICIES: dict[str, str] = {'cutouts': 'vertex-lit-cutouts', 'all': 'vertex-lit-all'}

#: The parts a draw may need and still be given the vertex-lit class by the context's rule: the class has no
#: clearcoat, sheen, transmission, layers, mirrors, scattering, Phong or water.
VERTEX_LIT_PARTS = frozenset({'alpha-test', 'extension-lobes', 'extension-textures', 'lightmap'})

#: The part of a variant that ends the fragment shader once the alpha test is made, for the depth pass of the
#: alpha-masked surfaces (:mod:`OpenGLContext.passes.depthprepass`). It is not one of the parts ``shaderFeatures``
#: names.
CUTOUT_DEPTH = 'cutout-depth'

#: The parts that decide what alpha a fragment has: the test, and the layers and maps it is read through.
CUTOUT_ALPHA_PARTS = frozenset({'alpha-test', 'texture-layers', 'extension-textures'})

#: The ``shaderFeatures`` value that has each shape drawn with a program holding the parts it needs.
AUTOMATIC = 'auto'

_KEY = 'shader-needs'
_SHAPE_KEY = 'shader-needs-shape'


def _words(text: Optional[str]) -> list[str]:
    return [word.strip().lower() for word in (text or '').split(',') if word.strip()]


def is_automatic(text: Optional[str]) -> bool:
    """Whether a ``shaderFeatures`` value asks for the parts to be chosen shape by shape"""
    return _words(text) == [AUTOMATIC]


def shader_features(text: Optional[str]) -> Optional[frozenset[str]]:
    """The features a ``shaderFeatures`` value names, or None for all of them.

    ``text`` is ``all`` (or nothing), ``auto``, ``none`` or a comma-separated list of
    :data:`SHADER_FEATURES`. ``auto`` is the program with every part, which the pass then
    makes smaller programs from (:func:`is_automatic`). A name that is not one is reported
    and left out.
    """
    words = _words(text)
    if not words or words in (['all'], [AUTOMATIC]):
        return None
    if words == ['none']:
        return frozenset()
    unknown = [word for word in words if word not in SHADER_FEATURES]
    if unknown:
        log.warning("ignoring shader features %s: expected %s", ', '.join(unknown),
                    ', '.join(SHADER_FEATURES))
    return frozenset(word for word in words if word in SHADER_FEATURES)


def _field_sources(appearance: Any) -> list[Any]:
    """The nodes an answer about ``appearance`` is read from: itself, its materials, their
    extension nodes, and its texture"""
    sources = [appearance]
    for name in ('material', 'backMaterial', 'texture'):
        source = getattr(appearance, name, None)
        if source:
            sources.append(source)
            # A material's transmission and the like are fields of its extension nodes
            sources.extend(getattr(source, 'extensions', None) or ())
    return sources


def depend_on_nodes(holder: Any, sources: list[Any]) -> None:
    """Make ``holder`` clear when a field of any of ``sources`` is set"""
    for source in sources:
        if not isinstance(source, node.Node):
            continue
        for declared in protofunctions.getFields(source):
            if not declared.name.startswith(' '):
                holder.depend(source, declared)


def depend_on_appearance(holder: Any, appearance: Any) -> None:
    """Make ``holder`` clear when a field an answer about ``appearance`` is read from is set

    The appearance's own fields and those of its materials, their extension nodes, and its
    texture.
    """
    depend_on_nodes(holder, _field_sources(appearance))


def appearance_needs(appearance: Any) -> frozenset[str]:
    """The optional parts of the PBR program a draw with ``appearance`` may use

    Kept in vrml's cache against the appearance until a field it was read from is set.
    """
    if not appearance:
        return frozenset()
    if not isinstance(appearance, node.Node):
        return compute_needs(appearance)
    holder = cache.CACHE.getHolder(appearance, _KEY)
    if holder is None or holder.data is None:
        holder = cache.CACHE.holder(appearance, [compute_needs(appearance)], _KEY)
        _depend_on_needs(holder, appearance)
    found: frozenset[str] = holder.data[0]
    return found


def _depend_on_needs(holder: Any, appearance: Any) -> None:
    """Make ``holder`` clear when what :func:`compute_needs` read from ``appearance`` is set

    The appearance's fields that say what it is drawn with, those of them its node
    declares, and each material's fields, which the material watches for all its readers
    at once.
    """
    declared = {field.name for field in protofunctions.getFields(appearance)}
    for name in ('material', 'backMaterial', 'texture', 'alphaMode', 'fillProperties'):
        if name in declared:
            holder.depend(appearance, name)
    for name in ('material', 'backMaterial'):
        source = getattr(appearance, name, None)
        if isinstance(source, ChannelMaterial):
            source.watch_fields(holder)
        elif isinstance(source, node.Node) and hasattr(source, 'ambientTexture'):
            holder.depend(source, 'ambientTexture')
    reflector = getattr(getattr(appearance, 'material', None), 'reflector', None)
    if reflector and isinstance(reflector, node.Node):
        holder.depend(reflector, 'enabled')


def compute_needs(appearance: Any) -> frozenset[str]:
    """:func:`appearance_needs`, worked out afresh

    An appearance that brings a GLSL program of its own (a ``Shader`` node) is drawn
    without the lit program, so it needs none of that program's parts.
    """
    from OpenGLContext.passes.pbrpass import PBR_EXT_UNITS, PBR_SHARED_CHANNELS, _absorbing
    from OpenGLContext.passes.scatter import has_volume_scatter
    from OpenGLContext.scenegraph.lightmap import lightmap_of
    from OpenGLContext.scenegraph.physicalmaterial import pbr_material
    from OpenGLContext.scenegraph.texturelayers import is_layered
    if not appearance or getattr(appearance, 'bringsProgram', False):
        return frozenset()
    needed: set[str] = set()
    if appearance_alpha(appearance)[0] == 'MASK' or getattr(appearance, 'fillProperties', None):
        needed.add('alpha-test')
    layered = is_layered(getattr(appearance, 'texture', None))
    materials = [side_material(appearance)]
    back = side_material(appearance, back=True)
    if back is not materials[0]:
        materials.append(back)
    for material in materials:
        if isinstance(material, PhysicalMaterial):
            if float(material.clearcoat) > 0.0:
                needed.add('clearcoat')
            if any(float(part) != 0.0 for part in tuple(material.sheenColor)[:3]):
                needed.add('sheen')
            if has_volume_scatter(material):
                needed.add('volume-scatter')
            if any(float(part) != 0.0 for part in (
                    material.iridescence, material.anisotropyStrength, material.retroreflection,
                    material.diffuseTransmission, _absorbing(float(material.attenuationDistance)))):
                needed.add('extension-lobes')
            how = str(getattr(material, 'lighting', 'auto')).lower()
            if how == 'vertex':
                needed.add(VERTEX_LIT)
            elif how == 'pixel':
                needed.add(PIXEL_LIT)
        elif material is not None and hasattr(material, 'diffuseColor'):
            needed.add('phong')
            # X3D's ambientTexture is read through the lightmap's sampler.
            if 'lightmap' in (pbr_material(appearance, material is not materials[0]).textures or {}):
                needed.add('lightmap')
        if isinstance(material, ChannelMaterial):
            if float(getattr(material, 'transmission', 0.0) or 0.0) > 0.0:
                needed.add('transmission')
            if lightmap_of(material) is not None:
                needed.add('lightmap')
            for channel, holder in material.textures.items():
                if channel == 'lightmap':
                    needed.add('lightmap')
                if channel in PBR_EXT_UNITS or channel in PBR_SHARED_CHANNELS:
                    needed.add('extension-textures')
                layered = layered or is_layered(holder)
    if layered:
        needed.add('texture-layers')
    return _closed(needed)


def _closed(needed: set[str]) -> frozenset[str]:
    """``needed`` with the parts a part is read through

    The slots a draw's texture layers are read through are the extension maps' samplers,
    so a program with layers and no extension maps numbers them differently.
    """
    if 'texture-layers' in needed:
        needed.add('extension-textures')
    return frozenset(needed)


def shape_needs(shape: Any) -> frozenset[str]:
    """The optional parts of the PBR program a draw of ``shape`` may use

    The material's (:func:`appearance_needs`), and the reflection atlas for a surface that
    mirrors the scene. A node that is not a shape needs none. Kept in vrml's cache against
    the shape until a field it was read from is set or the answer for an appearance it
    was made from is.
    """
    if not isinstance(shape, Shape):
        return frozenset()
    holder = cache.CACHE.getHolder(shape, _SHAPE_KEY)
    if holder is None or holder.data is None:
        holder = cache.CACHE.holder(shape, [_compute_shape_needs(shape)], _SHAPE_KEY)
        _depend_on_shape(holder, shape)
    found: frozenset[str] = holder.data[0]
    return found


def _watch_set(holder: Any, source: Any, name: str) -> None:
    """Make ``holder`` clear when field ``name`` of ``source`` is set, where it has one"""
    if not source or not isinstance(source, node.Node):
        return
    try:
        declared = protofunctions.getField(source, name)
    except (AttributeError, KeyError):
        return
    shapestate.watch_signal(holder, source, ('set', declared))


def _depend_on_shape(holder: Any, shape: Any) -> None:
    """Make ``holder`` clear when what :func:`_compute_shape_needs` read is set

    The fields that say which appearance and geometry a shape is drawn with and whether the
    geometry is water, and the answers for the appearances it is drawn with, which are
    watched for every field their own answers are read from.
    """
    _watch_set(holder, shape, 'appearance')
    _watch_set(holder, shape, 'geometry')
    geometry = shape.geometry
    _watch_set(holder, geometry, 'waveStyle')
    _watch_set(holder, geometry, 'appearance')
    own = getattr(geometry, 'appearance', None) if geometry else None
    for appearance in (shape.drawnAppearance, own):
        if appearance and isinstance(appearance, node.Node):
            appearance_needs(appearance)
            holder.depend_holder(cache.CACHE.getHolder(appearance, _KEY))


def _compute_shape_needs(shape: Any) -> frozenset[str]:
    from OpenGLContext.passes.reflection import shape_reflector
    needed = appearance_needs(shape.drawnAppearance)
    if shape_reflector(shape) is not None:
        needed = needed | {'planar-reflection'}
    if getattr(shape.geometry, 'waveStyle', None):
        needed = needed | {'water'}
    return needed


def frame_needs(*, environment_zones: bool = False, own_zone_probes: bool = False, projectors: bool = False,
                probe_grid: bool = False, vertex_lighting: str = 'off') -> frozenset[str]:
    """The parts the frame adds to what every draw needs

    A zone with an environment is read by the draws inside it, and one whose environment is a probe
    of its own (``own_zone_probes``) is read from that probe by them. A texture
    projector lights every draw it reaches, and a probe grid lights all that it covers.
    The context's ``drawing.vertexLighting`` adds the mark of its rule, which :func:`lighting_class`
    reads; a frame whose zones or probe grid light the draws gives the rule no mark, since
    the class does not read them.
    """
    needed: set[str] = set()
    if environment_zones:
        needed.update(('zone-probes', 'zone-loops'))
        if own_zone_probes:
            needed.add('zone-own-probes')
    if probe_grid:
        needed.add('probe-grid')
    if projectors:
        needed.add('texture-layers')
    mark = POLICIES.get(str(vertex_lighting).lower())
    if mark is not None and not environment_zones and not probe_grid:
        needed.add(mark)
    return _closed(needed)


def lighting_class(needs: frozenset[str]) -> frozenset[str]:
    """``needs`` with the marks of how a draw is lit resolved: the parts of the program, with ``vertex-lit`` where the
    draw has the class

    A material's ``lighting`` of ``vertex`` has it, and one of ``pixel`` has not. For a material that says ``auto`` the
    frame's mark (``drawing.vertexLighting``) gives it to a cutout (``cutouts``) or to any draw (``all``) whose other
    parts are ones the class has (:data:`VERTEX_LIT_PARTS`). The depth pass of the cutouts is not lit, so it never has
    it.
    """
    marks = {PIXEL_LIT, *POLICIES.values()}
    parts = needs - marks
    if CUTOUT_DEPTH in parts:
        return parts - {VERTEX_LIT}
    if PIXEL_LIT in needs:
        return parts - {VERTEX_LIT}
    if VERTEX_LIT in parts:
        return parts
    if parts <= VERTEX_LIT_PARTS and (
            POLICIES['all'] in needs or (POLICIES['cutouts'] in needs and 'alpha-test' in parts)):
        return parts | {VERTEX_LIT}
    return parts
