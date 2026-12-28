"""The regression runner's non-GL logic: diffing a new render against a baseline,
deciding what counts as a regression, selecting scenes, blessing, argument/env
resolution, the render-command assembly and the report driver. The actual model
renders spawn the GL viewer in a subprocess and are exercised by the conformance
suite, not here."""
import argparse
import json
import os
import signal
import subprocess
import threading
import types
import tracemalloc

import pytest

import PIL
from PIL import Image

from OpenGLContext.bin import gltf_regression as R
from OpenGLContext.bin import x3d_regression
from OpenGLContext.testing import renderregression as RR
from OpenGLContext.loaders.gltf_demos import SceneSpec
from OpenGLContext.loaders import resolver
from OpenGLContext.testing.glcontext import gl_available


def _png(path, color, size=(16, 16)):
    Image.new('RGB', size, color).save(path)


class TestCompare:
    def test_identical_images_are_not_a_regression(self, tmp_path):
        a = str(tmp_path / 'a.png')
        b = str(tmp_path / 'b.png')
        _png(a, (120, 130, 140))
        _png(b, (120, 130, 140))
        result, stats = RR.compare(a, b, str(tmp_path / 'd.png'), RR.DIFF_THRESHOLD)
        assert stats['percent_different'] == 0.0
        assert RR.is_regression(result, RR.DEFAULT_TOLERANCE) is False

    def test_changed_image_is_a_regression_and_writes_a_diff(self, tmp_path):
        a = str(tmp_path / 'a.png')
        b = str(tmp_path / 'b.png')
        diff = str(tmp_path / 'd.png')
        _png(a, (10, 10, 10))
        _png(b, (200, 200, 200))
        result, stats = RR.compare(a, b, diff, RR.DIFF_THRESHOLD)
        assert stats['percent_different'] > RR.DEFAULT_TOLERANCE
        assert RR.is_regression(result, RR.DEFAULT_TOLERANCE) is True
        assert os.path.exists(diff)          # a heatmap was saved

    def test_shape_mismatch_is_a_regression(self, tmp_path):
        a = str(tmp_path / 'a.png')
        b = str(tmp_path / 'b.png')
        _png(a, (0, 0, 0), size=(16, 16))
        _png(b, (0, 0, 0), size=(8, 8))
        result, _ = RR.compare(a, b, str(tmp_path / 'd.png'), RR.DIFF_THRESHOLD)
        assert result.shapes_match is False
        assert RR.is_regression(result, RR.DEFAULT_TOLERANCE) is True


class TestSelectAndBless:
    def test_only_filters_scenes(self):
        picked = [s.name for s in R.select_scenes(['Duck', 'MetalRoughSpheres'])]
        assert set(picked) == {'Duck', 'MetalRoughSpheres'}

    def test_no_filter_returns_full_roster(self):
        assert len(R.select_scenes(None)) == len(R.select_scenes([])) > 5

    def test_bless_flag_semantics(self):
        # absent -> None (no bless); bare --bless -> [] (bless all); named -> list
        assert R.build_parser().parse_args([]).bless is None
        assert R.build_parser().parse_args(['--bless']).bless == []
        assert R.build_parser().parse_args(['--bless', 'Duck']).bless == ['Duck']

    def test_baseline_root_env_override(self, monkeypatch, tmp_path):
        monkeypatch.setenv('OPENGLCONTEXT_GLTF_BASELINE', str(tmp_path))
        assert R.default_baseline_root() == str(tmp_path)


class TestReportLocation:
    def test_default_report_lands_under_tests_subdir(self):
        # not inside a virtualenv/site-packages -- a subdirectory of the source
        # tree's tests/ (the report must never write into .venv)
        path = R.default_report_path().replace(os.sep, '/')
        assert '/tests/gltf_regression/' in path
        assert 'site-packages' not in path and '.venv' not in path

    def test_source_root_has_tests_and_package(self):
        root = RR.source_root()
        assert root is not None
        assert os.path.isdir(os.path.join(root, 'tests'))
        assert os.path.isfile(os.path.join(root, 'OpenGLContext', '__init__.py'))

    def test_source_root_walks_up_from_a_markerless_cwd(self, tmp_path, monkeypatch):
        # From a directory with no markers the cwd branch walks to the filesystem
        # root and breaks, then the REPO fallback still finds the checkout.
        monkeypatch.chdir(tmp_path)
        assert RR.source_root() is not None


class TestParseSize:
    def test_parses_wxh(self):
        assert RR.parse_size('1280x720') == (1280, 720)
        assert RR.parse_size('900X640') == (900, 640)


