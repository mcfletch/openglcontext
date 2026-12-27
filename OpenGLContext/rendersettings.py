"""The settings nodes a :class:`~OpenGLContext.contextdefinition.ContextDefinition` holds its rendering options in.

Each node gathers the options of one subject, and the definition holds one of each::

    ContextDefinition(api='vulkan', reflections={'method': 'rays'}, fog={'enabled': True, 'density': 2.0})
    context.contextDefinition.quality.temporalAA = 'taa'

A field's environment variable, default and the graphics APIs that act on it are its entry ``group.field`` of
:data:`~OpenGLContext.renderoptions.OPTIONS`.  Reading a field nothing assigned answers the variable's value or the
default and stores nothing, so the passes can tell the two apart.

The nodes are extension nodes of the ``OpenGLContext`` component: X3D documents of each encoding and VRML97 worlds name
them and are written with them.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from vrml import field, fieldtypes, node
from vrml.x3d import components

from OpenGLContext import renderoptions

__all__ = ['GROUPS', 'UnstoredString', 'merged', 'option_field', 'ShadowSettings', 'LightSettings', 'ReflectionSettings', 'OcclusionSettings',
           'GlobalIlluminationSettings', 'WaterSettings', 'FogSettings', 'QualitySettings', 'DrawingSettings']


class _UnstoredDefault(field.Field):
    """A field whose default a read answers without storing it on the node.

    The node then has a value of its own only where one was assigned, to any value, the default included, so reading a setting
    changes nothing :mod:`~OpenGLContext.renderoptions` reports of it.  Every rendering option is declared this way.  A read
    makes the default anew, so a change made to the value read in place (an item of a grid) is not kept: assign the field.
    """

    def getDefault(self, client: Any = None) -> Any:
        return self.coerce(super().getDefault())


class _UnstoredInt32(_UnstoredDefault, fieldtypes.SFInt32):
    fieldType = 'SFInt32'


class _UnstoredBool(_UnstoredDefault, fieldtypes.SFBool):
    fieldType = 'SFBool'


class _UnstoredFloat(_UnstoredDefault, fieldtypes.SFFloat):
    fieldType = 'SFFloat'


class UnstoredString(_UnstoredDefault, fieldtypes.SFString):
    """A string field that a read stores nothing for."""

    fieldType = 'SFString'


class _UnstoredInt32List(_UnstoredDefault, fieldtypes.MFInt32):
    fieldType = 'MFInt32'


#: The unstored field type of each kind of rendering option.
_OPTION_FIELDS = {
    'flag': _UnstoredBool, 'unless': _UnstoredBool, 'number': _UnstoredFloat, 'integer': _UnstoredInt32,
    'integers': _UnstoredInt32List, 'choice': UnstoredString, 'text': UnstoredString,
}


def option_field(option: str) -> Any:
    """The field of the rendering option ``option``, a key of :data:`~OpenGLContext.renderoptions.OPTIONS`; named by the part after its dot."""
    return field.newField(option.rpartition('.')[2], _OPTION_FIELDS[renderoptions.OPTIONS[option].kind], 1,
                          lambda: renderoptions.option_default(option))


class _SettingsNode(node.Node):
    COMPONENT = ('OpenGLContext', 1)
    SINCE = '4.0'


class ShadowSettings(_SettingsNode):
    """How shadows are drawn.  ``ContextDefinition.shadows`` switches them on and off."""

    PROTO = 'ShadowSettings'

    #: ``maps``, or ``rays`` for shadows traced by ray query on a device that has them (api='vulkan'), a device without drawing the
    #: maps.  See docs/vulkan.rst.
    method = option_field('shadowing.method')
    #: Lights whose alpha-masked casters are traced into the depth pre-pass, where traced shadows are drawn.
    maskLights = option_field('shadowing.maskLights')
    #: Have the traced shadows follow the animated figures.
    figures = option_field('shadowing.figures')
    #: Draw a point light's six faces in one pass where the driver can write gl_Layer from a vertex shader.
    layeredCubes = option_field('shadowing.layeredCubes')
    #: Shadow map reads taken across the source of a light that has a size.
    sourceReads = option_field('shadowing.sourceReads')
    #: When the lit programs read a light's shadow map: ``lazy`` where the light reaches the fragment, ``eager`` for every slot before
    #: the light walk, ``auto`` by the driver.  See docs/renderpasses.rst#shadow-reads
    mapReads = option_field('shadowing.mapReads')


class LightSettings(_SettingsNode):
    """The lights of glowing surfaces, and how the device passes choose among many lights."""

    PROTO = 'LightSettings'

    #: Have each shape whose material glows light the scene around it.
    emissive = option_field('lights.emissive')
    #: The emissive channel a shape has to reach to give a light.
    emissiveThreshold = option_field('lights.emissiveThreshold')
    #: Metres beyond which the lights of glowing shapes that are close together are shaded as one; 0 shades each.
    mergeDistance = option_field('lights.mergeDistance')
    #: The lights in a cluster beyond which the traced frame samples them instead of walking them all.
    sampleFrom = option_field('lights.sampleFrom')
    #: Pixels that share one light sample.
    sampleShare = option_field('lights.sampleShare')
    #: Sample the nearest lights more often than the far ones.
    sampleNearest = option_field('lights.sampleNearest')


class ReflectionSettings(_SettingsNode):
    """Reflections of what is on screen and by ray.  The planar mirrors are fields of the definition."""

    PROTO = 'ReflectionSettings'

    #: ``off``, ``screen`` for reflections traced in the depth buffer with probes where the trace finds nothing, or ``rays`` for ray
    #: query on a device that has it (api='vulkan'), a device without drawing ``screen``.  See docs/vulkan.rst.
    method = option_field('reflections.method')
    #: Surfaces rougher than this take no screen-space reflection, from 0 to 1.
    maxRoughness = option_field('reflections.maxRoughness')
    #: Pixels that share one traced reflection ray.
    rayShare = option_field('reflections.rayShare')


class OcclusionSettings(_SettingsNode):
    """Ambient occlusion, which darkens indirect light only."""

    PROTO = 'OcclusionSettings'

    #: ``off``, ``screen`` for ground-truth occlusion from the frame's depth and normals, or ``rays`` for ray query on a device that
    #: has it (api='vulkan'), a device without drawing ``screen``.
    method = option_field('occlusion.method')
    #: The distance in metres within which a surface occludes another.
    radius = option_field('occlusion.radius')
    #: Pixels that share one traced occlusion ray.
    rayShare = option_field('occlusion.rayShare')


class GlobalIlluminationSettings(_SettingsNode):
    """Diffuse bounce light and the light-probe grids.  See docs/lighting-pipeline.rst."""

    PROTO = 'GlobalIlluminationSettings'

    #: ``off``, ``screen`` for bounce light gathered from what is on screen in place of part of the environment's, or ``rays`` for
    #: rays traced by ray query on a device that has it (api='vulkan'), in place of the environment's diffuse light, the screen-space
    #: gather and the diffuse part of ambient occlusion; a device without draws ``screen``.
    method = option_field('gi.method')
    #: How far in metres a traced ray looks for a surface; one that finds none brings the environment's light.
    range = option_field('gi.range')
    #: Rays a traced pixel sends each frame, from 1 to 16. A traced pixel stands for 2 x 2 pixels of the frame, so 1 is a ray for
    #: a quarter of them.
    rays = option_field('gi.rays')
    #: Multiplies the light the rays gather, 1 being the light as it arrives.
    intensity = option_field('gi.intensity')
    #: The side in metres of a cell of the irradiance cache, a grid of 32 x 16 x 32 cells about the camera.
    cell = option_field('gi.cell')
    #: The distance in metres from the eye beyond which a pixel takes the light of the irradiance cache where it is and sends no
    #: ray, 0 for rays at every distance.
    far = option_field('gi.far')
    #: Path length of the reference trace, 0 for the traced bounce light as it is drawn: from 1 to 16 each ray of a pixel follows
    #: that many surface hits, lit by the frame's lights and the surfaces' emission, with no cache and no frame before, which is
    #: what the bounce light is measured against.
    reference = option_field('gi.reference')
    #: Light what moves from the scene's LightProbeGrid, where it has one. Off draws the environment's own diffuse light.
    #: See docs/probegrid.rst.
    probeGrid = option_field('gi.probeGrid')
    #: Light a scene that has no LightProbeGrid of its own from one the pass lays over the scene's box and captures a few probes a
    #: frame, so glowing surfaces and the bounces between surfaces light it. Read where ``probeGrid`` is on.
    sceneProbeGrid = option_field('gi.sceneProbeGrid')


class WaterSettings(_SettingsNode):
    """How water reflects.  See docs/water.rst."""

    PROTO = 'WaterSettings'

    #: Shade water by ray query, on a device that has it (api='vulkan').
    traced = option_field('water.traced')
    #: Pixels that share one traced water ray.
    reflectionShare = option_field('water.reflectionShare')
    #: How far in metres a traced water ray reaches; 0 for no limit.
    reflectionReach = option_field('water.reflectionReach')
    #: How the ripples enter a traced reflection: ``traced`` in the ray, ``shaded`` afterwards.
    reflectionRipple = option_field('water.reflectionRipple')
    #: The scale the traced water reflection is drawn at.
    reflectionScale = option_field('water.reflectionScale')


class FogSettings(_SettingsNode):
    """Volumetric fog, on the WebGPU and Vulkan passes."""

    PROTO = 'FogSettings'

    #: Draw the scene's fog as a volume that the lights light.
    enabled = option_field('fog.enabled')
    #: The distance in metres the fog's grid reaches from the eye.
    range = option_field('fog.range')
    #: The cells of the grid across, down and away.
    grid = option_field('fog.grid')
    #: Multiplies the density of the scene's fog.
    density = option_field('fog.density')
    #: Lights whose halos are drawn sharp.
    haloLights = option_field('fog.haloLights')


class QualitySettings(_SettingsNode):
    """The resolution a frame is drawn at, and what follows the frame time."""

    PROTO = 'QualitySettings'

    #: ``off``, ``taa`` for temporal anti-aliasing, or ``taau`` to draw at ``renderScale`` and resolve to the window.
    temporalAA = option_field('quality.temporalAA')
    #: The fraction of the window's size a ``taau`` frame is drawn at, from 0.25 to 1.
    renderScale = option_field('quality.renderScale')
    #: What follows the GPU's time: ``off``, ``resolution`` (the render scale of a ``taau`` frame), ``settings`` (the quality ladder,
    #: at the scale named) or ``ladder`` (the ladder, then the render scale).  A frame that is read back is drawn at the scale named
    #: under ``ladder`` and ``settings``.
    adapt = option_field('quality.adapt')
    #: Added to the mip bias a resolve from a lower resolution applies to material textures, log2(renderScale); negative sharpens.
    textureLodBias = option_field('quality.textureLodBias')
    #: The GPU time in milliseconds the ladder aims at.
    target = option_field('quality.target')
    #: The share of the window's coverage the levels of detail are chosen for.
    levelDetail = option_field('quality.levelDetail')
    #: Pixels shaded once by the lit pass of a surface that discards nothing: ``1x1``, ``2x1`` or ``2x2``.
    #: See docs/vulkan.rst#vulkan-shading-rate.
    shadingRate = option_field('quality.shadingRate')


class DrawingSettings(_SettingsNode):
    """How the draws and the GL objects are made, and the debug view."""

    PROTO = 'DrawingSettings'

    #: Draws one input or term of the PBR lighting in place of the lit colour: ``off``, or one of ``renderoptions.DEBUG_VIEWS``.
    #: See docs/lighting-pipeline.rst.
    debugView = option_field('drawing.debugView')
    #: The depth-only pass before the opaque draws: ``default`` (on for the WebGPU and Vulkan passes, off for the OpenGL ones),
    #: ``off``, ``opaque``, ``cutouts`` (the alpha-masked surfaces too) or ``auto`` (the OpenGL passes choose by timing).
    #: See docs/renderpasses.rst.
    depthPrepass = option_field('drawing.depthPrepass')
    #: Copy the depth of the opaque draws with a blit where the driver can.
    opaqueDepthBlit = option_field('drawing.opaqueDepthBlit')
    #: Draw shapes from records.
    shapeRecords = option_field('drawing.shapeRecords')
    #: Hold the material blocks in one pool.
    materialPool = option_field('drawing.materialPool')
    #: Hold the static meshes in one pool.
    meshPool = option_field('drawing.meshPool')
    #: Draw neighbouring pooled meshes in one call.
    drawRuns = option_field('drawing.drawRuns')
    #: Skip the shapes that were seen nowhere in the frames before.
    temporalVisibility = option_field('drawing.temporalVisibility')
    #: Frames a hidden shape is skipped before it is drawn again.
    temporalVisibilityFrames = option_field('drawing.temporalVisibilityFrames')
    #: The time in milliseconds a frame spends uploading meshes and textures; 0 for no limit.
    uploadMilliseconds = option_field('drawing.uploadMilliseconds')
    #: Upload meshes on a thread of their own.
    backgroundUploads = option_field('drawing.backgroundUploads')
    #: Where the diffuse light of the lit surfaces is worked out: ``off`` at each pixel, ``cutouts`` at the vertices for the
    #: alpha-masked surfaces whose material says ``auto``, ``all`` for every surface the class can light.  A material's ``lighting``
    #: outranks it.  See docs/renderpasses.rst#vertex-lit
    vertexLighting = option_field('drawing.vertexLighting')


#: The settings node class each group of a definition holds, by field name.
GROUPS: dict[str, type[_SettingsNode]] = {
    'shadowing': ShadowSettings, 'lights': LightSettings, 'reflections': ReflectionSettings, 'occlusion': OcclusionSettings,
    'gi': GlobalIlluminationSettings, 'water': WaterSettings, 'fog': FogSettings, 'quality': QualitySettings,
    'drawing': DrawingSettings,
}

components.register(*GROUPS.values())


def merged(*definitions: Mapping[str, Any]) -> dict[str, Any]:
    """The keyword arguments of a definition made of ``definitions``, a later one's value winning.

    A rendering group given as a mapping is merged field by field, where ``{**one, **other}`` would replace the whole group::

        merged({'reflections': {'method': 'rays'}}, {'reflections': {'rayShare': 2}})
        # {'reflections': {'method': 'rays', 'rayShare': 2}}
    """
    found: dict[str, Any] = {}
    for definition in definitions:
        for name, value in definition.items():
            if name in GROUPS and isinstance(value, Mapping) and isinstance(found.get(name), Mapping):
                value = {**found[name], **value}
            found[name] = value
    return found
