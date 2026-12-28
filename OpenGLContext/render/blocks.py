"""The engine's uniform blocks, each with the binding point every program reads it at.

The GLSL declaration of a block is in the shader that uses it and its member names and
order match the fields here; the backend checks the size of each block against the driver
when it links a program, and ``tests/unit/test_uniform_programs.py`` checks every member.
A binding point belongs to one block for every program, so a buffer bound once serves each
program that declares the block.
"""
from __future__ import annotations

from OpenGLContext.render.device import UniformField, UniformStruct, UniformType
from OpenGLContext.render.uniforms import LOCAL_BINDINGS, BlockRegistry

__all__ = ['MATERIAL', 'MAX_INSTANCE_MATERIALS', 'MATERIAL_WORDS', 'VIEW_BINDING', 'view_block_registry', 'SKELETON', 'CULL', 'PARTICLE', 'BACKDROP', 'FACES', 'SPLAT', 'GROUND', 'LIGHTS', 'MAX_LIGHTS', 'CLUSTERS', 'IBL', 'ROUTE', 'VEG', 'OIT_COMPOSE', 'BLOOM', 'TAA', 'AO', 'HIZ', 'SSR', 'SSGI', 'CLIP', 'DISPLAY', 'FOG', 'MAX_CLIP_PLANES', 'OVERLAY', 'PASS', 'REGISTRY', 'SKY']

#: Binding 1 is the material block and 2 the multiview table, which their passes bind and
#: declare in GLSL; binding 0 is not used.  The blocks below from 3 up are shared: every program
#: that declares one reads the buffer bound at its point, whichever module wrote it.
REGISTRY = BlockRegistry()

_F = UniformType.FLOAT
_I = UniformType.INT

