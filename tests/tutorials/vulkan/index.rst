Vulkan Tutorials
================

These tutorials draw with Vulkan, in two halves.

The first three use the engine. A :py:class:`~OpenGLContext.context.Context` made
with ``api='vulkan'`` draws the same scenegraph through a Vulkan 1.3 device, in a
window, with no window, or inside a Tk application. They need no knowledge of
Vulkan. The :doc:`Vulkan guide </vulkan>` says what the Vulkan renderer draws and
how to configure it.

The last four call Vulkan directly through :py:mod:`OpenGL.vk`, the binding
PyOpenGL ships for the whole API. They are for a program that wants a GPU without a
scenegraph, and for a reader who wants to see what the engine does underneath. They
write Vulkan the way it is written today, against the 1.3 core:

* dynamic rendering, with no render pass or framebuffer objects;
* synchronization2 barriers and ``vkQueueSubmit2``;
* timeline semaphores for waiting on the GPU and for frames in flight;
* buffer device addresses and push constants, with no descriptor sets;
* the validation layer on whenever it is installed, with its errors turned into
  failures;
* every object destroyed in the reverse of its creation.

Each tutorial builds on the one before it and imports it, so the scripts run
from their own directory and the later ones show only what is new.

What the tutorials need:

* A Vulkan 1.3 driver and the Vulkan loader. Mesa's lavapipe draws in software.
* ``glslangValidator`` (Debian: ``glslang-tools``), which compiles the GLSL of the
  tutorials that call Vulkan directly.
* GLFW for the window tutorial, and a PyOpenGL that has Vulkan support for Tk
  for the Tk one.
* Pillow and NumPy.

To run one on a particular device, give part of its name: ``python
vulkan_compute.py llvmpipe``. The engine tutorials take ``OPENGLCONTEXT_VULKAN_ADAPTER``
(``software`` or ``hardware``) instead.
