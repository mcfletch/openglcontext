#! /usr/bin/env python
'''=Rendering a Vulkan Frame with No Window=

A program that makes pictures (a thumbnail service, a test, a batch of
renders for a movie) needs no window. The ``vulkan`` window system opens a Vulkan
device with no surface, draws into an image it owns, and hands the finished frame
back as an array.

The context is made, the scene is set, the engine draws one frame and the program
reads it. There is no main loop: nothing is waiting for events.
'''
import tempfile
from pathlib import Path

from PIL import Image

from OpenGLContext.context import Context
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Background, DirectionalLight, PhysicalMaterial, Shape, Sphere, Viewpoint, sceneGraph,
)

'''==The scene==

A polished gold sphere on a dark background. ``PhysicalMaterial`` follows glTF's
metallic-roughness model: ``baseColor`` is the metal's colour, ``metallic`` is 1
for a metal and 0 for a dielectric, and ``roughness`` spreads the highlight, from a
mirror at 0 to a matte surface at 1.
'''


def make_scene():
    return sceneGraph(children=[
        Viewpoint(position=(0, 0, 4)),
        Background(skyColor=(0.02, 0.02, 0.03)),
        DirectionalLight(direction=(-1, -1, -1), intensity=3.0),
        Shape(
            geometry=Sphere(radius=1.0),
            appearance=Appearance(material=PhysicalMaterial(
                baseColor=(1.0, 0.71, 0.29), metallic=1.0, roughness=0.15)),
        ),
    ])


'''==The context==

``windowsystem='vulkan'`` names the offscreen Vulkan window system, and
``api='vulkan'`` the API; a window system only runs the APIs it is made for. The
``size`` is the frame's size in pixels.

``OnDraw(force=1)`` draws a frame whether or not anything changed since the last
one. ``readFrame()`` returns what was drawn, as a ``(height, width, 3)`` array of
bytes, top row first. ``releaseWindow()`` gives the device and its memory back.
'''


def render(width=1280, height=720):
    context = Context(api='vulkan', windowsystem='vulkan', size=(width, height))
    try:
        context.sg = make_scene()
        context.OnDraw(force=1)
        return context.windowsystem.readFrame()
    finally:
        context.releaseWindow()


if __name__ == '__main__':
    picture = render()
    path = Path(tempfile.gettempdir()) / 'vulkan_offscreen_frame.png'
    Image.fromarray(picture).save(path)
    print('wrote %dx%d pixels to %s' % (picture.shape[1], picture.shape[0], path))

'''The same program draws on a GPU or on lavapipe. Set
``OPENGLCONTEXT_VULKAN_ADAPTER=software`` for pictures that are the same on every
machine, which is what the engine's own tests do.
'''
