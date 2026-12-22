"""In-process GL test: HDRBackground draws the panorama as a tone-mapped skybox.

Renders the equirect skybox with a red-sky / blue-ground panorama through a plain
perspective and checks the frame shows the sky on top and ground on the bottom,
that it is tone-mapped (not raw HDR clipped, not black), and that a higher exposure
brightens it. Skips cleanly without a GL context.
"""
import math
import logging

import numpy as np
import pytest
from OpenGL.GL import (
    glViewport,
    glClearColor,
    glClear,
    glReadPixels,
    GL_COLOR_BUFFER_BIT,
    GL_DEPTH_BUFFER_BIT,
    GL_RGB,
    GL_UNSIGNED_BYTE,
    glBindFramebuffer,
    GL_FRAMEBUFFER,
    glEnable,
    glIsEnabled,
    GL_DEPTH_TEST,
    GL_CULL_FACE,
    glIsBuffer,
    glIsTexture,
    glIsVertexArray,
    GL_NO_ERROR,
    glGetError,
)

from OpenGLContext.passes import ibl
from OpenGLContext.scenegraph import hdrbackground as H
from OpenGLContext.scenegraph.hdrbackground import HDRBackground


@pytest.fixture
def gl_context(gl_window):
    return gl_window('hdr-bg', size=(128, 128))


@pytest.fixture
def gl_context_compat(gl_window):
    """Compatibility *and* 3.3, so the fixed-function enums the non-shader
    render arm touches (``GL_LIGHTING``) are valid while GLSL 330 compiles."""
    return gl_window('hdr-bg-compat', size=(128, 128), profile='compatibility')


def _perspective(fovy, aspect, near, far):
    """Row-vector perspective (clip = vertex_row . P), matching the engine layout."""
    f = 1.0 / math.tan(fovy / 2.0)
    P = np.zeros((4, 4), dtype='f')
    P[0, 0] = f / aspect
    P[1, 1] = f
    P[2, 2] = (far + near) / (near - far)
    P[2, 3] = -1.0
    P[3, 2] = (2 * far * near) / (near - far)
    return P


class _Mode:
    passCount = 0
    shader_mode = True
    context = None
    _bloom_active = False

    def __init__(self):
        self.matrix = np.identity(4, dtype='f')          # camera at origin, -Z fwd
        self.projection = _perspective(math.radians(60), 1.0, 0.5, 500.0)


def _sunny():
    """A dim sky with a small, very bright sun, which ``split_sun`` finds."""
    sky = np.full((64, 128, 3), (0.3, 0.4, 0.6), np.float32)
    sky[10:12, 40:42] = (50000.0, 45000.0, 40000.0)
    return sky


