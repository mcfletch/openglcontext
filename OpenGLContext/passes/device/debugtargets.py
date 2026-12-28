"""Names the intermediate targets of a device frame and reads them back as arrays or draws them as pictures.

A frame of the Vulkan and WebGPU device pass writes a G-buffer, a mask of shadows, traced samples, filtered light and
more into textures that the next pass reads and that the next frame overwrites.  :meth:`DevicePass.debug_targets
<OpenGLContext.passes.device.devicepass.DevicePass.debug_targets>` names the ones the last frame left.  :func:`read`
copies one to the host, and :func:`picture` turns it into an 8-bit image with a legend that says what its colours mean::

    from OpenGLContext.passes import debugtargets

    context.OnDraw(force=1)
    print(debugtargets.names(context))
    values = debugtargets.read(context, 'gbuffer.normal')          # (height, width, 2) float32
    image, legend = debugtargets.picture(context, 'gbuffer.normal')  # (height, width, 3) uint8

:data:`TARGETS` is the catalogue. It gives each name, what its texels hold, the size of the texture against the rendered
frame and how :func:`picture` draws it.  The scene colour and depth the frame was drawn into, and the shadow maps, are
copy sources only with ``OPENGLCONTEXT_DEBUG_TARGETS=1``; every other target is always readable.  A target the last
frame did not write (its option is off) is absent from :func:`names`.
"""
from __future__ import annotations

import dataclasses
import math
from typing import Any, Optional

import numpy as np

from OpenGLContext.passes import normalcoding

__all__ = ['TARGETS', 'Target', 'light_counts', 'names', 'picture', 'read']


@dataclasses.dataclass(frozen=True)
class Target:
    """One named intermediate target."""

    name: str
    #: What the texels hold, with the units.
    holds: str
    #: The size of the texture against the rendered frame: ``render``, ``half``, ``half-output``, ``output`` (the size
    #: the window shows) or ``cache`` and ``own`` (a size of its own).
    size: str
    #: How :func:`picture` draws it: ``colour``, ``depth``, ``normal`` (octahedral), ``vector``, ``index``, ``surface``,
    #: ``unit``, ``alpha``, ``motion``, ``cache``.
    view: str
    #: The pass whose output it is.
    owner: str
    #: Whether the texture's rows run from the bottom, which :func:`draw` turns over.
    from_bottom: bool = False


def _t(name: str, holds: str, size: str, view: str, owner: str) -> tuple[str, Target]:
    return name, Target(name, holds, size, view, owner)


