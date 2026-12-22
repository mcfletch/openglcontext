"""Textures an upload thread made and set up, taken by the render thread.

``ImageTexture.compile`` on the render thread takes a prepared texture as it
is: the pixels are stored, the mipmaps made and the sampler set. The frame is
the one the texture draws with no preparation.
"""
import gc
import io
import threading
import types

import numpy as np
import pytest
from OpenGL.GL import glIsTexture
from PIL import Image

from OpenGLContext import contextresources, texture
from OpenGLContext.gpuupload import UploadThread
from OpenGLContext.scenegraph import imagetexture
from OpenGLContext.scenegraph.appearance import Appearance
from OpenGLContext.scenegraph.imagetexture import ImageTexture, prepare_textures
from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_depth_prepass import _quad

ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0', 'OPENGLCONTEXT_INSTANCING': '0'}


@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


def _image_texture(seed):
    pixels = (np.random.RandomState(seed).rand(32, 32, 3) * 255).astype(np.uint8)
    data = io.BytesIO()
    Image.fromarray(pixels, 'RGB').save(data, 'PNG')
    node = ImageTexture()
    node.loadFromData(data.getvalue(), url='texture%d.png' % seed)
    return node


def _scene():
    """Four quads, each with a texture of its own"""
    textures = [_image_texture(seed) for seed in range(4)]
    children = []
    for index, node in enumerate(textures):
        look = Appearance(material=PhysicalMaterial(baseTexture=node))
        children.append(basenodes.Shape(geometry=_quad(x=-1.2 + 0.8 * index, half=0.35), appearance=look))
    return children, textures


@pytest.fixture
def made(monkeypatch):
    """The threads that stored pixels in a texture and set its sampler"""
    stored, sampled = [], []
    real_store = texture.Texture.store
    real_sampler = imagetexture.apply_sampler

    def store(self, *arguments, **named):
        stored.append(threading.get_ident())
        return real_store(self, *arguments, **named)

    def sampler(*arguments, **named):
        sampled.append(threading.get_ident())
        return real_sampler(*arguments, **named)

    monkeypatch.setattr(texture.Texture, 'store', store)
    monkeypatch.setattr(imagetexture, 'apply_sampler', sampler)
    return stored, sampled


def _uploads(context):
    shared = context.windowsystem.sharedContext()
    assert shared is not None
    return UploadThread(shared, parent=context.windowsystem.glHandle())


def _frame(context):
    for _ in range(3):
        context.OnDraw(force=1)
    return drawn_image(context)


def test_prepared_textures_are_drawn_as_the_frame_unprepared_ones_are(core):
    children, _textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        plain = _frame(context)
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            assert prepare_textures(textures, context.textureCache, uploads) == 4
            prepared = _frame(context)
        finally:
            uploads.close()
    assert np.array_equal(prepared, plain)
    assert len(np.unique(plain.reshape(-1, 3), axis=0)) > 100     # noise textures were drawn, not a clear colour


def test_the_render_thread_stores_and_samples_no_prepared_texture(core, made):
    stored, sampled = made
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            prepare_textures(textures, context.textureCache, uploads)
            assert len(stored) == 4 and len(sampled) == 4
            _frame(context)
        finally:
            uploads.close()
    assert len(stored) == 4 and len(sampled) == 4
    assert threading.get_ident() not in stored + sampled


def test_unprepared_textures_are_stored_and_sampled_on_the_render_thread(core, made):
    stored, sampled = made
    children, _textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        _frame(context)
    assert set(stored + sampled) == {threading.get_ident()}


def test_a_texture_is_prepared_once(core, made):
    stored, _sampled = made
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            prepare_textures(textures, context.textureCache, uploads)
            assert prepare_textures(textures, context.textureCache, uploads) == 0
        finally:
            uploads.close()
    assert len(stored) == 4


def test_a_node_with_no_image_is_left_alone(core):
    children, textures = _scene()
    textures.append(ImageTexture())
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            assert prepare_textures(textures, context.textureCache, uploads) == 4
        finally:
            uploads.close()


def test_a_texture_prepared_for_another_cache_is_not_taken(core, made):
    stored, _sampled = made
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            prepare_textures(textures, context.textureCache, uploads)
        finally:
            uploads.close()
        for node in textures:
            node._prepared.cache = object()
        _frame(context)
    assert len(stored) == 8
    assert stored.count(threading.get_ident()) == 4


def test_a_taken_texture_is_not_held_by_its_node_beyond_the_compile(core):
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            prepare_textures(textures, context.textureCache, uploads)
        finally:
            uploads.close()
        _frame(context)
    assert all(node._prepared is None for node in textures)


def test_the_textures_an_upload_thread_made_are_the_windows_once_it_closes(core):
    """The thread's context is gone, and the driver hands its address to the next one."""
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            prepare_textures(textures, context.textureCache, uploads)
        finally:
            uploads.close()
        window = contextresources.context_key()
        held = [node._prepared.texture for node in textures]
        assert [list(each._texture_names.by_context) for each in held] == [[window]] * 4


def test_a_job_made_for_textures_prepares_them_when_it_runs_and_not_before(core):
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            job = imagetexture.texture_job(textures, context.textureCache)
            assert all(node._prepared is None for node in textures)
            assert uploads.submit(job).result() == 4
            assert all(node._prepared is not None for node in textures)
        finally:
            uploads.close()


def test_a_texture_prepared_from_an_image_is_not_taken_once_the_node_has_another(core, made):
    stored, _sampled = made
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            prepare_textures(textures, context.textureCache, uploads)
        finally:
            uploads.close()
        prepared = [node._prepared.texture for node in textures]
        replaced = _image_texture(99).image
        textures[0].image = replaced
        taken = textures[0]._taken(types.SimpleNamespace(context=context))
        untouched = textures[1]._taken(types.SimpleNamespace(context=context))
    assert taken is None
    assert untouched is prepared[1]


def test_names_made_on_the_upload_thread_are_not_left_with_its_context(core):
    """The upload thread's context ends with it, and a later one may be given its handle: what was made there is
    the window's, which shares it, and nothing is left to be deleted in the later context."""
    children, textures = _scene()
    with scene_context(children, size=(96, 96), environment=ENVIRONMENT) as context:
        window = contextresources.context_key()
        uploads = _uploads(context)
        try:
            prepare_textures(textures, context.textureCache, uploads)
            ended = uploads.run(contextresources.context_key)
        finally:
            uploads.close()
        assert ended != window
        made = [node._prepared.texture for node in textures]
        held = [each._texture_names for each in made]
        assert [set(each.by_context) for each in held] == [{window}] * len(made)
        names = [each.gpu.id for each in made]
        assert all(glIsTexture(name) for name in names)
        del made, held, textures, children
        context.sg = basenodes.sceneGraph(children=[])
        context.textureCache = type(context.textureCache)()
        gc.collect()
        assert not texture._TEXTURES._orphans.get(ended)
