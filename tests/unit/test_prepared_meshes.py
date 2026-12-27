"""Meshes whose buffers an upload thread made, drawn by the render thread.

The render thread makes a prepared mesh's vertex array and binds its buffers;
it makes and fills none. The frame is the one the mesh draws with no
preparation.
"""
import threading

import numpy as np
import pytest

from OpenGLContext.gpuupload import UploadThread
from OpenGLContext.render import backend as render_backend
from OpenGLContext.scenegraph import pbrmesh
from OpenGLContext.scenegraph.pbrmesh import PBRMesh
from OpenGLContext.testing.glcontext import profile_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit.test_repeat_draw import _scene

ENVIRONMENT = {'OPENGLCONTEXT_RENDERER': 'pbr', 'OPENGLCONTEXT_DEPTH_PREPASS': '0', 'OPENGLCONTEXT_INSTANCING': '0'}


@pytest.fixture
def core():
    refused = profile_unavailable('core')
    if refused:
        pytest.skip(refused)


@pytest.fixture
def counted(monkeypatch):
    """The threads that put data in a buffer: each array buffer the meshes make is counted as it copies"""
    copies = []
    kit = render_backend.current_gl().resource_kit
    base = kit.array_buffer_class

    class Counting(base):  # type: ignore[valid-type,misc]  # the class vbo.VBO resolved to
        def copy_data(self):
            if not self.copied:
                copies.append(threading.get_ident())
            return super().copy_data()

    monkeypatch.setattr(kit, 'array_buffer_class', Counting)
    return copies


def _uploads(context):
    shared = context.windowsystem.sharedContext()
    assert shared is not None
    return UploadThread(shared, parent=context.windowsystem.glHandle())


def _meshes(scene):
    meshes = [shape.geometry for shape in scene]
    for mesh in meshes:
        mesh.static = True
    return meshes


def _frame(context):
    for _ in range(3):
        context.OnDraw(force=1)
    return drawn_image(context)


def test_a_prepared_mesh_is_drawn_as_the_frame_an_unprepared_one_is(core):
    scene = _scene()
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT) as context:
        plain = _frame(context)
    scene = _scene()
    meshes = _meshes(scene)
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            PBRMesh.prepare(meshes, uploads)
            prepared = _frame(context)
        finally:
            uploads.close()
    assert np.array_equal(prepared, plain)


def test_the_render_thread_fills_no_buffer_of_a_prepared_mesh(core, counted):
    scene = _scene()
    meshes = _meshes(scene)
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            PBRMesh.prepare(meshes, uploads)
            made = len(counted)
            assert made >= len(meshes) * 3
            _frame(context)
        finally:
            uploads.close()
    assert len(counted) == made
    assert threading.get_ident() not in counted


def test_an_unprepared_mesh_fills_its_buffers_on_the_render_thread(core, counted):
    scene = _scene()
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT) as context:
        _frame(context)
    assert counted
    assert set(counted) == {threading.get_ident()}


def test_buffers_made_in_another_group_of_contexts_are_not_drawn_from(core, counted):
    scene = _scene()
    meshes = _meshes(scene)
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            PBRMesh.prepare(meshes, uploads)
        finally:
            uploads.close()
        for mesh in meshes:
            mesh._prepared.identity = object()
        made = len(counted)
        _frame(context)
    assert len(counted) > made


def test_a_mesh_is_prepared_once(core, counted):
    scene = _scene()
    meshes = _meshes(scene)
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            PBRMesh.prepare(meshes, uploads)
            made = len(counted)
            PBRMesh.prepare(meshes, uploads)
        finally:
            uploads.close()
    assert len(counted) == made


def test_a_mesh_that_deforms_is_left_for_the_render_thread(core, counted):
    scene = _scene()
    meshes = _meshes(scene)
    meshes[0].static = False
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            PBRMesh.prepare(meshes, uploads)
        finally:
            uploads.close()
    assert meshes[0]._prepared is None
    assert all(mesh._prepared is not None for mesh in meshes[1:])


def test_a_job_made_for_meshes_prepares_them_when_it_runs_and_not_before(core):
    scene = _scene()
    meshes = _meshes(scene)
    with scene_context(scene, size=(96, 96), environment=ENVIRONMENT) as context:
        uploads = _uploads(context)
        try:
            job = PBRMesh.prepare_job(meshes)
            assert all(mesh._prepared is None for mesh in meshes)
            assert uploads.submit(job).result() == len(meshes)
            assert all(mesh._prepared is not None for mesh in meshes)
        finally:
            uploads.close()


def test_a_mesh_drawn_again_reads_no_render_option_to_find_its_buffers(core, monkeypatch):
    """The pooling option is asked when a mesh's GPU object is made, not on each draw"""
    from OpenGLContext import renderoptions

    scene = _scene()
    with scene_context(scene, size=(64, 64), environment=ENVIRONMENT) as context:
        _frame(context)
        asked = []
        real = renderoptions.flag
        monkeypatch.setattr(renderoptions, 'flag', lambda *a, **k: asked.append(a[1]) or real(*a, **k))
        mesh = scene[0].geometry
        mesh.static = True
        mode = context.renderPass if hasattr(context, 'renderPass') else context
        mesh._gpu(mode)
        asked.clear()
        for _ in range(5):
            mesh._gpu(mode)
    assert 'drawing.meshPool' not in asked