class TestEnvironmentResolution:
    def test_studio_keyword_resolves_to_the_hdr_panorama(self):
        spec = SceneSpec('X', background='cube', environment='studio')
        assert R._environment_for(spec) == (R._STUDIO_HDR, '1.0')

    def test_no_environment_keeps_the_procedural_outdoor_cube(self):
        spec = SceneSpec('X', background='cube', environment=None)
        env, ibl = R._environment_for(spec)
        assert ibl == '0.9'                       # the bundled procedural default

    def test_explicit_hdr_name_passes_straight_through(self):
        spec = SceneSpec('X', background='cube', environment='brown_photostudio_02')
        assert R._environment_for(spec) == ('brown_photostudio_02', '1.0')

    def test_procedural_studio_uses_the_dim_neutral_cube(self):
        spec = SceneSpec('X', background='cube', environment='procedural_studio')
        _, ibl = R._environment_for(spec)
        assert ibl == '0.7'


class TestCaptureStats:
    def test_reads_numeric_values_and_none(self):
        stats = R._parse_capture_stats('CAPTURE_STATS load_seconds=1.5 fps=None\n')
        assert stats == {'load_seconds': 1.5, 'fps': None}

    def test_non_numeric_value_is_kept_as_a_string(self):
        stats = R._parse_capture_stats('CAPTURE_STATS gpu=nvidia\n')
        assert stats == {'gpu': 'nvidia'}

    def test_no_stats_line_gives_an_empty_dict(self):
        assert R._parse_capture_stats('nothing here\n') == {}


class TestViewMetadata:
    def _args(self):
        return argparse.Namespace(frames=8, delay=0.5, size=(900, 640))

    def _prov(self):
        return {'git': 'abc123', 'rendered_at': '2026-01-01T00:00:00',
                'gl_renderer': 'TestGPU', 'gl_version': '4.6'}

    def test_auto_framed_scene_records_the_fit_knobs(self):
        spec = SceneSpec('Duck', yaw=-0.6, elevation=0.05, margin=0.9)
        meta = R._view_metadata(spec, None, 'https://x/Duck.glb', self._args(),
                                self._prov(), {'load_seconds': 2.0, 'fps': 30.0})
        assert meta['scene'] == 'Duck' and meta['camera'] is None
        assert meta['load_context'] == 'url' and meta['load_seconds'] == 2.0
        assert meta['framing'] == {'yaw': -0.6, 'elevation': 0.05, 'tilt': 0.0,
                                   'margin': 0.9}
        assert meta['git'] == 'abc123' and meta['gl_renderer'] == 'TestGPU'

    def test_interior_shot_records_eye_and_look_at(self):
        spec = SceneSpec('Room', eye=(1.0, 2.0, 3.0), look_at=(0.0, 0.0, 0.0))
        meta = R._view_metadata(spec, 0, '/local/room.glb', self._args(), self._prov())
        assert meta['load_context'] == 'local'
        assert meta['framing'] == {'eye': [1.0, 2.0, 3.0], 'look_at': [0.0, 0.0, 0.0]}

    def test_cube_scene_records_its_environment(self):
        spec = SceneSpec('Shiny', background='cube', environment='studio')
        meta = R._view_metadata(spec, None, None, self._args(), self._prov())
        assert meta['environment'] == R._STUDIO_HDR and meta['ibl_intensity'] == '1.0'


class TestDefaultOutDir:
    def test_lands_next_to_the_report(self):
        out = R.default_out_dir().replace(os.sep, '/')
        assert out.endswith('/renders')
        assert '/tests/gltf_regression/' in out