#: Every target the device pass can name, in the order of the frame that writes them.
TARGETS: dict[str, Target] = dict(
    [
        _t(
            'scene',
            'the HDR colour the frame was drawn into, lit and jittered, before the screen-space passes',
            'render',
            'colour',
            'lit pass',
        ),
        _t(
            'scene-depth',
            'the depth the prepass wrote and the lit pass tested against; 0 at the near plane, 1 at the far plane',
            'render',
            'depth',
            'depth prepass',
        ),
        _t(
            'shadow-maps',
            'the depth of the shadow maps, one array layer for each cascade or spot light (the layer argument of '
            'read); 0 near the light, 1 far',
            'own',
            'depth',
            'shadow maps',
        ),
        _t(
            'shadow-normals',
            'the view-space vertex normal of each surface, octahedral, in a frame with more than four lights with a '
            'ray of their own',
            'render',
            'normal',
            'depth prepass',
        ),
        _t(
            'shadow-mask',
            'for each of the first four lights with a ray of their own, the share of its light that reaches the '
            'surface: red to alpha',
            'render',
            'unit',
            'shadow mask',
        ),
        _t(
            'shadow-mask-second',
            'for each of the fifth to eighth lights with a ray of their own, the share of its light that reaches the '
            'surface: red to alpha',
            'render',
            'unit',
            'shadow mask',
        ),
        _t(
            'sampled-shadows.filtered',
            'the share of the light of the sampled lights that reaches the surface, in each colour channel; alpha is '
            'the eye distance',
            'half',
            'unit',
            'sampled shadows',
        ),
        _t(
            'sampled-shadows.normals',
            'the geometric view-space normal in red to blue, which the filter weights by, and half the root of the '
            'shadow\'s amplitude in alpha',
            'half',
            'vector',
            'sampled shadows',
        ),
        _t('gbuffer.diffuse', 'the base colour less the metal share', 'render', 'colour', 'lit pass'),
        _t(
            'gbuffer.normal',
            'the view-space shading normal, octahedral, two components in -1 to 1',
            'render',
            'normal',
            'lit pass',
        ),
        _t(
            'gbuffer.surface',
            'roughness, metallic, surface class over 255 and base colour luminance',
            'render',
            'surface',
            'lit pass',
        ),
        _t(
            'gbuffer.ambient-diffuse',
            'the image-based diffuse light the surface reflects, before occlusion',
            'render',
            'colour',
            'lit pass',
        ),
        _t(
            'gbuffer.ambient-specular',
            'the image-based specular light the surface reflects, before occlusion',
            'render',
            'colour',
            'lit pass',
        ),
        _t(
            'gbuffer.specular-weight',
            'what the specular lobe multiplies the radiance arriving along the reflection by',
            'render',
            'unit',
            'lit pass',
        ),
        _t(
            'motion',
            'where a surface that moved on its own projects now, less where it projected in the frame before, in '
            'normalised device coordinates; alpha 1 where drawn',
            'render',
            'motion',
            'motion pass',
        ),
        (
            'hiz.pyramid',
            Target(
                'hiz.pyramid',
                'the nearest depth of each 2 by 2 block of the depth, the first level of the pyramid, its rows '
                'counted from the bottom',
                'half',
                'depth',
                'depth pyramid',
                from_bottom=True,
            ),
        ),
        _t(
            'reflections.traced',
            'the colour each pixel found along its reflected ray, and its confidence',
            'half',
            'colour',
            'reflections',
        ),
        _t(
            'reflections.filtered',
            'the traced colour after the filter and the accumulation of the frames before',
            'half',
            'colour',
            'reflections',
        ),
        _t('reflections.corrected', 'the frame with the reflections applied', 'render', 'colour', 'reflections'),
        _t(
            'reflections.specular',
            'the image-based specular light the reflections left uncovered',
            'render',
            'colour',
            'reflections',
        ),
        _t(
            'occlusion.rays',
            'the visibility along one ray for each 2 by 2 pixels (alpha) and the bent normal (rgb)',
            'half',
            'alpha',
            'occlusion',
        ),
        _t(
            'occlusion.occlusion',
            'the filtered visibility (alpha) and bent normal (rgb) the correction reads',
            'half',
            'alpha',
            'occlusion',
        ),
        _t(
            'occlusion.corrected',
            'the frame with the occlusion taken out of its ambient light',
            'render',
            'colour',
            'occlusion',
        ),
        _t(
            'gi.traced',
            'the bounce light gathered from the frame before along one ray for each 2 by 2 pixels',
            'half',
            'colour',
            'screen-space bounce light',
        ),
        _t(
            'gi.filtered',
            'the gathered light after the filter and the accumulation of the frames before',
            'half',
            'colour',
            'screen-space bounce light',
        ),
        _t('gi.corrected', 'the frame with the bounce light added', 'render', 'colour', 'screen-space bounce light'),
        _t(
            'gi.diffuse',
            'the image-based diffuse light the bounce light left uncovered',
            'render',
            'colour',
            'screen-space bounce light',
        ),
        _t(
            'ray-gi.traced',
            'the light one ray for each 2 by 2 pixels found, from the irradiance cache or the sky where it escaped',
            'half',
            'colour',
            'traced bounce light',
        ),
        _t(
            'ray-gi.guide',
            'the normal and distance the filter weights the samples by',
            'half',
            'colour',
            'traced bounce light',
        ),
        _t(
            'ray-gi.filtered',
            'the traced light after the filter and the accumulation of the frames before',
            'half',
            'colour',
            'traced bounce light',
        ),
        _t(
            'ray-gi.corrected',
            'the frame with the traced bounce light added',
            'render',
            'colour',
            'traced bounce light',
        ),
        _t(
            'ray-gi.diffuse',
            'the image-based diffuse light the bounce light left uncovered',
            'render',
            'colour',
            'traced bounce light',
        ),
        _t(
            'ray-gi.cache',
            'the irradiance cache: a texel for each face of each probe of the window, probes of a row side by side',
            'cache',
            'cache',
            'traced bounce light',
        ),
        _t(
            'ray-gi.cache-links',
            'whether each face of each probe has a clear line to the probe next to it',
            'cache',
            'unit',
            'traced bounce light',
        ),
        _t(
            'ray-gi.cache-lights',
            'for each cell of the cache, the indices in the frame\'s lights of the four that count most there, the '
            'strongest first, and -1 where fewer',
            'cache',
            'index',
            'traced bounce light',
        ),
        _t(
            'fog.corrected',
            'the frame with the medium applied: its light added and the surface behind it attenuated',
            'render',
            'colour',
            'fog',
        ),
        _t(
            'oit.accumulated',
            'red to blue: the sum of colour, opacity and weight over the blended surfaces; alpha: the product of one '
            'minus each opacity',
            'render',
            'colour',
            'order-independent transparency',
        ),
        _t(
            'oit.weights',
            'one channel: the sum of opacity times weight over the blended surfaces',
            'render',
            'colour',
            'order-independent transparency',
        ),
        _t(
            'temporal.history',
            'the resolved frame at the output size, which the next frame is blended into',
            'output',
            'colour',
            'temporal resolve',
        ),
        _t(
            'bloom.glow',
            'the bright part of the frame blurred at half the output size',
            'half-output',
            'colour',
            'bloom',
        ),
        _t(
            'output',
            'the frame as shown: tone mapped, with the glow, the overlay and the window\'s encoding',
            'output',
            'colour',
            'bloom composite',
        ),
    ]
)


