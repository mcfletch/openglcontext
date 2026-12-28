"""The glTF research scenes in the roster, and the ray-traced view of them.

The scenes are members of the ``openglcontext/gltf-research-scenes`` content
pack (``OpenGLContext/packs.json``), with the reference picture each was
published with beside it.  None of these tests fetches the pack: the runner's
calls into ``viewer.source`` are replaced where a test needs a file.
"""
import argparse
import json
import os
import types

import numpy as np
import pytest
from PIL import Image

from OpenGLContext.bin import gltf_regression as R
from OpenGLContext.loaders import gltf_demos
from OpenGLContext.loaders.hdr import load_hdr
from OpenGLContext.loaders.gltf_demos import SceneSpec
from OpenGLContext.testing import renderregression as RR
from OpenGLContext.viewer import source as viewer_source

PACK = gltf_demos.RESEARCH_PACK


def _research():
    return [spec for spec in gltf_demos.iter_scenes() if spec.pack == PACK]


def _png(path, colour=(10, 20, 30)):
    Image.new('RGB', (8, 6), colour).save(path)


class TestTheRoster:
    def test_the_scenes_that_draw_correctly_are_in_it(self):
        names = {spec.name for spec in _research()}
        assert {'ResearchCornellBox', 'ResearchBathroom', 'ResearchLivingRoom2',
                'ResearchClassroom2', 'ResearchVeachMis'} <= names
        assert len(names) == 25

    def test_each_names_a_scene_of_the_pack_and_its_published_picture(self):
        for spec in _research():
            assert spec.source.startswith(gltf_demos.RESEARCH_ROOT + '/'), spec.name
            assert spec.source.endswith('.glb'), spec.name
            assert spec.reference.endswith('.png'), spec.name
            assert spec.reference_label, spec.name

    def test_the_extended_document_is_the_one_drawn(self):
        spec = gltf_demos.scene_for('ResearchLivingRoom2')
        assert spec.source == gltf_demos.RESEARCH_ROOT + '/living-room-2/gltf/living_room_2_extended.glb'
        assert spec.reference == gltf_demos.RESEARCH_ROOT + '/living-room-2/gltf/living-room-2.png'

    def test_a_scene_published_as_one_document_names_it(self):
        spec = gltf_demos.scene_for('ResearchClassroom2')
        assert spec.source == gltf_demos.RESEARCH_ROOT + '/classroom2/gltf/classroom2.glb'

    def test_a_scene_with_its_own_environment_is_lit_by_it(self):
        spec = gltf_demos.scene_for('ResearchHouse')
        assert spec.environment == gltf_demos.RESEARCH_ROOT + '/house/gltf/house_environment.hdr'
        assert spec.capture_background == 'cube'

    def test_each_is_captured_with_its_shadows_as_its_path_traced_picture_was(self):
        for spec in _research():
            assert spec.shadows, spec.name

    def test_each_is_lit_by_its_own_light_and_no_rig_of_the_viewers(self):
        for spec in _research():
            assert spec.lights == 'off', spec.name

    def test_each_lit_by_a_panorama_has_its_sun_as_a_light(self):
        for spec in _research():
            assert spec.sun_light == (spec.environment or '').endswith('.hdr'), spec.name

    def test_each_is_shot_from_its_own_camera_with_no_khronos_picture(self):
        for spec in _research():
            assert spec.cameras == (0,) and spec.upstream is False, spec.name

    def test_each_is_drawn_in_the_ray_traced_view(self):
        assert all(spec.rays for spec in _research())
        assert not gltf_demos.scene_for('Duck').rays

    def test_each_is_lit_on_desktop_gl_by_a_probe_grid_over_the_scene(self):
        assert all(spec.probe_grid for spec in _research())
        assert not gltf_demos.scene_for('Duck').probe_grid

    def test_each_is_drawn_with_screen_space_reflections_and_ambient_occlusion(self):
        for spec in _research():
            assert spec.screen_reflections and spec.ambient_occlusion == 'screen', spec.name
        duck = gltf_demos.scene_for('Duck')
        assert not duck.screen_reflections and duck.ambient_occlusion == ''

    def test_the_two_scenes_with_restricted_terms_are_not_in_it(self):
        names = {spec.name for spec in gltf_demos.iter_scenes()}
        assert 'ResearchSssDragon' not in names and 'ResearchTransparentMachines' not in names

    def test_a_pack_scene_resolves_to_the_member_for_the_caller_to_open(self):
        spec = gltf_demos.scene_for('ResearchCornellBox')
        source, is_local = gltf_demos.resolve_source(spec)
        assert is_local is False
        assert source == PACK + '#' + spec.source