class TestRenderView:
    """render_view assembles the viewer command line and reads back its stats; the
    subprocess itself is stubbed so no GL runs here."""

    def _spec(self, **kw):
        return SceneSpec('Duck', yaw=-0.6, elevation=0.05, tilt=0.0, margin=0.9, **kw)

    def _patch(self, monkeypatch, recorder, stdout='CAPTURE_STATS load_seconds=1.0 fps=42\n',
               returncode=0, stderr=''):
        def fake_run(cmd, **kw):
            recorder['cmd'] = cmd
            recorder['env'] = kw.get('env')
            return types.SimpleNamespace(stdout=stdout, returncode=returncode, stderr=stderr)
        monkeypatch.setattr(R.subprocess, 'run', fake_run)
        monkeypatch.setattr(R.os.path, 'exists', lambda _p: True)

    def test_auto_frame_run_passes_framing_flags_and_reads_stats(self, monkeypatch):
        rec = {}
        self._patch(monkeypatch, rec)
        ok, stats = R.render_view(self._spec(), None, 'm.glb', 'o.png',
                                  (800, 600), 8, 0.5)
        assert ok is True and stats == {'load_seconds': 1.0, 'fps': 42.0, 'returncode': 0}
        cmd = rec['cmd']
        assert '--no-cameras' in cmd and '--capture' in cmd and 'o.png' in cmd
        assert '--size' in cmd and '800x600' in cmd

    @pytest.mark.parametrize('asked, drawn', [('sky', 'reference-sky'), ('', 'reference-sky'),
                                              ('none', 'none'), ('cube', 'cube')])
    def test_a_capture_is_drawn_against_a_backdrop_the_viewers_styling_leaves_alone(
            self, monkeypatch, asked, drawn):
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(self._spec(background=asked), None, 'm.glb', 'o.png', (800, 600), 8, 0.5)
        cmd = rec['cmd']
        assert cmd[cmd.index('--background') + 1] == drawn

    def test_a_view_is_drawn_with_the_api_it_is_asked_for(self, monkeypatch):
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(self._spec(), None, 'm.glb', 'o.png', (800, 600), 8, 0.5, 'offscreen')
        assert rec['env']['OPENGLCONTEXT_API'] == 'gl'  # the baselines' API, whatever the engine's default
        R.render_view(self._spec(), None, 'm.glb', 'o.png', (800, 600), 8, 0.5, 'offscreen', 'vulkan')
        assert rec['env']['OPENGLCONTEXT_API'] == 'vulkan' and rec['env']['OPENGLCONTEXT_BACKEND'] == 'vulkan'

    @pytest.mark.parametrize('asked, drawn, ok', [
        (None, 'gl', True), ('vulkan', 'vulkan', True), ('vulkan', 'gl', False), (None, 'vulkan', False)])
    def test_a_view_drawn_on_another_api_has_failed(self, monkeypatch, asked, drawn, ok):
        self._patch(monkeypatch, {}, stdout='CAPTURE_STATS load_seconds=1.0 fps=42 api=%s\n' % drawn)
        found, stats = R.render_view(self._spec(), None, 'm.glb', 'o.png', (800, 600), 8, 0.5, 'offscreen', asked)
        assert found is ok
        assert stats.get('error') == (None if ok else 'drawn on %s, not on %s' % (drawn, asked or 'gl'))

    def test_a_view_on_a_software_rasteriser_draws_the_probe_and_the_refraction(self, monkeypatch):
        """``auto`` draws the analytic sky and blended glass on a CPU rasteriser, which no baseline shows."""
        rec = {}
        self._patch(monkeypatch, rec)
        monkeypatch.setenv('OPENGLCONTEXT_IBL', 'analytic')
        R.render_view(self._spec(), None, 'm.glb', 'o.png', (800, 600), 8, 0.5, 'offscreen', 'vulkan')
        assert rec['env']['OPENGLCONTEXT_IBL'] == 'full'
        assert rec['env']['OPENGLCONTEXT_TRANSMISSION'] == 'full'

    @pytest.mark.parametrize('api, window_system, baselines', [
        ('gles', None, 'root'), ('webgpu', 'webgpu', os.path.join('root', 'vulkan'))])
    def test_an_api_with_no_baselines_of_its_own_borrows_them(self, monkeypatch, api, window_system, baselines):
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(self._spec(), None, 'm.glb', 'o.png', (800, 600), 8, 0.5, 'offscreen', api)
        assert rec['env']['OPENGLCONTEXT_API'] == api
        if window_system:
            assert rec['env']['OPENGLCONTEXT_BACKEND'] == window_system
        assert R.baseline_root_for('root', api) == baselines
        assert R.build_parser().parse_args(['--api', api]).api == api

    @pytest.mark.parametrize('command', [R, x3d_regression])
    @pytest.mark.parametrize('api, owner', [('gles', 'gl'), ('webgpu', 'vulkan')])
    def test_borrowed_baselines_are_not_made_from_the_borrower(self, command, api, owner, capsys):
        with pytest.raises(SystemExit):
            command.main(['--api', api, '--bless'])
        assert '--api %s' % owner in capsys.readouterr().err

    def test_a_webgpu_view_with_no_baseline_names_vulkans_command(self):
        assert R.bless_command('webgpu')({'scene': 'Duck'}, 'Duck') == 'oglc-gltf-regression --api vulkan --bless Duck'

    def test_the_command_takes_an_api(self):
        assert R.build_parser().parse_args(['--api', 'vulkan']).api == 'vulkan'
        assert R.build_parser().parse_args([]).api is None

    def test_explicit_eye_and_look_at_are_passed_for_an_interior_shot(self, monkeypatch):
        rec = {}
        self._patch(monkeypatch, rec)
        spec = self._spec(eye=(1.0, 2.0, 3.0), look_at=(0.0, 0.0, 0.0))
        R.render_view(spec, None, 'm.glb', 'o.png', (800, 600), 8, 0.5)
        joined = ' '.join(rec['cmd'])
        assert '--eye=' in joined and '--look-at=' in joined

    def test_baked_camera_run_adopts_the_authored_pose(self, monkeypatch):
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(self._spec(), 2, 'm.glb', 'o.png', (800, 600), 8, 0.5)
        cmd = rec['cmd']
        assert '--camera' in cmd and '2' in cmd and '--no-cameras' not in cmd

    def test_cube_scene_appends_environment_and_ibl(self, monkeypatch):
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(self._spec(background='cube', environment='studio'),
                      None, 'm.glb', 'o.png', (800, 600), 8, 0.5)
        assert '--environment' in rec['cmd'] and '--ibl-intensity' in rec['cmd']

    @pytest.mark.parametrize('api, rays, lit', [(None, False, True), ('gl', False, True), ('vulkan', False, True), ('vulkan', True, False)])
    def test_a_scene_with_a_probe_grid_is_lit_by_one_unless_its_bounce_light_is_traced(self, monkeypatch, api, rays, lit):
        """Desktop GL and the raster views of Vulkan have no traced bounce light: a scene that asks for a probe grid is drawn there with
        sceneProbeGrid."""
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(self._spec(probe_grid=True), None, 'm.glb', 'o.png', (800, 600), 8, 0.5, api=api, rays=rays)
        assert (rec['env'].get('OPENGLCONTEXT_SCENE_PROBE_GRID') == '1') is lit
        R.render_view(self._spec(), None, 'm.glb', 'o.png', (800, 600), 8, 0.5, api=api, rays=rays)
        assert 'OPENGLCONTEXT_SCENE_PROBE_GRID' not in rec['env']

    @pytest.mark.parametrize('rays, averaged, mode', [(True, True, 'taa'), (True, False, None), (False, True, None)])
    def test_only_the_traced_view_of_a_scene_that_asks_for_it_is_averaged_over_its_frames(self, monkeypatch, rays, averaged, mode):
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(self._spec(rays_averaged=averaged), None, 'm.glb', 'o.png', (800, 600), 8, 0.5, api='vulkan', rays=rays)
        assert rec['env'].get('OPENGLCONTEXT_TAA') == mode

    @pytest.mark.parametrize('probe_grid, seconds', [(False, R.RENDER_TIMEOUT), (True, R.PROBE_GRID_TIMEOUT)])
    def test_a_view_settling_a_probe_grid_is_given_longer(self, monkeypatch, probe_grid, seconds):
        given = []

        def slow(cmd, **kw):
            given.append(kw['timeout'])
            raise subprocess.TimeoutExpired(cmd, kw['timeout'])
        monkeypatch.setattr(R.subprocess, 'run', slow)
        ok, stats = R.render_view(self._spec(probe_grid=probe_grid), None, 'm.glb', 'o.png', (800, 600), 8, 0.5)
        assert given == [seconds] and seconds > 0
        assert ok is False and stats == {'error': 'timed out after %d seconds' % seconds}
        assert R.PROBE_GRID_TIMEOUT > R.RENDER_TIMEOUT

    def test_animated_scene_pins_the_animation_time(self, monkeypatch):
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(self._spec(anim_time=1.0), None, 'm.glb', 'o.png',
                      (800, 600), 8, 0.5)
        assert '--anim-time' in rec['cmd']

    def test_timeout_reports_failure(self, monkeypatch):
        def boom(cmd, **_kw):
            raise subprocess.TimeoutExpired(cmd, 120)
        monkeypatch.setattr(R.subprocess, 'run', boom)
        ok, stats = R.render_view(self._spec(), None, 'm.glb', 'o.png',
                                  (800, 600), 8, 0.5)
        assert ok is False and stats == {'error': 'timed out after 120 seconds'}

    def test_a_viewer_killed_after_its_capture_failed(self, monkeypatch):
        self._patch(monkeypatch, {}, returncode=-int(signal.SIGABRT), stderr='Fatal Python error: Aborted\n')
        ok, stats = R.render_view(self._spec(), None, 'm.glb', 'o.png',
                                  (800, 600), 8, 0.5)
        assert ok is False
        assert stats['error'] == 'killed by SIGABRT: Fatal Python error: Aborted'