def names(context: Any) -> list[str]:
    """The targets the last frame of ``context`` left, in the order of :data:`TARGETS`."""
    found = _targets(context)
    return [name for name in TARGETS if name in found]


def _targets(context: Any) -> dict[str, Any]:
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 kept with its use
    return dict(renderpass.device_pass(context).debug_targets())


def read(context: Any, name: str, layer: int = 0) -> np.ndarray:
    """The texels of the target ``name`` as a ``(height, width, channels)`` array, top row first; ``KeyError`` where the
    last frame left none.

    8-bit formats read as ``uint8`` and float formats as ``float32``.  ``layer`` selects the array layer of a target
    that has them.
    """
    found = _targets(context)
    if name not in found:
        raise KeyError(
            'the last frame left no target %r; it left %s'
            % (name, ', '.join(n for n in TARGETS if n in found) or 'none')
        )
    return np.asarray(context.windowsystem.device.read_texture(found[name], layer=layer))


def light_counts(context: Any) -> Optional[np.ndarray]:
    """The lights each 32 by 32 pixel tile of the last frame's first view lists, as a ``(tiles down, tiles across)``
    array, or None.

    The lists are those the lit pass reads: the lights whose reach covers the tile.
    """
    from OpenGLContext.passes import renderpass  # noqa: PLC0415 kept with its use
    from OpenGLContext.passes.device import lighttiles  # noqa: PLC0415 kept with its use
    held = renderpass.device_pass(context).debug_view_lights()
    if held is None:
        return None
    rows, clip, area = held
    tiles = lighttiles.bin_rows(rows, clip, area)
    counts = tiles.words[2:2 * tiles.tiles + 2:2].astype(np.int64)
    return counts.reshape(tiles.grid[1], tiles.grid[0])


# -- pictures ------------------------------------------------------------


def _ramp(value: np.ndarray) -> np.ndarray:
    """``value`` in 0 to 1 as colours from dark blue through green to yellow and white; a ramp that stays readable in
    grey.
    """
    stops = np.array([[0.02, 0.02, 0.20], [0.10, 0.30, 0.65], [0.15, 0.62, 0.45], [0.90, 0.85, 0.20], [1.0, 1.0, 1.0]],
                     np.float64)
    at = np.clip(value, 0.0, 1.0) * (len(stops) - 1)
    low = np.minimum(at.astype(np.int64), len(stops) - 2)
    share = (at - low)[..., None]
    return np.asarray(stops[low] * (1.0 - share) + stops[low + 1] * share)


def _srgb(linear: np.ndarray) -> np.ndarray:
    clipped = np.clip(linear, 0.0, 1.0)
    return np.asarray(np.where(clipped <= 0.0031308, 12.92 * clipped, 1.055 * np.power(clipped, 1 / 2.4) - 0.055))


def _bytes(unit: np.ndarray) -> np.ndarray:
    return np.asarray(np.rint(np.clip(unit, 0.0, 1.0) * 255.0), dtype=np.uint8)


