"""The lighting options read their environment variables where nothing set the field (plans/TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md).

A program that has not written a field of its definition, ``oglc-view`` among them, is configured by the variables
alone.
"""
import pytest

from OpenGLContext import contextdefinition, renderoptions
from OpenGLContext.passes import renderpass
from OpenGLContext.testing.scenes import drawn_image, scene_context

SETTINGS = {
    'temporalAA': ('taau', 'OPENGLCONTEXT_TAA'),
    'renderScale': (0.75, 'OPENGLCONTEXT_RENDER_SCALE'),
    'dynamicResolution': (True, 'OPENGLCONTEXT_DYNAMIC_RESOLUTION'),
    'textureLodBias': (-0.5, 'OPENGLCONTEXT_TEXTURE_LOD_BIAS'),
    'ambientOcclusion': ('gtao', 'OPENGLCONTEXT_AO'),
    'ambientOcclusionRadius': (1.5, 'OPENGLCONTEXT_AO_RADIUS'),
    'screenSpaceGI': (True, 'OPENGLCONTEXT_SSGI'),
    'rayTracedGI': (True, 'OPENGLCONTEXT_RAY_GI'),
    'rayTracedGIRange': (12.0, 'OPENGLCONTEXT_RAY_GI_RANGE'),
    'rayTracedGIRays': (3, 'OPENGLCONTEXT_RAY_GI_RAYS'),
    'rayTracedGIIntensity': (2.0, 'OPENGLCONTEXT_RAY_GI_INTENSITY'),
    'rayTracedGICell': (2.5, 'OPENGLCONTEXT_RAY_GI_CELL'),
    'rayTracedGIReference': (4, 'OPENGLCONTEXT_RAY_GI_REFERENCE'),
    'rayTracedGIFar': (9.0, 'OPENGLCONTEXT_RAY_GI_FAR'),
    'screenSpaceReflections': (True, 'OPENGLCONTEXT_SSR'),
    'ssrMaxRoughness': (0.25, 'OPENGLCONTEXT_SSR_MAX_ROUGHNESS'),
    'probeGrid': (False, 'OPENGLCONTEXT_PROBE_GRID'),
    'sceneProbeGrid': (True, 'OPENGLCONTEXT_SCENE_PROBE_GRID'),
    'debugView': ('shadow', 'OPENGLCONTEXT_DEBUG_VIEW'),
    'qualityLadder': (True, 'OPENGLCONTEXT_QUALITY_LADDER'),
    'qualityTarget': (9.5, 'OPENGLCONTEXT_QUALITY_TARGET_MS'),
    'levelDetail': (0.5, 'OPENGLCONTEXT_LEVEL_DETAIL'),
    'litShadingRate': ('2x1', 'OPENGLCONTEXT_LIT_SHADING_RATE'),
    'vertexLighting': ('cutouts', 'OPENGLCONTEXT_VERTEX_LIGHTING'),
    'shadowReads': ('eager', 'OPENGLCONTEXT_SHADOW_READS'),
}


def text(value):
    return str(value).lower() if isinstance(value, bool) else str(value)


def test_the_table_holds_each_lighting_option():
    assert set(SETTINGS) <= set(renderoptions.OPTIONS)


@pytest.mark.parametrize('name', sorted(SETTINGS))
def test_a_variable_sets_the_option_of_a_definition_nobody_wrote(name):
    value, variable = SETTINGS[name]
    renderoptions.reset_env_cache()
    with renderoptions.scoped_env({variable: text(value)}):
        source = contextdefinition.ContextDefinition()
        kind = renderoptions.OPTIONS[name].kind
        read = {'flag': renderoptions.option_flag, 'choice': renderoptions.option_choice,
                'number': renderoptions.option_number, 'integer': renderoptions.option_integer}[kind]
        assert read(source, name) == value
        assert getattr(source, name) == value


@pytest.mark.parametrize('name', sorted(SETTINGS))
def test_a_field_somebody_wrote_outranks_the_variable(name):
    value, variable = SETTINGS[name]
    if isinstance(value, bool):
        other = not value
    elif isinstance(value, str):
        other = renderoptions.CHOICES[name][0]
    elif isinstance(value, int):
        other = value + 1
    else:
        other = value + 0.25
    with renderoptions.scoped_env({variable: text(value)}):
        source = contextdefinition.ContextDefinition()
        setattr(source, name, other)
        kind = renderoptions.OPTIONS[name].kind
        read = {'flag': renderoptions.option_flag, 'choice': renderoptions.option_choice,
                'number': renderoptions.option_number, 'integer': renderoptions.option_integer}[kind]
        assert read(source, name) == other


def test_a_number_from_the_variable_is_held_to_its_range():
    with renderoptions.scoped_env({'OPENGLCONTEXT_RENDER_SCALE': '3', 'OPENGLCONTEXT_SSR_MAX_ROUGHNESS': '-1',
                                   'OPENGLCONTEXT_AO_RADIUS': '0'}):
        assert renderoptions.option_default('renderScale') == 1.0
        assert renderoptions.option_default('ssrMaxRoughness') == 0.0
        assert renderoptions.option_default('ambientOcclusionRadius') == 0.05


def test_a_frame_of_a_context_whose_options_the_variables_set_writes_the_g_buffer():
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=1.0),
                           appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.5, 0.5, 0.5))))
    with renderoptions.scoped_env({'OPENGLCONTEXT_AO': 'gtao', 'OPENGLCONTEXT_TAA': 'taa'}):
        with scene_context([ball], size=(64, 64)) as context:
            drawn_image(context)
            drawn_image(context)
            pass_ = renderpass.current_pass()
            assert pass_.framePlan.gbuffer  # noqa: SLF001 whether the pass wrote the G-buffer this frame
            assert pass_._temporal is not None  # noqa: SLF001 the pass made its resolve
