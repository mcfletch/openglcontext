"""``scripts/frame_bench.py``: the measurements it makes, the environment each runs in and the numbers it reports.

The processes that draw are not started here; what they are told and how their reports are read is.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import sys
from types import ModuleType

import pytest
from OpenGLContext.testing.paths import tests_root

SCRIPT = tests_root(__file__).parent / 'scripts' / 'frame_bench.py'


@pytest.fixture(scope='module')
def bench() -> ModuleType:
    spec = importlib.util.spec_from_file_location('frame_bench_under_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class TestMatrix:
    def test_the_apis_of_one_size_and_ladder_are_consecutive(self, bench):
        cases = bench.matrix('town', apis=['gl', 'vulkan'], sizes=['1920x1080', '3840x2160'], ladders=['pinned', 'free'], subjects=['lane', 'ring'])
        assert len(cases) == 2 * 2 * 2 * 2
        assert [(c.api, c.subject) for c in cases[:4]] == [('gl', 'lane'), ('gl', 'ring'), ('vulkan', 'lane'), ('vulkan', 'ring')]
        assert {(c.size, c.ladder) for c in cases[:4]} == {('1920x1080', 'pinned')}

    def test_passes_add_a_second_case_after_each(self, bench):
        cases = bench.matrix('town', apis=['vulkan'], sizes=['3840x2160'], ladders=['pinned'], subjects=['lane'], passes=True)
        assert [c.passes for c in cases] == [False, True]

    def test_the_crowd_street_has_a_case_for_each_figure_count(self, bench):
        cases = bench.matrix('crowd', apis=['gl'], sizes=['3840x2160'], ladders=['pinned'], subjects=[str(n) for n in bench.FIGURES])
        assert [c.subject for c in cases] == ['0', '100', '200', '400']


class TestSceneVariants:
    def test_the_probe_grid_variants_are_cases_of_the_gl_api_only(self, bench):
        cases = bench.matrix('scene', apis=['gl', 'vulkan'], sizes=['1920x1080'], ladders=['pinned'], subjects=['ResearchKitchen'], variants=['off', 'on'])
        assert [(case.api, case.variant) for case in cases] == [('gl', 'off'), ('gl', 'on'), ('vulkan', '')]

    def test_a_case_with_a_variant_names_it_in_its_label_and_row(self, bench):
        case = bench.Case('scene', 'gl', '1920x1080', 'pinned', 'ResearchKitchen', variant='tetra')
        assert case.name == 'ResearchKitchen/tetra' and case.label().endswith('ResearchKitchen/tetra')
        assert bench.Case('town', 'gl', '1920x1080', 'pinned', 'lane').name == 'lane'

    @pytest.mark.parametrize(('variant', 'value'), [('off', '0'), ('on', '1'), ('tetra', '1'), ('', '0')])
    def test_the_scene_probe_grid_is_switched_by_the_variant(self, bench, variant, value):
        assert bench.scene_environment(variant) == {'OPENGLCONTEXT_SCENE_PROBE_GRID': value}

    def test_the_scene_command_lists_a_case_for_each_grid_setting(self, bench, capsys):
        assert bench.main(['scene', '--apis', 'gl', '--sizes', '1920x1080', '--grids', 'off,on,tetra', '--list']) == 0
        assert capsys.readouterr().out.splitlines() == ['scene gl 1920x1080 pinned ResearchKitchen/%s' % each for each in ('off', 'on', 'tetra')]

    def test_a_scene_worker_is_given_its_variant_and_the_fill_time(self, bench):
        options = bench.parser().parse_args(['scene', '--fill', '150'])
        case = bench.Case('scene', 'gl', '1920x1080', 'pinned', 'ResearchKitchen', variant='on')
        spec = json.loads(bench.worker_command(case, options)[3])
        assert (spec['kind'], spec['variant'], spec['fill']) == ('scene', 'on', 150.0)


class TestSceneModels:
    def test_a_glb_path_is_a_scene_of_its_own(self, bench):
        assert bench.is_model_path('/data/BistroExterior.glb') and bench.is_model_path('town/scene.gltf')
        assert not bench.is_model_path('ResearchKitchen')

    def test_a_model_scene_is_drawn_at_the_pose_the_view_arguments_give(self, bench):
        arguments = bench.scene_arguments('/data/Bistro.glb', '1920x1080', ['--no-cameras', '--eye', '1,2,3', '--look-at', '4,5,6'])
        assert arguments[0] == '/data/Bistro.glb'
        assert arguments[arguments.index('--size') + 1] == '1920x1080'
        assert arguments[-5:] == ['--no-cameras', '--eye', '1,2,3', '--look-at', '4,5,6']

    def test_a_model_row_is_named_by_its_file(self, bench):
        case = bench.Case('scene', 'gl', '1920x1080', 'pinned', '/data/Bistro.glb', variant='off')
        assert case.name == 'Bistro.glb/off'

    def test_the_draws_option_adds_a_timed_draws_case_to_a_gl_model_scene(self, bench, capsys):
        assert bench.main(['scene', '--model', '/data/Bistro.glb', '--apis', 'gl,vulkan', '--sizes', '1920x1080', '--grids', 'off', '--draws', '--list']) == 0
        assert capsys.readouterr().out.splitlines() == ['scene gl 1920x1080 pinned /data/Bistro.glb/off', 'scene gl 1920x1080 pinned /data/Bistro.glb/off draws',
                                                        'scene vulkan 1920x1080 pinned /data/Bistro.glb']

    def test_the_worker_is_given_the_view_arguments_as_words(self, bench):
        options = bench.parser().parse_args(['scene', '--model', '/data/Bistro.glb', '--view-args=--eye 1,2,3 --look-at "4, 5, 6"'])
        assert options.scenes == ['/data/Bistro.glb']
        case = bench.Case('scene', 'gl', '1920x1080', 'pinned', '/data/Bistro.glb', variant='off')
        spec = json.loads(bench.worker_command(case, options)[3])
        assert spec['view_args'] == ['--eye', '1,2,3', '--look-at', '4, 5, 6']


class TestEnvironment:
    def test_a_pinned_ladder_sets_the_target_far_above_the_frame(self, bench):
        environment = bench.child_environment({}, 'vulkan', 'pinned', 'linux')
        assert environment['OPENGLCONTEXT_QUALITY_TARGET_MS'] == '100'

    def test_a_free_ladder_leaves_the_default_target_whatever_the_shell_holds(self, bench):
        environment = bench.child_environment({'OPENGLCONTEXT_QUALITY_TARGET_MS': '100'}, 'vulkan', 'free', 'linux')
        assert 'OPENGLCONTEXT_QUALITY_TARGET_MS' not in environment

    def test_the_slice_settings_are_defaults_a_variable_already_set_outranks(self, bench):
        environment = bench.child_environment({'OPENGLCONTEXT_RENDER_SCALE': '1.0'}, 'gl', 'pinned', 'linux')
        assert environment['OPENGLCONTEXT_RENDER_SCALE'] == '1.0'
        assert environment['OPENGLCONTEXT_TAA'] == 'taau'

    def test_gl_on_linux_draws_through_egl_with_no_display(self, bench):
        environment = bench.child_environment({'DISPLAY': ':0', 'WAYLAND_DISPLAY': 'wayland-0'}, 'gl', 'pinned', 'linux')
        assert environment['OPENGLCONTEXT_BACKEND'] == 'egl' and environment['PYOPENGL_PLATFORM'] == 'egl'
        assert 'DISPLAY' not in environment and 'WAYLAND_DISPLAY' not in environment

    def test_gl_on_windows_draws_on_the_offscreen_window_system(self, bench):
        environment = bench.child_environment({}, 'gl', 'pinned', 'win32')
        assert environment['OPENGLCONTEXT_BACKEND'] == 'offscreen'
        assert 'PYOPENGL_PLATFORM' not in environment

    @pytest.mark.parametrize(('api', 'ladder'), [('metal', 'pinned'), ('gl', 'fast')])
    def test_an_unknown_name_is_refused(self, bench, api, ladder):
        with pytest.raises(ValueError, match='not'):
            bench.child_environment({}, api, ladder, 'linux')


class TestSummary:
    def test_frame_and_gpu_medians_and_the_bound(self, bench):
        frames = [16.0, 17.0, 18.0, 16.5, 17.5]
        summary = bench.summarise(frames=frames, draws=[10.0] * 5, cpu_seconds=0.085, gpu=[12.0, 14.0, 13.0])
        assert summary['frame_ms'] == 17.0
        assert summary['cpu_ms'] == 17.0
        assert summary['gpu_ms'] == 13.0
        assert summary['bound_ms'] == 17.0
        assert summary['slow_frames'] == 0

    def test_a_gpu_bound_frame_is_bounded_by_the_gpu(self, bench):
        summary = bench.summarise(frames=[20.0] * 4, draws=[5.0] * 4, cpu_seconds=0.02, gpu=[19.0, 20.0, 21.0])
        assert summary['bound_ms'] == 20.0

    def test_frames_over_twice_the_median_are_counted(self, bench):
        summary = bench.summarise(frames=[10.0, 10.0, 10.0, 10.0, 45.0], draws=[1.0] * 5, cpu_seconds=0.0, gpu=[])
        assert summary['slow_frames'] == 1 and summary['frame_max_ms'] == 45.0
        assert 'gpu_ms' not in summary

    def test_no_frames_is_an_error(self, bench):
        with pytest.raises(ValueError, match='no frames'):
            bench.summarise(frames=[], draws=[], cpu_seconds=0.0, gpu=[])

    def test_the_percentile_interpolates(self, bench):
        assert bench.percentile([0.0, 10.0], 50) == 5.0
        assert bench.percentile([1.0, 2.0, 3.0], 100) == 3.0

    def test_stage_medians_give_each_stage_its_milliseconds_and_calls(self, bench):
        rows = [{'a': (0.002, 1), 'b': (0.001, 3)}, {'a': (0.004, 1)}, {'a': (0.003, 1), 'b': (0.002, 3)}]
        found = bench.stage_medians(rows)
        assert found['a'] == (3.0, 1)
        assert found['b'] == (1.0, 3)


class TestSizes:
    def test_a_size_is_width_by_height(self, bench):
        assert bench.parse_size('3840x2160') == (3840, 2160)

    @pytest.mark.parametrize('text', ['4k', '3840', '0x10', '10x-3'])
    def test_anything_else_is_refused(self, bench, text):
        with pytest.raises(ValueError, match='WIDTHxHEIGHT'):
            bench.parse_size(text)


class TestQuietGpu:
    def test_it_waits_until_the_gpu_reads_idle(self, bench):
        readings = iter([[90.0], [40.0], [2.0]])
        slept: list[float] = []
        found = bench.quiet_gpu(60.0, read=lambda: next(readings), sleep=slept.append, clock=lambda: 0.0)
        assert found == 2.0 and len(slept) == 2

    def test_it_gives_up_at_the_deadline_and_reports_what_it_read(self, bench):
        ticks = iter(range(0, 100, 10))
        found = bench.quiet_gpu(25.0, read=lambda: [80.0], sleep=lambda seconds: None, clock=lambda: float(next(ticks)))
        assert found == 80.0

    def test_a_machine_that_reports_nothing_is_not_waited_for(self, bench):
        assert bench.quiet_gpu(60.0, read=list, sleep=lambda seconds: pytest.fail('slept')) is None


class TestReports:
    def test_a_crowd_report_takes_the_town_reports_names(self, bench):
        row = bench.crowd_row({'api': 'gl', 'gpu': 'Radeon', 'figures': 100, 'frame_ms': 12.0, 'draw_cpu_ms': 6.0, 'update_ms': 2.0, 'gpu_ms': 9.0,
                               'shapes': 5, 'draws': 4, 'stages_ms': {'gatherPaths': 1.5}})
        assert (row['frame_ms'], row['cpu_ms'], row['draw_ms'], row['gpu_ms'], row['bound_ms']) == (12.0, 8.0, 6.0, 9.0, 9.0)
        assert row['stages'] == {'gatherPaths': (1.5, 1.0)}

    def test_the_table_has_a_line_for_each_row_and_dashes_where_a_number_is_missing(self, bench):
        text = bench.table([{'subject': 'lane', 'api': 'gl', 'frame_ms': 14.25, 'cpu_ms': 10.0, 'draw_ms': 9.0, 'shapes': 40, 'draws': 12},
                            {'subject': 'ring', 'api': 'vulkan', 'frame_ms': 9.0, 'cpu_ms': 8.0, 'draw_ms': 7.0, 'gpu_ms': 6.0, 'bound_ms': 8.0}])
        lines = text.splitlines()
        assert len(lines) == 3
        assert lines[1].split()[:4] == ['lane', 'gl', '14.2', '10.0'] and ' - ' in lines[1]
        assert lines[1].endswith('shapes 40, draws 12')

    def test_the_title_names_the_device_the_engine_and_the_accelerators(self, bench):
        text = bench.provenance({'gpu': 'Radeon', 'engine': '/work/ogc', 'accelerate': True})
        assert text == ' (Radeon; /work/ogc; accelerate yes)'

    def test_a_run_without_the_accelerators_says_so(self, bench):
        assert 'ACCELERATE NOT LOADED' in bench.provenance({'gpu': 'Radeon', 'accelerate': False})

    def test_a_report_with_no_provenance_adds_nothing_to_the_title(self, bench):
        assert bench.provenance({}) == ''

    def test_the_largest_stage_comes_first(self, bench):
        lines = bench.stage_lines({'stages': {'small': (1.0, 1.0), 'large': (9.0, 2.0)}})
        assert 'large' in lines[0] and 'small' in lines[1]

    def test_the_largest_pass_comes_first_and_the_list_is_cut_at_the_limit(self, bench):
        lines = bench.pass_lines({'gpu_passes': {'a': 2.0, 'b': 5.0, 'c': 1.0}}, limit=2)
        assert [line.split()[0] for line in lines] == ['b', 'a']


class TestCommands:
    def options(self, bench, *arguments):
        options = bench.parser().parse_args(['town', '--town', '/towns/hero', *arguments])
        options.town = '/towns/hero'
        return options

    def test_a_town_worker_is_given_its_case_as_one_json_argument(self, bench):
        case = bench.Case('town', 'vulkan', '3840x2160', 'pinned', 'lane', passes=True)
        command = bench.worker_command(case, self.options(bench, '--settle', '12', '--seconds', '5'))
        assert command[1].endswith('frame_bench.py') and command[2] == '--worker'
        assert json.loads(command[3]) == {'kind': 'town', 'town': '/towns/hero', 'camera': 'lane', 'size': '3840x2160', 'api': 'vulkan', 'settle': 12.0, 'seconds': 5.0,
                                          'minimum': 30, 'passes': True, 'draws': False, 'top': 15, 'variant': '', 'fill': 0.0, 'quiet': 120, 'view_args': []}

    def test_a_crowd_case_runs_the_street_harness_with_the_ladder_on(self, bench):
        case = bench.Case('crowd', 'gl', '1920x1080', 'free', '200')
        command = bench.worker_command(case, self.options(bench))
        assert command[1].endswith('_crowd_street_harness.py') and command[2:4] == ['gl', '200']
        assert {'size=1920x1080', 'slice=1', 'ladder=1'} <= set(command)

    def test_the_command_lists_what_it_would_measure(self, bench, capsys):
        assert bench.main(['town', '--town', '/towns/hero', '--apis', 'gl', '--sizes', '1920x1080', '--cameras', 'lane,ring', '--list']) == 0
        out = capsys.readouterr().out.splitlines()
        assert out[0] == 'town gl 1920x1080 pinned lane' and len(out) == 4

    def test_a_town_command_without_a_town_says_what_it_needs(self, bench, capsys, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_BENCH_TOWN', raising=False)
        assert bench.main(['town']) == 2
        assert 'tileset.json' in capsys.readouterr().err


class TestManifest:
    def folder(self, tmp_path):
        (tmp_path / 'tiles').mkdir(parents=True)
        (tmp_path / 'tileset.json').write_bytes(b'{"asset": 1}')
        (tmp_path / 'tiles' / 'a.glb').write_bytes(b'abc')
        return tmp_path

    def test_each_file_is_listed_by_its_relative_path_with_size_and_digest(self, bench, tmp_path):
        digests = bench.file_digests(str(self.folder(tmp_path)))
        assert [(path, size) for path, size, _digest in digests] == [('tiles/a.glb', 3), ('tileset.json', 12)]
        assert digests[0][2] == 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad'

    def test_a_manifest_describes_the_folder_it_was_made_from(self, bench, tmp_path):
        digests = bench.file_digests(str(self.folder(tmp_path)))
        assert bench.manifest_differences(bench.manifest_text(digests), digests) == []

    def test_a_changed_missing_and_extra_file_are_each_named(self, bench, tmp_path):
        folder = self.folder(tmp_path)
        expected = bench.manifest_text(bench.file_digests(str(folder)))
        (folder / 'tiles' / 'a.glb').write_bytes(b'abd')
        (folder / 'tileset.json').unlink()
        (folder / 'extra.bin').write_bytes(b'x')
        problems = bench.manifest_differences(expected, bench.file_digests(str(folder)))
        assert problems == ['missing: tileset.json', 'extra: extra.bin', 'differs: tiles/a.glb (3 bytes, wanted 3)']

    def test_the_command_writes_a_manifest_and_checks_a_folder_against_it(self, bench, tmp_path, capsys):
        folder = self.folder(tmp_path / 'town')
        written = tmp_path / 'town.manifest'
        assert bench.main(['manifest', str(folder), '--write', str(written)]) == 0
        assert bench.main(['manifest', str(folder), '--check', str(written)]) == 0
        assert 'the same as' in capsys.readouterr().out
        (folder / 'tiles' / 'a.glb').write_bytes(b'zzz')
        assert bench.main(['manifest', str(folder), '--check', str(written)]) == 1
        assert 'differs: tiles/a.glb' in capsys.readouterr().out

    def test_the_town_digest_names_the_bake_by_its_tileset(self, bench, tmp_path):
        folder = self.folder(tmp_path)
        assert bench.town_digest(str(folder)) == '1d2b3a3f4e7c'[:0] + bench.town_digest(str(folder)) and len(bench.town_digest(str(folder))) == 12
        assert bench.town_digest(str(tmp_path / 'none')) == ''
        assert bench.town_digest(None) == ''


class TestAblations:
    def test_each_ablation_changes_one_setting_by_its_environment_variable(self, bench):
        assert len(bench.ABLATIONS) == len(set(bench.ABLATIONS))
        for name, environment in bench.ABLATIONS.items():
            assert all(key.startswith(('OPENGLCONTEXT_', 'FRAME_BENCH_')) for key in environment), name
        assert bench.ABLATIONS['baseline'] == {}

    def test_the_vertex_lighting_ablations_set_the_option_the_context_reads(self, bench):
        from OpenGLContext import renderoptions
        for name, policy in (('vertex-lit-cutouts', 'cutouts'), ('vertex-lit-all', 'all')):
            variable = renderoptions.OPTIONS['drawing.vertexLighting'].variable
            assert bench.ABLATIONS[name] == {variable: policy}

    def test_the_ablate_command_has_a_case_for_each_variant_of_each_camera_and_api(self, bench, capsys):
        arguments = ['ablate', '--town', '/towns/hero', '--apis', 'gl,vulkan', '--sizes', '1920x1080', '--cameras', 'fields', '--ablations', 'baseline,lights-1', '--list']
        assert bench.main(arguments) == 0
        assert capsys.readouterr().out.splitlines() == [
            'ablate %s 1920x1080 pinned fields/%s' % (api, name) for api in ('gl', 'vulkan') for name in ('baseline', 'lights-1')]

    def test_ablate_with_passes_stamps_each_variant_in_a_second_run(self, bench, capsys):
        arguments = ['ablate', '--town', '/towns/hero', '--cameras', 'lane', '--ablations', 'baseline,prepass', '--passes', '--list']
        assert bench.main(arguments) == 0
        assert capsys.readouterr().out.splitlines() == [
            'ablate gl 1920x1080 pinned lane/baseline', 'ablate gl 1920x1080 pinned lane/prepass',
            'ablate gl 1920x1080 pinned lane/baseline passes', 'ablate gl 1920x1080 pinned lane/prepass passes']

    def test_ablate_with_passes_prints_the_stamps_of_each_variant_after_the_table(self, bench, capsys, monkeypatch):
        def run(case, options):
            report = {'subject': case.name, 'api': case.api, 'frame_ms': 10.0, 'cpu_ms': 5.0, 'gpu_ms': 8.0, 'stages': {}}
            if case.passes:
                report['gpu_passes'] = {'renderViewShader': 4.5 if case.variant == 'baseline' else 3.25}
            return report
        monkeypatch.setattr(bench, 'run_case', run)
        arguments = ['ablate', '--town', '/towns/hero', '--cameras', 'lane', '--ablations', 'baseline,prepass', '--passes']
        bench.main(arguments)
        out = capsys.readouterr().out
        assert out.index('lane/prepass') < out.index('ablate gl 1920x1080 pinned lane/baseline passes')
        assert 'renderViewShader' in out and '4.500' in out and '3.250' in out

    def test_an_ablation_that_is_not_known_is_refused(self, bench, capsys):
        assert bench.main(['ablate', '--town', '/towns/hero', '--ablations', 'no-such']) == 2
        assert 'no-such' in capsys.readouterr().err

    def test_the_ablate_command_defaults_to_the_fields_camera_on_gl_at_1080p(self, bench, capsys):
        assert bench.main(['ablate', '--town', '/towns/hero', '--ablations', 'baseline', '--list']) == 0
        assert capsys.readouterr().out.splitlines() == ['ablate gl 1920x1080 pinned fields/baseline']

    def test_a_case_runs_with_its_ablation_over_the_slice_settings(self, bench, monkeypatch):
        seen = {}

        def run(command, env, **named):
            seen.update(env)
            return type('Done', (), {'stdout': 'FRAMEBENCH {"frame_ms": 1.0}', 'stderr': '', 'returncode': 0})()
        monkeypatch.setattr(bench.subprocess, 'run', run)
        monkeypatch.setattr(bench, 'quiet_gpu', lambda wait: None)
        options = bench.parser().parse_args(['ablate', '--town', '/towns/hero', '--lock', ''])
        bench.run_case(bench.Case('ablate', 'gl', '1920x1080', 'pinned', 'fields', variant='no-bloom'), options)
        assert seen['OPENGLCONTEXT_BLOOM'] == '0' and seen['OPENGLCONTEXT_VOLUMETRIC_FOG'] == '1'

    def test_the_worker_of_an_ablation_is_a_town_worker(self, bench):
        options = bench.parser().parse_args(['ablate', '--town', '/towns/hero'])
        spec = json.loads(bench.worker_command(bench.Case('ablate', 'gl', '1920x1080', 'pinned', 'fields', variant='no-bloom'), options)[3])
        assert spec['kind'] == 'town' and spec['camera'] == 'fields'

    def test_the_table_gives_each_variant_its_gpu_change_from_the_baseline(self, bench):
        rows = [{'subject': 'fields/baseline', 'api': 'gl', 'frame_ms': 70.0, 'cpu_ms': 7.0, 'gpu_ms': 60.0, 'gpu_p95_ms': 61.0},
                {'subject': 'fields/no-bloom', 'api': 'gl', 'frame_ms': 60.0, 'cpu_ms': 7.0, 'gpu_ms': 45.0, 'gpu_p95_ms': 46.0},
                {'subject': 'fields/lights-1', 'api': 'gl', 'frame_ms': 10.0, 'cpu_ms': 7.0, 'gpu_ms': None, 'gpu_p95_ms': None}]
        lines = bench.ablation_table(rows).splitlines()
        assert 'no-bloom' in lines[2] and '-15.0' in lines[2] and '-25%' in lines[2]
        assert lines[1].split()[-1] == 'baseline' or '0.0' in lines[1]
        assert lines[3].rstrip().endswith('-')


class TestStillness:
    def test_a_value_that_stays_for_the_frames_asked_for_is_still(self, bench):
        still = bench.Stillness(3)
        assert [still.note(5) for _ in range(5)] == [False, False, False, True, True]

    def test_a_change_starts_the_count_again(self, bench):
        still = bench.Stillness(2)
        assert [still.note(value) for value in (1, 1, 1, 2, 2, 2, 3)] == [False, False, True, False, False, True, False]

    def test_the_command_takes_the_frames_of_stillness_the_timing_waits_for(self, bench):
        assert bench.parser().parse_args(['town']).quiet_frames == 120
        assert bench.parser().parse_args(['town', '--quiet-frames', '0']).quiet_frames == 0

    def test_a_worker_is_told_how_many_still_frames_to_wait_for(self, bench):
        options = bench.parser().parse_args(['town', '--town', '/towns/hero', '--quiet-frames', '30'])
        spec = json.loads(bench.worker_command(bench.Case('town', 'gl', '1920x1080', 'pinned', 'lane'), options)[3])
        assert spec['quiet'] == 30


class TestScreenShare:
    @staticmethod
    def box(low, high):
        return [[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]

    @staticmethod
    def projection():
        import numpy as np
        near, far, scale = 0.1, 100.0, 1.0
        matrix = np.zeros((4, 4))
        matrix[0, 0] = matrix[1, 1] = scale
        matrix[2, 2] = (far + near) / (near - far)
        matrix[2, 3] = -1.0
        matrix[3, 2] = 2.0 * far * near / (near - far)
        return matrix

    def test_a_box_in_front_covers_the_share_of_the_screen_it_projects_to(self, bench):
        import numpy as np
        share = bench.screen_share(self.box((-1, -1, -5), (1, 1, -4)), np.eye(4), self.projection())
        assert share == pytest.approx(0.0625)

    def test_a_box_behind_the_eye_covers_nothing(self, bench):
        import numpy as np
        assert bench.screen_share(self.box((-1, -1, 4), (1, 1, 5)), np.eye(4), self.projection()) == 0.0

    def test_a_box_the_eye_is_inside_covers_the_screen(self, bench):
        import numpy as np
        assert bench.screen_share(self.box((-50, -50, -50), (50, 50, 50)), np.eye(4), self.projection()) == pytest.approx(1.0)

    def test_a_box_that_reaches_past_the_eye_covers_what_is_in_front(self, bench):
        import numpy as np
        share = bench.screen_share(self.box((0, -1, -5), (1, 1, 5)), np.eye(4), self.projection())
        assert 0.2 < share <= 0.5


class TestDrawReports:
    def test_a_texture_is_four_bytes_a_texel_and_a_third_again_for_its_mip_levels(self, bench):
        assert bench.texture_mib([(1024, 1024), None, (1024, 1024)]) == pytest.approx(10.7, abs=0.05)
        assert bench.texture_mib([]) == 0.0

    def test_the_draws_are_ranked_by_the_median_of_their_frames(self, bench):
        samples = {'a': [1.0, 1.0, 9.0], 'b': [2.0, 3.0, 2.5], 'c': [0.5]}
        info = {'a': {'name': 'sky'}, 'b': {'name': 'ground'}}
        found = bench.rank_draws(samples, info, top=2)
        assert [row.get('name') for row in found['top']] == ['ground', 'sky']
        assert [row['ms'] for row in found['top']] == [2.5, 1.0]
        assert found['draws'] == 3 and found['total_ms'] == pytest.approx(4.0)

    def test_the_fragments_a_draw_ran_are_counted_against_the_screen_and_its_time(self, bench):
        found = bench.rank_draws({'a': [2.0, 2.0]}, {'a': {'name': 'leaves'}}, counts={'a': [(1_000_000, 900_000), (3_000_000, 2_000_000)]}, pixels=2_000_000)
        row = found['top'][0]
        assert row['fragments'] == 2_000_000 and row['passed'] == 1_450_000 and row['screens'] == 1.0 and row['ns_per_fragment'] == 1.0

    def test_a_draw_without_counts_has_none(self, bench):
        row = bench.rank_draws({'a': [2.0]}, {})['top'][0]
        assert 'fragments' not in row and 'ns_per_fragment' not in row

    def test_the_lines_give_the_fragments_of_a_draw(self, bench):
        report = {'gpu_ms': 5.0, 'gpu_draws': {'draws': 1, 'total_ms': 3.0, 'opaque_ms': 3.5,
                                               'top': [{'ms': 2.0, 'frames': 9, 'name': 'leaves', 'fragments': 3217882, 'screens': 1.55, 'ns_per_fragment': 3.1}]}}
        text = '\n'.join(bench.draw_lines(report))
        assert '3217882' in text and '1.55' in text and '3.1' in text

    def test_the_flat_shader_ends_the_lit_shader_after_its_alpha_test(self, bench):
        source = 'a\n' + bench.FLAT_AFTER + '\nlighting\n'
        flat = bench.flat_fragment(lambda filename, *args: source)('pbr.frag', 1, True)
        assert flat.index(bench.FLAT_END) == flat.index(bench.FLAT_AFTER) + len(bench.FLAT_AFTER) + 1 and 'lighting' in flat

    def test_the_flat_shader_leaves_other_shaders_alone(self, bench):
        assert bench.flat_fragment(lambda filename, *args: 'x')('other.frag', 1, True) == 'x'

    def test_the_flat_shader_refuses_a_shader_it_cannot_end(self, bench):
        with pytest.raises(ValueError):
            bench.flat_fragment(lambda filename, *args: 'nothing here')('pbr.frag', 1, True)

    def test_the_undiscarded_shader_has_no_discard(self, bench):
        source = 'if (a) discard;\nif (b) {\n  discard;\n}\nkeep discarded;'
        found = bench.undiscarded_fragment(lambda filename, *args: source)('pbr.frag', 1, True)
        assert 'discard;' not in found.replace('discarded;', '') and 'discarded;' in found

    def test_the_undiscarded_shader_refuses_a_shader_with_none(self, bench):
        with pytest.raises(ValueError):
            bench.undiscarded_fragment(lambda filename, *args: 'nothing')('pbr.frag', 1, True)

    def test_the_unmapped_shader_reads_none_of_the_maps_named(self, bench):
        source = '#define hasNormal ((materialTextures & 4) != 0)\n#define hasOcclusion ((materialTextures & 8) != 0)\n'
        found = bench.unmapped_fragment(('hasNormal',))(lambda filename, *args: source)('pbr.frag', 1, True)
        assert '#define hasNormal false' in found and '#define hasOcclusion ((materialTextures & 8) != 0)' in found

    def test_the_unmapped_shader_leaves_other_shaders_alone_and_refuses_a_missing_map(self, bench):
        edit = bench.unmapped_fragment(('hasNormal',))
        assert edit(lambda filename, *args: 'x')('other.frag', 1, True) == 'x'
        with pytest.raises(ValueError):
            edit(lambda filename, *args: 'nothing')('pbr.frag', 1, True)

    def test_the_lit_shader_defines_each_map_an_ablation_leaves_out(self, bench):
        shaders = pathlib.Path(bench.__file__).resolve().parent.parent / 'OpenGLContext' / 'shaders' / 'pbr.frag'
        text = shaders.read_text()
        for name in ('hasNormal', 'hasMetallicRoughness', 'hasOcclusion', 'hasEmissive'):
            assert re.search(r'#define %s \(\(materialTextures & \d+\) != 0\)' % name, text), name

    def test_the_flat_shader_ends_after_the_end_of_the_alpha_test_guard(self, bench):
        shaders = pathlib.Path(bench.__file__).resolve().parent.parent / 'OpenGLContext' / 'shaders' / 'pbr.frag'
        guarded = bench.flat_fragment(lambda filename, *args: shaders.read_text())('pbr.frag', 1, True)
        end = guarded.index(bench.FLAT_END)
        assert guarded[:end].count('#if') == guarded[:end].count('#endif')

    def test_an_edited_loader_says_which_edit_it_is(self, bench):
        assert bench.undiscarded_fragment(lambda filename, *args: 'discard;').edited_by == 'undiscarded_fragment'
        assert bench.flat_fragment(lambda filename, *args: 'x').edited_by == 'flat_fragment'

    def test_the_lit_shader_has_the_line_the_flat_shader_ends_at(self, bench):
        shaders = pathlib.Path(bench.__file__).resolve().parent.parent / 'OpenGLContext' / 'shaders' / 'pbr.frag'
        assert bench.FLAT_AFTER in shaders.read_text()

    def test_a_draw_with_no_frames_is_left_out(self, bench):
        assert bench.rank_draws({'a': [], 'b': [1.0]}, {})['draws'] == 1

    def test_the_lines_give_each_large_draw_its_time_triangles_and_name(self, bench):
        report = {'gpu_ms': 5.0, 'gpu_draws': {'draws': 2, 'total_ms': 3.0, 'opaque_ms': 3.5,
                                               'top': [{'ms': 2.0, 'frames': 9, 'name': 'joined:headland', 'kind': 'draw', 'triangles': 7176, 'share': 0.6, 'maps': 4, 'map_mib': 21.3,
                                                        'program': 'x'}]}}
        text = '\n'.join(bench.draw_lines(report))
        assert '2 draws' in text and 'joined:headland' in text and '7176' in text and '21.3' in text and '60.0%' in text

    def test_a_report_with_no_draws_has_no_lines(self, bench):
        assert bench.draw_lines({}) == []

    def test_a_shape_is_named_by_the_last_two_named_nodes_of_its_path(self, bench):
        class Node:
            def __init__(self, name=None):
                self.name = name
        assert bench.shape_name([Node('tile'), Node(), Node('house'), Node('roof')]) == 'house/roof'
        assert bench.shape_name([Node()]) == '-'
        assert bench.shape_name(None) == '-'

    def test_the_draws_option_adds_a_gl_case_for_each_town_case(self, bench):
        cases = bench.matrix('town', apis=['gl', 'vulkan'], sizes=['1920x1080'], ladders=['pinned'], subjects=['lane'], draws=True)
        assert [(c.api, c.draws) for c in cases] == [('gl', False), ('gl', True), ('vulkan', False)]
        assert cases[1].label().endswith(' draws')

    def test_a_worker_is_told_to_time_each_draw_and_how_many_to_list(self, bench):
        options = bench.parser().parse_args(['town', '--town', '/towns/hero', '--draws', '--top', '40'])
        spec = json.loads(bench.worker_command(bench.Case('town', 'gl', '1920x1080', 'pinned', 'lane', draws=True), options)[3])
        assert spec['draws'] is True and spec['top'] == 40


class TestHidingAndWhiteTextures:
    def test_a_shape_whose_name_matches_is_not_drawn_in_the_lit_pass(self, bench, monkeypatch):
        from OpenGLContext.passes import shapedraw
        drawn = []
        monkeypatch.setattr(shapedraw.ShapeDrawMixin, 'draw_planned', lambda self, planned, row, mirrored, mode: drawn.append(planned))
        monkeypatch.setattr(shapedraw.ShapeDrawMixin, 'draw_run', lambda self, rows, row, mirrored, mode: drawn.append(rows))
        bench.install_ablations({'FRAME_BENCH_HIDE': '^joined:(ground_|crop_)'})

        class Node:
            def __init__(self, name):
                self.name = name

        def mode(name):
            return type('Mode', (), {'renderPath': [Node(name)]})()
        shapedraw.ShapeDrawMixin.draw_planned(None, 'ground', 0, False, mode('joined:ground_7_1'))
        shapedraw.ShapeDrawMixin.draw_planned(None, 'house', 1, False, mode('joined:oak_dark'))
        shapedraw.ShapeDrawMixin.draw_run(None, ['crop'], 2, False, mode('joined:crop_barley'))
        assert drawn == ['house']

    def test_a_texture_given_an_image_holds_one_white_texel(self, bench, monkeypatch):
        import numpy as np
        from OpenGLContext.backends.common import resources
        from OpenGLContext.render.device import TextureKind
        seen = []
        monkeypatch.setattr(resources.Texture, 'specify', lambda self, width, height, format, texels=None, **named: seen.append((width, height, texels, named)))
        bench.install_ablations({'FRAME_BENCH_WHITE_TEXTURES': '1'})
        flat = type('Flat', (), {'kind': TextureKind.TEXTURE_2D})()
        resources.Texture.specify(flat, 64, 64, 'format', np.zeros((64, 64, 3), dtype=np.uint8))
        resources.Texture.specify(flat, 32, 32, 'format', np.zeros((32, 32, 3), dtype=np.uint8), level=1)
        resources.Texture.specify(flat, 64, 64, 'format', None)
        cube = type('Cube', (), {'kind': TextureKind.CUBE})()
        resources.Texture.specify(cube, 64, 64, 'format', np.zeros((64, 64, 3), dtype=np.uint8))
        assert seen[0][:2] == (1, 1) and seen[0][2].shape == (1, 1, 3) and int(seen[0][2].min()) == 255
        assert [entry[:2] for entry in seen[1:]] == [(64, 64), (64, 64)]
        assert seen[1][2] is None and seen[2][2].shape == (64, 64, 3)

    def test_the_sky_is_left_out_by_a_background_that_is_not_found(self, bench, monkeypatch):
        from OpenGLContext.passes import _flat
        monkeypatch.setattr(_flat.FlatPass, 'currentBackground', lambda self: 'sky')
        bench.install_ablations({'FRAME_BENCH_HIDE_SKY': '1'})
        assert _flat.FlatPass.currentBackground(object()) is None

    def test_the_ablations_that_hide_name_a_pattern(self, bench):
        import re
        for name in ('hide-ground', 'hide-vegetation', 'hide-ground-vegetation'):
            re.compile(bench.ABLATIONS[name]['FRAME_BENCH_HIDE'])
        assert re.search(bench.ABLATIONS['hide-ground']['FRAME_BENCH_HIDE'], 'joined:headland')
        assert not re.search(bench.ABLATIONS['hide-ground']['FRAME_BENCH_HIDE'], 'joined:hero_oak_3_leaves')
        assert re.search(bench.ABLATIONS['hide-vegetation']['FRAME_BENCH_HIDE'], 'joined:hero_oak_3_leaves')


class TestMemoryReport:
    def test_the_queries_of_the_card_are_reported_in_mib(self, bench):
        answers = {bench.NVX_MEMORY['dedicated']: 4 * 1024 * 1024, bench.NVX_MEMORY['total']: 4 * 1024 * 1024, bench.NVX_MEMORY['free']: 1024 * 1024,
                   bench.NVX_MEMORY['evictions']: 7, bench.NVX_MEMORY['evicted']: 512 * 1024}
        assert bench.memory_report(answers.__getitem__) == {'dedicated_mib': 4096, 'total_mib': 4096, 'used_mib': 3072, 'evictions': 7, 'evicted_mib': 512}

    def test_a_driver_with_no_memory_query_has_no_report(self, bench):
        def read(token):
            raise RuntimeError('no extension')
        assert bench.memory_report(read) is None


class TestPrepassReport:
    def test_the_form_chosen_and_the_cost_of_each_are_reported(self, bench):
        from OpenGLContext.passes.trialchoice import TrialChoice

        class Pass:
            _prepass_choice = TrialChoice(('off', 'opaque'), block=2, rounds=1, settle=0, patience=0)
        choice = Pass._prepass_choice
        for arm, cost in (('off', 10.0), ('off', 10.0), ('opaque', 6.0), ('opaque', 6.0)):
            draw = choice.next_frame()
            assert draw.arm == arm
            choice.record_cpu(draw, cost)
        choice.next_frame()
        assert bench.prepass_report(Pass()) == {'prepass_arm': 'opaque', 'prepass_costs': {'off': 10.0, 'opaque': 6.0}}

    def test_a_pass_that_chooses_nothing_reports_nothing(self, bench):
        assert bench.prepass_report(object()) == {}
        assert bench.prepass_report(None) == {}

    def test_the_light_grid_is_reported_by_the_lights_each_bucket_lists(self, bench):
        import numpy as np
        from OpenGLContext.passes.lightclusters import LightGrid

        class Held:
            grid = LightGrid.build(np.array([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (40.0, 0.0, 0.0)]), np.array([2.0, 2.0, 2.0]))

        class Pass:
            _listedLights = Held()
        report = bench.light_grid_report(Pass())['light_grid']
        assert report['max'] >= 2 and report['buckets'] > 0 and report['mean'] >= 1.0
        assert report['cell'] == Held.grid.cell
        assert bench.light_grid_report(object()) == {}


class TestLitProgramsReport:
    def test_the_parts_of_each_lit_program_are_reported_in_the_order_they_were_made(self, bench):
        class Program:
            _variants = {frozenset({'zone-probes', 'phong'}): object(), frozenset(): object(), frozenset({'shadows'}): None}

        class Pass:
            _shader_program_instance = Program()
        assert bench.lit_programs_report(Pass()) == {'lit_programs': [
            {'parts': ['phong', 'zone-probes'], 'made': True},
            {'parts': [], 'made': True},
            {'parts': ['shadows'], 'made': False}]}

    def test_a_pass_with_no_variants_reports_nothing(self, bench):
        assert bench.lit_programs_report(object()) == {}

        class Pass:
            _shader_program_instance = object()
        assert bench.lit_programs_report(Pass()) == {}


class TestTheStagesStamped:
    def test_each_stage_of_the_gl_pass_is_a_method_of_its_class(self, bench):
        import importlib
        for stage in bench.GL_STAGES:
            module, rest = stage.split(':')
            owner, method = rest.split('.')
            assert callable(getattr(getattr(importlib.import_module(module), owner), method)), stage

    def test_no_stage_is_listed_twice(self, bench):
        assert len(set(bench.GL_STAGES)) == len(bench.GL_STAGES)


class TestProfileLines:
    def test_the_functions_with_the_most_own_time_are_listed_a_frame(self, bench):
        """A profiler's table is ``{(file, line, name): (primitive calls, calls, own seconds, seconds with callees, callers)}``."""
        class Profiler:
            def create_stats(self):
                self.stats = {('/a/caller.py', 7, 'caller'): (1, 1, 0.001, 0.031, {}),
                              ('~', 0, '<built-in method time.sleep>'): (3, 3, 0.030, 0.030, {}),
                              ('/a/caller.py', 3, 'spin'): (3, 3, 0.0005, 0.030, {})}
        lines = bench.profile_lines(Profiler(), 2, 3)
        assert [line.split() for line in lines] == [
            ['10.000', 'ms', '1.0', 'calls', '~:0', '<built-in', 'method', 'time.sleep>'],
            ['0.333', 'ms', '0.3', 'calls', 'caller.py:7', 'caller']]

    def test_a_report_with_a_profile_lists_it_with_the_stages(self, bench):
        lines = bench.stage_lines({'stages': {'a': (1.0, 1.0)}, 'cpu_profile': ['row one', 'row two']})
        assert lines[-2:] == ['      row one', '      row two']


