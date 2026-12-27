"""Screenshots and the auto-exit capture of a context that draws with WebGPU."""

import numpy as np
import pytest
from PIL import Image

from OpenGLContext import capture
from OpenGLContext.scenegraph import basenodes
from OpenGLContext.testing.glcontext import api_unavailable
from OpenGLContext.testing.scenes import drawn_image, scene_context
from tests.unit import webgpu_scenes as scenes


@pytest.fixture(autouse=True)
def webgpu_is_available():
    reason = api_unavailable('webgpu')
    if reason:
        pytest.skip(reason)


def scene():
    return [scenes.sun(), scenes.lit(basenodes.Sphere(radius=1.8))]


def read_png(path):
    return np.asarray(Image.open(path).convert('RGB')).astype(int)


class TestReadingTheFrame:
    def test_the_back_buffer_of_a_webgpu_context_is_its_frame(self):
        with scene_context(scene(), size=(40, 30), api='webgpu', ibl='off') as context:
            shown = drawn_image(context).astype(int)
            pixels, width, height = capture.read_back_buffer(context=context)
        assert (width, height) == (40, 30)
        assert pixels.shape == (30, 40, 3)
        assert (pixels.astype(int) == shown).all()

    def test_a_png_is_written_from_it(self, tmp_path):
        with scene_context(scene(), size=(40, 30), api='webgpu', ibl='off') as context:
            shown = drawn_image(context).astype(int)
            assert capture.capture_to_png(str(tmp_path / 'shot.png'), context=context)
        assert (read_png(tmp_path / 'shot.png') == shown).all()


class TestTheScreenshotKey:
    def test_a_screenshot_saves_the_frame(self, tmp_path):
        with scene_context(scene(), size=(40, 30), api='webgpu', ibl='off') as context:
            shown = drawn_image(context).astype(int)
            assert context.OnSaveImage(template=str(tmp_path / 'key-%(count)04i.png')) == (40, 30)
        assert (read_png(tmp_path / 'key-0001.png') == shown).all()

    def test_the_key_asks_and_the_next_frame_is_saved(self, tmp_path):
        with scene_context(scene(), size=(40, 30), api='webgpu', ibl='off') as context:
            context.screenshotTemplate = str(tmp_path / 'asked-%(count)04i.png')
            drawn_image(context)
            context.requestScreenshot()
            shown = drawn_image(context).astype(int)
        assert (read_png(tmp_path / 'asked-0001.png') == shown).all()


class TestTheAutoExitCapture:
    def test_the_last_frame_is_written_under_the_name_given(self, tmp_path, monkeypatch):
        monkeypatch.setenv('OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME', 'webgpu_scene')
        with scene_context(scene(), size=(40, 30), api='webgpu', ibl='off') as context:
            drawn_image(context)
            context.captureRun.directory = str(tmp_path)
            context._autoExitDraw()
            shown = context.windowsystem.readFrame().astype(int)
        assert (read_png(tmp_path / 'webgpu_scene.png') == shown).all()
        assert read_png(tmp_path / 'webgpu_scene.png').any()


SCRIPT = '''
import sys
from OpenGLContext import testingcontext
from OpenGLContext.contextdefinition import ContextDefinition
from OpenGLContext.scenegraph import basenodes
from vrml.vrml97.scenegraph import SceneGraph

Base = testingcontext.getInteractive()


class Demo(Base):
    contextDefinition = ContextDefinition(api='webgpu', windowsystem='webgpu', size=(40, 30), ibl='off')
    test_name = 'demo_scene'

    def OnInit(self):
        self.sg = basenodes.sceneGraph(children=[
            basenodes.DirectionalLight(direction=(-1, -1, -1)),
            basenodes.Shape(
                appearance=basenodes.Appearance(material=basenodes.Material(diffuseColor=(0.8, 0.2, 0.1))),
                geometry=basenodes.Sphere(radius=1.8))])


if __name__ == '__main__':
    Demo.ContextMainLoop()
'''


class TestTheLoop:
    def test_a_bounded_run_draws_its_frames_and_writes_the_last(self, tmp_path):
        import os
        import subprocess
        import sys

        script = tmp_path / 'demo.py'
        script.write_text(SCRIPT)
        environment = dict(os.environ, OPENGLCONTEXT_AUTO_EXIT_FRAMES='3',
                           OPENGLCONTEXT_AUTO_EXIT_CAPTURE_DIR=str(tmp_path),
                           OPENGLCONTEXT_AUTO_EXIT_CAPTURE_NAME='looped')
        done = subprocess.run([sys.executable, str(script)], env=environment, cwd=str(tmp_path),
                              capture_output=True, text=True, timeout=120)
        assert done.returncode == 0, done.stderr[-2000:]
        picture = read_png(tmp_path / 'looped.png')
        assert picture.shape == (30, 40, 3)
        assert picture[..., 0].max() > 100, 'the sphere is drawn'