#: The per-material factor block of the PBR program (``pbr.frag``): ``MAX_INSTANCE_MATERIALS``
#: structs of ``MATERIAL_WORDS`` 4-byte words each.  The struct is the shader's, so the layout
#: holds the same bytes as an array of vec4 and the backend checks the block's size at the link.
MATERIAL_WORDS = 56
MAX_INSTANCE_MATERIALS = 73
MATERIAL = REGISTRY.define('MaterialBlock', 1, [
    UniformField('materials', UniformType.VEC4, count=MAX_INSTANCE_MATERIALS * MATERIAL_WORDS // 4),
])

#: The frame's display, read by every program that includes ``_tonemap_inc.glsl``:
#: ``passes.tonemapping.commit_display`` writes it.
DISPLAY = REGISTRY.define('DisplayBlock', 3, [
    UniformField('toneMapping', _I),
    UniformField('colorSpace', _I),
    UniformField('documentDisplay', _I),
    UniformField('exposure', _F),
    UniformField('frameHdr', _I),
])


# -- local blocks: bound by their owner before each draw, at a point other local blocks share ------

#: ``ui/draw.py``: the size of the surface the overlay draws in, in pixels.
OVERLAY = REGISTRY.define('OverlayBlock', LOCAL_BINDINGS, [
    UniformField('viewport', UniformType.VEC2),
])

#: The frame's fog, read by every program that includes ``_x3d_fog_inc.glsl``.
FOG = REGISTRY.define('FogBlock', 4, [
    UniformField('fogMode', _I),
    UniformField('fogDensity', _F),
    UniformField('fogColor', UniformType.VEC3),
])

#: The planes clipping the draw (X3D's ClipPlane), read by every program that includes ``_clipplane_inc.glsl``.
MAX_CLIP_PLANES = 8
CLIP = REGISTRY.define('ClipBlock', 5, [
    UniformField('clipPlaneCount', _I),
    UniformField('clipPlanes', UniformType.VEC4, count=MAX_CLIP_PLANES),
])

#: Which views a shared draw reaches, read by every program compiled for several views
#: (``_multiview_inc.glsl``): ``viewMask`` by the geometry strategy's stage, ``viewCount`` and
#: ``viewList`` by the vertex strategy's routing.
ROUTE = REGISTRY.define('RouteBlock', 7, [
    UniformField('viewMask', UniformType.UINT),
    UniformField('viewCount', _I),
    UniformField('viewList', UniformType.IVEC4, count=4),
])

#: The lights the frame binds, in slot order, read by every program that includes
#: ``_lights_inc.glsl``; ``MAX_LIGHTS`` is the ``#define`` those programs compile with.
MAX_LIGHTS = 8
LIGHTS = REGISTRY.define('LightBlock', 8, [
    UniformField('numLights', _I),
    UniformField('lightType', _I, count=MAX_LIGHTS),
    UniformField('lightColor', UniformType.VEC3, count=MAX_LIGHTS),
    UniformField('lightPosition', UniformType.VEC4, count=MAX_LIGHTS),
    UniformField('lightDirection', UniformType.VEC3, count=MAX_LIGHTS),
    UniformField('lightAttenuation', UniformType.VEC3, count=MAX_LIGHTS),
    UniformField('lightAttenuationFloor', _F, count=MAX_LIGHTS),
    UniformField('lightRange', _F, count=MAX_LIGHTS),
    UniformField('lightRadius', _F, count=MAX_LIGHTS),
    UniformField('lightBeamWidth', _F, count=MAX_LIGHTS),
    UniformField('lightCutOffAngle', _F, count=MAX_LIGHTS),
    UniformField('lightIntensity', _F, count=MAX_LIGHTS),
    UniformField('lightAmbientIntensity', _F, count=MAX_LIGHTS),
    UniformField('lightFacing', _F, count=MAX_LIGHTS),
    UniformField('sceneAmbient', UniformType.VEC3),
    UniformField('lightsOff', _I),
])

#: Where the lights of a scene with more than ``MAX_LIGHTS`` are listed, read by every
#: program compiled with ``CLUSTERED_LIGHTS`` (``_clusters_inc.glsl``).
CLUSTERS = REGISTRY.define('ClusterBlock', 9, [
    UniformField('gridFromEye', UniformType.MAT4),
    UniformField('eyeFromGrid', UniformType.MAT4),
    UniformField('clusterLow', UniformType.IVEC4),
    UniformField('clusterHigh', UniformType.IVEC4),
    UniformField('clusterBits', UniformType.IVEC4),
    UniformField('clusterBase', UniformType.IVEC4),
    UniformField('clusterScale', UniformType.VEC4),
    UniformField('localLightsOff', UniformType.IVEC4),
])

#: What the pass in progress asks of every program that includes ``_oit_inc.glsl``.
PASS = REGISTRY.define('PassBlock', 6, [
    UniformField('oitPass', _I),
])

#: ``passes/bloom.py``: every draw of the bloom chain; the ring takes a record a draw.
BLOOM = REGISTRY.define('BloomBlock', LOCAL_BINDINGS, [
    UniformField('region', UniformType.VEC4),
    UniformField('bounds', UniformType.VEC4),
    UniformField('direction', UniformType.VEC2),
    UniformField('threshold', _F),
    UniformField('strength', _F),
])

#: ``passes/taapass.py``: the temporal resolve of one frame.
TAA = REGISTRY.define('TaaBlock', LOCAL_BINDINGS, [
    UniformField('reproject', UniformType.MAT4),
    UniformField('jitter', UniformType.VEC4),
    UniformField('texel', UniformType.VEC4),
    UniformField('clip', UniformType.VEC4),
])

#: ``passes/ambientocclusion.py``: the occlusion search and the correction of one frame.
AO = REGISTRY.define('AoBlock', LOCAL_BINDINGS, [
    UniformField('invProjection', UniformType.MAT4),
    UniformField('params', UniformType.VEC4),
    UniformField('sizes', UniformType.VEC4),
    UniformField('projection', UniformType.VEC4),
])

#: ``passes/hiz.py``: the level being drawn; the ring takes a record a level.
HIZ = REGISTRY.define('HizBlock', LOCAL_BINDINGS, [
    UniformField('level', _I),
])

#: ``passes/screenspacereflections.py``: the trace, the filter and the correction of one frame.
SSR = REGISTRY.define('SsrBlock', LOCAL_BINDINGS, [
    UniformField('invProjection', UniformType.MAT4),
    UniformField('projection', UniformType.MAT4),
    UniformField('eyeToPrevious', UniformType.MAT4),
    UniformField('params', UniformType.VEC4),
    UniformField('sizes', UniformType.VEC4),
    UniformField('history', UniformType.VEC4),
    UniformField('lobe', UniformType.VEC4),
])

#: ``passes/screenspacegi.py``: the search, the filter and the correction of one frame.
SSGI = REGISTRY.define('SsgiBlock', LOCAL_BINDINGS, [
    UniformField('invProjection', UniformType.MAT4),
    UniformField('eyeToPrevious', UniformType.MAT4),
    UniformField('params', UniformType.VEC4),
    UniformField('sizes', UniformType.VEC4),
    UniformField('projection', UniformType.VEC4),
])

#: ``passes/oit.py``: where the view's lower left corner is in the window.
OIT_COMPOSE = REGISTRY.define('OitComposeBlock', LOCAL_BINDINGS, [
    UniformField('origin', UniformType.VEC2),
])

#: ``character/gpuskeleton.py``: what the three skeleton compute programs are given, one record a dispatch.
SKELETON = REGISTRY.define('SkeletonBlock', LOCAL_BINDINGS, [
    UniformField('jointsPerFigure', _I),
    UniformField('figures', _I),
    UniformField('maskStride', _I),
    UniformField('targetCount', _I),
    UniformField('jointsPerTarget', _I),
])

#: ``scenegraph/vegetation/gpucull.py``: what a cull dispatch is given, one record a dispatch.
MAX_CULL_PLANES = 8
CULL = REGISTRY.define('CullBlock', LOCAL_BINDINGS, [
    UniformField('uPlanes', UniformType.VEC4, count=MAX_CULL_PLANES),
    UniformField('uPlaneCount', _I),
    UniformField('uDisc', UniformType.VEC3),
    UniformField('uExtent', UniformType.VEC3),
    UniformField('uCount', _I),
    UniformField('uCopies', UniformType.UINT),
    UniformField('uCommands', _I),
])

#: ``scenegraph/particles.py``: one particle system's look, matrices and material, one record a system.
MAX_FRAMES = 16
PARTICLE = REGISTRY.define('ParticleBlock', LOCAL_BINDINGS, [
    UniformField('uModelView', UniformType.MAT4),
    UniformField('uProjection', UniformType.MAT4),
    UniformField('uNormalMatrix', UniformType.MAT3),
    UniformField('uPointSize', UniformType.VEC3),
    UniformField('uPointAttenuation', UniformType.VEC3),
    UniformField('uEmissive', UniformType.VEC3),
    UniformField('uSpecular', UniformType.VEC3),
    UniformField('uTexRows', UniformType.VEC3, count=2),
    UniformField('uStartColor', UniformType.VEC4),
    UniformField('uEndColor', UniformType.VEC4),
    UniformField('uFrames', UniformType.VEC2, count=MAX_FRAMES * 4),
    UniformField('uSize', UniformType.VEC2),
    UniformField('uSizeRange', UniformType.VEC2),
    UniformField('uViewport', UniformType.VEC2),
    UniformField('uShape', _I),
    UniformField('uFrameCount', _I),
    UniformField('uLineWidth', _F),
    UniformField('uHasTexture', _I),
    UniformField('uRound', _I),
    UniformField('uLit', _I),
    UniformField('uCutoff', _F),
    UniformField('uAmbientIntensity', _F),
    UniformField('uShininess', _F),
])

#: ``scenegraph/spherebackground.py``: the sky sphere's matrices.
BACKDROP = REGISTRY.define('BackdropBlock', LOCAL_BINDINGS, [
    UniformField('modelViewMatrix', UniformType.MAT4),
    UniformField('projectionMatrix', UniformType.MAT4),
])

#: ``scenegraph/cubebackground.py``: the cube background's matrix.
FACES = REGISTRY.define('FacesBlock', LOCAL_BINDINGS, [
    UniformField('mvpMatrix', UniformType.MAT4),
])

#: ``scenegraph/gaussiansplats.py``: the splat program's matrices and flags, one record a draw.
SPLAT = REGISTRY.define('SplatBlock', LOCAL_BINDINGS, [
    UniformField('uModelView', UniformType.MAT4),
    UniformField('uProjection', UniformType.MAT4),
    UniformField('uTurn', UniformType.MAT3),
    UniformField('uViewport', UniformType.VEC2),
    UniformField('uDegree', _I),
    UniformField('uHarmonicTexels', _I),
    UniformField('uLinearColour', _I),
    UniformField('uHdrOutput', _I),
    UniformField('uShadeColour', _I),
    UniformField('uObjectId', UniformType.UINT),
])

#: ``scenegraph/terrain/ground.py``: the splat program's matrices, light and constants, one record a patch.
GROUND = REGISTRY.define('GroundBlock', LOCAL_BINDINGS, [
    UniformField('uModel', UniformType.MAT4),
    UniformField('uModelView', UniformType.MAT4),
    UniformField('uProjection', UniformType.MAT4),
    UniformField('uNormalMatrix', UniformType.MAT3),
    UniformField('sunDirEye', UniformType.VEC3),
    UniformField('sunColor', UniformType.VEC3),
    UniformField('skyColor', UniformType.VEC3),
    UniformField('groundAmbient', UniformType.VEC3),
    UniformField('worldMin', UniformType.VEC2),
    UniformField('worldSize', UniformType.VEC2),
    UniformField('numLayers', _I),
    UniformField('detailScale', _F),
    UniformField('macroScale', _F),
    UniformField('normalStrength', _F),
])

#: ``scenegraph/vegetation``: the instanced vegetation programs, one record a draw.  One layout
#: serves the mesh, the clump and the card programs, each reading the members it uses.
VEG = REGISTRY.define('VegBlock', LOCAL_BINDINGS, [
    UniformField('uModelView', UniformType.MAT4),
    UniformField('uProjection', UniformType.MAT4),
    UniformField('sunDirEye', UniformType.VEC3),
    UniformField('sunColor', UniformType.VEC3),
    UniformField('skyAmbient', UniformType.VEC3),
    UniformField('groundAmbient', UniformType.VEC3),
    UniformField('uUpEye', UniformType.VEC3),
    UniformField('uWidth', _F),
    UniformField('uNearFade', _F),
    UniformField('uFarFade', _F),
    UniformField('uNearCut', _F),
    UniformField('uSunLevel', _F),
    UniformField('uLodStart', _F),
    UniformField('uLodEnd', _F),
    UniformField('uFadeStart', _F),
    UniformField('uFadeEnd', _F),
    UniformField('uCutStart', _F),
    UniformField('uCutEnd', _F),
    UniformField('uDitherShift', _F),
])

#: ``passes/ibl.py``: the convolutions of the image-based light, one record for each face drawn.
IBL = REGISTRY.define('IblBlock', LOCAL_BINDINGS, [
    UniformField('envTurn', UniformType.MAT3),
    UniformField('envScale', UniformType.VEC3),
    UniformField('faceIndex', _I),
    UniformField('roughness', _F),
    UniformField('envResolution', _F),
    UniformField('envLod', _F),
])

#: ``scenegraph/hdrbackground.py``: the panorama sky's matrix and exposure.
SKY = REGISTRY.define('SkyBlock', LOCAL_BINDINGS, [
    UniformField('mvpMatrix', UniformType.MAT4),
    UniformField('skyExposure', _F),
    UniformField('hdrOutput', _I),
])


# -- the multiview table ------------------------------------------------------------------------

#: The binding point of ``ViewBlock``, the table of views a shared draw reaches.
VIEW_BINDING = 2

_VIEW_DATA = UniformStruct((
    UniformField('refToClip', UniformType.MAT4),
    UniformField('eye', UniformType.VEC4),
    UniformField('flags', UniformType.IVEC4),
))

_VIEW_REGISTRIES: dict[int, BlockRegistry] = {}


def view_block_registry(views: int) -> BlockRegistry:
    """A registry holding ``ViewBlock`` for programs compiled for ``views`` views.

    The block's length is the program's ``MULTIVIEW_VIEWS``, so each count has a registry of
    its own; the backend checks the block's size against the driver's with it.
    """
    registry = _VIEW_REGISTRIES.get(views)
    if registry is None:
        registry = _VIEW_REGISTRIES[views] = BlockRegistry()
        registry.define('ViewBlock', VIEW_BINDING, [UniformField('views', _VIEW_DATA, count=views, array=True)])
    return registry