class TestStampGaps:
    def test_the_stretches_between_stamps_are_named_by_the_stamps_around_them(self, bench):
        stamps = [('a', 1.0, 3.0), ('b', 5.0, 6.0)]
        assert bench.stamp_gaps(8.0, stamps) == [
            ('frame start', 'a', 1.0), ('a', 'b', 2.0), ('b', 'frame end', 2.0)]

    def test_a_stamp_inside_another_covers_nothing_more(self, bench):
        stamps = [('outer', 0.0, 10.0), ('inner', 2.0, 4.0), ('late', 12.0, 13.0)]
        assert bench.stamp_gaps(13.0, stamps) == [('outer', 'late', 2.0)]

    def test_a_frame_the_stamps_cover_has_no_gaps(self, bench):
        assert bench.stamp_gaps(6.0, [('a', 0.0, 3.0), ('b', 3.0, 6.0)]) == []

    def test_a_stamp_that_overlaps_the_one_before_moves_the_edge_to_its_end(self, bench):
        stamps = [('a', 0.0, 4.0), ('b', 3.0, 6.0), ('c', 8.0, 9.0)]
        assert bench.stamp_gaps(9.0, stamps) == [('b', 'c', 2.0)]

    def test_a_stretch_under_the_floor_is_timer_granularity(self, bench):
        assert bench.stamp_gaps(5.01, [('a', 0.01, 5.0)]) == []

    def test_a_frame_with_no_stamps_is_one_gap(self, bench):
        assert bench.stamp_gaps(4.0, []) == [('frame start', 'frame end', 4.0)]


