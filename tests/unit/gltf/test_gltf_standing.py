"""What a roster view is held to: one answer for the suite and for ``oglc-gltf-regression``."""
import argparse
import json
import os

import pytest
from PIL import Image

from OpenGLContext.bin import gltf_regression as R
from OpenGLContext.loaders import gltf_demos
from OpenGLContext.testing import gltfconformance as standing
from OpenGLContext.testing import renderregression as RR


def _png(path, color, size=(40, 40)):
    Image.new('RGB', size, color).save(path)


def _stage(out_dir, scene, color):
    """A render of `scene` in `out_dir`, with the record the command writes for it"""
    os.makedirs(out_dir, exist_ok=True)
    _png(os.path.join(out_dir, scene + '.png'), color)
    with open(os.path.join(out_dir, scene + '.json'), 'w') as handle:
        json.dump({'scene': scene}, handle)


def _bless(base_dir, scene, color, size=(40, 40)):
    os.makedirs(base_dir, exist_ok=True)
    _png(os.path.join(base_dir, scene + '.png'), color, size)


class TestStanding:
    def test_an_unlisted_scene_is_held_to_the_default(self):
        assert standing.tolerance_for('Duck') == RR.DEFAULT_TOLERANCE
        assert standing.waiver('Duck') is None

    def test_a_driver_tolerance_is_desktop_gl_s_and_not_vulkan_s(self):
        assert standing.tolerance_for('CommercialRefrigerator') == 6.0
        assert standing.tolerance_for('CommercialRefrigerator', 'vulkan') == RR.DEFAULT_TOLERANCE
        assert standing.tolerance_for('GlassBrokenWindow') == 5.0
        assert standing.tolerance_for('GlassBrokenWindow', 'vulkan') == RR.DEFAULT_TOLERANCE

    def test_a_vulkan_tolerance_applies_to_vulkan_only(self, monkeypatch):
        monkeypatch.setitem(standing.VULKAN_TOLERANCES, 'PrimitiveModeNormalsTest', (6.5, 'between two devices'))
        assert standing.tolerance_for('PrimitiveModeNormalsTest') == RR.DEFAULT_TOLERANCE
        assert standing.tolerance_for('PrimitiveModeNormalsTest', 'vulkan') == 6.5

    def test_a_view_of_a_scene_may_have_a_tolerance_of_its_own(self, monkeypatch):
        monkeypatch.setitem(standing.VULKAN_TOLERANCES, 'Parthenon__cam06', (4.5, 'between two devices'))
        assert standing.tolerance_for('Parthenon', 'vulkan', 'Parthenon__cam06') == 4.5
        assert standing.tolerance_for('Parthenon', 'vulkan', 'Parthenon__cam00') == RR.DEFAULT_TOLERANCE
        assert standing.tolerance_for('Parthenon', None, 'Parthenon__cam06') == RR.DEFAULT_TOLERANCE

    def test_a_waived_scene_gives_its_reason(self):
        assert 'subsurface' in standing.waiver('ScatteringSkull')

    def test_a_desktop_gl_waiver_does_not_waive_vulkan(self):
        assert standing.waiver('ScatteringSkull', 'gl') == standing.waiver('ScatteringSkull')
        assert standing.waiver('ScatteringSkull', 'vulkan') is None

    def test_a_desktop_gl_waiver_waives_opengl_es_which_is_held_to_the_same_baselines(self):
        assert standing.waiver('ScatteringSkull', 'gles') == standing.waiver('ScatteringSkull')

    def test_webgpu_is_held_as_vulkan_is(self, waived_on_vulkan, monkeypatch):
        monkeypatch.setitem(standing.VULKAN_TOLERANCES, 'Parthenon__cam06', (4.5, 'between two devices'))
        assert standing.waiver('ScatteringSkull', 'webgpu') is None
        assert standing.waiver('MeshPrimitiveModes', 'webgpu') == standing.waiver('MeshPrimitiveModes', 'vulkan')
        assert standing.tolerance_for('Parthenon', 'webgpu', 'Parthenon__cam06') == 4.5
        assert standing.tolerance_for('CommercialRefrigerator', 'webgpu') == RR.DEFAULT_TOLERANCE

    @pytest.fixture
    def waived_on_vulkan(self, monkeypatch):
        """MeshPrimitiveModes waived on Vulkan for the test"""
        monkeypatch.setitem(standing.VULKAN_WAIVERS, 'MeshPrimitiveModes', 'draws no points')

    def test_a_scene_waived_on_vulkan_is_gated_on_desktop_gl(self, waived_on_vulkan):
        assert standing.waiver('MeshPrimitiveModes') is None
        assert 'points' in standing.waiver('MeshPrimitiveModes', 'vulkan')

    def test_a_scene_waived_on_every_api_is_waived_ray_traced(self, monkeypatch):
        monkeypatch.setitem(standing.WAIVERS, 'Duck', 'has no feathers')
        for api, rays in ((None, False), ('gl', False), ('webgpu', False), ('vulkan', False), ('vulkan', True)):
            assert standing.waiver('Duck', api, rays) == 'has no feathers'

    def test_a_scene_waived_on_vulkan_is_gated_ray_traced(self, waived_on_vulkan):
        """The ray-traced view has a baseline of its own, drawn with light the raster view has not"""
        assert standing.waiver('MeshPrimitiveModes', 'vulkan', rays=True) is None
        row = {'scene': 'MeshPrimitiveModes'}
        assert R.allowance_for('vulkan')(row, 'MeshPrimitiveModes').waiver
        assert not R.allowance_for('vulkan', rays=True)(row, 'MeshPrimitiveModes').waiver

    def test_the_research_views_left_without_a_baseline_are_waived_where_they_have_none(self):
        assert standing.waiver('ResearchCoffeeMaker') and not standing.waiver('ResearchCoffeeMaker', 'vulkan')
        assert standing.waiver('ResearchVeachAjar') and standing.waiver('ResearchVeachAjar', 'vulkan')
        assert standing.waiver('ResearchVeachAjar', 'vulkan', rays=True) is None

    def test_a_vulkan_run_reports_a_scene_waived_on_vulkan(self, tmp_path, waived_on_vulkan):
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'MeshPrimitiveModes', (250, 250, 250))
        _bless(base_dir, 'MeshPrimitiveModes', (0, 0, 0))
        args = (out_dir, base_dir, str(tmp_path / 'r.html'), RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert R.build_report(*args).regressions == 1
        assert R.build_report(*args, api='vulkan').waived == 1

    def test_a_scene_waived_on_vulkan_with_no_vulkan_baseline_is_waived_not_offered_for_blessing(self, tmp_path, waived_on_vulkan):
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'MeshPrimitiveModes', (250, 250, 250))
        lines: list[str] = []
        counts = R.build_report(out_dir, base_dir, str(tmp_path / 'r.html'), RR.DEFAULT_TOLERANCE,
                                RR.DIFF_THRESHOLD, api='vulkan', say=lines.append)
        assert (counts.waived, counts.unbaselined) == (1, 0)
        assert any(line.split()[:2] == ['WAIVED', 'MeshPrimitiveModes'] for line in lines), lines
        assert not any('--bless' in line for line in lines), lines

    def test_every_entry_names_a_roster_scene_and_a_reason(self):
        roster = {scene.name for scene in gltf_demos.iter_scenes()}
        views = {scene.slug(camera) for scene in gltf_demos.iter_scenes() for camera in scene.camera_ids()}
        for table in (standing.TOLERANCES, standing.VULKAN_TOLERANCES):
            for name, (percent, reason) in table.items():
                assert (name in roster or name in views) and percent > RR.DEFAULT_TOLERANCE and reason
        assert set(standing.WAIVERS) <= roster and set(standing.GL_WAIVERS) <= roster
        assert set(standing.VULKAN_WAIVERS) <= roster and all(standing.VULKAN_WAIVERS.values())