class TestResolveModelUrl:
    def test_local_source_that_exists_is_returned_as_a_path(self, monkeypatch, tmp_path):
        p = tmp_path / 'm.glb'
        p.write_bytes(b'x')
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: (str(p), True))
        src, is_url = R.resolve_model_url(SceneSpec('L'))
        assert src == str(p) and is_url is False

    def test_missing_local_source_resolves_to_none(self, monkeypatch):
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('/no/such.glb', True))
        src, is_url = R.resolve_model_url(SceneSpec('L'))
        assert src is None and is_url is False

    def test_sample_uses_the_glb_url_when_the_cache_confirms_it(self, monkeypatch):
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('Duck', False))
        monkeypatch.setattr(R.gltf, 'sample_model_url', lambda n: 'https://x/%s.glb' % n)
        monkeypatch.setattr(R, '_cached_url_path', lambda _url, _cache: '/cache/hit')
        src, is_url = R.resolve_model_url(SceneSpec('Duck', source=None))
        assert src == 'https://x/Duck.glb' and is_url is True

    def test_sample_falls_back_to_the_gltf_url_when_no_glb(self, monkeypatch):
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('Duck', False))
        monkeypatch.setattr(R.gltf, 'sample_model_url', lambda n: 'https://x/%s.glb' % n)
        def miss(_url, _cache):
            raise RuntimeError('not cached')
        monkeypatch.setattr(R, '_cached_url_path', miss)
        src, is_url = R.resolve_model_url(SceneSpec('Duck', source=None))
        assert src.endswith('/glTF/Duck.gltf') and is_url is True

    def test_a_scene_named_by_url_is_handed_to_the_viewer_as_that_url(self, monkeypatch):
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('https://x/s.glb', False))
        src, is_url = R.resolve_model_url(SceneSpec('S', source='https://x/s.glb'))
        assert src == 'https://x/s.glb' and is_url is True


