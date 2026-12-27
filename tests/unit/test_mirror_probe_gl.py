"""A mirror with a probe reflects the probe, not a second draw of the scene (GL, PBR core).

The room is the one of ``test_planar_mirror_gl``: a mirror on the far wall, and a red
box behind the camera that only a live reflection can show. A probe of green with a blue
+Z face stands for the surroundings: the ray from the camera leaves the mirror towards
+Z, so a mirror reading the probe shows blue where one reading a live view shows red.
"""
import numpy as np
import pytest

glfw = pytest.importorskip("glfw")

from OpenGLContext.passes import mirrorprobe, renderpass
from OpenGLContext.scenegraph.reflector import PlanarReflector
from tests.unit.glrender import base_env, frames_of
from OpenGLContext.scenegraph import basenodes
from tests.unit.test_planar_mirror_gl import SIZE, _mirror, _red, _room


@pytest.fixture
def env(monkeypatch):
    base_env(monkeypatch, OPENGLCONTEXT_SHADOWS='0', OPENGLCONTEXT_INSTANCE_MIN='999',
             OPENGLCONTEXT_SHADER_FEATURES='planar-reflection')
    mirrorprobe.PROBES.clear()
    yield monkeypatch
    mirrorprobe.PROBES.clear()


def _faces(size=8, plus_z=(0.0, 0.0, 1.0), others=(0.0, 1.0, 0.0)):
    faces = np.zeros((6, size, size, 3), np.float32)
    faces[:] = others
    faces[4] = plus_z
    return faces


