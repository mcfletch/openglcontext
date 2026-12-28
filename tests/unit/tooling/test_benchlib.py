"""``scripts/benchlib.py``: what the benchmark scripts share, so that their figures can be compared."""
import pathlib
import runpy

import numpy as np
import pytest
from OpenGLContext.testing.paths import tests_root

SCRIPTS = tests_root(__file__).parent / 'scripts'


@pytest.fixture(scope='module')
def benchlib():
    return runpy.run_path(str(SCRIPTS / 'benchlib.py'))


@pytest.mark.parametrize('share', [0, 50, 90, 95, 100])
def test_a_percentile_is_interpolated_as_numpy_does(benchlib, share):
    values = [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0]
    assert benchlib['percentile'](values, share) == pytest.approx(np.percentile(values, share))


def test_a_percentile_of_nothing_is_an_error(benchlib):
    with pytest.raises(ValueError, match='no values'):
        benchlib['percentile']([], 95)


@pytest.mark.parametrize('script', ['frame_bench.py', 'scene_sweep.py'])
def test_both_benchmarks_report_the_shared_percentile(script):
    found = runpy.run_path(str(SCRIPTS / script), run_name='benchmark_under_test')['percentile']
    assert pathlib.Path(found.__code__.co_filename) == SCRIPTS / 'benchlib.py'