class TestResolveModel:
    def test_local_source_that_exists(self, monkeypatch, tmp_path):
        p = tmp_path / 'm.glb'
        p.write_bytes(b'x')
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: (str(p), True))
        assert R.resolve_model(SceneSpec('L')) == str(p)

    def test_sample_resolves_via_the_glb_cache(self, monkeypatch):
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('Duck', False))
        monkeypatch.setattr(R.gltf, 'sample_model_url', lambda n: 'https://x/%s.glb' % n)
        monkeypatch.setattr(R, '_cached_url_path', lambda _url, _cache: '/cache/Duck.glb')
        assert R.resolve_model(SceneSpec('Duck', source=None)) == '/cache/Duck.glb'

    def test_sample_mirrors_the_multi_file_gltf_when_the_glb_is_absent(
            self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('Duck', False))
        def miss(_url, _cache):
            raise RuntimeError('no glb')
        monkeypatch.setattr(R, '_cached_url_path', miss)
        monkeypatch.setattr(R, '_MIRROR_DIR', str(tmp_path))
        # the mirrored .gltf has no external buffers/images, so nothing more downloads
        def fake_dl(_url, dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, 'w') as fh:
                json.dump({'buffers': [], 'images': []}, fh)
        monkeypatch.setattr(R, '_dl', fake_dl)
        out = R.resolve_model(SceneSpec('Duck', source=None))
        assert out.endswith(os.path.join('Duck', 'Duck.gltf'))

    def test_a_scene_named_by_url_is_fetched_from_that_url(self, monkeypatch):
        asked = []
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('https://x/s.glb', False))
        monkeypatch.setattr(R, '_cached_url_path',
                            lambda url, _cache: asked.append(url) or '/cache/s.glb')
        out = R.resolve_model(SceneSpec('S', source='https://x/s.glb'))
        assert out == '/cache/s.glb'
        assert asked == ['https://x/s.glb']

    def test_an_unreachable_url_scene_resolves_to_none_without_mirroring(self, monkeypatch):
        # The Khronos .gltf mirror is for catalogue samples; a URL scene names one
        # file, so a failed fetch is the end of it rather than a second guess.
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('https://x/s.glb', False))
        def unreachable(_url, _cache):
            raise RuntimeError('offline')
        monkeypatch.setattr(R, '_cached_url_path', unreachable)
        monkeypatch.setattr(R, '_dl', lambda _url, _dst: pytest.fail(
            'mirrored a URL scene as if it were a Khronos sample'))
        assert R.resolve_model(SceneSpec('S', source='https://x/s.glb')) is None


