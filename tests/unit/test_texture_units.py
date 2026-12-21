"""The texture units the engine's samplers are assigned never coincide.

Two active samplers of different types on one unit make the driver refuse every draw that uses the program
(``GL_INVALID_OPERATION``), so each constant that names a unit names one of its own.
"""
from OpenGLContext.passes import lightclusterpass, pbrpass, probegridpass, scatter, transmission
from OpenGLContext.passes.drawruns import DRAW_RECORD_UNIT
from OpenGLContext.passes.instancemotion import INSTANCE_MOTION_UNIT
from OpenGLContext.passes.reflection import REFLECTION_UNIT
from OpenGLContext.passes.shaderpass_shadow import _ShadowUniformMixin  # noqa: PLC2701 the class the units are constants of
from OpenGLContext.scenegraph.fogcoordinate import FOG_DEPTH_UNIT
from OpenGLContext.scenegraph.skinning import PREVIOUS_PALETTE_UNIT, SKIN_PALETTE_UNIT


def units_by_name():
    """Every unit the lit program's samplers are assigned, by what is bound there."""
    found = {'material ' + name: unit for name, unit in pbrpass.PBR_UNITS.items() if name != 'lightmap'}
    found.update({'extension ' + name: unit for name, unit in pbrpass.PBR_EXT_UNITS.items()})
    found.update({
        'transmission backdrop': transmission.TRANSMISSION_UNIT,
        'shadow array': _ShadowUniformMixin.SHADOW_ARRAY_UNIT, 'shadow array raw': _ShadowUniformMixin.SHADOW_ARRAY_RAW_UNIT,
        'texture layer cube': pbrpass.LAYER_CUBE_UNIT, 'texture layer volume': pbrpass.LAYER_VOLUME_UNIT,
        'projector images': pbrpass.PROJECTOR_UNIT, 'borrowed brdf': pbrpass.BORROWED_BRDF_UNIT,
        'planar reflection': REFLECTION_UNIT, 'joint palette': SKIN_PALETTE_UNIT, 'previous joint palette': PREVIOUS_PALETTE_UNIT,
        'fog depths': FOG_DEPTH_UNIT, 'volume scatter': scatter.SCATTER_UNIT, 'instance motion': INSTANCE_MOTION_UNIT,
        'light clusters': lightclusterpass.LIGHT_CLUSTER_UNIT, 'draw records': DRAW_RECORD_UNIT,
        'probe grid coefficients': probegridpass.PROBE_GRID_UNITS[0], 'probe grid visibility': probegridpass.PROBE_GRID_UNITS[1],
    })
    return found


def test_no_two_samplers_of_the_lit_program_share_a_unit():
    by_unit = {}
    for name, unit in units_by_name().items():
        by_unit.setdefault(unit, []).append(name)
    shared = {unit: names for unit, names in by_unit.items() if len(names) > 1}
    assert not shared, shared