class TestTheReferenceLighting:
    """Each scene is lit and tone mapped as the picture it is compared with was."""

    def test_a_scene_lit_only_by_its_own_lights_is_drawn_in_a_black_world(self):
        spec = gltf_demos.scene_for('ResearchBathroom2')
        assert spec.environment is None
        assert spec.capture_background == 'none'

    def test_a_flat_coloured_sky_is_lit_by_that_colour_and_casts_no_sun(self):
        spec = gltf_demos.scene_for('ResearchSpaceship')
        assert spec.environment == 'uniform:0.3,0.3,0.3'
        assert not spec.sun_light
        source, strength = R._environment_for(spec)
        assert strength == '1.0'
        assert np.allclose(load_hdr(source), 0.3, atol=0.002)

    def test_a_shared_environment_is_the_common_file_at_the_references_strength(self):
        bmw, living = gltf_demos.scene_for('ResearchBmwM6'), gltf_demos.scene_for('ResearchLivingRoom')
        assert bmw.environment == gltf_demos.RESEARCH_ROOT + '/common/sunflowers_environment.hdr'
        assert bmw.capture_background == 'cube'
        assert bmw.environment_intensity == 1.0
        assert living.environment_intensity == pytest.approx(13.004234)

    def test_each_is_tone_mapped_with_the_references_curve_and_exposure(self):
        for spec in _research():
            assert spec.tone_mapping == 'khr_pbr_neutral', spec.name
        assert gltf_demos.scene_for('ResearchPontiacGto').exposure == 1.25
        assert gltf_demos.scene_for('ResearchCrown').exposure == 1.0

    def test_the_lighting_is_the_one_the_scenes_conversion_file_records(self):
        yaml = pytest.importorskip('yaml')
        for spec in _research():
            member = spec.source.rsplit('/', 1)[0] + '/conversion.yaml'
            path = viewer_source.installed_member(spec.in_pack(member))
            if path is None:
                pytest.skip('the research pack is not installed')
            with open(path, encoding='utf-8') as handle:
                render = yaml.safe_load(handle)['reference_render']
            named = render.get('environment_map')
            if named and named.endswith('.hdr'):
                assert spec.environment is not None and spec.environment.endswith('/' + named), spec.name
                assert spec.environment_intensity == pytest.approx(float(render['environment_strength'])), spec.name
            elif named and named.startswith('uniform color'):
                colour = yaml.safe_load(named[len('uniform color'):])
                assert spec.environment == 'uniform:' + ','.join(str(channel) for channel in colour), spec.name
                assert spec.capture_background == 'cube', spec.name
            else:
                assert spec.environment is None and spec.capture_background == 'none', spec.name
            assert spec.exposure == pytest.approx(float(render['exposure_multiplier'])), spec.name

    def test_the_runner_draws_with_the_scenes_tone_curve_and_exposure(self, monkeypatch):
        recorded = {}

        def fake_run(cmd, **kw):
            recorded['env'], recorded['cmd'] = kw.get('env'), cmd
            return types.SimpleNamespace(stdout='', returncode=0, stderr='')
        monkeypatch.setattr(R.subprocess, 'run', fake_run)
        monkeypatch.setattr(R.os.path, 'exists', lambda _p: True)
        R.render_view(SceneSpec('Duck', tone_mapping='khr_pbr_neutral', exposure=1.25), None, 'm.glb', 'o.png',
                      (80, 60), 8, 0.5, 'vulkan', 'vulkan')
        assert recorded['env']['OPENGLCONTEXT_TONE_MAPPING'] == 'khr_pbr_neutral'
        at = recorded['cmd'].index('--exposure')
        assert recorded['cmd'][at + 1] == '1.25'
        assert 'OPENGLCONTEXT_EXPOSURE' not in recorded['env']

    def test_a_scene_that_names_neither_keeps_the_runners_own(self, monkeypatch):
        recorded = {}

        def fake_run(cmd, **kw):
            recorded['env'], recorded['cmd'] = kw.get('env'), cmd
            return types.SimpleNamespace(stdout='', returncode=0, stderr='')
        monkeypatch.setattr(R.subprocess, 'run', fake_run)
        monkeypatch.setattr(R.os.path, 'exists', lambda _p: True)
        R.render_view(SceneSpec('Duck'), None, 'm.glb', 'o.png', (80, 60), 8, 0.5, 'vulkan', 'vulkan')
        assert 'OPENGLCONTEXT_TONE_MAPPING' not in recorded['env']
        assert '--exposure' not in recorded['cmd']
        assert '--lights' not in recorded['cmd'] and '--sun-light' not in recorded['cmd']

    def test_the_runner_passes_the_scenes_lights_and_sun(self, monkeypatch):
        recorded = {}

        def fake_run(cmd, **kw):
            recorded['cmd'] = cmd
            return types.SimpleNamespace(stdout='', returncode=0, stderr='')
        monkeypatch.setattr(R.subprocess, 'run', fake_run)
        monkeypatch.setattr(R.os.path, 'exists', lambda _p: True)
        R.render_view(SceneSpec('Duck', lights='off', sun_light=True), None, 'm.glb', 'o.png', (80, 60), 8, 0.5, 'vulkan', 'vulkan')
        at = recorded['cmd'].index('--lights')
        assert recorded['cmd'][at + 1] == 'off'
        assert '--sun-light' in recorded['cmd']

    def test_the_runner_names_the_scenes_mirrors(self, monkeypatch):
        recorded = {}

        def fake_run(cmd, **kw):
            recorded['cmd'] = cmd
            return types.SimpleNamespace(stdout='', returncode=0, stderr='')
        monkeypatch.setattr(R.subprocess, 'run', fake_run)
        monkeypatch.setattr(R.os.path, 'exists', lambda _p: True)
        R.render_view(SceneSpec('Duck', mirrors=('Mirror', 'Glass')), None, 'm.glb', 'o.png', (80, 60), 8, 0.5, 'gl', 'gl')
        cmd = recorded['cmd']
        assert [cmd[at + 1] for at, word in enumerate(cmd) if word == '--mirror'] == ['Mirror', 'Glass']

    @pytest.mark.parametrize('rays', [False, True])
    def test_the_screen_space_effects_are_for_the_raster_view(self, monkeypatch, rays):
        """The traced view traces its own reflections and occlusion."""
        recorded = {}

        def fake_run(cmd, **kw):
            recorded['cmd'] = cmd
            return types.SimpleNamespace(stdout='', returncode=0, stderr='')
        monkeypatch.setattr(R.subprocess, 'run', fake_run)
        monkeypatch.setattr(R.os.path, 'exists', lambda _p: True)
        spec = SceneSpec('Duck', screen_reflections=True, ambient_occlusion='screen')
        R.render_view(spec, None, 'm.glb', 'o.png', (80, 60), 8, 0.5, 'vulkan', 'vulkan', rays=rays)
        cmd = recorded['cmd']
        assert ('--screen-reflections' in cmd) is not rays
        assert ('--ambient-occlusion' in cmd) is not rays
        if not rays:
            assert cmd[cmd.index('--ambient-occlusion') + 1] == 'screen'

    def test_an_environment_of_the_pack_is_lit_at_the_scenes_strength(self, monkeypatch):
        monkeypatch.setattr(viewer_source, 'open_pack', lambda key: '/store/' + key.split('#')[1])
        spec = SceneSpec('X', pack=PACK, background='cube', environment='e.hdr', environment_intensity=8.0)
        assert R._environment_for(spec) == ('/store/e.hdr', '8.0')