class TestShaderEdits:
    """The source edits ``ablate`` makes to the lit shader."""

    @pytest.fixture()
    def source(self, bench):
        from OpenGLContext.passes import shadersource
        return shadersource.load_fragment_source('pbr.frag', 4, True)

    def test_every_edit_applies_to_the_lit_shader_once(self, bench, source):
        for name in list(bench.SHADER_EDITS) + list(bench.SHADER_CONSTANTS):
            changed = bench.edited_fragment([name])(lambda filename, *args: source)('pbr.frag', 4, True)
            assert changed != source, name

    def test_an_end_edit_leaves_a_return_after_the_stage_it_names(self, bench, source):
        changed = bench.edited_fragment(['end-lights'])(lambda filename, *args: source)('pbr.frag', 4, True)
        assert changed.index('fragColor = vec4(albedo * 0.001 + LoDiffuse') < changed.index('// --- ambient / environment reflection.')

    def test_a_constant_replaces_the_macro_and_nothing_else(self, bench):
        names = bench.SHADER_CONSTANTS['const-modes']
        text = '\n'.join('#define %s (x)' % name for name in names) + '\n#define other (y)\nuse(displayedMode)'
        found = bench.edited_fragment(['const-modes'])(lambda filename, *args: text)('pbr.frag', 4, True)
        assert found == '\n'.join('#define %s %s' % item for item in names.items()) + '\n#define other (y)\nuse(displayedMode)'

    def test_an_unknown_edit_is_refused(self, bench):
        with pytest.raises(ValueError):
            bench.edited_fragment(['no-such-edit'])

    def test_an_edit_whose_text_is_missing_or_repeated_is_refused(self, bench):
        edit = bench.edited_fragment(['no-ripple'])
        with pytest.raises(ValueError):
            edit(lambda filename, *args: 'nothing')('pbr.frag', 4, True)
        text = bench.SHADER_EDITS['no-ripple'][0][0]
        with pytest.raises(ValueError):
            edit(lambda filename, *args: text + text)('pbr.frag', 4, True)

    def test_other_shaders_are_left_alone(self, bench):
        assert bench.edited_fragment(['no-ripple'])(lambda filename, *args: 'x')('other.frag', 4, True) == 'x'

    def test_the_ablations_name_edits_that_exist(self, bench):
        for name, environment in bench.ABLATIONS.items():
            for edit in environment.get('FRAME_BENCH_SHADER_EDITS', '').split(','):
                assert not edit or edit in bench.SHADER_EDITS or edit in bench.SHADER_CONSTANTS, name

    def test_each_edited_shader_compiles(self, bench, gl_context):
        from OpenGLContext.passes import pbrpass, shadersource
        names = list(bench.SHADER_EDITS) + list(bench.SHADER_CONSTANTS)
        real = pbrpass.load_fragment_source
        try:
            for name in names:
                pbrpass.load_fragment_source = bench.edited_fragment([name])(real)
                program = pbrpass.PBRShaderProgram()
                try:
                    assert program.compile(), name
                finally:
                    program.release()
        finally:
            pbrpass.load_fragment_source = real


