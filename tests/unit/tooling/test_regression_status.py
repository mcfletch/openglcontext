"""The page of every regression check on every graphics API, and the verdicts it is built from"""
import json
import os
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from OpenGLContext.bin import regression_status, x3d_regression
from OpenGLContext.testing import renderregression, statuspage, verdicts
from OpenGLContext.testing.verdicts import Verdict
from tests.helpers import script_suite


def picture(path, color=(200, 40, 40)):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new('RGB', (8, 6), color).save(path)
    return str(path)


def data_of(page):
    text = Path(page).read_text(encoding='utf-8')
    return json.loads(text.split('id="data">', 1)[1].split('</script>', 1)[0])


class TestTheVerdictsOfARun:
    def test_what_is_recorded_is_read_back(self, tmp_path):
        found = Verdict('Box', 'Geometry/Box', 'REGRESSED', '3.00% differ', 3.0, picture(tmp_path / 'Box.png'), device='a GPU')
        verdicts.record(str(tmp_path), found)
        assert verdicts.read(str(tmp_path)) == [found]

    def test_a_view_drawn_again_replaces_its_own_alone(self, tmp_path):
        for slug, verdict in (('a', 'ERROR'), ('b', 'MATCH'), ('a', 'MATCH')):
            verdicts.record(str(tmp_path), Verdict(slug, slug, verdict))
        assert [(each.slug, each.verdict) for each in verdicts.read(str(tmp_path))] == [('a', 'MATCH'), ('b', 'MATCH')]

    def test_the_directory_can_be_moved(self, tmp_path):
        verdicts.record(str(tmp_path / 'one'), Verdict('a', 'a', 'MATCH', result=picture(tmp_path / 'one' / 'a.png')))
        (tmp_path / 'one').rename(tmp_path / 'two')
        assert verdicts.read(str(tmp_path / 'two'))[0].result == str(tmp_path / 'two' / 'a.png')

    def test_a_word_that_is_no_verdict_is_refused(self, tmp_path):
        with pytest.raises(ValueError, match='FINE'):
            verdicts.record(str(tmp_path), Verdict('a', 'a', 'FINE'))

    def test_a_broken_file_is_passed_over(self, tmp_path):
        verdicts.record(str(tmp_path), Verdict('a', 'a', 'MATCH'))
        (tmp_path / 'verdicts' / 'b.json').write_text('{"slug"')
        assert [each.slug for each in verdicts.read(str(tmp_path))] == ['a']

    def test_a_directory_never_drawn_in_has_none(self, tmp_path):
        assert verdicts.read(str(tmp_path / 'none')) == []


class TestARegressionReportRecords:
    def report(self, out, baselines, *slugs):
        for slug in slugs:
            (out / (slug + '.json')).write_text(json.dumps({'slug': slug, 'gl_renderer': 'a GPU', 'git': 'abc'}))
        renderregression.build_report(str(out), str(baselines), str(out / 'report.html'), 1.0, 10, 'A run',
                                      describe=lambda meta: meta.get('slug', ''))

    def test_each_view_it_judges(self, tmp_path):
        out, baselines = tmp_path / 'out', tmp_path / 'baselines'
        for slug, color in (('same', (200, 40, 40)), ('other', (0, 0, 255))):
            picture(out / (slug + '.png'))
            picture(baselines / (slug + '.png'), color)
        picture(out / 'new.png')
        self.report(out, baselines, 'same', 'other', 'new')
        found = {each.slug: each for each in verdicts.read(str(out))}
        assert {slug: each.verdict for slug, each in found.items()} == {
            'same': 'MATCH', 'other': 'REGRESSED', 'new': 'UNBASELINED'}
        assert found['other'].percent == 100
        assert os.path.exists(found['other'].difference)
        assert (found['same'].device, found['same'].git) == ('a GPU', 'abc')


