"""HDRBackground node: IBL registration + async load logic (headless).

Verifies that installing a panorama registers it as the IBL probe environment,
that clearing it de-registers, that a local .hdr decodes through loadBackground,
and that the node is discoverable as a bound Background by the render pass.
"""
import numpy as np
import pytest

from OpenGLContext import contextresources
from OpenGLContext.scenegraph.hdrbackground import HDRBackground
from OpenGLContext.passes import ibl
import OpenGLContext.loaders.resolver as resolver
import OpenGLContext.scenegraph.hdrbackground as H
from OpenGLContext.loaders import background
from tests.helpers.hdr_loader import encode_new_rle, encode_flat
from vrml.vrml97 import nodetypes
from vrml.x3d import binding


@pytest.fixture(autouse=True)
def _clear_env():
    ibl.set_equirect_env(None)
    yield
    ibl.set_equirect_env(None)


def _panorama(h=16, w=32):
    env = np.zeros((h, w, 3), np.float32)
    env[:h // 2] = (4.0, 0.5, 0.5)     # bright sky
    env[h // 2:] = (0.1, 0.2, 0.1)     # dark ground
    return env


def test_construct_with_image_registers_ibl_env():
    bg = HDRBackground(image=_panorama())
    assert bg._equirect is not None
    got = ibl.get_equirect_env()
    assert got is not None and got.shape == (16, 32, 3)


def test_set_image_none_clears_ibl_env():
    bg = HDRBackground(image=_panorama())
    assert ibl.get_equirect_env() is not None
    bg.setImage(None)
    assert bg._equirect is None
    assert ibl.get_equirect_env() is None


def test_load_background_from_local_hdr(tmp_path):
    src = _panorama(16, 32)
    p = tmp_path / "sky.hdr"
    p.write_bytes(encode_new_rle(src))
    bg = HDRBackground()
    bg.loadBackground(str(p))          # synchronous call (no thread)
    assert bg._equirect is not None
    assert bg._equirect.shape == (16, 32, 3)
    # top (sky) is brighter than bottom (ground) -> orientation preserved
    assert bg._equirect[0].mean() > bg._equirect[-1].mean()
    assert ibl.get_equirect_env() is not None


def test_bad_url_leaves_env_unregistered(tmp_path):
    bg = HDRBackground()
    bg.loadBackground(str(tmp_path / "does-not-exist.hdr"))
    assert bg._equirect is None
    assert ibl.get_equirect_env() is None


def test_is_a_background_node():
    bg = HDRBackground(image=_panorama())
    assert isinstance(bg, nodetypes.Background)
    # carries the fields the pass reads
    bg.set_bind = True
    assert binding.bound(bg) is bg
    assert hasattr(bg, 'RenderShader') and hasattr(bg, 'Render')


def test_url_field_assignment_triggers_load(tmp_path):
    """Assigning .url loads in the background; waiting for it installs the panorama."""
    p = tmp_path / "viaurl.hdr"
    p.write_bytes(encode_flat(_panorama(8, 16)))
    bg = HDRBackground()
    bg.url = [str(p)]
    assert background.wait_for_idle(20), "the panorama never loaded"
    assert bg._equirect is not None
    assert ibl.get_equirect_env() is not None


if __name__ == '__main__':
    import sys
    sys.exit(pytest.main([__file__, '-v']))


def test_setimage_defers_stale_render_data_for_gl_thread():
    """A superseded panorama's GL objects are queued (not deleted off-thread).

    setImage can run on the async loader thread, so it must not call glDelete;
    the previous compiled skybox is handed to _stale_render_data for the GL
    thread to free on the next render/drain (else each env change leaks it).
    The queue carries the context each set of objects belongs to, since a name
    means nothing outside the context that issued it."""
    bg = HDRBackground(image=_panorama())
    key = contextresources.context_key()
    sentinel = ("tex", "vbo", "ibo", "prog", {}, "vao")
    bg._render_data = {key: sentinel}
    bg.setImage(_panorama())                 # swap to a new panorama
    assert bg._render_data == {}
    assert bg._stale_render_data == [(key, sentinel)]

    # Draining frees each queued item exactly once and empties the queue.
    freed = []
    orig = H._free_render_data
    H._free_render_data = lambda rd: freed.append(rd)
    try:
        bg._drain_stale_render_data()
    finally:
        H._free_render_data = orig
    assert freed == [sentinel]
    assert bg._stale_render_data == []


def test_setimage_none_also_defers_stale_render_data():
    bg = HDRBackground(image=_panorama())
    key = contextresources.context_key()
    sentinel = ("tex", "vbo", "ibo", "prog", {}, "vao")
    bg._render_data = {key: sentinel}
    bg.setImage(None)                        # clear
    assert bg._render_data == {}
    assert bg._stale_render_data == [(key, sentinel)]


def test_deleting_url_clears_the_panorama(tmp_path):
    """`del bg.url` runs the field's fdel, which clears the installed image."""
    p = tmp_path / "todelete.hdr"
    p.write_bytes(encode_flat(_panorama(8, 16)))
    bg = HDRBackground()
    bg.url = [str(p)]                        # stores the field value, queues the load
    assert background.wait_for_idle(20), "the panorama never loaded"
    assert bg._equirect is not None
    del bg.url                               # HDRURLField.fdel -> setImage(None)
    assert bg._equirect is None
    assert ibl.get_equirect_env() is None


def test_setimage_redraws_live_contexts():
    """Each live context reference that resolves is asked to redraw; dead ones
    (weakref returning None) are skipped."""
    redrawn = []

    class _Ctx:
        def triggerRedraw(self, flag):
            redrawn.append(flag)

    live = _Ctx()
    bg = HDRBackground()
    bg.setImage(_panorama(), contexts=[lambda: live, lambda: None])
    assert redrawn == [1]                     # live redrawn once, dead one skipped


def test_load_background_http_url_fetches_to_cache(tmp_path, monkeypatch):
    """An http(s) url is fetched to the asset cache before decoding."""
    cached = tmp_path / "remote.hdr"
    cached.write_bytes(encode_flat(_panorama(8, 16)))
    calls = []

    def _fake_fetch(url):
        calls.append(url)
        return str(cached)

    monkeypatch.setattr(resolver, 'fetch_to_cache', _fake_fetch)
    bg = HDRBackground()
    bg.loadBackground("https://example.test/sky.hdr")
    assert calls == ["https://example.test/sky.hdr"]   # took the http branch
    assert bg._equirect is not None


class _OtherBackground:
    """A bound background with no panorama of its own."""


def test_a_panorama_goes_when_another_background_is_bound():
    sky = HDRBackground(image=_panorama())
    assert ibl.get_equirect_env() is not None
    ibl.follow_background(_OtherBackground())
    assert ibl.get_equirect_env() is None
    ibl.follow_background(sky)
    assert ibl.get_equirect_env() is not None


def test_no_background_leaves_no_background_panorama():
    HDRBackground(image=_panorama())
    ibl.follow_background(None)
    assert ibl.get_equirect_env() is None


def test_the_bound_hdr_background_replaces_the_others_panorama():
    first = HDRBackground(image=_panorama())
    second = HDRBackground(image=_panorama(8, 16))
    ibl.follow_background(first)
    assert ibl.get_equirect_env().shape == (16, 32, 3)
    ibl.follow_background(second)
    assert ibl.get_equirect_env().shape == (8, 16, 3)


def test_an_application_panorama_stays_under_other_backgrounds():
    ibl.set_equirect_env(_panorama())
    ibl.follow_background(_OtherBackground())
    assert ibl.get_equirect_env() is not None


def test_following_the_same_background_again_keeps_the_probe_built():
    sky = HDRBackground(image=_panorama())
    ibl.follow_background(sky)
    generation = ibl.equirect_env_generation()
    ibl.follow_background(sky)
    assert ibl.equirect_env_generation() == generation


def test_the_pass_draws_the_bound_background_and_the_environment_follows_it():
    from types import SimpleNamespace

    from vrml.vrml97 import nodetypes

    from OpenGLContext.passes._flat import FlatPass

    sky = HDRBackground(image=_panorama())
    ibl.follow_background(sky)
    assert ibl.get_equirect_env() is not None
    drawn = []

    class Plain(HDRBackground):
        def RenderShader(self, mode=None, clear=True):
            drawn.append('plain')

    plain = Plain()
    path = _Path([plain])
    flat = FlatPass.__new__(FlatPass)
    flat.currentBackground = lambda: path
    flat.paths = {nodetypes.Background: [path]}
    flat.shaderBackgroundRender(SimpleNamespace(quaternion=SimpleNamespace(
        matrix=lambda dtype: np.identity(4, 'f'))), None)
    assert drawn == ['plain'] and ibl.get_equirect_env() is None
    del sky


class _Path(list):
    """A path to a node, in the world's coordinates."""

    def transformMatrix(self, **_):
        return np.identity(4, 'f')


def _sunny(h=64, w=128):
    """A dim sky with a small, very bright sun near the top of it."""
    env = np.full((h, w, 3), (0.3, 0.4, 0.6), np.float32)
    env[10:12, 40:42] = (50000.0, 45000.0, 40000.0)
    return env


class TestTheSunOfThePanorama:
    """With ``sunLight`` the panorama's sun lights the scene as a directional light, and the sky without it as the environment."""

    def test_without_sun_light_the_whole_panorama_is_the_environment(self):
        image = _sunny()
        bg = HDRBackground(image=image)
        assert ibl.get_equirect_env().max() == pytest.approx(50000.0)
        assert bg.sun is None and bg.sunLightNode() is None

    def test_with_sun_light_the_sky_without_its_sun_is_the_environment(self):
        bg = HDRBackground(sunLight=True, image=_sunny())
        assert ibl.get_equirect_env().max() < 1.0
        assert bg.panorama is ibl.get_equirect_env()
        assert bg._equirect.max() == pytest.approx(50000.0)      # the sky drawn keeps its sun

    def test_the_sun_is_a_directional_light_shining_from_it(self):
        bg = HDRBackground(sunLight=True, image=_sunny())
        light = bg.sunLightNode(intensity=2.0)
        assert light.direction == pytest.approx(-bg.sun.direction)
        assert light.intensity == pytest.approx(2.0 * bg.sun.illuminance)
        assert light.color == pytest.approx(bg.sun.colour)
        assert light.shadows

    def test_a_panorama_with_no_sun_lights_as_it_is(self):
        image = _panorama()
        bg = HDRBackground(sunLight=True, image=image)
        assert bg.sun is None and bg.sunLightNode() is None
        assert bg.panorama is bg._equirect

    def test_turning_sun_light_on_after_the_load_takes_the_sun_out(self):
        bg = HDRBackground(image=_sunny())
        assert bg.sun is None
        bg.sunLight = True
        assert bg.sun is not None and bg.panorama.max() < 1.0
        ibl.follow_background(bg)
        assert ibl.get_equirect_env().max() < 1.0

    def test_a_new_panorama_is_searched_for_its_own_sun(self):
        bg = HDRBackground(sunLight=True, image=_sunny())
        first = bg.sun
        moved = _sunny()
        moved[10:12, 40:42] = 0.3
        moved[20:22, 90:92] = 50000.0
        bg.setImage(moved)
        assert bg.sun is not None and not np.allclose(bg.sun.direction, first.direction)
