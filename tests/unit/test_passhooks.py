"""What a node asks of its pass through ``render.passhooks``.  No graphics context is opened."""

import pytest

from OpenGLContext.passes import renderpass, texturelayerpass, volumepass
from OpenGLContext.render import passhooks


@pytest.mark.parametrize('name, call', [
    ('_frame_lights', lambda: passhooks.upload_frame_lights(None)),
    ('_geometry_box', lambda: passhooks.geometry_box(None, None)),
    ('_volume_draw', lambda: passhooks.draw_volume(None, None, None, (1.0, 1.0, 1.0), [], None, True)),
    ('_skin_palette', lambda: passhooks.skin_palette(None)),
])
def test_asking_with_nothing_registered_says_what_to_import(monkeypatch, name, call):
    monkeypatch.setattr(passhooks, name, None)
    with pytest.raises(RuntimeError, match=renderpass.__name__):
        call()


def test_the_frame_lights_are_the_volume_passs(monkeypatch):
    seen = []
    monkeypatch.setattr(volumepass, 'upload_frame_lights', seen.append)
    passhooks.upload_frame_lights('mode')
    assert seen == ['mode']


def test_the_box_of_a_geometry_is_the_texture_layer_passs(monkeypatch):
    monkeypatch.setattr(texturelayerpass, 'box_of', lambda geometry, mode: (geometry, mode))
    assert passhooks.geometry_box('geometry', 'mode') == ('geometry', 'mode')


def test_a_volume_is_drawn_by_the_volume_pass(monkeypatch):
    seen = []
    monkeypatch.setattr(volumepass, 'draw', lambda *arguments: seen.append(arguments))
    arguments = ('mode', 'plan', 'voxels', (1.0, 2.0, 3.0), ['texture'], 'matrix', True)
    passhooks.draw_volume(*arguments)
    assert seen == [arguments]