class TestTheScriptSuiteRecords:
    @pytest.mark.parametrize('status, reference, verdict', [
        ('pass', True, 'MATCH'), ('pass', False, 'UNBASELINED'), ('visual_diff', True, 'REGRESSED'),
        ('visual_diff_expected', True, 'WAIVED'), ('fail', True, 'ERROR')])
    def test_a_script_s_result_as_a_verdict(self, status, reference, verdict):
        result = script_suite.VisualTestResult(
            script_name='box.py', status=status, returncode=1, duration=0.0, stdout='', stderr='first\nRuntimeError: no shader',
            reference_image='box.png' if reference else None)
        found, words = script_suite.verdict_of(result)
        assert found == verdict
        assert words == ('RuntimeError: no shader' if verdict == 'ERROR' else words)

    def test_beside_the_frames_of_its_run(self, monkeypatch, tmp_path):
        monkeypatch.setattr(script_suite, 'RESULT_IMAGES_DIR', tmp_path)
        monkeypatch.setattr(script_suite, '_drawn_by', lambda api: ('a GPU', 'abc'))
        script_suite.record_script(script_suite.TESTS_DIR / 'box.py', 'SKIPPED', 'desktop OpenGL only')
        (found,) = verdicts.read(str(tmp_path))
        assert (found.slug, found.name, found.verdict, found.detail, found.device) == (
            'box', 'box.py', 'SKIPPED', 'desktop OpenGL only', 'a GPU')


class TestThePage:
    def fill(self, root):
        for api, verdict in (('gl', 'MATCH'), ('vulkan', 'REGRESSED')):
            directory = statuspage.run_directory(root, 'gltf', api)
            verdicts.record(directory, Verdict(
                'Duck#1', 'Duck </script>', verdict, result=picture(Path(directory) / 'Duck#1.png'),
                upstream=picture(Path(directory) / 'up.png'), git='abc', drawn_at='2026-12-28T10:00:00'))
        return root

    def test_a_view_is_one_row_with_its_render_on_each_api(self, tmp_path):
        page = tmp_path / 'index.html'
        statuspage.write_page(self.fill(str(tmp_path)), str(page), 'def')
        checks = {check['key']: check for check in data_of(page)['checks']}
        assert list(checks) == list(statuspage.CHECKS)
        (row,) = checks['gltf']['views']
        assert row['name'] == 'Duck </script>'
        assert {api: cell['verdict'] for api, cell in row['cells'].items()} == {'gl': 'MATCH', 'vulkan': 'REGRESSED'}
        assert row['cells']['vulkan']['result'] == 'gltf-vulkan/Duck%231.png'
        assert row['upstream'] == 'gltf-gl/up.png'

    def test_a_check_not_drawn_on_an_api_has_no_run(self, tmp_path):
        page = tmp_path / 'index.html'
        statuspage.write_page(self.fill(str(tmp_path)), str(page))
        gltf = data_of(page)['checks'][0]
        assert set(gltf['runs']) == {'gl', 'vulkan'}
        assert gltf['apis'] == ['gl', 'gles', 'webgpu', 'vulkan', 'rays']

    def test_the_runs_say_the_revision_that_drew_them(self, tmp_path):
        page = tmp_path / 'index.html'
        statuspage.write_page(self.fill(str(tmp_path)), str(page), 'def')
        data = data_of(page)
        assert (data['revision'], data['checks'][0]['runs']['gl']['revisions']) == ('def', ['abc'])


