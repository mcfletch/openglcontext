"""Non-GL logic of the oglc-gltf viewer that the render/capture subprocess tests
don't reach: light counting, camera/animation resolution, overlay text, background
and light-rig construction, scenegraph assembly and the main() dispatch. The live
render loop, physics walk and GL overlays need a window and are covered elsewhere."""
import argparse
import io
import os
import sys
import types
import threading
import time

import pytest
from vrml import node as vrmlnode

from OpenGLContext.events.renderqueue import RenderQueue
from OpenGLContext.testing.gl_env import import_unconfigured
from OpenGLContext.move.navigationdefinition import Navigation

# The viewer settles the renderer as it is imported, being a program; these
# tests read its logic, so the settling is put back.
V = import_unconfigured('OpenGLContext.bin.view')

from OpenGLContext.viewer import environment
from OpenGLContext.viewer.options import PlacedLight, ViewerOptions
from OpenGLContext.scenegraph.light import DirectionalLight, PointLight
from OpenGLContext.scenegraph.background import Background
from OpenGLContext.scenegraph.group import Group
from OpenGLContext.scenegraph.viewpoint import Viewpoint
from OpenGLContext.scenegraph.basenodes import sceneGraph
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.loaders.sceneloader import SceneLoader
from OpenGLContext.loaders.gltf import animation as anim_mod
from OpenGLContext.move.modes import walk_fly_modes
from OpenGLContext.move.viewplatform import ViewPlatform
from OpenGLContext.viewer.adapters import gltf
from OpenGLContext.viewer.caption import CaptionLayer


def _inst():
    return V.TestContext.__new__(V.TestContext)


def _config(**kw):
    """The viewer's own options type, so these cannot drift out of step with it."""
    base = dict(source='m.glb', background='none', lights='off')
    base.update(kw)
    return ViewerOptions(**base)


class _StubAdapter:
    """An adapter that opens nothing and reports the cameras it was told to."""

    def __init__(self, cameras):
        self.cameras = cameras

    def load(self, _source):
        return types.SimpleNamespace(cameras=self.cameras)


class _Platform:
    def setFrustum(self, *a):
        self.frustum = a

    def setPosition(self, p):
        self.position = p

    def setOrientation(self, o):
        self.orientation = o


class TestCountLights:
    def test_counts_lights_across_the_child_tree_without_recursing_forever(self):
        leaf = DirectionalLight()
        mid = types.SimpleNamespace(children=[leaf, DirectionalLight()])
        root = types.SimpleNamespace(children=[mid])
        root.children.append(root)                        # a cycle must not hang
        assert environment.count_lights(root) == 2

    def test_a_scene_with_no_lights_counts_zero(self):
        root = types.SimpleNamespace(children=[types.SimpleNamespace(children=[])])
        assert environment.count_lights(root) == 0


class TestResolveCamera:
    def _inst(self):
        inst = _inst()
        inst._cameraNames = ['front', 'side']
        inst.viewpoints = ['vp0', 'vp1']
        return inst

    def test_exact_name(self):
        assert V.TestContext.resolveCamera(self._inst(), 'front') == 0

    def test_case_insensitive_name(self):
        assert V.TestContext.resolveCamera(self._inst(), 'SIDE') == 1

    def test_numeric_index(self):
        assert V.TestContext.resolveCamera(self._inst(), '1') == 1

    def test_unknown_returns_none(self):
        assert V.TestContext.resolveCamera(self._inst(), 'nope') is None


class TestResolveAnimation:
    def _inst(self):
        inst = _inst()
        inst._animations = ['a', 'b']
        inst._animationNames = ['walk', 'run']
        return inst

    def test_by_name(self):
        assert V.TestContext.resolveAnimation(self._inst(), 'run') == 1

    def test_by_index(self):
        assert V.TestContext.resolveAnimation(self._inst(), '0') == 0

    def test_default_is_first(self):
        assert V.TestContext.resolveAnimation(self._inst(), None) == 0

    def test_unknown_falls_back_to_first(self, capsys):
        assert V.TestContext.resolveAnimation(self._inst(), 'zzz') == 0
        assert 'No animation matching' in capsys.readouterr().err

    def test_no_animations_is_zero(self):
        inst = _inst()
        inst._animations = []
        inst._animationNames = []
        assert V.TestContext.resolveAnimation(inst, 'run') == 0


class TestOverlayText:
    def test_pinned_or_prefers_the_configured_time(self):
        inst = _inst()
        inst.options = _config(anim_time=2.5)
        assert V.TestContext.pinnedOr(inst, 0.0) == 2.5
        inst.options = _config(anim_time=None)
        assert V.TestContext.pinnedOr(inst, 0.4) == 0.4

    def test_loading_label_uses_the_source_basename(self):
        inst = _inst()
        inst.source = '/models/Duck.glb'
        assert V.TestContext.loadingLabel(inst) == 'Loading Duck.glb ...'

    def test_anim_line_is_empty_without_animations(self):
        inst = _inst()
        inst._animations = []
        assert V.TestContext._animationLine(inst) == ''

    def test_anim_line_names_current_animation_and_state(self):
        inst = _inst()
        inst._animations = ['a', 'b']
        inst._animationNames = ['walk', 'run']
        inst._animationIndex = 1
        inst._animationPlaying = False
        line = V.TestContext._animationLine(inst)
        assert 'run' in line and 'paused' in line and '[ ]: switch' in line

    def test_mode_line_reflects_walk_vs_freefly(self):
        inst = _inst()
        inst.physicsWalking = True
        assert 'walk' in V.TestContext._modeLine(inst)
        inst.physicsWalking = False
        assert 'free-fly' in V.TestContext._modeLine(inst)

    def test_update_overlay_composes_source_camera_and_mode(self):
        inst = _inst()
        inst.source = 'Duck.glb'
        inst.viewpoints = ['vp0', 'vp1']
        inst._cameraNames = ['front', 'side']
        inst.cameraIndex = 0
        inst._animations = []
        inst._animationNames = []
        inst._animationIndex = 0
        inst._animationPlaying = True
        inst.physicsWalking = False
        V.TestContext.updateOverlay(inst)
        assert 'Duck.glb' in inst.overlayText
        assert '[1/2] front' in inst.overlayText
        assert 'free-fly' in inst.overlayText


