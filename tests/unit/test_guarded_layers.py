"""Optional layers that fail are reported once and not tried again."""
from types import SimpleNamespace

import numpy as np
import pytest

from OpenGLContext.audio import scene as audioscene
from OpenGLContext.passes import _flat, mirrorprobe, mirrorprobetextures, probegridpass, selectionbuffers, shadowmap
from OpenGLContext.passes.device import overlayrenderer, probegridbuffers
from vrml.vrml97 import nodetypes
from OpenGLContext.testing.layers import check_failing_layer


class _Audible(_flat.FlatPass):
    zones = zoneTable = None


def test_scene_audio():
    flat = object.__new__(_Audible)
    flat.paths = {nodetypes.Auditory: ['a sound']}
    check_failing_layer(lambda: flat.renderAudio(None), audioscene, 'update')


def _grid():
    return SimpleNamespace(counts=(1, 1, 1), visibility_tiles=None, version=1, layout=None,
                           coefficients=np.zeros((1, 9, 3), 'f'), changes_since=lambda version: None)


def test_probe_grid_textures():
    textures, node = probegridpass.ProbeGridTextures(), _grid()
    check_failing_layer(lambda: textures.ensure(node), textures, '_upload_all')
    assert textures.ensure(node) is False


def test_probe_grid_buffer():
    buffers, node = probegridbuffers.GridBuffers(SimpleNamespace()), _grid()
    check_failing_layer(lambda: buffers.ensure(node), buffers.device, 'create_buffer')
    assert buffers.ensure(node) is False


def test_overlay_program():
    device = SimpleNamespace(api='webgpu', create_sampler=None)
    overlay = overlayrenderer.DeviceOverlayRenderer(16, device)
    check_failing_layer(overlay._buildProgram, device, 'create_sampler')


def test_overlay_font():
    overlay = overlayrenderer.DeviceOverlayRenderer(16, SimpleNamespace(api='webgpu'))
    check_failing_layer(overlay._buildFont, overlayrenderer, 'DeviceFont')


def test_mirror_probe_pictures(monkeypatch):
    monkeypatch.setattr(mirrorprobe, 'image_for', lambda key: np.zeros((2, 2, 3), np.float16))
    pictures = mirrorprobetextures.MirrorProbePictures()
    check_failing_layer(lambda: pictures.bind('a probe'), mirrorprobetextures.MirrorProbePictures, '_upload')


def test_a_refused_shadow_map_is_asked_for_once(monkeypatch, caplog):
    asked = []

    def refuse(*args, **named):
        asked.append(args)
        raise RuntimeError('the driver refuses')

    monkeypatch.setattr(shadowmap, '_depth_texture', refuse)
    monkeypatch.setattr(shadowmap.immediate, 'set_seamless_cube_maps', lambda enabled: True)
    for held, sizes in ((shadowmap.ShadowMapArray(64, 2), (64, 2)), (shadowmap.ShadowMapCube(64), (64,)),
                        (shadowmap.ShadowMapCubeArray(64, 2), (64, 2))):
        del asked[:]
        caplog.clear()
        assert [held._ensure(*sizes) for _frame in range(3)] == [None] * 3
        assert len(asked) == 1
        assert len(caplog.records) == 1
        held._ensure(32, *sizes[1:])
        assert len(asked) == 2                  # another size is another request


@pytest.mark.parametrize('kind,ensure', [(selectionbuffers.SelectionFBO, '_ensure_initialized'),
                                         (selectionbuffers.SelectionBufferFBO, 'ensure_size')])
def test_a_refused_selection_target_is_asked_for_once(monkeypatch, kind, ensure):
    asked = []

    def refuse(*args, **named):
        asked.append(args)
        raise RuntimeError('the driver refuses')

    monkeypatch.setattr(selectionbuffers, '_target_texture', refuse)
    held = kind()
    assert [getattr(held, ensure)(8, 8) for _frame in range(3)] == [False] * 3
    assert len(asked) == 1
    getattr(held, ensure)(16, 16)
    assert len(asked) == 2
