"""Writes every intermediate target a Vulkan frame left as a PNG with its legend.

The scene is that of ``performance_passes``: a floor and a plate under a directional light, drawn with traced shadows, traced
ambient occlusion, ``temporalAA='taau'`` at half the render scale and ``bloom``.  The context is made with
``OPENGLCONTEXT_DEBUG_TARGETS=1``, which makes the scene colour and depth the frame is drawn into copy sources, so ``scene`` and
``scene-depth`` are among the targets besides the G-buffer, the shadow mask, the occlusion, the history, the glow and the output.

:func:`save_targets` draws the frames, asks :func:`OpenGLContext.passes.device.debugtargets.names` which targets the last frame left, and writes
``<directory>/<name>.png`` for each, in the order of the catalogue ``debugtargets.TARGETS``.  The legend of each picture is returned and
printed: it says what the colours of that picture mean.

Run it with ``python docs/guide/examples/performance_targets.py DIRECTORY [--size 64] [--gpu]``.
"""
from __future__ import annotations

import argparse
import importlib.util
import pathlib
from types import ModuleType
from typing import Optional

import numpy as np

__all__ = ['main', 'save_targets', 'sibling']


def sibling() -> ModuleType:
    """The ``performance_passes`` example beside this file, which holds the scene and the options both examples draw with."""
    path = pathlib.Path(__file__).with_name('performance_passes.py')
    spec = importlib.util.spec_from_file_location('performance_passes', path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def save_targets(directory: pathlib.Path, size: int = 64, software: bool = True, frames: int = 4) -> Optional[dict[str, tuple[pathlib.Path, str]]]:
    """Draw ``frames`` frames of the small scene and write each target of the last as ``<name>.png`` under ``directory``.

    The answer maps each target name to the file written and its legend.  It is None where the device offers no ray queries.
    ``software`` draws on the CPU rasteriser.
    """
    from PIL import Image

    from OpenGLContext.passes.device import debugtargets
    from OpenGLContext.testing.scenes import drawn_image, scene_context

    passes = sibling()
    directory.mkdir(parents=True, exist_ok=True)
    written: dict[str, tuple[pathlib.Path, str]] = {}
    with scene_context(passes.scene(), size=(size, size), api='vulkan', software=software, environment={'OPENGLCONTEXT_DEBUG_TARGETS': '1'},
                       **passes.OPTIONS) as context:
        if not context.windowsystem.device.ray_queries:
            return None
        for _ in range(frames):
            drawn_image(context)
        for name in debugtargets.names(context):
            image, legend = debugtargets.picture(context, name)
            path = directory / (name + '.png')
            Image.fromarray(np.ascontiguousarray(image), 'RGB').save(path)
            written[name] = (path, legend)
    return written


def main(argv: Optional[list[str]] = None) -> None:
    """Draw the scene and print each target written, its size and its legend."""
    from PIL import Image

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('directory', type=pathlib.Path, help='where the PNG files are written')
    parser.add_argument('--size', type=int, default=64, help='the window is size by size pixels')
    parser.add_argument('--gpu', action='store_true', help='draw on the graphics card in place of the CPU rasteriser')
    options = parser.parse_args(argv)
    written = save_targets(options.directory, options.size, not options.gpu)
    if written is None:
        print('this device offers no ray queries')
        return
    for name, (path, legend) in written.items():
        with Image.open(path) as picture:
            print('%-26s %4dx%-4d %s' % (name, *picture.size, legend))


if __name__ == '__main__':
    main()