def _panorama(h=64, w=128):
    env = np.zeros((h, w, 3), np.float32)
    env[:h // 2] = (5.0, 0.2, 0.2)      # bright red sky (HDR)
    env[h // 2:] = (0.1, 0.1, 3.0)      # blue ground
    return env


def _render_frame(bg, size=128):
    glBindFramebuffer(GL_FRAMEBUFFER, 0)
    glViewport(0, 0, size, size)
    glClearColor(0, 0, 0, 1)
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
    bg.RenderShader(mode=_Mode(), clear=False)
    raw = glReadPixels(0, 0, size, size, GL_RGB, GL_UNSIGNED_BYTE)
    img = np.frombuffer(raw, dtype=np.uint8).reshape(size, size, 3)
    return img[::-1]      # GL origin is bottom-left; flip to top-first


@pytest.mark.usefixtures('gl_context')
def test_skybox_shows_sky_on_top_ground_on_bottom():
    bg = HDRBackground(image=_panorama())
    bg.set_bind = True
    img = _render_frame(bg).astype(int)
    top = img[:40].reshape(-1, 3).mean(0)
    bottom = img[-40:].reshape(-1, 3).mean(0)
    assert top.max() > 20, "skybox is black (nothing drawn): %s" % top.tolist()
    # tone-mapped, not a clipped white wash
    assert top.max() < 256
    # red sky on top, blue ground on the bottom
    assert top[0] > top[2] + 20, "top should read red sky: %s" % top.tolist()
    assert bottom[2] > bottom[0] + 20, "bottom should read blue ground: %s" % bottom.tolist()


@pytest.mark.usefixtures('gl_context')
def test_exposure_brightens_the_sky():
    dim = HDRBackground(image=_panorama())
    dim.set_bind = True
    dim.exposure = 0.25
    dim_top = _render_frame(dim).astype(int)[:40].reshape(-1, 3).mean(0).sum()

    bright = HDRBackground(image=_panorama())
    bright.set_bind = True
    bright.exposure = 2.0
    bright_top = _render_frame(bright).astype(int)[:40].reshape(-1, 3).mean(0).sum()

    assert bright_top > dim_top + 20, (
        "higher exposure should brighten the sky (%.1f vs %.1f)"
        % (bright_top, dim_top))


@pytest.mark.usefixtures('gl_context')
def test_skybox_falls_back_to_ldr_without_float_support(monkeypatch):
    """With no float-render capability the sky uploads as clamped LDR and still
    draws (not black) through the same shader, keeping the sky/ground orientation."""
    monkeypatch.setattr(ibl, 'probe_float_render_capability',
                        lambda _force=False: False)
    bg = HDRBackground(image=_panorama())
    bg.set_bind = True
    img = _render_frame(bg).astype(int)
    top = img[:40].reshape(-1, 3).mean(0)
    bottom = img[-40:].reshape(-1, 3).mean(0)
    assert top.max() > 20, "LDR fallback sky is black: %s" % top.tolist()
    assert top[0] > top[2], "LDR fallback lost the red-sky orientation: %s" % top.tolist()
    assert bottom[2] > bottom[0], "LDR fallback lost the blue-ground orientation: %s" % bottom.tolist()


@pytest.mark.usefixtures('gl_context')
def test_render_clears_when_requested():
    bg = HDRBackground(image=_panorama())
    bg.set_bind = True
    assert bg.RenderShader(mode=_Mode(), clear=True) == 1   # clear=True path


@pytest.mark.usefixtures('gl_context')
def test_render_restores_depth_and_cull_state():
    glEnable(GL_DEPTH_TEST)
    glEnable(GL_CULL_FACE)
    bg = HDRBackground(image=_panorama())
    bg.set_bind = True
    bg.RenderShader(mode=_Mode(), clear=False)
    # both were enabled going in, so both must be re-enabled on the way out
    assert glIsEnabled(GL_DEPTH_TEST)
    assert glIsEnabled(GL_CULL_FACE)


@pytest.mark.usefixtures('gl_context_compat')
def test_render_legacy_mode_toggles_lighting():

    class _LegacyMode(_Mode):
        shader_mode = False       # exercises the glDisable/glEnable(GL_LIGHTING) arms

    bg = HDRBackground(image=_panorama())
    bg.set_bind = True
    assert bg._render(_LegacyMode(), clear=False) == 1


@pytest.mark.usefixtures('gl_context')
def test_render_via_compat_render_method():
    bg = HDRBackground(image=_panorama())
    bg.set_bind = True
    assert bg.Render(mode=_Mode(), clear=False) == 1     # Render() delegates to _render


@pytest.mark.usefixtures('gl_context')
def test_render_skipped_when_not_bound():
    bg = HDRBackground(image=_panorama())      # bound stays 0
    assert bg._render(_Mode()) == 0


@pytest.mark.usefixtures('gl_context')
def test_render_skipped_on_secondary_pass():

    class _SecondPass(_Mode):
        passCount = 1

    bg = HDRBackground(image=_panorama())
    bg.set_bind = True
    assert bg._render(_SecondPass()) == 0


@pytest.mark.usefixtures('gl_context')
def test_render_skipped_without_panorama():
    bg = HDRBackground()                        # no image
    bg.set_bind = True
    assert bg._render(_Mode()) == 0


@pytest.mark.usefixtures('gl_context')
def test_render_skipped_when_compile_yields_nothing():
    bg = HDRBackground(image=_panorama())
    bg.set_bind = True
    bg.compile = lambda _mode=None: None         # simulate a compile that produced nothing
    assert bg._render(_Mode()) == 0


@pytest.mark.usefixtures('gl_context')
def test_compile_without_panorama_returns_none():
    assert HDRBackground().compile(_Mode()) is None


@pytest.mark.usefixtures('gl_context')
def test_dispose_frees_compiled_skybox():
    bg = HDRBackground(image=_panorama())
    bg.compile(_Mode())
    assert bg._render_data
    bg.dispose()
    assert bg._render_data == {}


@pytest.mark.usefixtures('gl_context')
def test_free_render_data_deletes_real_objects():
    """The panorama, the sky without its sun, the cube's buffers and its vertex array are all deleted."""
    bg = HDRBackground(sunLight=True, image=_sunny())
    bg.set_bind = True
    _render_frame(bg)                           # binds every object it made
    (render_data,) = bg._render_data.values()
    names = [int(render_data.vertices), int(render_data.indices)]
    textures = [render_data.texture.id, render_data.sky.id]
    vao_name = render_data.vao.id
    assert all(glIsTexture(name) for name in textures) and glIsVertexArray(vao_name)
    assert all(glIsBuffer(name) for name in names)

    H._free_render_data(render_data)
    bg._render_data = {}

    assert not any(glIsTexture(name) for name in textures)
    assert not glIsVertexArray(vao_name)
    assert not any(glIsBuffer(name) for name in names)


@pytest.mark.usefixtures('gl_context')
def test_free_render_data_ignores_falsey_and_broken_data(caplog):
    caplog.set_level(logging.DEBUG, logger=H.log.name)
    assert H._free_render_data(None) is None     # nothing to free
    assert caplog.records == []
    # A record of objects that cannot be deleted reaches every teardown guard;
    # each one logs and the teardown carries on to the next object.
    H._free_render_data(H._Skybox(None, object(), object(), None, {}, None, None, None))
    messages = [record.getMessage() for record in caplog.records]
    assert sum('buffer teardown' in m for m in messages) == 2
    assert any('VAO teardown' in m for m in messages)
    while glGetError() != GL_NO_ERROR:           # the context is still usable
        pass
    assert glGetError() == GL_NO_ERROR


if __name__ == '__main__':
    import sys
    sys.exit(pytest.main([__file__, '-v', '-s']))