def _middle(frame, box=12):
    height, width = frame.shape[:2]
    patch = frame[height // 2 - box:height // 2 + box, width // 2 - box:width // 2 + box]
    return patch.reshape(-1, patch.shape[-1])[:, :3].astype(float).mean(axis=0)


def _probed(faces=None, **reflector):
    key = mirrorprobe.register(_faces() if faces is None else faces)
    return _mirror(reflector=PlanarReflector(probe=key, **reflector))


def test_a_mirror_shows_its_probe_where_it_would_show_a_live_view(render_scene, env):
    frame = frames_of(render_scene, _room(_probed()), frames=3, size=SIZE)[-1]
    red, green, blue = _middle(frame)
    assert blue > 120 and blue > green + 60 and red < 60
    assert _red(frame) == 0


def test_a_mirror_with_a_probe_is_drawn_no_view_of_the_scene(render_scene, env):
    frames_of(render_scene, _room(_probed()), frames=3, size=SIZE)
    assert renderpass.FLAT.stats.mirrorViews == 0


def test_a_mirror_with_a_probe_is_drawn_live_where_probes_are_switched_off(render_scene, env):
    env.setenv('OPENGLCONTEXT_MIRROR_PROBES', '0')
    frame = frames_of(render_scene, _room(_probed()), frames=3, size=SIZE)[-1]
    assert _red(frame) > 300
    assert renderpass.FLAT.stats.mirrorViews > 0


def test_a_mirror_whose_probe_is_not_held_is_drawn_live(render_scene, env):
    mirror = _mirror(reflector=PlanarReflector(probe='probe:nothing'))
    frame = frames_of(render_scene, _room(mirror), frames=3, size=SIZE)[-1]
    assert _red(frame) > 300


def test_the_probe_is_read_by_the_ray_and_not_the_mirror_only(render_scene, env):
    """The camera moved aside sees the +Z face still: the ray leaves the plane towards +Z."""
    frame = frames_of(render_scene, _room(_probed(probeExtent=(20.0, 20.0, 20.0),
                                                   probeCentre=(0.0, 0.0, 10.0))),
                      frames=3, size=SIZE)[-1]
    assert _middle(frame)[2] > 100


def test_the_box_the_probe_is_projected_on_moves_what_a_pixel_shows(render_scene, env):
    """A +Z face half red and half blue: where the ray meets a nearby box is not where it meets a far one."""
    faces = _faces()
    faces[4, :, :4] = (1.0, 0.0, 0.0)
    faces[4, :, 4:] = (0.0, 0.0, 1.0)

    def shown(extent):
        mirrorprobe.PROBES.clear()
        return frames_of(render_scene, _room(_probed(faces, probeExtent=extent)), frames=3, size=SIZE)[-1]

    left, right = shown((0.0, 0.0, 0.0)), shown((4.0, 4.0, 4.0))
    assert not np.array_equal(left, right)


def test_a_scene_with_no_probe_draws_as_it_did(render_scene, env):
    frame = frames_of(render_scene, _room(), frames=3, size=SIZE)[-1]
    assert _red(frame) > 300


def test_a_probe_is_read_with_every_optional_part_of_the_program_compiled_in(render_scene, env):
    """A probe takes no sampler of its own, so there is none for a full program to be short of."""
    env.setenv('OPENGLCONTEXT_SHADER_FEATURES', 'all')
    frame = frames_of(render_scene, _room(_probed()), frames=3, size=SIZE)[-1]
    red, green, blue = _middle(frame)
    assert blue > 120 and blue > green + 60 and red < 60


def test_a_mirror_with_no_probe_beside_one_with_a_probe_still_shows_the_scene(render_scene, env):
    """The probe takes the place of the reflection atlas for its own draws, and the atlas comes back after them."""
    wide_red = basenodes.Transform(translation=(0.0, 0.0, 14.0), children=[basenodes.Shape(
        geometry=basenodes.Box(size=(60.0, 15.0, 1.0)),
        appearance=basenodes.Appearance(material=basenodes.Material(
            diffuseColor=(1.0, 0.0, 0.0), emissiveColor=(1.0, 0.0, 0.0))))])
    scene = [basenodes.Viewpoint(position=(0.0, 0.0, 6.0)), basenodes.NavigationInfo(headlight=False),
             basenodes.DirectionalLight(direction=(0.0, -1.0, 0.0)), wide_red,
             _mirror(x=-3.0, size=4.0, reflector=PlanarReflector(probe=mirrorprobe.register(_faces()))),
             _mirror(x=3.0, size=4.0)]
    frame = frames_of(render_scene, scene, frames=4, size=(2 * SIZE[0], SIZE[1]))[-1]
    height, width = frame.shape[:2]
    left = frame[height // 2 - 6:height // 2 + 6, int(width * 0.36) - 6:int(width * 0.36) + 6, :3].astype(float).mean(axis=(0, 1))
    right = frame[height // 2 - 6:height // 2 + 6, int(width * 0.64) - 6:int(width * 0.64) + 6, :3].astype(float).mean(axis=(0, 1))
    assert left[2] > 100 and left[0] < 60            # the probed mirror: the probe's blue
    assert right[0] > 100 and right[2] < 60          # the other: the red box behind the camera


def test_a_probe_is_uploaded_once_and_given_back_with_the_pass(render_scene, env):
    frames_of(render_scene, _room(_probed()), frames=4, size=SIZE)
    pictures = renderpass.FLAT.mirrors.probe_pictures
    assert pictures is not None and len(pictures) == 1
    renderpass.FLAT.disposeResources()
    assert renderpass.FLAT.mirrors.probe_pictures is None


# --- the textures a pass holds the probes in ----------------------------------

def _unit_holds():
    from OpenGLContext.passes.reflection import REFLECTION_UNIT
    from OpenGLContext.render import resources
    from OpenGLContext.render.device import TextureKind
    resources.select_texture_unit(REFLECTION_UNIT)
    try:
        return resources.bound_texture(TextureKind.TEXTURE_2D)
    finally:
        resources.select_texture_unit(0)


def test_a_probe_takes_the_reflection_unit_and_gives_it_back(gl_context):
    from OpenGLContext.passes.mirrorprobetextures import MirrorProbePictures
    mirrorprobe.PROBES.clear()
    pictures = MirrorProbePictures()
    try:
        key = mirrorprobe.register(_faces())
        assert _unit_holds() == 0
        levels = pictures.bind(key)
        assert levels == 4 and pictures.current == key and _unit_holds() != 0
        assert pictures.bind(key) == levels
        pictures.restore()
        assert pictures.current is None and _unit_holds() == 0
    finally:
        pictures.release()
        mirrorprobe.PROBES.clear()


def test_a_probe_nothing_registered_is_not_bound(gl_context):
    from OpenGLContext.passes.mirrorprobetextures import MirrorProbePictures
    pictures = MirrorProbePictures()
    assert pictures.bind('probe:nothing') is None
    assert pictures.current is None and len(pictures) == 0


def test_the_pictures_kept_are_the_most_recently_bound(gl_context, monkeypatch):
    from OpenGLContext.passes import mirrorprobetextures
    mirrorprobe.PROBES.clear()
    monkeypatch.setattr(mirrorprobetextures, 'KEPT', 2)
    pictures = mirrorprobetextures.MirrorProbePictures()
    try:
        keys = [mirrorprobe.register(_faces(4, others=(0.0, shade, 0.0))) for shade in (0.1, 0.2, 0.3)]
        for key in keys:
            pictures.bind(key)
        assert len(pictures) == 2
        assert pictures.current == keys[2]
    finally:
        pictures.release()
        mirrorprobe.PROBES.clear()
