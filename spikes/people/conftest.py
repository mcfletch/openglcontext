"""Puts the spike's modules on the path, and skips its tests where the MakeHuman data is not fetched."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from bodyshape import Macros, Shaper, default_data_dir  # noqa: E402 OGC reason: the path is set on the line above
from clothing import AssetPack  # noqa: E402 OGC reason: the path is set above
from figure import Figure  # noqa: E402 OGC reason: the path is set above
from motion import SOURCE, Clips, retarget_clips  # noqa: E402 OGC reason: the path is set above
from rigging import Rig  # noqa: E402 OGC reason: the path is set above


@pytest.fixture(scope='session')
def shaper() -> Shaper:
    if not (default_data_dir() / 'targets' / 'target.json').exists():
        pytest.skip('MakeHuman data not fetched: run spikes/people/fetch_data.py')
    return Shaper()


@pytest.fixture(scope='session')
def pack() -> AssetPack:
    found = AssetPack()
    if not found.available:
        pytest.skip('the MakeHuman system-assets pack is not in blender-asset-packs/')
    return found


@pytest.fixture(scope='session')
def rig(shaper: Shaper) -> Rig:
    if not (shaper.data / 'rigs' / 'standard' / 'rig.game_engine.json').exists():
        pytest.skip('rig data not fetched: run spikes/people/fetch_data.py')
    return Rig.load(shaper.data)


@pytest.fixture(scope='session')
def clips(shaper: Shaper, rig: Rig) -> Clips:
    if not SOURCE.exists():
        pytest.skip('grass-clumps/ual is missing')
    rest = rig.rest_translations(rig.heads(shaper.shape(Macros())))
    return retarget_clips(rig, rest)


@pytest.fixture
def figure(shaper: Shaper, rig: Rig, clips: Clips, pack: AssetPack) -> Figure:
    made = Figure(shaper, rig, clips, pack)
    made.dress({'hair': 'short04', 'outfit': 'male_casualsuit01', 'shoes': 'shoes02', 'hat': 'none'})
    made.reshape(Macros(gender=1.0), {})
    return made