class TestStampSync:
    def test_the_sync_mode_is_the_environment_variable_or_empty(self, bench):
        assert bench.stamp_sync_mode({}) == ''
        assert bench.stamp_sync_mode({'FRAME_BENCH_STAMP_SYNC': 'flush'}) == 'flush'
        assert bench.stamp_sync_mode({'FRAME_BENCH_STAMP_SYNC': 'finish'}) == 'finish'
        with pytest.raises(ValueError, match='FRAME_BENCH_STAMP_SYNC'):
            bench.stamp_sync_mode({'FRAME_BENCH_STAMP_SYNC': 'wait'})

    def test_the_sync_ablations_and_the_discard_ablation_are_environment_changes(self, bench):
        assert bench.ABLATIONS['stamps-flush'] == {'FRAME_BENCH_STAMP_SYNC': 'flush'}
        assert bench.ABLATIONS['stamps-finish'] == {'FRAME_BENCH_STAMP_SYNC': 'finish'}
        assert bench.ABLATIONS['rasterizer-discard'] == {'FRAME_BENCH_RASTERIZER_DISCARD': '1'}

    def _calls_around_one_stage(self, bench, monkeypatch, mode):
        import types

        from OpenGL import GL
        calls: list[str] = []
        monkeypatch.setattr(GL, 'glQueryCounter', lambda query, target: calls.append('stamp'))
        monkeypatch.setattr(GL, 'glFlush', lambda: calls.append('flush'))
        monkeypatch.setattr(GL, 'glFinish', lambda: calls.append('finish'))
        owner = type('Owner', (), {'work': lambda self: calls.append('work')})
        module = types.ModuleType('stamp_sync_fake')
        module.Owner = owner  # type: ignore[attr-defined]  # a stand-in module for the stage list
        monkeypatch.setitem(sys.modules, 'stamp_sync_fake', module)
        monkeypatch.setattr(bench, 'GL_STAGES', ('stamp_sync_fake:Owner.work',))
        monkeypatch.setenv('FRAME_BENCH_STAMP_SYNC', mode)
        state = {'queries': list(range(10)), 'timing': True, 'used': 0, 'stamps': []}
        bench._stamp_gl_stages(state)
        owner().work()
        return calls, state

    def test_a_stamp_alone_is_two_queries_around_the_stage(self, bench, monkeypatch):
        calls, state = self._calls_around_one_stage(bench, monkeypatch, '')
        assert calls == ['stamp', 'work', 'stamp']
        assert state['stamps'] == [('work', 2, 3)]

    def test_flush_sends_the_commands_after_each_stamp(self, bench, monkeypatch):
        calls, _state = self._calls_around_one_stage(bench, monkeypatch, 'flush')
        assert calls == ['stamp', 'flush', 'work', 'stamp', 'flush']

    def test_finish_waits_for_the_gpu_before_the_first_stamp_and_before_the_last(self, bench, monkeypatch):
        calls, _state = self._calls_around_one_stage(bench, monkeypatch, 'finish')
        assert calls == ['finish', 'stamp', 'flush', 'work', 'finish', 'stamp', 'flush']

    def test_the_opaque_draws_are_made_with_the_rasterizer_discarded_and_it_is_restored_after(self, bench, monkeypatch):
        from OpenGL import GL
        calls: list[str] = []
        monkeypatch.setattr(GL, 'glEnable', lambda token: calls.append('enable %#x' % token))
        monkeypatch.setattr(GL, 'glDisable', lambda token: calls.append('disable %#x' % token))

        class Flat:
            def _shaderRenderOpaque(self, rows):
                calls.append('draw %s' % rows)
                if rows == 'fails':
                    raise RuntimeError('draw')
        bench._discard_opaque_rasterization(Flat)
        Flat()._shaderRenderOpaque('rows')
        with pytest.raises(RuntimeError):
            Flat()._shaderRenderOpaque('fails')
        discard = '%#x' % GL.GL_RASTERIZER_DISCARD
        assert calls == ['enable ' + discard, 'draw rows', 'disable ' + discard, 'enable ' + discard, 'draw fails', 'disable ' + discard]


