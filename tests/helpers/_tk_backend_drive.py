#! /usr/bin/env python3
"""Exercise one thing the Tk window system does, and report what happened.

Run as a subprocess by ``tests/unit/context/test_tk_backend.py``: each named step opens
a real Tk window with a real GL context, does the one thing, prints what came of
it and stops.  A subprocess per step because a Tk application is a process with
one interpreter in it, and because the steps that quit really do quit.

Usage:  _tk_backend_drive.py <step> [<step> ...]
"""
import os
import sys
import time

os.environ.setdefault('OPENGLCONTEXT_BACKEND', 'tk')
os.environ.setdefault('OPENGLCONTEXT_NO_VSYNC', '1')
os.environ['OPENGLCONTEXT_DISABLE_FPS_DISPLAY'] = '1'

import tkinter

from OpenGL.GL import (
    GL_COLOR_BUFFER_BIT, GL_CONTEXT_CORE_PROFILE_BIT, GL_CONTEXT_PROFILE_MASK,
    GL_DEPTH_BUFFER_BIT, GL_RGB, GL_UNSIGNED_BYTE, GL_VIEWPORT, glClear,
    glClearColor, glDeleteLists, glGenLists, glGetIntegerv, glReadPixels,
)
from OpenGL.error import GLError
from OpenGLContext import contextresources
from OpenGLContext.tkinteractivecontext import (
    TkInteractiveContext,
)


def say(name, value):
    print('%s %s' % (name, value), flush=True)


#: The clear colour, as the bytes it must come back as.  Whole steps of 1/255
#: so the answer is the same on every driver: a component landing halfway
#: between two bytes -- 0.5 is 127.5 -- may round either way, and both are
#: conformant.
COLOUR = (64, 128, 192)


class Driven(TkInteractiveContext):
    """A context that clears to a known colour and nothing else"""

    captured = None

    def OnInit(self):
        pass

    def Render(self, mode=None):  # noqa: ARG002 Context.Render's signature
        glClearColor(*[component / 255 for component in COLOUR], 1.0)
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)

    def presentFrame(self):
        """Read the middle of the frame, then put it up.

        This is the one moment the frame is both complete and still there: a
        swap recycles the back buffer, so a read afterwards returns whatever
        the driver handed back rather than what was drawn.
        """
        width, height = self.getViewPort()
        read = glReadPixels(width // 2, height // 2, 1, 1, GL_RGB,
                            GL_UNSIGNED_BYTE)
        self.captured = ' '.join(str(value) for value in bytes(read))
        return super().presentFrame()

    def pixel(self):
        """The colour in the middle of the frame that was drawn last"""
        return self.captured


def built(**named):
    """A context with its first frame drawn"""
    named.setdefault('size', (200, 150))
    context = Driven(**named)
    context.OnDraw(force=1)
    return context


# -- the steps --------------------------------------------------------------
def render():
    context = built()
    say('DRAWN', True)
    context.setCurrent()
    say('PIXEL', context.pixel())


def profile():
    context = built(profile='core', version=(3, 3))
    context.setCurrent()
    mask = int(glGetIntegerv(GL_CONTEXT_PROFILE_MASK))
    say('CORE', bool(mask & GL_CONTEXT_CORE_PROFILE_BIT))


def compatibility():
    """Whether the old pipeline is there to use.

    Asked for compatibility without naming a version, the widget creates the
    context without a profile attribute at all: a profile is a GL 3.2 idea, and
    naming one with no version asks for 1.0, where a driver ignores it.  Such a
    context reports ``GL_CONTEXT_PROFILE_MASK`` as zero and carries the old
    pipeline in full, so the mask is not the question -- the pipeline is, and a
    display list is the part of it a core profile most plainly lacks.
    """
    context = built(profile='compatibility')
    context.setCurrent()
    try:
        lists = glGenLists(1)
    except GLError:
        say('COMPATIBILITY', False)
    else:
        say('COMPATIBILITY', bool(lists))
        glDeleteLists(lists, 1)


def resize():
    context = built()
    root = context.windowsystem.root
    # On screen for this step: `OPENGLCONTEXT_HIDDEN` withdraws the window, and
    # a withdrawn window is not one a window manager resizes -- on Windows the
    # geometry is remembered and no `<Configure>` arrives, so there is nothing
    # for the viewport to follow. The suite's own window flashes on and off
    # anyway, since the context is made on a mapped window and withdrawn after.
    root.deiconify()
    root.geometry('240x180')
    # The window manager answers the request with a message the widget is
    # reconfigured by afterwards, so the `<Configure>` can arrive a few turns of
    # the loop later. Waited for rather than assumed: a viewport that never
    # follows still reports the size it had, and the case still fails.
    deadline = time.time() + 5.0
    while time.time() < deadline:
        root.update()
        if tuple(int(value) for value in context.getViewPort()) == (240, 180):
            break
    context.OnDraw(force=1)
    context.setCurrent()
    say('VIEWPORT', ' '.join(
        str(int(value)) for value in glGetIntegerv(GL_VIEWPORT)[2:]))


def hidden():
    os.environ['OPENGLCONTEXT_HIDDEN'] = '1'
    context = built()
    say('MAPPED', bool(context.windowsystem.root.winfo_ismapped()))
    context.OnDraw(force=1)
    context.setCurrent()
    say('PIXEL', context.pixel())


def capture():
    context = built()
    say('CAPTURED', bool(context.setPointerCapture(True)))
    context.setPointerCapture(False)


def fullscreen():
    """Whether the request is made and answered

    Whether the window *ends up* filling the screen is the window manager's to
    decide, and a bare X server has none -- so what is checked here is that the
    context asks, both ways, and says it did.
    """
    context = built()
    system = context.windowsystem
    say('ASKEDFULL', bool(context.setFullscreen(True)))
    system.root.update()
    say('REPORTED', bool(system.isFullscreen()))
    say('ASKEDBACK', bool(context.setFullscreen(False)))
    system.root.update()
    say('BACK', not system.isFullscreen())


def quit():
    told = []
    real = contextresources.context_lost
    contextresources.context_lost = lambda: (told.append(1), real())[1]
    context = built()
    context.releaseWindow()
    say('RELEASED', bool(told))


def embedded():
    """A view inside somebody else's window, which is the reason for Tk"""
    root = tkinter.Tk()
    root.geometry('300x200')
    controls = tkinter.Frame(root, width=80)
    controls.pack(side='left', fill='y')
    tkinter.Label(controls, text='controls').pack()
    holder = tkinter.Frame(root)
    holder.pack(side='right', fill='both', expand=True)
    context = Driven(parent=holder, size=(200, 150))
    say('PARENTED', context.windowsystem.root is None
        and context.window.master is holder)
    context.OnDraw(force=1)
    say('DRAWN', True)
    context.releaseWindow()
    root.destroy()


STEPS = {
    'render': render,
    'profile': profile,
    'compatibility': compatibility,
    'resize': resize,
    'hidden': hidden,
    'capture': capture,
    'fullscreen': fullscreen,
    'quit': quit,
    'embedded': embedded,
}


if __name__ == '__main__':
    for name in sys.argv[1:]:
        STEPS[name]()
    say('DONE', '')
