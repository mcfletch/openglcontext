.. _raytracing:

Vulkan Ray Tracing
==================

.. rst-class:: introduction

A context made with ``api='vulkan'`` draws its scene by ray tracing, on a
Vulkan 1.3 device with the ray tracing extensions. Every light casts a traced
shadow, and smooth metals reflect the scene around them. The context renders
offscreen: there is no window, and the finished frame is read back.

It needs a PyOpenGL that has :py:mod:`OpenGL.vk`, the Vulkan loader
(``libvulkan1`` on Debian and Ubuntu; the graphics driver on Windows) and a
driver with ``VK_KHR_ray_tracing_pipeline``: current AMD, Intel and NVIDIA
drivers, and Mesa's lavapipe in software.

.. code-block:: console

   $ oglc-raytrace -o metals.png
   $ oglc-raytrace model.glb --size 1920x1080 -o model.png

Drawing a scene
---------------

.. code-block:: python

   from OpenGLContext.context import Context
   from OpenGLContext.scenegraph.basenodes import (
       Appearance, DirectionalLight, Shape, Sphere, Viewpoint, sceneGraph,
   )
   from OpenGLContext.scenegraph.physicalmaterial import PhysicalMaterial

   context = Context(api='vulkan', size=(1280, 720))
   context.sg = sceneGraph(children=[
       Viewpoint(position=(0, 0, 5)),
       DirectionalLight(direction=(-1, -1, -1), intensity=2.0),
       Shape(geometry=Sphere(radius=1.0), appearance=Appearance(
           material=PhysicalMaterial(baseColor=(1.0, 0.71, 0.29), metallic=1.0, roughness=0.05))),
   ])
   context.OnDraw(force=1)
   picture = context.windowsystem.readFrame()   # (720, 1280, 3) uint8, top row first
   context.releaseWindow()

``OPENGLCONTEXT_API=vulkan`` names the API for a run, as for the others.

What is drawn
-------------

* Every shape whose geometry gives triangles (``meshArrays``): boxes, spheres,
  cylinders, face sets, extrusions, glTF meshes. Shapes sharing a geometry node
  share its acceleration structure.
* Each material's base colour, metalness, roughness and emission. X3D and
  VRML97 ``Material`` colours are display colours and are converted to linear
  light.
* Directional, point and spot lights with their attenuation, each with a traced
  shadow. A scene with no light gets a headlight where its ``NavigationInfo``
  asks for one.
* The bound ``Viewpoint``; the first sky colour of the ``Background`` for rays
  that leave the scene.

Not drawn: textures, vertex colours, transparency, fog, image-based light,
skinning, instanced layers, and the nodes that draw themselves (text, points,
lines, terrain, vegetation, particles). An enclosed room lit only from outside
is dark apart from a small ambient term. There is no window or swapchain.

``VulkanRayTracePass.bounces`` (default 2) is how many mirror reflections a ray
follows.

.. code-block:: python

   context.backend.drawing_pass(context).bounces = 4

Choosing the device
-------------------

``OPENGLCONTEXT_VULKAN_ADAPTER`` names it: ``software`` (lavapipe),
``hardware``, or text found in the device name, joined by ``:``.
``LIBGL_ALWAYS_SOFTWARE=1`` asks for software. With nothing asked, a GPU is
taken before a CPU rasteriser. ``OPENGLCONTEXT_VULKAN_VALIDATION=1`` enables
the Khronos validation layer; its errors collect in
``context.windowsystem.device.messages``.

Using the device and the tracer directly
----------------------------------------

:py:class:`~OpenGLContext.backends.vulkan.device.VulkanDevice` implements the
engine's :py:class:`~OpenGLContext.render.device.Device` interface: buffers,
textures, samplers, render and compute pipelines, bind groups, frames and
readback. Its programs are Vulkan GLSL (``layout(set = group, binding = slot)``,
separate textures and samplers), compiled with ``glslangValidator``
(``glslang-tools``). Clip space is y up with depth 0 to 1.

:py:class:`~OpenGLContext.backends.vulkan.raytracing.RayTracer` traces meshes
of your own into a storage texture:

.. code-block:: python

   import numpy as np
   from OpenGLContext.backends.vulkan.device import VulkanDevice
   from OpenGLContext.backends.vulkan.raytracing import RayInstance, RayLight, RayMesh, RayTracer
   from OpenGLContext.render.device import TextureFormat, TextureUsage

   device = VulkanDevice.create()
   mesh = RayMesh(positions, normals, indices)
   tracer = RayTracer(device)
   tracer.set_scene([RayInstance(mesh, np.eye(4))])
   target = device.create_texture(640, 480, TextureFormat.RGBA8_UNORM, TextureUsage.STORAGE)
   tracer.render(target, np.linalg.inv(view @ projection), [RayLight(direction=(0, -1, -1))])
   picture = device.read_texture(target)
   device.close()

A mesh's acceleration structure is built once and kept while the ``RayMesh``
object is; the top level structure is rebuilt when an instance, its place or
its material changes.

Limits of the device: ``submit`` waits for the GPU, so frames are not in flight
together; each resource has a memory allocation of its own, which drivers limit
to a few thousand; there is no GPU timer, read-only depth attachment or shader
constant by name.

The engine's shaders are in ``OpenGLContext/shaders/vulkan``, each with its
compiled ``.spv``; ``python -m OpenGLContext.backends.vulkan.shaders``
recompiles them.
