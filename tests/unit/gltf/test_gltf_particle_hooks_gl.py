"""A fire tagged in a file really burns (GL, PBR core).

A document carrying nothing but an empty node and an ``OGLC_hook`` tag saying
``fire`` is loaded and drawn for a second of frames; the flame is there, warm
and above where the node stands. The same document with the tag left unread
draws nothing there. No application code registers anything -- the kind ships
bound.

What the tag makes is asserted without a window in
``test_gltf_particle_hooks.py``; this is the claim that needs one.
"""
import os
import subprocess
import sys

import pytest

from OpenGLContext.testing.plugin import skip_if_child_had_no_context

# desktop GL is what this module reads and counts
pytestmark = pytest.mark.usefixtures('desktop_gl')

DRIVER = r'''
import os, sys
os.environ['OPENGLCONTEXT_PROFILE'] = 'core'
os.environ['OPENGLCONTEXT_BACKEND'] = 'glfw'
os.environ['OPENGLCONTEXT_RENDERER'] = 'pbr'
os.environ['OPENGLCONTEXT_DISABLE_FPS_DISPLAY'] = '1'
os.environ['OPENGLCONTEXT_NO_VSYNC'] = '1'
os.environ['OPENGLCONTEXT_HIDDEN'] = '1'
os.environ['OPENGLCONTEXT_GLTF_HOOKS'] = sys.argv[1]
try:
    import glfw
    import numpy as np
    from OpenGL import GL as gl
    from OpenGLContext.render.immediate import read_pixels_rgb
    from OpenGLContext import testingcontext
    from OpenGLContext.events import systemtime
    from OpenGLContext.loaders import gltf
    from OpenGLContext.loaders.gltf.writer import SceneNode, write_glb
    from OpenGLContext.scenegraph.basenodes import sceneGraph, Viewpoint
    from OpenGLContext.video.clock import FixedStepClock

    # A second of flame in thirty frames, whatever the machine's speed.
    systemtime.setTimeSource(FixedStepClock(fps=30))
    scene = gltf.load_gltf(write_glb(SceneNode(
        name='torch', hook={'kind': 'fire', 'seed': 7})))

    Base = testingcontext.getInteractive()

    class V(Base):
        def OnInit(self):
            self.scene = scene
            self.sg = sceneGraph(children=[
                Viewpoint(position=(0, 1.0, 5.0)),
                scene.group,
            ])

    v = V(size=(160, 160))
    v.deferRedraw = True
    try:
        glfw.swap_interval(0)
    except Exception:
        pass
except BaseException as e:
    import traceback; traceback.print_exc()
    sys.stderr.write('NOGL %r\n' % (e,))
    from OpenGLContext.testing.plugin import NO_CONTEXT_STATUS
    os._exit(NO_CONTEXT_STATUS)

try:
    for _ in range(30):
        glfw.poll_events()
        v.OnDraw(force=1)
        systemtime.timeSource().advance()
    width, height = v.getViewPort()
    raw = read_pixels_rgb(0, 0, width, height).tobytes()
    image = np.frombuffer(raw, np.uint8).reshape(height, width, 3).astype(int)
    warm = (image[..., 0] > 120) & (image[..., 0] > image[..., 2] + 60)
    sys.stdout.write('%d\n' % int(warm.sum()))
    sys.stdout.flush()
    os._exit(0)
except BaseException:
    import traceback; traceback.print_exc()
    os._exit(2)
'''


def _warm_pixels(hooks_on):
    proc = subprocess.run([sys.executable, '-c', DRIVER, '1' if hooks_on else '0'],
                          capture_output=True, text=True, timeout=180,
                          env=dict(os.environ))
    skip_if_child_had_no_context(proc.returncode, proc.stderr)
    assert proc.returncode == 0, proc.stderr
    return int(proc.stdout.strip().splitlines()[-1])


def test_a_tagged_empty_burns():
    assert _warm_pixels(hooks_on=True) > 150


def test_the_same_file_with_tags_unread_does_not():
    assert _warm_pixels(hooks_on=False) == 0


