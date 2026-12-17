#! /usr/bin/env python
'''=A Vulkan View inside a Tk Application=

A game owns its window. A tool (an asset viewer, an editor, a dashboard) puts a
3D view beside buttons, sliders and text, in a window that a GUI toolkit owns.
The engine's window systems for Tk, wxPython, Qt and Pygame each open a Vulkan view
as a widget of that toolkit, so the tool keeps its own widgets and its own event
loop.

This tutorial uses Tk, which ships with Python. The view is a Tk frame made by the
context; the surface Vulkan presents to is that frame's own native window, so the
frame packs, grids and resizes like any other widget, and the swapchain follows its
size. The tutorial puts a slider beside it that changes the material of the
sphere in the view.

The same program with ``windowsystem='wx'``, or ``'qt'`` (the
``OpenGLContext-qt`` package) places the view in a widget of that toolkit. Under
Wayland a wxPython view has to be the only content of its frame, because GTK
draws a frame's widgets into one surface; Tk runs through XWayland and has no such limit.
'''
import tkinter

from OpenGLContext.context import Context
from OpenGLContext.scenegraph.basenodes import (
    Appearance, Background, DirectionalLight, PhysicalMaterial, Shape, Sphere, Viewpoint, sceneGraph,
)

'''==The scene==

A sphere whose ``PhysicalMaterial`` the slider changes. A scenegraph node's fields
are observed: setting ``material.roughness`` tells the engine that the frame is out
of date, and the next iteration of the loop draws it. The program does not ask for
a redraw.
'''
material = PhysicalMaterial(baseColor=(0.8, 0.8, 0.85), metallic=1.0, roughness=0.1)
scene = sceneGraph(children=[
    Viewpoint(position=(0, 0, 4)),
    Background(skyColor=(0.05, 0.05, 0.08)),
    DirectionalLight(direction=(-1, -1, -1), intensity=3.0),
    Shape(geometry=Sphere(radius=1.0), appearance=Appearance(material=material)),
])

'''==The application==

The application makes its own ``Tk`` root and the widgets around the view. The
context takes the frame it is to sit in as ``parent``, and ``context.window`` is
then a plain ``tkinter.Frame`` to pack like any other.
'''


def build_application():
    root = tkinter.Tk()
    root.title('A Vulkan view in Tk')
    controls = tkinter.Frame(root, padx=8, pady=8)
    controls.pack(side=tkinter.LEFT, fill=tkinter.Y)
    tkinter.Label(controls, text='Roughness').pack(anchor=tkinter.W)

    def set_roughness(value):
        material.roughness = float(value)

    slider = tkinter.Scale(
        controls, from_=0.0, to=1.0, resolution=0.01, orient=tkinter.VERTICAL,
        command=set_roughness, length=240)
    slider.set(material.roughness)
    slider.pack(fill=tkinter.Y, expand=True)

    holder = tkinter.Frame(root, width=640, height=480)
    holder.pack(side=tkinter.RIGHT, fill=tkinter.BOTH, expand=True)
    context = Context(api='vulkan', windowsystem='tk', parent=holder, size=(640, 480))
    context.sg = scene
    context.window.pack(fill=tkinter.BOTH, expand=True)
    return root, context


'''==The loop==

The application owns the event loop, so the engine does not run one. The
program calls the context's ``loopIteration()`` from a Tk timer: it runs the
engine's events, animations and idle work and draws a frame if anything changed.
Tk's ``mainloop`` carries on in between, delivering the keyboard, the mouse and
the slider.

A bounded run (``OPENGLCONTEXT_AUTO_EXIT_FRAMES``) ends when the engine reports
that the context has finished, and the application then closes its window.
'''
INTERVAL_MILLISECONDS = 1


def run():
    root, context = build_application()

    def step():
        if context.windowsystem.finished:
            root.destroy()
            return
        context.loopIteration()
        root.after(INTERVAL_MILLISECONDS, step)

    root.after(INTERVAL_MILLISECONDS, step)
    root.mainloop()


if __name__ == '__main__':
    try:
        run()
    except ImportError as error:
        raise SystemExit('this needs a PyOpenGL with Vulkan support for Tk: %s' % (error,)) from error
