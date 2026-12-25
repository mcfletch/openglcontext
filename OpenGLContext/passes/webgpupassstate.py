"""What a render pass of the device pass is, as one value: what its pipelines, plans and shared bind groups depend on besides the draws.

:meth:`~OpenGLContext.passes.webgpupass.WebGPUPass.pass_state` makes one for each pass of a frame, and
:meth:`~OpenGLContext.passes.webgpupass.WebGPUPass.encode` takes it.  Two passes of equal states draw one draw with one pipeline, so a state is
part of the key of what is kept from frame to frame.  No device.
"""
from __future__ import annotations

from typing import NamedTuple

__all__ = ['PassState']


class PassState(NamedTuple):
    """The state of one render pass; the default is a pass that draws surfaces into an 8-bit colour target and tests and writes their depth."""

    #: Whether the colour target is the HDR format's.
    hdr: bool = False
    #: Whether the lit surfaces trace their shadows.
    traced: bool = False
    #: Whether any view of the frame reads a shadow map.
    mapped: bool = True
    #: Whether the frame draws the weather.
    weathered: bool = False
    #: Whether the draws write the light that scatters beneath their surfaces into the scatter buffer.
    scattering: bool = False
    #: Whether the draws write the G-buffer alone, at the depth the colour passes left.
    gbuffering: bool = False
    #: Whether the draws write the frame's colour and the G-buffer at once.
    lit_gbuffer: bool = False
    #: Whether the G-buffer written is read by traced reflections, which weigh the light they replace.
    weighing: bool = False
    #: Whether the draws write how far they moved since the frame before.
    moving: bool = False
    #: Whether the depth of the opaque surfaces is in the depth target already, from the frame's prepass.
    over_prepass: bool = False
    #: Whether the surfaces of the prepass read the shadows traced for them from the shadow mask.
    masking: bool = False
    #: Whether the frame has more lights with a ray of their own than the mask holds, whose rays those surfaces trace.
    past_mask: bool = False
    #: Whether those surfaces are lit by the lights chosen for their block of pixels.
    selecting: bool = False
    #: Whether the draws are counted by occlusion queries and write nothing.
    sighting: bool = False
    #: Whether the draws write their depth alone, for a later pass to shade what shows.
    depth_only: bool = False
    #: Whether that depth pass writes the surfaces' vertex normals too, for the shadow pass.
    writing_normals: bool = False
    #: For a pass of a mirror view after its depth pass: 1 for a pass that writes depth, 2 for the pass of the surfaces the depth pass drew,
    #: which does not; 0 for any other pass.
    primed: int = 0
    #: Whether the draws write the nearest back face of the frame's glass.
    back_facing: bool = False