#: One large still particle whose sprite is red above and blue below, drawn
#: offscreen through EGL where the platform is Linux, in the window system's own
#: window elsewhere; prints the mean height in the frame of each colour.
ORIENTATION = r'''
import os, sys, base64, io
os.environ['OPENGLCONTEXT_PROFILE'] = 'core'
os.environ['OPENGLCONTEXT_RENDERER'] = 'pbr'
os.environ['OPENGLCONTEXT_DISABLE_FPS_DISPLAY'] = '1'
try:
    import numpy as np
    from PIL import Image
    from OpenGLContext.render.immediate import read_pixels_rgb
    from OpenGLContext import testingcontext
    from OpenGLContext.loaders import gltf
    from OpenGLContext.loaders.gltf.writer import SceneNode, write_glb
    from OpenGLContext.scenegraph.basenodes import sceneGraph, Viewpoint

    picture = Image.new('RGBA', (16, 16), (0, 0, 255, 255))
    picture.paste((255, 0, 0, 255), (0, 0, 16, 8))
    stream = io.BytesIO()
    picture.save(stream, format='PNG')
    sprite = 'data:image/png;base64,' + base64.b64encode(stream.getvalue()).decode('ascii')
    scene = gltf.load_gltf(write_glb(SceneNode(name='card', hook={
        'kind': 'fire', 'texture': sprite, 'upright': True, 'rate': 0, 'burst': 1, 'prewarm': 0.1,
        'lifetime': 30, 'lifetimeVariation': 0, 'speed': 0, 'gravity': [0, 0, 0], 'spin': 0,
        'size': 2, 'endSize': 2, 'sizeVariation': 0, 'color': [1, 1, 1], 'endColor': [1, 1, 1],
        'alpha': 1, 'endAlpha': 1, 'blending': 'alpha'})))

    Base = testingcontext.getInteractive()

    class V(Base):
        def OnInit(self):
            self.sg = sceneGraph(children=[Viewpoint(position=(0, 0, 4.0)), scene.group])

    v = V(size=(120, 120))
    v.deferRedraw = True
except BaseException as e:
    import traceback; traceback.print_exc()
    sys.stderr.write('NOGL %r\n' % (e,))
    from OpenGLContext.testing.plugin import NO_CONTEXT_STATUS
    os._exit(NO_CONTEXT_STATUS)

try:
    for _ in range(3):
        v.OnDraw(force=1)
    width, height = v.getViewPort()
    image = np.frombuffer(read_pixels_rgb(0, 0, width, height).tobytes(), np.uint8).reshape(height, width, 3).astype(int)
    red = (image[..., 0] > 120) & (image[..., 2] < 80) & (image[..., 1] < 80)
    blue = (image[..., 2] > 120) & (image[..., 0] < 80) & (image[..., 1] < 80)
    rows = np.arange(height)[:, None] * np.ones(width)
    sys.stdout.write('%d %d %f %f\n' % (red.sum(), blue.sum(), rows[red].mean() if red.any() else -1, rows[blue].mean() if blue.any() else -1))
    sys.stdout.flush()
    os._exit(0)
except BaseException:
    import traceback; traceback.print_exc()
    os._exit(2)
'''


def _orientation_environment(platform: str) -> dict[str, str]:
    """The environment of the orientation child: surfaceless EGL on Linux, this process's own elsewhere."""
    if not platform.startswith('linux'):
        return dict(os.environ)
    environment = {key: value for key, value in os.environ.items() if key not in ('DISPLAY', 'WAYLAND_DISPLAY')}
    environment.update(EGL_PLATFORM='surfaceless', OPENGLCONTEXT_BACKEND='egl', PYOPENGL_PLATFORM='egl')
    return environment


def test_a_platform_without_egl_is_not_asked_for_it():
    environment = _orientation_environment('win32')
    assert environment == dict(os.environ)
    assert _orientation_environment('linux')['PYOPENGL_PLATFORM'] == 'egl'


def test_an_upright_sprite_from_inside_the_document_is_drawn_the_right_way_up():
    environment = _orientation_environment(sys.platform)
    proc = subprocess.run([sys.executable, '-c', ORIENTATION], capture_output=True, text=True, timeout=180, env=environment)
    skip_if_child_had_no_context(proc.returncode, proc.stderr)
    assert proc.returncode == 0, proc.stderr
    red, blue, red_height, blue_height = (float(v) for v in proc.stdout.strip().splitlines()[-1].split())
    assert red > 200 and blue > 200, (red, blue, proc.stderr[-2000:])
    # rows are read from the bottom of the frame
    assert red_height > blue_height
