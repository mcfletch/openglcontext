Vulkan Tutorials
================

These tutorials call Vulkan directly through :py:mod:`OpenGL.vk`, the binding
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

Drawing a scene through the engine needs no Vulkan code, and has no tutorial of its own.
Any tutorial that draws a scene runs on Vulkan, or on OpenGL ES, by naming the API:
``OPENGLCONTEXT_API=vulkan`` in the environment, or ``'api': 'vulkan'`` in the context's
definition. ``OPENGLCONTEXT_BACKEND`` still chooses the window system. The engine opens a
Vulkan surface in a GLFW, Pygame, Qt, wx or Tk window, or draws with no window under
``egl`` or ``offscreen``. The :doc:`Vulkan guide </vulkan>` says what the Vulkan renderer
draws and how to configure it, and :doc:`Choosing a graphics API </rendering-apis>` lists
the other APIs.

What the tutorials need:

* A Vulkan 1.3 driver and the Vulkan loader. Mesa's lavapipe draws in software.
* ``glslangValidator`` (Debian: ``glslang-tools``), which compiles the GLSL of the
  tutorials.
* GLFW for the window tutorial.
* Pillow and NumPy.

To run one on a particular device, give part of its name: ``python
vulkan_compute.py llvmpipe``. A scene drawn through the engine takes
``OPENGLCONTEXT_VULKAN_ADAPTER`` (``software`` or ``hardware``) instead.
