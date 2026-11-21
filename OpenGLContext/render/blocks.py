"""The engine's uniform blocks, each with the binding point every program reads it at.

The GLSL declaration of a block is in the shader that uses it and its member names and
order match the fields here; the backend checks the size of each block against the driver
when it links a program, and ``tests/unit/test_uniform_programs.py`` checks every member.
A binding point belongs to one block for every program, so a buffer bound once serves each
program that declares the block.
"""
from __future__ import annotations

from OpenGLContext.render.device import UniformField, UniformType
from OpenGLContext.render.uniforms import LOCAL_BINDINGS, BlockRegistry

__all__ = ['GROUND', 'IBL', 'ROUTE', 'VEG', 'OIT_COMPOSE', 'BLOOM', 'CLIP', 'DISPLAY', 'FOG', 'MAX_CLIP_PLANES', 'OVERLAY', 'PASS', 'REGISTRY', 'SKY']

#: Binding 1 is the material block and 2 the multiview table, which their passes bind and
#: declare in GLSL; binding 0 is not used.  The blocks below from 3 up are shared: every program
#: that declares one reads the buffer bound at its point, whichever module wrote it.
REGISTRY = BlockRegistry()

_F = UniformType.FLOAT
_I = UniformType.INT

#: The frame's display, read by every program that includes ``_tonemap_inc.glsl``:
#: ``passes.tonemapping.commit_display`` writes it.
DISPLAY = REGISTRY.define('DisplayBlock', 3, [
    UniformField('toneMapping', _I),
    UniformField('colorSpace', _I),
    UniformField('documentDisplay', _I),
    UniformField('exposure', _F),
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

#: ``passes/oit.py``: where the view's lower left corner is in the window.
OIT_COMPOSE = REGISTRY.define('OitComposeBlock', LOCAL_BINDINGS, [
    UniformField('origin', UniformType.VEC2),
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
