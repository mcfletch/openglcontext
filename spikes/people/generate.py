"""Generate a figure as a .glb without a window.

    python generate.py person.glb --set gender=1,age=0.6,outfit=male_casualsuit01,hair=short04

``--set`` takes the slider names of ``controls.py``. The file loads as an
``OpenGLContext.character.model.CharacterModel`` with the Quaternius clips.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Optional

from OpenGLContext import atomicfiles, userpaths
from PIL import Image

from bodyshape import DETAILS, Macros, Shaper
from clothing import SLOTS, AssetPack
from export import export_glb
from figure import Figure
from motion import load_or_retarget
from rigging import Rig

__all__ = ['build_figure', 'generate']


def build_figure(values: dict[str, Any], shaper: Optional[Shaper] = None,
                 data: Optional[Path] = None, pack: Optional[AssetPack] = None) -> Figure:
    """A shaped, dressed figure for slider ``values`` (macro, detail and slot names)."""
    shaper = shaper or Shaper(data)
    rig = Rig.load(shaper.data)
    rest = rig.rest_translations(rig.heads(shaper.shape(Macros())))
    cache = Path(userpaths.cachedirectory()) / 'opengl-people-spike' / 'clips.pickle'
    figure = Figure(shaper, rig, load_or_retarget(rig, rest, cache), pack or AssetPack())
    figure.dress({slot: str(values.get(slot, 'none')) for slot in SLOTS})
    macros = Macros(**{name: float(values[name]) for name in Macros.names() if name in values})
    details = {detail.category: float(values[detail.key])
               for page in DETAILS.values() for detail in page if detail.key in values}
    figure.reshape(macros, details)
    return figure


def generate(path: Path, values: dict[str, Any], data: Optional[Path] = None,
             skin: Optional[Image.Image] = None) -> Path:
    """Write the figure for ``values`` to ``path``; returns it."""
    figure = build_figure(values, data=data)
    atomicfiles.write_bytes(str(path), export_glb(figure, skin))
    return path


def main(argv: Optional[list[str]] = None) -> None:
    from editor import parse_values, skin_for  # noqa: PLC0415 the window module is only wanted here
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('output', type=Path)
    parser.add_argument('--set', default='', help='name=value,... slider values')
    parser.add_argument('--data', type=Path, help='the MPFB data directory')
    options = parser.parse_args(argv)
    values = parse_values(options.set)
    figure = build_figure(values, data=options.data)
    atomicfiles.write_bytes(str(options.output), export_glb(figure, skin_for(figure, values)))
    print('wrote', options.output)


if __name__ == '__main__':
    main()