class TestABorrowedSetOfBaselinesWithGaps:
    """WebGPU is compared with Vulkan's baselines, and with desktop GL's where Vulkan has none"""

    def _judge(self, tmp_path, stands_in):
        out_dir, gl, vulkan = (str(tmp_path / name) for name in ('out', 'gl', 'vulkan'))
        for scene in ('Both', 'OnlyGL', 'Neither'):
            _stage(out_dir, scene, (250, 250, 250))
        _bless(gl, 'Both', (0, 0, 0))
        _bless(vulkan, 'Both', (250, 250, 250))
        _bless(gl, 'OnlyGL', (0, 0, 0))
        lines: list[str] = []
        counts = RR.build_report(out_dir, vulkan, str(tmp_path / 'r.html'), RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD, title='t',
                                 say=lines.append, beside=('desktop GL', gl), beside_stands_in=stands_in)
        return counts, {line.split()[1]: line for line in lines}

    def test_the_stand_in_judges_only_what_has_no_baseline_of_its_own(self, tmp_path):
        counts, lines = self._judge(tmp_path, True)
        assert (counts.matched, counts.regressions, counts.unbaselined) == (1, 1, 1)
        assert 'MATCH' in lines['Both'] and 'UNBASELINED' in lines['Neither']
        assert 'REGRESSED' in lines['OnlyGL'] and "against desktop GL's baseline" in lines['OnlyGL']

    def test_without_a_stand_in_such_a_view_is_unbaselined(self, tmp_path):
        counts, _lines = self._judge(tmp_path, False)
        assert (counts.matched, counts.regressions, counts.unbaselined) == (1, 0, 2)


