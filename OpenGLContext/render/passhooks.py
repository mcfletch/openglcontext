"""What a node asks of the pass that draws it, registered by the passes.

A node imports no render pass.  Where it needs something only a pass has, it asks here, and
:mod:`OpenGLContext.passes.renderpass`, which every context imports, registers the answer:

* the joint palette of the device that draws a context (:func:`skin_palette`);
* what a frame reads of a panorama, made ahead of the frame (:func:`prepare_panorama`);
* the frame's lights, given to every GL program (:func:`upload_frame_lights`);
* the box a geometry's 3D texture is read across (:func:`geometry_box`);
* a ``VolumeData``'s draw on the GL (:func:`draw_volume`).

:data:`OPEN_BATCHES` is what a node tells a pass: the compute work a device has recorded and not submitted.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Optional

#: A box as its low corner and its size.
Box = tuple[tuple[float, ...], tuple[float, ...]]

#: What submits the compute passes recorded so far on a device, for a device that has a batch of them open
#: (``character.deviceskeleton.dispatch_batch``): a skin palette that is made again waits for them, which write the buffer it replaces.
OPEN_BATCHES: dict[Any, Callable[[], None]] = {}

_skin_palette: Optional[Callable[[Any], Any]] = None
_panorama_preparer: Optional[Callable[[Any], object]] = None
_frame_lights: Optional[Callable[[Any], None]] = None
_geometry_box: Optional[Callable[[Any, Any], Box]] = None
_volume_draw: Optional[Callable[..., None]] = None

_UNREGISTERED = 'No render pass has registered %s: import OpenGLContext.passes.renderpass'


def register_skin_palette(find: Callable[[Any], Any]) -> None:
    """Use ``find(context)`` as the joint palette of the device that draws a WebGPU ``context``."""
    global _skin_palette
    _skin_palette = find


def skin_palette(context: Any) -> Any:
    """The joint palette (:class:`~OpenGLContext.passes.device.jointpalette.SkinPalette`) of the device that draws ``context``.

    Raises :class:`RuntimeError` where no pass has registered one.
    """
    if _skin_palette is None:
        raise RuntimeError(_UNREGISTERED % 'a skin palette')
    return _skin_palette(context)


def register_panorama_preparer(prepare: Callable[[Any], object]) -> None:
    """Call ``prepare(pixels)`` for a panorama that is made ready before the frame that installs it."""
    global _panorama_preparer
    _panorama_preparer = prepare


def prepare_panorama(pixels: Any) -> None:
    """Make what a frame reads of the panorama ``pixels``, where a pass has registered that it reads anything ahead.

    Safe on any thread.
    """
    if _panorama_preparer is not None:
        _panorama_preparer(pixels)


def register_frame_lights(upload: Callable[[Any], None]) -> None:
    """Use ``upload(mode)`` to give the GL programs the lights of the frame ``mode`` draws."""
    global _frame_lights
    _frame_lights = upload


def upload_frame_lights(mode: Any) -> None:
    """Make the lights of the frame ``mode`` draws the ones every program reads (``LightBlock``).

    Raises :class:`RuntimeError` where no pass has registered how.
    """
    if _frame_lights is None:
        raise RuntimeError(_UNREGISTERED % 'the frame lights')
    _frame_lights(mode)


def register_geometry_box(find: Callable[[Any, Any], Box]) -> None:
    """Use ``find(geometry, mode)`` as the bounds of a geometry in its own space."""
    global _geometry_box
    _geometry_box = find


def geometry_box(geometry: Any, mode: Any) -> Box:
    """The (low corner, size) of ``geometry``'s bounds in its own space; the unit cube where it has none.

    Raises :class:`RuntimeError` where no pass has registered how.
    """
    if _geometry_box is None:
        raise RuntimeError(_UNREGISTERED % 'the box of a geometry')
    return _geometry_box(geometry, mode)


def register_volume_draw(draw: Callable[..., None]) -> None:
    """Use ``draw`` to draw a volume, with the arguments of :func:`draw_volume`."""
    global _volume_draw
    _volume_draw = draw


def draw_volume(mode: Any, plan: Any, voxels: Any, dimensions: tuple[float, ...], textures: list,
                modelview: Any, pickable: bool) -> None:
    """Draw the ``voxels`` of a volume on the GL, ``dimensions`` across, as its render style ``plan`` has it.

    ``textures`` are those the plan asks for, ``modelview`` places the box and ``pickable`` says whether a
    selection pass may answer it.  Raises :class:`RuntimeError` where no pass has registered how.
    """
    if _volume_draw is None:
        raise RuntimeError(_UNREGISTERED % 'a volume draw')
    _volume_draw(mode, plan, voxels, dimensions, textures, modelview, pickable)
