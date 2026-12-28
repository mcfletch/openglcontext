"""A Texture's GL texture is deleted when the object is collected, in the context that made it."""
import gc
import threading

import pytest

from OpenGLContext.render import backend as render_backend
from OpenGLContext.testing.glcontext import api_unavailable, hidden_window
from OpenGLContext.texture import Texture


@pytest.fixture(params=['gl', 'gles'])
def backend(request):
    reason = api_unavailable(request.param)
    if reason:
        pytest.skip(reason)
    with hidden_window('texture-lifetime', size=(32, 32), api=request.param):
        yield render_backend.current_gl()


def _exists(backend, name):
    return bool(backend.resource_kit.api.glIsTexture(name))


def test_a_collected_texture_is_deleted_by_the_next_texture_made(backend):
    texture = Texture()
    name = texture.gpu.id
    texture.bind()
    assert _exists(backend, name)
    del texture
    gc.collect()
    Texture()
    assert not _exists(backend, name)


def test_a_texture_collected_on_another_thread_is_deleted_in_its_own_context(backend):
    texture = Texture()
    name = texture.gpu.id
    texture.bind()
    holder = [texture]
    del texture

    def collect():
        holder.clear()
        gc.collect()

    thread = threading.Thread(target=collect)
    thread.start()
    thread.join()
    assert _exists(backend, name), 'a thread with no context cannot delete it'
    Texture()
    assert not _exists(backend, name)


def test_a_texture_deleted_by_hand_is_not_deleted_again(backend):
    texture = Texture()
    texture.bind()
    name = texture.gpu.id
    texture.gpu.delete()
    del texture
    gc.collect()
    assert Texture().gpu.id
    assert not _exists(backend, name)