class TestTheRunnerOpensThePack:
    def test_the_model_is_the_pack_member_opened_through_the_viewer(self, monkeypatch, tmp_path):
        opened = []

        def open_pack(key):
            opened.append(key)
            return str(tmp_path / 'scene.glb')
        monkeypatch.setattr(R.viewer_source, 'open_pack', open_pack)
        spec = gltf_demos.scene_for('ResearchCornellBox')
        assert R.resolve_model(spec) == str(tmp_path / 'scene.glb')
        assert R.resolve_model_url(spec) == (str(tmp_path / 'scene.glb'), False)
        assert opened == [PACK + '#' + spec.source] * 2

    def test_a_pack_that_cannot_be_had_is_an_unavailable_model(self, monkeypatch, capsys):
        def unreachable(_key):
            raise OSError('no route to host')
        monkeypatch.setattr(R.viewer_source, 'open_pack', unreachable)
        spec = gltf_demos.scene_for('ResearchCornellBox')
        assert R.resolve_model(spec) is None
        assert R.resolve_model_url(spec) == (None, False)
        assert 'no route to host' in capsys.readouterr().out

    def test_an_environment_in_the_pack_is_the_installed_file(self, monkeypatch, tmp_path):
        monkeypatch.setattr(R.viewer_source, 'open_pack', lambda key: '/packs/' + key.split('#')[1])
        spec = gltf_demos.scene_for('ResearchHouse')
        assert R._environment_for(spec) == ('/packs/' + spec.environment, '1.0')

    def test_the_upstream_picture_is_the_one_published_with_the_scene(self, monkeypatch):
        asked = []

        def installed(key):
            asked.append(key)
            return '/packs/reference.png'
        monkeypatch.setattr(R.viewer_source, 'installed_member', installed)
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot',
                            lambda _scene: pytest.fail('a research scene has no Khronos picture'))
        spec = gltf_demos.scene_for('ResearchCornellBox')
        meta = {'scene': spec.name}
        assert R.upstream_for(meta, spec.slug(0)) == '/packs/reference.png'
        assert asked == [PACK + '#' + spec.reference]
        assert R.upstream_label_for(meta) == spec.reference_label

    def test_a_khronos_sample_keeps_the_khronos_picture(self, monkeypatch):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot', lambda scene: '/k/%s.png' % scene)
        assert R.upstream_for({'scene': 'Duck'}, 'Duck') == '/k/Duck.png'
        assert R.upstream_label_for({'scene': 'Duck'}) == 'Khronos'

    def test_a_scene_with_no_published_picture_has_none(self, monkeypatch):
        monkeypatch.setattr(R.gltf, 'cache_reference_screenshot',
                            lambda _scene: pytest.fail('Parthenon has no Khronos picture'))
        assert R.upstream_for({'scene': 'Parthenon'}, 'Parthenon__cam00') is None


