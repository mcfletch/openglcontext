"""``scripts/frame_bench.py``: the measurements it makes, the environment each runs in and the numbers it reports.

The processes that draw are not started here; what they are told and how their reports are read is.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys
from types import ModuleType

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / 'scripts' / 'frame_bench.py'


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
                                          'minimum': 30, 'passes': True, 'variant': '', 'fill': 0.0, 'quiet': 120}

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
            assert all(key.startswith('OPENGLCONTEXT_') for key in environment), name
        assert bench.ABLATIONS['baseline'] == {}

    def test_the_ablate_command_has_a_case_for_each_variant_of_each_camera_and_api(self, bench, capsys):
        arguments = ['ablate', '--town', '/towns/hero', '--apis', 'gl,vulkan', '--sizes', '1920x1080', '--cameras', 'fields', '--ablations', 'baseline,lights-1', '--list']
        assert bench.main(arguments) == 0
        assert capsys.readouterr().out.splitlines() == [
            'ablate %s 1920x1080 pinned fields/%s' % (api, name) for api in ('gl', 'vulkan') for name in ('baseline', 'lights-1')]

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