class TestViewerClock:
    def test_now_is_a_float(self):
        assert isinstance(V.TestContext._now(), float)


class TestBackgroundAndLights:
    def test_sky_background_has_multiple_sky_colours(self):
        bg = environment.sky_background()
        assert isinstance(bg, Background)
        assert len(bg.skyColor) >= 3

    def test_default_light_rig_is_a_sun_plus_fill(self):
        lights = V.TestContext.defaultLights(10.0)
        assert len(lights) == 2

    def test_make_background_none_returns_no_node(self):
        inst = _inst()
        inst.options = _config(background='none')
        assert environment.background_for(inst.options.background) is None

    def test_make_background_sky_returns_a_gradient(self):
        inst = _inst()
        inst.options = _config(background='sky')
        assert isinstance(environment.background_for(inst.options.background), Background)

    def test_make_background_rgb_triple(self):
        inst = _inst()
        inst.options = _config(background='0.1,0.2,0.3')
        bg = environment.background_for(inst.options.background)
        assert isinstance(bg, Background)
        assert list(bg.skyColor[0]) == pytest.approx([0.1, 0.2, 0.3])

    def test_make_background_bad_spec_falls_back_to_sky(self):
        said = []
        background = environment.background_for('1,2', said.append)   # not three
        assert isinstance(background, Background)
        assert said and 'bad background' in said[0]

    def test_make_background_cube_without_env_falls_back_to_sky(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_ENV_HDR', raising=False)
        monkeypatch.delenv('OPENGLCONTEXT_ENV_CUBEMAP', raising=False)
        inst = _inst()
        inst.options = _config(background='cube')
        assert isinstance(environment.background_for(inst.options.background), Background)

    def test_env_hdr_background_is_none_without_the_env_var(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_ENV_HDR', raising=False)
        assert environment.hdr_background() is None


class TestThePanoramasSun:
    """``--sun-light``: the environment panorama's sun is a directional light, and the sky without it the image-based light."""

    @pytest.fixture
    def sunny_hdr(self, tmp_path, monkeypatch):
        import numpy as np
        from OpenGLContext import renderoptions
        from OpenGLContext.loaders import hdr
        image = np.full((64, 128, 3), (0.3, 0.4, 0.6), np.float32)
        image[10:12, 40:42] = (50000.0, 45000.0, 40000.0)
        path = hdr.save_hdr(str(tmp_path / 'sunny.hdr'), image)
        monkeypatch.setenv('OPENGLCONTEXT_ENV_HDR', path)
        monkeypatch.setenv('OPENGLCONTEXT_IBL_INTENSITY', '2.5')
        renderoptions.reset_env_cache()
        from OpenGLContext.passes import ibl
        yield path
        ibl.set_equirect_env(None)

    def test_the_backdrop_has_its_panorama_and_sun_as_it_is_made(self, sunny_hdr):
        backdrop = environment.background_for('cube', sun_light=True)
        assert backdrop.sunLight and backdrop.sun is not None
        assert backdrop.panorama.max() < 1.0

    def test_without_it_the_backdrop_loads_the_whole_panorama(self, sunny_hdr):
        backdrop = environment.background_for('cube')
        assert not backdrop.sunLight

    def test_the_sun_is_added_at_the_scale_of_the_image_based_light(self, sunny_hdr):
        inst = _inst()
        inst.options = _config(background='cube', sun_light=True)
        backdrop = environment.background_for('cube', sun_light=True)
        lights = inst.sunLightsFor([backdrop])
        assert len(lights) == 1 and isinstance(lights[0], DirectionalLight)
        assert lights[0].intensity == pytest.approx(2.5 * backdrop.sun.illuminance)
        assert lights[0].shadows

    def test_no_sun_is_added_without_the_option(self, sunny_hdr):
        inst = _inst()
        inst.options = _config(background='cube')
        assert inst.sunLightsFor([environment.background_for('cube', sun_light=True)]) == []

    def test_a_backdrop_with_no_sun_adds_none(self):
        inst = _inst()
        inst.options = _config(background='sky', sun_light=True)
        assert inst.sunLightsFor([environment.background_for('sky')]) == []

    def test_env_cube_background_is_none_without_a_prefix(self, monkeypatch):
        monkeypatch.delenv('OPENGLCONTEXT_ENV_CUBEMAP', raising=False)
        assert environment.cube_background() is None


class TestLightsChildren:
    def _scene(self, lights=0):
        kids = [DirectionalLight() for _ in range(lights)]
        return types.SimpleNamespace(group=types.SimpleNamespace(children=kids))

    def test_off_adds_no_lights(self):
        inst = _inst()
        inst.options = _config(lights='off')
        assert V.TestContext.lightsFor(inst, self._scene()) == []

    def test_auto_keeps_the_files_own_lights(self):
        inst = _inst()
        inst.options = _config(lights='auto')
        assert V.TestContext.lightsFor(inst, self._scene(lights=2)) == []

    def test_auto_adds_a_rig_when_the_file_is_dark(self):
        inst = _inst()
        inst.options = _config(lights='auto')
        assert len(V.TestContext.lightsFor(inst, self._scene(0))) == 2

    def test_on_always_adds_a_rig(self):
        inst = _inst()
        inst.options = _config(lights='on')
        assert len(V.TestContext.lightsFor(inst, self._scene(lights=5))) == 2

    def test_a_placed_light_is_a_warm_inverse_square_point_light(self):
        inst = _inst()
        inst.options = _config(lights='off', point_lights=(
            PlacedLight((1.0, 2.0, 3.0), intensity=12.0),))
        (light,) = V.TestContext.lightsFor(inst, self._scene())
        assert isinstance(light, PointLight)
        assert tuple(light.location) == (1.0, 2.0, 3.0)
        assert light.intensity == 12.0
        assert tuple(light.attenuation) == (0.0, 0.0, 1.0)
        red, green, blue = light.color
        assert red > green > blue

    def test_placed_lights_are_added_beside_the_rig(self):
        inst = _inst()
        inst.options = _config(lights='auto', point_lights=(
            PlacedLight((0.0, 1.0, 0.0)), PlacedLight((4.0, 1.0, 0.0))))
        lights = V.TestContext.lightsFor(inst, self._scene(0))
        assert len(lights) == 4
        assert [tuple(light.location) for light in lights[2:]] == [
            (0.0, 1.0, 0.0), (4.0, 1.0, 0.0)]

    def test_placed_lights_are_added_beside_the_files_own(self):
        inst = _inst()
        inst.options = _config(lights='auto', point_lights=(
            PlacedLight((0.0, 1.0, 0.0)),))
        assert len(V.TestContext.lightsFor(inst, self._scene(lights=2))) == 1


def _fake_scene(viewpoints=(), cameras=()):
    return types.SimpleNamespace(
        radius=2.0, exposure=1.0, cameras=list(cameras), viewpoints=list(viewpoints),
        center=(0.0, 0.0, 0.0), group=Group(), animations=[])


class TestBuildScenegraph:
    def _prep(self, inst, **cfg):
        inst.options = _config(**cfg)
        inst.platform = _Platform()
        inst.source = 'Duck.glb'
        inst.physicsWalking = False
        inst.cameraIndex = 0
        inst.viewpoints = []

    def test_no_cameras_centres_and_frames_the_model(self):
        inst = _inst()
        self._prep(inst, no_cameras=True)
        inst.buildScenegraph(_fake_scene())
        assert inst.modelTransform is not None
        assert inst.viewpoints == []
        assert inst.platform.position is not None          # frameModel placed the camera

    def test_embedded_cameras_become_viewpoints(self, capsys):
        inst = _inst()
        self._prep(inst, no_cameras=False)
        vp = Viewpoint()
        scene = _fake_scene(viewpoints=[vp], cameras=[{'name': 'front'}])
        inst.buildScenegraph(scene)
        assert inst.viewpoints == [vp]
        assert 'camera(s)' in capsys.readouterr().out

    def test_sky_background_node_is_added_to_the_scenegraph(self):
        inst = _inst()
        self._prep(inst, no_cameras=True, background='sky')
        inst.buildScenegraph(_fake_scene())
        assert inst.gltf_exposure == 1.0                   # not metered against a sky
        assert inst.sg is not None

    def test_black_background_self_lit_scene_meters_exposure(self):
        inst = _inst()
        self._prep(inst, no_cameras=True, background='none')
        scene = _fake_scene()
        scene.exposure = 0.5
        inst.buildScenegraph(scene)
        assert inst.gltf_exposure == 0.5                   # metered on a black backdrop

    def test_an_exposure_given_is_the_one_drawn_in_place_of_the_meters(self):
        inst = _inst()
        self._prep(inst, no_cameras=True, background='none', exposure=1.25)
        scene = _fake_scene()
        scene.exposure = 0.5
        inst.buildScenegraph(scene)
        assert inst.gltf_exposure == 1.25


class TestSetupAnimation:
    def test_no_animations_leaves_no_player(self):
        inst = _inst()
        inst.options = _config()
        inst.setupAnimation(_fake_scene())
        assert inst._player is None and inst._animations == []


class TestSceneReadyAndFailure:
    def test_capture_run_skips_physics_setup(self):
        inst = _inst()
        inst.options = _config(capture='shot.png')
        inst.sceneLoaded = False
        inst.onSceneReady()                              # returns before physics
        assert inst.sceneLoaded is True

    def test_interactive_no_physics_marks_scene_loaded(self):
        inst = _inst()
        inst.options = _config(capture=None, physics=False)
        inst.sceneLoaded = False
        inst.onSceneReady()
        assert inst.sceneLoaded is True

    def test_apply_failed_sets_an_error_overlay(self, capsys):
        inst = _inst()
        inst.sg = None
        inst.applyFailedLoad(RuntimeError('boom\nsecond line'))
        assert inst.overlayError is True
        assert inst.overlayText.startswith('FAILED: boom')
        assert 'Load failed' in capsys.readouterr().err


class TestFrameEyeLookAt:
    def test_frame_routes_to_the_eye_lookat_path_when_both_are_set(self):
        inst = _inst()
        inst.options = _config(eye=(5.0, 1.0, 0.0), look_at=(0.0, 0.0, 0.0))
        inst.platform = _Platform()
        inst.frameModel(10.0)
        assert tuple(round(v, 3) for v in inst.platform.position) == (5.0, 1.0, 0.0)


class TestMainDispatch:
    def test_list_cameras_prints_names_and_exits_zero(self, tmp_path, monkeypatch, capsys):
        model = tmp_path / 'm.glb'
        model.write_bytes(b'x')
        monkeypatch.setattr(V, 'adapter_for', lambda _src: _StubAdapter(
            [{'name': 'front'}, {}]))
        rc = V.main([str(model), '--list-cameras'])
        assert rc == 0
        out = capsys.readouterr().out
        assert '0: front' in out and '1: camera' in out

    def test_a_camera_named_beyond_the_console_is_still_listed(
            self, tmp_path, monkeypatch):
        """A glTF author names a camera in whatever language they work in, and
        a Windows console holds a couple of hundred characters. Listing the
        cameras is how someone finds the name to pass to ``--camera``, so it
        has to survive being about one the console cannot spell."""
        stream = io.TextIOWrapper(io.BytesIO(), encoding='cp1252', newline='')
        monkeypatch.setattr(sys, 'stdout', stream)
        model = tmp_path / 'm.glb'
        model.write_bytes(b'x')
        monkeypatch.setattr(V, 'adapter_for', lambda _src: _StubAdapter(
            [{'name': 'front'}, {'name': '俯瞰'}]))
        assert V.main([str(model), '--list-cameras']) == 0
        stream.flush()
        out = stream.buffer.getvalue().decode('cp1252')
        assert '0: front' in out
        assert '1: \\u4fef\\u77b0' in out

    def test_missing_source_opens_the_shelf(self, monkeypatch):
        """``oglc-view`` on its own is a program, not a usage message."""
        monkeypatch.delenv('GLTF', raising=False)
        monkeypatch.setattr(V, 'apply_render_env', lambda _args: None)
        ran = []
        monkeypatch.setattr(V.TestContext, 'ContextMainLoop',
                            classmethod(lambda _cls, **_window: ran.append(True)))
        V.main([])
        assert ran == [True]

    def test_normal_run_configures_and_enters_the_loop(self, tmp_path, monkeypatch):
        model = tmp_path / 'm.glb'
        model.write_bytes(b'x')
        monkeypatch.setattr(V, 'apply_render_env', lambda _args: None)   # no env leak
        ran = {}
        monkeypatch.setattr(V.TestContext, 'ContextMainLoop',
                            classmethod(lambda _cls, **window: ran.update(window)))
        V.main([str(model)])
        assert V.TestContext.options.source == str(model)
        assert 'size' in ran

    def test_size_flag_reaches_the_loop(self, tmp_path, monkeypatch):
        model = tmp_path / 'm.glb'
        model.write_bytes(b'x')
        monkeypatch.setattr(V, 'apply_render_env', lambda _args: None)
        seen = {}
        monkeypatch.setattr(V.TestContext, 'ContextMainLoop',
                            classmethod(lambda _cls, **window: seen.update(window)))
        V.main([str(model), '--size', '640x480'])
        assert seen['size'] == (640, 480)


class TestPrepareAndLoadSource:
    def test_prepare_source_resolves_from_config(self, tmp_path):
        model = tmp_path / 'm.glb'
        model.write_bytes(b'x')
        inst = _inst()
        inst._gltf_source = None
        inst.options = _config(source=str(model))
        inst.prepareSource()
        assert inst.source == str(model)

    def test_prepare_source_without_a_source_opens_the_shelf(self, monkeypatch):
        """``oglc-view`` on its own is a program, not a usage message."""
        monkeypatch.delenv('GLTF', raising=False)
        inst = _inst()
        inst._gltf_source = None
        inst.options = _config(source=None)
        inst.prepareSource()
        assert inst.source is None

    def test_prepare_source_exits_for_a_source_that_is_not_there(self, monkeypatch):
        monkeypatch.delenv('GLTF', raising=False)
        inst = _inst()
        inst.options = _config(source='/no/such/model.glb')
        with pytest.raises(SystemExit):
            inst.prepareSource()

    def test_load_scene_delegates_to_the_adapter(self, monkeypatch):
        inst = _loading_inst()
        inst.source = '/models/Duck.glb'
        inst.adapter = gltf.GLTFAdapter()
        class Scene:
            static = False

            def mark_static(self):
                self.static = True

        loaded = Scene()
        monkeypatch.setattr(gltf, 'load_gltf_source', lambda src: loaded)
        assert inst.loadScene() is loaded
        assert loaded.static


def _settle(inst, timeout=5.0):
    """Poll the viewer's loader until a request is delivered; how many were."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        delivered = inst.sceneLoader.poll()
        if delivered:
            return delivered
        time.sleep(0.01)
    return 0


def _loading_inst():
    """A viewer made without a window, with the loader a context would hold."""
    inst = _inst()
    inst.sceneLoader = SceneLoader(owner=inst)
    inst.overlayText = ''
    inst.overlayError = False
    inst.triggerRedraw = lambda _n: None
    return inst


class TestAsyncLoading:
    def test_request_scene_runs_the_producer_off_thread(self):
        inst = _loading_inst()
        where = {}
        inst.applyLoadedScene = lambda scene: where.update(
            scene=scene, applied=threading.current_thread())

        def produce():
            where['produced'] = threading.current_thread()
            return 'LOADED'

        inst.requestScene(produce, 'Loading ...')
        assert _settle(inst) == 1
        assert where['scene'] == 'LOADED'
        assert where['produced'] is not threading.current_thread()
        assert where['applied'] is threading.current_thread()

    def test_a_failed_load_is_applied_as_an_error_overlay(self, capsys):
        inst = _loading_inst()
        inst.sg = None

        def boom():
            raise RuntimeError('bad')

        inst.requestScene(boom, 'Loading ...')
        assert _settle(inst) == 1
        assert inst.overlayError is True and 'bad' in inst.overlayText
        capsys.readouterr()

    def test_a_load_names_itself_on_the_overlay_at_once(self):
        inst = _loading_inst()
        inst.applyLoadedScene = lambda scene: None
        inst.requestScene(lambda: 'LOADED', 'Loading Duck ...')
        assert inst.overlayText == 'Loading Duck ...'
        assert inst.overlayError is False
        assert _settle(inst)

    def test_a_newer_request_cancels_the_one_before(self):
        """Page past a slow model and the viewer ends on the one stopped on."""
        inst = _loading_inst()
        applied = []
        inst.applyLoadedScene = applied.append
        release = threading.Event()
        inst.requestScene(lambda: release.wait(5.0) and 'OLD', 'old')
        inst.requestScene(lambda: 'NEW', 'new')
        assert _settle(inst) == 1
        release.set()
        time.sleep(0.05)
        assert inst.sceneLoader.poll() == 0
        assert applied == ['NEW']


class TestScreenshotQueue:
    def test_request_screenshot_sets_the_pending_flag(self):
        inst = _inst()
        inst._screenshotPending = False
        inst.triggerRedraw = lambda _n: None
        inst.requestScreenshot()
        assert inst._screenshotPending is True


class _Player:
    def __init__(self, duration=2.0):
        self.duration = duration
        self.evaluated = []
        self.node_transforms = {}
        self.node_morph = {}

    def evaluate(self, t):
        self.evaluated.append(t)


class TestAnimationControl:
    def test_setup_animation_binds_a_player_and_shows_the_first_pose(self):
        inst = _inst()
        inst.options = _config(animate=True, anim_time=None)
        player = _Player()
        scene = types.SimpleNamespace(
            animations=[types.SimpleNamespace(name='clip')],
            player=lambda _index, **_named: player)
        inst.setupAnimation(scene)
        assert inst._player is player
        assert player.evaluated == [0.0]                 # first frame shown at once

    def test_the_model_clips_and_the_context_animations_are_kept_apart(self):
        inst = _inst()
        inst.options = _config(animate=True, anim_time=None)
        inst.triggerRedraw = lambda _n=1: None
        clip = types.SimpleNamespace(name='clip')
        scene = types.SimpleNamespace(
            animations=[clip], player=lambda _index, **_named: _Player())
        inst.setupAnimation(scene)
        inst._animationPlaying = True                    # what OnInit sets from options.animate
        steps = []
        queue = inst.renderQueue = RenderQueue(wake=lambda: None)
        inst.animate(steps.append)
        queue.frame()
        queue.frame()
        assert len(steps) == 2 and steps[0] == 0.0       # the first frame steps by nought
        assert inst._animations == [clip]
        assert inst.advanceAnimation() is True

    def test_advance_animation_ticks_the_clock(self):
        inst = _inst()
        inst.options = _config(anim_time=None)
        inst._player = _Player()
        inst._animationPlaying = True
        inst._animationLast = None
        inst._animationClock = 0.0
        assert inst.advanceAnimation() is True
        assert inst._player.evaluated                    # evaluated at the current clock

    def test_advance_animation_with_a_pinned_time_is_static(self):
        inst = _inst()
        inst.options = _config(anim_time=1.5)
        inst._player = _Player()
        assert inst.advanceAnimation() is False
        assert inst._player.evaluated == [1.5]

    @staticmethod
    def _hooked(anim_time, moved=True):
        inst = _inst()
        inst.options = _config(anim_time=anim_time)
        inst._hooksStart = inst._now() - 3.0
        inst.scene = types.SimpleNamespace(
            advanced=[], advance=lambda when: inst.scene.advanced.append(when) or moved)
        return inst

    def test_advance_hooks_runs_from_when_the_scene_was_mounted(self):
        inst = self._hooked(anim_time=None)
        assert inst.advanceHooks() is True
        when, = inst.scene.advanced
        assert when == pytest.approx(3.0, abs=0.5)

    def test_advance_hooks_with_a_pinned_time_is_static(self):
        """A capture pinned to a time shows the water at that time, every run."""
        inst = self._hooked(anim_time=1.5)
        assert inst.advanceHooks() is False
        assert inst.scene.advanced == [1.5]

    def test_advance_hooks_passes_over_a_scene_with_nothing_to_advance(self):
        inst = _inst()
        inst.options = _config(anim_time=None)
        inst._hooksStart = 0.0
        inst.scene = types.SimpleNamespace()
        assert inst.advanceHooks() is False

    def test_toggle_animation_flips_play_state(self):
        inst = _inst()
        inst._animationPlaying = True
        inst._animations = []
        inst._animationNames = []
        inst._animationIndex = 0
        inst.source = 'm.glb'
        inst.viewpoints = []
        inst._cameraNames = []
        inst.cameraIndex = 0
        inst.physicsWalking = False
        inst.triggerRedraw = lambda _n: None
        inst.toggleAnimation()
        assert inst._animationPlaying is False

    def test_cycle_animation_rebinds_a_player_for_the_new_index(self, monkeypatch):
        monkeypatch.setattr(anim_mod, 'Player',
                            lambda *_a, **_k: _Player(duration=3.0))
        inst = _inst()
        inst._animations = ['a', 'b']
        inst._animationNames = ['walk', 'run']
        inst._animationIndex = 0
        inst._player = _Player()
        # The scene is what builds a player, so it keeps the skins wired.
        inst.scene = types.SimpleNamespace(
            player=lambda _index=0, **_named: _Player())
        inst.source = 'm.glb'
        inst.viewpoints = []
        inst._cameraNames = []
        inst.cameraIndex = 0
        inst.physicsWalking = False
        inst._animationPlaying = True
        inst.triggerRedraw = lambda _n: None
        inst.nextAnimation()
        assert inst._animationIndex == 1

    def test_cycle_animation_is_a_noop_without_animations(self):
        inst = _inst()
        inst._animations = []
        inst._animationIndex = 0
        inst._player = player = _Player()
        drawn = []
        inst.triggerRedraw = lambda n=1: drawn.append(n)
        inst.previousAnimation()
        assert inst._animationIndex == 0
        assert inst._player is player
        assert drawn == []


class TestTurntableToggle:
    def test_toggle_turntable_snaps_back_when_stopped(self):
        inst = _inst()
        inst.options = _config(turntable=True)            # currently spinning
        inst.modelTransform = types.SimpleNamespace(rotation=(0, 1, 0, 1.0))
        inst._defaultModelRotation = (0, 1, 0, 0.0)
        inst.triggerRedraw = lambda _n: None
        inst.toggleTurntable()
        assert inst.options.turntable is False
        assert inst.modelTransform.rotation == (0, 1, 0, 0.0)


class TestCameraSelection:
    def _inst(self):
        inst = _inst()
        inst.viewpoints = [Viewpoint(), Viewpoint()]
        inst._cameraNames = ['front', 'side']
        inst.cameraIndex = 0
        inst.options = _config(camera='side')
        return inst

    def test_select_initial_camera_binds_the_named_viewpoint(self):
        inst = self._inst()
        inst.selectInitialCamera()
        assert inst.cameraIndex == 1 and inst.viewpoints[1].isBound is True

    def test_select_initial_camera_warns_on_an_unknown_name(self, capsys):
        inst = self._inst()
        inst.options = _config(camera='missing')
        inst.selectInitialCamera()
        assert 'No camera matching' in capsys.readouterr().err

    def _ready_to_cycle(self, bound):
        inst = self._inst()
        inst.physicsPlatform = None
        inst.physicsWalking = False
        inst.source = 'm.glb'
        inst._animations = []
        inst._animationNames = []
        inst._animationIndex = 0
        inst._animationPlaying = True
        inst.getSceneGraph = lambda: types.SimpleNamespace(
            boundViewpoint=bound)
        inst.triggerRedraw = lambda _n: None
        return inst

    def test_cycle_viewpoint_advances_and_binds(self):
        inst = self._ready_to_cycle(None)
        inst.nextCamera()
        assert inst.cameraIndex == 1

    def test_cycling_with_nothing_bound_leaves_the_null_node_alone(self):
        """A scene graph's `boundViewpoint` holds the NULL node until
        something is bound, and NULL is one object shared by every empty node
        field in the process -- so writing `isBound` onto it would reach all
        of them."""

        inst = self._ready_to_cycle(vrmlnode.NULL)
        inst.nextCamera()
        assert inst.cameraIndex == 1
        assert not hasattr(vrmlnode.NULL, 'isBound')


class TestPhysicsInputHandlers:
    """Movement itself belongs to the declared modes; these are what is left.

    A key event only has to wake the frame loop -- the modes read the sampled
    input state, not the events -- and ``f`` has to reach the character
    controller, since flying is a property of it and not of the movement.
    """

    def test_a_movement_key_wakes_the_frame_loop(self):
        inst = _inst()
        drawn = []
        inst.triggerRedraw = lambda value=1: drawn.append(value)
        inst._physicsKey(types.SimpleNamespace(name='w'))
        assert drawn

    def test_the_fly_key_swaps_the_mode_and_tells_the_character(self):
        inst = _inst()
        seen = {}
        inst.physicsPlatform = types.SimpleNamespace(
            jump=lambda: None, character=types.SimpleNamespace(flying=False),
            set_fly=lambda v: seen.setdefault('fly', v), look=lambda _d: None,
            submerged=False, turn=lambda _d: None,
            set_move=lambda **_k: None, set_fly_move=lambda **_k: None)
        inst.physicsWalking = True
        inst.contextDefinition = ContextDefinition(
            navigation=Navigation(modes=walk_fly_modes()))
        inst.navigation = None
        inst.togglePhysicsFly(None)
        assert seen['fly'] is True
        assert inst.contextDefinition.navigation.current.name == 'fly'
        inst.togglePhysicsFly(None)
        assert seen['fly'] is True                        # first answer kept
        assert inst.contextDefinition.navigation.current.name == 'walk'

    def test_the_fly_key_does_nothing_before_physics_exists(self):
        inst = _inst()
        inst.physicsPlatform = None
        inst.contextDefinition = ContextDefinition(
            navigation=Navigation(modes=walk_fly_modes()))
        inst.navigation = None
        inst.getNavigation()
        assert inst.contextDefinition.navigation.current.name == 'walk'
        inst.togglePhysicsFly(None)
        assert inst.contextDefinition.navigation.current.name == 'walk'


class TestFrameDegenerate:
    def test_eye_equal_to_target_leaves_the_platform_untouched(self):
        inst = _inst()
        inst.options = _config(eye=(1.0, 1.0, 1.0), look_at=(1.0, 1.0, 1.0))
        inst.platform = _Platform()
        inst.frameModel(10.0)
        assert not hasattr(inst.platform, 'position')     # degenerate: never placed


class TestCaptureInstall:
    def test_a_capture_path_arranges_a_settled_grab(self):
        inst = _inst()
        inst.setupCapture('shot.png', 0.3, 5)
        assert inst.settleCapture is not None
        assert inst.capturing is True

    def test_no_capture_path_leaves_the_run_interactive(self):
        inst = _inst()
        inst.setupCapture(None)
        assert inst.settleCapture is None
        assert inst.capturing is False


class TestTheCaptionIsDrawnLikeEverythingElse:
    """It reached for the flat pass's shader and measured its own text; it is a
    HUD layer now, so the shader and the viewport are the screen's business."""

    def test_the_viewer_no_longer_draws_its_own_text(self):
        for gone in ('activeShader', 'viewportSize', 'drawOverlays',
                     'drawOverlayText'):
            assert not hasattr(V.TestContext, gone), gone

    def test_the_caption_is_a_hud_layer_on_the_context(self):
        inst = _inst()
        assert isinstance(inst.captionLayer, CaptionLayer)


class TestMainListCamerasEdges:
    def test_list_cameras_reports_when_a_model_has_none(self, tmp_path, monkeypatch, capsys):
        model = tmp_path / 'm.glb'
        model.write_bytes(b'x')
        monkeypatch.setattr(V, 'adapter_for', lambda _src: _StubAdapter([]))
        assert V.main([str(model), '--list-cameras']) == 0
        assert 'no cameras defined' in capsys.readouterr().out

    def test_list_cameras_without_a_source_errors(self, monkeypatch):
        monkeypatch.delenv('GLTF', raising=False)
        with pytest.raises(SystemExit):
            V.main(['--list-cameras'])


class TestAdvanceAnimationEdges:
    def test_no_player_needs_no_redraw(self):
        inst = _inst()
        inst._player = None
        assert inst.advanceAnimation() is False

    def test_paused_animation_needs_no_redraw(self):
        inst = _inst()
        inst.options = _config(anim_time=None)
        inst._player = _Player()
        inst._animationPlaying = False
        assert inst.advanceAnimation() is False

    def test_a_second_tick_accumulates_wall_time(self):
        inst = _inst()
        inst.options = _config(anim_time=None)
        inst._player = _Player()
        inst._animationPlaying = True
        inst._animationLast = V.TestContext._now() - 0.02      # a prior tick 20ms ago
        inst._animationClock = 0.0
        assert inst.advanceAnimation() is True
        assert inst._animationClock > 0.0                      # clock moved forward


class TestTurntableStart:
    def test_toggle_turntable_on_starts_spinning_from_now(self):
        inst = _inst()
        inst.options = _config(turntable=False)
        inst.modelTransform = types.SimpleNamespace(rotation=(0, 1, 0, 0.0))
        inst._defaultModelRotation = (0, 1, 0, 0.0)
        inst.triggerRedraw = lambda _n: None
        inst.toggleTurntable()
        assert inst.options.turntable is True
        assert isinstance(inst._turntableStart, float)


class TestRequestAndPollExtras:
    def test_request_initial_scene_kicks_off_the_source_load(self):
        inst = _inst()
        inst.source = 'Duck.glb'
        requested = []
        inst.requestSource = requested.append
        inst.requestInitialScene()
        assert requested == ['Duck.glb']


class TestCycleViewpointPhysics:
    def _walking(self, moved):
        inst = _inst()
        inst.viewpoints = [Viewpoint(), Viewpoint(), Viewpoint()]
        inst.document = sceneGraph(children=inst.viewpoints)   # one bind stack
        inst._cameraNames = ['front', 'side', 'back']
        inst.cameraIndex = 0
        inst.viewpoints[0].set_bind = True
        inst.physicsPlatform = types.SimpleNamespace(
            yaw=0.0, pitch=0.0,
            character=types.SimpleNamespace(grounded=True),
            bind_eye=lambda pos: moved.setdefault('eye', pos),
            set_fly=lambda v: moved.setdefault('fly', v))
        inst.physicsWalking = True
        inst.source = 'm.glb'
        inst._animations = []
        inst._animationNames = []
        inst._animationIndex = 0
        inst._animationPlaying = True
        inst.getSceneGraph = lambda: types.SimpleNamespace(
            boundViewpoint=inst.viewpoints[0])
        inst.triggerRedraw = lambda _n: None
        return inst

    def test_cycling_leaves_the_avatar_to_the_bind(self):
        """The frame that moves the camera to the viewpoint seats the avatar
        (``PhysicsWalkMixin.OnViewpointBound``)"""
        moved = {}
        inst = self._walking(moved)
        inst.previousCamera()                                   # wraps 0 -> 2
        assert inst.cameraIndex == 2
        assert inst.viewpoints[2].isBound is True
        assert moved == {}

    def test_two_presses_before_a_frame_step_two_cameras(self):
        inst = self._walking({})
        inst.nextCamera()
        inst.nextCamera()
        assert inst.cameraIndex == 2
        assert inst.viewpoints[2].isBound is True


class TestPhysicsSeams:
    def test_yaw_from_platform_reads_the_camera_heading(self):
        inst = _inst()
        inst.platform = ViewPlatform(orientation=(0, 1, 0, 0.0))
        assert abs(inst.yawFromPlatform()) < 1e-6       # identity faces -Z

    def test_setup_physics_returns_early_for_a_capture_run(self):
        inst = _inst()
        inst.options = _config(capture='shot.png')
        inst.movementManager = 'freefly-manager'
        inst.sceneLoaded = False
        inst.sg = None
        inst.setupWalking()
        assert inst._freeManager == 'freefly-manager'     # captured the navigator, then bailed


class TestBackgroundNoneIblOff:
    _KEYS = ('OPENGLCONTEXT_IBL', 'OPENGLCONTEXT_ENV_CUBEMAP', 'OPENGLCONTEXT_ENV_HDR')

    @pytest.fixture(autouse=True)
    def _isolate(self):
        saved = {k: os.environ.get(k) for k in self._KEYS}
        yield
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_black_backdrop_without_an_env_probe_forces_ibl_off(self, monkeypatch):
        for k in self._KEYS:
            monkeypatch.delenv(k, raising=False)
        args = argparse.Namespace(shadows=None, ibl_intensity=None, environment=None,
                                  background='none', capture=None)
        V.apply_render_env(args)
        assert os.environ['OPENGLCONTEXT_IBL'] == 'off'


class TestRaysOption:
    _KEYS = ('OPENGLCONTEXT_API', 'OPENGLCONTEXT_SHADOW_METHOD', 'OPENGLCONTEXT_REFLECTIONS',
             'OPENGLCONTEXT_GI', 'OPENGLCONTEXT_EMISSIVE_LIGHTS')

    @pytest.fixture(autouse=True)
    def _isolate(self, monkeypatch):
        for key in self._KEYS:
            monkeypatch.delenv(key, raising=False)
        yield
        for key in self._KEYS:
            os.environ.pop(key, None)

    def _args(self, **named):
        values = dict(shadows=None, ibl_intensity=None, environment=None,
                      background='sky', capture=None, api=None, rays=True)
        values.update(named)
        return argparse.Namespace(**values)

    def test_rays_draw_with_traced_shadows_reflections_and_bounce_light_on_vulkan(self):
        args = self._args()
        V.apply_render_env(args)
        assert args.api == 'vulkan'
        for key, value in zip(self._KEYS[1:], ('rays', 'rays', 'rays', '1')):
            assert os.environ[key] == value, key

    def test_a_named_api_is_kept(self):
        args = self._args(api='webgpu')
        V.apply_render_env(args)
        assert args.api == 'webgpu'

    def test_a_variable_the_user_set_is_kept(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_GI', 'off')
        V.apply_render_env(self._args())
        assert os.environ['OPENGLCONTEXT_GI'] == 'off'

    def test_without_the_option_nothing_is_set(self):
        args = self._args(rays=False)
        V.apply_render_env(args)
        assert args.api is None and 'OPENGLCONTEXT_GI' not in os.environ


class TestMakeBackgroundHdr:
    def test_cube_background_uses_the_hdr_skybox_when_configured(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_ENV_HDR', '/env/studio.hdr')
        inst = _inst()
        inst.options = _config(background='cube')
        bg = environment.background_for(inst.options.background)
        assert bg is not None and not isinstance(bg, type(None))

    def test_env_hdr_background_builds_a_node_from_the_env_var(self, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_ENV_HDR', '/env/studio.hdr')
        assert environment.hdr_background() is not None


if __name__ == '__main__':
    import sys
    sys.exit(pytest.main([__file__, '-v']))


class TestSwitchingAnimations:
    """A skinned model must still be skinned after the animation changes.

    Switching built a bare ``Player`` from the animation and the node
    transforms, dropping the skins and the world-matrix hook the scene wires in
    for it.  Its ``update_skins`` then had nothing to update, so a skinned model
    -- Fox, CesiumMan, BrainStem -- froze in whatever pose it was last left in
    while the caption said the new animation was playing.
    """

    class _Scene:
        def __init__(self):
            self.asked = []
            self.animations = ['a', 'b', 'c']

        def player(self, index=0, loop=True):
            self.asked.append((index, loop))
            return types.SimpleNamespace(duration=1.0, node_transforms={},
                                         node_morph={}, evaluate=lambda _t: None)

    def _viewer(self, scene):
        inst = _inst()
        inst.scene = scene
        inst._animations = list(scene.animations)
        inst._animationNames = ['Survey', 'Walk', 'Run']
        inst._animationIndex = 0
        inst._animationPlaying = True
        inst._animationClock = 5.0
        inst._animationLast = 1.0
        inst._player = None
        inst.source = 'fox.glb'
        inst.viewpoints = []
        inst._cameraNames = []
        inst.cameraIndex = 0
        inst.physicsWalking = False
        inst.triggerRedraw = lambda _n=1: None
        return inst

    def test_the_scene_is_what_makes_the_new_player(self):
        scene = self._Scene()
        viewer = self._viewer(scene)
        viewer.cycleAnimation(1)
        assert scene.asked == [(1, True)], 'built its own player instead'

    def test_it_wraps_round_the_animations(self):
        scene = self._Scene()
        viewer = self._viewer(scene)
        viewer.cycleAnimation(-1)
        assert scene.asked == [(2, True)]

    def test_the_clock_starts_again(self):
        scene = self._Scene()
        viewer = self._viewer(scene)
        viewer.cycleAnimation(1)
        assert viewer._animationClock == 0.0
        assert viewer._animationLast is None

    def test_a_model_with_no_animations_is_left_alone(self):
        scene = self._Scene()
        viewer = self._viewer(scene)
        viewer._animations = []
        viewer.cycleAnimation(1)
        assert scene.asked == []

    def test_a_viewer_with_no_scene_keeps_the_animation_it_has(self):
        """A host that produced its own scene may not have handed one over."""
        viewer = self._viewer(self._Scene())
        viewer.scene = None
        viewer.cycleAnimation(1)
        assert viewer._animationIndex == 0
        assert viewer._player is None
        assert viewer._animationClock == 5.0


class TestTheFlyThrough:
    """The camera walks the scene's viewpoints: the scene it is showing, from its start."""

    def _viewer(self, clock):
        inst = _inst()
        inst.options = _config(no_cameras=False, fly_through=True, video_seconds=10.0)
        inst.platform = _Platform()
        inst.getViewPlatform = lambda: inst.platform
        inst.source = 'walk.glb'
        inst.physicsWalking = False
        inst.cameraIndex = 0
        inst.viewpoints = []
        inst.recorder = None
        inst._flyPath = None
        inst._turntableStart = 0.0
        inst._now = lambda: clock[0]
        return inst

    def _scene(self, *xs):
        points = [Viewpoint(position=(x, 1.0, 5.0)) for x in xs]
        return _fake_scene(viewpoints=points,
                           cameras=[{'name': 'c%d' % i} for i in range(len(xs))])

    def test_a_new_scene_walks_its_own_viewpoints(self):
        clock = [0.0]
        inst = self._viewer(clock)
        inst.buildScenegraph(self._scene(0.0, 10.0))
        assert inst.flyThroughPath()[0][0][0] == pytest.approx(0.0)
        inst.buildScenegraph(self._scene(100.0, 200.0))
        assert inst.flyThroughPath()[0][0][0] == pytest.approx(100.0)

    def test_it_starts_from_the_scenes_first_viewpoint(self):
        """A scene that arrives late still opens at the start of its path."""
        clock = [50.0]
        inst = self._viewer(clock)
        inst.buildScenegraph(self._scene(0.0, 10.0))
        assert inst.advanceFlyThrough()
        assert inst.platform.position[0] == pytest.approx(0.0)

    def test_it_stops_asking_for_frames_at_the_end(self):
        clock = [0.0]
        inst = self._viewer(clock)
        inst.buildScenegraph(self._scene(0.0, 10.0))
        clock[0] = 5.0
        assert inst.advanceFlyThrough()
        clock[0] = 20.0
        assert inst.advanceFlyThrough(), 'the last pose is put in place'
        assert inst.platform.position[0] == pytest.approx(10.0)
        assert not inst.advanceFlyThrough()
        assert not inst.advanceFlyThrough()

    def test_the_turntable_does_not_restart_it(self):
        clock = [0.0]
        inst = self._viewer(clock)
        inst.triggerRedraw = lambda _n=1: None
        inst.modelTransform = None
        inst.buildScenegraph(self._scene(0.0, 10.0))
        clock[0] = 5.0
        inst.advanceFlyThrough()
        halfway = inst.platform.position[0]
        inst.toggleTurntable()
        inst.advanceFlyThrough()
        assert inst.platform.position[0] == pytest.approx(halfway)
