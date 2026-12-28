"""The lighting options read their environment variables where nothing set the field (plans/TEMPORAL-AND-SCREEN-SPACE-LIGHTING.md).

A program that has not written a field of its definition, ``oglc-view`` among them, is configured by the variables
alone.
"""
import pytest

from OpenGLContext import contextdefinition, renderoptions
from OpenGLContext.passes import renderpass
from OpenGLContext.testing.scenes import drawn_image, scene_context

SETTINGS = {
    'quality.temporalAA': ('taau', 'OPENGLCONTEXT_TAA'),
    'quality.renderScale': (0.75, 'OPENGLCONTEXT_RENDER_SCALE'),
    'quality.adapt': ('resolution', 'OPENGLCONTEXT_QUALITY_ADAPT'),
    'quality.textureLodBias': (-0.5, 'OPENGLCONTEXT_TEXTURE_LOD_BIAS'),
    'occlusion.method': ('rays', 'OPENGLCONTEXT_AO'),
    'occlusion.radius': (1.5, 'OPENGLCONTEXT_AO_RADIUS'),
    'gi.method': ('rays', 'OPENGLCONTEXT_GI'),
    'gi.range': (12.0, 'OPENGLCONTEXT_RAY_GI_RANGE'),
    'gi.rays': (3, 'OPENGLCONTEXT_RAY_GI_RAYS'),
    'gi.intensity': (2.0, 'OPENGLCONTEXT_RAY_GI_INTENSITY'),
    'gi.cell': (2.5, 'OPENGLCONTEXT_RAY_GI_CELL'),
    'gi.reference': (4, 'OPENGLCONTEXT_RAY_GI_REFERENCE'),
    'gi.far': (9.0, 'OPENGLCONTEXT_RAY_GI_FAR'),
    'reflections.method': ('screen', 'OPENGLCONTEXT_REFLECTIONS'),
    'shadowing.method': ('rays', 'OPENGLCONTEXT_SHADOW_METHOD'),
    'drawing.depthPrepass': ('opaque', 'OPENGLCONTEXT_DEPTH_PREPASS'),
    'reflections.maxRoughness': (0.25, 'OPENGLCONTEXT_SSR_MAX_ROUGHNESS'),
    'gi.probeGrid': (False, 'OPENGLCONTEXT_PROBE_GRID'),
    'gi.sceneProbeGrid': (True, 'OPENGLCONTEXT_SCENE_PROBE_GRID'),
    'drawing.debugView': ('shadow', 'OPENGLCONTEXT_DEBUG_VIEW'),
    'quality.target': (9.5, 'OPENGLCONTEXT_QUALITY_TARGET_MS'),
    'quality.levelDetail': (0.5, 'OPENGLCONTEXT_LEVEL_DETAIL'),
    'quality.shadingRate': ('2x1', 'OPENGLCONTEXT_LIT_SHADING_RATE'),
    'drawing.vertexLighting': ('cutouts', 'OPENGLCONTEXT_VERTEX_LIGHTING'),
    'shadowing.mapReads': ('eager', 'OPENGLCONTEXT_SHADOW_READS'),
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
        group, field = name.split('.')
        assert getattr(getattr(source, group), field) == value


@pytest.mark.parametrize('name', sorted(SETTINGS))
def test_a_field_somebody_wrote_outranks_the_variable(name):
    value, variable = SETTINGS[name]
    if isinstance(value, bool):
        other = not value
    elif isinstance(value, str):
        other = next(each for each in renderoptions.CHOICES[name] if each != value)
    elif isinstance(value, int):
        other = value + 1
    else:
        other = value + 0.25
    with renderoptions.scoped_env({variable: text(value)}):
        source = contextdefinition.ContextDefinition()
        group, field = name.split('.')
        setattr(getattr(source, group), field, other)
        kind = renderoptions.OPTIONS[name].kind
        read = {'flag': renderoptions.option_flag, 'choice': renderoptions.option_choice,
                'number': renderoptions.option_number, 'integer': renderoptions.option_integer}[kind]
        assert read(source, name) == other


def test_a_number_from_the_variable_is_held_to_its_range():
    with renderoptions.scoped_env({'OPENGLCONTEXT_RENDER_SCALE': '3', 'OPENGLCONTEXT_SSR_MAX_ROUGHNESS': '-1',
                                   'OPENGLCONTEXT_AO_RADIUS': '0'}):
        assert renderoptions.option_default('quality.renderScale') == 1.0
        assert renderoptions.option_default('reflections.maxRoughness') == 0.0
        assert renderoptions.option_default('occlusion.radius') == 0.05


def test_a_frame_of_a_context_whose_options_the_variables_set_writes_the_g_buffer():
    from OpenGLContext.scenegraph import basenodes
    from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
    ball = basenodes.Shape(geometry=basenodes.Sphere(radius=1.0),
                           appearance=basenodes.Appearance(material=PhysicalMaterial(baseColor=(0.5, 0.5, 0.5))))
    with renderoptions.scoped_env({'OPENGLCONTEXT_AO': 'screen', 'OPENGLCONTEXT_TAA': 'taa'}):
        with scene_context([ball], size=(64, 64)) as context:
            drawn_image(context)
            drawn_image(context)
            pass_ = renderpass.current_pass()
            assert pass_.framePlan.gbuffer  # noqa: SLF001 whether the pass wrote the G-buffer this frame
            assert pass_._temporal is not None  # noqa: SLF001 the pass made its resolve
