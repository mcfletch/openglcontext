# Rust Engine

Let's look at options for how we could address the python overhead for per-draw costs. We have a large number of places that individually have a small expense, but in aggregate block us from achieving reasonable performance. Consider whether we could create a rust or similar model that would store the low-level structures for the renderer to display, with the iteration algorithms similarly coded in rust, such that the code that runs in the actual rendering pass would be entirely rust over rust-webgpu. The python level code would merely generate updates to the set of low-level objects and pass them to the backend, with all python code running off the render thread.

The obvious issue is that we wind up not being an OpenGL, and specifically not a PyOpenGL project any more... in many ways our reason for existing drops away. On the other side, we would have a practical API for 3D graphics in Python that could hold its own with real game engines.

## Decisions, 2026-12-06

Branch `rust-core`, from `vk-spike` at 2593cd6a, which stays as it is.

- The native render loop is written in Rust.
- Proposed: it records into Vulkan command buffers of the device PyOpenGL's
  `OpenGL.vk` made (through the `ash` crate, over the same handles), so PyOpenGL
  stays the binding and the Python scene model stays.  Rust over `wgpu` is the
  alternative; the engine's ray features use ray queries, which `wgpu` offers as
  an experimental feature.
- Python keeps the scenegraph, the loaders and the renderers of special nodes
  (terrain, vegetation, text, overlay), and hands the loop batches of changes to
  a store of plain arrays, applied at the start of a frame.
- The loop does culling, matrices, grouping, indirect records and command
  recording with the interpreter lock released.

Measured, the reason: about 25 us of Python a shape a view in the device pass;
the traced `opengl_towns` walk at 4K upscaled from 1080p runs at 29.5 frames a
second against a target of 60 (`RT-REALTIME-PARITY.md`).

## Steps

1. The array store (instances, materials, mesh ranges) with a NumPy loop over
   it, drawing static pooled shapes: the reference the native loop is tested
   against.  The lit shader reads maps from a texture table by a per-instance
   material.
2. A Rust crate with PyO3, built as the workspace's other native packages are,
   with the same inputs and outputs as the NumPy loop, compared by test.
3. The pass hands the static shapes to it; the rest keep the Python path.