class TestTheCommandHoldsViewsToTheirStanding:
    def _report(self, tmp_path, scene, render, baseline, api=None, say=None):
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, scene, render)
        _bless(base_dir, scene, baseline)
        return R.build_report(out_dir, base_dir, str(tmp_path / 'r.html'), RR.DEFAULT_TOLERANCE,
                              RR.DIFF_THRESHOLD, api=api, say=say)

    def _partly_different(self, tmp_path, scene, fraction):
        """A render that differs from its baseline over `fraction` of the frame"""
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, scene, (40, 40, 40))
        _bless(base_dir, scene, (40, 40, 40))
        image = Image.new('RGB', (40, 40), (40, 40, 40))
        rows = int(40 * fraction)
        image.paste((250, 250, 250), (0, 0, 40, rows))
        image.save(os.path.join(out_dir, scene + '.png'))
        return out_dir, base_dir

    def test_a_scene_with_its_own_tolerance_is_not_a_regression_within_it(self, tmp_path):
        out_dir, base_dir = self._partly_different(tmp_path, 'GlassBrokenWindow', 0.04)
        counts = R.build_report(out_dir, base_dir, str(tmp_path / 'r.html'),
                                RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert (counts.regressions, counts.matched) == (0, 1)

    def test_the_same_difference_in_an_unlisted_scene_is_a_regression(self, tmp_path):
        out_dir, base_dir = self._partly_different(tmp_path, 'Duck', 0.04)
        counts = R.build_report(out_dir, base_dir, str(tmp_path / 'r.html'),
                                RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert (counts.regressions, counts.matched) == (1, 0)

    def test_a_vulkan_tolerance_holds_only_for_a_vulkan_run(self, tmp_path, monkeypatch):
        monkeypatch.setitem(standing.VULKAN_TOLERANCES, 'PrimitiveModeNormalsTest', (6.5, 'between two devices'))
        out_dir, base_dir = self._partly_different(tmp_path, 'PrimitiveModeNormalsTest', 0.05)
        args = (out_dir, base_dir, str(tmp_path / 'r.html'), RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert R.build_report(*args).regressions == 1
        assert R.build_report(*args, api='vulkan').regressions == 0

    def test_a_view_with_a_tolerance_of_its_own_is_held_to_it_and_its_sibling_views_are_not(self, tmp_path, monkeypatch):
        monkeypatch.setitem(standing.VULKAN_TOLERANCES, 'Parthenon__cam06', (4.5, 'between two devices'))
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        for camera in ('cam05', 'cam06'):
            slug = 'Parthenon__' + camera
            os.makedirs(out_dir, exist_ok=True)
            with open(os.path.join(out_dir, slug + '.json'), 'w') as handle:
                json.dump({'scene': 'Parthenon', 'slug': slug}, handle)
            _bless(base_dir, slug, (40, 40, 40), size=(40, 100))
            image = Image.new('RGB', (40, 100), (40, 40, 40))
            image.paste((250, 250, 250), (0, 0, 40, 4))       # 4% of the frame
            image.save(os.path.join(out_dir, slug + '.png'))
        lines = []
        R.build_report(out_dir, base_dir, str(tmp_path / 'r.html'), RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD,
                       api='vulkan', say=lines.append)
        verdicts = {line.split()[1]: line.split()[0] for line in lines}
        assert verdicts == {'Parthenon__cam05': 'REGRESSED', 'Parthenon__cam06': 'MATCH'}

    def test_a_raised_general_tolerance_is_not_lowered_by_a_scene_entry(self, tmp_path):
        out_dir, base_dir = self._partly_different(tmp_path, 'GlassBrokenWindow', 0.5)
        counts = R.build_report(out_dir, base_dir, str(tmp_path / 'r.html'), 60.0, RR.DIFF_THRESHOLD)
        assert counts.regressions == 0

    def test_a_waived_scene_that_differs_is_reported_and_does_not_fail(self, tmp_path):
        lines = []
        counts = self._report(tmp_path, 'ScatteringSkull', (250, 250, 250), (0, 0, 0), say=lines.append)
        assert (counts.regressions, counts.waived) == (0, 1)
        assert any(line.lstrip().startswith('WAIVED') and 'ScatteringSkull' in line for line in lines)

    def test_every_view_has_one_verdict_line_that_agrees_with_the_counts(self, tmp_path):
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        for scene, render, baseline in (('Duck', (9, 9, 9), (9, 9, 9)),
                                        ('Box', (250, 250, 250), (0, 0, 0)),
                                        ('ScatteringSkull', (250, 250, 250), (0, 0, 0))):
            _stage(out_dir, scene, render)
            _bless(base_dir, scene, baseline)
        _stage(out_dir, 'Fresh', (1, 1, 1))              # no baseline blessed for it
        lines = []
        counts = R.build_report(out_dir, base_dir, str(tmp_path / 'r.html'), RR.DEFAULT_TOLERANCE,
                                RR.DIFF_THRESHOLD, say=lines.append)
        words = {line.split()[1]: line.split()[0] for line in lines}
        assert words == {'Duck': 'MATCH', 'Box': 'REGRESSED', 'ScatteringSkull': 'WAIVED',
                         'Fresh': 'UNBASELINED'}
        assert counts == RR.ReportCounts(regressions=1, errors=0, matched=1, waived=1, unbaselined=1)
        assert 'differ' in next(line for line in lines if 'Box' in line)


class TestTheSummaryAgreesWithTheExitStatus:
    def test_the_summary_line_names_every_count(self, capsys):
        counts = RR.ReportCounts(regressions=3, errors=2, matched=140, waived=2, unbaselined=1)
        assert RR.exit_status(counts, 'r.html') == 1
        out = capsys.readouterr().out
        assert ('140 match their baselines, 3 regressed, 2 waived, 1 without a baseline, '
                '2 failed to draw') in out

    def test_a_clean_run_exits_zero(self, capsys):
        assert RR.exit_status(RR.ReportCounts(0, 0, matched=5, waived=1), 'r.html') == 0
        assert '5 match their baselines, 0 regressed' in capsys.readouterr().out

    def test_a_baseline_directory_with_no_baselines_is_not_a_clean_run(self, tmp_path, capsys):
        empty = tmp_path / 'reference_images' / 'gltf_baseline'
        empty.mkdir(parents=True)
        counts = RR.ReportCounts(0, 0, matched=0, unbaselined=149)
        assert RR.exit_status(counts, 'r.html', str(empty)) == 1
        assert 'no baselines in %s' % empty in capsys.readouterr().out

    def test_a_missing_baseline_directory_is_not_a_clean_run(self, tmp_path, capsys):
        counts = RR.ReportCounts(0, 0, matched=0, unbaselined=3)
        assert RR.exit_status(counts, 'r.html', str(tmp_path / 'nowhere')) == 1

    def test_a_first_run_names_baselines_that_do_not_exist_yet(self, tmp_path):
        counts = RR.ReportCounts(0, 0, unbaselined=149)
        assert RR.exit_status(counts, 'r.html', str(tmp_path / 'nowhere'), first_run=True) == 0

    def test_both_commands_take_the_first_run_flag(self):
        from OpenGLContext.bin import x3d_regression
        assert R.build_parser().parse_args(['--first-run']).first_run is True
        assert x3d_regression.build_parser().parse_args(['--first-run']).first_run is True
        assert R.build_parser().parse_args([]).first_run is False

    def test_a_new_scene_awaiting_its_baseline_is_not_a_failure(self, tmp_path):
        _bless(str(tmp_path), 'Duck', (1, 1, 1))
        counts = RR.ReportCounts(0, 0, matched=4, unbaselined=1)
        assert RR.exit_status(counts, 'r.html', str(tmp_path)) == 0


class TestTheCommandRunEndToEnd:
    def _args(self, tmp_path, base_dir, out_dir, api=None):
        return argparse.Namespace(
            backend='glfw', baseline_root=base_dir, out_dir=out_dir, parthenon=None,
            report=str(tmp_path / 'r.html'), report_only=True, only=None, api=api,
            tolerance=RR.DEFAULT_TOLERANCE, diff_threshold=RR.DIFF_THRESHOLD)

    def test_what_is_printed_per_view_is_what_the_exit_status_counts(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'Duck', (9, 9, 9))
        _bless(base_dir, 'Duck', (9, 9, 9))
        _stage(out_dir, 'Box', (250, 250, 250))
        _bless(base_dir, 'Box', (0, 0, 0))
        assert R.run(self._args(tmp_path, base_dir, out_dir)) == 1
        out = capsys.readouterr().out
        assert 'MATCH' in out and 'REGRESSED' in out
        assert '1 match their baselines, 1 regressed' in out

    def test_a_run_over_a_checkout_without_its_baselines_fails(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir = str(tmp_path / 'out')
        _stage(out_dir, 'Duck', (9, 9, 9))
        assert R.run(self._args(tmp_path, str(tmp_path / 'no-submodule'), out_dir)) == 1
        assert 'no baselines in' in capsys.readouterr().out

    def test_a_first_run_over_no_baselines_is_not_a_failure(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir = str(tmp_path / 'out')
        _stage(out_dir, 'Duck', (9, 9, 9))
        args = self._args(tmp_path, str(tmp_path / 'not-yet'), out_dir)
        args.first_run = True
        assert R.run(args) == 0

    def test_the_vulkan_run_is_held_to_the_vulkan_tolerances(self, monkeypatch, tmp_path):
        monkeypatch.setitem(standing.VULKAN_TOLERANCES, 'PrimitiveModeNormalsTest', (6.5, 'between two devices'))
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'PrimitiveModeNormalsTest', (40, 40, 40))
        _bless(base_dir, 'PrimitiveModeNormalsTest', (40, 40, 40))
        _bless(os.path.join(base_dir, 'vulkan'), 'PrimitiveModeNormalsTest', (40, 40, 40))
        image = Image.new('RGB', (40, 40), (40, 40, 40))
        image.paste((250, 250, 250), (0, 0, 40, 2))
        image.save(os.path.join(out_dir, 'PrimitiveModeNormalsTest.png'))
        assert R.run(self._args(tmp_path, base_dir, out_dir)) == 1
        assert R.run(self._args(tmp_path, base_dir, out_dir, api='vulkan')) == 0


def test_the_drawing_line_does_not_claim_the_view_matches(monkeypatch, tmp_path):
    """A drawn view is not yet compared, so its line must not read as a verdict"""
    monkeypatch.setattr(R, 'resolve_model_url', lambda _spec, _parth: ('https://x/Duck.glb', True))

    def fake_render(_spec, _camera, _model, out, *_rest, **_named):
        _png(out, (10, 20, 30))
        return True, {}
    monkeypatch.setattr(R, 'render_view', fake_render)
    spec = gltf_demos.SceneSpec('Duck', source=None)
    args = argparse.Namespace(size=(64, 48), frames=4, delay=0.2)
    provenance = {'git': 'g', 'rendered_at': 't', 'gl_renderer': 'r', 'gl_version': 'v'}
    line = R._render_one(spec, None, 'https://x/Duck.glb', 'Duck', str(tmp_path), args, provenance)
    assert line.split() == ['DREW', 'Duck']


class TestVulkanHasBaselinesOfItsOwn:
    """A run drawn on Vulkan is compared with the Vulkan baselines, in the ``vulkan`` folder beside desktop GL's."""

    def _args(self, tmp_path, base_dir, out_dir, api='vulkan'):
        return argparse.Namespace(
            backend='glfw', baseline_root=base_dir, out_dir=out_dir, parthenon=None,
            report=str(tmp_path / 'r.html'), report_only=True, only=None, api=api,
            tolerance=RR.DEFAULT_TOLERANCE, diff_threshold=RR.DIFF_THRESHOLD)

    def test_each_api_names_its_own_folder(self, tmp_path):
        root = str(tmp_path / 'gltf_baseline')
        assert R.baseline_root_for(root, None) == root
        assert R.baseline_root_for(root, 'gl') == root
        assert R.baseline_root_for(root, 'vulkan') == os.path.join(root, 'vulkan')

    def test_a_vulkan_run_is_held_to_the_vulkan_baseline(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'Duck', (40, 40, 40))
        _bless(base_dir, 'Duck', (250, 250, 250))                 # desktop GL's picture differs
        _bless(os.path.join(base_dir, 'vulkan'), 'Duck', (40, 40, 40))
        assert R.run(self._args(tmp_path, base_dir, out_dir)) == 0
        line = next(line for line in capsys.readouterr().out.splitlines() if 'Duck' in line and 'MATCH' in line)
        assert 'desktop GL 100.00%' in line

    def test_a_desktop_gl_run_is_not_held_to_the_vulkan_baseline(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'Duck', (40, 40, 40))
        _bless(base_dir, 'Duck', (250, 250, 250))
        _bless(os.path.join(base_dir, 'vulkan'), 'Duck', (40, 40, 40))
        assert R.run(self._args(tmp_path, base_dir, out_dir, api=None)) == 1

    def test_a_view_with_no_vulkan_baseline_names_the_command_that_makes_it(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'Duck', (40, 40, 40))
        _stage(out_dir, 'Box', (40, 40, 40))
        _bless(base_dir, 'Duck', (40, 40, 40))
        _bless(os.path.join(base_dir, 'vulkan'), 'Box', (40, 40, 40))
        lines = []
        counts = R.build_report(out_dir, R.baseline_root_for(base_dir, 'vulkan'), str(tmp_path / 'r.html'),
                                RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD, api='vulkan', say=lines.append,
                                beside=('desktop GL', base_dir))
        assert counts.unbaselined == 1
        missing = next(line for line in lines if 'Duck' in line)
        assert missing.split()[0] == 'UNBASELINED'
        assert 'oglc-gltf-regression --api vulkan --bless Duck' in missing

    def test_the_report_shows_the_desktop_gl_baseline_beside_the_vulkan_render(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'Duck', (40, 40, 40))
        _bless(base_dir, 'Duck', (250, 250, 250))
        _bless(os.path.join(base_dir, 'vulkan'), 'Duck', (40, 40, 40))
        R.run(self._args(tmp_path, base_dir, out_dir))
        page = (tmp_path / 'r.html').read_text()
        assert '<h4>Desktop GL</h4>' in page
        assert 'Duck_desktop_gl_diff.png' in page

    def test_bless_on_vulkan_writes_the_vulkan_baselines_and_leaves_desktop_gl_s(self, tmp_path):
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'Duck', (40, 40, 40))
        with open(os.path.join(out_dir, 'Duck.json'), 'w') as handle:
            json.dump({'scene': 'Duck', 'api': 'vulkan'}, handle)
        _bless(base_dir, 'Duck', (250, 250, 250))
        before = open(os.path.join(base_dir, 'Duck.png'), 'rb').read()
        assert R.bless(out_dir, base_dir, [], 'vulkan') == 0
        assert open(os.path.join(base_dir, 'Duck.png'), 'rb').read() == before
        assert not os.path.exists(os.path.join(base_dir, 'Duck.json'))
        assert Image.open(os.path.join(base_dir, 'vulkan', 'Duck.png')).getpixel((0, 0)) == (40, 40, 40)

    def test_a_render_is_blessed_only_as_the_api_it_was_drawn_with(self, tmp_path, capsys):
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        _stage(out_dir, 'Duck', (40, 40, 40))                     # a record with no api is desktop GL's
        assert R.bless(out_dir, base_dir, [], 'vulkan') == 1
        assert not os.path.exists(os.path.join(base_dir, 'vulkan', 'Duck.png'))
        with open(os.path.join(out_dir, 'Duck.json'), 'w') as handle:
            json.dump({'scene': 'Duck', 'api': 'vulkan'}, handle)
        assert R.bless(out_dir, base_dir, []) == 1
        assert not os.path.exists(os.path.join(base_dir, 'Duck.png'))
        assert 'drawn on vulkan' in capsys.readouterr().out

    def test_a_record_names_the_api_it_was_drawn_with(self):
        spec = gltf_demos.SceneSpec('Duck', source=None)
        provenance = {'git': 'g', 'rendered_at': 't', 'vulkan_device': 'Radeon (Vulkan 1.4)'}
        for api, named in ((None, 'gl'), ('gl', 'gl'), ('vulkan', 'vulkan')):
            args = argparse.Namespace(frames=8, delay=0.5, size=(900, 640), api=api)
            meta = R._view_metadata(spec, None, 'https://x/Duck.glb', args, provenance)
            assert meta['api'] == named
            assert meta['vulkan_device'] == 'Radeon (Vulkan 1.4)'

    def test_a_vulkan_run_records_the_vulkan_device(self, monkeypatch):
        asked = []
        monkeypatch.setattr(RR, 'gl_renderer', lambda backend='glfw': asked.append('gl') or {'gl_renderer': 'r'})
        monkeypatch.setattr(RR, 'vulkan_device', lambda: asked.append('vulkan') or {'vulkan_device': 'd'})
        assert R.renderer_of(argparse.Namespace(api='vulkan', backend='glfw'))() == {'vulkan_device': 'd'}
        assert R.renderer_of(argparse.Namespace(api=None, backend='glfw'))() == {'gl_renderer': 'r'}
        assert asked == ['vulkan', 'gl']
