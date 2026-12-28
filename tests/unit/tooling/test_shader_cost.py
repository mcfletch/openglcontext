"""``scripts/shader_cost.py``, and the parts of the lit program it measures that a frame with nothing to show leaves out.

The driver's account of the programs it compiled is read from text; the programs are assembled and sized with the
SPIR-V tools where those are on ``PATH``.
"""
from __future__ import annotations

import importlib.util
import pathlib
import sys
import types
from types import ModuleType

import numpy as np
import pytest

from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.passes import flateffects, pbrpass, renderpass
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.testing.glcontext import current_binding
from OpenGLContext.testing.scenes import drawn_image, scene_context
from OpenGLContext.testing.paths import tests_root

SCRIPT = tests_root(__file__).parent / 'scripts' / 'shader_cost.py'


@pytest.fixture(scope='module')
def cost() -> ModuleType:
    spec = importlib.util.spec_from_file_location('shader_cost_under_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


needs_tools = pytest.mark.skipif(
    not all(__import__('shutil').which(tool) for tool in ('glslangValidator', 'spirv-opt', 'spirv-dis')),
    reason='the SPIR-V tools are not on PATH')

DRIVER = """\
Native code for unnamed fragment shader GLSL3 (src_hash 0x00000aaa) (sha1 1111)
SIMD8 shader: 106 instructions. 0 loops. 5094 cycles. 0:0 spills:fills, 10 sends, scheduled with mode top-down. Promoted 8 constants.
Native code for unnamed fragment shader GLSL3 (src_hash 0x00000aaa) (sha1 2222)
SIMD16 shader: 204 instructions. 0 loops. 7270 cycles. 0:0 spills:fills, 20 sends, scheduled with mode top-down.
Native code for unnamed fragment shader GLSL3 (src_hash 0x00000aaa) (sha1 3333)
SIMD32 shader: 383 instructions. 0 loops. 9000 cycles. 0:0 spills:fills, 6 sends, scheduled with mode top-down.
SIMD16 FS compile failed: Failure to register allocate.  Reduce number of live scalar values to avoid this.
SIMD32 FS compile failed: Failure to register allocate.  Reduce number of live scalar values to avoid this.
Native code for unnamed fragment shader GLSL4 (src_hash 0x2b5ccdef) (sha1 4444)
SIMD8 shader: 55904 instructions. 28 loops. 3303194 cycles. 1547:5089 spills:fills, 388 sends, scheduled with mode non-lifo.
"""


class TestTheDriversAccount:
    def test_each_program_is_one_row_with_the_widths_that_compiled(self, cost):
        programs = cost.parse_driver_report(DRIVER)
        assert [(p.source_hash, p.widths) for p in programs] == [('0x00000aaa', (8, 16, 32)), ('0x2b5ccdef', (8,))]

    def test_a_program_reports_its_widest_listing(self, cost):
        small, large = cost.parse_driver_report(DRIVER)
        assert (small.instructions, small.sends) == (383, 6)
        assert (large.instructions, large.loops, large.spills, large.fills, large.sends) == (55904, 28, 1547, 5089, 388)

    def test_the_widths_that_failed_belong_to_the_program_listed_after_them(self, cost):
        small, large = cost.parse_driver_report(DRIVER)
        assert small.failed == ()
        assert large.failed == (16, 32)

    def test_nothing_in_the_text_is_no_programs(self, cost):
        assert cost.parse_driver_report('Building a shader\nnothing compiled\n') == []

    def test_the_table_lists_the_largest_program_first_and_leaves_out_the_small(self, cost):
        table = cost.driver_table(cost.parse_driver_report(DRIVER)).splitlines()
        assert table[1].split()[0] == '0x2b5ccdef'
        assert 'failed' in table[1]
        assert len(cost.driver_table(cost.parse_driver_report(DRIVER), minimum=1000).splitlines()) == 2


class TestTheMarkersOfACompileRun:
    """``--compile`` writes a line before each variant, which names the programs the driver lists after it."""

    MARKED = ("shader_cost: compiling plain\n" + DRIVER.split('Native code for unnamed fragment shader GLSL4')[0]
              + "shader_cost: compiling cutout\n" + 'Native code for unnamed fragment shader GLSL4' + DRIVER.split('GLSL4', 1)[1])

    def test_a_program_is_labelled_with_the_variant_compiled_before_it_was_listed(self, cost):
        programs = cost.parse_driver_report(self.MARKED)
        assert [(p.source_hash, p.label) for p in programs] == [('0x00000aaa', 'plain'), ('0x2b5ccdef', 'cutout')]

    def test_a_program_listed_before_any_marker_has_no_label(self, cost):
        assert [p.label for p in cost.parse_driver_report(DRIVER)] == ['', '']

    def test_the_table_names_the_variant(self, cost):
        rows = cost.driver_table(cost.parse_driver_report(self.MARKED)).splitlines()
        assert rows[1].split()[1] == 'cutout' and rows[2].split()[1] == 'plain'

    def test_the_command_writes_its_marker_before_the_variant_is_drawn(self, cost, gl_context, capfd):
        cost.main(['--compile', 'plain'])
        assert 'shader_cost: compiling plain' in capfd.readouterr().err


class TestTheSizeOfAModule:
    LISTING = """\
               OpEntryPoint Fragment %main "main"
       %void = OpTypeVoid
      %float = OpTypeFloat 32
   %fragColor = OpVariable %_ptr_Output_v4float Output
       %main = OpFunction %void None %3
          %5 = OpLabel
          %9 = OpLoad %v4float %a
         %10 = OpImageSampleImplicitLod %v4float %9 %c
         %11 = OpFAdd %v4float %10 %10
               OpLoopMerge %12 %13 None
         %12 = OpLabel
         %14 = OpImageFetch %v4float %9 %c
               OpReturn
               OpFunctionEnd
"""

    def test_the_instructions_that_make_a_value_are_counted_and_the_declarations_are_not(self, cost):
        found = cost.spirv_cost(self.LISTING)
        assert (found.ops, found.blocks, found.loops, found.samples) == (4, 2, 1, 2)

    def test_the_phis_of_a_loop_header_are_the_values_the_loop_carries(self, cost):
        listing = """\
         %10 = OpLabel
         %11 = OpPhi %float %c %5 %12 %13
         %14 = OpPhi %float %c %5 %15 %13
               OpLoopMerge %16 %13 None
         %13 = OpLabel
         %17 = OpPhi %float %c %10 %c %12
               OpBranchConditional %b %10 %16
"""
        assert cost.spirv_cost(listing).carried == 2


class TestAssemblingAVariant:
    def test_a_plain_program_has_no_debug_views_and_no_texture_layers(self, cost):
        source = cost.lit_source(cost.VARIANTS['plain'])
        assert '#define PBR_DEBUG_VIEWS 0' in source
        assert '#define USE_TEXTURE_LAYERS 0' in source

    def test_a_program_with_the_part_has_it(self, cost):
        source = cost.lit_source(cost.VARIANTS['layers'], debug_views=True)
        assert '#define USE_TEXTURE_LAYERS 1' in source
        assert '#define PBR_DEBUG_VIEWS 1' in source

    def test_every_part_is_the_program_the_context_compiles_without_a_choice(self, cost):
        source = cost.lit_source(None)
        assert '#define USE_TEXTURE_LAYERS 1' in source
        assert '#define USE_CLEARCOAT 1' in source

    def test_the_shadow_read_order_is_the_one_asked_for(self, cost):
        assert '#define SHADOW_READS_EAGER 1' in cost.lit_source(frozenset(), eager=True)
        assert '#define SHADOW_READS_EAGER 0' in cost.lit_source(frozenset())

    def test_a_text_is_replaced_once_and_a_missing_one_is_an_error(self, cost):
        assert cost.edited('a b a', [('a', 'c')]) == 'c b a'
        with pytest.raises(ValueError, match='not in the source'):
            cost.edited('a b', [('x', 'y')])

    def test_the_command_prints_the_assembled_source(self, cost, capsys):
        assert cost.main(['--source', '--edit', 'void main() {=>void main() { // edited', 'plain']) == 0
        text = capsys.readouterr().out
        assert text.startswith('#version 330 core')
        assert 'void main() { // edited' in text

    def test_an_edit_without_an_arrow_is_refused(self, cost):
        with pytest.raises(SystemExit):
            cost.main(['--source', '--edit', 'no arrow', 'plain'])

    def test_a_variant_that_is_not_one_is_refused(self, cost):
        with pytest.raises(SystemExit):
            cost.main(['nosuch'])


class TestLoopsTakeTheirBoundsFromUniforms:
    """A loop bounded by a constant is written out once for each trip by a driver; one bounded by a uniform is one body."""

    def test_the_layers_of_a_chain_and_the_zones_of_a_draw_are_counted_by_the_draw(self, cost):
        source = cost.lit_source(None)
        assert 'for (int i = 0; i < textureLayerCount; ++i)' in source
        assert 'for (int i = zoneLayers - 1; i >= 0; --i)' in source
        assert 'for (int i = 0; i < MAX_TEXTURE_LAYERS' not in source
        assert 'for (int i = MAX_ZONE_LAYERS - 1' not in source

    def test_the_reads_of_a_zones_own_probe_are_one_body_each(self, cost):
        source = cost.lit_source(cost.VARIANTS['zone-probes-own'])
        assert source.count('for (int bits = zoneOwnBits, i = 0; bits != 0; bits >>= 1, ++i)') == 2
        assert 'i < MAX_ZONE_LAYERS' not in source

    def test_a_program_without_texture_layers_has_none_to_count(self, cost):
        assert 'const int textureLayerCount = 0;' in cost.lit_source(cost.VARIANTS['plain'])
        assert 'uniform int textureLayerCount;' in cost.lit_source(cost.VARIANTS['layers'])


class TestTheGBufferIsClearedAtTheEnd:
    """A value set at the top and read at the bottom is in registers all the way between."""

    def test_the_attachments_a_path_did_not_write_are_cleared_after_the_body(self, cost):
        source = cost.lit_source(cost.VARIANTS['plain'])
        body = source[source.index('void shadeFragment()'):source.index('void main()')]
        main = source[source.index('void main()'):]
        assert 'gNormal = vec4(0.0);' not in body
        assert 'if (!gbufferWritten) {' in main and 'gNormal = vec4(0.0);' in main
        assert body.count('gbufferWritten = true;') == 2


class TestEagerShadowsAreReadBeforeTheWalk:
    """The slots are resolved after the material is worked out and just before the lights are walked."""

    def test_the_slots_are_resolved_once_between_the_material_and_the_walk(self, cost):
        source = cost.lit_source(cost.VARIANTS['plain'], eager=True)
        body = source[source.index('void shadeFragment()'):source.index('void main()')]
        assert body.count('resolveShadows(lightShadow);') == 1
        assert body.index('float roughness = roughnessFactor;\n    if (specGlossMode) {') < body.index('resolveShadows(lightShadow);')
        assert body.index('resolveShadows(lightShadow);') < body.index('LightWalk walk')

    def test_the_ablation_that_resolves_them_early_moves_the_call(self, cost):
        source = cost.lit_source(cost.VARIANTS['plain'], eager=True)
        spec = importlib.util.spec_from_file_location('frame_bench_under_test', SCRIPT.with_name('frame_bench.py'))
        assert spec is not None and spec.loader is not None
        bench = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = bench
        spec.loader.exec_module(bench)
        moved = cost.edited(source, bench.SHADER_EDITS['early-shadows'])
        body = moved[moved.index('void shadeFragment()'):moved.index('void main()')]
        assert body.count('resolveShadows(lightShadow);') == 1
        assert body.index('resolveShadows(lightShadow);') < body.index('float roughness = roughnessFactor;\n    if (specGlossMode) {')


class TestFogIsWorkedOutOnce:
    """The distance's fog equation is one call however many places the fog is laid over the colour."""

    def test_a_finished_colour_asks_for_the_share_once_and_lays_it_over_twice(self, cost):
        source = cost.lit_source(cost.VARIANTS['plain'])
        body = source[source.index('vec3 finished('):source.index('// Linear HDR colour')]
        assert body.count('fogShare()') == 1
        assert body.count('mix(color, fogColor, fog)') == 2


@needs_tools
class TestTheSizeOfEachVariant:
    """What the structure of the program gives: the variants are sized, and a part left out is code left out."""

    def test_a_plain_program_is_a_fraction_of_the_one_with_every_part(self, cost):
        plain = cost.measure(cost.lit_source(cost.VARIANTS['plain']))
        everything = cost.measure(cost.lit_source(None))
        assert plain.ops * 4 < everything.ops

    def test_the_debug_views_are_code_only_where_one_is_asked_for(self, cost):
        plain = cost.measure(cost.lit_source(frozenset()))
        shown = cost.measure(cost.lit_source(frozenset(), debug_views=True))
        assert shown.ops > plain.ops + 500

    def test_texture_layers_are_code_only_in_the_program_that_has_the_part(self, cost):
        plain = cost.measure(cost.lit_source(frozenset()))
        layered = cost.measure(cost.lit_source(cost.VARIANTS['layers']))
        assert layered.ops > plain.ops + 1000

    def test_the_soft_shadow_code_is_code_only_where_it_is_asked_for(self, cost):
        hard = cost.measure(cost.lit_source(frozenset()))
        soft = cost.measure(cost.lit_source(frozenset(), soft_shadows=True))
        assert soft.ops > hard.ops + 50
        assert soft.loops >= hard.loops + 3

    def test_one_tone_curve_is_less_code_than_every_curve_and_its_inverse(self, cost):
        every = cost.measure(cost.lit_source(frozenset()))
        one = cost.measure(cost.lit_source(frozenset(), tone_curve=1))
        assert one.ops + 100 < every.ops

    def test_the_lightmap_is_code_only_in_the_program_that_has_the_part(self, cost):
        plain = cost.measure(cost.lit_source(frozenset()))
        mapped = cost.measure(cost.lit_source(frozenset({'lightmap'})))
        assert mapped.ops > plain.ops + 50

    def test_the_slots_of_a_plain_program_are_read_by_one_loop_body(self, cost):
        plain = cost.measure(cost.lit_source(frozenset()))
        assert plain.loops <= 10
        assert plain.samples <= 20

    def test_the_light_walk_carries_its_two_sums_and_its_counter(self, cost):
        """A light the walk skips leaves the one before it in the loop's variable, which holds every member live across the walk."""
        plain = cost.measure(cost.lit_source(frozenset(), clustered=True, tone_curve=1))
        assert plain.carried <= 12

    def test_the_command_prints_a_row_for_a_variant(self, cost, capsys):
        assert cost.main(['plain']) == 0
        lines = capsys.readouterr().out.splitlines()
        assert lines[0].split()[0] == 'variant'
        assert lines[1].split()[0] == 'plain'
        assert int(lines[1].split()[2]) > 0

    def test_a_source_that_does_not_compile_is_an_error_with_the_message(self, cost):
        with pytest.raises(ValueError):
            cost.measure('#version 330 core\nvoid main() { nosuch(); }\n')


class TestTheDebugViewsAreCompiledOnRequest:
    def test_a_program_asked_for_the_views_has_them_and_one_asked_to_stop_does_not(self):
        program = pbrpass.PBRShaderProgram()
        program.texture_budget = 16
        assert '#define PBR_DEBUG_VIEWS 0' in program._lit_parts(None).defines
        assert program.set_debug_views(True) is True
        assert program.set_debug_views(True) is False
        assert '#define PBR_DEBUG_VIEWS 1' in program._lit_parts(None).defines
        assert program.set_debug_views(False) is True

    def test_a_change_moves_the_variants_version_so_the_draws_look_their_program_up_again(self):
        program = pbrpass.PBRShaderProgram()
        before = program.variants_version
        program.set_debug_views(True)
        assert program.variants_version == before + 1

    @pytest.mark.parametrize(('view', 'wanted'), [('off', False), ('normal', True), ('shadow', True)])
    def test_the_pass_gives_its_program_the_views_when_the_definition_names_one(self, view, wanted):
        class Host(flateffects._FlatEffectsMixin):
            contextDefinition = ContextDefinition(drawing={'debugView': view})
        program = pbrpass.PBRShaderProgram()
        Host().prepareDebugViews(program)
        assert program.debug_views is wanted

    def test_a_program_without_the_choice_is_left_alone(self):
        class Host(flateffects._FlatEffectsMixin):
            contextDefinition = ContextDefinition(drawing={'debugView': 'normal'})
        program = types.SimpleNamespace()
        Host().prepareDebugViews(program)
        assert vars(program) == {}


def _ball():
    material = PhysicalMaterial(baseColor=(1.0, 0.0, 0.0), metallic=0.7, roughness=0.3)
    return [basenodes.NavigationInfo(headlight=False, type=['NONE']), basenodes.Viewpoint(position=(0.0, 0.0, 3.0)),
            basenodes.DirectionalLight(direction=(-1.0, 0.0, 0.0), intensity=2.0),
            basenodes.Shape(geometry=basenodes.Sphere(radius=1.0), appearance=basenodes.Appearance(material=material))]


class TestAFrameChangesItsViewWithoutRestarting:
    def test_a_context_asked_for_a_view_after_drawing_the_scene_draws_the_view(self):
        with scene_context(_ball(), size=(64, 64), environment={'OPENGLCONTEXT_IBL': 'off', 'OPENGLCONTEXT_TONE_MAPPING': 'none'},
                           drawing={'debugView': 'off'}) as context:
            for _ in range(3):
                scene = drawn_image(context).astype(int)
            program = renderpass.current_pass().getShaderProgram()
            assert program.debug_views is False
            context.contextDefinition.drawing.debugView = 'metallic'
            for _ in range(3):
                shown = drawn_image(context).astype(int)
            assert program.debug_views is True
            centre = shown[32, 32, :3] / 255.0
            assert np.allclose(centre, [0.7] * 3, atol=0.02)
            assert np.abs(scene - shown).max() > 20
            context.contextDefinition.drawing.debugView = 'off'
            for _ in range(3):
                back = drawn_image(context).astype(int)
            assert program.debug_views is False
            assert np.array_equal(back, scene)



class TestCompilingOnTheDriver:
    """A variant compiled and drawn once on the current context, so a driver's own account of it is written."""

    def test_a_variant_is_compiled_and_drawn_without_an_error(self, cost, gl_context):
        GL = current_binding()
        program = cost.compile_on_driver(cost.lit_source(cost.VARIANTS['plain']), cost.vertex_defines())
        assert GL.glGetProgramiv(program, GL.GL_LINK_STATUS)
        assert GL.glGetError() == 0
        GL.glDeleteProgram(program)

    def test_a_g_buffer_variant_is_drawn_into_eight_attachments_and_the_framebuffer_it_replaced_is_put_back(self, cost, gl_context):
        GL = current_binding()
        before = int(GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING))
        seen = []
        made = cost._gbuffer_target

        def watched():
            target = made()
            seen.append(int(GL.glGetIntegerv(GL.GL_MAX_DRAW_BUFFERS)) and [int(GL.glGetIntegerv(GL.GL_DRAW_BUFFER0 + index)) for index in range(8)])
            return target
        cost._gbuffer_target = watched
        try:
            program = cost.compile_on_driver(cost.lit_source(cost.VARIANTS['plain'], gbuffer=True), cost.vertex_defines(True), True)
        finally:
            cost._gbuffer_target = made
        assert seen == [[GL.GL_COLOR_ATTACHMENT0 + index for index in range(8)]]
        assert GL.glGetError() == 0
        assert int(GL.glGetIntegerv(GL.GL_DRAW_FRAMEBUFFER_BINDING)) == before
        GL.glDeleteProgram(program)

    def test_every_sampler_of_the_program_has_a_unit_of_its_own_where_the_driver_has_the_units(self, cost, gl_context):
        GL = current_binding()
        program = cost.compile_on_driver(cost.lit_source(cost.VARIANTS['layers']), cost.vertex_defines())
        GL.glUseProgram(program)
        GL.glValidateProgram(program)
        assert GL.glGetProgramiv(program, GL.GL_VALIDATE_STATUS), GL.glGetProgramInfoLog(program)
        GL.glUseProgram(0)
        GL.glDeleteProgram(program)

    def test_the_command_compiles_each_variant_and_names_its_program(self, cost, gl_context, capsys):
        assert cost.main(['--compile', 'plain', 'cutout']) == 0
        out = capsys.readouterr().out.splitlines()
        assert [line.split()[0] for line in out if line.startswith(('plain', 'cutout'))] == ['plain', 'cutout']
        assert all('GLSL' in line for line in out if line.startswith(('plain', 'cutout')))

    def test_the_program_of_a_frame_with_screen_space_passes_writes_the_attachments_and_lists_the_lights_by_cell(self, cost, gl_context, capsys):
        plain = cost.lit_source(cost.VARIANTS['plain'])
        wide = cost.lit_source(cost.VARIANTS['plain'], gbuffer=True, clustered=True)
        assert '#define PBR_GBUFFER 0' in plain and '#define CLUSTERED_LIGHTS 0' in plain
        assert '#define PBR_GBUFFER 1' in wide and '#define CLUSTERED_LIGHTS 1' in wide
        assert cost.main(['--compile', '--gbuffer', '--clustered', 'plain']) == 0
        assert 'GLSL' in capsys.readouterr().out

    def test_a_source_that_does_not_compile_is_an_error_with_the_message(self, cost, gl_context):
        with pytest.raises(ValueError, match='does not compile'):
            cost.compile_on_driver('#version 330 core\nvoid main() { nonsense }\n', [])

    def test_the_driver_table_names_the_program_each_row_is(self, cost):
        table = cost.driver_table(cost.parse_driver_report(DRIVER))
        assert 'GLSL4' in table and 'GLSL3' in table
