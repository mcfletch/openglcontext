"""Non-GL logic of the oglc-gltf-demo browser: catalogue preparation, model
selection, the async load handoff and main() dispatch. The scenegraph build, the
reference-thumbnail upload and the overlays need a live GL context and are covered
by the demo render tests, not here."""
import argparse
import os
import types

import pytest

from OpenGLContext.testing.gl_env import import_unconfigured

# The demo settles the renderer as it is imported, being a program; this reads
# its logic rather than running it, so the settling is put back.
D = import_unconfigured('OpenGLContext.bin.gltf_demo')


def _inst():
    return D.TestContext.__new__(D.TestContext)


def _catalog(*names):
    return [{'name': n, 'display': n, 'screenshot_url': None} for n in names]


class TestDefaultEnvPrefix:
    def test_env_override_wins(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_ENV_CUBEMAP', '/custom/env_')
        assert D.default_env_prefix() == '/custom/env_'

    def test_bundled_prefix_used_without_an_override(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_ENV_CUBEMAP', raising=False)
        prefix = D.default_env_prefix()
        assert prefix is not None and os.path.exists(prefix + 'UP.jpg')


class TestPrepareSource:
    def test_starts_at_the_named_model_from_the_env(self, monkeypatch):
        monkeypatch.setattr(D.gltf, 'fetch_sample_catalog',
                            lambda: _catalog('Duck', 'Helmet', 'Lantern'))
        monkeypatch.setenv('MODEL', 'Lantern')
        inst = _inst()
        inst.prepareSource()
        assert inst.index == 2 and inst.source is None

    def test_numeric_env_indexes_the_catalogue(self, monkeypatch):
        monkeypatch.setattr(D.gltf, 'fetch_sample_catalog',
                            lambda: _catalog('A', 'B', 'C'))
        monkeypatch.setenv('MODEL', '5')                   # wraps modulo len
        inst = _inst()
        inst.prepareSource()
        assert inst.index == 5 % 3

    def test_unknown_name_starts_at_zero(self, monkeypatch):
        monkeypatch.setattr(D.gltf, 'fetch_sample_catalog',
                            lambda: _catalog('A', 'B'))
        monkeypatch.setenv('MODEL', 'Nope')
        inst = _inst()
        inst.prepareSource()
        assert inst.index == 0

    def test_falls_back_to_the_builtin_list_when_the_catalogue_is_unreachable(
            self, monkeypatch, capsys):
        def boom():
            raise RuntimeError('offline')
        monkeypatch.setattr(D.gltf, 'fetch_sample_catalog', boom)
        monkeypatch.delenv('MODEL', raising=False)
        inst = _inst()
        inst.prepareSource()
        assert len(inst.catalog) == len(D.gltf.SAMPLE_MODELS)
        assert 'Could not fetch' in capsys.readouterr().out


class TestLoadScene:
    def test_successful_load_sets_the_label(self, monkeypatch):
        inst = _inst()
        inst.sceneLoader = types.SimpleNamespace(
            load_now=lambda url, format: types.SimpleNamespace(result='SCENE:%s' % url))
        inst.catalog = _catalog('Duck')
        inst.index = 0
        scene = inst.loadScene()
        assert scene == 'SCENE:%s' % D.gltf.sample_model_url('Duck')
        assert inst._ref_current == 'Duck' and inst.overlayError is False

    def test_failed_load_flags_the_overlay(self, monkeypatch):
        def boom(_url, format):
            raise RuntimeError('decode error line one\nline two')
        inst = _inst()
        inst.sceneLoader = types.SimpleNamespace(load_now=boom)
        inst.catalog = _catalog('Broken')
        inst.index = 0
        assert inst.loadScene() is None
        assert inst.overlayError is True and 'FAILED' in inst._label


class TestRequestCurrentModel:
    def test_kicks_off_a_background_load_of_the_indexed_model(self):
        inst = _inst()
        inst.catalog = _catalog('Duck', 'Helmet')
        inst.index = 1
        recorded = {}
        inst.requestSource = lambda source, label: recorded.update(
            source=source, label=label)
        inst._request_current_model()
        assert inst._pending_name == 'Helmet'
        assert recorded['source'] == D.gltf.sample_model_url('Helmet')
        assert 'Helmet' in recorded['label']
        assert inst.adapter.name == 'gltf'

    def test_request_initial_scene_pulls_the_current_model(self):
        inst = _inst()
        called = {}
        inst._request_current_model = lambda: called.setdefault('ran', True)
        inst.requestInitialScene()
        assert called['ran'] is True


class TestNavigation:
    def test_next_model_advances_and_wraps(self):
        inst = _inst()
        inst.catalog = _catalog('A', 'B', 'C')
        inst.index = 2
        requested = {}
        inst._request_current_model = lambda: requested.setdefault('i', inst.index)
        inst._next_model()
        assert inst.index == 0                              # wrapped past the end

    def test_prev_model_wraps_backwards(self):
        inst = _inst()
        inst.catalog = _catalog('A', 'B', 'C')
        inst.index = 0
        inst._request_current_model = lambda: None
        inst._prev_model()
        assert inst.index == 2


class TestApplyLoadedAndFailed:
    def test_apply_loaded_builds_the_scene_and_marks_it_ready(self):
        inst = _inst()
        inst._pending_name = 'Duck'
        inst._pending_label = '[1/1] Duck'
        built = {}
        inst.buildScenegraph = lambda scene: built.setdefault('scene', scene)
        inst.onSceneReady = lambda: built.setdefault('ready', True)
        inst.applyLoadedScene('SCENE')
        assert inst._ref_current == 'Duck' and inst.overlayError is False
        assert built == {'scene': 'SCENE', 'ready': True}

    def test_apply_failed_sets_a_red_overlay(self, capsys):
        inst = _inst()
        inst._pending_name = 'Broken'
        inst._pending_label = '[2/9] Broken'
        inst.applyFailedLoad(RuntimeError('kaboom\ndetail'))
        assert inst.overlayError is True
        assert 'FAILED: kaboom' in inst.overlayText
        capsys.readouterr()

    def test_on_scene_ready_marks_loaded_and_applies_the_profile(self):
        inst = _inst()
        applied = {}
        inst._apply_physics_profile = lambda: applied.setdefault('ran', True)
        inst.onSceneReady()
        assert inst.sceneLoaded is True and applied['ran'] is True


class TestApplyPhysicsProfile:
    """Each case loads a model whose profile asks for physics, so a guard that
    let the call through would switch it on."""

    def _inst(self, sg, capture):
        inst = _inst()
        inst.sg = sg
        inst.options = argparse.Namespace(capture=capture)
        inst._ref_current = 'VirtualCity'                   # profile: physics + fly
        inst.physicsWalking = True
        inst.physicsPlatform = platform = types.SimpleNamespace(
            set_fly=lambda _value: None)
        inst.switched = []
        inst.enablePhysics = lambda on: inst.switched.append(on) or True
        return inst, platform

    def test_a_physics_model_switches_physics_on(self):
        inst, _platform = self._inst(object(), None)
        inst._apply_physics_profile()
        assert inst.switched == [True]

    def test_no_scenegraph_yet_is_a_noop(self):
        inst, platform = self._inst(None, None)
        inst._apply_physics_profile()
        assert inst.switched == []
        assert inst.physicsPlatform is platform

    def test_capture_run_skips_physics(self):
        inst, platform = self._inst(object(), 'shot.png')
        inst._apply_physics_profile()
        assert inst.switched == []
        assert inst.physicsPlatform is platform


class TestResolveBackgroundCube:
    def test_cube_profile_selects_the_env_skybox(self, monkeypatch):
        monkeypatch.setattr(D, 'profile_for',
                            lambda _name: D.ModelProfile(background='cube'))
        cfg = D.demo_config([])
        assert D.resolve_background(cfg, 'Whatever') == 'cube'


class TestSelfLitModels:
    """A model whose own lights are the whole of its lighting is drawn with no sky light and no shadows."""

    def test_directional_light_has_no_sky_light_and_no_shadows(self):
        cfg = D.demo_config([])
        assert D.resolve_lighting(cfg, 'DirectionalLight') == D.LightingChoice(ibl='off', shadows=False)

    def test_an_ordinary_model_keeps_what_the_run_chose(self):
        cfg = D.demo_config([])
        assert D.resolve_lighting(cfg, 'Duck') == D.LightingChoice(ibl=None, shadows=None)

    def test_a_named_shadow_choice_outranks_the_profile(self):
        cfg = D.demo_config(['--shadows'])
        assert D.resolve_lighting(cfg, 'DirectionalLight').shadows is None

    def test_a_named_environment_keeps_the_sky_light(self):
        cfg = D.demo_config(['--environment', 'studio'])
        assert D.resolve_lighting(cfg, 'DirectionalLight').ibl is None

    def test_browsing_on_to_another_model_puts_the_run_lighting_back(self, monkeypatch):
        inst = _inst()
        inst.options = D.demo_config([])
        inst._label = ''
        inst.contextDefinition = types.SimpleNamespace(ibl='full', shadows=True)
        monkeypatch.setattr(D.ViewerContext, 'buildScenegraph', lambda _self, scene: None)
        inst._ref_current = 'DirectionalLight'
        inst.buildScenegraph('SCENE')
        assert (inst.contextDefinition.ibl, inst.contextDefinition.shadows) == ('off', False)
        inst._ref_current = 'Duck'
        inst.buildScenegraph('SCENE')
        assert (inst.contextDefinition.ibl, inst.contextDefinition.shadows) == ('full', True)


class TestBuildAndPhysics:
    def test_build_scenegraph_applies_the_profile_then_delegates(self, monkeypatch):
        inst = _inst()
        inst._ref_current = 'Duck'
        inst._label = '[1/1] Duck'
        inst.options = D.demo_config([])
        parent = {}
        monkeypatch.setattr(D.ViewerContext, 'buildScenegraph',
                            lambda _self, scene: parent.setdefault('scene', scene))
        inst.buildScenegraph('SCENE')
        assert parent['scene'] == 'SCENE'
        assert inst.overlayText == '[1/1] Duck'
        assert os.environ['OPENGLCONTEXT_BLOOM'] in ('0', '1')

    def test_setup_physics_leaves_a_turntable_model_grounded(self, monkeypatch):
        inst = _inst()
        inst._ref_current = 'Duck'                          # default profile: no physics
        inst.options = D.demo_config([])
        inst.physicsPlatform = None
        monkeypatch.setattr(D.ViewerContext, 'setupWalking', lambda _self: None)
        inst.setupWalking()
        assert inst.options.physics is False

    def test_setup_physics_starts_a_flying_scene_in_free_fly(self, monkeypatch):
        inst = _inst()
        inst._ref_current = 'VirtualCity'                   # profile: physics + fly
        inst.options = D.demo_config([])
        inst.sg = object()
        seen = {}
        inst.physicsPlatform = types.SimpleNamespace(set_fly=lambda v: seen.setdefault('fly', v))
        monkeypatch.setattr(D.ViewerContext, 'setupWalking', lambda _self: None)
        inst.setupWalking()
        assert inst.options.physics is True and seen['fly'] is True


class TestTheReferencePicture:
    """The comparison the browser exists for: the render and the reference.

    It used to be a hand-rolled textured quad blitted with its own VAO, its own
    shader uniforms and its own texture dictionary.  It is a HUD picture now,
    so the download, the decode, the eviction and the drawing are all the
    picture cache's (:mod:`OpenGLContext.ui.pictures`).
    """

    def test_the_catalogue_entrys_screenshot_is_what_is_shown(self):
        inst = _inst()
        inst.overlayError = False
        inst.catalog = [{'name': 'Duck', 'screenshot_url': 'https://x/duck.png'}]
        inst.index = 0
        assert inst.referenceURL() == 'https://x/duck.png'

    def test_a_model_with_no_reference_shows_none(self):
        inst = _inst()
        inst.overlayError = False
        inst.catalog = [{'name': 'Duck', 'screenshot_url': None}]
        inst.index = 0
        assert inst.referenceURL() == ''

    def test_a_failed_load_shows_no_reference_either(self):
        """Nothing was rendered, so there is nothing to compare it against."""
        inst = _inst()
        inst.overlayError = True
        inst.catalog = [{'name': 'Duck', 'screenshot_url': 'https://x/duck.png'}]
        inst.index = 0
        assert inst.referenceURL() == ''

    def test_the_widget_hides_itself_when_there_is_nothing_to_show(self):
        picture = D.ReferencePicture()
        picture.url = 'https://x/duck.png'
        assert picture.visible and picture.url == 'https://x/duck.png'
        picture.url = ''
        assert not picture.visible

    def test_it_sits_beside_the_caption_in_the_same_layer(self):
        inst = _inst()
        inst._hudLayers = []
        inst.triggerRedraw = lambda _force=0: None
        layer = inst.setupCaption()
        assert inst.referencePicture in layer.children


class TestMain:
    def test_configures_and_enters_the_loop(self, monkeypatch):
        monkeypatch.setattr(D, 'apply_environment', lambda _args: None)
        monkeypatch.setattr(D, 'apply_render_env', lambda _args: None)
        ran = {}
        monkeypatch.setattr(D.TestContext, 'ContextMainLoop',
                            classmethod(lambda _cls, size=None: ran.setdefault('size', size)))
        D.main([])
        assert D.TestContext.options.no_cameras is True
        assert 'size' in ran

    def test_size_flag_reaches_the_loop(self, monkeypatch):
        monkeypatch.setattr(D, 'apply_environment', lambda _args: None)
        monkeypatch.setattr(D, 'apply_render_env', lambda _args: None)
        seen = {}
        monkeypatch.setattr(D.TestContext, 'ContextMainLoop',
                            classmethod(lambda _cls, size=None: seen.setdefault('size', size)))
        D.main(['--size', '1024x768'])
        assert seen['size'] == (1024, 768)


if __name__ == '__main__':
    import sys
    sys.exit(pytest.main([__file__, '-v']))


class TestTheCatalogueOrder:
    """The browser walks the models worth looking at before the fixtures.

    Its ``n``/``p`` keys step the whole Khronos catalogue, most of which is
    conformance fixtures -- a bare triangle, forty comparison grids -- so
    somebody browsing for something to look at used to walk through those first.
    The shared table already says which is which.
    """

    CATALOGUE = (
        {'name': 'Triangle', 'display': 'Triangle', 'screenshot_url': None},
        {'name': 'DamagedHelmet', 'display': 'Damaged Helmet',
         'screenshot_url': None},
        {'name': 'Box', 'display': 'Box', 'screenshot_url': None},
        {'name': 'Sponza', 'display': 'Sponza', 'screenshot_url': None},
    )

    def test_the_demos_come_first(self):
        ordered = [entry['name'] for entry in D.demos_first(self.CATALOGUE)]
        assert ordered[:2] == ['DamagedHelmet', 'Sponza']

    def test_the_fixtures_come_last(self):
        ordered = [entry['name'] for entry in D.demos_first(self.CATALOGUE)]
        assert set(ordered[2:]) == {'Triangle', 'Box'}

    def test_nothing_is_dropped(self):
        """They are still browsable; they are just not what opens first."""
        ordered = D.demos_first(self.CATALOGUE)
        assert len(ordered) == len(self.CATALOGUE)

    def test_each_half_keeps_the_catalogue_order(self):
        """Alphabetical within a section beats an order nobody can predict."""
        catalogue = [{'name': n, 'display': n, 'screenshot_url': None}
                     for n in ('Sponza', 'DamagedHelmet', 'Box', 'Triangle')]
        ordered = [entry['name'] for entry in D.demos_first(catalogue)]
        assert ordered == ['Sponza', 'DamagedHelmet', 'Box', 'Triangle']

    def test_a_model_the_table_has_never_heard_of_is_a_demo(self):
        """An unlisted name is something new, not a fixture."""
        catalogue = [{'name': 'Triangle', 'display': 'T', 'screenshot_url': None},
                     {'name': 'BrandNewThing', 'display': 'N',
                      'screenshot_url': None}]
        ordered = [entry['name'] for entry in D.demos_first(catalogue)]
        assert ordered == ['BrandNewThing', 'Triangle']