class TestTheRayTracedView:
    def _patch(self, monkeypatch, recorder):
        def fake_run(cmd, **kw):
            recorder['env'] = kw.get('env')
            return types.SimpleNamespace(stdout='', returncode=0, stderr='')
        monkeypatch.setattr(R.subprocess, 'run', fake_run)
        monkeypatch.setattr(R.os.path, 'exists', lambda _p: True)

    def test_it_is_drawn_on_vulkan_with_every_traced_option(self, monkeypatch):
        rec = {}
        self._patch(monkeypatch, rec)
        R.render_view(SceneSpec('Duck'), None, 'm.glb', 'o.png', (80, 60), 8, 0.5,
                      'vulkan', 'vulkan', rays=True)
        for name, value in (('SHADOW_METHOD', 'rays'), ('REFLECTIONS', 'rays'), ('GI', 'rays'), ('EMISSIVE_LIGHTS', '1')):
            assert rec['env']['OPENGLCONTEXT_%s' % name] == value, name
        assert rec['env']['OPENGLCONTEXT_API'] == 'vulkan'

    def test_it_is_drawn_a_counted_number_of_frames_and_never_waits_on_the_clock(self, monkeypatch):
        """The traced view chooses its rays by frame number, so a picture taken after a time rather than a count of frames is
        a different picture on a busier machine."""
        rec = {}

        def fake_run(cmd, **kw):
            rec['cmd'] = cmd
            return types.SimpleNamespace(stdout='', returncode=0, stderr='')
        monkeypatch.setattr(R.subprocess, 'run', fake_run)
        monkeypatch.setattr(R.os.path, 'exists', lambda _p: True)
        R.render_view(SceneSpec('Duck'), None, 'm.glb', 'o.png', (80, 60), 8, 0.5, 'vulkan', 'vulkan', rays=True)
        cmd = rec['cmd']
        assert cmd[cmd.index('--frames') + 1] == str(R.RAY_FRAMES)
        assert float(cmd[cmd.index('--capture-delay') + 1]) == 0.0

    def test_a_raster_view_traces_nothing_whatever_the_shell_says(self, monkeypatch):
        rec = {}
        self._patch(monkeypatch, rec)
        monkeypatch.setenv('OPENGLCONTEXT_GI', 'rays')
        R.render_view(SceneSpec('Duck'), None, 'm.glb', 'o.png', (80, 60), 8, 0.5, 'vulkan', 'vulkan')
        assert rec['env'].get('OPENGLCONTEXT_GI') != 'rays'

    def test_its_baselines_are_a_folder_of_their_own(self):
        assert R.baseline_root_for('/b', 'vulkan', rays=True) == os.path.join('/b', 'vulkan_rays')
        assert R.baseline_root_for('/b', 'vulkan') == os.path.join('/b', 'vulkan')
        assert R.baseline_root_for('/b', None) == '/b'

    def test_the_command_takes_it_and_draws_it_on_vulkan(self):
        args = R.build_parser().parse_args(['--rays'])
        assert args.rays is True
        assert R.api_of(args) == 'vulkan'
        assert R.api_of(R.build_parser().parse_args([])) is None

    def test_the_command_refuses_it_on_desktop_gl(self, capsys):
        with pytest.raises(SystemExit):
            R.main(['--rays', '--api', 'gl', '--report-only'])
        assert '--rays' in capsys.readouterr().err

    def test_it_draws_every_scene(self, monkeypatch, tmp_path):
        asked = []
        monkeypatch.setattr(R, 'render_scenes', lambda scenes, *rest: asked.extend(scenes) or [])
        monkeypatch.setattr(RR, 'provenance', lambda renderer: {'git': '', 'rendered_at': '', 'vulkan_device': ''})
        arguments = ['--rays', '--out-dir', str(tmp_path), '--report', str(tmp_path / 'r.html')]
        R.run(R.build_parser().parse_args(arguments))
        assert {spec.name for spec in asked} == {spec.name for spec in gltf_demos.iter_scenes()}

    def test_the_record_says_the_view_was_traced(self):
        args = argparse.Namespace(frames=8, delay=0.5, size=(900, 640), api='vulkan', rays=True)
        meta = R._view_metadata(SceneSpec('Duck'), None, 'm.glb', args, {})
        assert meta['rays'] is True and meta['api'] == 'vulkan'
        args.rays = False
        assert R._view_metadata(SceneSpec('Duck'), None, 'm.glb', args, {})['rays'] is False

    def test_blessing_it_takes_only_the_traced_renders(self, tmp_path):
        out = tmp_path / 'out'
        out.mkdir()
        for slug, rays in (('Traced', True), ('Raster', False)):
            _png(str(out / (slug + '.png')))
            (out / (slug + '.json')).write_text(json.dumps(
                {'scene': slug, 'api': 'vulkan', 'rays': rays}))
        assert R.bless(str(out), str(tmp_path / 'base'), [], 'vulkan', rays=True) == 0
        assert os.listdir(tmp_path / 'base' / 'vulkan_rays') and \
            sorted(os.listdir(tmp_path / 'base' / 'vulkan_rays')) == ['Traced.json', 'Traced.png']
        assert R.bless(str(out), str(tmp_path / 'base'), [], 'vulkan') == 0
        assert sorted(os.listdir(tmp_path / 'base' / 'vulkan')) == ['Raster.json', 'Raster.png']

    def test_the_bless_line_names_the_view(self):
        assert R.bless_command('vulkan', rays=True)({'scene': 'X'}, 'X') == \
            'oglc-gltf-regression --rays --bless X'


def test_the_ray_traced_view_is_drawn_for_a_still():
    """Every pixel traces its bounce rays, and enough of them that none of the irradiance cache's cells or one ray's grain shows."""
    from OpenGLContext import renderoptions

    assert float(R.RAY_OPTIONS[renderoptions.OPTIONS['gi.far'].variable]) == 0.0
    assert float(R.RAY_OPTIONS[renderoptions.OPTIONS['gi.rays'].variable]) == 16.0
