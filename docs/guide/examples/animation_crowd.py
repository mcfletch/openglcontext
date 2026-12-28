"""Draws a small crowd of skinned figures on a Vulkan context. Compute passes pose the figures and one instanced group draws them.

The figures are the test rig of the character tests: a bar bound to two joints that bends as its clip plays.  Each figure is built from one parsed
document, carries its own clip time and is added to a :class:`~OpenGLContext.character.crowd.Crowd`.  Each frame ``crowd.update`` poses every figure
with one compute pass of the device (``character/deviceskeleton.py``), and the draw takes the joint palette that pass wrote.  ``quality.temporalAA`` is on so
that the motion pass draws the figures, which the ``motion`` target shows.  The script prints the compute passes of one update, the draws of the crowd,
the targets of the last frame (``debugtargets.names``) and the motion pass's coverage.

``software=False`` draws on the graphics card; ``--figures`` and ``--size`` set the crowd and the window.  The rig comes from
``tests/helpers/_character_assets.py``, so the script runs from a checkout of the repository.

Run it with ``python docs/guide/examples/animation_crowd.py``.
"""
from __future__ import annotations

import argparse
import importlib
import pathlib
import sys
import tempfile
from typing import Any, NamedTuple

import numpy as np

from OpenGLContext.character.crowd import Crowd
from OpenGLContext.character.model import CharacterModel
from OpenGLContext.debug.passlog import PassLog
from OpenGLContext.loaders.gltf import load_gltf, parse_gltf
from OpenGLContext.passes.device import debugtargets
from OpenGLContext.passes.renderpass import device_pass
from OpenGLContext.scenegraph.basenodes import DirectionalLight, Transform, Viewpoint
from OpenGLContext.testing.scenes import drawn_image, scene_context

__all__ = ['Drawn', 'draw_crowd', 'main', 'rig_bytes']

#: Seconds each figure's clip time is behind the one before it, so that every figure is in a pose of its own.
CLIP_OFFSET = 0.15


class Drawn(NamedTuple):
    """What a drawn crowd holds, for the figures and the frames asked for.

    ``compute_passes`` is the passes the last ``crowd.update`` recorded, ``groups`` and ``instances`` the instanced draws of the last frame and the
    figures they hold, ``targets`` the names ``debugtargets.names`` gave, and ``moving`` the pixels the ``motion`` target's alpha marks as drawn.
    """

    compute_passes: list[str]
    groups: int
    instances: int
    targets: list[str]
    moving: int
    shift: float


def rig_bytes() -> bytes:
    """The glTF binary of the rig: a bar of two joints and a clip that bends it about its middle."""
    root = pathlib.Path(__file__).resolve().parents[3]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    assets = importlib.import_module('tests.helpers._character_assets')
    return bytes(assets.skinned_bar_glb())


def figures(count: int, document: Any, step: float = CLIP_OFFSET) -> list[CharacterModel]:
    """``count`` characters of one parsed ``document``, each playing the first clip at a time ``step`` seconds after the one before it."""
    models = [CharacterModel(load_gltf(document=document)) for _ in range(count)]
    for index, model in enumerate(models):
        model.mixer.pose_write = 'exposed'
        model.play(sorted(model.clips)[0])
        model.mixer.layers[0].tracks[0].time = step * index
    return models


def draw_crowd(count: int = 6, frames: int = 8, size: int = 64, software: bool = True, advance: bool = True) -> Drawn:
    """Draw ``count`` figures for ``frames`` frames of ``1/60`` s and read what the passes left.

    With ``advance`` false the crowd is updated with a step of zero, so every pose stays what it was.
    """
    with tempfile.TemporaryDirectory() as directory:
        path = pathlib.Path(directory) / 'rig.glb'
        path.write_bytes(rig_bytes())
        document = parse_gltf(str(path))
    models = figures(count, document)
    crowd = Crowd()
    for model in models:
        crowd.add(model)
    scene = [Viewpoint(position=(0.0, 1.0, 7.0), fieldOfView=0.9),
             *(Transform(translation=(index * 1.2 - 0.6 * (count - 1), 0.0, 0.0), children=[model.group]) for index, model in enumerate(models)),
             DirectionalLight(direction=(-0.3, -0.4, -1.0), intensity=2.0)]
    step = 1.0 / 60.0 if advance else 0.0
    # The static store holds figures by default and draws them as one run; the instanced groups this example counts are the crowds' own path.
    with scene_context(scene, size=(size, size), api='vulkan', software=software, ibl='off', quality={'temporalAA': 'taa'},
                       environment={'OPENGLCONTEXT_STORED_FIGURES': '0'}) as context:
        log = PassLog.attach(context.windowsystem.device)
        compute: list[str] = []
        for _ in range(frames):
            log.frames.clear()
            crowd.update(step, mode=context)
            compute = [record.recorder for frame in log.frames for record in frame if record.kind == 'compute']
            drawn_image(context)
        pool = device_pass(context)
        motion = debugtargets.read(context, 'motion')
        drawn = motion[..., 3] > 0.0
        shift = float(np.abs(motion[..., :2][drawn]).max()) if drawn.any() else 0.0
        return Drawn(compute, pool.stats.instanceGroups, pool.stats.instances, debugtargets.names(context), int(drawn.sum()), shift)


def main(argv: list[str] | None = None) -> None:
    """Draw crowds of 6 and 24 figures and print the compute passes of an update, the draws and the targets of the last frame."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--figures', type=int, default=6, help='figures in the first crowd; the second has four times as many')
    parser.add_argument('--size', type=int, default=64, help='window side in pixels')
    parser.add_argument('--frames', type=int, default=8, help='frames drawn before the targets are read')
    parser.add_argument('--gpu', action='store_true', help='draw on the graphics card in place of the CPU rasteriser')
    options = parser.parse_args(argv)
    for count in (options.figures, 4 * options.figures):
        drawn = draw_crowd(count, options.frames, options.size, not options.gpu)
        print('%d figures: %d compute pass per update (%s), %d instanced draw of %d instances'
              % (count, len(drawn.compute_passes), ', '.join(drawn.compute_passes), drawn.groups, drawn.instances))
    print('targets of the last frame:', ' '.join(drawn.targets))
    print('motion pass: %d pixels drawn, largest shift %.4f of the view' % (drawn.moving, drawn.shift))
    paused = draw_crowd(options.figures, options.frames, options.size, not options.gpu, advance=False)
    print('with the clips paused: %d pixels drawn, largest shift %.4f' % (paused.moving, paused.shift))


if __name__ == '__main__':
    main()