def draw(name: str, texels: np.ndarray, exposure: float = 1.0,
         covered: Optional[np.ndarray] = None) -> tuple[np.ndarray, str]:
    """``texels`` of the target ``name`` as an ``(height, width, 3)`` uint8 image and a legend of what its colours are.

    ``covered`` is a boolean array of the texels a surface wrote, for a target whose own values cannot say (a normal
    facing the eye codes as zero, as an empty texel does); every texel is drawn where it is None.
    """
    view = TARGETS[name].view if name in TARGETS else 'colour'
    values = np.asarray(texels)
    if name in TARGETS and TARGETS[name].from_bottom:
        values = values[::-1]
    if values.dtype == np.uint8:
        values = values.astype(np.float32) / 255.0
    else:
        values = np.nan_to_num(values.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)
    if values.shape[-1] == 1:
        values = np.repeat(values, 3, axis=-1)
    if view == 'depth':
        depth = values[..., 0]
        seen = depth[(depth > 0.0) & (depth < 1.0)]
        low, high = (float(np.percentile(seen, 1)), float(np.percentile(seen, 99))) if seen.size else (0.0, 1.0)
        unit = (depth - low) / max(high - low, 1e-9)
        image = _ramp(unit)
        image[depth >= 1.0] = 0.0
        return _bytes(image), 'depth %.5f (blue, near) to %.5f (white, far) on a ramp; black is the far plane' % (
            low,
            high,
        )
    if view == 'vector':
        image = values[..., :3] * 0.5 + 0.5
        return (
            _bytes(image),
            'view-space unit vector: red is +x (right), green is +y (up), blue is +z (toward the eye); alpha is not '
            'drawn',
        )
    if view == 'normal':
        codes = values[..., :2].reshape(-1, 2).astype(np.float64)
        normal = normalcoding.decode(codes).reshape(values.shape[:2] + (3,))
        image = normal * 0.5 + 0.5
        if covered is not None:
            image[~covered] = 0.0
        return _bytes(
            image
        ), 'view-space normal: red is +x (right), green is +y (up), blue is +z (toward the eye); black is no surface'
    if view == 'surface':
        class_ = values[..., 2] * 255.0
        image = np.stack([values[..., 0], values[..., 1], np.clip(class_ / 8.0, 0.0, 1.0)], axis=-1)
        return _bytes(
            image
        ), 'red is roughness, green is metallic, blue is surface class / 8 (0 no surface, 1 a lit surface, 5 a mirror)'
    if view == 'unit':
        return _bytes(values[..., :3]), 'each channel in 0 (none of the light) to 1 (all of it); alpha is not drawn'
    if view == 'alpha':
        image = np.repeat(values[..., 3:4], 3, axis=-1)
        return _bytes(image), 'the alpha channel in 0 (black) to 1 (white); the other channels are not drawn'
    if view == 'motion':
        shift = values[..., :2]
        drawn = values[..., 3] > 0.5
        size = np.array(values.shape[:2][::-1], np.float64) * 0.5
        pixels = shift * size
        length = np.hypot(pixels[..., 0], pixels[..., 1])
        angle = (np.arctan2(pixels[..., 1], pixels[..., 0]) / (2 * math.pi)) % 1.0
        hue = np.stack([0.5 + 0.5 * np.cos(2 * math.pi * (angle + off)) for off in (0.0, -1 / 3, 1 / 3)], axis=-1)
        peak = float(length[drawn].max()) if drawn.any() else 0.0
        image = hue * np.clip(length / max(peak, 1e-9), 0.0, 1.0)[..., None]
        image[~drawn] = 0.0
        return _bytes(image), (
            'hue is the direction of the shift (red right, cyan left), brightness its length, full at %.2f pixels; '
            'black is a surface '
            'the camera moves alone' % peak
        )
    if view == 'index':
        first = values[..., 0]
        turn = (first * 0.61803398875) % 1.0
        rgb = np.stack([0.5 + 0.5 * np.cos(2 * math.pi * (turn + offset)) for offset in (0.0, 1 / 3, 2 / 3)], axis=-1)
        rgb[first < -0.5] = 0.0
        return (
            _bytes(rgb),
            'the strongest light of each cell as a colour, one colour for each index in the frame\'s lights; black '
            'is a cell with no light',
        )
    if view == 'cache':
        peak = float(np.percentile(values[..., :3], 99.5)) or 1.0
        return _bytes(
            _srgb(values[..., :3] / peak)
        ), 'irradiance of each face of each probe, scaled so the 99.5th percentile is white'
    image = _srgb(values[..., :3] * exposure / (1.0 + values[..., :3] * exposure))
    return _bytes(image), 'linear radiance times %.2g, tone mapped as x / (1 + x) and shown in sRGB' % exposure


def picture(context: Any, name: str, exposure: float = 1.0, layer: int = 0) -> tuple[np.ndarray, str]:
    """The target ``name`` of the last frame as an ``(height, width, 3)`` uint8 image and its legend; see :func:`draw`.
    """
    covered = None
    if TARGETS[name].view == 'normal' and 'gbuffer.surface' in names(context):
        covered = read(context, 'gbuffer.surface')[..., 2] > 0
    return draw(name, read(context, name, layer), exposure, covered)