class TestTheCommand:
    def test_the_page_is_written_from_what_is_drawn_and_a_regression_fails(self, tmp_path, capsys):
        directory = statuspage.run_directory(str(tmp_path), 'samples', 'vulkan')
        verdicts.record(directory, Verdict('Box', 'Box', 'REGRESSED'))
        assert regression_status.main(['--root', str(tmp_path)]) == 1
        assert (tmp_path / 'index.html').exists()
        assert '1 regressed' in capsys.readouterr().out
        verdicts.record(directory, Verdict('Box', 'Box', 'MATCH'))
        assert regression_status.main(['--root', str(tmp_path)]) == 0

    def test_nothing_drawn_fails(self, tmp_path):
        assert regression_status.main(['--root', str(tmp_path)]) == 1

    def test_run_draws_the_checks_and_apis_asked_for(self, monkeypatch, tmp_path):
        ran = []

        def run(command, **options):
            ran.append((command, options['env'].get('OPENGLCONTEXT_API')))
            directory = command[command.index('--script-results' if 'pytest' in command else '--out-dir') + 1]
            verdicts.record(directory, Verdict('a', 'a', 'MATCH'))

        monkeypatch.setattr(subprocess, 'run', run)
        args = ['--root', str(tmp_path), '--run', '--check', 'scripts', '--check', 'samples', '--api', 'vulkan', '--only', 'Box']
        assert regression_status.main(args) == 0
        (samples, _), (scripts, api) = ran
        assert '--samples' in samples and samples[samples.index('--api') + 1] == 'vulkan'
        assert api == 'vulkan' and scripts[scripts.index('-k') + 1] == 'Box'

    def test_the_check_s_command_is_told_where_the_baselines_are(self, monkeypatch, tmp_path):
        monkeypatch.setenv('OPENGLCONTEXT_GLTF_BASELINE', '/elsewhere')
        told = []
        monkeypatch.setattr(subprocess, 'run', lambda command, **options: told.append(options['env']))
        regression_status.draw(str(tmp_path), 'gltf', 'gl')
        assert told[0]['OPENGLCONTEXT_GLTF_BASELINE'] == '/elsewhere'

    def test_the_scripts_are_ray_traced_on_vulkan(self, monkeypatch, tmp_path):
        ran = []
        monkeypatch.setattr(subprocess, 'run', lambda command, **options: ran.append((command, options['env'])))
        regression_status.draw(str(tmp_path), 'scripts', 'rays')
        assert '--script-rays' in ran[0][0] and ran[0][1]['OPENGLCONTEXT_API'] == 'vulkan'

    def test_a_run_that_left_no_verdict_fails_and_names_its_log(self, monkeypatch, tmp_path, capsys):
        verdicts.record(statuspage.run_directory(str(tmp_path), 'gltf', 'gl'), Verdict('a', 'a', 'MATCH'))
        monkeypatch.setattr(subprocess, 'run', lambda command, **options: None)
        assert regression_status.main(['--root', str(tmp_path), '--run', '--check', 'gltf', '--api', 'rays']) == 1
        assert os.path.join('gltf-rays', 'run.log') in capsys.readouterr().out

    @pytest.mark.parametrize('check, api', [
        (check, api) for check in ('gltf', 'samples', 'x3d') for api in statuspage.APIS])
    def test_each_check_s_command_takes_the_options_it_is_given(self, check, api, tmp_path):
        """Each command line parses: `--help` last prints the command's help in place of drawing"""
        command = regression_status.command_for(check, api, str(tmp_path), ['Box'], 2)
        done = subprocess.run([*command, '--help'], capture_output=True, text=True, timeout=120, check=False)
        assert done.returncode == 0, done.stderr


class TestX3DOnEachAPI:
    def test_the_apis_without_baselines_of_their_own_use_desktop_gls(self):
        assert [x3d_regression.baseline_root_for('/b', api) for api in x3d_regression.APIS] == [
            '/b', '/b', '/b', os.path.join('/b', 'vulkan')]

    def test_the_ray_traced_view_is_vulkan_with_rays_and_baselines_of_its_own(self):
        assert x3d_regression.baseline_root_for('/b', x3d_regression.RAYS) == os.path.join('/b', 'vulkan_rays')
        env = x3d_regression._render_environment('/o/a.png', 5, api=x3d_regression.RAYS)
        assert env['OPENGLCONTEXT_API'] == env['OPENGLCONTEXT_BACKEND'] == 'vulkan'
        assert env['OPENGLCONTEXT_GI'] == 'rays'
        assert (env['OPENGLCONTEXT_AUTO_EXIT_FRAMES'], env['OPENGLCONTEXT_AUTO_EXIT_SETTLE']) == ('5', '600')

    @pytest.mark.parametrize('api', ['gles', 'webgpu'])
    def test_desktop_gls_baselines_are_not_written_from_another_api(self, api, tmp_path, capsys):
        with pytest.raises(SystemExit):
            x3d_regression.main(['--samples', '--api', api, '--out-dir', str(tmp_path), '--bless'])
        assert '--api gl' in capsys.readouterr().err
