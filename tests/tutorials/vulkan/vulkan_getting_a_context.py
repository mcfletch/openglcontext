#! /usr/bin/env python
'''=Getting a Vulkan Context=

The :doc:`getting_a_context </tutorials/core_context/getting_a_context>`
tutorial opens a window with a teapot in it, drawn through OpenGL. This tutorial
opens the same window and draws the same teapot through Vulkan, by changing one
line of the definition: ``'api': 'vulkan'``.

Everything above that line is the same program. The scenegraph, the nodes, the
materials, the lights, the navigation and the events belong to the engine and do
not know which graphics API draws them; the *render API* is the layer underneath
that makes the frame. A Vulkan context draws on a Vulkan 1.3 device that the
engine finds, with the same physically based shaders the other APIs use, and
presents the frames to the window through a swapchain.

Vulkan needs a driver and the Vulkan loader. On a machine without a GPU,
Mesa's ``lavapipe`` draws in software, and the engine uses it when it is the only
device there is.
'''
from OpenGLContext.context import Context as BaseContext
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Background, DirectionalLight, PhysicalMaterial, Shape, Teapot, sceneGraph,
)

'''
The scene is the one from the OpenGL tutorial: a red metal teapot with a clear
coat over it, a grey background and one light.
'''


class TestContext(BaseContext):
    """A teapot, drawn through Vulkan"""

    def OnInit(self):
        super().OnInit()
        self.sg = sceneGraph(
            children=[
                Shape(
                    geometry=Teapot(),
                    appearance=Appearance(material=PhysicalMaterial(
                        baseColor=(.95, 0, 0),
                        metallic=1.0,
                        clearcoat=1.0,
                    )),
                ),
                Background(skyColor=(.2, .2, .2)),
                DirectionalLight(direction=(-1, -1, -1)),
            ]
        )
        '''The window system a context opened is ``self.windowsystem``. Its device is
        the Vulkan device, and the device says which GPU it is. The same line on an
        OpenGL context would name the driver's renderer.'''
        print('drawing on', self.windowsystem.device.description)


if __name__ == "__main__":
    '''The definition names the API. ``'vulkan'`` is the whole difference from
    the OpenGL tutorial: there is no ``profile``, because a Vulkan device has
    no profiles to choose between.'''
    TestContext.ContextMainLoop(definition={
        'api': 'vulkan',
        'size': [1280, 720],
        'title': 'Hello Vulkan World',
    })

'''The API can be named outside the program too, for a run of a program that does
not say, with ``OPENGLCONTEXT_API``::

    $ OPENGLCONTEXT_API=vulkan python getting_a_context.py

Three more variables help while developing:

* ``OPENGLCONTEXT_VULKAN_ADAPTER`` chooses the device: ``software`` for lavapipe,
  ``hardware`` for a GPU, or part of a device's name.
* ``OPENGLCONTEXT_VULKAN_VALIDATION=1`` turns on the Khronos validation layer,
  which checks every Vulkan call the engine makes and collects its complaints in
  ``windowsystem.device.messages``.
* ``OPENGLCONTEXT_BACKEND`` chooses the toolkit the window comes from, as it does
  for OpenGL: ``glfw`` (the default), ``pygame``, ``qt``, ``wx`` or ``tk``.
  :doc:`vulkan_in_a_toolkit` places a Vulkan view in a Tk application.
'''
