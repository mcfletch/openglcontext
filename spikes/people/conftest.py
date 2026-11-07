"""Puts the spike's modules on the path, and skips its tests where the MakeHuman data is not fetched."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from bodyshape import Shaper, default_data_dir  # noqa: E402 OGC reason: the path is set on the line above


@pytest.fixture(scope='session')
def shaper() -> Shaper:
    if not (default_data_dir() / 'targets' / 'target.json').exists():
        pytest.skip('MakeHuman data not fetched: run spikes/people/fetch_data.py')
    return Shaper()
