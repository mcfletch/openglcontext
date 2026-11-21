"""What the WebGPU pass does with a scene frame by frame."""

import logging

import numpy as np
import pytest

from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def drawn(children, frames=2, **definition):
    with scene_context(children, size=(48, 48), api='webgpu', ibl='off', **definition) as context:
        for _ in range(frames):
            image = drawn_image(context)
    return image


def test_an_empty_scene_is_the_clear_colour():
    assert not drawn([]).any()


def test_a_shape_with_no_geometry_draws_nothing():
    assert not drawn([scenes.sun(), basenodes.Shape()]).any()


class TestMeshes:
    def test_a_meshs_buffers_are_kept_while_its_geometry_is_unchanged(self):
        box = basenodes.Box(size=(2, 2, 2))
        with scene_context([scenes.sun(), scenes.lit(box)], size=(32, 32), api='webgpu') as context:
            drawn_image(context)
            held = context._webgpuPass._meshes[box]
            drawn_image(context)
            assert context._webgpuPass._meshes[box] is held

    def test_a_changed_geometry_is_uploaded_again_and_drawn_at_its_new_size(self):
        box = basenodes.Box(size=(1, 1, 1))
        with scene_context([scenes.sun(), scenes.lit(box)], size=(48, 48), api='webgpu') as context:
            small = drawn_image(context)
            held = context._webgpuPass._meshes[box]
            box.size = (3, 3, 3)
            large = drawn_image(context)
            assert context._webgpuPass._meshes[box] is not held
        assert int(large.any(axis=2).sum()) > 2 * int(small.any(axis=2).sum())

    def test_a_changed_texture_is_uploaded_again(self):
        texture = basenodes.PixelTexture(image=[1, 1, 3, 0xFF0000])
        appearance = basenodes.Appearance(material=basenodes.Material(), texture=texture)
        shape = basenodes.Shape(appearance=appearance, geometry=basenodes.Box(size=(3, 3, 3)))
        with scene_context([scenes.sun(), shape], size=(48, 48), api='webgpu') as context:
            red = drawn_image(context)
            texture.image = [1, 1, 3, 0x0000FF]
            blue = drawn_image(context)
        centre = (24, 24)
        assert red[centre][0] > red[centre][2]
        assert blue[centre][2] > blue[centre][0]


class TestWhatItCannotDraw:
    def test_a_geometry_of_no_triangles_is_skipped_without_an_error_and_what_else_is_there_is_drawn(self, caplog):
        lines = basenodes.Shape(geometry=basenodes.Arc2D(radius=1.5))
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            image = drawn([scenes.sun(), lines, scenes.lit(basenodes.Sphere(radius=1.8))])
        assert image.any()
        assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
        said = [r for r in caplog.records if 'Arc2D' in r.getMessage()]
        assert len(said) == 1, 'said once, not every frame'

    def test_wide_lines_are_drawn_one_pixel_and_said_once(self, caplog):
        lines = scenes.solid_lines()[0]
        lines.appearance.lineProperties = basenodes.LineProperties(
            applied=True, linewidthScaleFactor=4.0)
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            image = drawn([lines], frames=3)
        assert image.any()
        said = [r for r in caplog.records if 'line width' in r.getMessage()]
        assert len(said) == 1

    def test_image_based_light_that_is_asked_for_is_said_not_drawn_once(self, caplog):
        with caplog.at_level(logging.INFO, logger='OpenGLContext'):
            with scene_context(scenes.box(), size=(32, 32), api='webgpu', ibl='analytic') as context:
                drawn_image(context)
                drawn_image(context)
        said = [r for r in caplog.records if 'image-based light' in r.getMessage()]
        assert len(said) == 1


def test_a_shape_that_fails_is_logged_and_the_rest_of_the_frame_is_drawn(monkeypatch, caplog):
    from OpenGLContext.passes import webgpupass

    real = webgpupass.WebGPUPass.draw_for
    broken = basenodes.Box(size=(9, 9, 9))

    def sometimes(self, device, shape, model_view):
        if shape.geometry is broken:
            raise RuntimeError('this shape cannot be prepared')
        return real(self, device, shape, model_view)

    monkeypatch.setattr(webgpupass.WebGPUPass, 'draw_for', sometimes)
    with caplog.at_level(logging.ERROR, logger='OpenGLContext'):
        image = drawn([scenes.sun(), scenes.lit(broken), scenes.lit(basenodes.Sphere(radius=1.8))])
    assert image.any()
    assert any('could not be prepared' in r.getMessage() for r in caplog.records)


def test_a_context_given_a_new_device_starts_its_resources_again():
    with scene_context(scenes.box(), size=(32, 32), api='webgpu') as context:
        drawn_image(context)
        pass_ = context._webgpuPass
        first_pipelines = dict(pass_._pipelines)
        assert first_pipelines
        pass_._forget(object())
        assert pass_._pipelines == {} and len(pass_._meshes) == 0
        assert pass_._pipelines is not first_pipelines


def test_the_gl_context_is_never_needed():
    from OpenGL import platform

    with scene_context(scenes.box(), size=(32, 32), api='webgpu') as context:
        drawn_image(context)
        assert not platform.PLATFORM.GetCurrentContext()
        assert np.asarray(context.windowsystem.readFrame()).any()