class TestRenderScenes:
    def _args(self, **kw):
        base = dict(bless=None, size=(64, 48), frames=4, delay=0.2)
        base.update(kw)
        return argparse.Namespace(**base)

    def _prov(self):
        return {'git': 'g', 'rendered_at': 't', 'gl_renderer': 'r', 'gl_version': 'v'}

    def test_writes_metadata_and_bless_makes_it_the_baseline(self, monkeypatch, tmp_path):
        out_dir = tmp_path / 'out'
        base_dir = tmp_path / 'base'
        monkeypatch.setattr(R, 'resolve_model_url',
                            lambda _spec, _parth: ('https://x/Duck.glb', True))

        def fake_render(_spec, _camera, _model, out, _size, _frames, _delay, _env, _api=None, rays=False):
            _png(out, (10, 20, 30))          # leave a render on disk
            return True, {'load_seconds': 1.0}
        monkeypatch.setattr(R, 'render_view', fake_render)
        spec = SceneSpec('Duck', source=None)
        R.render_scenes([spec], str(out_dir), str(base_dir), None, self._args(), self._prov())
        assert (out_dir / 'Duck.png').exists() and (out_dir / 'Duck.json').exists()
        assert not base_dir.exists()
        meta = json.loads((out_dir / 'Duck.json').read_text())
        assert meta['scene'] == 'Duck'
        assert R.bless(str(out_dir), str(base_dir), []) == 0
        assert (base_dir / 'Duck.png').exists() and (base_dir / 'Duck.json').exists()
        assert R.bless(str(out_dir), str(tmp_path / 'other'), ['Sponza']) == 1

    def test_views_are_drawn_side_by_side_and_told_in_the_roster_s_order(self, monkeypatch, tmp_path, capsys):
        together = threading.Barrier(2, timeout=30)
        monkeypatch.setattr(R, 'resolve_model_url', lambda _spec, _parth: ('https://x/a.glb', True))

        def fake_render(spec, *_args, **_options):
            together.wait()                 # broken unless the other view is being drawn too
            return False, {'error': spec.name}
        monkeypatch.setattr(R, 'render_view', fake_render)
        slugs = R.render_scenes([SceneSpec('Duck', source=None), SceneSpec('Box', source=None)], str(tmp_path / 'o'),
                                str(tmp_path / 'b'), None, self._args(jobs=2), self._prov())
        assert slugs == ['Duck', 'Box']
        assert [line.split()[1] for line in capsys.readouterr().out.splitlines()] == ['Duck', 'Box']

    def test_failed_render_is_reported_and_recorded(
            self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(R, 'resolve_model_url',
                            lambda _spec, _parth: ('https://x/Duck.glb', True))
        monkeypatch.setattr(R, 'render_view',
                            lambda *_a, **_k: (False, {'error': 'exit status 1'}))
        out_dir = tmp_path / 'out'
        R.render_scenes([SceneSpec('Duck', source=None)], str(out_dir),
                        str(tmp_path / 'b'), None, self._args(bless=[]), self._prov())
        assert 'exit status 1' in capsys.readouterr().out
        assert json.loads((out_dir / 'Duck.json').read_text())['error'] == 'exit status 1'
        assert not (tmp_path / 'b' / 'Duck.png').exists()

    def test_unavailable_model_is_skipped(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(R, 'resolve_model_url', lambda _spec, _parth: (None, False))
        called = {}
        monkeypatch.setattr(R, 'render_view',
                            lambda *_a, **_k: called.setdefault('ran', True))
        R.render_scenes([SceneSpec('Gone', source=None)], str(tmp_path / 'o'),
                        str(tmp_path / 'b'), None, self._args(), self._prov())
        assert 'ran' not in called                      # never tried to render
        assert 'model unavailable' in capsys.readouterr().out
        record = json.loads((tmp_path / 'o' / 'Gone.json').read_text())
        assert record['error'] == 'model unavailable'


class TestBuildReportAndRun:
    def _stage(self, out_dir, slug, color=(30, 30, 30)):
        os.makedirs(out_dir, exist_ok=True)
        _png(os.path.join(out_dir, slug + '.png'), color)
        with open(os.path.join(out_dir, slug + '.json'), 'w') as fh:
            json.dump({'scene': slug}, fh)

    def test_matching_baseline_is_not_a_regression(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir = str(tmp_path / 'out')
        base_dir = str(tmp_path / 'base')
        self._stage(out_dir, 'Duck', (40, 40, 40))
        os.makedirs(base_dir)
        _png(os.path.join(base_dir, 'Duck.png'), (40, 40, 40))       # identical
        report = str(tmp_path / 'report.html')
        n = R.build_report(out_dir, base_dir, report, RR.DEFAULT_TOLERANCE,
                           RR.DIFF_THRESHOLD)
        assert (n.regressions, n.errors) == (0, 0) and os.path.exists(report)

    def test_diverging_baseline_counts_as_a_regression(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir = str(tmp_path / 'out')
        base_dir = str(tmp_path / 'base')
        self._stage(out_dir, 'Duck', (250, 250, 250))
        os.makedirs(base_dir)
        _png(os.path.join(base_dir, 'Duck.png'), (0, 0, 0))          # wildly different
        report = str(tmp_path / 'report.html')
        n = R.build_report(out_dir, base_dir, report, RR.DEFAULT_TOLERANCE,
                           RR.DIFF_THRESHOLD)
        assert (n.regressions, n.errors) == (1, 0)

    def test_upstream_screenshot_failure_does_not_break_the_report(
            self, monkeypatch, tmp_path):
        def boom(_scene):
            raise RuntimeError('offline')
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', boom)
        out_dir = str(tmp_path / 'out')
        base_dir = str(tmp_path / 'base')
        self._stage(out_dir, 'Duck', (40, 40, 40))
        os.makedirs(base_dir)
        _png(os.path.join(base_dir, 'Duck.png'), (40, 40, 40))
        report = str(tmp_path / 'r.html')
        counts = R.build_report(out_dir, base_dir, report, RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert (counts.regressions, counts.errors) == (0, 0)
        assert os.path.exists(report)

    def test_missing_baseline_is_skipped_not_failed(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir = str(tmp_path / 'out')
        self._stage(out_dir, 'Duck')
        report = str(tmp_path / 'report.html')
        n = R.build_report(out_dir, str(tmp_path / 'empty'), report,
                           RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert (n.regressions, n.errors, n.unbaselined) == (0, 0, 1)   # no baseline -> skip, not fail

    def test_stages_external_baseline_and_upstream_into_the_report_bundle(
            self, monkeypatch, tmp_path):
        upstream = tmp_path / 'up.png'
        _png(str(upstream), (5, 6, 7))
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot',
                            lambda _scene: str(upstream))
        out_dir = str(tmp_path / 'out')
        base_dir = str(tmp_path / 'base')
        self._stage(out_dir, 'Duck', (40, 40, 40))
        os.makedirs(base_dir)
        _png(os.path.join(base_dir, 'Duck.png'), (40, 40, 40))
        # report lives in its own dir, so the baseline/upstream are OUTSIDE it and
        # get copied into the render dir to make a self-contained bundle.
        report = str(tmp_path / 'reportdir' / 'r.html')
        R.build_report(out_dir, base_dir, report, RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert os.path.exists(os.path.join(out_dir, 'Duck_baseline.png'))
        assert os.path.exists(os.path.join(out_dir, 'Duck_upstream.png'))

    def test_a_second_report_copies_no_image_again(self, monkeypatch, tmp_path):
        upstream = tmp_path / 'up.png'
        _png(str(upstream), (5, 6, 7))
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: str(upstream))
        out_dir, base_dir = str(tmp_path / 'out'), str(tmp_path / 'base')
        self._stage(out_dir, 'Duck', (40, 40, 40))
        os.makedirs(base_dir)
        _png(os.path.join(base_dir, 'Duck.png'), (40, 40, 40))
        report = str(tmp_path / 'reportdir' / 'r.html')
        R.build_report(out_dir, base_dir, report, RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        copied = []
        real = R.renderregression.atomicfiles.copy_file
        monkeypatch.setattr(R.renderregression.atomicfiles, 'copy_file',
                            lambda src, dst: copied.append(dst) or real(src, dst))
        R.build_report(out_dir, base_dir, report, RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert copied == []
        _png(os.path.join(base_dir, 'Duck.png'), (41, 40, 40), size=(32, 32))   # replaced
        R.build_report(out_dir, base_dir, report, RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert copied == [os.path.join(out_dir, 'Duck_baseline.png')]

    def test_unreadable_metadata_and_a_missing_render_are_reported_as_errors(
            self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir = tmp_path / 'out'
        out_dir.mkdir()
        (out_dir / 'Broken.json').write_text('this is not json {')     # unreadable meta
        report = str(tmp_path / 'r.html')                              # + no render png
        n = R.build_report(str(out_dir), str(tmp_path / 'b'), report,
                           RR.DEFAULT_TOLERANCE, RR.DIFF_THRESHOLD)
        assert (n.regressions, n.errors) == (0, 1) and os.path.exists(report)                  # an error, not a regression

    def test_full_run_renders_then_reports(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        monkeypatch.setattr(RR, 'gl_renderer', lambda *_backend: {
            'git': 'g', 'rendered_at': 't', 'gl_renderer': 'r', 'gl_version': 'v'})
        out_dir = str(tmp_path / 'out')
        base_dir = str(tmp_path / 'base')

        def fake_render_scenes(_scenes, od, _br, _parth, _args, _prov):
            self._stage(od, 'Duck', (40, 40, 40))          # produce one render
        monkeypatch.setattr(R, 'render_scenes', fake_render_scenes)
        os.makedirs(base_dir)
        _png(os.path.join(base_dir, 'Duck.png'), (40, 40, 40))
        args = argparse.Namespace(
            backend='glfw', baseline_root=base_dir, out_dir=out_dir, parthenon=None,
            report=str(tmp_path / 'r.html'), report_only=False, only=None,
            bless=None, size=(64, 48), frames=4, delay=0.2,
            tolerance=RR.DEFAULT_TOLERANCE, diff_threshold=RR.DIFF_THRESHOLD)
        assert R.run(args) == 0

    def test_report_only_run_rebuilds_without_rendering(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        # if rendering were attempted the test would spawn GL; assert it is not.
        monkeypatch.setattr(R, 'render_scenes',
                            lambda *_a, **_k: pytest.fail('render_scenes ran'))
        out_dir = str(tmp_path / 'out')
        base_dir = str(tmp_path / 'base')
        self._stage(out_dir, 'Duck', (40, 40, 40))
        os.makedirs(base_dir)
        _png(os.path.join(base_dir, 'Duck.png'), (40, 40, 40))
        args = argparse.Namespace(
            backend='glfw', baseline_root=base_dir, out_dir=out_dir, parthenon=None,
            report=str(tmp_path / 'r.html'), report_only=True, only=None,
            tolerance=RR.DEFAULT_TOLERANCE, diff_threshold=RR.DIFF_THRESHOLD)
        assert R.run(args) == 0

    def test_main_report_only_returns_the_regression_count(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda _scene: None)
        out_dir = str(tmp_path / 'out')
        base_dir = str(tmp_path / 'base')
        self._stage(out_dir, 'Duck', (255, 255, 255))
        os.makedirs(base_dir)
        _png(os.path.join(base_dir, 'Duck.png'), (0, 0, 0))
        rc = R.main(['--report-only', '--out-dir', out_dir, '--baseline-root', base_dir,
                     '--report', str(tmp_path / 'r.html')])
        assert rc == 1                                   # the divergence is reported


class TestProvenance:
    def test_provenance_stamps_git_time_and_gpu_identity(self):
        prov = RR.provenance()
        assert set(prov) >= {'git', 'rendered_at', 'gl_renderer', 'gl_version'}
        assert prov['git']                               # a hash or 'unknown', never empty
        assert 'T' in prov['rendered_at']                # ISO timestamp

    def test_the_gl_identity_is_the_one_the_renders_are_made_in(self):
        """The probe asks for the profile the renders use, not the default one.

        A driver that names the profile in GL_VERSION otherwise stamps every
        baseline with a compatibility context the renders were never made in,
        and a reader comparing two baselines is told the wrong thing about the
        one difference that most changes a frame.
        """

        if not gl_available():
            pytest.skip('no GL context can be created in this process')
        version = RR.gl_renderer()['gl_version'].lower()
        assert 'compatibility' not in version, version


class TestBaselineDefault:
    def test_falls_back_to_the_reference_images_submodule(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_GLTF_BASELINE', raising=False)
        root = R.default_baseline_root().replace(os.sep, '/')
        assert root.endswith('/tests/reference_images/gltf_baseline')


class TestEnvPrefixFor:
    def test_studio_and_studiobright_resolve_without_error(self):
        # exercised through _environment_for's None path; called directly here for the
        # keyword branches (result is a bundled prefix or None depending on assets).
        assert R._env_prefix_for(SceneSpec('X', environment='studio')) in (None,) or \
            isinstance(R._env_prefix_for(SceneSpec('X', environment='studio')), str)
        assert R._env_prefix_for(SceneSpec('X', environment='studiobright')) in (None,) or \
            isinstance(R._env_prefix_for(SceneSpec('X', environment='studiobright')), str)


class TestFetchHelpers:
    def test_cached_url_path_is_the_resolvers_own_key(self, monkeypatch,
                                                      tmp_path):
        monkeypatch.setattr(R.resolver, 'fetch_to_cache',
                            lambda url, cache: R.resolver.cached_path(url, cache))
        p = R._cached_url_path('https://x/model.glb', str(tmp_path))
        assert p == R.resolver.cached_path('https://x/model.glb', str(tmp_path))
        assert p.startswith(str(tmp_path)) and p.endswith('.glb')

    def test_dl_skips_an_existing_nonempty_file(self, tmp_path):
        dst = tmp_path / 'a.bin'
        dst.write_bytes(b'already here')
        R._dl('https://x/a.bin', str(dst))               # must not re-download
        assert dst.read_bytes() == b'already here'

    def test_dl_downloads_when_absent(self, monkeypatch, tmp_path):
        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'payload'
        asked = []

        def opened(url, **_named):
            asked.append(url)
            return _Resp()
        monkeypatch.setattr(R.resolver, 'open_url', opened)
        dst = tmp_path / 'sub' / 'a.bin'
        R._dl('https://x/a.bin', str(dst))
        assert dst.read_bytes() == b'payload'
        assert asked == ['https://x/a.bin']
        assert isinstance(asked[0], R.resolver.CheckedURL)


class TestResolveModelMirror:
    def test_mirror_downloads_external_buffers_and_images(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('Duck', False))
        def miss(_url, _cache):
            raise RuntimeError('no glb')
        monkeypatch.setattr(R, '_cached_url_path', miss)
        monkeypatch.setattr(R, '_MIRROR_DIR', str(tmp_path))
        fetched = []

        def fake_dl(url, dst):
            fetched.append(url)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if dst.endswith('.gltf'):
                doc = {'buffers': [{'uri': 'Duck.bin'}],
                       'images': [{'uri': 'tex.png'}, {'uri': 'data:x'}, {}]}
                with open(dst, 'w') as fh:
                    json.dump(doc, fh)
            else:
                with open(dst, 'wb') as fh:
                    fh.write(b'x')
        monkeypatch.setattr(R, '_dl', fake_dl)
        out = R.resolve_model(SceneSpec('Duck', source=None))
        assert out.endswith(os.path.join('Duck', 'Duck.gltf'))
        # the .bin and the non-data image were mirrored; the data: URI was not
        assert any(u.endswith('Duck.bin') for u in fetched)
        assert any(u.endswith('tex.png') for u in fetched)

    def test_mirror_failure_returns_none(self, monkeypatch, tmp_path, capsys):
        monkeypatch.setattr(R.gltf_demos, 'resolve_source',
                            lambda _spec, _parth=None: ('Duck', False))
        def miss(_url, _cache):
            raise RuntimeError('no glb')
        monkeypatch.setattr(R, '_cached_url_path', miss)
        monkeypatch.setattr(R, '_MIRROR_DIR', str(tmp_path))
        def boom(_url, _dst):
            raise RuntimeError('network down')
        monkeypatch.setattr(R, '_dl', boom)
        assert R.resolve_model(SceneSpec('Duck', source=None)) is None
        assert 'resolve FAILED' in capsys.readouterr().out


class TestTheCachedModelPath:
    """A model fetched for the regression run is found by the resolver's own
    cache key, and a cached one is not read to learn where it is."""

    def test_a_cache_hit_is_not_read(self, tmp_path):
        url = 'https://example.invalid/model.glb'
        path = resolver.cached_path(url, str(tmp_path))
        with open(path, 'wb') as handle:
            handle.write(b'\0' * (16 * 1024 * 1024))
        tracemalloc.start()
        try:
            found = R._cached_url_path(url, str(tmp_path))
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert found == path
        assert peak < 4 * 1024 * 1024, 'peak %d bytes' % (peak,)
