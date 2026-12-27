"""A probe is captured from the scene: six faces of what stands round a point (GL, PBR core).

A glowing box stands on each axis, a different colour each, so the face a colour lands on says
the capture follows the order GL numbers a cube's faces in, and that a lookup in the capture reads
what a camera would see in that direction.
"""
import numpy as np
import pytest

glfw = pytest.importorskip("glfw")

from OpenGLContext.passes import mirrorprobe
from OpenGLContext.passes.mirrorprobecapture import bake_mirror_probes
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.scenegraph.hdrbackground import HDRBackground
from tests.unit.glrender import base_env
from tests.unit.test_planar_mirror_gl import _box

COLOURS = {'+x': (1.0, 0.0, 0.0), '-x': (0.0, 1.0, 0.0), '+y': (0.0, 0.0, 1.0),
           '-y': (1.0, 1.0, 0.0), '+z': (0.0, 1.0, 1.0), '-z': (1.0, 0.0, 1.0)}
AXES = {'+x': (1, 0, 0), '-x': (-1, 0, 0), '+y': (0, 1, 0), '-y': (0, -1, 0), '+z': (0, 0, 1), '-z': (0, 0, -1)}


def _scene(origin=(0.0, 0.0, 0.0)):
    boxes = []
    for name, axis in AXES.items():
        where = np.asarray(origin) + 8.0 * np.asarray(axis)
        boxes.append(basenodes.Transform(translation=tuple(where), children=[basenodes.Shape(
            geometry=basenodes.Box(size=(6.0, 6.0, 6.0)),
            appearance=basenodes.Appearance(material=basenodes.Material(
                diffuseColor=COLOURS[name], emissiveColor=COLOURS[name])))]))
    return [basenodes.NavigationInfo(headlight=False)] + boxes


@pytest.fixture
def captured(render_scene, monkeypatch):
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_SHADER_FEATURES='planar-reflection')
    context = render_scene(_scene(), frames=2, size=(64, 64)).context
    return bake_mirror_probes(context, [(0.0, 0.0, 0.0)], size=16, frames_before=1)[0]


def test_a_capture_is_six_square_faces_of_finite_radiance(captured):
    assert captured.shape == (6, 16, 16, 3)
    assert np.isfinite(captured).all() and captured.min() >= 0.0


@pytest.mark.parametrize('name', list(AXES))
def test_each_face_holds_what_stands_on_its_axis(captured, name):
    seen = mirrorprobe.cube_lookup(captured, AXES[name])
    wanted = np.asarray(COLOURS[name])
    assert np.all(seen[wanted > 0] > 0.5)
    assert np.all(seen[wanted == 0] < 0.25)


@pytest.mark.parametrize('exposure', ['0.5', '1.0', '2.0'])
def test_the_exposure_the_camera_shoots_with_is_not_in_the_capture(render_scene, monkeypatch, exposure):
    """An emissive 1 is about 1.3 with the sky's light on it, whatever the exposure: not 0.67 or 2.7."""
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_SHADER_FEATURES='planar-reflection')
    monkeypatch.setenv('OPENGLCONTEXT_EXPOSURE', exposure)
    context = render_scene(_scene(), frames=2, size=(64, 64)).context
    faces = bake_mirror_probes(context, [(0.0, 0.0, 0.0)], size=16, frames_before=1)[0]
    assert 1.0 < mirrorprobe.cube_lookup(faces, AXES['+x'])[0] < 1.7


def test_a_probe_is_taken_from_the_point_asked_for(render_scene, monkeypatch):
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_SHADER_FEATURES='planar-reflection')
    context = render_scene(_scene(origin=(40.0, 0.0, 0.0)), frames=2, size=(64, 64)).context
    far, near = bake_mirror_probes(context, [(0.0, 0.0, 0.0), (40.0, 0.0, 0.0)], size=16, frames_before=1)
    assert mirrorprobe.cube_lookup(near, AXES['+x'])[0] > 0.5
    assert mirrorprobe.cube_lookup(far, AXES['-x']).max() < 0.25


