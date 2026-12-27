"""What each glTF roster view is held to when it is compared with its baseline

The glTF conformance suite (``tests/unit/test_gltf_conformance.py``) and
``oglc-gltf-regression`` render the same roster and compare each view with the
baseline blessed for it. Both ask this module how much of a view's frame may
differ and whether the view is waived, so one view has one standing under both.

Desktop GL's baselines were checked against Khronos' own pictures of each
sample. Vulkan draws each view with passes and shaders of its own and is compared
with baselines blessed on Vulkan (``gltf_baseline/vulkan``), which were reviewed
beside desktop GL's before they were blessed; ``oglc-gltf-regression --api
vulkan`` shows desktop GL's beside every render it draws.
"""
from __future__ import annotations

from typing import Optional

from OpenGLContext.testing import renderregression

__all__ = ['WAIVERS', 'GL_WAIVERS', 'TOLERANCES', 'VULKAN_TOLERANCES', 'VULKAN_WAIVERS', 'waiver', 'tolerance_for']

#: Scenes whose glTF features OpenGLContext does not yet support. They render but
#: not to reference parity, so they are not gated: ``oglc-gltf-regression`` reports
#: their comparison and never fails on it, and the suite expects it to fail and
#: fails when it passes. Keyed by scene name, valued by the reason.
WAIVERS: dict[str, str] = {}

#: Scenes waived on desktop GL alone, as ``WAIVERS`` are on every API. Keyed by scene name, valued by the reason.
GL_WAIVERS: dict[str, str] = {
    'ScatteringSkull':
        'desktop GL\'s baseline has none of the subsurface scatter KHR_materials_volume_scatter asks for; '
        'the view is drawn with it and differs by that light. Vulkan\'s baseline has it.',
    'ResearchCoffeeMaker': 'desktop GL\'s picture is not correct, and it has no baseline until it is.',
    'ResearchVeachAjar':
        'lit by bounce light from lamps behind a wall, which the raster pass does not draw; it has no baseline until it does.',
}

#: Scenes Vulkan's raster pass draws short of what they show, waived there as ``WAIVERS`` are on every API, and left
#: without a Vulkan baseline: the report shows each beside desktop GL's baseline, where it has one. The ray-traced view of
#: the scene is gated. Keyed by scene name, valued by the reason.
VULKAN_WAIVERS: dict[str, str] = {
    'ResearchVeachAjar':
        'lit by bounce light from lamps behind a wall, which the raster pass does not draw; it has no baseline until it does.',
}

#: Scenes whose frame legitimately differs between desktop GL drivers by more than the
#: general tolerance, and what each is held to instead. Keyed by scene name ->
#: (percent, reason). The frame is still compared: what these buy is room for
#: a difference the GL specification leaves to the implementation, not room for
#: a wrong render, which differs across far more of the frame than any figure
#: here.
TOLERANCES: dict[str, tuple[float, str]] = {
    'CommercialRefrigerator': (
        6.0,
        'roughness-blurred transmission reads a nine-level mip chain of the '
        'backdrop, and glGenerateMipmap of a non-power-of-two frame is '
        'implementation-defined -- 900x640 halves to an odd 225 at level two '
        'and each driver chooses what to do with the odd column. The '
        'difference is confined to what is seen through the frosted door, and '
        'compounds with the mip level the shader reaches at high roughness. '
        'An NVIDIA RTX 3060 Ti differs from the Radeon baseline by 5.04%. '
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
    'ResearchLamp': (
        2.5,
        'the bulb\'s glass and the light of the probe grid, whose baseline an NVIDIA RTX 3060 Ti drew: a Radeon 8060S differs from it by 2.10% '
        'of the frame, by up to 239 of 255 in a pixel, and the same on every run.'
    ),
}

#: What a view drawn on Vulkan is held to against its Vulkan baseline, in place of ``TOLERANCES``, which are differences between
#: desktop GL drivers. Keyed by scene name, or by a view's slug (``Parthenon__cam06``) for one camera of a scene, valued by
#: (percent, reason): a difference between Vulkan devices, measured, that is more than the general tolerance. Empty: a Vulkan
#: view drawn twice on a Radeon 8060S differs from itself by no more than the general tolerance allows.
VULKAN_TOLERANCES: dict[str, tuple[float, str]] = {
    'ResearchHouse__cam00': (
        2.5,
        'the ray-traced view, whose baseline an NVIDIA RTX 3060 Ti drew: a Radeon 8060S differs from it by 2.03% of the frame, '
        'by up to 229 of 255 in a pixel, and the same on every run.'
    ),
    'ResearchBathroom__cam00': (
        6.0,
        'the ray-traced view, whose baseline an NVIDIA RTX 3060 Ti drew: a Radeon 8060S differs from it by 5.0% of the frame, '
        'by up to 160 of 255 in a pixel, and the same on every run.'
    ),
}


def waiver(scene: str, api: Optional[str] = None, rays: bool = False) -> Optional[str]:
    """The reason `scene` is waived when drawn with `api` (None for desktop GL), or None where it is gated

    With `rays` the view is the ray-traced one, which ``WAIVERS`` alone waive.
    """
    found = WAIVERS.get(scene)
    if found is None and not rays:
        if api == 'vulkan':
            found = VULKAN_WAIVERS.get(scene)
        elif api in (None, 'gl'):
            found = GL_WAIVERS.get(scene)
    return found


def tolerance_for(scene: str, api: Optional[str] = None, view: Optional[str] = None,
                  default: float = renderregression.DEFAULT_TOLERANCE) -> float:
    """Percent of a view's frame that may differ from its baseline when drawn with `api`

    `scene` is the roster scene's name and `view` the slug of one of its cameras, which an entry
    may be keyed by instead of the scene. `api` is None for the viewer's own, desktop GL, which
    ``TOLERANCES`` hold to its baselines; ``VULKAN_TOLERANCES`` are all that Vulkan is given
    against its own. `default` is what a view with no entry of its own is held to.
    """
    if api == 'vulkan':
        for key in (view, scene):
            if key in VULKAN_TOLERANCES:
                return VULKAN_TOLERANCES[key][0]
        return default
    entry = TOLERANCES.get(scene)
    return entry[0] if entry else default