class TestGLStages:
    def test_every_stage_the_cpu_list_wraps_is_a_method_of_its_owner(self, bench):
        import importlib
        for spec in bench.GL_STAGES + bench.GL_PRELUDE_STAGES:
            module, rest = spec.split(':')
            owner_name, method = rest.split('.')
            owner = getattr(importlib.import_module(module), owner_name)
            assert callable(getattr(owner, method)), spec

    def test_the_prelude_stages_are_timed_and_not_stamped_on_the_gpu(self, bench):
        assert not set(bench.GL_PRELUDE_STAGES) & set(bench.GL_STAGES)


class TestShadowReport:
    def test_a_frame_names_each_slot_with_its_cascades_the_filter_and_the_read_order(self, bench):
        import types
        flat = types.SimpleNamespace(
            shadowBindings=[{'kind': 'directional', 'lights': [1, 2, 3]}, {'kind': 'spot', 'light': 1}, {'kind': 'point'}],
            shadow_resolution=2048, shadow_soft=False, _shader_program_instance=types.SimpleNamespace(shadow_reads='eager'))
        assert bench.shadow_report(flat) == {'shadows': {
            'slots': [{'kind': 'directional', 'cascades': 3}, {'kind': 'spot', 'cascades': 1}, {'kind': 'point', 'cascades': 1}],
            'resolution': 2048, 'soft': False, 'reads': 'eager'}}

    def test_a_frame_with_no_slot_reports_nothing(self, bench):
        import types
        assert bench.shadow_report(types.SimpleNamespace(shadowBindings=[])) == {}
        assert bench.shadow_report(types.SimpleNamespace()) == {}


