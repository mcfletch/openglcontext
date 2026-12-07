"""What each glTF roster view is held to when it is compared with its baseline

The glTF conformance suite (``tests/unit/test_gltf_conformance.py``) and
``oglc-gltf-regression`` render the same roster and compare each view with the
baseline blessed for it. Both ask this module how much of a view's frame may
differ and whether the view is waived, so one view has one standing under both.

The baselines were blessed on desktop GL and checked against Khronos' own
pictures of each sample. A view drawn on another graphics API is held to the same
baselines: what it shows must be what they show, and how it is shaded may differ
where an entry below says so.
"""
from __future__ import annotations

from typing import Optional

from OpenGLContext.testing import renderregression

__all__ = ['WAIVERS', 'TOLERANCES', 'VULKAN_TOLERANCES', 'waiver', 'tolerance_for']

#: Scenes whose glTF features OpenGLContext does not yet support. They render but
#: not to reference parity, so they are not gated: their comparison is reported
#: and never fails. Keyed by scene name, valued by the reason.
WAIVERS: dict[str, str] = {
    'ScatteringSkull':
        'the baseline is desktop GL\'s translucent bone: KHR_materials_diffuse_transmission and the '
        'volume\'s absorption, with none of the subsurface scatter KHR_materials_volume_scatter asks for. '
        'A view drawn with the scatter differs from it by that light.',
    'USDShaderBallForGltf':
        'nested-shell (multi-layer) transmission is not implemented; the outer '
        'shell does not refract through the inner layers as the reference does.',
}

#: Scenes whose frame legitimately differs between desktop GL drivers by more than the
#: general tolerance, and what each is held to instead. Keyed by scene name ->
#: (percent, reason). The frame is still compared: what these buy is room for
#: a difference the GL specification leaves to the implementation, not room for
#: a wrong render, which differs across far more of the frame than any figure
#: here.
TOLERANCES: dict[str, tuple[float, str]] = {
    'CommercialRefrigerator': (
        5.0,
        'roughness-blurred transmission reads a nine-level mip chain of the '
        'backdrop, and glGenerateMipmap of a non-power-of-two frame is '
        'implementation-defined -- 900x640 halves to an odd 225 at level two '
        'and each driver chooses what to do with the odd column. The '
        'difference is confined to what is seen through the frosted door, and '
        'compounds with the mip level the shader reaches at high roughness. '
        'Generating the chain ourselves would settle it and is the durable fix.'
    ),
    'GlassBrokenWindow': (
        5.0,
        'the same transmission mip chain, seen through the cracked pane. Every '
        'pixel outside the glass is identical between an NVIDIA RTX 3060 Ti '
        '(which blessed the baseline) and an Intel UHD 630, and inside it 4% '
        'differ by a mean of 1.75/255 -- the fracture lines, where the '
        'roughness is highest and the shader reaches furthest up the chain. '
        'The durable fix is the one named above, and settles both.'
    ),
}

#: What a view drawn on Vulkan is held to, in place of ``TOLERANCES``, which are differences between desktop GL drivers that a Vulkan
#: frame does not have: what is shown is the baseline's, and how it is shaded is not. Keyed by scene name, or by a view's slug
#: (``Parthenon__cam06``) for one camera of a scene. Each figure is the difference measured on a Radeon 8060S, to the next half
#: percent; a view that differs by more has changed.
VULKAN_TOLERANCES: dict[str, tuple[float, str]] = {
    'PrimitiveModeNormalsTest': (
        6.5,
        'the points and lines of a mesh with normals are lit on Vulkan by the frame\'s lights and the analytic sky, where desktop GL lights them '
        'with the environment probe, and those of a mesh with none are in their vertex colours; the discs and strokes are where the baseline has them.'
    ),
    'GlassBrokenWindow': (
        4.0,
        'the roughness-blurred transmission through the cracked pane is filtered by a different chain than the baseline\'s mip chain; every pixel '
        'that differs is inside the pane, where Vulkan is darker by about 25 of 255.'
    ),
    'Parthenon__cam05': (
        3.5,
        'the floor of the naos reflects the sky through the door blue where the baseline\'s reflection is grey; the rest of the room is dark in both.'
    ),
    'Parthenon__cam06': (
        4.5,
        'the floor and the sky seen through the door are bluer than the baseline\'s, and the room is dark in both.'
    ),
}


def waiver(scene: str) -> Optional[str]:
    """The reason `scene` is waived, or None where it is gated"""
    return WAIVERS.get(scene)


def tolerance_for(scene: str, api: Optional[str] = None, view: Optional[str] = None,
                  default: float = renderregression.DEFAULT_TOLERANCE) -> float:
    """Percent of a view's frame that may differ from its baseline when drawn with `api`

    `scene` is the roster scene's name and `view` the slug of one of its cameras, which an entry
    may be keyed by instead of the scene. `api` is None for the viewer's own, desktop GL, which
    ``TOLERANCES`` hold to; ``VULKAN_TOLERANCES`` are all that Vulkan is given. `default`
    is what a view with no entry of its own is held to.
    """
    if api == 'vulkan':
        for key in (view, scene):
            if key in VULKAN_TOLERANCES:
                return VULKAN_TOLERANCES[key][0]
        return default
    entry = TOLERANCES.get(scene)
    return entry[0] if entry else default