def test_a_mirror_shows_the_scene_its_probe_was_captured_from(render_scene, monkeypatch):
    """The capture, through the file, read by a mirror: a ray leaving towards +Z meets the +Z face's box."""
    from OpenGLContext.scenegraph.reflector import PlanarReflector
    from tests.unit.test_planar_mirror_gl import SIZE, _mirror, _room
    from tests.unit.glrender import frames_of
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_INSTANCE_MIN='999',
             OPENGLCONTEXT_SHADER_FEATURES='planar-reflection')
    context = render_scene(_scene(), frames=2, size=(64, 64)).context
    faces = bake_mirror_probes(context, [(0.0, 0.0, 0.0)], size=16, frames_before=1)[0]
    key = mirrorprobe.register(mirrorprobe.decode(mirrorprobe.encode(faces)))
    mirror = _mirror(reflector=PlanarReflector(probe=key))
    frame = frames_of(render_scene, _room(mirror), frames=3, size=SIZE)[-1]
    height, width = frame.shape[:2]
    red, green, blue = frame[height // 2, width // 2, :3].astype(int)
    assert green > 150 and blue > 150 and red < 80          # the +Z box is cyan


def _sunny_sky():
    """A dim sky with a small, very bright sun high in it, which ``split_sun`` finds."""
    sky = np.full((64, 128, 3), (0.3, 0.4, 0.6), np.float32)
    sky[10:12, 40:42] = (50000.0, 45000.0, 40000.0)
    return sky


@pytest.mark.parametrize('sun_light', [False, True])
def test_a_capture_holds_the_sky_without_the_sun_the_scene_is_lit_by(render_scene, monkeypatch, sun_light):
    """A capture is the light of surfaces: with ``sunLight`` the panorama's sun lights them as a directional light, so the sky
    the capture holds is the one without the sun, as the environment is."""
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0')
    scene = [basenodes.NavigationInfo(headlight=False), HDRBackground(sunLight=sun_light, image=_sunny_sky())]
    context = render_scene(scene, frames=2, size=(64, 64)).context
    faces = bake_mirror_probes(context, [(0.0, 0.0, 0.0)], size=32, frames_before=1)[0]
    if sun_light:
        assert faces.max() < 10.0, faces.max()
        assert np.median(faces) > 0.1
    else:
        assert faces.max() > 1000.0, faces.max()


def test_setting_sun_light_after_the_sky_is_drawn_takes_the_sun_out_of_the_next_capture(render_scene, monkeypatch):
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0')
    background = HDRBackground(image=_sunny_sky())
    context = render_scene([basenodes.NavigationInfo(headlight=False), background], frames=2, size=(64, 64)).context
    assert bake_mirror_probes(context, [(0.0, 0.0, 0.0)], size=32, frames_before=1)[0].max() > 1000.0
    background.sunLight = True
    assert bake_mirror_probes(context, [(0.0, 0.0, 0.0)], size=32, frames_before=1)[0].max() < 10.0


def _served(context, flat, **named):
    """A depth request for the origin, the frames it took and its answer."""
    request = flat.zoneStage.requestMirrorProbe((0.0, 0.0, 0.0), 16, depth=True, **named)
    frames = 0
    while not request.settled and frames < 12:
        context.OnDraw(force=1)
        frames += 1
    return request, frames


def test_a_capture_drawn_two_faces_a_frame_is_the_one_drawn_whole(render_scene, monkeypatch):
    from OpenGLContext.passes import renderpass
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_SHADER_FEATURES='planar-reflection')
    context = render_scene(_scene(), frames=2, size=(64, 64)).context
    flat = renderpass.current_pass()
    whole, whole_frames = _served(context, flat)
    sliced, sliced_frames = _served(context, flat, faces_per_serve=2)
    assert (whole_frames, sliced_frames) == (1, 3)
    assert sliced.faces.shape == whole.faces.shape == (6, 16, 16, 3)
    assert sliced.faces == pytest.approx(whole.faces, abs=1e-4)
    assert sliced.depth.stacked() == pytest.approx(whole.depth.stacked(), abs=1e-5)
    assert (sliced.depth.near, sliced.depth.far) == (whole.depth.near, whole.depth.far)


def test_a_capture_drawn_over_several_frames_sums_the_time_it_took(render_scene, monkeypatch):
    from OpenGLContext.passes import renderpass
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_SHADER_FEATURES='planar-reflection')
    context = render_scene(_scene(), frames=2, size=(64, 64)).context
    flat = renderpass.current_pass()
    request = flat.zoneStage.requestMirrorProbe((0.0, 0.0, 0.0), 16, depth=True, faces_per_serve=3)
    context.OnDraw(force=1)
    after_one = request.seconds
    assert not request.settled and after_one > 0.0
    context.OnDraw(force=1)
    assert request.settled and request.seconds > after_one


def test_a_capture_drawn_in_slices_through_the_shared_draw_is_the_one_drawn_whole(render_scene, monkeypatch):
    from OpenGLContext.passes import renderpass
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_SHADER_FEATURES='planar-reflection')
    context = render_scene(_scene(), frames=2, size=(64, 64)).context
    flat = renderpass.current_pass()
    asked = []
    drawn = flat.zoneStage.drawCubeBatch

    def spy(centres, size, frames, lighting, depths=None, faces=range(6)):
        found = drawn(centres, size, frames, lighting, depths, faces)
        asked.append((list(faces), found is not None))
        return found

    monkeypatch.setattr(flat.zoneStage, 'drawCubeBatch', spy)
    whole, _ = _served(context, flat)
    sliced, sliced_frames = _served(context, flat, faces_per_serve=4)
    if not all(answered for _faces, answered in asked):
        pytest.skip('the driver does not share a submission across views')
    assert [faces for faces, _answered in asked] == [[0, 1, 2, 3, 4, 5], [0, 1, 2, 3], [4, 5]]
    assert sliced_frames == 2
    assert sliced.faces == pytest.approx(whole.faces, abs=1e-4)
    assert sliced.depth.stacked() == pytest.approx(whole.depth.stacked(), abs=1e-5)