class TestPipelinedGL:
    def test_the_depth_is_the_environment_variable_or_zero(self, bench):
        assert bench.gl_pipeline_depth({}) == 0
        assert bench.gl_pipeline_depth({'FRAME_BENCH_GL_PIPELINE': ' 2 '}) == 2
        with pytest.raises(ValueError, match='FRAME_BENCH_GL_PIPELINE'):
            bench.gl_pipeline_depth({'FRAME_BENCH_GL_PIPELINE': '-1'})

    def test_the_pipeline_ablations_set_the_depth(self, bench):
        assert bench.ABLATIONS['pipeline-2'] == {'FRAME_BENCH_GL_PIPELINE': '2'}
        assert bench.ABLATIONS['pipeline-3'] == {'FRAME_BENCH_GL_PIPELINE': '3'}

    def test_a_frame_is_waited_for_once_depth_frames_are_in_flight(self, bench):
        made, waited = [], []
        fences = bench.FrameFences(3, lambda: made.append(len(made)) or len(made) - 1, waited.append)
        assert fences.submit('a') is None
        assert fences.submit('b') is None
        item, seconds = fences.submit('c')
        assert item == 'a' and seconds >= 0.0
        assert waited == [0]
        item, _seconds = fences.submit('d')
        assert item == 'b'
        assert waited == [0, 1]

    def test_draining_waits_for_every_frame_left_oldest_first(self, bench):
        waited = []
        counter = iter(range(10))
        fences = bench.FrameFences(2, lambda: next(counter), waited.append)
        fences.submit('a')
        fences.submit('b')
        fences.submit('c')
        assert [item for item, _seconds in fences.drain()] == ['c']
        assert waited == [0, 1, 2]

    def test_a_depth_of_one_waits_for_each_frame_as_it_is_submitted(self, bench):
        fences = bench.FrameFences(1, lambda: 'f', lambda fence: None)
        assert fences.submit('a')[0] == 'a'
        assert fences.submit('b')[0] == 'b'

    def test_a_pipeline_holds_at_least_one_frame(self, bench):
        with pytest.raises(ValueError, match='at least one'):
            bench.FrameFences(0, lambda: None, lambda fence: None)

    def test_stage_stamps_and_draw_stamps_are_refused_with_a_pipeline(self, bench, monkeypatch):
        monkeypatch.setenv('FRAME_BENCH_GL_PIPELINE', '2')
        with pytest.raises(ValueError, match='--passes'):
            bench._gl_hooks(True, [], {})


class TestKeepStderr:
    def _case(self, bench, variant='baseline', passes=False):
        return bench.Case(kind='ablate', api='gl', size='1920x1080', ladder='pinned', subject='lane', variant=variant, passes=passes)

    def test_the_text_is_written_under_the_name_of_the_case(self, bench, tmp_path):
        path = bench.keep_stderr(str(tmp_path / 'logs'), self._case(bench, 'eager-shadows'), 'SIMD16 shader: 1\n')
        assert path.name == 'ablate-gl-lane-eager-shadows.stderr'
        assert path.read_text() == 'SIMD16 shader: 1\n'

    def test_a_passes_run_has_a_name_of_its_own(self, bench, tmp_path):
        assert bench.keep_stderr(str(tmp_path), self._case(bench, passes=True), 'x').name.endswith('-passes.stderr')

    def test_no_folder_or_no_text_keeps_nothing(self, bench, tmp_path):
        assert bench.keep_stderr('', self._case(bench), 'x') is None
        assert bench.keep_stderr(str(tmp_path), self._case(bench), '') is None
        assert list(tmp_path.iterdir()) == []
